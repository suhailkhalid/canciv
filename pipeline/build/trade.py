"""Trade routes (Canada): the largest freight flows between CFAF zones, as caravan routes between cities.

StatCan's Canadian Freight Analysis Framework (`ca_freight`, table 23-10-0142, **2017**, the last year published)
estimates freight between 27 zones: 12 CMAs, the rest of 7 provinces, 6 whole provinces/territories and 2 foreign
zones. Here:

* Each zone is anchored on a cities.json city: a CMA zone on that CMA; a rest-of-province zone on the biggest city of
  the province outside the province's CMA zones (e.g. Rest of Ontario → Ottawa); a whole-province zone on its biggest
  city. A zone with no city falls back to the land cell nearest its population-weighted (city-weighted) centre,
  else its area centroid.
* Foreign zones (US & Mexico, other international) are not routes: they feed each zone's `import`/`export` totals.
* A route is two different domestic zones whose anchors are at least MIN_KM apart (both directions summed);
  intra-province pairs count (Toronto–Ottawa is a real corridor). The TOP_N largest by value are kept.
* Modes are air, rail and **for-hire truck only** (CFAF has no marine, pipeline or private trucking); totals are
  sums over 12 commodity groups with some cells suppressed, so they are lower bounds.

Each route's `path` follows road links in infrastructure.json (a drawing aid, not data).
"""

from __future__ import annotations

import heapq
import json
import math
from collections import defaultdict
from pathlib import Path

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "ca_freight", "ca_boundaries", "cities.json", "infrastructure.json"]
PRODUCES = ["trade.json"]

TOP_N = 40
MIN_KM = 250
PARTNERS = 5
MODES = [("truck", "For-hire truck"), ("rail", "Rail"), ("air", "Air")]
# Path costs per hex step: freeway, major highway, rail-only, cross-country land, water.
STEP_COST = {"interstate": 1.0, "major": 1.4, "rail": 1.8, "land": 4.0, "water": 10.0}

RULE = (f"The {TOP_N} largest freight flows by value between Canadian Freight Analysis Framework zones (12 CMAs, "
        "rest-of-province zones and whole provinces/territories), StatCan table 23-10-0142, 2017 (latest year "
        f"published), between zones whose anchor cities are at least {MIN_KM} km apart. Both directions are summed. "
        "Modes: air, rail and for-hire truck only (no marine, pipeline or private trucking). Values are StatCan model "
        "estimates in million current (2017) Canadian dollars and thousand tonnes; suppressed cells make them lower bounds.")
PATH_NOTE = ("CFAF gives a shipment's start and end zones, not its route: any line drawn between the two anchor "
             "cities is a drawing aid, not the way the goods travel. A rest-of-province zone is drawn at its "
             "biggest city, though its freight comes from the whole province outside the listed CMAs.")


# ------------------------------------------------------------------ zones


def build_zones(cf: dict, world: dict, cities: list[dict], abbr_of: dict, proj) -> dict:
    grid = HexGrid(**world["grid"])
    owner, states = world["owner"], world["states"]
    dom = {k: z for k, z in cf["zones"].items() if z["kind"] != "foreign"}
    zone_cmas = {z["cma"] for z in dom.values() if z["kind"] == "cma"}

    pruid_of = {v: k for k, v in abbr_of.items()}

    def prov(c):  # the city's main province (cities.json lists it first; Ottawa-Gatineau → ON)
        if c.get("states"):
            return pruid_of.get(c["states"][0])
        o = owner[c["cell"]] if 0 <= c["cell"] < len(owner) else -1
        return states[o] if o >= 0 else None

    zones = {}
    for k, z in sorted(dom.items()):
        if z["kind"] == "cma":
            members = [c for c in cities if c["id"] == z["cma"]]
            kind, short = "metro", None
        else:
            members = [c for c in cities if prov(c) == z["province"] and c["id"] not in zone_cmas]
            kind, short = "rest_of_state", z["name"]
        members.sort(key=lambda c: -(c.get("population") or 0))
        if members:
            c = members[0]
            anchor = {"cell": c["cell"], "x": c["x"], "y": c["y"], "city": c["id"]}
        else:
            if z["lon"] is None:
                anchor = None
            else:
                x, y = proj(z["lon"], z["lat"])
                cells = [i for i, o in enumerate(owner) if o >= 0 and states[o] == z["province"]]
                cell = min(cells, key=lambda i: math.dist(grid.center(*grid.col_row(i)), (x, y))) if cells else -1
                if cell >= 0:
                    cx, cy = grid.center(*grid.col_row(cell))
                    anchor = {"cell": cell, "x": round(cx, 1), "y": round(cy, 1), "city": None}
                else:
                    anchor = None
        if kind == "metro":
            short = members[0]["name"] if members else z["name"].split(",")[0]
        zones[k] = {"id": k, "faf": [k], "name": z["name"], "short": short, "kind": kind,
                    "cfaf_kind": z["kind"], "states": [abbr_of.get(z["province"], z["province"])],
                    "cma": z.get("cma"), "cities": [c["id"] for c in members],
                    "counties": None, "anchor": anchor}
    return zones


