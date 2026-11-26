"""Representative points of the municipality-tier census subdivisions (2021 cartographic boundary file, CSD layer).

Used only as a fallback position for a tier CSD that has no NRCan Geographical Names point linked to its CSDUID
(rural municipalities and counties such as Strathcona County, West Hants, Taché, Kinngait/Cape Dorset). The tier
(183 CSDs) is read from the ca_census2021 interim (`csd_meta`), so run that source first. The point is the area
centroid of the CSD's largest generalised polygon (~1 km tolerance), which lies inside convex-ish shapes; for odd
shapes it can fall outside (the builder only needs a hex).
"""

import json
import os
import urllib.parse

from ..core.geo import geojson_rings
from ..core.paths import INTERIM
from ..core.source import Source, SourceInfo
from .ca_boundaries import BASE, CaBoundaries

LAYER = 9  # CSD - lcsd000b21s_e
PAGE = 25


def ring_centroid(ring):
    """(lon, lat, |area|) of a closed ring [[lon, lat], …] by the shoelace formula (planar, degrees)."""
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        f = x0 * y1 - x1 * y0
        a += f
        cx += (x0 + x1) * f
        cy += (y0 + y1) * f
    if abs(a) < 1e-12:
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        return sum(xs) / len(xs), sum(ys) / len(ys), 0.0
    return cx / (3 * a), cy / (3 * a), abs(a / 2)


class CaCsdPoints(Source):
    info = SourceInfo(
        id="ca_csd_points",
        title="2021 Census cartographic boundary file: census subdivisions of the municipality tier",
        publisher="Statistics Canada",
        homepage="https://www12.statcan.gc.ca/census-recensement/2021/geo/sip-pis/boundary-limites/index2021-eng.cfm",
        license="Statistics Canada Open Licence",
        description="Generalised outlines of the 183 census subdivisions shown as municipalities, from StatCan's ArcGIS "
        "REST service. Only their centroids are kept, as a fallback position for municipalities without a "
        "Geographical Names point.",
        used_for=["Municipality banner positions (fallback)"],
    )

    def _tier(self):
        p = INTERIM / "ca_census2021.json"
        if not p.exists():
            raise RuntimeError("ca_csd_points needs the ca_census2021 interim (run: pipeline process ca_census2021)")
        return sorted(json.loads(p.read_text())["data"].get("csd_meta") or {})

    def _url(self, ids, offset):
        where = urllib.parse.quote("CSDUID IN (" + ",".join(f"'{i}'" for i in ids) + ")")
        return (f"{BASE}/{LAYER}/query?where={where}&outFields=CSDUID,CSDNAME,CSDTYPE,PRUID&outSR=4326&maxAllowableOffset=0.01"
                f"&geometryPrecision=4&orderByFields=CSDUID&resultOffset={offset}&resultRecordCount={PAGE}&f=geojson")

    def _file(self, offset):
        return f"csd_tier_{offset:04d}.geojson"

    def fetch(self, force=False):
        old, bundle = CaBoundaries._trust_statcan(self)
        os.environ["SSL_CERT_FILE"] = bundle
        try:
            ids, offset = self._tier(), 0
            while True:
                path = self.download(self._url(ids, offset), self._file(offset), force=force)
                if len(json.loads(path.read_text(encoding="utf-8")).get("features", [])) < PAGE:
                    break
                offset += PAGE
        finally:
            if old is None:
                os.environ.pop("SSL_CERT_FILE", None)
            else:
                os.environ["SSL_CERT_FILE"] = old

    def process(self):
        files, offset, points = [], 0, {}
        while (self.raw_dir / self._file(offset)).exists():
            files.append(self._file(offset))
            for f in json.loads((self.raw_dir / self._file(offset)).read_text(encoding="utf-8"))["features"]:
                rings = geojson_rings(f.get("geometry")) if f.get("geometry") else []
                if not rings:
                    continue
                lon, lat, _ = max((ring_centroid([list(p) for p in r]) for r in rings), key=lambda t: t[2])
                p = f["properties"]
                points[p["CSDUID"]] = {"name": p["CSDNAME"], "type": p.get("CSDTYPE"), "pruid": p["PRUID"], "lon": round(lon, 5),
                                       "lat": round(lat, 5)}
            offset += PAGE
        return {"vintage": "2021 Census boundary files", "points": points, "_files": files}
