"""Release lists of MATLAB and Autodesk desktop products from their Wikipedia articles (CC BY-SA).

MathWorks and Autodesk refuse scripted requests, so this only makes the products and their releases recognisable:
there are NO end-of-life dates, and every matched row stays UNKNOWN. A release date is kept only when the table gives
a full day.

  snapshot/vendor_lifecycle_wikipedia.json   vendor-feed records, the input of standardize()
  python -m cmdb.ingest --fetch --only wikipedia
"""
import json
import re
import time
from pathlib import Path

from cmdb.ingest.common import SNAPSHOT_UA, CollectorError, get, iso, read_json_list, rec, tables, vendor_rows, write_atomic

BASE = "https://en.wikipedia.org/wiki/"
SOURCE = "wikipedia"
FEED_FILE = "vendor_lifecycle_wikipedia.json"
YEAR = r"(20\d\d)"
# (article, vendor, product, aliases, header of the first column, pattern of the first cell, column with a release date)
PAGES = [
    ("MATLAB", "mathworks", "MATLAB", ["MathWorks MATLAB"], "name of release", r"(R20\d\d[ab])", None),
    ("AutoCAD_version_history", "autodesk", "AutoCAD", ["Autodesk AutoCAD"], "release name", YEAR, 2),
    ("Autodesk_Inventor", "autodesk", "Autodesk Inventor", ["Inventor"], "version", YEAR, 3),
    ("Autodesk_3ds_Max", "autodesk", "Autodesk 3ds Max", ["3ds Max"], "version", r"(?:Autodesk )?3ds Max " + YEAR, None),
    ("Autodesk_Maya", "autodesk", "Autodesk Maya", ["Maya"], "major version name", r"(?:Autodesk )?Maya " + YEAR, None),
]
FOOTNOTE = re.compile(r"\[\s*\d+\s*\]")


def parse_page(page: str, article: str) -> list[dict]:
    """HTML of one article -> vendor-feed records, one per release."""
    _, vendor, product, aliases, header, pattern, date_column = next(p for p in PAGES if p[0] == article)
    found = {}
    for table in tables(page):
        if not table or not table[0] or not FOOTNOTE.sub("", table[0][0]).strip().lower().startswith(header):
            continue
        for row in table[1:]:
            cells = [FOOTNOTE.sub("", cell).strip() for cell in row]
            match = re.fullmatch(pattern, cells[0]) if cells else None
            if not match:
                continue
            released = iso(cells[date_column]) if date_column is not None and len(cells) > date_column else ""
            found[match.group(1)] = rec(vendor, product, match.group(1), SOURCE, BASE + article,
                                        category="software-versioned", aliases=aliases, release=released)
    return list(found.values())


def fetch(raw_dir: Path) -> None:
    """Fetch every article into the feed file. A page that fails keeps its previous records."""
    path = raw_dir / FEED_FILE
    records, failed = [], []
    for n, page in enumerate(PAGES):
        article = page[0]
        if n:
            time.sleep(1)
        try:
            found = parse_page(get(BASE + article, headers={"User-Agent": SNAPSHOT_UA}).decode("utf-8", "ignore"), article)
            if not found:
                raise CollectorError("no releases found (layout changed?)")
        except CollectorError as err:
            print(f"wikipedia {article}: FAILED, keeping previous records: {err}")
            failed.append(article)
            continue
        records.extend(found)
        print(f"wikipedia {article}: {len(found)} releases")
    done = {r["url"] for r in records}
    kept = [r for r in read_json_list(path) if r["url"] not in done]
    if records:
        write_atomic(path, json.dumps(kept + records, indent=0).encode())
    if failed:
        raise CollectorError(f"wikipedia: failed pages: {', '.join(failed)}")


def standardize(raw_dir: Path) -> list[dict]:
    return vendor_rows(read_json_list(raw_dir / FEED_FILE), source=SOURCE)