# ------------------------------------------------------------------ flows


def aggregate(cf: dict, zones: dict):
    route = defaultdict(lambda: {"modes": defaultdict(lambda: [0.0, 0.0, 0.0]), "comm": defaultdict(float)})
    partner = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    tot = defaultdict(lambda: defaultdict(float))
    nat = defaultdict(float)
    for p in cf["pairs"]:
        a, b = p["o"], p["d"]
        ia, ib = a in zones, b in zones
        v = sum((m.get("value") or 0) for m in p["modes"].values())
        if ia and ib:
            nat["domestic"] += v
        elif ia:
            tot[a]["export"] += v
            nat["export"] += v
        elif ib:
            tot[b]["import"] += v
            nat["import"] += v
        if not (ia and ib):
            continue
        if a == b:
            tot[a]["within"] += v
            continue
        for m, d in p["modes"].items():
            partner[a][b][m] += d.get("value") or 0
            partner[b][a][m] += d.get("value") or 0
        r = route[(a, b) if a < b else (b, a)]
        for m, d in p["modes"].items():
            acc = r["modes"][m]
            acc[0] += d.get("value") or 0
            acc[1] += d.get("tonnes") or 0
            acc[2] += d.get("tkm") or 0
        for g, t in p.get("top_commodities") or []:
            r["comm"][g] += t
    return route, partner, tot, nat


# ------------------------------------------------------------------ paths


def road_graph(infra: dict | None) -> dict:
    cost = {}
    if not infra:
        return cost
    classes = [c["id"] for c in infra.get("road_classes", [])]
    for a, b, *_ in infra.get("rail", []):
        cost[(a, b)] = STEP_COST["rail"]
    for a, b, cls, *_ in infra.get("roads", []):
        cost[(a, b)] = min(cost.get((a, b), 99), STEP_COST.get(classes[cls] if cls < len(classes) else "major", 1.4))
    return cost


def shortest_path(grid: HexGrid, owner: list, links: dict, src: int, dst: int) -> list[int]:
    """Cheapest chain of neighbouring cells from src to dst (Dijkstra with an A* bound)."""
    def h(c):
        x0, y0 = grid.center(*grid.col_row(c))
        x1, y1 = grid.center(*grid.col_row(dst))
        return math.hypot(x1 - x0, y1 - y0) / (math.sqrt(3) * grid.radius) * STEP_COST["interstate"]

    best = {src: 0.0}
    prev = {}
    heap = [(h(src), 0.0, src)]
    while heap:
        _, d, c = heapq.heappop(heap)
        if c == dst:
            break
        if d > best.get(c, math.inf):
            continue
        for n in grid.neighbours(c):
            key = (c, n) if c < n else (n, c)
            step = links.get(key)
            if step is None:
                step = STEP_COST["land"] if owner[n] >= 0 else STEP_COST["water"]
            nd = d + step
            if nd < best.get(n, math.inf):
                best[n] = nd
                prev[n] = c
                heapq.heappush(heap, (nd + h(n), nd, n))
    if dst not in best:
        return [src, dst] if src == dst else []
    path = [dst]
    while path[-1] != src:
        path.append(prev[path[-1]])
    return path[::-1]


# ------------------------------------------------------------------ build


