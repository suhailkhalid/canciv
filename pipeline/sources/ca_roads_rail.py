"""Atlas of Canada 1:1M roads and railways (NRCan, 2017), read with a stdlib shapefile reader.

The zips hold ESRI shapefiles (.shp PolyLine + .dbf) in "NAD_1983_Canada_Atlas_Lambert" (EPSG:3978-like LCC:
lat0 49, lon0 -95, standard parallels 49 / 77, GRS80, metres). This module parses them with zipfile + struct,
simplifies each part (Douglas–Peucker, SIMPLIFY_M metres, in the projected plane), inverts the LCC to lon/lat
(NAD83 ≈ WGS84 at this scale) and assigns a coarse class.

Output mirrors natural_earth's roads/rail lists (each feature has "lines": [[(lon, lat), ...], ...]) plus "class".
"""

from __future__ import annotations

import math
import struct
import zipfile
from collections import Counter

from ..core.source import Source, SourceInfo

BASE = "https://ftp.geogratis.gc.ca/pub/nrcan_rncan/vector/framework_cadre/Atlas_of_Canada_1M/transportation"
ROADS_URL = f"{BASE}/AC_1M_Roads.shp.zip"
RAIL_URL = f"{BASE}/AC_1M_Railways.shp.zip"
SIMPLIFY_M = 300.0  # Douglas–Peucker tolerance; hexes are 25 km, upstream samples lines every 4 km

ROAD_CLASSES = ["freeway / Trans-Canada", "national highway system / principal highway", "other road", "winter road"]
RAIL_CLASSES = ["mainline", "collector / primary feeder", "spur / yard", "rail ferry"]

# ---------------------------------------------------------------- LCC inverse (Snyder 1987, eqs 15-*)
_A, _F = 6378137.0, 1 / 298.257222101
_E = math.sqrt(_F * (2 - _F))


def _m(phi):
    return math.cos(phi) / math.sqrt(1 - (_E * math.sin(phi)) ** 2)


def _t(phi):
    s = _E * math.sin(phi)
    return math.tan(math.pi / 4 - phi / 2) / ((1 - s) / (1 + s)) ** (_E / 2)


_P1, _P2, _P0, _L0 = map(math.radians, (49.0, 77.0, 49.0, -95.0))
_N = (math.log(_m(_P1)) - math.log(_m(_P2))) / (math.log(_t(_P1)) - math.log(_t(_P2)))
_FF = _m(_P1) / (_N * _t(_P1) ** _N)
_RHO0 = _A * _FF * _t(_P0) ** _N


def lcc_inverse(x: float, y: float) -> tuple[float, float]:
    dy = _RHO0 - y
    rho = math.copysign(math.hypot(x, dy), _N)
    theta = math.atan2(x, dy)
    t = (rho / (_A * _FF)) ** (1 / _N)
    phi = math.pi / 2 - 2 * math.atan(t)
    for _ in range(8):
        s = _E * math.sin(phi)
        phi = math.pi / 2 - 2 * math.atan(t * ((1 - s) / (1 + s)) ** (_E / 2))
    return math.degrees(theta / _N + _L0), math.degrees(phi)


def lcc_forward(lon: float, lat: float) -> tuple[float, float]:
    rho = _A * _FF * _t(math.radians(lat)) ** _N
    theta = _N * (math.radians(lon) - _L0)
    return rho * math.sin(theta), _RHO0 - rho * math.cos(theta)


# ---------------------------------------------------------------- stdlib shapefile reader


def read_dbf(data: bytes) -> list[dict]:
    n, hlen, rlen = struct.unpack("<IHH", data[4:12])
    fields, off = [], 32
    while data[off] != 0x0D:
        fields.append((data[off:off + 11].split(b"\0")[0].decode("ascii"), data[off + 16]))
        off += 32
    out, pos = [], hlen
    for _ in range(n):
        rec, p, row = data[pos + 1:pos + rlen], 0, {}
        for name, ln in fields:
            row[name] = rec[p:p + ln].decode("latin-1").strip()
            p += ln
        out.append(row)
        pos += rlen
    return out


def read_shp_lines(data: bytes) -> list[list[list[tuple[float, float]]]]:
    """PolyLine (3) / PolyLineZ (13) / PolyLineM (23) records → list of parts per record (null shapes → [])."""
    out, pos = [], 100
    while pos + 8 <= len(data):
        _, clen = struct.unpack(">ii", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + clen * 2]
        pos += 8 + clen * 2
        stype = struct.unpack("<i", body[:4])[0]
        if stype == 0:
            out.append([])
            continue
        if stype not in (3, 13, 23):
            raise ValueError(f"unsupported shape type {stype}")
        nparts, npts = struct.unpack("<ii", body[36:44])
        starts = list(struct.unpack(f"<{nparts}i", body[44:44 + 4 * nparts])) + [npts]
        xy = struct.unpack(f"<{2 * npts}d", body[44 + 4 * nparts:44 + 4 * nparts + 16 * npts])
        out.append([[(xy[2 * i], xy[2 * i + 1]) for i in range(a, b)] for a, b in zip(starts, starts[1:])])
    return out


