"""StatCan 23-10-0142: Canadian Freight Analysis Framework (CFAF), zone-to-zone flows by mode.

CFAF is StatCan's analogue of FAF: modelled (estimated) shipments between 27 geographies, 2011–2017 (the
program ended; 2017 is the last year). Modes: Air, Rail, Truck (for-hire only — private trucking, marine and
pipeline are NOT covered). 12 commodity groups (SCTG-based). Measures: shipments, weight (kg), revenue ($),
distance (km), tonne-km, value ($). No all-commodity total row exists, so totals here are sums of the published
commodity cells; cells suppressed by StatCan ("x", confidentiality) are absent, so every sum is a lower bound.

Zones (2016 Standard Geographical Classification): 12 census metropolitan areas (CMAs) — Halifax 205, Québec 421,
Montréal 462, Oshawa 532, Toronto 535, Hamilton 537, Windsor 559, Winnipeg 602, Saskatoon 725, Calgary 825,
Edmonton 835, Vancouver 933 (their Ontario/Quebec parts only; 2016 CMA extents); "Rest of" NS, QC, ON, MB, SK, AB,
BC (= province minus its listed CMAs, so Ottawa–Gatineau, Regina, Kitchener etc. are inside a "Rest of" zone); whole
provinces NL, PE, NB and the three territories; plus two foreign zones (United States and Mexico; Other
international). Zone points: CMA zones use the area centroid of the 2021 CMA cartographic boundary; province and
"Rest of" zones use the province's area centroid (crude: for "Rest of" zones this lands far from where freight
originates — builders should prefer a population-weighted point).
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import unicodedata
import urllib.parse
import zipfile
from collections import defaultdict

from ..core.source import Source, SourceInfo
from .ca_boundaries import CaBoundaries  # reuse its Sectigo-R46 CA-bundle fix for geo.statcan.gc.ca

URL = "https://www150.statcan.gc.ca/n1/tbl/csv/23100142-eng.zip"
CBF = "https://geo.statcan.gc.ca/geo_wa/rest/services/2021/Cartographic_boundary_files/MapServer"
PROV = {"Newfoundland and Labrador": "10", "Prince Edward Island": "11", "Nova Scotia": "12", "New Brunswick": "13",
        "Quebec": "24", "Ontario": "35", "Manitoba": "46", "Saskatchewan": "47", "Alberta": "48",
        "British Columbia": "59", "Yukon": "60", "Northwest Territories": "61", "Nunavut": "62"}
MODES = {"Truck (for-hire)": "truck", "Rail": "rail", "Air": "air"}
MEASURES = {"Weight": ("tonnes", 0.001), "Value": ("value", 1.0), "Tonne-kilometres": ("tkm", 1.0),
            "Shipments": ("shipments", 1.0), "Revenue": ("revenue", 1.0)}
TOP_COMMODITIES = 5


def _slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def _centroid(geom) -> tuple[float, float, float]:
    """Area-weighted centroid of a (Multi)Polygon in lon/lat (shoelace, exterior rings minus holes)."""
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    A = cx = cy = 0.0
    for poly in polys:
        for ring in poly:
            for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
                c = x0 * y1 - x1 * y0
                A += c
                cx += (x0 + x1) * c
                cy += (y0 + y1) * c
    A /= 2
    return cx / (6 * A), cy / (6 * A), abs(A)


class CaFreight(Source):
    info = SourceInfo(
        id="ca_freight",
        title="Canadian Freight Analysis Framework (StatCan 23-10-0142), 2017",
        publisher="Statistics Canada",
        homepage="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=2310014201",
        license="Statistics Canada Open Licence",
        description="Estimated freight shipments between 25 Canadian zones (12 big metro areas, the rest of each "
        "province, and smaller provinces and territories whole) plus the US/Mexico and overseas, by air, rail and "
        "for-hire truck, in tonnes and dollars. These are model estimates for 2017, the last year StatCan produced. "
        "Marine, pipeline and private (own-account) trucking are not included, and suppressed cells are left out, so "
        "totals understate real freight.",
        used_for=["Trade routes (largest freight flows between zones)", "Trade partners of a city's zone"],
    )

    ZIP = "23100142-eng.zip"
    CMA = "cma_2021.geojson"
    PR = "pr_2021.geojson"
    CMAS = ["205", "421", "462", "532", "535", "537", "559", "602", "725", "825", "835", "933"]

    def fetch(self, force=False):
        self.download(URL, self.ZIP, force=force, expect_binary=True)
        old, bundle = CaBoundaries._trust_statcan(self)
        os.environ["SSL_CERT_FILE"] = bundle
        try:
            self._fetch_geo(force)
        finally:
            if old is None:
                os.environ.pop("SSL_CERT_FILE", None)
            else:
                os.environ["SSL_CERT_FILE"] = old

    def _fetch_geo(self, force=False):
        where = "CMAUID IN (" + ",".join(f"'{c}'" for c in self.CMAS) + ")"
        q = dict(outFields="CMAUID,CMANAME,PRUID", outSR="4326", maxAllowableOffset="0.01", f="geojson", where=where)
        self.download(f"{CBF}/6/query?" + urllib.parse.urlencode(q), self.CMA, force=force)
        q = dict(outFields="PRUID,PRENAME", outSR="4326", maxAllowableOffset="0.1", f="geojson", where="1=1")
        self.download(f"{CBF}/0/query?" + urllib.parse.urlencode(q), self.PR, force=force)

    def _points(self):
        pts = {}
        for name, key in ((self.CMA, "CMAUID"), (self.PR, "PRUID")):
            for f in json.loads((self.raw_dir / name).read_text())["features"]:
                k = f["properties"][key]
                parts = pts.get((key, k), [])
                parts.append(_centroid(f["geometry"]))
                pts[(key, k)] = parts
        out = {}
        for k, parts in pts.items():
            a = sum(p[2] for p in parts)
            out[k] = (round(sum(p[0] * p[2] for p in parts) / a, 4), round(sum(p[1] * p[2] for p in parts) / a, 4))
        return out

    def _zone(self, geo: str, dguid: str, pts) -> dict:
        nm = re.sub(r", (origin|destination) of shipments$", "", geo)
        z = {"id": _slug(nm), "name": nm, "kind": None, "province": None, "cma": None, "lon": None, "lat": None}
        if nm.startswith(("United States", "Other international")):
            z["kind"] = "foreign"
            return z
        prov = nm.split(", ")[-1].replace("Rest of ", "")
        z["province"] = PROV.get(prov)
        if m := re.fullmatch(r"2016S0503(\d{3})", dguid or ""):
            z.update(kind="cma", cma=m.group(1))
            z["lon"], z["lat"] = pts.get(("CMAUID", m.group(1)), (None, None))
        else:
            z["kind"] = "rest_of_province" if nm.startswith("Rest of") else "province"
            z["lon"], z["lat"] = pts.get(("PRUID", z["province"]), (None, None))
        return z

    def process(self):
        pts = self._points()
        zones, dest_ids = {}, {}
        flows = defaultdict(lambda: defaultdict(float))      # (o, d, mode, measure) → total
        comm = defaultdict(lambda: defaultdict(float))       # (o, d) → commodity → tonnes (all modes)
        years, suppressed, cells = set(), 0, 0
        with zipfile.ZipFile(self.raw_dir / self.ZIP) as zf:
            name = next(n for n in zf.namelist() if "MetaData" not in n)
            rows = csv.DictReader(io.TextIOWrapper(zf.open(name), encoding="utf-8-sig"))
            for r in rows:
                years.add(int(r["REF_DATE"]))
            year = max(years)
            rows = csv.DictReader(io.TextIOWrapper(zf.open(name), encoding="utf-8-sig"))
            dcol = "Geography, destination of shipments"
            for r in rows:
                if int(r["REF_DATE"]) != year:
                    continue
                o = zones.get(r["GEO"]) or zones.setdefault(r["GEO"], self._zone(r["GEO"], r["DGUID"], pts))
                dn = re.sub(r", destination of shipments$", "", r[dcol])
                d = _slug(dn)
                dest_ids[d] = dn
                meas = MEASURES.get(r["Characteristics"])
                if not meas:
                    continue
                cells += 1
                if r["VALUE"] == "":
                    suppressed += 1
                    continue
                v = float(r["VALUE"]) * meas[1]
                mode = MODES[r["Mode of transportation"]]
                flows[(o["id"], d, mode)][meas[0]] += v
                if meas[0] == "tonnes":
                    comm[(o["id"], d)][re.sub(r"\s*\[.*\]$", "", r["Commodity group"])] += v
        zone_list = {z["id"]: z for z in zones.values()}
        assert set(dest_ids) == set(zone_list), set(dest_ids) ^ set(zone_list)
        pairs = defaultdict(dict)
        for (o, d, mode), m in flows.items():
            pairs[(o, d)][mode] = {k: round(v, 1) for k, v in sorted(m.items())}
        out = []
        for (o, d), modes in sorted(pairs.items()):
            tot = {k: round(sum(m.get(k, 0) for m in modes.values()), 1) for k in ("tonnes", "value", "tkm")}
            top = sorted(comm[(o, d)].items(), key=lambda kv: -kv[1])[:TOP_COMMODITIES]
            out.append({"o": o, "d": d, **tot, "modes": modes,
                        "top_commodities": [[c, round(t, 1)] for c, t in top if t > 0]})
        out.sort(key=lambda p: -p["tonnes"])
        print(f"    {len(zone_list)} zones, {len(out)} OD pairs ({year}); {suppressed}/{cells} cells suppressed")
        return {"vintage": f"StatCan CFAF 23-10-0142, {year}",
                "_files": [self.ZIP, self.CMA, self.PR],
                "year": year,
                "units": {"tonnes": "tonnes", "value": "current CAD", "tkm": "tonne-kilometres",
                          "shipments": "number of shipments", "revenue": "carrier revenue, current CAD"},
                "modes": list(MODES.values()),
                "zones": dict(sorted(zone_list.items())),
                "pairs": out,
                "suppressed_cells": suppressed, "cells": cells}