def build() -> None:
    world = load_interim("_world")
    grid, owner = HexGrid(**world["grid"]), world["owner"]
    proj = MapProjection(**world["projection"])
    payload = load_interim_payload("ca_freight")
    cf = payload["data"]
    abbr_of = {p["pruid"]: p["abbr"] for p in load_interim("ca_boundaries")["provinces"]}
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    ipath = WEB_DATA / "infrastructure.json"
    infra = json.loads(ipath.read_text()) if ipath.exists() else None

    zones = build_zones(cf, world, cities, abbr_of, proj)
    route, partner, tot, nat = aggregate(cf, zones)

    mode_ids = [m for m, _ in MODES]
    cands = []
    for (a, b), r in route.items():
        za, zb = zones[a], zones[b]
        if not za["anchor"] or not zb["anchor"]:
            continue
        dist = math.dist((za["anchor"]["x"], za["anchor"]["y"]), (zb["anchor"]["x"], zb["anchor"]["y"]))
        if dist < MIN_KM:
            continue
        value = sum(v[0] for v in r["modes"].values())
        if value > 0:
            cands.append((value, dist, a, b, r))
    cands.sort(key=lambda t: (-t[0], t[2], t[3]))

    links = road_graph(infra)
    routes, used = [], set()
    for rank, (value, dist, a, b, r) in enumerate(cands[:TOP_N], 1):
        modes = r["modes"]
        shares = {m: round(modes[m][0] / value, 4) if m in modes else 0.0 for m in mode_ids}
        top_c = max(r["comm"].items(), key=lambda kv: kv[1])[0] if r["comm"] else None
        if top_c:
            used.add(top_c)
        routes.append({
            "a": a, "b": b, "rank": rank,
            "value_mcad": round(value / 1e6, 1),
            "tons_k": round(sum(v[1] for v in modes.values()) / 1e3, 1),
            "tmiles_m": round(sum(v[2] for v in modes.values()) / 1e6, 1),
            "modes": shares, "top_mode": max(mode_ids, key=lambda m: shares[m]), "top_commodity": top_c,
            "dist_km": round(dist),
            "path": shortest_path(grid, owner, links, zones[a]["anchor"]["cell"], zones[b]["anchor"]["cell"]),
        })

    for zid, z in zones.items():
        ps = [[o, round(sum(ms.values()) / 1e6, 1), max(ms, key=ms.get)] for o, ms in partner[zid].items()
              if sum(ms.values()) > 0]
        ps.sort(key=lambda p: (-p[1], p[0]))
        z["partners"] = ps[:PARTNERS]
        z["totals_mcad"] = {
            "within": round(tot[zid]["within"] / 1e6, 1),
            "other_zones": round(sum(sum(ms.values()) for ms in partner[zid].values()) / 1e6, 1),
            "import": round(tot[zid]["import"] / 1e6, 1),   # from US & Mexico / other international zones
            "export": round(tot[zid]["export"] / 1e6, 1),
        }

    used_zones = {r["a"] for r in routes} | {r["b"] for r in routes}
    doc = {
        "version": 1,
        "vintage": payload["vintage"] + " (2017 vintage: latest CFAF year)",
        "year": 2017,
        "sources": ["ca_freight"],
        "rule": RULE,
        "path_note": PATH_NOTE,
        "units": {"value_mcad": "million current Canadian dollars (2017)", "tons_k": "thousand metric tonnes",
                  "tmiles_m": "million tonne-kilometres"},
        "modes": [{"id": m, "name": n} for m, n in MODES],
        "commodities": {g: g for g in sorted(used)},   # CFAF commodity group (by tonnes; values not split by group)
        "national_mcad": {k: round(nat[k] / 1e6, 1) for k in ("domestic", "import", "export")},
        "zones": sorted(zones.values(), key=lambda z: z["id"]),
        "routes": routes,
    }
    write_web("trade.json", doc)
    print(f"    {len(zones)} domestic zones, {len(cands)} pairs >= {MIN_KM} km, {len(routes)} routes over "
          f"{len(used_zones)} zones" + (f"; top: {zones[routes[0]['a']]['short']} - {zones[routes[0]['b']]['short']} "
                                       f"C${routes[0]['value_mcad'] / 1e3:.1f}B" if routes else ""))


# ------------------------------------------------------------------ check


