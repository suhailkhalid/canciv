# 09 — Great Lakes & Hudson Bay data (inventory, ingest, UI proposal)

Researched 2026-11-26. "Verified" = URL fetched from this machine (or via browser where canada.ca times out) and values spot-checked; see `research/interim/ca_water_*.md` for the spot-check tables.

## Ingested (6 source modules, `pipeline/sources/ca_water_*.py`)

| rank | source id | what | publisher / licence | geography | vintage | size |
|---|---|---|---|---|---|---|
| 1 | `ca_water_levels` | monthly lake-wide mean levels 1918→2026-11, long-term monthly mean, monthly record hi/lo, chart datum | NOAA GLERL dashboard (coordinated USACE+CHS) — US public domain | 5 lakes (Sup, Mich-Huron, St. Clair, Erie, Ont) | through 2026-11 (last month provisional) | 25 × <11 kB |
| 2 | `ca_water_ice` | annual max ice cover % + date, 1973→2026 | NOAA GLERL GLICD — public domain | 5 lakes + basin | winter 2025-26 | 2 × 5 kB |
| 3 | `ca_water_aoc` | 17 Canadian/binational AOCs: status (listed / in recovery / restored), 121 BUIs with restoration year; label points from CGNDB | ECCC/Canada Water Agency CESI 2025 — OGL-Canada; CGNDB (NRCan) — OGL | points (17) | status 2025-03-31 | 2 vendored CSVs 13 kB + 17 small JSON |
| 4 | `ca_water_hudson_rivers` | monthly mean discharge, 14 rivers to Hudson/James Bay | ECCC Water Survey (HYDAT via GeoMet API) — OGL-Canada | gauge points | to 2023–2026 per station | ~1 MB |
| 5 | `ca_water_hab` | Lake Erie cyanobacteria bloom severity index + peak area/date, 2000→2025 | NOAA NCCOS — public domain | Lake Erie (western basin) | 2025 season (re-curated series) | 20 kB xlsx |
| 6 | `ca_water_seaway` | Seaway cargo, Mt, Montreal–Lake Ontario & Welland sections 2010→2024 | Transport Canada TDIH table M14 — OGL-Canada | 2 canal sections | 2024 | 38 kB html |

All processed cleanly (`uv run python -m pipeline fetch|process <id>`). Nulls left null; derived numbers (record month, long-term means, annual river means) are computed by canciv and labelled as such in SourceInfo.

Key numbers: Ontario all-time high 75.91 m (Jun 2019); Mich-Huron low 175.57 m (Jan 2013); basin ice max 2024 = 16.0 % (record low), 2026 = 58.3 %; HAB worst 2011 (SI 10), 2025 SI 2.4; AOCs 12 listed / 2 in recovery / 3 restored, 76 of 121 BUIs restored; Seaway 2024: 29.8 Mt (MLO), 26.6 Mt (Welland).

## Rest of the inventory (not ingested)

