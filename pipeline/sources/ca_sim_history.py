"""History series for the Play-mode backtest (research/08_sim_spec.md §F): demographic components and GDP.

* StatCan 17-10-0008 — Estimates, components of demographic growth, annual (July 1 → June 30), Canada / P/T:
  births, deaths, immigrants, net emigration, net non-permanent residents, net interprovincial migration,
  residual deviation. Period "2016/2017" is stored under its start year "2016" (= the July 1 2016 → July 1 2017
  change).
* StatCan 36-10-0222 — GDP, expenditure-based, provincial and territorial, annual: GDP at market prices in
  current dollars and chained (2017) dollars, Canada + P/T.

Interim (`data`):
    components: {geo: {component: {start_year: persons}}}   geo "01" or PRUID, 2006→latest
    gdp: {"nominal": {geo: {year: cad}}, "real_2017": {geo: {year: cad}}}    2006→latest (dollars, not millions)
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from . import _statcan as sc

PID_COMP = "17100008"
PID_GDP = "36100222"
FIRST = 2006
KEEP = {"Births", "Deaths", "Immigrants", "Net emigration", "Net non-permanent residents",
        "Net interprovincial migration", "Residual deviation"}


class CaSimHistory(Source):
    info = SourceInfo(
        id="ca_sim_history",
        title="Components of population growth (17-10-0008) and GDP history (36-10-0222), Canada and P/T",
        publisher="Statistics Canada",
        homepage=sc.TABLE_HOME.format(pid=PID_COMP),
        license="Statistics Canada Open Licence (https://www.statcan.gc.ca/en/reference/licence)",
        description="Yearly births, deaths, immigration, emigration, temporary residents and moves between "
        "provinces (July→June), and yearly GDP (current and chained 2017 dollars) for Canada and each province "
        "and territory. Used only to test the Play-mode simulator against history.",
        used_for=["Play mode backtest (population, GDP, fiscal)"],
    )

    def fetch(self, force=False):
        sc.fetch_table(self, PID_COMP, force=force)
        sc.fetch_table(self, PID_GDP, force=force)

    def process(self):
        comp: dict = {}
        for header, r in sc.rows(self, PID_COMP):
            d = dict(zip(header, r))
            y = int(d["REF_DATE"][:4])
            lvl, uid = sc.geo(d["DGUID"])
            k = d["Components of population growth"]
            if y < FIRST or lvl not in ("canada", "pr") or k not in KEEP:
                continue
            comp.setdefault(uid, {}).setdefault(k, {})[str(y)] = sc.num(d["VALUE"])
        gdp = {"nominal": {}, "real_2017": {}}
        for header, r in sc.rows(self, PID_GDP):
            d = dict(zip(header, r))
            if d["Estimates"] != "Gross domestic product at market prices":
                continue
            key = {"Current prices": "nominal", "Chained (2017) dollars": "real_2017"}.get(d["Prices"])
            y = int(d["REF_DATE"][:4])
            lvl, uid = sc.geo(d["DGUID"])
            if not key or y < FIRST or lvl not in ("canada", "pr"):
                continue
            v = sc.num(d["VALUE"])
            gdp[key].setdefault(uid, {})[str(y)] = None if v is None else v * 1_000_000
        if len(comp) != 14 or len(gdp["nominal"]) != 14:
            raise RuntimeError(f"geos: comp {len(comp)}, gdp {len(gdp['nominal'])}")
        last_c = max(comp["01"]["Births"]); last_g = max(gdp["real_2017"]["01"])
        print(f"    components {FIRST}/{FIRST + 1}…{last_c}/{int(last_c) + 1}; GDP {FIRST}…{last_g}")
        return {
            "vintage": f"17-10-0008 to {last_c}/{int(last_c) + 1}; 36-10-0222 to {last_g}",
            "_files": [sc.raw_file(self, PID_COMP), sc.raw_file(self, PID_GDP)],
            "components": comp, "gdp": gdp,
        }