def check(web_dir: Path) -> list[tuple[str, str]]:
    path = Path(web_dir) / "trade.json"
    if not path.exists():
        return [("NOTE", "trade.json not built (optional; run: build trade --deps)")]
    out = []
    doc = json.loads(path.read_text())
    for k in ("version", "vintage", "year", "sources", "rule", "modes", "commodities", "zones", "routes"):
        if k not in doc:
            out.append(("FAIL", f"trade.json lacks '{k}'"))
    if out:
        return out
    if doc["version"] != 1:
        out.append(("FAIL", f"trade.json version {doc['version']!r} (expected 1)"))
    wpath = Path(web_dir) / "world.json"
    world = json.loads(wpath.read_text()) if wpath.exists() else None
    grid = HexGrid(world["grid"]["radius"], world["grid"]["cols"], world["grid"]["rows"]) if world and "grid" in world else None
    owner = (world or {}).get("owner") or []
    cpath = Path(web_dir) / "cities.json"
    city_ids = {c["id"] for c in json.loads(cpath.read_text())} if cpath.exists() else None

    zones = {}
    probs = []
    for z in doc["zones"]:
        for k in ("id", "faf", "name", "short", "kind", "states", "cities", "anchor"):
            if k not in z:
                probs.append(f"zone {z.get('id')} lacks {k}")
        zones[z.get("id")] = z
        if z.get("kind") not in ("metro", "rest_of_state"):
            probs.append(f"zone {z.get('id')} kind {z.get('kind')!r}")
        a = z.get("anchor")
        if a is not None and grid is not None:
            c = a.get("cell")
            if not isinstance(c, int) or not 0 <= c < grid.size or (owner and owner[c] < 0):
                probs.append(f"zone {z.get('id')} anchor cell {c!r} is not Canadian land")
        if city_ids is not None and any(c not in city_ids for c in z.get("cities") or []):
            probs.append(f"zone {z.get('id')} lists unknown cities")
    if len(zones) != len(doc["zones"]):
        probs.append("duplicate zone ids")
    if probs:
        out.append(("FAIL", f"trade.json zones: {len(probs)} problems, e.g. {probs[:3]}"))
    else:
        out.append(("PASS", f"trade.json zones: {len(zones)} zones, {sum(1 for z in zones.values() if z['anchor'])} anchored"))

    mode_ids = {m["id"] for m in doc["modes"]}
    probs, ranks, pairs = [], [], set()
    for r in doc["routes"]:
        a, b = zones.get(r.get("a")), zones.get(r.get("b"))
        if a is None or b is None:
            probs.append(f"route {r.get('rank')}: unknown zone")
            continue
        pairs.add(tuple(sorted((r["a"], r["b"]))))
        ranks.append(r.get("rank"))
        for k in ("value_mcad", "tons_k", "dist_km"):
            if not isinstance(r.get(k), (int, float)) or r[k] < 0:
                probs.append(f"route {r['rank']}: {k} {r.get(k)!r}")
        if not isinstance(r.get("value_mcad"), (int, float)) or r["value_mcad"] <= 0:
            probs.append(f"route {r['rank']}: value must be positive")
        if r.get("top_mode") not in mode_ids or set(r.get("modes", {})) - mode_ids:
            probs.append(f"route {r['rank']}: unknown mode")
        shares = list(r.get("modes", {}).values())
        if shares and abs(sum(shares) - 1) > 0.01:
            probs.append(f"route {r['rank']}: mode shares sum to {sum(shares):.3f}")
        if r.get("top_commodity") is not None and r["top_commodity"] not in doc["commodities"]:
            probs.append(f"route {r['rank']}: commodity {r['top_commodity']} not named")
        p = r.get("path")
        if p is not None and grid is not None:
            if not p or (a["anchor"] and p[0] != a["anchor"]["cell"]) or (b["anchor"] and p[-1] != b["anchor"]["cell"]):
                probs.append(f"route {r['rank']}: path does not join the anchors")
            elif any(v not in grid.neighbours(u) for u, v in zip(p, p[1:])):
                probs.append(f"route {r['rank']}: path steps are not neighbours")
    if ranks != list(range(1, len(ranks) + 1)):
        probs.append("ranks are not 1..N in order")
    vals = [r["value_mcad"] for r in doc["routes"] if isinstance(r.get("value_mcad"), (int, float))]
    if vals != sorted(vals, reverse=True):
        probs.append("routes are not sorted by value")
    if len(pairs) != len(doc["routes"]):
        probs.append("duplicate zone pairs")
    if probs:
        out.append(("FAIL", f"trade.json routes: {len(probs)} problems, e.g. {probs[:3]}"))
    elif doc["routes"]:
        top = doc["routes"][0]
        out.append(("PASS", f"trade.json routes: {len(doc['routes'])} routes, ${sum(vals) / 1e3:,.0f}B in all; "
                            f"#1 {zones[top['a']]['short']} – {zones[top['b']]['short']} ${top['value_mcad'] / 1e3:,.1f}B"))
    else:
        out.append(("WARN", "trade.json has no routes"))
    size = path.stat().st_size
    if size > 300_000:
        out.append(("WARN", f"trade.json is {size / 1e3:.0f} kB (eager files should stay under ~300 kB)"))
    return out
