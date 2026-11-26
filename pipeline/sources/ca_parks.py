"""Parks Canada: national park legislative boundaries (NRCan CLSS) + attendance by place (last 3 fiscal years).

Canadian analogue of nps.py + nps_visits.py combined. Boundaries come from the CLSS Administrative Boundaries
MapServer layer 1 (National Parks of Canada, NP Reserves, Rouge NUP, Saguenay–St. Lawrence Marine Park), simplified
server-side. Attendance is one CSV per fiscal year on open.canada.ca (one row per Parks Canada *place*: parks, historic
sites, marine conservation areas), joined to the polygons by normalised name.
"""

from __future__ import annotations

import csv
import io
import re

from ..core.geo import load_geojson
from ..core.source import Source, SourceInfo
from ._ca_util import fold, largest_ring_centre, num
from ._resource_util import download_checked
from ._ca_util import polygon_area_km2, simplify_rings

# Parks Canada's own "Places administered by Parks Canada" layer (open.canada.ca e1f0c975…, OGL). The NRCan CLSS
# MapServer (proxyinternet.nrcan-rncan.gc.ca, layer 1) has the same legislative boundaries, but its TLS chain lacks
# an intermediate certificate and fails verification in Python's urllib, so it is not used. This hosted layer ignores
# maxAllowableOffset; geometryPrecision=3 (~100 m) keeps the download ~35 MB and rings are simplified locally.
SERVICE = ("https://services2.arcgis.com/wCOMu5IS7YdSyPNx/arcgis/rest/services/"
           "vw_Places_Public_lieux_public_APCA/FeatureServer/0")
BOUNDS_Q = SERVICE + "/query?where=1%3D1&outFields=BAID,PLACE_TYPE_E,DESC_EN,DESC_FR&geometryPrecision=3&outSR=4326&f=geojson"
OD = "https://open.canada.ca/data/dataset/"
# The three latest complete fiscal years (Apr–Mar). Each year is its own open.canada.ca dataset.
ATTENDANCE = {
    "2025-26": OD + "1e2bd6b2-d6c7-415b-8c95-f5f6b2459759/resource/73609a87-77f6-4a69-bd96-b8e3f3451aa7/download/parks-canada-attendance-2025_26.csv",
    "2024-25": OD + "59fb63af-67ae-4495-9c05-d121360aaeb4/resource/35f76db5-3080-4b99-a343-884c221c9487/download/parks-canada-attendance-2024_25.csv",
    "2023-24": OD + "f3288c4d-a273-440e-8693-268ce876fec1/resource/7f58c813-9a00-4223-b142-ef9aa9099681/download/parks-canada-attendance-2023_24.csv",
}
RINGS_MIN_KM2 = 100

# National parks in the attendance file that have no polygon in the layer. Approximate
# park-centre coordinates, hand-entered (estimate, ~5 km): used only to place a point.
NO_POLYGON = {
    "bruce peninsula": (-81.53, 45.19), "pukaskwa": (-85.95, 48.20), "sable island": (-59.91, 43.93),
    "fathom five": (-81.70, 45.30), "gulf islands": (-123.30, 48.77), "rouge": (-79.17, 43.82),
}

_DROP = re.compile(r"\b(national (park|parks|marine park|urban park|marine conservation area( reserve)?)|"
                   r"park reserve|reserve|of canada|and (national )?historic site|and reserve|marine park|"
                   r"and haida heritage site|national marine conservation area( reserve)?|urban park)\b")


def park_key(name: str) -> str:
    return " ".join(_DROP.sub(" ", fold(name)).split())


def place_type(name: str) -> str:
    n = fold(name)
    if "marine conservation area" in n or "marine park" in n:
        return "marine"
    if "urban park" in n:
        return "urban_park"
    if "national park" in n:
        return "national_park"
    if "historic site" in n or "heritage" in n or "canal" in n:
        return "historic_site"
    return "other"


def _read_attendance(path) -> list[tuple[str, int | None, str | None]]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    rows = list(csv.reader(io.StringIO(text)))
    out = []
    for r in rows[1:]:
        if len(r) < 2 or not r[0].strip() or " = " in r[0]:  # skip footnotes ("UR = UNABLE TO REPORT")
            continue
        v = num(r[1])
        flag = None if v is not None else (r[1].strip() or "blank")
        out.append((" ".join(r[0].split()), int(v) if v is not None else None, flag))
    return out


