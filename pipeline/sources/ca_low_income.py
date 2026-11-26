"""Census 2021 low-income status (LIM-AT / LIM-BT) by province, census division and census subdivision (98-10-0103).

98-10-0103 is a wide Census table: one row per (geo, gender, income year, age), one column per low-income status.
It carries **two income reference years: 2020 (Census 2021) and 2015 (Census 2016, re-tabulated on 2021
geography)**. It does NOT contain 2019 — the research note (06 §T1) was wrong on that point; checked against the
downloaded file (`Year (2)` members are exactly "2020" and "2015").

2020 incomes include the large temporary pandemic transfers (CERB, CRB, enhanced GST credit / CCB top-ups), which
pushed LIM-AT prevalence down artificially in 2020 (Canada 11.1 % in 2020 vs 14.4 % in 2015). Every record therefore
keeps both years and the interim carries `pandemic_flag` text for 2020.

Interim (`data`):
    years: ["2020", "2015"]
    ages:  {key: label}  total / 0_17 / 18_64 is NOT published, so we keep the published groups as-is
    canada: rec, provinces: {PRUID: rec}, cds: {CDUID: rec}, csds: {CSDUID: rec}
    rec = {name, "2020": {age_key: {pop, low, pct, pct_bt}}, "2015": {...}}
        pop  = persons in the LIM-AT universe (total, private households, income status determined)
        low  = persons in low income (LIM-AT)
        pct  = prevalence of low income, LIM-AT (%), as published (not recomputed)
        pct_bt = prevalence, LIM-BT (%)
    Suppressed cells ('x', '...', '..', blank) stay null. Counts are randomly rounded to 5 by StatCan.
Gender: "Total - Gender" only.
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from . import _statcan as sc

PID = "98100103"
AGES = {
    "Total - Age": "all",
    "0 to 17 years": "0_17",
    "0 to 5 years": "0_5",
    "6 to 17 years": "6_17",
    "18 to 24 years": "18_24",
    "25 to 54 years": "25_54",
    "55 to 64 years": "55_64",
    "65 years and over": "65_plus",
}
COLS = {
    "pop": "Total - Individual low-income status based on low-income measure, after tax (LIM-AT)",
    "low": "In low income (LIM-AT)",
    "pct": "Prevalence of low income (LIM-AT) (%)",
    "pct_bt": "Prevalence of low income (LIM-BT) (%)",
}
PANDEMIC = ("2020 income year: pandemic-era government transfers (CERB/CRB, one-time GST credit and Canada Child "
            "Benefit top-ups, etc.) temporarily raised low incomes, so 2020 LIM-AT prevalence is artificially low "
            "compared with other years. Use 2015 (Census 2016 income year, on 2021 geography) or label 2020.")


def _wide_columns_loose(header):
    """'Individual low-income status (8):Prevalence ... (%)[4]' -> label. (No space after ':' in this table.)"""
    import re
    out = {}
    for i, h in enumerate(header):
        m = re.match(r"^[^:]+:(.*?)\[\d+\]\s*$", h)
        if m:
            out[m.group(1).strip()] = i
    return out


class CALowIncome(Source):
    info = SourceInfo(
        id="ca_low_income",
        title="Low-income status (LIM-AT) by census division and subdivision, Census 2021 (StatCan 98-10-0103)",
        publisher="Statistics Canada (Census of Population 2021)",
        homepage=sc.TABLE_HOME.format(pid=PID),
        license="Statistics Canada Open Licence (https://www.statcan.gc.ca/en/reference/licence)",
        description="Share of people living below the low-income measure after tax (LIM-AT), from the 2021 Census, "
        "for every province, census division and census subdivision, for income years 2020 and 2015 (the 2015 "
        "figures come from the 2016 Census, re-tabulated by StatCan on 2021 boundaries). LIM-AT is a relative "
        "measure: a household is in low income if its size-adjusted after-tax income is under half the national "
        "median. 2020 incomes were boosted by temporary pandemic benefits (CERB etc.), so 2020 rates are "
        "unusually low. Counts are randomly rounded by Statistics Canada and small areas may be suppressed.",
        used_for=["Poverty lens (CD)", "Municipality low-income stat (CSD)"],
    )

    def fetch(self, force=False):
        sc.fetch_table(self, PID, force=force)

    def process(self):
        out = {"canada": None, "provinces": {}, "cds": {}, "csds": {}}
        cols = None
        years = set()
        for header, r in sc.rows(self, PID):
            if cols is None:
                w = _wide_columns_loose(header)
                cols = {k: w[v] for k, v in COLS.items()}
                gi, yi, ai = sc.col(header, "Gender"), sc.col(header, "Year"), sc.col(header, "Age")
            if r[gi] != "Total - Gender":
                continue
            age = AGES.get(r[ai])
            if age is None:
                raise RuntimeError(f"unexpected age member {r[ai]!r}")
            lvl, uid = sc.geo(r[2])
            tgt = {"canada": None, "pr": "provinces", "cd": "cds", "csd": "csds"}.get(lvl, "skip")
            if tgt == "skip":
                continue
            y = r[yi]
            years.add(y)
            vals = {k: sc.num(r[i]) for k, i in cols.items()}
            if tgt is None:
                rec = out["canada"] = out["canada"] or {"name": r[1]}
            else:
                rec = out[tgt].setdefault(uid, {"name": r[1]})
            rec.setdefault(y, {})[age] = vals

        # sanity: years, coverage, ranges, internal consistency
        if years != {"2020", "2015"}:
            raise RuntimeError(f"unexpected income years {years}")
        if not (13 == len(out["provinces"]) and len(out["cds"]) >= 290 and len(out["csds"]) > 4000):
            raise RuntimeError(f"coverage: {len(out['provinces'])} pr, {len(out['cds'])} cd, {len(out['csds'])} csd")
        bad = 0
        for tier in ("provinces", "cds", "csds"):
            for uid, rec in out[tier].items():
                for y in years:
                    for a, v in rec.get(y, {}).items():
                        p = v["pct"]
                        if p is not None and not 0 <= p <= 100:
                            raise RuntimeError(f"{uid} {y} {a}: pct {p}")
                        if p is not None and v["pop"] and v["low"] is not None and v["pop"] >= 1000:
                            if abs(100 * v["low"] / v["pop"] - p) > 0.6:
                                bad += 1
        if bad:
            raise RuntimeError(f"{bad} records where low/pop disagrees with published prevalence")
        # provinces' LIM-AT universe should add to Canada's
        for y in years:
            s = sum(p[y]["all"]["pop"] for p in out["provinces"].values())
            if abs(s - out["canada"][y]["all"]["pop"]) > 100:
                raise RuntimeError(f"{y}: province pop sum {s} != Canada {out['canada'][y]['all']['pop']}")
        nulls = sum(rec.get("2020", {}).get("all", {}).get("pct") is None for rec in out["csds"].values())
        print(f"    {len(out['cds'])} CDs, {len(out['csds'])} CSDs ({nulls} CSDs with suppressed 2020 prevalence); "
              f"Canada LIM-AT 2020 {out['canada']['2020']['all']['pct']} %, 2015 {out['canada']['2015']['all']['pct']} %")
        return {
            "vintage": "Census 2021 (income years 2020 and 2015), table 98-10-0103, 2021 geography",
            "_files": [sc.raw_file(self, PID)],
            "years": ["2020", "2015"],
            "latest": "2020",
            "pandemic_flag": {"2020": PANDEMIC},
            "unit": {"pop": "persons", "low": "persons", "pct": "percent", "pct_bt": "percent"},
            "ages": {v: k for k, v in AGES.items()},
            "measure": "LIM-AT (low-income measure, after tax), persons in private households",
            "canada": out["canada"],
            "provinces": dict(sorted(out["provinces"].items())),
            "cds": dict(sorted(out["cds"].items())),
            "csds": dict(sorted(out["csds"].items())),
        }
