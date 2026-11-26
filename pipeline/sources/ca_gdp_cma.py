"""StatCan 36-10-0468: GDP at basic prices by census metropolitan area (CMA), current dollars, total only.

Interim shape (`data`):
    year, unit "cad"
    nation: cad                       Canada total
    provinces: {pruid: cad}
    non_cma: {pruid: cad}             "Non-census metropolitan areas, <province>" residual
    cmas: {cmauid: {name, pruid, gdp}}   whole CMA; Ottawa–Gatineau ("505") has pruid "35/24" and gdp = sum of parts
    cma_parts: {cmauid: {pruid: cad}}   only for CMAs split across provinces (505)
The table has no industry breakdown and lags (last year 2022 in the Nov 2026 release). CMA uids are
normalised from the 2011/2016/2021 DGUIDs to the 3-digit 2021 CMAUID.
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from . import _statcan_econ as sc

PID = "36100468"
PR_BY_NAME = {
    "Newfoundland and Labrador": "10", "Prince Edward Island": "11", "Nova Scotia": "12", "New Brunswick": "13",
    "Quebec": "24", "Ontario": "35", "Manitoba": "46", "Saskatchewan": "47", "Alberta": "48",
    "British Columbia": "59", "Yukon": "60", "Northwest Territories": "61", "Nunavut": "62",
}


class CaGdpCma(Source):
    info = SourceInfo(
        id="ca_gdp_cma",
        title="GDP at basic prices by census metropolitan area (36-10-0468)",
        publisher="Statistics Canada",
        homepage="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3610046801",
        license=sc.LICENSE,
        description="Total gross domestic product at basic prices, in current dollars, for the larger census "
        "metropolitan areas, the provinces and the non-metropolitan remainder of each province. Statistics "
        "Canada publishes no industry breakdown for metros and the series ends a few years before the latest "
        "provincial figures.",
        used_for=["Calibration of estimated metro GDP (Gold)"],
    )

    def fetch(self, force=False):
        self.download(sc.url(PID), sc.fname(PID), force=force, expect_binary=True)

    def process(self):
        data: dict[str, list] = {}
        for d in sc.rows(self.raw_dir / sc.fname(PID), PID):
            if sc.num(d["VALUE"]) is not None:
                data.setdefault(d["REF_DATE"], []).append(d)
        year = max(data)
        out = {"nation": None, "provinces": {}, "non_cma": {}, "cmas": {}, "cma_parts": {}, "enclaves": 0}
        for d in data[year]:
            v = round(sc.num(d["VALUE"]) * 1e6)
            name = d["GEO"]
            if name.startswith("Non-census metropolitan areas, "):
                out["non_cma"][PR_BY_NAME[name.split(", ", 1)[1]]] = v
                continue
            if name == "Canadian territorial enclaves abroad":
                out["enclaves"] = v
                continue
            g = sc.geo(d["DGUID"])
            if not g:
                raise RuntimeError(f"36-10-0468: unrecognised geography {name!r} {d['DGUID']!r}")
            lvl, uid = g
            if lvl == "nation":
                out["nation"] = v
            elif lvl == "pr":
                out["provinces"][uid] = v
            elif lvl == "cma":
                prov = name.rsplit(", ", 1)[1]
                out["cmas"][uid] = {"name": name.rsplit(", ", 1)[0], "pruid": PR_BY_NAME[prov], "gdp": v}
            elif lvl == "cma_part":
                out["cma_parts"].setdefault(uid[2:], {})[uid[:2]] = v
        for cma, parts in out["cma_parts"].items():
            out["cmas"].setdefault(cma, {"name": "Ottawa – Gatineau" if cma == "505" else cma,
                                         "pruid": "/".join(sorted(parts, reverse=True)),
                                         "gdp": sum(parts.values())})
        return {"vintage": f"StatCan 36-10-0468, {year}", "year": int(year), "unit": "cad", **out,
                "_files": [sc.fname(PID)]}
