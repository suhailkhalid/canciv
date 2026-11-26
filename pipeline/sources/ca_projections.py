"""Official population projections, Canada / provinces / territories, all scenarios (StatCan 17-10-0057).

17-10-0057: "Projected population, by projection scenario, age and gender, as of July 1". 10 scenarios (LG low growth,
M1..M6 medium growth — M1 is the usual reference scenario —, HG high growth, SA slow aging, FA fast aging), years
2025..2075, published in thousands. The table is ~1.9 M rows; it is stream-read from the zip.

These are projections (scenario-based "what if" estimates), not forecasts — labelled as such everywhere.

Interim (`data`):
    scenarios: {code: label}   LG, M1..M6, HG, SA, FA
    years: ["2025", ..., "2075"]
    age_groups: [labels kept]  All ages, 0-14, 15-64, 65+ and the 5-year groups (0 to 4 … 95 to 99, 100+)
    geos: {"01": Canada, PRUID: {...}}: {name, by_scenario: {code: {age: {year: persons}}}}
        persons = published thousands × 1000 (rounded to whole persons); Total gender only
    gender_split: {code: {geo: {year: {"men": n, "women": n}}}}  all-ages only
"""

from __future__ import annotations

import re

from ..core.source import Source, SourceInfo
from . import _statcan as sc

PID = "17100057"
BROAD = {"All ages", "0 to 14 years", "15 to 64 years", "65 years and over", "100 years and over"}
FIVE = re.compile(r"^\d+ to \d+ years$")


def _scen(label: str) -> str:
    m = re.match(r"Projection scenario (\w+):", label)
    if not m:
        raise RuntimeError(f"scenario label {label!r}")
    return m.group(1)


class CAProjections(Source):
    info = SourceInfo(
        id="ca_projections",
        title="Population projections by scenario, Canada, provinces and territories, 2025–2075 (StatCan 17-10-0057)",
        publisher="Statistics Canada (Demographic projections)",
        homepage=sc.TABLE_HOME.format(pid=PID),
        license="Statistics Canada Open Licence (https://www.statcan.gc.ca/en/reference/licence)",
        description="Statistics Canada's official projected population on July 1 of each year from 2025 to 2075, "
        "for Canada and each province and territory, by age group and gender, under ten scenarios (low growth, "
        "six medium-growth variants, high growth, slow aging and fast aging). These are projections — what the "
        "population would be if the scenario's assumptions on fertility, mortality, immigration and interprovincial "
        "migration held — not predictions.",
        used_for=["Baseline for the policy simulator (province population paths)", "Aging advisor chart"],
    )

    def fetch(self, force=False):
        sc.fetch_table(self, PID, force=force)

    def process(self):
        geos, scen, years, ages = {}, {}, set(), []
        gsplit = {}
        for header, r in sc.rows(self, PID):
            d = dict(zip(header, r))
            lvl, uid = sc.geo(d["DGUID"])
            if lvl not in ("canada", "pr"):
                continue
            age = d["Age group"]
            g = d["Gender"]
            code = _scen(d["Projection scenario"])
            scen[code] = d["Projection scenario"].split(":", 1)[1].strip()
            if d["SCALAR_FACTOR"] != "thousands":
                raise RuntimeError(f"scalar {d['SCALAR_FACTOR']}")
            v = sc.num(d["VALUE"])
            v = None if v is None else round(v * 1000)
            y = d["REF_DATE"]
            years.add(y)
            if g != "Total - gender":
                if age == "All ages":
                    gsplit.setdefault(code, {}).setdefault(uid, {}).setdefault(y, {})[
                        "men" if g.startswith("Men") else "women"] = v
                continue
            if age not in BROAD and not FIVE.match(age):
                continue
            if age not in ages:
                ages.append(age)
            rec = geos.setdefault(uid, {"name": d["GEO"], "by_scenario": {}})
            rec["by_scenario"].setdefault(code, {}).setdefault(age, {})[y] = v

        # checks: 14 geos, provinces sum to Canada, 5-year groups sum to All ages, men+women = total
        if len(geos) != 14:
            raise RuntimeError(f"{len(geos)} geos")
        fives = [a for a in ages if FIVE.match(a) and a not in BROAD] + ["100 years and over"]
        worst = 0.0
        coverage = {}  # scenario -> {geo: [years with a published all-ages value]}
        for code in scen:
            for u, g in geos.items():
                ys_ = sorted(y for y, v in g["by_scenario"].get(code, {}).get("All ages", {}).items() if v is not None)
                coverage.setdefault(code, {})[u] = ys_
            for y in years:
                ca = geos["01"]["by_scenario"][code]["All ages"].get(y)
                parts = [geos[u]["by_scenario"].get(code, {}).get("All ages", {}).get(y) for u in geos if u != "01"]
                if ca is not None and None not in parts:
                    worst = max(worst, abs(sum(parts) - ca) / ca)
                for u, g in geos.items():
                    tot = g["by_scenario"].get(code, {}).get("All ages", {}).get(y)
                    if tot is None:
                        continue
                    s5 = sum(g["by_scenario"][code][a][y] for a in fives)
                    if abs(s5 - tot) > 50 * len(fives) + 0.001 * tot:  # each group rounded to 0.1 thousand
                        raise RuntimeError(f"{u} {code} {y}: 5-yr sum {s5} != {tot}")
                    mw = gsplit[code][u][y]
                    if abs(mw["men"] + mw["women"] - tot) > 200:
                        raise RuntimeError(f"{u} {code} {y}: men+women != total")
        if worst > 0.001:
            raise RuntimeError(f"province sum differs from Canada by {worst:.4%}")
        ys = sorted(years)
        m1 = geos["01"]["by_scenario"]["M1"]["All ages"]
        print(f"    {len(scen)} scenarios, {ys[0]}..{ys[-1]}, {len(ages)} age groups; Canada M1 {ys[0]} "
              f"{m1[ys[0]]:,} -> 2050 {m1['2050']:,} -> {ys[-1]} {m1[ys[-1]]:,}")
        return {
            "vintage": f"Population projections {ys[0]}–{ys[-1]} (17-10-0057)",
            "_files": [sc.raw_file(self, PID)],
            "estimate": True,
            "unit": "persons on July 1 (published in thousands × 1000)",
            "reference_scenario": "M1",
            "scenarios": dict(sorted(scen.items())),
            "years": ys,
            "age_groups": ages,
            "geos": dict(sorted(geos.items())),
            "gender_split": gsplit,
            "coverage": {c: {u: (f"{v[0]}..{v[-1]} ({len(v)} yrs)" if v else "none") for u, v in g.items()}
                         for c, g in coverage.items()},
        }
