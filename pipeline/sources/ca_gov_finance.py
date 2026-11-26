"""Government finance (CGFS): provincial/territorial governments (10-10-0017) and the federal government (10-10-0016).

Both tables: annual, fiscal years (REF_DATE = calendar year in which the fiscal year starts; FY 2024 = 2024/2025 for
most governments), dollars × 1,000,000 as published (SCALAR_FACTOR "millions"), Canadian Government Finance
Statistics basis (GFS 2014), so totals differ from the governments' own Public Accounts.
Two "Display value" members exist:
    * "Transactions and other economic flows" — used for revenue / expense lines (flows over the fiscal year)
    * "Stocks" — used for balance-sheet lines (assets, liabilities, net worth) at fiscal year-end
Lines are kept with their GFS codes as published (e.g. "Revenue [1]", "Expense [2]", "Liabilities [63]").

Interim (`data`):
    years: [...], latest, unit "cad" (dollars; published millions × 1e6)
    lines: {key: label}   key = slug of the label incl. code, e.g. "revenue_1", "expense_2", "interest_expense_24",
                          "liabilities_63", "net_financial_worth"
    flow_lines / stock_lines: [key]
    provinces: {PRUID: {name, flows: {key: {year: cad}}, stocks: {key: {year: cad}}}}
    federal:   {name: "Federal government", flows, stocks}
    derived (labelled, simple arithmetic on published lines only):
        net_debt = -(net_financial_worth)      (GFS: net debt = liabilities − financial assets)
Status flags 'p' (preliminary) / 'r' (revised) are recorded per year in `status`.
"""

from __future__ import annotations

import re

from ..core.source import Source, SourceInfo
from . import _statcan as sc

PID_PT = "10100017"
PID_FED = "10100016"
FLOW = "Transactions and other economic flows"
STOCK = "Stocks"
# balance-sheet lines (reported as stocks); everything else is a flow line
STOCK_RE = re.compile(r"^(Net worth|Nonfinancial assets|Net financial worth|Financial assets|Liabilities|"
                      r"Currency and deposits|Debt securities|Treasury bills|Finance and other short-term|Bonds|"
                      r"Loans|Mortgages|Equity|Marketable shares|Non-marketable|Investment fund|Insurance|"
                      r"Pensions plans|Other accounts|Trade credits|Other receivable|Other payable|Monetary gold|"
                      r"Saving bonds|Bank overdrafts|Memorandum items, (nonfinancial assets|liabilities|employee|"
                      r"environmental))")


def slug(s: str) -> str:
    s = s.lower().replace("'", "")
    s = re.sub(r"\[([\d., ]+)\]", lambda m: "_" + m.group(1).split(",")[0].strip().replace(".", "_"), s)
    return "_".join(re.findall(r"[a-z0-9]+", s))[:80]


class CAGovFinance(Source):
    info = SourceInfo(
        id="ca_gov_finance",
        title="Government finance statistics: provinces/territories and federal government (StatCan 10-10-0017, "
        "10-10-0016)",
        publisher="Statistics Canada (Canadian Government Finance Statistics)",
        homepage=sc.TABLE_HOME.format(pid=PID_PT),
        license="Statistics Canada Open Licence (https://www.statcan.gc.ca/en/reference/licence)",
        description="Revenue (by tax and other source), expense (by economic type: wages, interest, transfers…), "
        "operating balance, and balance-sheet assets and liabilities of each provincial and territorial "
        "government and of the federal government, by fiscal year, on the international Government Finance "
        "Statistics basis. These are not the governments' own budget figures; recent years are preliminary. "
        "Net debt here is liabilities minus financial assets.",
        used_for=["Province treasury: revenue, spending, debt per capita", "Federal finances advisor chart"],
    )

    def fetch(self, force=False):
        sc.fetch_table(self, PID_PT, force=force)
        sc.fetch_table(self, PID_FED, force=force)

    def _read(self, pid, lines, flow_keys, stock_keys, status):
        geos = {}
        for header, r in sc.rows(self, pid):
            d = dict(zip(header, r))
            label = d["Statement of operations and balance sheet"]
            is_stock = bool(STOCK_RE.match(label))
            want = STOCK if is_stock else FLOW
            if d["Display value"] != want:
                continue
            if d["SCALAR_FACTOR"] != "millions":
                raise RuntimeError(f"{pid}: scalar {d['SCALAR_FACTOR']}")
            key = slug(label)
            lines[key] = label
            (stock_keys if is_stock else flow_keys).add(key)
            lvl, uid = sc.geo(d["DGUID"])
            uid = uid if lvl == "pr" else "federal"
            rec = geos.setdefault(uid, {"name": d["GEO"] if lvl == "pr" else "Federal government",
                                        "flows": {}, "stocks": {}})
            v = sc.num(d["VALUE"])
            rec["stocks" if is_stock else "flows"].setdefault(key, {})[d["REF_DATE"]] = (
                None if v is None else round(v * 1e6))
            if d["SYMBOL"]:
                status.setdefault(d["REF_DATE"], d["SYMBOL"])
        return geos

    def process(self):
        lines, fk, sk, status = {}, set(), set(), {}
        prov = self._read(PID_PT, lines, fk, sk, status)
        fed = self._read(PID_FED, lines, fk, sk, status)["federal"]
        years = sorted({y for g in prov.values() for s in g["flows"].values() for y in s})
        latest = max(y for y in years if all(g["flows"]["revenue_1"].get(y) is not None for g in prov.values()))
        for g in list(prov.values()) + [fed]:
            nfw = g["stocks"].get("net_financial_worth", {})
            g["net_debt"] = {y: (None if v is None else -v) for y, v in nfw.items()}
            # identity check: net operating balance = revenue - expense
            for y in years:
                rv, ex, nob = (g["flows"].get(k, {}).get(y) for k in ("revenue_1", "expense_2", "net_operating_balance"))
                if None not in (rv, ex, nob) and abs(rv - ex - nob) > 2e6:
                    raise RuntimeError(f"{g['name']} {y}: revenue-expense {rv - ex} != NOB {nob}")
        if len(prov) != 13:
            raise RuntimeError(f"{len(prov)} provinces")
        on = prov["35"]
        print(f"    13 PT + federal, years {years[0]}..{years[-1]} (latest complete {latest}); {len(lines)} lines; "
              f"ON {latest} revenue {on['flows']['revenue_1'][latest] / 1e9:.1f} B, net debt "
              f"{(on['net_debt'].get(latest) or 0) / 1e9:.1f} B; federal revenue "
              f"{fed['flows']['revenue_1'].get(latest, 0) / 1e9:.1f} B")
        return {
            "vintage": f"CGFS fiscal years {years[0]}–{years[-1]} (10-10-0017, 10-10-0016)",
            "_files": [sc.raw_file(self, PID_PT), sc.raw_file(self, PID_FED)],
            "years": years, "latest": latest, "status": dict(sorted(status.items())),
            "unit": "cad (dollars; published in millions)",
            "fiscal_year_note": "REF_DATE is the year the fiscal year begins (e.g. 2024 = FY 2024/2025)",
            "lines": dict(sorted(lines.items())), "flow_lines": sorted(fk), "stock_lines": sorted(sk),
            "derived": {"net_debt": "-(net financial worth) = liabilities - financial assets, from the stocks table"},
            "provinces": dict(sorted(prov.items())),
            "federal": fed,
        }
