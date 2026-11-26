"""2020 Land Cover of Canada (NRCan/CCRS, NALCMS legend), resampled by the NRCan datacube WCS to a 2 km grid.

The WCS returns an 8-bit grayscale PNG of raw class codes in EPSG:3979; a small stdlib PNG decoder reads it.
Classes are translated to the NLCD codes the world builder already understands (see NALCMS_TO_NLCD).
"""

import struct
import zlib

from ..core.source import Source, SourceInfo

YEAR = 2020
STEP = 2000  # metres
X0, Y0, X1, Y1 = -2600000, -900000, 3100000, 4600000  # EPSG:3979 window covering all of Canada
URL = (
    "https://datacube.services.geo.ca/ows/landcover?service=WCS&version=1.1.1&request=GetCoverage"
    f"&identifier=landcover-{YEAR}&BoundingBox={X0},{Y0},{X1},{Y1},urn:ogc:def:crs:EPSG::3979"
    f"&GridBaseCRS=urn:ogc:def:crs:EPSG::3979&GridOffsets={STEP},-{STEP}&format=image/png"
)
FILE = f"landcover_{YEAR}_3979_2km.png"

NALCMS = {
    1: "Temperate or sub-polar needleleaf forest", 2: "Sub-polar taiga needleleaf forest",
    5: "Temperate or sub-polar broadleaf deciduous forest", 6: "Mixed forest", 8: "Temperate or sub-polar shrubland",
    10: "Temperate or sub-polar grassland", 11: "Sub-polar or polar shrubland-lichen-moss",
    12: "Sub-polar or polar grassland-lichen-moss", 13: "Sub-polar or polar barren-lichen-moss", 14: "Wetland",
    15: "Cropland", 16: "Barren lands", 17: "Urban", 18: "Water", 19: "Snow and ice",
}
# NALCMS class → NLCD code (so world.py's cover rules apply unchanged). Polar shrub tundra counts as scrub,
# polar grass tundra as grassland, polar barren-lichen as barren. NALCMS has no pasture class (it is cropland).
NALCMS_TO_NLCD = {0: 0, 1: 42, 2: 42, 5: 41, 6: 43, 8: 52, 10: 71, 11: 52, 12: 71, 13: 31, 14: 95, 15: 82,
                  16: 31, 17: 23, 18: 11, 19: 12}
LEGEND = {0: ".", 11: "w", 12: "i", 23: "m", 31: "b", 41: "d", 42: "e", 43: "x", 52: "s", 71: "g", 82: "c", 95: "v"}


def read_png_gray8(data: bytes) -> tuple[int, int, list[bytes]]:
    """Decode a non-interlaced 8-bit grayscale (or palette) PNG into rows of bytes."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG (WCS error?): " + data[:200].decode("latin-1"))
    pos, idat, w = 8, [], None
    while pos < len(data):
        n, typ = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if typ == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
            if depth != 8 or ctype not in (0, 3) or interlace:
                raise ValueError(f"unsupported PNG: depth {depth} colour type {ctype} interlace {interlace}")
        elif typ == b"IDAT":
            idat.append(body)
        pos += 12 + n
    raw = zlib.decompress(b"".join(idat))
    rows, prev, stride = [], bytearray(w), w + 1
    for r in range(h):
        ft, line = raw[r * stride], bytearray(raw[r * stride + 1:(r + 1) * stride])
        for i in range(w):
            a = line[i - 1] if i else 0
            b = prev[i]
            c = prev[i - 1] if i else 0
            if ft == 1:
                line[i] = (line[i] + a) & 255
            elif ft == 2:
                line[i] = (line[i] + b) & 255
            elif ft == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif ft == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(bytes(line))
        prev = line
    return w, h, rows


class CaLandcover(Source):
    info = SourceInfo(
        id="ca_landcover",
        title=f"{YEAR} Land Cover of Canada (NALCMS legend)",
        publisher="Natural Resources Canada / Canada Centre for Remote Sensing (NALCMS)",
        homepage="https://open.canada.ca/data/en/dataset/ee1580ab-a23d-4f86-a09b-79763677eb47",
        license="Open Government Licence – Canada",
        description=f"30 m land cover of Canada ({YEAR}), resampled by the NRCan datacube web coverage service "
        "(nearest neighbour) to a 2 km grid in Canada Atlas Lambert (EPSG:3979). NALCMS classes are mapped to the "
        "map's land-cover groups (needleleaf/taiga → conifer, polar shrub tundra → scrub, polar grass tundra → "
        "grassland, lichen barrens → barren); this mapping is an approximation. Each hex's biome and land-cover "
        "shares come from about 500 pixels sampled inside it. NALCMS has no separate pasture class.",
        used_for=["Hex land cover (biomes)", "Forest / cropland / developed shares"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force, expect_binary=True)

    def process(self):
        w, h, raw_rows = read_png_gray8((self.raw_dir / FILE).read_bytes())
        lut = bytes(ord(LEGEND[NALCMS_TO_NLCD.get(v, 0)]) for v in range(256))
        unknown = sorted({v for row in raw_rows for v in set(row)} - NALCMS_TO_NLCD.keys())
        if unknown:
            print(f"    warning: unknown NALCMS codes treated as nodata: {unknown}")
        rows = [row.translate(lut).decode("ascii") for row in raw_rows]
        return {
            "vintage": f"Land Cover of Canada {YEAR}, resampled to 2 km",
            "_files": [FILE],
            "crs": "EPSG:3979",
            # Pixel CENTRE of column 0 / row 0 and pixel size in metres (rows go south).
            "x0": X0 + STEP / 2, "dx": float(STEP), "y0": Y1 - STEP / 2, "dy": -float(STEP),
            "cols": w, "rows_n": h,
            "legend": {ch: code for code, ch in LEGEND.items()},
            "classes": NALCMS,
            "nalcms_to_nlcd": NALCMS_TO_NLCD,
            "rows": rows,
        }
