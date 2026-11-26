"""Indigenous lands: NRCan Aboriginal Lands of Canada (reserves and settlement lands) + ISC First Nation locations.

Canadian analogue with no single upstream twin (closest: the reservation layers in census_boundaries.py). The AL_TA
shapefile is ~80 MB of survey-accurate polygons (3,377 parcels), far finer than a 25 km hex, so it is generalised
here to one record per parcel: label point, area, and (only for parcels ≥ RINGS_MIN_KM2) a simplified outline.
Indigenous Services Canada's First Nation file gives one point per band (band office / community location).
"""

from __future__ import annotations

import zipfile
from collections import Counter

from ..core.source import Source, SourceInfo
from ._ca_util import PR_ABBR, read_dbf, read_shp_points, read_shp_polygons, signed_area_deg
from ._ca_util import polygon_area_km2, simplify_rings

AL_URL = "https://ftp.maps.canada.ca/pub/nrcan_rncan/vector/geobase_al_ta/shp_eng/AL_TA_CA_SHP_eng.zip"
AL_FILE = "AL_TA_CA_SHP_eng.zip"
FN_URL = ("https://data.sac-isc.gc.ca/geomatics/rest/directories/arcgisoutput/DonneesOuvertes_OpenData/"
          "Premiere_Nation_First_Nation/Premiere_Nation_First_Nation_SHP.zip")
FN_FILE = "Premiere_Nation_First_Nation_SHP.zip"
RINGS_MIN_KM2 = 500
SIMPLIFY = 0.01  # degrees (~1 km)


def _member(z: zipfile.ZipFile, ext: str) -> str:
    return next(n for n in z.namelist() if n.lower().endswith(ext))


class CAIndigenousLands(Source):
    info = SourceInfo(
        id="ca_indigenous_lands",
        title="Aboriginal Lands of Canada (reserves, settlement lands) and First Nation locations",
        publisher="Natural Resources Canada (Canada Lands Survey System); Indigenous Services Canada",
        homepage="https://open.canada.ca/data/en/dataset/522b07b9-78e2-4819-b736-ad9208eb1067",
        license="Open Government Licence – Canada",
        description="Legislative boundaries of Indian reserves and lands set aside under modern land-claim and "
        "self-government agreements (Inuit Owned Lands, Cree-Naskapi Category 1A, Yukon First Nation settlement "
        "lands, Tlicho, Sahtu, Gwich'in, Inuvialuit, Sechelt…) — generalised to a label point and area per parcel "
        "(outlines kept, simplified to ~1 km, only for parcels ≥500 km²). These are lands under federal survey; "
        "they do not show traditional territories or historic-treaty areas. Plus Indigenous Services Canada's "
        "point location for each of ~640 First Nations (bands); a band's point is its main community, not its "
        "lands. Some band names lose special characters (e.g. ʔ) in the source file.",
        used_for=["Indigenous lands lens: reserve/settlement-land area and First Nation communities"],
    )

    def fetch(self, force=False):
        self.download(AL_URL, AL_FILE, force=force, expect_binary=True)
        self.download(FN_URL, FN_FILE, force=force, expect_binary=True)

    def process(self):
        with zipfile.ZipFile(self.raw_dir / AL_FILE) as z:
            recs = read_dbf(z.read(_member(z, ".dbf")))
            shp = z.read(_member(z, ".shp"))
            al_name = _member(z, ".shp")
        lands = []
        for rec, rings in zip(recs, read_shp_polygons(shp)):
            if not rings:
                continue
            outers = [r for r in rings if signed_area_deg(r) < 0] or rings
            holes = [r for r in rings if signed_area_deg(r) > 0] if len(outers) < len(rings) else []
            area = sum(polygon_area_km2({"type": "Polygon", "coordinates": [[list(p) for p in r]]}) or 0 for r in outers)
            area -= sum(polygon_area_km2({"type": "Polygon", "coordinates": [[list(p) for p in r]]}) or 0 for r in holes)
            big = max(outers, key=lambda r: abs(signed_area_deg(r)))
            a = signed_area_deg(big)
            if abs(a) > 1e-14:
                cx = sum((x0 + x1) * (x0 * y1 - x1 * y0) for (x0, y0), (x1, y1) in zip(big, big[1:] + big[:1])) / (6 * a)
                cy = sum((y0 + y1) * (x0 * y1 - x1 * y0) for (x0, y0), (x1, y1) in zip(big, big[1:] + big[:1])) / (6 * a)
            else:
                cx, cy = big[0]
            juris = [rec.get(k) for k in ("JUR1", "JUR2", "JUR3", "JUR4") if rec.get(k)]
            out = {"code": rec.get("ALCODE"), "name": rec.get("NAME1"),
                   "name_fr": rec.get("NAME2") if rec.get("NAME2") not in (None, "NULL") else None,
                   "type": rec.get("ALTYPE"), "province": PR_ABBR.get(juris[0]) if juris else None,
                   "provinces": [PR_ABBR.get(j, j) for j in juris],
                   "lon": round(cx, 4), "lat": round(cy, 4), "area_km2": round(max(area, 0.0), 3)}
            if area >= RINGS_MIN_KM2:
                geom = {"type": "MultiPolygon", "coordinates": [[[list(p) for p in r]] for r in outers]}
                out["rings"] = simplify_rings(geom, SIMPLIFY)
            lands.append(out)
        if len(lands) < 3000:
            raise RuntimeError(f"{AL_FILE}: only {len(lands)} parcels")

        with zipfile.ZipFile(self.raw_dir / FN_FILE) as z:
            frecs = read_dbf(z.read(_member(z, ".dbf")))
            pts = read_shp_points(z.read(_member(z, ".shp")))
        nations = []
        for rec, pt in zip(frecs, pts):
            if not pt:
                continue
            nations.append({"band": int(rec["BAND_NBR"]) if rec.get("BAND_NBR") is not None else None,
                            "name": rec.get("BAND_NAME"), "lon": round(pt[0], 4), "lat": round(pt[1], 4)})
        nations.sort(key=lambda n: (n["band"] is None, n["band"]))
        by_type = Counter(l["type"] for l in lands)
        area_by_type = Counter()
        for l in lands:
            area_by_type[l["type"]] += l["area_km2"]
        print(f"    {len(lands)} parcels ({sum('rings' in l for l in lands)} with outlines), "
              f"{sum(l['area_km2'] for l in lands):,.0f} km²; types {dict(by_type)}; {len(nations)} First Nation points")
        return {"vintage": f"CLSS Aboriginal Lands ({al_name}); ISC First Nation locations",
                "_files": [AL_FILE, FN_FILE], "unit": "km²",
                "area_by_type_km2": {k: round(v) for k, v in area_by_type.most_common()},
                "lands": lands, "first_nations": nations}
