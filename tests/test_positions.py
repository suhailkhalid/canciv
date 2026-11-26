"""Position contract: entities are drawn where they truly are (research/positions_audit.md, positions_contract.md).

Truth = each entity's own lat/lon (kept on the row as lon/lat) projected with the pipeline's Canada Albers; drawn =
the real web placement code (web/js/ext/layers/model.js run in node by tests/positions_harness.mjs) or the row's
x/y for municipality pins. Key-pair bearings use Wikidata P625 points (research/qa/ref_points.json, QIDs inside).
"""
import json
import math
import shutil
import subprocess
from pathlib import Path

import unittest

from pipeline.core.geo import MapProjection
from pipeline.core.hexgrid import HexGrid

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web" / "data"
REF = ROOT / "research" / "qa" / "ref_points.json"
POINT_KM = 6.0  # drawn at the true point
CITY_TILE_KM = 25.0 + 0.86 * 25.0  # a site in a city tile stands on the tile's ring: ≤ R from centre + ring radius


def _load(name):
    return json.loads((WEB / f"{name}.json").read_text())


def _world():
    w = _load("world")
    return w, MapProjection(**w["projection"]), HexGrid(**w["grid"])


def _drawn():
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node not installed")
    out = subprocess.run([node, str(ROOT / "tests" / "positions_harness.mjs")], capture_output=True, text=True,
                         check=True, cwd=ROOT).stdout
    return json.loads(out)["sites"]


def bearing(dx, dy):
    return (math.degrees(math.atan2(dx, -dy)) + 360) % 360