class CAParks(Source):
    info = SourceInfo(
        id="ca_parks",
        title="Parks Canada: national park boundaries and attendance by place (last 3 fiscal years)",
        publisher="Parks Canada Agency",
        homepage="https://open.canada.ca/data/en/dataset/59fb63af-67ae-4495-9c05-d121360aaeb4",
        license="Open Government Licence – Canada",
        description="Boundaries of the places Parks Canada administers as areas (national parks, park reserves, "
        "national marine conservation areas, Rideau Canal and Trent–Severn Waterway; ~100 m precision, simplified "
        "to ~500 m), joined by name to Parks "
        "Canada's attendance counts per place for the three latest fiscal years (April–March). Attendance counts "
        "'person-visits' with each place's own method (gate counts, vehicle counters × multipliers), so it is "
        "comparable only within like place types. 'UR' (unable to report) and 'TC' (temporarily closed) years are left "
        "out of the 3-year average. Mount Revelstoke and Glacier are reported together; their combined count is "
        "split by park area (an estimate). Parks missing from the layer (Gulf Islands, Rouge) get a "
        "hand-entered approximate centre point (estimate).",
        used_for=["Wonders: national parks and historic sites ranked by 3-year average attendance",
                  "Protected land under the largest parks"],
    )

    def fetch(self, force=False):
        if not download_checked(self, BOUNDS_Q, "boundaries.geojson", force=force, magic=b"{"):
            raise RuntimeError("Parks Canada places layer could not be downloaded")
        download_checked(self, SERVICE + "?f=json", "layer.json", force=force, magic=b"{")
        for fy, url in ATTENDANCE.items():
            if not download_checked(self, url, f"attendance_{fy}.csv", force=force):
                raise RuntimeError(f"Parks Canada attendance {fy} not available: {url}")

    def process(self):
        years = sorted(ATTENDANCE)
        # --- polygons, grouped by park key (Kluane NP + Kluane NPR share one attendance row) ---
        parks: dict[str, dict] = {}
        for f in load_geojson(self.raw_dir / "boundaries.geojson"):
            p, g = f["properties"], f.get("geometry")
            if not g:
                continue
            key = park_key(p["DESC_EN"])
            area = polygon_area_km2(g) or 0.0
            u = parks.setdefault(key, {"ids": [], "name": None, "name_fr": None, "type": None,
                                       "area_km2": 0.0, "_parts": []})
            u["ids"].append(p["BAID"])
            u["_parts"].append((area, g, p))
            u["area_km2"] += area
        for key, u in parks.items():
            u["_parts"].sort(key=lambda t: -t[0])
            area, g, p = u["_parts"][0]
            u["name"] = " ".join(p["DESC_EN"].split())
            u["name_fr"] = " ".join((p.get("DESC_FR") or "").split()) or None
            u["type"] = p.get("PLACE_TYPE_E")
            c = largest_ring_centre(g)
            u["lon"], u["lat"] = round(c[0], 4), round(c[1], 4)
            rings = []
            for a, gg, _ in u["_parts"]:
                if a >= RINGS_MIN_KM2:
                    rings += simplify_rings(gg, 0.005)
            u["rings"] = rings or None
            u["area_km2"] = round(u["area_km2"], 1)
            u["attendance"] = {fy: None for fy in years}
            u["attendance_places"] = []
        # --- attendance ---
        places: dict[str, dict] = {}
        for fy in years:
            for name, v, flag in _read_attendance(self.raw_dir / f"attendance_{fy}.csv"):
                pl = places.setdefault(name, {"type": place_type(name), "attendance": {y: None for y in years},
                                              "flags": {}, "park": None})
                pl["attendance"][fy] = v
                if flag:
                    pl["flags"][fy] = flag
        unmatched_np = []
        for name, pl in places.items():
            vals = [v for v in pl["attendance"].values() if v is not None]
            pl["avg3"] = round(sum(vals) / len(vals)) if vals else None
            pl["years_reported"] = len(vals)
            key = park_key(name)
            if pl["type"] not in ("national_park", "marine", "urban_park") and key not in parks:
                continue
            if "revelstoke and glacier" in key:
                targets = [k for k in ("mount revelstoke", "glacier") if k in parks]
            elif key in parks:
                targets = [key]
            else:
                targets = []
            if not targets:
                if key in NO_POLYGON:
                    lon, lat = NO_POLYGON[key]
                    parks[key] = {"ids": [], "name": name, "name_fr": None, "type": "National Park (no polygon in layer)",
                                  "area_km2": None, "lon": lon, "lat": lat, "rings": None,
                                  "approx_point": True, "attendance": dict(pl["attendance"]),
                                  "attendance_places": [name]}
                    pl["park"] = key
                elif pl["type"] == "national_park":
                    unmatched_np.append(name)
                continue
            tot_area = sum(parks[t]["area_km2"] or 0 for t in targets) or 1
            for t in targets:
                share = (parks[t]["area_km2"] or 0) / tot_area if len(targets) > 1 else 1.0
                for y, v in pl["attendance"].items():
                    if v is not None:
                        parks[t]["attendance"][y] = (parks[t]["attendance"][y] or 0) + round(v * share)
                parks[t]["attendance_places"].append(name)
                if len(targets) > 1:
                    parks[t]["attendance_split_by_area"] = True
            pl["park"] = targets[0] if len(targets) == 1 else targets
        for u in parks.values():
            u.pop("_parts", None)
            vals = [v for v in u["attendance"].values() if v is not None]
            u["avg3"] = round(sum(vals) / len(vals)) if vals else None
        top = sorted(((u["avg3"] or 0, u["name"]) for u in parks.values()), reverse=True)[:3]
        print(f"    {len(parks)} parks ({sum(1 for u in parks.values() if u['rings'])} with outlines), "
              f"{len(places)} attendance places; top: {top}; national parks without a polygon match: {unmatched_np}")
        return {"vintage": f"Parks Canada places layer (live) + Parks Canada attendance FY{years[0]}–FY{years[-1]}",
                "_files": ["boundaries.geojson"] + [f"attendance_{fy}.csv" for fy in years],
                "fiscal_years": years, "unit": "person-visits per fiscal year (Apr–Mar)",
                "parks": dict(sorted(parks.items())), "places": dict(sorted(places.items())),
                "unmatched_national_parks": unmatched_np}
