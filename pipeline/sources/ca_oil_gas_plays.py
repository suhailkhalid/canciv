"""Canadian oil and gas plays: Alberta oil sands areas (official polygons) + ~6 hand-drawn major plays (approximate).

Canadian stand-in for eia_shale_plays. Canada has no open national play-boundary layer like EIA's, so:
* the three Alberta Oil Sands Areas (Athabasca, Cold Lake, Peace River #1/#2) come from the Government of Alberta
  ArcGIS FeatureServer (official, OGL-Alberta);
* Montney, Duvernay, Bakken (SK), Cardium, Horn River and Utica (QC) are coarse outlines hand-digitised for this
  project from public CER / BCER / AER / NRCan maps (pipeline/sources/data/ca_plays.geojson) — approximate.
Output keeps the eia_shale_plays shape ("plays": name, basin, lithology, age, area_km2, rings) plus flags.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core.geo import load_geojson
from ..core.source import Source, SourceInfo
from ._resource_util import download_checked
from ._ca_util import polygon_area_km2, simplify_rings

OIL_SANDS = ("https://geospatial.alberta.ca/titan/rest/services/energy/oil_sands_areas/FeatureServer/0/query"
             "?where=1%3D1&outFields=*&outSR=4326&geometryPrecision=4&f=geojson")
HAND = Path(__file__).parent / "data" / "ca_plays.geojson"
SIMPLIFY = 0.01  # ~1 km


class CaOilGasPlays(Source):
    info = SourceInfo(
        id="ca_oil_gas_plays",
        title="Oil sands areas (Alberta) and major oil and gas plays (approximate outlines)",
        publisher="Government of Alberta / Alberta Energy Regulator (oil sands areas); play outlines hand-drawn for "
        "canciv after Canada Energy Regulator, BC Energy Regulator, AER and NRCan public maps",
        homepage="https://geospatial.alberta.ca/titan/rest/services/energy/oil_sands_areas/FeatureServer/0",
        license="Open Government Licence – Alberta (oil sands areas); hand-drawn outlines are original work, CC0",
        description="Official boundaries of Alberta's three oil sands areas (Athabasca, Cold Lake, Peace River), plus "
        "ESTIMATED outlines of six major plays (Montney, Duvernay, Bakken in Saskatchewan, Cardium, Horn River, "
        "Utica in Quebec). The six play outlines are coarse approximations (accurate to roughly 50 km) traced by hand "
        "from published regulator maps because no open national play-boundary dataset exists; they are suitable "
        "only for a 25 km hex map. The Utica play is not producing (Quebec has banned new oil and gas development).",
        used_for=["Resources layer: oil sands and shale/tight plays"],
    )

    def fetch(self, force=False):
        if not download_checked(self, OIL_SANDS, "oil_sands_areas.geojson", force=force, magic=b"{"):
            raise RuntimeError("Alberta oil sands areas could not be downloaded")

    def process(self):
        plays = []
        for f in load_geojson(self.raw_dir / "oil_sands_areas.geojson"):
            pr, g = f["properties"], f.get("geometry")
            label = (pr.get("LABEL") or pr.get("NAME") or "").strip()
            plays.append({"name": f"{label} oil sands", "basin": "Western Canada Sedimentary Basin",
                          "lithology": "bitumen sands", "age": "Cretaceous", "kind": "oil_sands",
                          "pruids": ["48"], "approximate": False, "source": "Government of Alberta",
                          "area_km2": round(polygon_area_km2(g) or 0, 1), "rings": simplify_rings(g, SIMPLIFY)})
        hand = json.loads(HAND.read_text(encoding="utf-8"))
        for f in hand["features"]:
            pr, g = f["properties"], f["geometry"]
            plays.append({"name": pr["name"], "basin": pr["basin"], "lithology": pr["type"], "age": pr["age"],
                          "kind": "play", "pruids": pr["pruids"].split(","), "approximate": True,
                          "source": pr["source"], "area_km2": round(polygon_area_km2(g) or 0, -2),
                          "rings": simplify_rings(g, SIMPLIFY)})
        print("    " + ", ".join(f"{p['name']} {p['area_km2']:,.0f} km²" for p in plays))
        return {"vintage": "Alberta oil sands areas (current) + canciv hand-drawn play outlines (2026)",
                "_files": ["oil_sands_areas.geojson"], "plays": plays}
