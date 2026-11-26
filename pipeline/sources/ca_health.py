"""CCHS health indicators by health region (StatCan table 13-10-0972), latest two-year period.

Canadian analogue of cdc_places.py, at health-region (not county) level: 13-10-0972 publishes Canadian Community
Health Survey two-year estimates for Canada, the provinces/territories and ~100 health regions (2023 boundaries).
The table is ~500 MB unzipped, so it is streamed out of the zip and filtered on the fly.
"""

from __future__ import annotations

import re
from collections import defaultdict

from ..core.source import Source, SourceInfo
from ._ca_util import dguid_uid, num, statcan_rows

URL = "https://www150.statcan.gc.ca/n1/tbl/csv/13100972-eng.zip"
FILE = "13100972-eng.zip"
AGE = "Total, 18 years and over"


def slug(s: str) -> str:
    s = re.sub(r"\(.*?\)", "", s.lower())
    return "_".join(re.findall(r"[a-z0-9]+", s))[:60]


class CAHealth(Source):
    info = SourceInfo(
        id="ca_health",
        title="Health characteristics by health region, CCHS two-year estimates (StatCan 13-10-0972)",
        publisher="Statistics Canada (Canadian Community Health Survey)",
        homepage="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1310097201",
        license="Statistics Canada Open Licence",
        description="Percent of adults (18+, both sexes) reporting each of ~27 health indicators (perceived health, "
        "obesity, diabetes, high blood pressure, daily smoking, heavy drinking, mood/anxiety disorder, life "
        "satisfaction, sense of community belonging, …) for each health region, province and Canada, latest "
        "two-year CCHS period. Survey estimates with 95% confidence intervals; StatCan suppresses unreliable cells "
        "(left null). Crude percents, not age-standardised. Health regions are provincial administrative areas "
        "that do not nest in census divisions; StatCan's health-region boundary files sit on a site that blocks "
        "scripted downloads, so the map join from health region to census division is approximate (by name and "
        "province) and is an estimate.",
        used_for=["Health lens: adult health indicators by health region (approximated to census divisions)"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force, expect_binary=True)

    def process(self):
        # pass 1 would cost another 500 MB read; keep everything for the two latest periods and pick at the end
        vals: dict[str, dict] = defaultdict(lambda: defaultdict(dict))  # period -> uid -> {ind: {...}}
        names, levels, indicators = {}, {}, {}
        periods = set()
        for r in statcan_rows(self.raw_dir / FILE, "13100972.csv"):
            if r["Age group"] != AGE or r["Sex"] != "Both sexes":
                continue
            ch = r["Characteristics"]
            field = {"Percent": "pct", "Low 95% confidence interval, percent": "lo",
                     "High 95% confidence interval, percent": "hi"}.get(ch)
            if field is None:
                continue
            level, uid = dguid_uid(r["DGUID"])
            if level == "0000":
                uid = "CA"
            elif level not in ("0002", "0007"):
                continue
            key = slug(r["Indicators"])
            indicators[key] = r["Indicators"]
            names[uid], levels[uid] = r["GEO"], level
            periods.add(r["REF_DATE"])
            v = num(r["VALUE"])
            vals[r["REF_DATE"]][uid].setdefault(key, {})[field] = v
        latest = max(periods)
        cur = vals[latest]
        hrs, prs, canada = {}, {}, None
        for uid, ind in cur.items():
            rec = {"name": names[uid], "values": {k: d.get("pct") for k, d in sorted(ind.items())},
                   "ci95": {k: [d.get("lo"), d.get("hi")] for k, d in sorted(ind.items()) if d.get("pct") is not None}}
            if levels[uid] == "0007":
                rec["province"] = uid[:2]
                rec["name"] = re.sub(r",\s*[^,]+$", "", names[uid])  # "Zone 1 - Western, Nova Scotia" -> "Zone 1 - Western"
                hrs[uid] = rec
            elif uid == "CA":
                canada = rec
            else:
                prs[uid] = rec
        if len(hrs) < 90:
            raise RuntimeError(f"{FILE}: only {len(hrs)} health regions in {latest}")
        nulls = sum(v is None for h in hrs.values() for v in h["values"].values())
        print(f"    {len(hrs)} health regions, {len(prs)} provinces, period {latest}, {len(indicators)} indicators; "
              f"{nulls} suppressed/blank HR cells")
        return {"vintage": f"CCHS {latest} (13-10-0972, 2023 health-region boundaries)", "period": latest,
                "_files": [FILE], "unit": "percent of persons 18+ (crude, both sexes)",
                "age_group": AGE, "indicators": dict(sorted(indicators.items())),
                "canada": canada, "provinces": dict(sorted(prs.items())), "health_regions": dict(sorted(hrs.items()))}
