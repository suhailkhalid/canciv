"""NRCan Map 900A (75th ed., 2025): producing mines, coal, oil sands, and oil and gas fields (points).

Canadian stand-in for msha_mines + eia_coal (points only). One ArcGIS GeoJSON query per layer of the
900A_and_top_100 MapServer. Canada's list is short (~180 producing sites + 275 oil/gas fields), unlike MSHA's tens
of thousands: there are no employee or tonnage fields, so builders should rank by commodity rather than size.
"""

from __future__ import annotations

from ..core.geo import load_geojson
from ..core.source import Source, SourceInfo
from ._resource_util import download_checked

SERVICE = "https://maps-cartes.services.geo.ca/server_serveur/rest/services/NRCan/900A_and_top_100_en/MapServer"
QUERY = "/{n}/query?where=1%3D1&outFields=*&outSR=4326&f=geojson"
LAYERS = {3: "metal", 4: "nonmetal", 5: "coal", 6: "oil_sands", 13: "oil_gas_fields"}

PRUID = {
    "newfoundland and labrador": "10", "prince edward island": "11", "nova scotia": "12", "new brunswick": "13",
    "quebec": "24", "québec": "24", "ontario": "35", "manitoba": "46", "saskatchewan": "47", "alberta": "48",
    "british columbia": "59", "yukon": "60", "northwest territories": "61", "nunavut": "62",
}


def _text(v) -> str:
    return " ".join(str(v).split()) if v not in (None, "") else ""


def _pruid(name: str) -> str:
    n = name.lower()
    return PRUID.get(n) or next((v for k, v in PRUID.items() if k in n), "")


class CaMines(Source):
    info = SourceInfo(
        id="ca_mines",
        title="Principal mineral areas, producing mines, and oil and gas fields in Canada (Map 900A, 75th edition)",
        publisher="Natural Resources Canada, Lands and Minerals Sector",
        homepage="https://open.canada.ca/data/en/dataset/000183ed-8864-42f0-ae43-c4313a860720",
        license="Open Government Licence – Canada",
        description="Points for Canada's producing metal mines, non-metal (industrial mineral) mines, coal mines, "
        "oil sands operations (mines and in-situ projects) and principal oil and gas fields, with operator, "
        "commodity and province, as at the 2025 edition of Map 900A. Only principal producing sites are mapped "
        "(roughly 180 mines), and no tonnage or employment is given.",
        used_for=["Resources layer: mines, coal, oil sands and oil/gas fields"],
    )

    def fetch(self, force=False):
        for n, key in LAYERS.items():
            if not download_checked(self, SERVICE + QUERY.format(n=n), f"{key}.geojson", force=force, magic=b"{"):
                raise RuntimeError(f"Map 900A layer {n} could not be downloaded")

    def process(self):
        out: dict[str, list] = {}
        for n, key in LAYERS.items():
            rows = []
            for f in load_geojson(self.raw_dir / f"{key}.geojson"):
                pr, g = f["properties"], f.get("geometry") or {}
                if g.get("type") != "Point":
                    continue
                lon, lat = g["coordinates"][:2]
                prov = _text(pr.get("province_en"))
                if key == "oil_gas_fields":
                    rows.append({"name": _text(pr.get("operation_en")), "product": _text(pr.get("product_en")),
                                 "type": _text(pr.get("type_en")), "state": _pruid(prov), "province_name": prov,
                                 "lat": round(lat, 5), "lon": round(lon, 5)})
                    continue
                rows.append({
                    "name": _text(pr.get("operation_name_en")),
                    "group": _text(pr.get("operation_group_en")),
                    "operator": _text(pr.get("operator_owners_en")),
                    "commodity": _text(pr.get("product_en_spelt")),
                    "commodity_group": _text(pr.get("product_group_en_spelt")),
                    "facilities": _text(pr.get("facilities_code_en_spelt")),
                    "city": _text(pr.get("city_en")),
                    "state": _pruid(prov), "province_name": prov,
                    "lat": round(lat, 5), "lon": round(lon, 5),
                })
            out[key] = rows
        print("    " + ", ".join(f"{k} {len(v)}" for k, v in out.items()))
        return {"vintage": "NRCan Map 900A, 75th edition (2025)", "_files": [f"{k}.geojson" for k in LAYERS.values()],
                **out}