| # | candidate | publisher / licence | URL (checked?) | why not now / use |
|---|---|---|---|---|
| 2a | Great Lakes open-water surveillance (TP, nutrients, chl-a; ship cruises 1960s→) | ECCC — OGL | open.canada.ca dataset 4497ebe5-… ; ECCC catalogue `data-donnees.az.ec.gc.ca/.../great-lakes-water-quality-monitoring-and-surveillance-data` (found via search; data catalogue is a JS app; open.canada.ca API returns "Request Rejected" from this host) | **Next best ingest.** Large station×parameter CSVs per lake; needs per-lake/year aggregation (e.g. spring TP lake mean). Water-quality lens on lake hexes. |
| 2b | Fish Contaminants Monitoring & Surveillance (PCBs, Hg in lake trout/walleye) | ECCC — OGL | open.canada.ca e4fdb62d-… (search) | good for a lake tooltip trend; not fetched (canada.ca access issue). |
| 2c | Provincial (Stream) Water Quality Monitoring Network | Ontario MECP — OGL-Ontario | data.ontario.ca (not checked) | river not lake; large. Later. |
| 2d | Guide to Eating Ontario Fish | Ontario — OGL-Ontario (dataset exists on data.ontario.ca; not checked) | — | advisory table per waterbody/species; complex, many inland lakes. Later. |
| 2e | Microplastics | — | no systematic open time series found | rejected. |
| 2f | Great Lakes Nearshore Waters Assessment | ECCC — OGL | open.canada.ca e6c795b6-… (search) | polygons of nearshore status; candidate for a lens. |
| 3b | US AOCs (EPA) | US EPA — public domain | not checked | would add 25 US AOCs; Canada-focused app → optional. |
| 4 | Beach water quality | City of Toronto Open Data (Toronto Beaches Water Quality, OGL-Toronto) | open.toronto.ca (search only) | point E. coli daily; city-only. Swim Guide is not open → rejected. |
| 5 | Great Lakes Regional Water Use Database | Great Lakes Commission | waterusedata.glc.org (search only) | **licence not stated as open — not verified**; withdrawals by sector/jurisdiction annual reports (PDF). Needs licence check before use. |
| 6a | GL–St. Lawrence hydro stations | NACEI via existing `ca_power_plants` | already ingested | Sir Adam Beck 2 (1,499 MW), R.H. Saunders (1,045 MW), Beauharnois, Les Cèdres, Carillon present — builder can filter by proximity. No ingest needed. |
| 6b | OPG / Hydro-Québec per-station annual generation | OPG, HQ annual reports | — | not open-licensed data tables; rejected. |
| 6c | Niagara diversion flows (1950 Treaty) | IJC International Niagara Board of Control semi-annual reports | ijc.org PDFs (search) | PDF narrative/tables only; no open dataset → rejected (cite as text). |
| 7b | Hudson Bay sea ice (regional extent, breakup/freeze-up) | Canadian Ice Service charts (SIGRID-3, NSIDC G02171; CIS licence = OGL) ; NSIDC Sea Ice Index has no Hudson Bay region | nsidc.org/data/g02171 (search) | Weekly charts → would need polygon processing (stdlib shapefile parse of hundreds of charts) to derive breakup/freeze-up; feasible but heavy. **Next after 2a.** CIS "Ice Graph" regional series is the simpler target if downloadable. |
| 8b | Port of Churchill traffic | Arctic Gateway Group (private) | — | no open series; rejected. TC TDIH may have port tonnage tables — check. |
| 8c | Marine protected areas (Hudson Bay) | DFO / CPCAD — OGL | — | already covered by parks/protected-area work (CPCAD) if ingested; check `ca_parks`. |
| 8d | Polar bear subpopulation status | ECCC/Polar Bear Technical Committee | — | small status table (Western Hudson Bay, Southern Hudson Bay, Foxe Basin); licence/format unverified. Hand-vendored table possible later. |
| 9b | SLSMC traffic reports 1959→ | SLSMC | greatlakes-seaway.com PDFs | no open licence → rejected (TC M14 used). |

### "Hydrogen power"
Interpreted as **hydroelectric** (Niagara/Sir Adam Beck, Moses-Saunders, Beauharnois) — already in `ca_power_plants`. Actual hydrogen: Air Liquide's 20 MW PEM electrolyser at Bécancour, QC (on the St. Lawrence, opened 2021, Hydro-Québec power) and Atura Power's proposed 20 MW Niagara Hydrogen Centre beside Sir Adam Beck. Neither publishes how much lake/river water it uses, and no open dataset exists → nothing to ingest; mention as text only.

## Proposed UI integration (for builder/web owners)
1. **Lakes advisor** (new panel): per-lake card — current level vs long-term monthly mean (`ca_water_levels.latest.vs_lt_mean_m`), sparkline 1918→ (annual), record high/low with month; last winter's max ice vs mean (`ca_water_ice`); Erie card adds HAB severity bar chart (`ca_water_hab`); Seaway tonnage line (`ca_water_seaway`).
2. **Lake tooltips** on Great Lakes water hexes: name, level & anomaly, last max ice %, AOC count on that lake.
3. **AOC markers** (`ca_water_aoc`): colour by `status_key` (red listed / amber in recovery / green restored); popup lists BUIs with restored year. Note "label point, not boundary".
4. **Ice-cover timeline**: slider 1973→2026 tinting each lake by max ice %.
5. **Hudson Bay panel**: river inflow bars (mean annual m³/s) at gauge points, monthly hydrograph on click; flag regulated rivers (Nelson, Churchill, La Grande).
6. Water-quality lens: wait for 2a (open-water TP / chl-a).

## Issues
- canada.ca (incl. CESI CSVs) times out from the pipeline host → AOC CSVs vendored (sha256 in `research/interim/ca_water_aoc.md`); open.canada.ca CKAN API returns "Request Rejected".
- GLERL lakewide files mislabel every lake as "Lake Erie" in the header (values correct).
- NCCOS HAB series was re-curated; older press figures differ.
