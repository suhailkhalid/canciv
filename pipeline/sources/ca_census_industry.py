"""StatCan Census 2021, 98-10-0456: labour force (employed, by place of residence) by industry sector, CD and CSD.

Only the totals over occupation and gender are kept, the "Count" statistic, and the "Total - Place of work
status" column (all employed persons with a job, at their place of RESIDENCE). The 103 MB zip is streamed.

Interim shape (`data`):
    year 2021, sectors: {code: title}   21 NAICS 2017 sectors (code e.g. "11", "31-33") + "total"
    nation: {code: persons}
    provinces: {pruid: {code: persons}}
    cds:  {cduid: {code: persons}}
    csds: {csduid: {code: persons}}
    names: {"cd": {uid: name}, "csd": {uid: name}}
Counts are random-rounded to multiples of 5 by StatCan; small CSDs can be suppressed (missing / None).
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from . import _statcan_econ as sc

PID = "98100456"


class CaCensusIndustry(Source):
    info = SourceInfo(
        id="ca_census_industry",
        title="Census 2021: employed labour force by industry sector, census divisions and subdivisions (98-10-0456)",
        publisher="Statistics Canada",
        homepage="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=9810045601",
        license=sc.LICENSE,
        description="Employed people by industry sector (NAICS 2017) in every census division and subdivision, "
        "from the 2021 Census, counted where people live (not where they work). Counts are rounded to multiples "
        "of 5 and very small places may be suppressed.",
        used_for=["Calibration of estimated employment by industry", "GDP allocation keys (estimate)"],
    )

    def fetch(self, force=False):
        self.download(sc.url(PID), sc.fname(PID), force=force, expect_binary=True)

    def process(self):
        out = {"nation": {}, "pr": {}, "cd": {}, "csd": {}}
        names = {"cd": {}, "csd": {}}
        sectors: dict[str, str] = {}
        idx = None
        for header, row in sc.rows(self.raw_dir / sc.fname(PID), PID, dict_rows=False):
            if idx is None:
                idx = {h.split(" (")[0].split("[")[0].strip(): i for i, h in enumerate(header)}
                iocc = next(i for i, h in enumerate(header) if h.startswith("Occupation"))
                igen = next(i for i, h in enumerate(header) if h.startswith("Gender"))
                istat = next(i for i, h in enumerate(header) if h.startswith("Statistics"))
                iind = next(i for i, h in enumerate(header) if h.startswith("Industry"))
                itot = next(i for i, h in enumerate(header) if "Total - Place of work status" in h)
            if len(row) <= itot:
                continue
            if not row[iocc].startswith("Total") or row[igen] != "Total - Gender" or row[istat] != "Count":
                continue
            g = sc.geo(row[2])
            if not g:
                continue
            lab = row[iind].strip()
            if lab.startswith("Total"):
                code = "total"
            else:
                code, _, title = lab.partition(" ")
                if not code[0].isdigit():
                    continue  # "Industry - not applicable"
                sectors.setdefault(code, title.strip())
            v = sc.num(row[itot])
            lvl, uid = g
            key = {"nation": "nation", "pr": "pr", "cd": "cd", "csd": "csd"}.get(lvl)
            if key is None:
                continue
            if key in names:
                names[key].setdefault(uid, row[1])
            if key == "nation":
                out["nation"][code] = None if v is None else int(v)
            else:
                out[key].setdefault(uid, {})[code] = None if v is None else int(v)
        if len(out["cd"]) < 280:
            raise RuntimeError(f"98-10-0456: only {len(out['cd'])} census divisions")
        return {
            "vintage": "StatCan Census 2021, table 98-10-0456",
            "year": 2021,
            "sectors": sectors,
            "nation": out["nation"],
            "provinces": out["pr"],
            "cds": out["cd"],
            "csds": out["csd"],
            "names": names,
            "_files": [sc.fname(PID)],
        }
