"""Adobe: the "Products and technical support periods" tables on helpx.adobe.com.

  snapshot/vendor_lifecycle_adobe.json   vendor-feed records, the input of standardize()
  python -m cmdb.ingest --fetch --only adobe

The page is fetched with the system curl. If that fails, save the page from a browser as
manual/adobe-eol-matrix.html and run the same command: the saved copy is parsed instead.

eol = end of core support, end_extended = end of extended support.
"""
import calendar
import json
import re
import subprocess
import sys
from pathlib import Path

from cmdb.ingest.common import (CollectorError, iso, month_end, rec, read_json_list, tables, vendor_rows,
                                write_atomic)

PAGE_URL = "https://helpx.adobe.com/support/programs/eol-matrix.html"
SOURCE = "adobe"
VENDOR = "adobe"
FEED_FILE = "vendor_lifecycle_adobe.json"
SAVED_PAGE = "adobe-eol-matrix.html"          # in manual/, next to the snapshot folder
# field -> words that identify its column header
COLUMNS = {"version": ("version",), "release": ("general availability",), "eol": ("end of core",),
           "extended": ("end of extended",)}


# product names the page spells differently across versions -> one name
RENAMES = {"Reader": "Acrobat Reader", "Acrobat Professional": "Acrobat Pro", "Captivate Classic": "Captivate"}
EXTRA_ALIASES = {"Adobe Acrobat Pro": ["Acrobat", "Adobe Acrobat"], "Adobe Acrobat Reader": ["Reader", "Adobe Reader"],
                 "Adobe Captivate": ["Captivate Classic", "Adobe Captivate Classic"]}
DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")


def page_date(text: str, end=True) -> str:
    """A date cell -> ISO day, or "" when it holds no single date.

    '5/31/2017 *' and a date followed by a note count; '(extended until <date>)' wins over the date before it;
    day/month order is accepted when unambiguous; a month alone means its last day (first day when end=False).
    """
    text = (text or "").strip()
    extended = re.search(r"extended until\s+(\d{1,2}/\d{1,2}/\d{4})", text)
    if extended:
        text = extended.group(1)
    found = DATE.match(text)
    if found:
        first, second, year = found.groups()
        if int(first) > 12:
            first, second = second, first
        return iso(f"{first}/{second}/{year}")
    numeric = re.fullmatch(r"(\d{1,2})/(\d{4})", text)
    if numeric and 1 <= int(numeric.group(1)) <= 12:
        text = f"{calendar.month_name[int(numeric.group(1))]} {numeric.group(2)}"
    last = month_end(text)
    return last if end or not last else last[:8] + "01"


def split_name(product: str, version: str) -> tuple[str, str]:
    """Page cells -> (product without the version in its name, version)."""
    name = re.sub(r"\((?:classic|formerly[^)]*)\)", "", product).strip()
    version = re.sub(r"\s+release$", "", version.strip())
    tail = re.search(r"\s(\d+(?:\.[\dx]+)*)$", name)
    if tail and (not version or version.split(".")[0] == tail.group(1).split(".")[0]):
        name, version = name[:tail.start()], version or tail.group(1)
    if re.match(r"(Adobe )?(Acrobat|Reader)\b", name):
        name = re.sub(r"\sXI?\b", "", name)             # 'Acrobat XI Pro', 'Reader X': the version column has 11, 10
    name = name.removeprefix("Adobe ")
    return f"Adobe {RENAMES.get(name, name)}", version or "All"


def find_columns(row: list[str]) -> dict:
    """Header row -> {field: column index}; {} when the row is not a support-period header."""
    found = {}
    for field, words in COLUMNS.items():
        for index, cell in enumerate(row):
            if any(word in cell.lower() for word in words):
                found[field] = index
                break
    return found if {"version", "eol"} <= found.keys() else {}


def parse_page(page: str) -> tuple[list[dict], list[list[str]]]:
    """HTML -> (vendor-feed records, data rows that could not be read)."""
    records, skipped = [], []
    for table in tables(page):
        columns, width, product = {}, 0, ""
        for row in table:
            header = find_columns(row)
            if header:
                columns, width = header, len(row)
                continue
            if not columns or not any(row):
                continue
            if len(row) == width - 1:                       # product cell merged with the row above
                row = [product, *row]
            if len(row) != width:
                skipped.append(row)
                continue
            product = re.sub(r"[®™*]", "", row[0]).strip() or product
            dates = {field: page_date(row[columns[field]], end=field != "release") if field in columns else ""
                     for field in ("release", "eol", "extended")}
            if not product or not any(dates.values()):
                skipped.append(row)
                continue
            name, version = split_name(product, row[columns["version"]])
            records.append(rec(VENDOR, name, version, SOURCE, PAGE_URL, category="software-versioned",
                               aliases=[name.removeprefix("Adobe "), *EXTRA_ALIASES.get(name, [])],
                               release=dates["release"], eol=dates["eol"], end_extended=dates["extended"]))
    return records, skipped


def one_per_version(records: list[dict]) -> list[dict]:
    """The page lists some versions once per build: keep one row each, preferring dated, longest-supported ones."""
    best = {}
    for record in records:
        key = (record["product"], record["cycle"])
        rank = (record["eol"], record["end_extended"])
        if key not in best or rank > (best[key]["eol"], best[key]["end_extended"]):
            best[key] = record
    return list(best.values())


def curl(url: str) -> bytes:
    """The page, fetched with the system curl: helpx.adobe.com answers it, but refuses Python's client."""
    command = ["curl", "-fsSL", "--max-time", "90", url]
    try:
        return subprocess.run(command, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as err:
        detail = getattr(err, "stderr", b"") or str(err).encode()
        raise CollectorError(f"adobe: curl failed: {detail.decode('utf-8', 'ignore').strip()}") from err


def download(raw_dir: Path) -> str:
    saved = raw_dir.parent / "manual" / SAVED_PAGE
    try:
        return curl(PAGE_URL).decode("utf-8", "ignore")
    except CollectorError as err:
        if not saved.exists():
            raise CollectorError(f"{err}. Save the page from a browser as {saved} and run again.") from err
        print(f"  ! {err}; reading {saved}", file=sys.stderr)
        return saved.read_text(encoding="utf-8", errors="ignore")


def fetch(raw_dir: Path) -> None:
    """Download (or read the saved copy of) the page into the feed file. Previous records are kept on failure."""
    records, skipped = parse_page(download(raw_dir))
    if not records:
        raise CollectorError("adobe: no records (layout changed?)")
    for row in skipped:
        print(f"  ! adobe: row not read: {row}", file=sys.stderr)
    read = len(records)
    records = one_per_version(records)
    print(f"adobe: {read} rows read, {len(skipped)} not read, {len(records)} product versions")
    write_atomic(raw_dir / FEED_FILE, json.dumps(records, indent=0).encode())


def standardize(raw_dir: Path) -> list[dict]:
    return vendor_rows(read_json_list(raw_dir / FEED_FILE), source=SOURCE)
