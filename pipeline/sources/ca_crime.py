"""Crime Severity Index and weighted clearance rates, Canada / provinces / CMAs (StatCan 35-10-0026), 2015 → latest.

Geography: Canada (A0000), provinces/territories (A0002), and police-reported CMAs (schema A0035, 2021). A0035
UIDs are PRUID(2)+CMAUID(3) (e.g. "35535" Toronto); the whole Ottawa-Gatineau CMA is published as 3-digit "505"
alongside its Ontario part "35505" and Quebec part "24505". Keys here:
    cmas:  {CMAUID 3-digit: rec}     single-province CMAs + the whole Ottawa-Gatineau ("505")
    cma_parts: {"35505"|"24505": rec}  provincial parts of Ottawa-Gatineau
Crime CMAs follow police-service boundaries (approximately the 2021 CMA). Not every CMA is published (42 + parts).

Interim (`data`):
    years: ["2015", ..., latest], latest
    stats: {key: label}   csi, csi_violent, csi_nonviolent, csi_youth, ..., clearance, clearance_violent, ... and the
                          published year-over-year % changes (pct_chg_*)
    canada / provinces{PRUID} / cmas / cma_parts: {name, pr, <stat>: {year: value}}
CSI is indexed to 2006 = 100 (Canada). '..' = null.
"""

from __future__ import annotations

import re

from ..core.source import Source, SourceInfo
from . import _statcan as sc

PID = "35100026"
FIRST_YEAR = 2015
STATS = {
    "Crime severity index": "csi",
    "Violent crime severity index": "csi_violent",
    "Non-violent crime severity index": "csi_nonviolent",
    "Youth crime severity index": "csi_youth",
    "Youth violent crime severity index": "csi_youth_violent",
    "Youth non-violent crime severity index": "csi_youth_nonviolent",
    "Weighted clearance rate": "clearance",
    "Violent weighted clearance rate": "clearance_violent",
    "Non-violent weighted clearance rate": "clearance_nonviolent",
    "Percent change in crime severity index": "pct_chg_csi",
    "Percent change in violent crime severity index": "pct_chg_csi_violent",
    "Percent change in non-violent crime severity index": "pct_chg_csi_nonviolent",
    "Percent change in youth crime severity index": "pct_chg_csi_youth",
    "Percent change in youth violent crime severity index": "pct_chg_csi_youth_violent",
    "Percent change in youth non-violent crime severity index": "pct_chg_csi_youth_nonviolent",
    "Percent change in weighted clearance rate": "pct_chg_clearance",
    "Percent change in violent weighted clearance rate": "pct_chg_clearance_violent",
    "Percent change in non-violent weighted clearance rate": "pct_chg_clearance_nonviolent",
}


def _key(dguid: str):
    s, uid = dguid[4:9], dguid[9:]
    if s == "A0000":
        return "canada", "01"
    if s == "A0002":
        return "provinces", uid
    if s == "A0035":
        if len(uid) == 3:
            return "cmas", uid
        if uid in ("35505", "24505"):
            return "cma_parts", uid
        return "cmas", uid[2:]
    return None, None


class CACrime(Source):
    info = SourceInfo(
        id="ca_crime",
        title="Crime Severity Index by province and census metropolitan area (StatCan 35-10-0026)",
        publisher="Statistics Canada (Canadian Centre for Justice and Community Safety Statistics, UCR Survey)",
        homepage=sc.TABLE_HOME.format(pid=PID),
        license="Statistics Canada Open Licence (https://www.statcan.gc.ca/en/reference/licence)",
        description="Police-reported Crime Severity Index (overall, violent, non-violent, youth) and weighted "
        "clearance rates for Canada, each province and territory, and the census metropolitan areas, yearly from "
        "2015. The index weights each offence by the average sentence it draws, so serious crimes count more; "
        "Canada 2006 = 100. It reflects crimes reported to and recorded by police, not all crime. Metropolitan "
        "areas follow police-service boundaries, which approximate the census metropolitan area.",
        used_for=["Crime/Order lens (CMA)", "Province unrest / advisor chart"],
    )

    def fetch(self, force=False):
        sc.fetch_table(self, PID, force=force)

    def process(self):
        out = {"canada": {}, "provinces": {}, "cmas": {}, "cma_parts": {}}
        years = set()
        for header, r in sc.rows(self, PID):
            d = dict(zip(header, r))
            y = d["REF_DATE"]
            if int(y) < FIRST_YEAR:
                continue
            tier, uid = _key(d["DGUID"])
            if tier is None:
                raise RuntimeError(f"unknown DGUID {d['DGUID']} {d['GEO']}")
            years.add(y)
            name = re.sub(r"\s*\[[\d/]+\]\s*$", "", d["GEO"])
            rec = out[tier].setdefault(uid, {"name": name})
            if tier in ("cmas", "cma_parts") and len(d["DGUID"][9:]) == 5:
                rec["pr"] = d["DGUID"][9:11]
            elif tier == "provinces":
                rec["pr"] = uid
            rec.setdefault(STATS[d["Statistics"]], {})[y] = sc.num(d["VALUE"])
        latest = max(years)
        ca = out["canada"]["01"]["csi"][latest]
        for tier in ("provinces", "cmas", "cma_parts"):
            for uid, rec in out[tier].items():
                for k in ("csi", "csi_violent", "csi_nonviolent"):
                    for y, v in rec.get(k, {}).items():
                        if v is not None and not 10 < v < 1000:
                            raise RuntimeError(f"{uid} {k} {y} = {v}")
                for y, v in rec.get("clearance", {}).items():
                    if v is not None and not 0 <= v <= 100:
                        raise RuntimeError(f"{uid} clearance {y} = {v}")
        if len(out["provinces"]) != 13 or len(out["cmas"]) < 40:
            raise RuntimeError(f"coverage {len(out['provinces'])} PT, {len(out['cmas'])} CMA")
        missing = [u for u, r in out["cmas"].items() if r.get("csi", {}).get(latest) is None]
        print(f"    {len(out['cmas'])} CMAs (+{len(out['cma_parts'])} parts), {min(years)}..{latest}; Canada CSI "
              f"{latest} = {ca}; CMAs without {latest} CSI: {missing}")
        return {
            "vintage": f"Uniform Crime Reporting Survey, {min(years)}–{latest} (35-10-0026)",
            "_files": [sc.raw_file(self, PID)],
            "years": sorted(years), "latest": latest,
            "unit": {"csi": "index, Canada 2006 = 100", "clearance": "weighted clearance rate (index)",
                     "pct_chg": "percent change from previous year"},
            "stats": {v: k for k, v in STATS.items()},
            **{k: dict(sorted(v.items())) for k, v in out.items()},
        }
