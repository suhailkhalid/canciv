# Data licences and attributions

The code is MIT (see `LICENSE`). The built data in `web/data/` is derived from the sources below and stays under
their licences. Per-source details (URLs, retrieval dates, SHA-256): `web/data/sources.json`, `docs/DATA_SOURCES.md`.

## Statistics Canada — Statistics Canada Open Licence
Source: Statistics Canada (Census of Population 2021, Census of Agriculture 2021, population estimates and
projections, Labour Force Survey, GDP tables, Canadian Business Counts, CCHS, vital statistics, government finance,
crime, housing tables republished from CMHC, boundary files). Reproduced and distributed on an "as is" basis with
the permission of Statistics Canada. https://www.statcan.gc.ca/en/reference/licence
Values shown here are adapted; GDP below the province level is a canciv **estimate**, not a Statistics Canada figure.
This does not constitute an endorsement by Statistics Canada of this product.

## Government of Canada — Open Government Licence – Canada
Contains information licensed under the Open Government Licence – Canada
(https://open.canada.ca/en/open-government-licence-canada): Natural Resources Canada (land cover, Atlas of Canada
roads/rail, mines map 900A, power plants/NACEI, geographical names, Aboriginal lands, National Fire Database),
Parks Canada, Public Safety Canada (Canadian Disaster Database), Transport Canada, Immigration, Refugees and
Citizenship Canada, Department of National Defence, Environment and Climate Change Canada (water levels, ice,
Areas of Concern), Indigenous Services Canada, NSERC/SSHRC/CIHR.

## Government of Alberta — Open Government Licence – Alberta
Contains information licensed under the Open Government Licence – Alberta (oil sands areas).

## Bank of Canada
Policy-rate and exchange data used by the experimental Play mode, under the Bank of Canada terms of use
(https://www.bankofcanada.ca/terms/), with attribution.

## Wikidata — CC0 1.0
Coordinates for historic sites, universities and bases from Wikidata (https://www.wikidata.org), CC0.

## Public domain
NOAA NCEI ETOPO1 relief and NOAA GLERL Great Lakes data (U.S. Government works); Natural Earth
(https://www.naturalearthdata.com); OurAirports (fallback airport locations); US Army Corps of Engineers Great Lakes
data (coordinated with Fisheries and Oceans Canada / CHS).

## SimGrammar — CC BY 4.0
`pipeline/vendor/simgrammar/subset.json`: mechanic definitions © SimGrammar contributors
(https://github.com/yoheinakajima/simgrammar), CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), modified.

## Not included: CIHI
Canadian Institute for Health Information data are **not** open: CIHI's terms require written authorization to
include CIHI material in software. This repository contains no CIHI data. The pipeline keeps an opt-in
`--with-cihi` flag for private local builds only; do not redistribute its output.

## OpenStreetMap
No OpenStreetMap data is used.
