# Known issues

State of `uv run python -m pipeline check` after a clean `pipeline build --force --offline`
(2026-11-25): **67 pass, 1 warn, 0 fail.**

## Remaining WARNs (justified)

### `lens veterans: 92.8% of … Canadian land cells are null (warn above 5%)`

Census 2021 veteran counts (98-10-0142/-0145) are published for CMAs/CAs, not for census divisions. The lens therefore
assigns a value only to census divisions whose 2021 population is ≥ 50 % inside a CMA/CA with veteran data; the rest of
the (mostly empty, northern) land is null by design rather than imputed. The 5 % threshold is inherited from usaciv,
where the ACS covers every county. By population the lens covers the large majority of Canadians. Not fixed: a CD-level
veteran count is not available as open data; inventing one would violate the "label estimates / no fabrication" rule.

### Partial-coverage lenses (reported as NOTE, not WARN)

`veterans`, `crime`, `rent_2br`, `vacancy`, `starts` (published for CMAs/CAs only) and `farm_area`, `farm_type`
(Census of Agriculture: CDs with no farms or suppressed data are null, never 0) carry `"coverage"` in lenses.json, so
`pipeline check` reports their null share as a NOTE. Blanks are by design, not imputed.

## CIHI data: licence, opt-in build flag, how to request permission

CIHI's Terms of Use allow free use for education and non-commercial research, **but "you may not incorporate CIHI
Materials into … software applications of any kind without CIHI's express prior written authorization"**, and they
forbid recalculating CIHI data or substituting modified CIHI material (`research/interim/cihi_terms.md`). canciv
therefore:

- builds CIHI values (physicians, nurses, surgical wait times, health spending) **only on request**: env
  `CANCIV_CIHI=1` or `uv run python -m pipeline build --with-cihi`. Default builds contain no CIHI data
  (`web/data/cihi.json` is deleted, `living.json` has `cihi: false`, `ca_cihi` is not cited in sources.json);
- **never ships CIHI data in `pipeline package`** (`canciv.zip` and the bundled source zip), even from a flagged build
  (test: `tests/test_living.py::PackageNoCihiTest`);
- when the flag is on, shows the credit "Source: Canadian Institute for Health Information (CIHI)." plus the licensor
  credit for physician data (Scott's Medical Database, CIHI, raw data provided by OMP © Canadian Medical Directory)
  and the rule that values are reproduced as published, not modified or recalculated. Values are copied exactly from
  CIHI's XLSX tables; no CIHI-derived indicator is computed (e.g. nurse types are not summed).

**To request permission:** email **copyright@cihi.ca** describing canciv (non-commercial, educational, open-source web
app), the CIHI tables used (list in `research/interim/cihi_terms.md`), how values are displayed and credited, and that
the data are not modified. Only after written authorization should CIHI data be included in a public package (and
`package.py`'s strip step changed deliberately).

## Low income, housing, health-region joins (labelled limitations)

- Low income (LIM-AT) 2020 is depressed by pandemic transfers (Canada 11.1 % vs 14.4 % in 2015); every display labels
  it and shows 2015 beside it. CMAs have no published LIM-AT in 98-10-0103: a CMA shows its largest municipality.
- CMHC rents/vacancy/starts are keyed on 2011 geography. `build/housing_xwalk.py` maps them explicitly to 2021 codes
  (same code + same name, or a hand-checked rename/recode). Unmatched and dropped (listed in `living.json` crosswalk and
  in the `pipeline check` NOTE): CAs 005 Bay Roberts, 446 La Tuque, 459 Saint-Jean-sur-Richelieu, 557 Leamington,
  584 Temiskaming Shores, 845 Cold Lake; CSDs 3501011 St. Andrews and 3532038 Kings Subdivision (bare codes of
  unstated vintage that now belong to other municipalities). Belleville (2011) → Belleville - Quinte West (2021) and
  West Hants MD → West Hants Regional Municipality are mapped with a note: their areas changed.
- Life expectancy / premature mortality are published by health region: CDs and municipalities get their region via
  the approximate name/geography lookup in `build/lenses.py` (2023 regions); labelled "approximate" everywhere.
- Starts per 1,000 and government-finance per-capita values are computed in canciv (labelled), from published counts.

## Other caveats (no check line)

- `ca_ports`: tonnages are a hand transcription of Transport Canada Table M17 (the TC data hub was unreachable);
  mixed years (2022 all ports, 2023–24 preliminary for the nine largest). Cited as `repo:pipeline/sources/data/ca_ports.csv`.
- `ca_military`: DND publishes no base geodata; bases are DND's named list placed at Wikidata coordinates (vendored
  `ca_bases.csv`), provincial spending/personnel scraped from the CAF Footprint page (fallback `ca_dnd_footprint.csv`).
- Large StatCan tables are filtered at fetch time into `<pid>-filtered.csv.gz` and the zip is deleted; `sources.json`
  cites the original zip's manifest entry (URL + SHA-256 of the zip as downloaded).
- `check.py` still uses some usaciv vocabulary in identifiers (`county`, `state`, `cbsa`) — these are CDs, provinces and
  CMAs/CAs (see README "Geography").

## Audit follow-ups left as labelled limitations

- Airports: passenger counts are StatCan's (enplaned + deplaned), ~3–4% below airport-authority totals (different
  scope, e.g. YYZ 46.0 M vs 47.3 M in 2025). Labelled in the UI; numbers not adjusted.
- Ottawa: its banner/anchor hex (cell 15079) is shaded QC (Gatineau CD owns it). City, banner colour, panels and the
  uOttawa wonder are attributed to ON via the city `state` field / source province; hex shading is unchanged.
- DND: provincial figures are the CAF-footprint "Defence Economic Presence" (FY not stated, likely 2023-24) and
  exclude NCR/unallocated/overseas spending ($21.1 B); the department total ($33.47 B, 2023-24 DRR) is shown
  separately, not reconciled.
- Population: provinces now use the January subprovincial release (17-10-0152), not the later September 17-10-0005
  revision, so province 2025 figures are ~0.1% off the newest provincial estimates (by design: consistency with CMAs).
  Quarterly series (17-10-0009) remain the latest quarterly release. City `employed` remains Census 2021.
- Tri-Agency: fiscal years are mixed (NSERC FY2025, SSHRC FY2024, CIHR 2025-26), stated in the UI. Tri-agency
  programmes in SSHRC's file are split out (`tips_cad`); totals still include them.
- Billion-dollar disasters: CDD only (ends 2022); 2023 wildfires, 2024 Jasper fire / Calgary hail absent. Labelled.
- Wildfire: NFDB has no records 1931–1945 (null); charts start at 1946. Early decades still under-counted.
- Home value: no open CD/CMA dwelling-value source is used; `home_value` stays null and is hidden in the UI.
