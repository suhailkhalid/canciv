"""StatCan 36-10-0402: GDP at basic prices by industry, provinces and territories (+ 36-10-0222 for prices).

36-10-0402 publishes current-dollar values with a lag (current dollars end at an earlier year than chained
2017 dollars; in the Nov 2026 release current $ end in 2021, chained $ in 2024). The interim keeps:
  * the latest **published** current-dollar year, every NAICS line, for the 13 P/T (`current`);
  * the latest chained (2017) dollar year (`chained`);
  * an **estimate** of current dollars for the latest chained year (`nominal_est`):
        nominal_est[p,j] = current[p,j,Y0] × chained[p,j,Y1]/chained[p,j,Y0] × P[p]
    where P[p] = provincial GDP implicit price index growth Y0→Y1 from 36-10-0222 (expenditure-based GDP at
    market prices, current / chained). That is industry volume growth × the province's all-goods price growth;
    it is labelled an estimate everywhere.

Interim shape (`data`):
    year_current, year_chained, unit "cad" (dollars, not millions)
    lines: {code: title}           NAICS codes as published (e.g. "T001" all industries, "21", "211", "31-33")
    sectors: [code]                the 20 NAICS 2-digit sectors that add to T001
    current:  {pruid: {code: cad|None}}   published, Y0 (None = '..' / 'x' / 'F')
    chained:  {pruid: {code: cad|None}}   published, Y1, chained 2017 $
    nominal_est: {pruid: {code: cad|None}} ESTIMATE, Y1 current $
    price_growth: {pruid: float}           P[p]
    nation_current / nation_chained / nation_nominal_est: {code: cad} sums over the 13 P/T (no Canada row)
    gdp_market_nominal: {pruid|"01": cad}  36-10-0222 GDP at market prices, current $, Y1 (for reference)
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from . import _statcan_econ as sc

PID = "36100402"
PID_EXP = "36100222"
NAICS = "North American Industry Classification System (NAICS)"
SECTORS = ["11", "21", "22", "23", "31-33", "41", "44-45", "48-49", "51", "52", "53", "54", "55", "56", "61",
           "62", "71", "72", "81", "91"]


class CaGdpProv(Source):
    info = SourceInfo(
        id="ca_gdp_prov",
        title="GDP at basic prices by industry, provinces and territories (36-10-0402)",
        publisher="Statistics Canada",
        homepage="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3610040201",
        license=sc.LICENSE,
        description="Gross domestic product at basic prices for each province and territory, by industry "
        "(NAICS). Statistics Canada publishes current-dollar values with a longer lag than inflation-adjusted "
        "(chained 2017) values, so the latest-year current-dollar figures here are an ESTIMATE: the last "
        "published current-dollar year, grown by each industry's real growth and the province's overall price "
        "growth (from table 36-10-0222). Published years are kept alongside.",
        used_for=["Gold yield (GDP) control totals", "GDP by industry in province panels"],
    )

    def fetch(self, force=False):
        for pid in (PID, PID_EXP):
            self.download(sc.url(pid), sc.fname(pid), force=force, expect_binary=True)

    def process(self):
        path = self.raw_dir / sc.fname(PID)
        lines: dict[str, str] = {}
        cur: dict[str, dict[str, dict]] = {}  # year → pr → code → value
        ch: dict[str, dict[str, dict]] = {}
        for d in sc.rows(path, PID):
            g = sc.geo(d["DGUID"])
            if not g or g[0] != "pr":
                continue
            code = sc.code_of(d[NAICS])
            if not code:
                continue
            lines.setdefault(code, sc.strip_code(d[NAICS]))
            v = sc.num(d["VALUE"])
            v = None if v is None else v * 1e6
            tgt = {"Current dollars": cur, "Chained (2017) dollars": ch}.get(d["Prices"])
            if tgt is not None:
                tgt.setdefault(d["REF_DATE"], {}).setdefault(g[1], {})[code] = v

        def latest(tab):
            ok = [y for y, prs in tab.items() if len(prs) == 13 and all(p.get("T001") for p in prs.values())]
            return max(ok)

        y0, y1 = latest(cur), latest(ch)
        # Provincial implicit price growth from expenditure-based GDP (36-10-0222).
        mk: dict[tuple, float] = {}
        for d in sc.rows(self.raw_dir / sc.fname(PID_EXP), PID_EXP):
            if d["Estimates"] != "Gross domestic product at market prices" or d["REF_DATE"] not in (y0, y1):
                continue
            g = sc.geo(d["DGUID"])
            v = sc.num(d["VALUE"])
            if g and g[0] in ("pr", "nation") and v is not None:
                mk[(g[1], d["REF_DATE"], d["Prices"])] = v * 1e6
        price, market = {}, {}
        for pr in cur[y0]:
            try:
                p0 = mk[(pr, y0, "Current prices")] / mk[(pr, y0, "Chained (2017) dollars")]
                p1 = mk[(pr, y1, "Current prices")] / mk[(pr, y1, "Chained (2017) dollars")]
                price[pr] = p1 / p0
            except (KeyError, ZeroDivisionError):
                raise RuntimeError(f"36-10-0222: missing GDP for {pr} in {y0}/{y1}")
        for (pr, y, p), v in mk.items():
            if y == y1 and p == "Current prices":
                market[pr] = v

        est: dict[str, dict] = {}
        for pr, row in cur[y0].items():
            out = {}
            for code, v0 in row.items():
                c0, c1 = ch.get(y0, {}).get(pr, {}).get(code), ch[y1].get(pr, {}).get(code)
                out[code] = round(v0 * c1 / c0 * price[pr]) if v0 is not None and c0 and c1 is not None else None
            # Fallback for sectors whose chained volume is suppressed: scale by the province's T001 growth.
            g_all = out["T001"] / row["T001"]
            for code in SECTORS:
                if out.get(code) is None and row.get(code) is not None:
                    out[code] = round(row[code] * g_all)
            est[pr] = out

        def nat(tab):
            res = {}
            for code in lines:
                vals = [tab[p].get(code) for p in tab]
                if all(v is not None for v in vals):
                    res[code] = round(sum(vals))
            return res

        return {
            "vintage": f"StatCan 36-10-0402 (current $ {y0}, chained 2017 $ {y1}); 36-10-0222",
            "year_current": int(y0),
            "year_chained": int(y1),
            "unit": "cad",
            "lines": lines,
            "sectors": SECTORS,
            "current": cur[y0],
            "chained": ch[y1],
            "nominal_est": est,
            "price_growth": {k: round(v, 5) for k, v in price.items()},
            "nation_current": nat(cur[y0]),
            "nation_chained": nat(ch[y1]),
            "nation_nominal_est": nat(est),
            "gdp_market_nominal": market,
            "_files": [sc.fname(PID), sc.fname(PID_EXP)],
        }
