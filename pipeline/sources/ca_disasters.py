"""Canadian disasters: Canadian Disaster Database (Public Safety Canada) + National Fire Database fire points (NRCan CFS).

Canadian analogue of openfema.py (declared disasters) and noaa_billion.py (costly events). The CDD lists ~1,500
significant events since 1900, each with a representative point and (often incomplete) costs. The NFDB point file
(~420,000 agency-reported wildfires since 1946, ~25 MB zipped) is summarised here: by year × reporting agency
(province/territory or Parks Canada), and as burned area on a 0.5° grid, rather than shipped as points.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections import defaultdict
from datetime import date, timedelta

from ..core.source import Source, SourceInfo
from ._ca_util import PR_ABBR, num
from ._resource_util import download_checked, xlsx_rows

CDD_URL = ("https://open.canada.ca/data/dataset/1c3d15f9-9cfa-4010-8462-0d67e493d9b9/resource/"
           "c701e05e-4554-4c96-b7c9-0ec4a845fe91/download/cdd-extract-1.xlsx")
CDD_FILE = "cdd-extract.xlsx"
NFDB_URL = "https://cwfis.cfs.nrcan.gc.ca/downloads/nfdb/fire_pnt/current_version/NFDB_point_txt.zip"
NFDB_FILE = "NFDB_point_txt.zip"
BILLION = 1e9
GRID_DEG = 0.5
GRID_SINCE = 1990  # the gridded burned-area summary covers GRID_SINCE..latest (older records are patchier)
_PT = re.compile(r"POINT\s*\(\s*([-\d.eE]+)\s+([-\d.eE]+)\s*\)")


def _excel_date(v) -> str | None:
    f = num(v)
    if f is None or f <= 0:
        return None
    return (date(1899, 12, 30) + timedelta(days=int(f))).isoformat()


class CADisasters(Source):
    info = SourceInfo(
        id="ca_disasters",
        title="Canadian Disaster Database events and National Fire Database wildfire summaries",
        publisher="Public Safety Canada (CDD); Natural Resources Canada, Canadian Forest Service (NFDB)",
        homepage="https://open.canada.ca/data/en/dataset/1c3d15f9-9cfa-4010-8462-0d67e493d9b9",
        license="Open Government Licence – Canada",
        description="CDD: significant natural, technological and conflict events since 1900 that meet Public "
        "Safety Canada's criteria (≥10 deaths, ≥100 affected, an appeal for help, or federal/provincial "
        "assistance), each with one representative point, deaths, injuries, evacuees and costs. Costs are nominal "
        "dollars and mostly government (DFAA) payouts plus insured losses: they are known for only ~40% of events "
        "and understate total damage. Events with TOTAL_COST ≥ $1 B nominal are flagged as "
        "billion-dollar disasters (Canada has no open CPI-adjusted list; IBC/CatIQ data is proprietary). NFDB: "
        "wildfires reported by provincial, territorial and Parks Canada fire agencies since 1946, summarised as "
        "fire counts and area burned (ha) by year × agency and on a 0.5° grid since 1990. Reporting thresholds "
        "and completeness differ by agency and decade, so early years are under-counted.",
        used_for=["Disaster markers (≥ $1 B CDD events)", "Hazard lens: disaster counts and wildfire area burned"],
    )

    def fetch(self, force=False):
        if not download_checked(self, CDD_URL, CDD_FILE, force=force, magic=b"PK"):
            raise RuntimeError("Canadian Disaster Database xlsx not available")
        self.download(NFDB_URL, NFDB_FILE, force=force, expect_binary=True)

    # --- CDD ------------------------------------------------------------------------------------
    def _cdd(self):
        header, events = None, []
        for row in xlsx_rows(self.raw_dir / CDD_FILE):
            if header is None:
                header = {v.split(" /")[0].strip(): k for k, v in row.items()}
                continue

            def g(col):
                v = row.get(header[col])
                return None if v in (None, "", "NULL") else v

            m = _PT.search(g("GEOG_OBJ") or "")
            provs = [PR_ABBR[p] for p in (g("PROVINCES_AFFECTED") or "").split() if p in PR_ABBR]
            start = _excel_date(g("EVENT_START_DATE"))

            def n(col):
                v = num(g(col))
                return round(v) if v is not None else None

            events.append({
                "id": g("EVENT_ID"), "category": g("EVENT_CATEGORY_NAME"), "group": g("EVENT_GROUP_NAME"),
                "subgroup": g("EVENT_SUBGROUP_NAME"), "type": g("EVENT_TYPE"), "type_desc": g("EVENT_TYPE_DESCRIPTION"),
                "start": start, "end": _excel_date(g("EVENT_END_DATE")), "year": int(start[:4]) if start else None,
                "place": g("PLACE"), "provinces": provs,
                "lon": round(float(m.group(1)), 4) if m else None, "lat": round(float(m.group(2)), 4) if m else None,
                "dead": n("DEAD"), "injured": n("INJURED"), "evacuated": n("EVACUATED"),
                "total_cost_cad": n("TOTAL_COST"), "fed_dfaa_cad": n("FED_DFAA_PAYMENTS"),
                "insurance_cad": n("INSURANCE_PAYMENTS"),
            })
        return events

    # --- NFDB -----------------------------------------------------------------------------------
    def _nfdb(self):
        by_year: dict[int, dict] = defaultdict(lambda: defaultdict(lambda: {"fires": 0, "area_ha": 0.0}))
        grid: dict[str, float] = defaultdict(float)
        causes: dict[str, int] = defaultdict(int)
        big: list[dict] = []
        n = bad = 0
        with zipfile.ZipFile(self.raw_dir / NFDB_FILE) as z:
            name = next(x for x in z.namelist() if x.lower().endswith(".txt"))
            with z.open(name) as f:
                for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig", errors="replace", newline="")):
                    y = int(num(r.get("YEAR")) or -1)
                    if y < 1900:
                        bad += 1
                        continue
                    ha = max(num(r.get("SIZE_HA")) or 0.0, 0.0)
                    ag = (r.get("SRC_AGENCY") or "").strip() or "?"
                    key = PR_ABBR.get(ag, ag)  # PRUID, or 'PC' (Parks Canada) as reported
                    rec = by_year[y][key]
                    rec["fires"] += 1
                    rec["area_ha"] += ha
                    causes[(r.get("CAUSE") or "U").strip() or "U"] += 1
                    n += 1
                    lat, lon = num(r.get("LATITUDE")), num(r.get("LONGITUDE"))
                    if lat is None or lon is None or not (40 <= lat <= 84 and -142 <= lon <= -50):
                        continue
                    if y >= GRID_SINCE and ha > 0:
                        gx = (lon // GRID_DEG) * GRID_DEG + GRID_DEG / 2
                        gy = (lat // GRID_DEG) * GRID_DEG + GRID_DEG / 2
                        grid[f"{gx:.2f},{gy:.2f}"] += ha
                    if ha >= 100000:
                        big.append({"id": r.get("NFDBFIREID"), "name": (r.get("FIRENAME") or "").strip() or None,
                                    "year": y, "agency": ag, "area_ha": round(ha), "lon": round(lon, 3),
                                    "lat": round(lat, 3), "cause": (r.get("CAUSE") or "").strip() or None})
        years = sorted(by_year)
        out = {str(y): {k: {"fires": v["fires"], "area_ha": round(v["area_ha"])} for k, v in sorted(by_year[y].items())}
               for y in years}
        return {"years": [years[0], years[-1]], "fires": n, "skipped_no_year": bad, "by_year": out,
                "causes": dict(sorted(causes.items())), "grid_deg": GRID_DEG, "grid_since": GRID_SINCE,
                "grid_area_ha": {k: round(v) for k, v in sorted(grid.items())},
                "fires_over_100k_ha": sorted(big, key=lambda b: -b["area_ha"])}

    def process(self):
        events = self._cdd()
        if len(events) < 1000:
            raise RuntimeError(f"{CDD_FILE}: only {len(events)} events")
        billion = sorted((e for e in events if (e["total_cost_cad"] or 0) >= BILLION),
                         key=lambda e: -e["total_cost_cad"])
        counts: dict[str, dict] = defaultdict(lambda: defaultdict(int))
        for e in events:
            for p in e["provinces"]:
                counts[p][e["type"] or "?"] += 1
        fires = self._nfdb()
        with zipfile.ZipFile(self.raw_dir / NFDB_FILE) as z:
            nfdb_name = next(x for x in z.namelist() if x.lower().endswith(".txt"))
        print(f"    CDD {len(events)} events ({sum(e['lon'] is not None for e in events)} with points), "
              f"{len(billion)} ≥ $1B: {[(e['place'], e['year']) for e in billion]}; NFDB {fires['fires']:,} fires "
              f"{fires['years']}, {len(fires['grid_area_ha'])} grid cells, {len(fires['fires_over_100k_ha'])} fires ≥100k ha")
        return {"vintage": f"Canadian Disaster Database extract; NFDB points ({nfdb_name})",
                "_files": [CDD_FILE, NFDB_FILE],
                "cdd": {"unit": "CAD nominal", "rule": "TOTAL_COST ≥ $1,000,000,000 nominal (not CPI-adjusted)",
                        "events": events, "billion_dollar": [e["id"] for e in billion],
                        "counts_by_province_type": {p: dict(sorted(c.items())) for p, c in sorted(counts.items())}},
                "nfdb": fires}
