"""Lake Erie cyanobacteria harmful algal bloom (HAB) severity index, 2000 -> latest (NOAA NCCOS).

File: NOAA_NCCOS_2000to2025_Curated_LE_Annual_Severity.xlsx (sheet 1: year, total_CI_max, total_area_km2_max,
total_CI_avg_30d, total_area_km2_avg_30d, severity_index, Date_max [Excel serial]; sheet 2: metadata).
Parsed with zipfile + regex (stdlib only). SI is floored at 0.3 by NOAA; 2011 = 10 by construction (scale
anchored on 2005 and 2011); NCCOS notes the series was re-curated after 2024, so values can differ from older
bulletins.
Interim: {years: {YYYY: {severity, ci_max, area_km2_max, ci_30d, area_km2_30d, date_max}}, worst, latest}
"""

from __future__ import annotations

import datetime as dt
import re
import zipfile

from ..core.source import Source, SourceInfo

URL = ("https://nccospublicstor.blob.core.windows.net/hab-data/bulletins/lake-erie/2025/"
       "NOAA_NCCOS_2000to2025_Curated_LE_Annual_Severity.xlsx")
FILE = "le_severity.xlsx"
COLS = {"severity_index": "severity", "total_CI_max": "ci_max", "total_area_km2_max": "area_km2_max",
        "total_CI_avg_30d": "ci_30d", "total_area_km2_avg_30d": "area_km2_30d"}


def _sheet_rows(z: zipfile.ZipFile, name: str) -> list[list[str]]:
    ss = [re.sub(r"<[^>]+>", "", s) for s in re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode(), re.S)]
    out = []
    for r in re.findall(r"<row[^>]*>(.*?)</row>", z.read(name).decode(), re.S):
        row = []
        for c in re.finditer(r'<c r="[A-Z]+\d+"([^>]*?)(?:/>|>(.*?)</c>)', r, re.S):
            v = re.search(r"<v>(.*?)</v>", c.group(2) or "")
            v = v.group(1) if v else ""
            row.append(ss[int(v)] if 't="s"' in c.group(1) and v else v)
        out.append(row)
    return out


class CaWaterHab(Source):
    info = SourceInfo(
        id="ca_water_hab",
        title="Lake Erie harmful algal bloom severity index, 2000 to present",
        publisher="NOAA National Centers for Coastal Ocean Science (NCCOS) HAB Monitoring Program",
        homepage="https://coastalscience.noaa.gov/science-areas/habs/hab-forecasts/lake-erie/",
        license="US Government work, public domain (17 U.S.C. 105)",
        description="Satellite-derived size of Lake Erie's late-summer cyanobacteria (Microcystis) bloom each year "
        "since 2000: the severity index (0.3 to 10+; 2011 = 10 by definition, values below 0.3 set to 0.3), peak "
        "bloom area in km2 and the date of the peak. Covers the western basin, mostly US waters but reaching the "
        "Ontario shore.",
        used_for=["Lakes advisor: Lake Erie algae timeline", "Water-quality lens on Lake Erie"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force, expect_binary=True)

    def process(self) -> dict:
        with zipfile.ZipFile(self.raw_dir / FILE) as z:
            rows = _sheet_rows(z, "xl/worksheets/sheet1.xml")
        head = rows[0]
        years = {}
        for r in rows[1:]:
            d = dict(zip(head, r))
            if not d.get("year", "").isdigit():
                continue
            rec = {v: (round(float(d[k]), 2) if d.get(k) not in (None, "") else None) for k, v in COLS.items()}
            dm = d.get("Date_max")
            rec["date_max"] = (dt.date(1899, 12, 30) + dt.timedelta(days=int(float(dm)))).isoformat() if dm else None
            years[d["year"]] = rec
        worst = max(years, key=lambda y: years[y]["severity"] or 0)
        last = max(years)
        print(f"  {len(years)} years; worst {worst} SI {years[worst]['severity']}; {last} SI {years[last]['severity']}")
        return {"years": years, "worst": worst, "latest": last, "vintage": f"NCCOS curated 2000-{last}",
                "_files": [FILE]}
