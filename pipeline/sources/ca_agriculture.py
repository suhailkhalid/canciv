"""Census of Agriculture 2021 by census division: land use (32-10-0249) and farms by NAICS farm type (32-10-0231).

Geography in both tables: Canada (A0000), provinces (A0002), census divisions (A0003, 2021 CDUID), census
agricultural regions (S0501) and consolidated census subdivisions (S0502). Only Canada / PR / CD are kept.
CDs with no farms (or fully suppressed) are simply absent — do NOT treat absence as 0 without saying so.

Interim (`data`):
    land_use: {key: label}   e.g. total_farm_area, cropland, tame_pasture, natural_pasture, woodlands_wetlands ...
    farm_types: {code: label}  NAICS codes as published ("total", "1111", "111110", ... "1129")
    canada / provinces{PRUID} / cds{CDUID}: {
        name,
        land: {key: {ha, farms}}      ha = hectares; farms = number of farms reporting
        quality: {key: grade}         StatCan data-quality letter A..F for the hectares cell (F = unreliable,
                                      value kept but flag it); only non-A grades are stored
        farms_by_type: {code: n}      number of farms classified to that NAICS type (2021)
    }
Suppressed ('x' / '..') cells are null.
"""

from __future__ import annotations

import re

from ..core.source import Source, SourceInfo
from . import _statcan as sc

PID_LAND = "32100249"
PID_TYPE = "32100231"
LAND = {
    "Total farm area": "total_farm_area",
    "Land in crops (excluding Christmas tree area)": "cropland",
    "Summerfallow land": "summerfallow",
    "Chemfallow only": "chemfallow",
    "Summerfallow, tilled only": "summerfallow_tilled",
    "Chemical and tillage weed control on the same land": "summerfallow_chem_and_till",
    "Tame or seeded pasture": "tame_pasture",
    "Natural land for pasture": "natural_pasture",
    "Woodlands and wetlands": "woodlands_wetlands",
    "Christmas trees grown for sale": "christmas_trees",
    "All other land": "other_land",
}


def _geo(dguid):
    lvl, uid = sc.geo(dguid)
    return {"canada": "canada", "pr": "provinces", "cd": "cds"}.get(lvl), uid


