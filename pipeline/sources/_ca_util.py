"""Small helpers shared by the Canadian culture/society sources (ca_*). Not a source itself.

* StatCan table CSV zips: stream rows without unpacking the whole file.
* DGUID -> plain UID (PRUID / CDUID / health-region UID).
* ArcGIS REST paging (resultOffset) into cached geojson pages.
* A tiny shapefile point + dBASE reader (stdlib only).
"""

from __future__ import annotations

import csv
import math
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
import io
import json
import struct
import unicodedata
import urllib.parse
import zipfile
from pathlib import Path
from typing import Iterator

from ..core.geo import Albers

# Province/territory abbreviations -> 2-digit PRUID.
PR_ABBR = {"NL": "10", "PE": "11", "NS": "12", "NB": "13", "QC": "24", "ON": "35", "MB": "46", "SK": "47",
           "AB": "48", "BC": "59", "YT": "60", "NT": "61", "NU": "62"}
PR_NAME = {"Newfoundland and Labrador": "10", "Prince Edward Island": "11", "Nova Scotia": "12",
           "New Brunswick": "13", "Quebec": "24", "Ontario": "35", "Manitoba": "46", "Saskatchewan": "47",
           "Alberta": "48", "British Columbia": "59", "Yukon": "60", "Northwest Territories": "61", "Nunavut": "62"}


def statcan_rows(zip_path: Path, member: str | None = None) -> Iterator[dict[str, str]]:
    """Stream a StatCan table CSV straight out of its zip (BOM-safe)."""
    with zipfile.ZipFile(zip_path) as z:
        name = member or next(n for n in z.namelist() if n.endswith(".csv") and "MetaData" not in n)
        with z.open(name) as f:
            yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig", newline=""))


def dguid_uid(dguid: str) -> tuple[str, str]:
    """('2021A00033520' -> ('0003', '3520')); returns (geo-level code, uid).

    Some 13-10-0972 rows drop the 4-digit vintage prefix ('A00071020'); both forms are accepted.
    """
    d = (dguid or "").strip()
    i = d.find("A")
    if i < 0 or len(d) < i + 6:
        return "", ""
    return d[i + 1:i + 5], d[i + 5:]


