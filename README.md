# canciv: Canada as a strategy game, built from open data

**Live: [icy-water-0ee972b0f.5.azurestaticapps.net](https://icy-water-0ee972b0f.5.azurestaticapps.net)**

![Canada drawn as a 4X strategy map: painted hex terrain, provinces and city banners](docs/img/canciv.jpg)

A visualizer (not a game) that draws **real Canada** like a turn-based strategy map. Hex terrain comes from
elevation and land cover; cities (StatCan CMAs/CAs) carry yield banners built from GDP and jobs; resources are real
power plants, mines and oil and gas plays. Every number traces back to an open source listed in the in-app
**Almanac**.

canciv is a Canadian port of **[usaciv](https://karpathy.ai/usaciv)** by **Andrej Karpathy** (MIT). The renderer,
art, UI and pipeline architecture are his; this fork swaps the geography and data for Canadian ones and adds a few
Canadian views. All credit for the original design goes to usaciv.

**Trailer** (30 s, sound on 🔊; rendered in-browser with `web/dev/trailer.html`):

https://github.com/user-attachments/assets/a9eae832-5c32-409c-aa7d-d36e6aa504b3

<table>
  <tr>
    <td><img src="docs/img/canciv_city.jpg" alt="Toronto selected: yields, amenities and districts"></td>
    <td><img src="docs/img/canciv_lakes.jpg" alt="Lakes & Bays advisor: Great Lakes levels since 1918"></td>
  </tr>
  <tr>
    <td colspan="2"><img src="docs/img/canciv_migration.jpg" alt="Migration view: permanent residents vs the Levels Plan"></td>
  </tr>
</table>

## What's in it
- **Map**: 25 km hexes on Canada Albers, provinces/territories, census divisions, 152 CMAs/CAs, municipalities.
- **Lenses**: income, low income, growth, immigrants, rent, crime, life expectancy, faith, land cover and more.
- **City View**: citizens, districts from industry specialisation, GDP by industry (estimated), housing.
- **Councils (Advisors)**: Economy, People, Prosperity & Housing, Health, Energy, Military, Commerce, Culture,
  Knowledge, Land, Lakes & Bays, plus an Explorer table/scatter.
- **Codex**: a glossary of Canadian government, fiscal and policy terms, with sources.
- **Migration**: permanent and temporary residents 2021→2026 vs the Immigration Levels Plan.
- **Great Lakes**: lake levels since 1918, ice cover, Lake Erie blooms, Areas of Concern, Seaway, Hudson Bay rivers.
- **Play mode (experimental, off by default)**: a policy simulator for Prime Minister / Mayor. Enable with `?play=1`.
- Dev pages: art gallery `/dev/art.html`, trailer maker `/dev/trailer.html`.

## Run it
You need [uv](https://docs.astral.sh/uv/). The built data (`web/data/`, ~8 MB) is included.

```sh
uv run python -m pipeline serve            # http://127.0.0.1:8765  (--port to change)
```

`web/` is a plain static site (ES modules, Canvas 2D, no build step), deployable to any static host.

## Rebuild the data
```sh
uv run python -m pipeline all              # download (cached in data/raw) → process → build → check
uv run python -m pipeline all --offline    # rebuild from the local cache only
uv run python -m pipeline check            # validate web/data
uv run python scripts/data_sources.py      # regenerate docs/DATA_SOURCES.md
```
The pipeline is Python standard library only and needs no API keys. `--with-cihi` adds CIHI health-system tables for
private local use only: CIHI's terms forbid redistributing them in software, so they are not in this repo.

## Tests
```sh
scripts/check.sh    # pipeline check + Python tests + Node sim tests + engine regression scripts (needs node ≥ 20)
```

## Docs
[METHODOLOGY](docs/METHODOLOGY.md) · [DATA_SOURCES](docs/DATA_SOURCES.md) · [KNOWN_ISSUES](docs/KNOWN_ISSUES.md) ·
[DATA_CONTRACTS](docs/DATA_CONTRACTS.md) · research notes in [docs/research](docs/research)

## Licence
Code: MIT (`LICENSE`), Karpathy's original copyright kept. Data: Statistics Canada Open Licence, Open Government
Licence – Canada, CC0 (Wikidata), public domain (NOAA, Natural Earth) and others; attributions in
[DATA_LICENSES.md](DATA_LICENSES.md). This product is not endorsed by Statistics Canada or any data publisher.