class CAAgriculture(Source):
    info = SourceInfo(
        id="ca_agriculture",
        title="Census of Agriculture 2021: farm land use and farm types by census division (StatCan 32-10-0249, "
        "32-10-0231)",
        publisher="Statistics Canada (Census of Agriculture 2021)",
        homepage=sc.TABLE_HOME.format(pid=PID_LAND),
        license="Statistics Canada Open Licence (https://www.statcan.gc.ca/en/reference/licence)",
        description="Farm area by land use (crops, summerfallow, pasture, woodland, other) in hectares and number of "
        "farms, and the number of farms of each type (grain, cattle, dairy, greenhouse, …, by NAICS), for each "
        "province and census division, from the 2021 Census of Agriculture (reference date May 11, 2021). Farm "
        "land is counted where the farm's headquarters is, not where each field lies. Some cells are suppressed "
        "for confidentiality, and northern census divisions with no farms are absent.",
        used_for=["Farmland lens / food yield (CD)", "Dominant farm type per CD"],
    )

    def fetch(self, force=False):
        sc.fetch_table(self, PID_LAND, force=force)
        sc.fetch_table(self, PID_TYPE, force=force)

    def process(self):
        out = {"canada": {}, "provinces": {}, "cds": {}}
        for header, r in sc.rows(self, PID_LAND):
            d = dict(zip(header, r))
            tier, uid = _geo(d["DGUID"])
            if tier is None:
                continue
            key = LAND[d["Land use"]]
            rec = out[tier].setdefault(uid, {"name": d["GEO"], "land": {}})
            unit = d["Unit of measure"]
            cell = rec["land"].setdefault(key, {"ha": None, "farms": None})
            if unit == "Hectares":
                cell["ha"] = sc.num(d["VALUE"])
                if d["STATUS"] not in ("", "A"):
                    rec.setdefault("quality", {})[key] = d["STATUS"]
            elif unit == "Number of farms reporting":
                cell["farms"] = sc.num(d["VALUE"])
        types = {}
        for header, r in sc.rows(self, PID_TYPE):
            d = dict(zip(header, r))
            tier, uid = _geo(d["DGUID"])
            if tier is None:
                continue
            lab = d["North American Industry Classification System (NAICS)"]
            m = re.search(r"\[(\d+)\]\s*$", lab)
            code = m.group(1) if m else ("total" if lab == "Total number of farms" else None)
            if code is None:
                raise RuntimeError(f"unparsed NAICS label {lab!r}")
            # two published lines share code 111330 at different levels ('Fruit and tree nut farming [1113]' and
            # '[111330]'); keyed by code they stay distinct.
            types[code] = re.sub(r"\s*\[\d+\]\s*$", "", lab)
            rec = out[tier].setdefault(uid, {"name": d["GEO"], "land": {}})
            rec.setdefault("farms_by_type", {})[code] = sc.num(d["VALUE"])

        # checks: provinces sum to Canada for total farm area and number of farms; crops <= total area
        ca = out["canada"]["01"]
        s_ha = sum(p["land"]["total_farm_area"]["ha"] or 0 for p in out["provinces"].values())
        if abs(s_ha - ca["land"]["total_farm_area"]["ha"]) > 0.001 * ca["land"]["total_farm_area"]["ha"]:
            raise RuntimeError(f"PT farm area sum {s_ha} != Canada {ca['land']['total_farm_area']['ha']}")
        s_n = sum(p["farms_by_type"]["total"] or 0 for p in out["provinces"].values())
        # 2021 CEAG: the sum of provincial farm counts slightly exceeds Canada's (189,970 vs 189,874 in the
        # 2021 table); the table does not document why. Allow 0.1 % and report it in the contract note.
        if abs(s_n - ca["farms_by_type"]["total"]) > 0.001 * ca["farms_by_type"]["total"]:
            raise RuntimeError(f"PT farms sum {s_n} != Canada {ca['farms_by_type']['total']}")
        for uid, rec in out["cds"].items():
            t, c = rec["land"].get("total_farm_area", {}).get("ha"), rec["land"].get("cropland", {}).get("ha")
            if t is not None and c is not None and c > t * 1.001:
                raise RuntimeError(f"CD {uid}: cropland {c} > farm area {t}")
        # CD sums vs province (suppression makes them <=)
        for pr, prec in out["provinces"].items():
            cds = [r for u, r in out["cds"].items() if u[:2] == pr]
            s = sum(r["farms_by_type"].get("total") or 0 for r in cds if "farms_by_type" in r)
            if s > (prec["farms_by_type"]["total"] or 0) * 1.001:
                raise RuntimeError(f"{pr}: CD farm count {s} > province")
        nulls = sum(1 for r in out["cds"].values() if r["land"].get("total_farm_area", {}).get("ha") is None)
        print(f"    {len(out['cds'])} CDs ({nulls} with suppressed farm area), {len(types)} farm-type lines; "
              f"Canada {ca['farms_by_type']['total']} farms, {ca['land']['total_farm_area']['ha']:,} ha")
        return {
            "vintage": "Census of Agriculture 2021 (May 11, 2021), tables 32-10-0249 and 32-10-0231, 2021 CDs",
            "_files": [sc.raw_file(self, PID_LAND), sc.raw_file(self, PID_TYPE)],
            "unit": {"ha": "hectares", "farms": "number of farms reporting", "farms_by_type": "number of farms"},
            "land_use": {v: k for k, v in LAND.items()},
            "farm_types": types,
            "canada": ca,
            "provinces": dict(sorted(out["provinces"].items())),
            "cds": dict(sorted(out["cds"].items())),
        }