def num(s) -> float | None:
    if s is None:
        return None
    s = str(s).strip().replace(",", "").replace("$", "")
    if not s or s.upper() in ("NULL", "NA", "..", "...", "X", "F"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def fold(s: str) -> str:
    """Accent-free lower-case with single spaces (for name matching)."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("&", " and ").replace("’", "'").replace("–", "-").replace("—", "-")
    out = "".join(c if c.isalnum() else " " for c in s)
    return " ".join(out.split())


def arcgis_pages(source, query_url: str, prefix: str, *, page: int = 500, force: bool = False) -> list[str]:
    """Download an ArcGIS REST query in pages of `page` features into <prefix>_NNN.geojson.

    `query_url` must already contain where/outFields/f=geojson etc. Under --offline the cached pages are used.
    """
    if source.offline:
        rels = sorted(p.name for p in source.raw_dir.glob(f"{prefix}_*.geojson"))
        if not rels:
            raise FileNotFoundError(f"{source.id}: no cached {prefix} pages (--offline)")
        return rels
    rels, off = [], 0
    while True:
        rel = f"{prefix}_{off // page:03d}.geojson"
        url = query_url + "&" + urllib.parse.urlencode({"resultOffset": off, "resultRecordCount": page,
                                                         "orderByFields": "OBJECTID"})
        path = source.download(url, rel, force=force)
        data = json.loads(path.read_text(encoding="utf-8"))
        if "features" not in data:
            source.discard(rel)
            raise RuntimeError(f"{source.id}: ArcGIS error page for {url}: {str(data)[:200]}")
        rels.append(rel)
        n = len(data["features"])
        if n < page and not data.get("exceededTransferLimit") and not data.get("properties", {}).get("exceededTransferLimit"):
            break
        off += page
        if off > 200000:
            raise RuntimeError("runaway ArcGIS paging")
    return rels


def largest_ring_centre(geom: dict | None) -> tuple[float, float] | None:
    """Area-weighted centroid of the largest outer ring (a label point; fine for hex assignment)."""
    if not geom:
        return None
    t, c = geom.get("type"), geom.get("coordinates")
    if t == "Point":
        return c[0], c[1]
    polys = [c] if t == "Polygon" else c if t == "MultiPolygon" else []
    best, best_a = None, -1.0
    for poly in polys:
        if not poly or len(poly[0]) < 3:
            continue
        ring = poly[0]
        a = cx = cy = 0.0
        for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
            cr = x0 * y1 - x1 * y0
            a += cr
            cx += (x0 + x1) * cr
            cy += (y0 + y1) * cr
        if abs(a) < 1e-12:
            cen = (sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring))
        else:
            cen = (cx / (3 * a), cy / (3 * a))
        if abs(a) > best_a:
            best, best_a = cen, abs(a)
    return best


# --- shapefile (points only) + dBASE ---------------------------------------------------------


def read_dbf(data: bytes) -> list[dict]:
    n, hlen, rlen = struct.unpack("<IHH", data[4:12])
    fields, i = [], 32
    while data[i] != 0x0D:
        name = data[i:i + 11].split(b"\0")[0].decode("ascii")
        fields.append((name, chr(data[i + 11]), data[i + 16]))
        i += 32
    out = []
    for k in range(n):
        rec = data[hlen + k * rlen: hlen + (k + 1) * rlen]
        if rec[:1] == b"*":
            continue
        pos, row = 1, {}
        for name, typ, ln in fields:
            raw = rec[pos:pos + ln]
            pos += ln
            txt = raw.decode("utf-8", errors="replace").strip()
            row[name] = (num(txt) if typ in "NF" else txt) if txt else None
        out.append(row)
    return out


def read_shp_points(data: bytes) -> list[tuple[float, float] | None]:
    pts, i = [], 100
    while i + 8 <= len(data):
        _, clen = struct.unpack(">ii", data[i:i + 8])
        body = data[i + 8:i + 8 + clen * 2]
        st = struct.unpack("<i", body[:4])[0] if len(body) >= 4 else 0
        pts.append(struct.unpack("<2d", body[4:20]) if st in (1, 11, 21) else None)
        i += 8 + clen * 2
    return pts


def read_shp_polygons(data: bytes) -> Iterator[list[list[tuple[float, float]]] | None]:
    """Yield each polygon record's rings (outer rings clockwise, holes counter-clockwise, as in ESRI shapefiles)."""
    i = 100
    while i + 8 <= len(data):
        _, clen = struct.unpack(">ii", data[i:i + 8])
        body = data[i + 8:i + 8 + clen * 2]
        i += 8 + clen * 2
        st = struct.unpack("<i", body[:4])[0] if len(body) >= 4 else 0
        if st not in (5, 15, 25):
            yield None
            continue
        nparts, npts = struct.unpack("<2i", body[36:44])
        parts = list(struct.unpack(f"<{nparts}i", body[44:44 + 4 * nparts])) + [npts]
        base = 44 + 4 * nparts
        flat = struct.unpack(f"<{2 * npts}d", body[base:base + 16 * npts])
        pts = list(zip(flat[0::2], flat[1::2]))
        yield [pts[parts[k]:parts[k + 1]] for k in range(nparts)]


def signed_area_deg(ring) -> float:
    """Shoelace in degrees: negative = clockwise (an ESRI outer ring)."""
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1])) / 2


SIMPLIFY_DEG = 0.004  # ~400 m: far finer than a 25 km hex
_ALBERS = Albers()


# --- polygon geometry helpers (moved from usaciv mirta.py) ---


def _ring_area(ring) -> float:
    pts = [_ALBERS(lon, lat) for lon, lat in ring]
    s = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        s += x0 * y1 - x1 * y0
    return abs(s) / 2


def polygon_area_km2(geom: dict | None) -> float | None:
    """Area of a GeoJSON (Multi)Polygon in km² (Albers equal-area; first ring of each polygon is the outer ring,
    the rest are holes)."""
    if not geom:
        return None
    t, c = geom.get("type"), geom.get("coordinates")
    polys = [c] if t == "Polygon" else c if t == "MultiPolygon" else []
    total = 0.0
    for poly in polys:
        if not poly:
            continue
        total += _ring_area(poly[0]) - sum(_ring_area(h) for h in poly[1:])
    return total if polys else None


def _dp(pts, tol):
    """Douglas-Peucker (iterative) on a list of (x, y)."""
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (x0, y0), (x1, y1) = pts[a], pts[b]
        dx, dy = x1 - x0, y1 - y0
        norm = math.hypot(dx, dy)
        best, idx = -1.0, -1
        for i in range(a + 1, b):
            px, py = pts[i]
            d = abs(dy * (px - x0) - dx * (py - y0)) / norm if norm else math.hypot(px - x0, py - y0)
            if d > best:
                best, idx = d, i
        if idx > 0 and best > tol:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [p for p, k in zip(pts, keep) if k]