def angdiff(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def test_projection_web_matches_pipeline(world):
    w, proj, _ = world
    assert w["albers"]["lat1"] == 50 and w["albers"]["lat2"] == 70 and w["albers"]["lat0"] == 40 and w["albers"]["lon0"] == -96
    # y grows southward, x eastward (no mirror) and north is "up" within the Albers convergence (n·Δlon)
    x0, y0 = proj(-79.38, 43.65)
    x1, y1 = proj(-79.38, 44.65)
    x2, y2 = proj(-78.38, 43.65)
    assert y1 < y0 and x2 > x0
    conv = math.degrees(math.atan2(x1 - x0, y0 - y1))
    assert -20 < conv < -10  # meridians lean west of up by ~14° at 79°W (n ≈ 0.86 × 16.6°)


def test_rows_keep_true_lat_lon(world):
    _, proj, _ = world
    rows = (_load("cities") + _load("municipalities")["municipalities"] + _load("wonders")["wonders"]
            + _load("military")["installations"] + _load("infrastructure")["airports"] + _load("infrastructure")["ports"])
    for r in rows:
        assert r.get("lat") is not None and r.get("lon") is not None, r.get("name")
        x, y = proj(r["lon"], r["lat"])
        assert math.hypot(x - r["x"], y - r["y"]) < 0.3, r["name"]


def test_sites_drawn_at_true_point(drawn):
    for s in drawn:
        off = math.hypot(s["dx"] - s["x"], s["dy"] - s["y"])
        limit = CITY_TILE_KM if s["inCity"] else POINT_KM
        assert off <= limit, f"{s['kind']} {s['name']} drawn {off:.1f} km from its true point (limit {limit:.0f})"
    free = [s for s in drawn if not s["inCity"]]
    assert sum(math.hypot(s["dx"] - s["x"], s["dy"] - s["y"]) <= 1 for s in free) >= 0.8 * len(free)


def test_city_tile_sites_keep_bearing_to_their_city(drawn, world):
    _, _, grid = world
    by_cell = {}
    for c in _load("cities"):
        by_cell.setdefault(c["cell"], c)
    for s in drawn:
        if not s["inCity"]:
            continue
        c = by_cell[s["cell"]]
        if grid.cell_at(c["x"], c["y"]) != c["cell"]:
            continue
        dt = math.hypot(s["x"] - c["x"], s["y"] - c["y"])
        if dt < 4:  # within a few km of the city point the bearing is noise
            continue
        cx, cy = grid.center(*grid.col_row(c["cell"]))
        err = angdiff(bearing(s["x"] - c["x"], s["y"] - c["y"]), bearing(s["dx"] - cx, s["dy"] - cy))
        assert err <= 45, f"{s['name']} vs {c['name']}: bearing off by {err:.0f}°"


def test_municipality_and_city_points(world):
    _, _, grid = world
    for m in _load("municipalities")["municipalities"]:
        assert "centroid" not in m["pos_src"] or m["name"] in {"Hanover", "Mt. Lorne", "Macpherson-Grizzly Valley"}, m["name"]
    for c in _load("cities"):
        cx, cy = grid.center(*grid.col_row(c["cell"]))
        assert math.hypot(cx - c["x"], cy - c["y"]) <= 3 * 25 * 1.2, c["name"]  # banner hex ≤ 2 rings away


PAIRS = [  # (A, B, A's row matcher, B's row matcher)
    ("uwaterloo", "kitchener", ("wonder", "University of Waterloo"), ("city", "Kitchener")),
    ("uoft", "brampton", ("wonder", "University of Toronto"), ("muni", "Brampton")),
    ("ubc", "vancouver", ("wonder", "University of British Columbia"), ("city", "Vancouver")),
    ("pearson", "mississauga", ("airport", "YYZ"), ("muni", "Mississauga")),
    ("pearson", "toronto", ("airport", "YYZ"), ("city", "Toronto")),
    ("yvr", "vancouver", ("airport", "YVR"), ("city", "Vancouver")),
    ("yul", "montreal", ("airport", "YUL"), ("city", "Montréal")),
]


def test_key_pair_bearing(a, b, ma, mb, drawn, world):
    if not REF.exists():
        raise unittest.SkipTest("run research/qa/ref_points_fetch.py")
    ref = json.loads(REF.read_text())
    _, proj, grid = world

    def pt(m):
        kind, key = m
        if kind == "city":
            c = next(c for c in _load("cities") if c["name"] == key)
            return grid.center(*grid.col_row(c["cell"]))  # banner = hex centre
        if kind == "muni":
            r = next(r for r in _load("municipalities")["municipalities"] if r["name"].startswith(key))
            return r["x"], r["y"]
        s = next(s for s in drawn if s["kind"] == kind and (s["name"] == key or s["id"] == key))
        return s["dx"], s["dy"]

    (ax, ay), (bx, by) = pt(ma), pt(mb)
    tax, tay = proj(ref[a]["lon"], ref[a]["lat"])
    tbx, tby = proj(ref[b]["lon"], ref[b]["lat"])
    err = angdiff(bearing(tax - tbx, tay - tby), bearing(ax - bx, ay - by))
    assert err <= 45, f"{a} vs {b}: drawn bearing off by {err:.0f}°"


def test_uoft_downtown_not_brampton(drawn, world):
    _, proj, _ = world
    s = next(s for s in drawn if s["name"] == "University of Toronto")
    bx, by = next((m["x"], m["y"]) for m in _load("municipalities")["municipalities"] if m["name"].startswith("Brampton"))
    tx, ty = next((m["x"], m["y"]) for m in _load("municipalities")["municipalities"] if m["name"].startswith("Toronto"))
    assert math.hypot(s["dx"] - tx, s["dy"] - ty) < math.hypot(s["dx"] - bx, s["dy"] - by)
    assert s["dx"] > bx + 15  # ~30 km east of Brampton


def test_cn_tower_side_of_toronto_is_the_lake(world):
    """Toronto's tile is on land and Lake Ontario (open water hexes) lies on its S/SE side, not N."""
    w, proj, grid = world
    cell = grid.cell_at(*proj(-79.3871, 43.6426))  # CN Tower, Wikidata Q134883
    assert w["owner"][cell] >= 0 and not w["water"][cell]
    cx, cy = grid.center(*grid.col_row(cell))
    wet = [n for n in grid.neighbours(cell) if w["water"][n]]
    assert wet, "no lake hex next to downtown Toronto"
    for n in wet:
        nx, ny = grid.center(*grid.col_row(n))
        assert ny >= cy - 1, "a lake hex north of Toronto"


class PositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = _world()
        try:
            cls.d = _drawn()
        except unittest.SkipTest:
            cls.d = None

    def _need(self):
        if self.d is None:
            self.skipTest("node not installed")

    def test_projection(self): test_projection_web_matches_pipeline(self.w)
    def test_rows_true_latlon(self): test_rows_keep_true_lat_lon(self.w)
    def test_sites_true_point(self): self._need(); test_sites_drawn_at_true_point(self.d)
    def test_city_tile_bearing(self): self._need(); test_city_tile_sites_keep_bearing_to_their_city(self.d, self.w)
    def test_muni_city_points(self): test_municipality_and_city_points(self.w)
    def test_key_pairs(self):
        self._need()
        for a, b, ma, mb in PAIRS:
            with self.subTest(pair=f"{a}-{b}"):
                test_key_pair_bearing(a, b, ma, mb, self.d, self.w)
    def test_uoft(self): self._need(); test_uoft_downtown_not_brampton(self.d, self.w)
    def test_cn_tower_lake(self): test_cn_tower_side_of_toronto_is_the_lake(self.w)
