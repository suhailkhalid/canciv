"""NACEI power plants (Canada): all-fuel plants >= 100 MW (layer 15) + renewable plants >= 1 MW (layer 28).

Canadian stand-in for eia_860m. One ArcGIS GeoJSON query per layer (maxRecordCount 10,000; Canada has ~250 and
~1,050 rows). The two layers overlap (a large hydro dam is in both), so plants are merged by name + location. The
output keeps the eia_860m shape ("plants" with a per-fuel "fuels" dict sorted by MW) so builders can reuse logic;
NACEI has no generator counts or in-service years, so those are None.
"""

from __future__ import annotations

import math

from ..core.geo import load_geojson
from ..core.source import Source, SourceInfo
from ._resource_util import download_checked

SERVICE = "https://geoappext.nrcan.gc.ca/arcgis/rest/services/NACEI/energy_infrastructure_of_north_america_en/MapServer"
LAYERS = {15: "plants_ge100mw.geojson", 28: "renew_ge1mw.geojson"}
QUERY = "/{n}/query?where=Country%3D%27Canada%27&outFields=*&outSR=4326&f=geojson"

PRUID = {
    "newfoundland and labrador": "10", "prince edward island": "11", "nova scotia": "12", "new brunswick": "13",
    "quebec": "24", "québec": "24", "ontario": "35", "manitoba": "46", "saskatchewan": "47", "alberta": "48",
    "british columbia": "59", "yukon": "60", "yukon territory": "60", "northwest territories": "61", "nunavut": "62",
}

# NACEI capacity column → eia_860m fuel category (pumped storage folded into hydro, tidal kept apart).
FUEL_COLS = {"Coal_MW": "coal", "NG_MW": "gas", "Crude_MW": "oil", "Other_MW": "other", "Hydro_MW": "hydro",
             "HydroPS_MW": "hydro", "Nuclear_MW": "nuclear", "Solar_MW": "solar", "Wind_MW": "wind",
             "Geo_MW": "geothermal", "Bio_MW": "bio", "Tidal_MW": "tidal"}
MERGE_KM = 3.0


def _km(a, b) -> float:
    dlat = math.radians(b[1] - a[1])
    dlon = math.radians(b[0] - a[0]) * math.cos(math.radians((a[1] + b[1]) / 2))
    return 6371 * math.hypot(dlat, dlon)


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _text(v) -> str:
    return " ".join(str(v).split()) if v not in (None, "") else ""


class CaPowerPlants(Source):
    info = SourceInfo(
        id="ca_power_plants",
        title="Power plants in Canada (NACEI: all plants 100 MW or more, renewable plants 1 MW or more), August 2017",
        publisher="Natural Resources Canada, North American Cooperation on Energy Information (NACEI, with U.S. EIA "
        "and Mexico SENER)",
        homepage="https://open.canada.ca/data/en/dataset/a6ec2e1a-15e9-44e7-a6dd-bd7d8ebd2fde",
        license="Open Government Licence – Canada",
        description="One point per generating station with total capacity and capacity by fuel (coal, natural gas, "
        "oil, hydro incl. pumped storage, nuclear, wind, solar, biomass, tidal). The data is frozen at August 2017: "
        "it misses newer wind and solar farms (especially in Alberta and Saskatchewan) and still lists coal units "
        "that have since retired or converted to gas (Alberta ended coal power in 2024). Plants below 100 MW appear "
        "only if renewable. Generator counts and in-service years are not published.",
        used_for=["Resources layer: power plants by fuel", "Energy advisor: generating capacity by province"],
    )

    def fetch(self, force=False):
        for n, rel in LAYERS.items():
            if not download_checked(self, SERVICE + QUERY.format(n=n), rel, force=force, magic=b"{"):
                raise RuntimeError(f"NACEI layer {n} could not be downloaded")

    def process(self):
        plants: list[dict] = []
        for n, rel in LAYERS.items():
            for feat in load_geojson(self.raw_dir / rel):
                pr = feat["properties"]
                g = feat.get("geometry") or {}
                if g.get("type") != "Point" or pr.get("Country") != "Canada":
                    continue
                lon, lat = g["coordinates"][:2]
                fuels: dict[str, float] = {}
                for col, cat in FUEL_COLS.items():
                    if (mw := _f(pr.get(col))) > 0:
                        fuels[cat] = fuels.get(cat, 0.0) + mw
                total = _f(pr.get("Total_MW")) or sum(fuels.values())
                name = _text(pr.get("Facility"))
                # Duplicate across layers: same name (case-insensitive) within MERGE_KM → keep the larger record.
                dup = next((p for p in plants if p["name"].lower() == name.lower()
                            and _km((p["lon"], p["lat"]), (lon, lat)) < MERGE_KM), None)
                if dup is not None:
                    if total > dup["mw"]:
                        dup["mw"], dup["_fuels"] = round(total, 1), fuels
                    dup["layers"] = sorted(set(dup["layers"]) | {n})
                    continue
                plants.append({
                    "id": int(pr.get("OBJECTID") or feat.get("id") or 0) + n * 100000,
                    "name": name,
                    "operator": _text(pr.get("Operator")) or _text(pr.get("Owner")),
                    "owner": _text(pr.get("Owner")),
                    "state": PRUID.get(_text(pr.get("StateProv")).lower(), ""),
                    "province_name": _text(pr.get("StateProv")),
                    "city": _text(pr.get("City")),
                    "lat": round(lat, 5), "lon": round(lon, 5),
                    "mw": round(total, 1),
                    "primary": _text(pr.get("PrimSource")),
                    "source_agency": _text(pr.get("Source")),
                    "period": _text(pr.get("Period")),
                    "layers": [n],
                    "_fuels": fuels,
                })
        for p in plants:
            fu = sorted(p.pop("_fuels").items(), key=lambda kv: -kv[1])
            p["fuels"] = {k: {"mw": round(v, 1), "generators": None, "years": None} for k, v in fu}
        plants.sort(key=lambda p: -p["mw"])
        missing = sum(1 for p in plants if not p["state"])
        by_fuel: dict[str, float] = {}
        for p in plants:
            for k, v in p["fuels"].items():
                by_fuel[k] = by_fuel.get(k, 0) + v["mw"]
        print(f"    {len(plants)} plants, {sum(p['mw'] for p in plants):,.0f} MW "
              f"({', '.join(f'{k} {v:,.0f}' for k, v in sorted(by_fuel.items(), key=lambda kv: -kv[1]))}); "
              f"{missing} without province")
        return {"vintage": "NACEI power plants, August 2017", "_files": list(LAYERS.values()), "as_of": "2017-08",
                "capacity_by_fuel_mw": {k: round(v, 1) for k, v in by_fuel.items()}, "plants": plants}
