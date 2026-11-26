"""Canada's 17 Great Lakes Areas of Concern (AOCs): status and beneficial-use impairments (BUIs), as points.

Data: Canadian Environmental Sustainability Indicators (CESI) "Restoring the Great Lakes Areas of Concern" 2025:
  1_Status_EN.csv    17 AOCs: lake, name, assessment year(s), status as of 2025-03-31
                     ("Area of Concern" | "Area of Concern in Recovery" | "Restored Area of Concern")
  2_Progress_EN.csv  one row per originally impaired beneficial use: category, BUI, Impaired|Restored, year restored
canada.ca times out from the pipeline host, so both files are vendored byte-for-byte (cp1252) in
pipeline/sources/data/ca_water_aoc_*.csv (fetched 2026-11-26 through a browser; sha256 in the manifest);
fetch() tries canada.ca first and refreshes them when it answers.
Points: ECCC publishes no AOC geometry as open data, so each AOC is anchored on an official Canadian Geographical
Names (CGNDB) feature fetched live from geogratis (the named harbour/bay/river; for "Toronto and Region" the City
of Toronto, for Cornwall/Akwesasne the City of Cornwall, for Spanish Harbour the community of Spanish, for Port
Hope Harbour the town of Port Hope). These are label points, not AOC boundaries.
Interim: {aocs: [{id, name, lake, binational, status, status_key, assessed, lat, lon, cgndb, anchor,
          buis: [{category, use, status, year}], n_impaired, n_restored}], totals}
"""

from __future__ import annotations

import csv
import io
import json
import re
import urllib.request
from pathlib import Path

from ..core.fetch import _urlopen
from ..core.source import Source, SourceInfo
from ._ca_util import cite_vendored

DATA = Path(__file__).resolve().parent / "data"
CESI = ("https://www.canada.ca/content/dam/eccc/documents/csv/cesindicators/"
        "restoring-the-great-lakes-areas-of-concern/2025/")
PAGE = ("https://www.canada.ca/en/environment-climate-change/services/environmental-indicators/"
        "restoring-great-lakes-areas-concern.html")
CSVS = {"1_Status_EN.csv": DATA / "ca_water_aoc_1_status_en.csv", "2_Progress_EN.csv": DATA / "ca_water_aoc_2_progress_en.csv"}
VENDORED = "2026-11-26"
GEONAME = "https://geogratis.gc.ca/services/geoname/en/geonames/{}.json"
# AOC -> (CGNDB key, what the anchor is)
ANCHOR = {
    "Thunder Bay": ("FCWFZ", "Thunder Bay (bay)"), "Nipigon Bay": ("FEAOR", "Nipigon Bay"),
    "Jackfish Bay": ("FBQYJ", "Jackfish Bay"), "Peninsula Harbour": ("FDLHT", "Peninsula Harbour"),
    "St. Marys River": ("FDTBK", "St. Marys River"), "Spanish Harbour": ("FCQVZ", "Spanish (community)"),
    "Severn Sound": ("FDXBU", "Severn Sound"), "Collingwood Harbour": ("FASGV", "Collingwood Harbour"),
    "St. Clair River": ("FECEZ", "St. Clair River"), "Detroit River": ("FAWPS", "Detroit River"),
    "Wheatley Harbour": ("FAAUJ", "Wheatley Harbour"), "Niagara River": ("FDOSL", "Niagara River"),
    "Hamilton Harbour": ("FBLJX", "Hamilton Harbour"), "Toronto and Region": ("FEUZB", "City of Toronto"),
    "Port Hope Harbour": ("FEZYL", "Port Hope (town)"), "Bay of Quinte": ("FCJEH", "Bay of Quinte"),
    "St. Lawrence River at Cornwall/Akwesasne": ("FCCOT", "City of Cornwall"),
}
STATUS = {"Area of Concern": "listed", "Area of Concern in Recovery": "in_recovery",
          "Restored Area of Concern": "restored"}
UA = {"User-Agent": "canciv-pipeline/0.1 (stdlib urllib)"}


