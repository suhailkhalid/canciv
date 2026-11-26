"""Federal fiscal history (Public Accounts basis), one-off register, forecast benchmarks, hours worked and commodity
prices for the Play-mode backtest (research/backtest_fix_contract.md §2).

* pipeline/sources/data/ca_fed_fiscal.json — transcribed through a browser on 2026-11-26 because canada.ca times out
  from the pipeline host:
    frt_pa        Finance Canada Fiscal Reference Tables 2025, Table 1 (revenues, program expenses excl. net actuarial
                  losses, public debt charges, net actuarial losses, budgetary balance, accumulated deficit) and
                  Table 14 (interest-bearing debt); FY2025-26 from the Annual Financial Report 2025-26.
    frt_rev_comp  FRT 2025 Table 3 (revenue by source).
    oneoffs_fed   closed register of one-time items named as such by Finance / Public Accounts.
    bench_fin     Finance's own balance forecasts (current-year, 1-year-ahead), as compiled in Eder (2025).
    bench_psf     private-sector-survey current-year real GDP growth from each Budget's Annex 1 Table A1.1.
    bench_boc     Bank of Canada SAN 2017-21 published RMSPE summary.
* StatCan 36-10-0480 (labour productivity and related measures): hours worked for all jobs and real value added,
  all industries, Canada + P/T, annual.
* Bank of Canada Valet A.BCPI / A.ENER: annual commodity price index (total, energy), USD, 1972=100.

Interim: the JSON above plus {"hours": {geo: {year: hours}}, "real_va": {geo: {year: $}}, "bcpi": {year: {total, energy}}}.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core.source import Source, SourceInfo
from . import _statcan as sc
from ._ca_util import cite_vendored

DATA = Path(__file__).parent / "data" / "ca_fed_fiscal.json"
PID_LP = "36100480"
BCPI_URL = "https://www.bankofcanada.ca/valet/observations/A.BCPI,A.ENER/json?start_date=2000-01-01"
VENDORED = "2026-11-26"
GEO = {"Canada": "01", "Newfoundland and Labrador": "10", "Prince Edward Island": "11", "Nova Scotia": "12",
       "New Brunswick": "13", "Quebec": "24", "Ontario": "35", "Manitoba": "46", "Saskatchewan": "47", "Alberta": "48",
       "British Columbia": "59", "Yukon": "60", "Northwest Territories": "61", "Nunavut": "62"}
MEAS = {"Hours worked for all jobs": "hours", "Real value added": "real_va"}


def _keep(row, header):
    d = dict(zip(header, row))
    return d.get("Industry") == "All industries" and d.get("Labour productivity and related measures") in MEAS \
        and d.get("GEO") in GEO


class CaFedFiscal(Source):
    info = SourceInfo(
        id="ca_fed_fiscal",
        title="Federal Public Accounts history, one-off register and forecast benchmarks; hours worked (36-10-0480); "
              "Bank of Canada commodity price index",
        publisher="Department of Finance Canada; Statistics Canada; Bank of Canada",
        homepage="https://www.canada.ca/en/department-finance/services/publications/fiscal-reference-tables/2025/part-1.html",
        license="Open Government Licence – Canada; Statistics Canada Open Licence; Bank of Canada terms of use",
        description="Federal revenues, program spending, public debt charges, net actuarial losses and budgetary "
        "balance by fiscal year (Public Accounts basis, Fiscal Reference Tables 2025 and Annual Financial Report "
        "2025-26); a closed list of one-time items Finance itself names (COVID-19 programs, Indigenous contingent "
        "liabilities, net actuarial losses); Finance's own budget-balance forecasts and the private-sector GDP survey "
        "used in each Budget; hours worked by province; the Bank of Canada commodity price index. Used only to test "
        "the Play-mode simulator against history and against official forecasters.",
        used_for=["Play mode backtest (fiscal, GDP benchmarks)"],
    )

    def fetch(self, force=False):
        sc.fetch_table_filtered(self, PID_LP, _keep, force=force)
        self.download(BCPI_URL, "bcpi_annual.json", force=force)

    def process(self) -> dict:
        doc = json.loads(DATA.read_text())
        out = {k: v for k, v in doc.items()}
        out["hours"], out["real_va"] = {}, {}
        for header, r in sc.rows(self, PID_LP):
            d = dict(zip(header, r))
            v = sc.num(d["VALUE"])
            if v is None:
                continue
            out[MEAS[d["Labour productivity and related measures"]]].setdefault(GEO[d["GEO"]], {})[d["REF_DATE"][:4]] = v
        b = json.loads((self.raw_dir / "bcpi_annual.json").read_text())
        out["bcpi"] = {o["d"][:4]: {"total": float(o["A.BCPI"]["v"]), "energy": float(o["A.ENER"]["v"])}
                       for o in b["observations"] if o.get("A.BCPI", {}).get("v")}
        out["urls"] = {"hours": sc.TABLE_HOME.format(pid=PID_LP), "bcpi": "https://www.bankofcanada.ca/rates/price-indexes/bcpi/"}
        files = [cite_vendored(self, DATA, [doc["frt_pa"]["url"], *doc["frt_pa"]["urls"][1:], doc["bench_fin"]["url"]], VENDORED),
                 f"{PID_LP}-eng.zip", "bcpi_annual.json"]
        print(f"  frt_pa {sorted(doc['frt_pa']['years'])[0]}–{sorted(doc['frt_pa']['years'])[-1]}, "
              f"{len(doc['oneoffs_fed'])} one-offs, hours geos {len(out['hours'])}, bcpi {min(out['bcpi'])}–{max(out['bcpi'])}")
        out["vintage"] = "FRT 2025 + AFR 2025-26; StatCan 36-10-0480; BoC BCPI annual"
        out["_files"] = files
        return out
