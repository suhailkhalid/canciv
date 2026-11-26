"""Statistics Canada population estimates, July 1 (annual) and quarterly — Canada's PEP analogue.

* 17-10-0148  July 1 estimates by CMA/CA, 2021 boundaries
* 17-10-0152  July 1 estimates by census division, 2021 boundaries
* 17-10-0005  July 1 estimates, Canada + provinces/territories (by age)
* 17-10-0009  quarterly estimates, Canada + provinces/territories

All are *estimates* (postcensal for years after the 2021 Census base, intercensal before; the
latest years are preliminary and get revised). Kept: years from 2016, total gender, ages
All / 0-14 / 15-64 / 65+ and median age. Every "pop" list aligns with "years".
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from . import _statcan as sc

FIRST_YEAR = 2016
LONG_FIRST_YEAR = 2007  # provinces_long only (17-10-0005)
PIDS = {"cma": "17100148", "cd": "17100152", "pr": "17100005", "quarterly": "17100009"}
AGES = {"All ages": "all", "0 to 14 years": "0_14", "15 to 64 years": "15_64",
        "65 years and older": "65p", "65 years and over": "65p", "Median age": "median_age"}


def long_rows(src, pid):
    idx = None
    for header, r in sc.rows(src, pid):
        if idx is None:
            idx = {h: i for i, h in enumerate(header)}
        yield idx, r


class CaPopest(Source):
    info = SourceInfo(
        id="ca_popest",
        title="Population estimates, July 1 and quarterly (17-10-0148, 17-10-0152, 17-10-0005, 17-10-0009)",
        publisher="Statistics Canada, Demographic Estimates Program",
        homepage="https://www150.statcan.gc.ca/n1/en/subjects/population_and_demography/population_estimates",
        license="Statistics Canada Open Licence",
        description="Estimated population on July 1 of each year for Canada, every province and territory, "
        "every census division and every census metropolitan area / agglomeration (2021 boundaries), plus the "
        "quarterly national and provincial estimates. These are estimates, revised each year; the most recent "
        "years are preliminary. Used for population growth since the 2021 Census.",
        used_for=["Population (current estimate)", "Population growth"],
    )

    def fetch(self, force=False):
        for pid in PIDS.values():
            sc.fetch_table(self, pid, force=force)

    def _annual(self, pid, levels, first_year=FIRST_YEAR):
        out: dict[str, dict] = {}
        years = set()
        for idx, r in long_rows(self, pid):
            y = int(r[idx["REF_DATE"]][:4])
            if y < first_year:
                continue
            g = r[idx["Gender"]] if "Gender" in idx else "Total - gender"
            if not g.startswith("Total"):
                continue
            key = AGES.get(r[idx["Age group"]])
            if not key:
                continue
            lvl, uid = sc.geo(r[idx["DGUID"]])
            if lvl not in levels:
                continue
            v = sc.num(r[idx["VALUE"]])
            rec = out.setdefault(uid, {"name": r[idx["GEO"]], "level": lvl, "_v": {}})
            rec["_v"].setdefault(key, {})[y] = v
            years.add(y)
        years = sorted(years)
        for rec in out.values():
            v = rec.pop("_v")
            rec["pop"] = [v.get("all", {}).get(y) for y in years]
            for k in ("0_14", "15_64", "65p", "median_age"):
                if k in v:
                    rec[k] = [v[k].get(y) for y in years]
        return years, out

    def process(self):
        y_cma, cma = self._annual(PIDS["cma"], {"cma", "ca", "canada"})
        # Provinces + Canada come from the CD table (17-10-0152), the same subprovincial release as the CMA table
        # (17-10-0148), so CMA/CD figures add up to the province and national totals. 17-10-0005 is released
        # separately (later, with revisions) and would disagree by ~0.1%; it is kept only as provinces_0005.
        y_cd, cd = self._annual(PIDS["cd"], {"cd", "pr", "canada"})
        pr = {k: cd.pop(k) for k in [k for k, r in cd.items() if r["level"] == "pr"]}
        pr["01"] = cd.pop("01")
        y_pr = y_cd
        y_pr5, pr5 = self._annual(PIDS["pr"], {"pr", "canada"})
        # Longer provincial series (all ages, 17-10-0005) for per-capita government finance back to FY2007.
        y_long, pr_long = self._annual(PIDS["pr"], {"pr", "canada"}, first_year=LONG_FIRST_YEAR)
        pr_long = {u: {"name": r["name"], "pop": r["pop"]} for u, r in pr_long.items()}
        canada = pr.pop("01")
        cma.pop("01", None)
        # quarterly
        q: dict[str, dict] = {}
        quarters = []
        for idx, r in long_rows(self, PIDS["quarterly"]):
            d = r[idx["REF_DATE"]]
            if int(d[:4]) < FIRST_YEAR:
                continue
            lvl, uid = sc.geo(r[idx["DGUID"]])
            if lvl not in ("pr", "canada"):
                continue
            if d not in quarters:
                quarters.append(d)
            q.setdefault(uid, {"name": r[idx["GEO"]], "_v": {}})["_v"][d] = sc.num(r[idx["VALUE"]])
        quarters.sort()
        for rec in q.values():
            v = rec.pop("_v")
            rec["pop"] = [v.get(d) for d in quarters]
        # sanity
        yi = y_pr.index(2021)
        c21, c25 = canada["pop"][yi], canada["pop"][y_pr.index(2025)] if 2025 in y_pr else None
        if not (36_500_000 < c21 < 38_500_000) or (c25 and not (40_500_000 < c25 < 42_500_000)):
            raise RuntimeError(f"Canada pop out of range: 2021={c21} 2025={c25}")
        if len(pr) != 13 or len(cd) < 290 or len([1 for r in cma.values() if r["level"] == "cma"]) != 41:
            raise RuntimeError(f"unexpected geo counts pr={len(pr)} cd={len(cd)} cma={len(cma)}")
        ycd = y_cd.index(2021)
        cd_sum = sum(r["pop"][ycd] or 0 for r in cd.values())
        return {
            "vintage": f"StatCan population estimates, July 1 {FIRST_YEAR}-{y_cma[-1]} (2021 boundaries; provinces, "
                       "CDs and CMAs all from the same subprovincial release, 17-10-0148/0152)",
            "years_cma": y_cma,
            "years_cd": y_cd,
            "years_pr": y_pr,
            "canada": canada,  # {name, level, pop[], 0_14[], 15_64[], 65p[], median_age[]} aligned with years_pr
            "provinces": pr,  # PRUID -> same shape, years_pr (17-10-0152, same release as 17-10-0148)
            "years_pr_0005": y_pr5,
            "provinces_0005": pr5,
            "years_pr_long": y_long,
            "provinces_long": pr_long,  # PRUID/"01" -> {name, pop[] aligned with years_pr_long}; 17-10-0005 from 2007  # PRUID/"01" -> 17-10-0005 (later, revised release); reference only
            "cd": cd,  # CDUID -> same shape, years_cd
            "cma": cma,  # CMAUID -> same shape (+ level cma|ca), years_cma
            "quarters": quarters,
            "quarterly": q,  # "01" (Canada) / PRUID -> {name, pop[] aligned with quarters}
            "checks": {"canada_2021": c21, "canada_2025": c25, "cd_sum_2021": cd_sum},
            "_files": [sc.raw_file(self, p) for p in PIDS.values()],
        }