def read_zip_shapefile(path, stem: str):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shp = next(n for n in names if n.endswith(f"/{stem}.shp") or n == f"{stem}.shp")
        dbf = shp[:-4] + ".dbf"
        return read_shp_lines(z.read(shp)), read_dbf(z.read(dbf))


def simplify(pts, tol):
    """Iterative Douglas–Peucker."""
    if len(pts) < 3:
        return list(pts)
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (x0, y0), (x1, y1) = pts[a], pts[b]
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy) or 1e-9
        best, idx = -1.0, -1
        for i in range(a + 1, b):
            d = abs(dy * (pts[i][0] - x0) - dx * (pts[i][1] - y0)) / L
            if d > best:
                best, idx = d, i
        if best > tol:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [p for p, k in zip(pts, keep) if k]


def _lines(parts):
    out = []
    for part in parts:
        s = simplify(part, SIMPLIFY_M)
        if len(s) >= 2:
            out.append([tuple(round(v, 4) for v in lcc_inverse(x, y)) for x, y in s])
    return out


def road_class(p: dict) -> int:
    if p["TYPE"] == "Winter" or p["CARTO"] == "Winter Road":
        return 3
    if p["TYPE"] == "Freeway" or p["TRANS_CAN"] == "yes" or p["CARTO"] == "Multi-lane Highway":
        return 0
    if p["NAT_HWYSYS"] == "yes" or p["CARTO"] == "Principal Highway" or p["TYPE"] == "Expressway / Highway":
        return 1
    return 2


RAIL_CLASS = {"Mainline": 0, "Collector/Primary Feeder": 1, "Spur": 2, "Yard": 2, "Rail Ferry": 3}


class CaRoadsRail(Source):
    info = SourceInfo(
        id="ca_roads_rail",
        title="Atlas of Canada 1:1,000,000 roads and railways",
        publisher="Natural Resources Canada (Atlas of Canada)",
        homepage="https://open.canada.ca/data/en/dataset/0d6bd2ee-6e05-4ec0-87ed-0e27eadfb0a6",
        license="Open Government Licence – Canada",
        description="The national road and railway network as drawn for the 1:1 million Atlas of Canada (2017): "
        "freeways, the Trans-Canada and National Highway System, principal and secondary highways, major roads and "
        "winter roads; railway mainlines, feeders and spurs. Lines are generalised to about 300 m, which is fine at "
        "the 25 km hexagon scale. It is a cartographic network, not a complete one: many local roads are left out.",
        used_for=["Roads and railways on the map", "Trade route costs"],
    )

    ROADS, RAIL = "AC_1M_Roads.shp.zip", "AC_1M_Railways.shp.zip"

    def fetch(self, force=False):
        self.download(ROADS_URL, self.ROADS, force=force, expect_binary=True)
        self.download(RAIL_URL, self.RAIL, force=force, expect_binary=True)

    def process(self):
        shapes, recs = read_zip_shapefile(self.raw_dir / self.ROADS, "AC_1M_Roads")
        roads, rc = [], Counter()
        for parts, p in zip(shapes, recs):
            lines = _lines(parts)
            if not lines:
                continue
            c = road_class(p)
            rc[c] += 1
            roads.append({"class": c, "type": p["TYPE"] or None, "carto": p["CARTO"] or None,
                          "trans_canada": p["TRANS_CAN"] == "yes", "nhs": p["NAT_HWYSYS"] == "yes",
                          "selection": p["SELECTION"] or None, "lines": lines})
        shapes, recs = read_zip_shapefile(self.raw_dir / self.RAIL, "AC_1M_Railways")
        rail, kc = [], Counter()
        for parts, p in zip(shapes, recs):
            lines = _lines(parts)
            if not lines:
                continue
            c = RAIL_CLASS.get(p["TYPE"], 2)
            kc[c] += 1
            rail.append({"class": c, "type": p["TYPE"] or None, "selection": p["SELECTION"] or None, "lines": lines})
        print(f"    {len(roads)} road features {dict(sorted(rc.items()))}, {len(rail)} rail features {dict(sorted(kc.items()))}")
        return {"vintage": "Atlas of Canada 1:1M transportation (NRCan, 2017)",
                "_files": [self.ROADS, self.RAIL],
                "road_classes": ROAD_CLASSES, "rail_classes": RAIL_CLASSES,
                "simplify_m": SIMPLIFY_M,
                "roads": roads, "rail": rail}
