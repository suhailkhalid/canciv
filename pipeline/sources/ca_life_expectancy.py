"""Life expectancy (13-10-0988) and premature / potentially avoidable mortality (13-10-0931) by health region.

Both tables are on **2023 health-region boundaries** (DGUID schema A0007, HRUID 4 digits, first 2 = PRUID), plus
Canada (A0000) and provinces/territories (A0002). Rows with schema A0008/A0009 or a blank DGUID are health-region
peer groups — they are skipped (counted in the log).

Interim (`data`):
    le: {
      periods: ["2006/2008", ...,"2022/2024"], latest: "2022/2024", unit: "years",
      canada / provinces{PRUID} / health_regions{HRUID}: {
          name, province (HR only),
          latest: {at_birth|at_65: {both|male|female: {v, lo, hi}}},
          series_at_birth_both: {period: v}       # every 3-year period
      }}
    mortality: {
      periods: ["2020/2022","2021/2023"], latest,
      causes: {premature, avoidable, preventable, treatable} -> published label
      canada / provinces / health_regions: {name, province, <period>: {cause: {
          n, rate, asr, asr_lo, asr_hi, pyll_asr}}}     # both sexes; asr = age-standardized rate per 100,000
    }
Nulls ('..') stay null. Health regions do not nest in census divisions: the CD join is left to the builders
(lenses.py already holds the approximate CD->HRUID lookup used for 13-10-0972; same boundary vintage).
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from . import _statcan as sc

PID_LE = "13100988"
PID_MORT = "13100931"
SEX = {"Both sexes": "both", "Males": "male", "Females": "female"}
AGE = {"At birth": "at_birth", "At age 65": "at_65"}
LE_CH = {"Life expectancy": "v", "Low 95% confidence interval, life expectancy": "lo",
         "High 95% confidence interval, life expectancy": "hi"}
CAUSE = {"Premature mortality": "premature", "Potentially avoidable mortality": "avoidable",
         "Mortality from preventable causes": "preventable", "Mortality from treatable causes": "treatable"}
MORT_CH = {"Number": "n", "Rate": "rate", "Age-standardized rate": "asr",
           "Low 95% confidence interval, age-standardized rate": "asr_lo",
           "High 95% confidence interval, age-standardized rate": "asr_hi"}


def _geo(dguid: str):
    d = (dguid or "").strip()
    s = d[4:9]
    if s == "A0000":
        return "canada", "01"
    if s == "A0002":
        return "provinces", d[9:]
    if s == "A0007":
        return "health_regions", d[9:]
    return None, None


def _short(name: str) -> str:
    # "Zone 1 - Western, Nova Scotia" -> "Zone 1 - Western"
    return name.rsplit(",", 1)[0].strip() if "," in name else name


class CALifeExpectancy(Source):
    info = SourceInfo(
        id="ca_life_expectancy",
        title="Life expectancy and premature/avoidable mortality by health region (StatCan 13-10-0988, 13-10-0931)",
        publisher="Statistics Canada (Canadian Vital Statistics, Death Database; population estimates)",
        homepage=sc.TABLE_HOME.format(pid=PID_LE),
        license="Statistics Canada Open Licence (https://www.statcan.gc.ca/en/reference/licence)",
        description="Life expectancy at birth and at age 65 (three-year averages, 2006/2008 to 2022/2024) and "
        "premature, potentially avoidable, preventable and treatable mortality (age-standardized deaths per "
        "100,000, three-year averages) for Canada, the provinces and territories and the 2023 health regions. "
        "Life expectancy is a period estimate with 95% confidence intervals; small regions have wide intervals and "
        "some territorial values are not published. Health regions are provincial health administration areas; "
        "matching them to census divisions on the map is approximate.",
        used_for=["Longevity lens (health region, approximated to census divisions)", "Health advisor charts"],
    )

    def fetch(self, force=False):
        sc.fetch_table(self, PID_LE, force=force)
        sc.fetch_table(self, PID_MORT, force=force)

    def process(self):
        le = {"canada": {}, "provinces": {}, "health_regions": {}}
        periods, skipped = set(), 0
        raw = {}  # (tier, uid) -> {period: {age: {sex: {ch: v}}}}
        for header, r in sc.rows(self, PID_LE):
            d = dict(zip(header, r))
            tier, uid = _geo(d["DGUID"])
            if tier is None:
                skipped += 1
                continue
            p = d["REF_DATE"]
            periods.add(p)
            rec = le[tier].setdefault(uid, {"name": d["GEO"] if tier != "health_regions" else _short(d["GEO"])})
            if tier == "health_regions":
                rec["province"] = uid[:2]
            raw.setdefault((tier, uid), {}).setdefault(p, {}).setdefault(AGE[d["Age group"]], {}).setdefault(
                SEX[d["Sex"]], {})[LE_CH[d["Characteristics"]]] = sc.num(d["VALUE"])
        latest = max(periods, key=lambda s: s[-4:])
        for (tier, uid), byp in raw.items():
            rec = le[tier][uid]
            rec["latest"] = byp.get(latest)
            rec["series_at_birth_both"] = {p: byp[p].get("at_birth", {}).get("both", {}).get("v")
                                           for p in sorted(byp, key=lambda s: s[-4:])}
        ca = le["canada"]["01"]["latest"]["at_birth"]["both"]["v"]
        hr_vals = [h["latest"]["at_birth"]["both"]["v"] for h in le["health_regions"].values()
                   if h.get("latest") and h["latest"]["at_birth"]["both"]["v"] is not None]
        if not (70 < ca < 90) or not hr_vals or not all(55 < v < 95 for v in hr_vals):
            raise RuntimeError(f"life expectancy out of range: Canada {ca}, HR min/max {min(hr_vals)}/{max(hr_vals)}")
        if len(le["health_regions"]) < 90 or len(le["provinces"]) != 13:
            raise RuntimeError(f"LE coverage: {len(le['health_regions'])} HR, {len(le['provinces'])} PT")
        le_nulls = sum(1 for h in le["health_regions"].values()
                       if not h.get("latest") or h["latest"]["at_birth"]["both"]["v"] is None)

        mort = {"canada": {}, "provinces": {}, "health_regions": {}}
        mperiods = set()
        for header, r in sc.rows(self, PID_MORT):
            d = dict(zip(header, r))
            if d["Sex"] != "Both sexes":
                continue
            tier, uid = _geo(d["DGUID"])
            if tier is None:
                continue
            ind, ch = d["Indicators"], d["Characteristics"]
            if ind == "Mortality":
                key = MORT_CH.get(ch)
            elif ind == "Potential years of life lost" and ch == "Age-standardized rate":
                key = "pyll_asr"
            else:
                key = None
            if key is None:
                continue
            p = d["REF_DATE"]
            mperiods.add(p)
            rec = mort[tier].setdefault(uid, {"name": d["GEO"] if tier != "health_regions" else _short(d["GEO"])})
            if tier == "health_regions":
                rec["province"] = uid[:2]
            rec.setdefault(p, {}).setdefault(CAUSE[d["Selected causes of death"]], {})[key] = sc.num(d["VALUE"])
        mlatest = max(mperiods, key=lambda s: s[-4:])
        # range/consistency: avoidable = preventable + treatable (counts), ASR plausible
        bad = 0
        for tier in mort:
            for uid, rec in mort[tier].items():
                c = rec.get(mlatest, {})
                a, pv, t = (c.get(k, {}).get("n") for k in ("avoidable", "preventable", "treatable"))
                if None not in (a, pv, t) and abs(a - (pv + t)) > max(10, 0.01 * a):  # counts are rounded to 5
                    bad += 1
                asr = c.get("premature", {}).get("asr")
                if asr is not None and not 50 < asr < 2000:
                    raise RuntimeError(f"{uid}: premature ASR {asr}")
        if bad:
            raise RuntimeError(f"{bad} geos where avoidable != preventable + treatable")
        print(f"    LE: {len(le['health_regions'])} HRs, periods {min(periods)}..{latest}, Canada {ca} y, "
              f"{le_nulls} HRs without latest value, {skipped} peer-group rows skipped; "
              f"mortality: {len(mort['health_regions'])} HRs, latest {mlatest}")
        return {
            "vintage": f"Life expectancy {latest} (13-10-0988); mortality {mlatest} (13-10-0931); 2023 HR boundaries",
            "_files": [sc.raw_file(self, PID_LE), sc.raw_file(self, PID_MORT)],
            "le": {"periods": sorted(periods, key=lambda s: s[-4:]), "latest": latest, "unit": "years",
                   **{k: dict(sorted(v.items())) for k, v in le.items()}},
            "mortality": {"periods": sorted(mperiods), "latest": mlatest, "sex": "both sexes",
                          "unit": {"n": "deaths (3-year average)", "rate": "per 100,000 (crude)",
                                   "asr": "per 100,000, age-standardized", "pyll_asr":
                                   "potential years of life lost per 100,000, age-standardized"},
                          "causes": {v: k for k, v in CAUSE.items()},
                          **{k: dict(sorted(v.items())) for k, v in mort.items()}},
        }
