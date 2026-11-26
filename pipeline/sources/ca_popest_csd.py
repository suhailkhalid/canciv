"""Population estimates, July 1, by census subdivision, 2021 boundaries (StatCan 17-10-0155), 2016 → latest.

Interim (`data`): years ["2016", ..., latest], latest, csds {CSDUID: {name, pop: {year: persons}}}.
Total gender, all ages only. Estimates (postcensal after 2021; the latest years are preliminary and get revised).
Keys = 2021 CSDUID (DGUID 2021A0005xxxxxxx). '..' / suppressed → null.
"""

from __future__ import annotations

import re

from ..core.source import Source, SourceInfo
from . import _statcan as sc

PID = "17100155"
FIRST_YEAR = 2016


class CaPopestCsd(Source):
    info = SourceInfo(
        id="ca_popest_csd",
        title="Population estimates, July 1, by census subdivision, 2021 boundaries (17-10-0155)",
        publisher="Statistics Canada, Demographic Estimates Program",
        homepage=sc.TABLE_HOME.format(pid=PID),
        license="Statistics Canada Open Licence (https://www.statcan.gc.ca/en/reference/licence)",
        description="Estimated population on July 1 of each year for every census subdivision (municipality) on "
        "2021 boundaries. Estimates, revised each year; the latest years are preliminary.",
        used_for=["Municipality population (latest estimate)"],
    )

    def fetch(self, force=False):
        sc.fetch_table(self, PID, force=force)

    def process(self):
        csds, years = {}, set()
        for header, r in sc.rows(self, PID):
            d = dict(zip(header, r))
            y = d["REF_DATE"][:4]
            if int(y) < FIRST_YEAR or not d["DGUID"].startswith("2021A0005"):
                continue
            if not d.get("Gender", "Total").startswith("Total") or not d.get("Age group", "All ages").startswith("All"):
                continue
            uid = d["DGUID"][9:]
            years.add(y)
            rec = csds.setdefault(uid, {"name": re.sub(r"\s*\([^)]*\)\s*$", "", d["GEO"].split(",")[0]), "pop": {}})
            rec["pop"][y] = sc.num(d["VALUE"])
        latest = max(years)
        if len(csds) < 3000:
            raise RuntimeError(f"only {len(csds)} CSDs")
        for uid, rec in csds.items():
            for y, v in rec["pop"].items():
                if v is not None and v < 0:
                    raise RuntimeError(f"{uid} {y} = {v}")
        tor = csds.get("3520005", {}).get("pop", {}).get(latest)
        print(f"    {len(csds)} CSDs, {min(years)}..{latest}; Toronto {latest} = {tor}")
        return {
            "vintage": f"Population estimates July 1, {min(years)}–{latest}, CSD 2021 boundaries (17-10-0155)",
            "_files": [sc.raw_file(self, PID)],
            "years": sorted(years), "latest": latest, "csds": csds,
        }
