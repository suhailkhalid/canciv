"""CMA/CA delineation 2021: component census subdivisions of every census metropolitan area
and census agglomeration, from StatCan table 98-10-0003 (population & dwelling counts).

Canada's analogue of the OMB CBSA delineation files. The table lists each CMA/CA row followed by
the rows of its component CSDs. CMA = census metropolitan area (core >= 100k), CA = census
agglomeration (core >= 10k). A few CMAs span two provinces (Ottawa - Gatineau 505, Campbellton
330, Lloydminster 840, Hawkesbury 502): "provinces" lists every province of the member CSDs.
CD membership is derived from CSD codes (first 4 digits).
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from . import _statcan as sc

PID = "98100003"


class CaCma(Source):
    info = SourceInfo(
        id="ca_cma",
        title="Census metropolitan areas and census agglomerations, 2021 delineation (98-10-0003)",
        publisher="Statistics Canada",
        homepage=sc.TABLE_HOME.format(pid=PID),
        license="Statistics Canada Open Licence",
        description="The list of municipalities (census subdivisions) that make up each census metropolitan "
        "area and census agglomeration on 2021 boundaries, with their 2021 and 2016 Census populations. Used to "
        "build metro areas from municipalities and divisions.",
        used_for=["Metro areas (membership)", "Metro population (2021 Census)"],
    )

    def fetch(self, force=False):
        sc.fetch_table(self, PID, force=force)

    def process(self):
        cma: dict[str, dict] = {}
        cur = None
        for header, r in sc.rows(self, PID):
            cols = sc.wide_columns(header)
            lvl, uid = sc.geo(r[2])
            vals = {
                "pop2021": sc.num(r[cols["Population, 2021"]]),
                "pop2016": sc.num(r[cols["Population, 2016"]]),
                "dwellings2021": sc.num(r[cols["Total private dwellings, 2021"]]),
                "land_km2": sc.num(r[cols["Land area in square kilometres, 2021"]]),
            }
            if lvl in ("cma", "ca"):
                cur = uid
                cma[uid] = {"name": r[1], "type": lvl.upper(), **vals, "csds": [], "csd_pop": {}}
            elif lvl == "csd" and cur:
                cma[cur]["csds"].append(uid)
                cma[cur]["csd_pop"][uid] = vals["pop2021"]
        csd_to_cma = {}
        for uid, rec in cma.items():
            rec["provinces"] = sorted({c[:2] for c in rec["csds"]})
            rec["cds"] = sorted({c[:4] for c in rec["csds"]})
            for c in rec["csds"]:
                csd_to_cma[c] = uid
            s = sum(v or 0 for v in rec["csd_pop"].values())
            if rec["pop2021"] and abs(s - rec["pop2021"]) > 5:
                rec["csd_sum_mismatch"] = s
        n_cma = sum(1 for r in cma.values() if r["type"] == "CMA")
        tot = sum(r["pop2021"] or 0 for r in cma.values())
        if n_cma != 41 or len(cma) != 152:
            raise RuntimeError(f"98-10-0003: expected 41 CMA + 111 CA, got {n_cma}/{len(cma)}")
        return {
            "vintage": "Census 2021, 2021 CMA/CA delineation",
            "cma": cma,  # CMAUID(3) -> {name, type CMA|CA, pop2021, pop2016, dwellings2021, land_km2, csds, csd_pop, cds, provinces}
            "csd_to_cma": csd_to_cma,
            "total_pop_in_cma_ca": tot,
            "_files": [sc.raw_file(self, PID)],
        }
