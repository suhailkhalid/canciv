"""StatCan LFS by CMA: 14-10-0468 (annual employment by industry) and 14-10-0459 (monthly unemployment rate).

Interim shape (`data`):
    emp_year (int), ur_month "YYYY-MM"
    industries: {code: title}      LFS industry aggregates, code = bracketed NAICS list (e.g. "52-53"),
                                   plus "total", "goods", "services", "employees", "public", "private", "self"
    emp: {cmauid: {code: persons}}  annual average employment (persons, not thousands); None = suppressed
    ur:  {cmauid: pct}              unemployment rate, 3-month moving average, seasonally adjusted, latest month
    ur_pr: {pruid|"01": pct}
    names: {cmauid: str}
Ottawa–Gatineau: whole CMA under "505"; the provincial parts under "505_24" / "505_35".
Occupation rows of 14-10-0468 are dropped.
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from . import _statcan_econ as sc

PID_EMP = "14100468"
PID_UR = "14100459"
SPECIAL = {"Total employed": "total", "Goods-producing sector": "goods", "Services-producing sector": "services",
           "Employees": "employees", "Public sector employees": "public", "Private sector employees": "private",
           "Self-employed": "self"}

# LFS industry aggregates. The other bracketed rows of 14-10-0468 are NOC occupations, some with the same
# bracket codes (e.g. "[22]", "[72]"), so occupation labels are excluded by text too.
INDUSTRY_CODES = {"111-112, 1100, 1151-1152", "21, 113-114, 1153, 2100", "22", "23", "31-33", "41, 44-45", "48-49",
                  "52-53", "54", "55-56", "61", "62", "51, 71", "72", "81", "91"}


def _key(g):
    lvl, uid = g
    return uid if lvl == "cma" else f"{uid[2:]}_{uid[:2]}"


class CaLfsCma(Source):
    info = SourceInfo(
        id="ca_lfs_cma",
        title="Labour Force Survey: employment by industry and unemployment rate by CMA (14-10-0468, 14-10-0459)",
        publisher="Statistics Canada",
        homepage="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1410046801",
        license=sc.LICENSE,
        description="Annual average employment by broad industry for the census metropolitan areas covered by "
        "the Labour Force Survey (by place of residence), and the latest monthly unemployment rate (three-month "
        "moving average, seasonally adjusted). Survey estimates with sampling error; small industries in small "
        "metros may be suppressed.",
        used_for=["Metro employment by industry", "Unemployment rate in city panels"],
    )

    def fetch(self, force=False):
        for pid in (PID_EMP, PID_UR):
            self.download(sc.url(pid), sc.fname(pid), force=force, expect_binary=True)

    def process(self):
        by_year: dict[str, dict] = {}
        industries: dict[str, str] = {}
        names: dict[str, str] = {}
        for d in sc.rows(self.raw_dir / sc.fname(PID_EMP), PID_EMP):
            if d["Statistics"] != "Estimate":
                continue
            g = sc.geo(d["DGUID"])
            if not g or g[0] not in ("cma", "cma_part"):
                continue
            lab = d["Employment characteristics"]
            code = SPECIAL.get(lab)
            if code is None:
                c = sc.code_of(lab)
                if c not in INDUSTRY_CODES or "occupation" in lab.lower() or lab.startswith("Technical trades"):
                    continue
                code = c
            industries.setdefault(code, sc.strip_code(lab))
            k = _key(g)
            names.setdefault(k, d["GEO"].strip())
            v = sc.num(d["VALUE"])
            by_year.setdefault(d["REF_DATE"], {}).setdefault(k, {})[code] = None if v is None else round(v * 1000)
        yr = max(y for y, m in by_year.items() if sum(1 for r in m.values() if r.get("total")) > 30)

        ur, ur_pr, months = {}, {}, {}
        for d in sc.rows(self.raw_dir / sc.fname(PID_UR), PID_UR):
            if (d["Labour force characteristics"] != "Unemployment rate" or d["Statistics"] != "Estimate"
                    or d["Data type"] != "Seasonally adjusted"):
                continue
            v = sc.num(d["VALUE"])
            g = sc.geo(d["DGUID"])
            if v is None or not g:
                continue
            months.setdefault(d["REF_DATE"], {})[g] = v
        month = max(months)
        for g, v in months[month].items():
            if g[0] in ("cma", "cma_part"):
                ur[_key(g)] = v
            elif g[0] in ("pr", "nation"):
                ur_pr[g[1]] = v
        return {
            "vintage": f"StatCan LFS 14-10-0468 ({yr} annual), 14-10-0459 ({month})",
            "emp_year": int(yr),
            "ur_month": month,
            "industries": industries,
            "emp": by_year[yr],
            "ur": ur,
            "ur_pr": ur_pr,
            "names": names,
            "_files": [sc.fname(PID_EMP), sc.fname(PID_UR)],
        }
