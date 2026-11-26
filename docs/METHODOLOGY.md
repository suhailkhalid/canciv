# Methodology

## Hexes
The map is Canada Albers equal-area (standard parallels 50°N and 70°N, origin 40°N 96°W) on a sphere, tiled with
25 km pointy-top hexes (`pipeline/core/hexgrid.py`, mirrored in `web/js`). Each land cell gets an owner province,
a census division (CDUID) and, where it falls inside one, a CMA/CA (CMAUID). Terrain comes from ETOPO1 relief and
the 2020 Land Cover of Canada (NALCMS); water from StatCan boundaries and Natural Earth.

## Joins
Everything joins by StatCan code, never by name: PRUID (2 digits), CDUID (4), CMAUID (3), CSDUID (7), 2021
geography. Point features (plants, mines, ports, bases, parks, sites) are projected and dropped into their cell.
Census-division values are spread to the cells of that division for lenses.

## GDP estimates
StatCan publishes GDP by industry only for provinces and total GDP for the 41 CMAs. canciv shares each province ×
sector total out to census subdivisions with an employment key (Census 2021 workers by industry blended with business
counts), then rakes (IPF) so every published CMA total and every province × sector total match exactly. Sub-provincial
GDP is therefore an **estimate** and is labelled as one everywhere (`pipeline/build/gdp_estimate.py`).

## Trust levels
- **Official**: a published figure copied as-is (census counts, LFS, provincial GDP, population estimates).
- **Derived**: arithmetic on official figures (per-capita rates, shares, location quotients).
- **Estimated**: modelled values (sub-provincial GDP, jobs from business-count size bands); flagged "est." in the UI.
- **Missing** values stay null and are shown as missing; nothing is imputed silently.
Every value traces to `web/data/sources.json` (URL, retrieval date, SHA-256), shown in the in-app Almanac.

## Play mode (experimental)
An optional policy simulator (`web/js/sim/`, `web/data/sim/`) projects federal/provincial/municipal policy levers as
deltas against official baselines with uncertainty bands. It is hidden by default; enable with `?play=1`. Backtest
notes: `docs/research/sim_backtest.md`. Treat its outputs as illustrative, not forecasts.