def _clean(s: str) -> str:
    s = re.sub(r"\[[A-Z]\]", "", s.replace("\xa0", " ").replace("\x92", "'"))
    return " ".join(s.split())


def _rows(path: Path) -> list[list[str]]:
    rows = list(csv.reader(io.StringIO(path.read_bytes().decode("cp1252"))))
    i = next(i for i, r in enumerate(rows) if r and r[0] == "Lake")
    return [[_clean(c) for c in r] for r in rows[i + 1:] if len(r) >= 4 and r[1].strip()]


class CaWaterAoc(Source):
    info = SourceInfo(
        id="ca_water_aoc",
        title="Great Lakes Areas of Concern: restoration status and beneficial uses",
        publisher="Environment and Climate Change Canada / Canada Water Agency (Canadian Environmental "
        "Sustainability Indicators); anchor points from the Canadian Geographical Names Database (NRCan)",
        homepage=PAGE,
        license="Open Government Licence – Canada",
        description="The 17 Areas of Concern on the Canadian side of the Great Lakes (12 Canadian, 5 shared with the "
        "United States on the connecting rivers) with their status as of 31 March 2025 (listed, in recovery, or "
        "restored and delisted) and every originally impaired beneficial use (e.g. fish consumption advisories, "
        "beach closings, degraded benthos) with the year it was restored. Each AOC is drawn at the official "
        "place name it is named after (a label point, not the AOC boundary).",
        used_for=["AOC markers on the Great Lakes shore", "Lakes advisor: restoration progress"],
    )

    def fetch(self, force=False):
        if not self.offline:
            for name, path in CSVS.items():
                try:
                    with _urlopen(urllib.request.Request(CESI + name, headers=UA), timeout=25) as r:
                        b = r.read()
                    if b.startswith(b'"') and b"Lake," in b:
                        path.write_bytes(b)
                except Exception as e:  # canada.ca usually times out here; vendored copy is used
                    print(f"      {name}: canada.ca unreachable ({type(e).__name__}); using vendored copy")
        for key, _ in ANCHOR.values():
            self.download(GEONAME.format(key), f"cgndb_{key}.json", force=force)

    def process(self) -> dict:
        status = _rows(CSVS["1_Status_EN.csv"])
        prog = _rows(CSVS["2_Progress_EN.csv"])
        buis: dict[str, list] = {}
        for lake, aoc, cat, use, st, yr in (r[:6] for r in prog):
            buis.setdefault(aoc, []).append({"category": cat, "use": use, "status": st,
                                             "year": int(yr) if yr.isdigit() else None})
        aocs = []
        for lake, name, assessed, st in (r[:4] for r in status):
            key, anchor = ANCHOR[name]
            g = json.loads((self.raw_dir / f"cgndb_{key}.json").read_text())
            b = buis.get(name, [])
            aocs.append({
                "id": re.sub(r"[^a-z]+", "_", name.lower()).strip("_"), "name": name,
                "lake": None if lake == "n/a" else lake, "binational": lake == "n/a",
                "status": st, "status_key": STATUS[st], "assessed": assessed,
                "lat": g["latitude"], "lon": g["longitude"], "cgndb": key, "anchor": anchor,
                "buis": b, "n_impaired": sum(x["status"] == "Impaired" for x in b),
                "n_restored": sum(x["status"] == "Restored" for x in b),
            })
        assert len(aocs) == 17 and all(a["buis"] for a in aocs), [a["name"] for a in aocs if not a["buis"]]
        tot = {"aocs": len(aocs), "buis": sum(len(a["buis"]) for a in aocs),
               "restored": sum(a["n_restored"] for a in aocs),
               "by_status": {k: sum(a["status_key"] == k for a in aocs) for k in STATUS.values()}}
        print(f"  {tot}")
        files = [cite_vendored(self, p, [CESI + n, PAGE], VENDORED) for n, p in CSVS.items()]
        files += [f"cgndb_{k}.json" for k, _ in ANCHOR.values()]
        return {"aocs": aocs, "totals": tot, "vintage": "CESI 2025 (status as of 2025-03-31)", "_files": files}
