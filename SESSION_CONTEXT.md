# Session context: itcomp matching engine

Compact handoff for continuing this work in another environment. Paths are relative to the project root.

## Project

CMDB lifecycle pipeline: **normalize** the CMDB text → **match** it to a master catalog product and release cycle → **enrich** with end-of-life (EoX) dates → **KPIs**.

- Notebook: `notebooks/itcomp_model.ipynb` (needs `pandas`, `rapidfuzz`, `numpy`)
- Data used: `data/master_catalog.csv` (51,855 rows, 29,651 products), `data/cmdb_synthetic.csv` (5,000 rows)
- Branch: `refactor/file_loading`. Nothing was committed in this session.

## Normalization (text rules, no lookup)

- Placeholder vendors (`Internal`, `ACME IT`, ...) become empty.
- Legal suffixes and casing are unified: `ORACLE Corporation` → `Oracle`.
- Architecture and locale noise is removed: `Firefox (x64)` → `Firefox`.
- Version prefix removed: `v102.1` → `102.1`.
- Version at the end of the product moves to the version: `Tomcat 9.0` → `Tomcat`, `9.0`.
- A catalog vendor at the start of the product moves to the vendor: `Microsoft Excel 2016` → `Microsoft`, `Excel`, `2016`.

## Matching order (first trusted answer wins)

1. **Package:** a suffix such as `.el7` maps to that distribution's lifecycle (fixed score 95).
2. **Exact name:** the name equals a catalog name, raw or cleaned.
3. **Fuzzy match:** similar spelling, scored, accepted at 90 or more.
4. **Token-based match:** shared words, scored.
5. **Fuzzy (85–89):** review band.
6. **Partial text (substring):** last resort, capped at 89.

The alias step (`ALIASES`) is still in the notebook code, but the dictionary is empty and nobody has applied any alias to the target CMDB, so it is left out of the documentation.

## Thresholds

- ≥ 90 accepted automatically
- 85–89 sent to review
- < 85 not matched (the partial-text method is an exception, see Known issues)

## Scoring

- **Exact name:** 98 for one product, 93 when several products share the name. Rollup 92, language-binding rollup 91, vendor rule 95, spacing-only match capped at 95, same name from one source and vendor capped at 89.
- **Fuzzy:** `similarity − short-name penalty + vendor adjustment`. Similarity is 2 × common characters ÷ total length, on a 0–100 scale. Short-name penalty is 0, 8 or 15. Model numbers must agree.
- **Token-based:** `100 × share of catalog words found − 25 × share of query words not explained + vendor adjustment`. Anchored matches (model number and rarest word both found) are capped at 89.
  - A catalog word is found if it equals a query word, or if the query word is at least 4 characters and starts the catalog word (`blade` finds `bladecenter`).
  - Word weight = log(total names ÷ names containing the word), so rare words weigh more.
- **Partial text:** `100 × coverage`, capped at 89. Coverage is the share of the cleaned name found in the catalog name. No vendor adjustment.
- **Vendor adjustment:** +4 if the vendor agrees, −6 if it conflicts, 0 if either side has none. Partial-text and guessed-spelling candidates are discarded on a vendor conflict. Exact name matches are not checked against the vendor.
- Displayed confidence is capped at 97.

## Version rules

1. Same release-cycle name.
2. Closest leading-number prefix (`3.11.4` → `3.11` → `3`).
3. Latest cycle with the same major version, flagged `major-ambiguous`.
4. If the catalog lists only some versions, do not guess.

## Worked examples (from notebook code)

| Input | Method | Result | Score |
|---|---|---|---|
| `Tomcat 9.0` | exact+cleaned | Tomcat, 9.0 | 98 |
| `Elasticsearh 8.1` | fuzzy | Elasticsearch | 96 |
| `Blade HS23` | token-based | BladeCenter HS23 (bare `hs23` candidate) | 90.6 = 100 − 25 × 0.377 |
| `Blade HS23` | token-based, other candidate | `bladecenter hs23` | 100, capped at 89 |
| `Splunk Enterprise 9` | partial text | R9G48A | 70.6 |
| `Java SE 8` | exact+cleaned | Oracle JDK, 8 | 98 |

## Known issues

1. **Partial text has no minimum score.** `Splunk Enterprise 9` → `R9G48A` at 70.6, below the review threshold. Many HPE names tie on coverage; the winner is chosen by sort order.
2. **Token-based with no vendor** can accept a bare model number. `Blade HS23` → the bare `hs23` name at 90.6, with no anchor cap applied.
3. **Version fallback is silent.** `Elasticsearh 8.1` gets version `8.19` via the latest same-major cycle, and the output does not show that it was ambiguous.
4. **Exact name ignores vendor conflicts.** A wrong vendor on an exact match still scores 98. Open decision: add a penalty (would also block legitimate matches where the CMDB vendor is wrong), or keep as is.

## Notebook run results (5,000 CMDB rows)

- Normalization changed cells: vendor 42.9%, product 17.7%, version 19.4%, all cells 26.7%.
- Matched: vendor 71.6%, product 90.9%, version 79.5%.
- Average confidence on matched rows: 97.0. Exact 97.6, exact+cleaned 97.8.
- Method counts: exact 3,105; exact+cleaned 593; distro 417; fuzzy 359; tokens 63; substring 9; none 454.
- EoL date filled on 64.6% of rows; 88.6% of matched products have an EOL date.
- Catalog completeness: 43.1% of all EoX cells filled; 95.9% of rows have at least one date.

## Catalog overlap (measured this session)

| Measure | Result |
|---|---|
| Products whose normalized name is shared with another product | 15.6% (4,640 of 29,651) |
| Products whose name is used by a different vendor | 0.4% (127) |
| Catalog rows whose name maps to more than one product ID | 12.3% (6,398 of 51,855) |
| Catalog rows whose vendor|product|version maps to more than one product ID | 2.6% (1,338) |
| Rows whose vendor|product|version repeats in another row | 2.8% (1,440) |
| Duplicate product ID + version rows | 0 |
| Rows with empty version | 0 |

Most name overlap is within one vendor and comes from family names (for example Cisco "UCS C Series Rack Servers", 274 products), not true duplicates.

## Deliverables created

- `reports/itcomp_matching_engine.pptx`: one 16:9 slide summarizing normalization and matching with examples. Not visually checked (no LibreOffice in the environment). `reports/` is git-ignored.
- `notebooks/README_matching.md`: readable rules, scoring, version rules, worked examples and known issues. Alias step removed.
- This file, `SESSION_CONTEXT.md`.

No code was changed in the notebook. Nothing was committed or pushed.

## Environment notes

- `python-pptx` was installed with pip for the slide. It is not in `notebooks/requirements-notebook.txt`.
- To re-run notebook functions outside Jupyter, execute the code cells in order (cells 1, 4, 7, 10, 12, 14, 16, 18 hold the definitions) and call `normalize_step`, `match_step` and `enrich_step`.

## Open decisions for the next session

1. Add a vendor-conflict penalty to exact name matches?
2. Add a minimum score (for example 85) to the partial-text method?
3. Require a vendor match, or a lower cap, for bare-model token matches?
4. Flag `major-ambiguous` version matches in the output?
5. Remove the empty alias step from the notebook code, or keep it for future use?
