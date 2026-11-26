# CIHI terms of use — what they require (read 2026-11-26)

Source: https://www.cihi.ca/en/terms-of-use (redirects to https://www.cihi.ca/en/about-cihi/terms-of-use).
Context: user override — canciv is non-commercial/educational, so CIHI data is allowed. These are the actual terms:

## Verbatim key clauses
- "You may freely use and reproduce CIHI Materials for the purposes of education, non-commercial research, internal
  reference and private study. You are not permitted, however, to make any commercial use of CIHI Materials without
  CIHI's express prior written authorization."
- "**Additionally, you may not incorporate CIHI Materials into commercial textbooks or into software applications of any
  kind without CIHI's express prior written authorization**, nor may you use CIHI Materials in any way that could
  reasonably be seen as competing with CIHI."
- "You may not interfere with anyone else's access to or use of CIHI Materials, sell CIHI Materials, or substitute or
  attempt to substitute modified CIHI Materials for the originals on the Website."
- "You must credit CIHI as the source of any CIHI Materials you use or reproduce in a document or other work that will or
  may be distributed to others. If those CIHI Materials contain elements CIHI licensed from its licensors, you must
  likewise credit those licensors. Additionally, you must not remove or conceal any copyright notice or acknowledgement…"
- Acceptable use: may not "Recalculate, reverse engineer or otherwise attempt to reproduce or assist others to reproduce
  any part of the Website, CIHI Services or CIHI Materials, unless otherwise permitted in writing by CIHI."
- Permission requests: copyright@cihi.ca. Terms may change without notice; governed by Ontario law.

## What this means for canciv (flag to the user)
1. **Non-commercial only** — OK under the user's stated use.
2. **"Software applications of any kind" needs prior written authorization.** canciv is a web app/game; embedding CIHI
   numbers in it is, on a plain reading, *not* covered by the free-use grant even if non-commercial. Recommendation:
   email copyright@cihi.ca before shipping CIHI-derived values in `web/data`, or keep CIHI in a clearly separated,
   optional layer. The source module only downloads and parses — the decision belongs to the builder/web wiring step.
3. **Attribution required**: "Source: Canadian Institute for Health Information (CIHI)." Physician tables also credit
   "Scott's Medical Database, CIHI, with raw data provided by OMP (© 2026 Canadian Medical Directory)" — the licensor
   credit must be carried too. Several tables also cite Statistics Canada population estimates.
4. **No recalculation / no substituted modified materials**: show CIHI values as published (the module copies them
   verbatim; it does not recompute CIHI indicators). Avoid presenting derived numbers as CIHI's.
5. **Redistribution**: the canciv zip/package (`pipeline package`) bundles `web/data` — redistributing CIHI-derived JSON
   in a public package is further than "reproduce in a document"; covered only if (2) is resolved. Raw XLSX files are
   not vendored in git (they download directly; data/raw is gitignored).
6. Not an open licence → must not be described as OGL/open in the Almanac. `SourceInfo.license` carries the summary.

## Files used (direct XLSX downloads, no JS/login; not vendored)
| file | url | bytes | retrieved | sha256 |
|---|---|---|---|---|
| dad-hmdb-childbirth-2024-2025-data-tables-en.xlsx | `https://www.cihi.ca/sites/default/files/document/dad-hmdb-childbirth-2024-2025-data-tables-en.xlsx` | 282,918 | 2026-11-26 | `12aa6336cf9e4d88d90bdd7b7213b13f4283011ace00f09ca221af9037b85f26` |
| emergency-department-visits-apr-2025-mar-2026-data-tables-en.xlsx | `https://www.cihi.ca/sites/default/files/document/emergency-department-visits-apr-2025-mar-2026-data-tables-en.xlsx` | 117,140 | 2026-11-26 | `b18c25a98ee18b3aed4c3964defbad6ee9bf089dc66a481932fc8da409729a89` |
| hospital-beds-2024-2025-data-tables-en.xlsx | `https://www.cihi.ca/sites/default/files/document/hospital-beds-2024-2025-data-tables-en.xlsx` | 181,530 | 2026-11-26 | `76432aecfd27ac9b7c8a48d17e1b0f4c82ab44ced7854a16b4ec7005cbd685e3` |
| nhex-series-b-2026-en.xlsx | `https://www.cihi.ca/sites/default/files/document/nhex-series-b-2026-en.xlsx` | 1,394,915 | 2026-11-26 | `34acd04e1daa6584c8ea3f2419c5710748ce775117a7544d14284490226d6c35` |
| nursing-in-canada-2016-2025-data-tables-en.xlsx | `https://www.cihi.ca/sites/default/files/document/nursing-in-canada-2016-2025-data-tables-en.xlsx` | 890,046 | 2026-11-26 | `be8d62a7c7581028dfa559223626364d9706ef87cb2aad7c2c2f64488d5140bc` |
| supply-distribution-migration-physicians-in-canada-2025-data-tables-en.xlsx | `https://www.cihi.ca/sites/default/files/document/supply-distribution-migration-physicians-in-canada-2025-data-tables-en.xlsx` | 1,570,061 | 2026-11-26 | `20e45a75a970d228bde72dfec2ddea93b1590b8abc6c03c48cbdf8b8d27a7159` |
| wait-times-priority-province-canada-2008-2025-data-tables-en.xlsx | `https://www.cihi.ca/sites/default/files/document/wait-times-priority-province-canada-2008-2025-data-tables-en.xlsx` | 896,423 | 2026-11-26 | `5aebead2a92c3e06ce8eca2f9f83ff370a8f78ea27fccd1cf932e3bc9f0859e5` |
