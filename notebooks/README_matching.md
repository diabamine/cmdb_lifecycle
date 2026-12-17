# Matching rules and scoring

Pipeline: **normalize** the CMDB text → **match** it to a catalog product, then its version → **enrich** with end-of-life dates.

## How confident is a match?

Every match gets a confidence score from 0 to 100:

- **90 or more:** accepted automatically
- **85 to 89:** sent to a person for review
- **Below 85:** not matched

## Match order

The first method that gives a trusted answer wins:

1. **Package:** a package version such as `.el7` points to that Linux distribution's lifecycle.
2. **Exact name:** the name equals a catalog name, either as written or after cleaning.
3. **Fuzzy match:** the name is similar to a catalog name (for example, a typo).
4. **Token-based match:** the name contains the rare words of a catalog name.
5. **Partial text:** the name is a piece of a catalog name. Always sent to review.

## How the score is set

Each method starts from a base score, then adjusts it.

- **Exact name:** 98 for one product, 93 when several products share the name.
- **Fuzzy match:**
  - Base: similarity of the two spellings, 0 to 100.
  - Minus a short-name penalty: 0, 8 or 15 points.
  - Plus or minus the vendor adjustment.
  - Model numbers must agree.
- **Token-based match:**
  - Base: 100 × the share of the catalog name's words found in the CMDB name. Rare words count more.
  - Minus 25 × the share of the CMDB name's words the catalog name does not explain.
  - Plus or minus the vendor adjustment.
  - A match that agrees on both the model number and the rarest word is capped at 89, so it is reviewed rather than accepted automatically.
- **Partial text:** base 100 × coverage (the share of the cleaned name found in the catalog name), capped at 89. No vendor adjustment.
- **Vendor adjustment:** a matching vendor adds 4 points, a conflicting vendor removes 6, and no vendor changes nothing.
- **Display cap:** no score is shown above 97.

## Version

1. Use the release cycle with the same name.
2. Otherwise use the closest cycle that shares the leading numbers (`3.11.4` → `3.11` → `3`).
3. Otherwise use the latest cycle with the same major version, and flag it as ambiguous.
4. If the catalog lists only some versions, do not guess.

## Worked examples

**Fuzzy match: `Elasticsearh 8.1` → Elasticsearch, 96**

1. The name is cleaned to `elasticsearh`, with the version `8.1` removed.
2. The closest catalog name is `elasticsearch`.
3. Base: similarity of the two spellings is 2 × 12 ÷ (12 + 13) = 96.
4. Short-name penalty: 0, since both names are long and close in length.
5. Vendor adjustment: 0, since no vendor was given.
6. Result: 96 − 0 + 0 = 96, accepted.

**Token-based match: `Blade HS23` → BladeCenter HS23, 90.6**

Two catalog names pass the checks:

| Catalog name | Base (100 × share found) | Penalty (25 × share not explained) | Anchored | Score |
|---|---|---|---|---|
| `bladecenter hs23` | 100 | 0 (no words unexplained) | yes | 100, capped at 89 |
| `hs23` | 100 | 25 × 0.377 = 9.4 (`blade`, 37.7% of the weight) | no | 100 − 9.4 = 90.6 |

The bare name `hs23` wins at 90.6 and is accepted. Its only penalty is for the unexplained word `blade`, and the anchor cap does not apply to it.

**Partial text: `Splunk Enterprise 9` → R9G48A, 70.6**

1. The cleaned name is `splunkenterprise9`, 17 characters.
2. The number 9 must appear in the catalog name.
3. Coverage: 12 of 17 characters found = 0.706.
4. Base: 100 × 0.706 = 70.6, returned even though it is below 85.
5. Many HPE names tie at this coverage. The winner is chosen by sort order, not by fit.

## Known issues

- The partial-text method has no minimum score, so `Splunk Enterprise 9` matches `R9G48A` at 70.6.
- Without a vendor, a bare model number can be accepted, so `Blade HS23` matches at 90.6.
