"""router-switch.com EOL/EOSL checker: one list per hardware vendor (https://www.router-switch.com/eol-eosl-checker/<slug>/).

The site sits behind a Cloudflare managed challenge, so scripted clients get HTTP 403 and this collector does NOT try to get
past it. Input is a page you saved from your own browser:

  raw/routerswitch/<slug>.html          one file per vendor; for a paginated list also <slug>-2.html, <slug>-3.html, ...
  python -m cmdb.ingest --fetch --only switchchecker                 # parse every saved vendor file
  python -m cmdb.ingest --fetch --only switchchecker --switch-vendors cisco hpe

--fetch first reads the saved files; only a vendor with no saved file is requested over HTTP (once, honest User-Agent), and a
challenge/403 is reported as "save the page to <path>". Tables are read by header names, not by position (same approach as eosldate),
so a layout change shows up as "parsed to no records" instead of wrong dates. A vendor that fails keeps its previous records.

  snapshot/vendor_lifecycle_switchchecker.json   vendor-feed records, the input of standardize()
Attribution: router-switch.com, a reseller summary of vendor notices. Not authoritative: verify dates with the vendor before acting.
"""
import json
import re
from pathlib import Path

from cmdb.ingest.common import SNAPSHOT_UA, CollectorError, get, iso, read_json_list, tables, vendor_rows, write_atomic
from cmdb.ingest.eosldate import parse_date

BASE = "https://www.router-switch.com/eol-eosl-checker"
SOURCE = "router-switch.com"
FEED_FILE = "vendor_lifecycle_switchchecker.json"
SAVED_DIR = "routerswitch"          # under the repository's raw/ folder

# URL slug -> vendor name used in the master catalog (the 11 vendors the site lists)
VENDORS = {
    "arista": "arista", "aruba": "aruba", "cisco": "cisco", "dell": "dell", "fortinet": "fortinet", "h3c": "h3c", "hpe": "hpe",
    "juniper": "juniper", "mellanox": "mellanox", "palo-alto-networks": "palo alto networks", "ruckus": "ruckus",
}

# header keywords (substring, lowercased) -> role; checked in this order, the first column found for a role wins
ROLES = {
    "model": ("model", "product", "part number", "part no", "sku", "pid", "item", "description"),
    "version": ("version", "release train", "software"),
    "release": ("release date", "launch", "first ship", "announce"),
    "end_sale": ("end-of-sale", "end of sale", "eos date", "last date of sale", "last order", "end of life", "eol date", "end-of-life"),
    "eol": ("end-of-support", "end of support", "eosl", "end of service", "end-of-service", "last date of support", "last support", "ldos"),
}


def to_day(text: str) -> str:
    return parse_date(text) or iso(text)


def parse_page(page: str, vendor: str, slug: str) -> list[dict]:
    """HTML of one vendor page -> vendor-feed records. Tables without a model column or without any lifecycle date column are ignored."""
    url = f"{BASE}/{slug}/"
    records = []
    for table in tables(page):
        if len(table) < 2:
            continue
        header = [h.lower() for h in table[0]]
        column = {}
        for role in ("eol", "end_sale", "release", "version", "model"):                 # specific dates first, so "end of support date" is not a model
            column[role] = next((i for i, h in enumerate(header) if i not in column.values() and any(k in h for k in ROLES[role])), None)
        if column["eol"] is None and column["end_sale"] is None or column["model"] is None:
            continue

        def cell(row, role):
            return row[column[role]] if column[role] is not None else ""

        for row in table[1:]:
            if len(row) != len(header):
                continue                                                               # ad slots and other non-data rows
            product, version = cell(row, "model"), cell(row, "version")
            if not product:
                continue
            end_sale, eol = to_day(cell(row, "end_sale")), to_day(cell(row, "eol"))
            if not (end_sale or eol):
                continue                                                               # "Not announced" for everything: no lifecycle fact
            records.append(dict(
                vendor=vendor, product=product, label_alias=[v for v in [version] if v and v != product], cycle=version or product,
                release_date=to_day(cell(row, "release")), end_sale=end_sale, end_support_full="", eol=eol, end_security_support="",
                end_extended="", status="", category="hardware", source=SOURCE, url=url))
    return records


def saved_files(raw_dir: Path, slug: str) -> list[Path]:
    folder = raw_dir.parent / "raw" / SAVED_DIR if raw_dir.name == "snapshot" else raw_dir / SAVED_DIR
    return sorted(p for p in folder.glob(f"{slug}*.html") if re.fullmatch(rf"{re.escape(slug)}(-\d+)?\.html", p.name))


def read_vendor(raw_dir: Path, slug: str) -> str:
    """Saved HTML of one vendor (all its pages), else one honest HTTP request. A challenge is reported, never worked around."""
    files = saved_files(raw_dir, slug)
    if files:
        return "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in files)
    try:
        page = get(f"{BASE}/{slug}/", headers={"User-Agent": SNAPSHOT_UA}, tries=1, timeout=60).decode("utf-8", "ignore")
    except CollectorError as err:
        raise CollectorError(f"no saved page and the site refused a script ({err}); save the page from your browser as "
                             f"raw/{SAVED_DIR}/{slug}.html") from err
    if "Just a moment" in page[:2000]:
        raise CollectorError(f"challenge page; save the page from your browser as raw/{SAVED_DIR}/{slug}.html")
    return page


def fetch(raw_dir: Path, vendors=None) -> None:
    """Parse every vendor (default: all of VENDORS) into the feed file. Raises CollectorError if any vendor failed."""
    path = raw_dir / FEED_FILE
    feed, failed = read_json_list(path), []
    for slug in vendors or VENDORS:
        if slug not in VENDORS:
            raise CollectorError(f"router-switch: unknown vendor slug {slug!r}; known: {', '.join(VENDORS)}")
        vendor = VENDORS[slug]
        try:
            records = parse_page(read_vendor(raw_dir, slug), vendor, slug)
            if not records:
                raise CollectorError("page parsed to no records (layout changed, or the saved file is not the list page?)")
        except CollectorError as err:
            print(f"router-switch {slug}: FAILED, keeping previous records: {err}")
            failed.append(slug)
            continue
        feed = [r for r in feed if r["vendor"] != vendor] + records
        write_atomic(path, json.dumps(feed, indent=0).encode())
        print(f"router-switch {slug}: {len(records)} records")
    if failed:
        raise CollectorError(f"router-switch: failed vendors: {', '.join(failed)}")


def standardize(raw_dir: Path) -> list[dict]:
    return vendor_rows(read_json_list(raw_dir / FEED_FILE), source=SOURCE)