def simplify_rings(geom: dict | None, tol: float = SIMPLIFY_DEG) -> list[list[list[float]]]:
    """All rings of a GeoJSON (Multi)Polygon, simplified to `tol` degrees and rounded to 4 decimals. Rings that
    collapse below 4 points are dropped (they are far smaller than a hex). Even-odd rings, like core.geo.Shape."""
    if not geom:
        return []
    t, c = geom.get("type"), geom.get("coordinates")
    polys = [c] if t == "Polygon" else c if t == "MultiPolygon" else []
    out = []
    for poly in polys:
        for ring in poly:
            pts = [(float(p[0]), float(p[1])) for p in ring]
            s = _dp(pts, tol)
            if len(s) >= 4:
                out.append([[round(x, 4), round(y, 4)] for x, y in s])
    return out


def layer_edit_date(path) -> str | None:
    """dataLastEditDate (ISO date) from an ArcGIS layer's ?f=json description, if present."""
    try:
        meta = json.loads(path.read_text())
        ms = (meta.get("editingInfo") or {}).get("dataLastEditDate")
        return datetime.fromtimestamp(ms / 1000, timezone.utc).date().isoformat() if ms else None
    except (OSError, ValueError, TypeError):
        return None


# --- minimal .xlsx reader ---
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def xlsx_rows(path) -> list[list[str]]:
    """All rows of the first worksheet as lists of strings (empty cells → '')."""
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(f"{NS}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{NS}t")))
        sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    rows = []
    for r in sheet.iter(f"{NS}row"):
        cells: dict[int, str] = {}
        for c in r.iter(f"{NS}c"):
            letters = re.match(r"[A-Z]+", c.get("r", "A")).group()
            col = 0
            for ch in letters:
                col = col * 26 + ord(ch) - 64
            v = c.find(f"{NS}v")
            if c.get("t") == "s" and v is not None:
                val = shared[int(v.text)]
            elif c.get("t") == "inlineStr":
                val = "".join(t.text or "" for t in c.iter(f"{NS}t"))
            else:
                val = v.text if v is not None and v.text else ""
            cells[col - 1] = val.strip()
        rows.append([cells.get(i, "") for i in range(max(cells, default=-1) + 1)])
    return rows


# --- provenance for checked-in (vendored) files and hand-rolled downloads ---

def _sha256(p: Path) -> str:
    import hashlib
    return hashlib.sha256(p.read_bytes()).hexdigest()


def record_file(source, rel_path: str, url: str, *, retrieved: str | None = None, **extra) -> str:
    """Add/refresh a manifest entry for a file already present in source.raw_dir (fetched without
    source.download, e.g. with a custom User-Agent). Returns rel_path for the interim "_files" list."""
    from ..core.fetch import manifest_path, read_manifest
    from ..core.store import atomic_write_text
    p = source.raw_dir / rel_path
    m = read_manifest(source.id)
    m[rel_path] = {"url": url, "sha256": _sha256(p), "bytes": p.stat().st_size,
                   "retrieved": retrieved or datetime.now(timezone.utc).isoformat(timespec="seconds"), **extra}
    manifest_path(source.id).parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(manifest_path(source.id), json.dumps(m, indent=2, sort_keys=True))
    return rel_path


def cite_vendored(source, path: Path, upstream: list[str], authored: str) -> str:
    """Cite a checked-in data file (pipeline/sources/data/...) in the source's manifest, so sources.json lists it.
    The manifest key is the repo-relative path; url is the primary upstream citation; all upstream URLs are kept
    under "citations". Works offline (nothing is downloaded). Returns the key for "_files"."""
    from ..core.fetch import manifest_path, read_manifest
    from ..core.store import atomic_write_text
    key = "repo:" + path.relative_to(Path(__file__).resolve().parents[2]).as_posix()
    m = read_manifest(source.id)
    entry = {"url": upstream[0], "sha256": _sha256(path), "bytes": path.stat().st_size, "retrieved": authored,
             "vendored": True, "citations": upstream}
    if m.get(key) != entry:
        m[key] = entry
        manifest_path(source.id).parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(manifest_path(source.id), json.dumps(m, indent=2, sort_keys=True))
    return key
