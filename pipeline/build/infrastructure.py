"""Tile improvements: freeways, major highways and railways rasterised onto hex links, plus ports and airports (Canada).

Lines are never shipped as polylines. Each NRCan Atlas of Canada 1:1M line (`ca_roads_rail`) is sampled every
SAMPLE_KM along its length, each sample is mapped to its hex, repeats in a row are dropped, a cell whose neighbours on
the line already touch is dropped (the line only clipped its corner), and every step between two cells becomes a link
between neighbouring cells (a step that skips cells is filled with a hex line walk).

Road classes (the US-era ids are kept so the renderer works unchanged): 0 "interstate" = Atlas class 0 (freeways,
multi-lane and Trans-Canada highways), 1 "major" = Atlas class 1 (National Highway System / principal highways and
expressways). Atlas class 2 (other roads) and class 3 (winter roads) are skipped: the renderer draws two road classes
only. Rail: tier 0 = Atlas mainline, tier 1 = collector / primary feeder; spurs, yards and rail ferries are skipped.
Links touching foreign land (owner -2) are dropped.

Ports: the 17 Canada Port Authorities (Transport Canada M17 tonnage, vendored transcription; ports 1-9 show 2024,
ports 10-17 show 2022: mixed years). Airports: every airport StatCan reports passengers or cargo for (2025).
A site's `cell` is the Canadian land cell at its point, or the nearest one up to SITE_RINGS hexes away.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "ca_roads_rail", "ca_ports", "ca_airports", "ca_boundaries", "cities.json"]
PRODUCES = ["infrastructure.json"]

SAMPLE_KM = 4.0
SITE_RINGS = 2
MAX_BRIDGE = 2  # a line may cross at most this many water hexes in a row (kept as a bridge / causeway)
# Real fixed crossings that should show as bridges (sanity list; lon, lat). A miss is reported, not fatal: at 25 km a
# narrow strait can fall between two land hexes and need no bridge at all.
KNOWN_CROSSINGS = {
    "Victoria Bridge (Montréal, rail)": (-73.528, 45.488),
    "Champlain Bridge (Montréal)": (-73.522, 45.466),
    "Canso Causeway (NS)": (-61.413, 45.648),
    "Confederation Bridge (PE-NB, road)": (-63.75, 46.20),
    "Burlington Bay Skyway (ON)": (-79.795, 43.302),
    "Lions Gate / Second Narrows (Vancouver)": (-123.03, 49.293),
    "Québec Bridge (QC)": (-71.288, 46.746),
}
ROAD_CLASSES = [{"id": "interstate", "name": "Freeway / Trans-Canada"}, {"id": "major", "name": "Major highway"}]
RAIL_TIERS = [{"id": "main", "name": "Main line"}, {"id": "secondary", "name": "Feeder line"}]
# Passenger tiers (enplaned + deplaned), a Canadian stand-in for FAA hub classes.
HUBS = {"L": "Large airport (10M+ passengers)", "M": "Medium airport (2-10M passengers)",
        "S": "Small airport (200k-2M passengers)", "N": "Regional airport (under 200k passengers)"}
HUB_TIERS = [(10_000_000, "L"), (2_000_000, "M"), (200_000, "S"), (0, "N")]
GREAT_LAKES = {"hamilton_oshawa", "thunder_bay", "windsor", "toronto"}
INLAND = {"montreal", "quebec", "trois_rivieres", "saguenay"}  # St. Lawrence / Saguenay river ports

RULES = {
    "roads": "NRCan Atlas of Canada 1:1M roads (2017), sampled every 4 km and snapped to hex-centre links. Class 0: "
             "freeways, multi-lane and Trans-Canada highways. Class 1: other National Highway System / principal "
             "highways and expressways, where no class-0 road already joins the same two hexes. Local roads and "
             "winter (ice) roads are not drawn. Route numbers are not in the source; Trans-Canada links are named.",
    "rail": "NRCan Atlas of Canada 1:1M railways (2017), sampled every 4 km and snapped to hex-centre links; tier 0 = "
            "main lines, tier 1 = collector / primary feeder lines. Spurs, yards and rail ferries are left out. "
            "Water hexes: a line that only clips a mostly-water coastal hex is rerouted over neighbouring land; a "
            "crossing of 1-2 water hexes with land on both sides is kept and listed in `bridges`; stubs ending in "
            "water and longer water crossings are dropped. Roads follow the same rule. "
            "No operator or traffic data.",
    "ports": "The 17 Canada Port Authorities by total tonnage (metric tonnes), Transport Canada "
             "table M17. MIXED YEARS: the top 9 show 2024 (2024 preliminary), ports 10-17 show 2022. Hand-placed "
             "harbour points (approximate). Private ports (Port Hawkesbury, Come By Chance, Kitimat, Port-Cartier) "
             "are not CPAs and are absent.",
    "airports": "Airports in StatCan tables 23-10-0253/0254 with passengers or cargo, 2025. Passengers "
                "enplaned + deplaned (StatCan). StatCan totals run ~3-4% below the airport authorities' own counts "
                "(different scope, e.g. YYZ 46.0 M vs 47.3 M in 2025); figures are StatCan's, not adjusted. "
                "Size tiers L/M/S/N by passengers.",
}


# ------------------------------------------------------------------ hex helpers


def _axial(grid: HexGrid, cell: int) -> tuple[int, int]:
    col, row = grid.col_row(cell)
    return col - (row - (row & 1)) // 2, row


def _from_axial(grid: HexGrid, q: int, r: int) -> int:
    col = q + (r - (r & 1)) // 2
    if 0 <= col < grid.cols and 0 <= r < grid.rows:
        return grid.index(col, r)
    return -1


def hex_distance(grid: HexGrid, a: int, b: int) -> int:
    (q1, r1), (q2, r2) = _axial(grid, a), _axial(grid, b)
    return (abs(q1 - q2) + abs(r1 - r2) + abs((q1 + r1) - (q2 + r2))) // 2


def hex_walk(grid: HexGrid, a: int, b: int) -> list[int]:
    """Cells on the hex line from a to b, both included (cube lerp with a tiny nudge to break ties)."""
    n = hex_distance(grid, a, b)
    if n <= 1:
        return [a, b] if a != b else [a]
    (q1, r1), (q2, r2) = _axial(grid, a), _axial(grid, b)
    out = []
    for i in range(n + 1):
        t = i / n
        x = q1 + (q2 - q1) * t + 1e-6
        z = r1 + (r2 - r1) * t + 1e-6
        y = -x - z
        rx, ry, rz = round(x), round(y), round(z)
        dx, dy, dz = abs(rx - x), abs(ry - y), abs(rz - z)
        if dx > dy and dx > dz:
            rx = -ry - rz
        elif dy <= dz:
            rz = -rx - ry
        c = _from_axial(grid, rx, rz)
        if c >= 0 and (not out or out[-1] != c):
            out.append(c)
    return out


def sample_cells(grid: HexGrid, pts: list[tuple[float, float]], keep=None) -> list[list[int]]:
    """Runs of distinct consecutive cells along a projected line, sampled every SAMPLE_KM. `keep(x, y)` False
    breaks the run (the sample is dropped)."""
    runs, run = [], []

    def add(x, y):
        nonlocal run
        if keep is not None and not keep(x, y):
            if len(run) > 1:
                runs.append(run)
            run = []
            return
        c = grid.cell_at(x, y)
        if c < 0:
            return
        if not run or run[-1] != c:
            run.append(c)

    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        steps = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / SAMPLE_KM))
        for i in range(steps):
            t = i / steps
            add(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
    if pts:
        add(*pts[-1])
    if len(run) > 1:
        runs.append(run)
    return runs


def straighten(grid: HexGrid, run: list[int]) -> list[int]:
    """Drop detour cells: where the cells before and after a cell are neighbours themselves, the line only clipped
    that cell's corner. Without this, a road running along a row boundary zigzags between two rows."""
    out = []
    for c in run:
        while len(out) >= 2 and c in grid.neighbours(out[-2]):
            out.pop()
        if not out or out[-1] != c:
            out.append(c)
    return out


def cell_path(grid: HexGrid, run: list[int]) -> list[int]:
    """Neighbour-to-neighbour cell path of a run (gaps filled with hex walks, corner clips straightened)."""
    run = straighten(grid, [c for path in ([run[0]], *(hex_walk(grid, a, b)[1:] for a, b in zip(run, run[1:])))
                            for c in path])
    out = [run[0]]
    for a, b in zip(run, run[1:]):
        out.extend(c for c in hex_walk(grid, a, b)[1:] if c != out[-1])
    return out


def _land_detour(grid, is_land, a, b, corridor, max_steps):
    """Shortest land path a→b (both land) of at most max_steps links, every cell within 1 hex of `corridor`."""
    near = set(corridor)
    for c in corridor:
        near.update(grid.neighbours(c))
    prev, frontier = {a: None}, [a]
    for _ in range(max_steps):
        nxt = []
        for c in frontier:
            for n in grid.neighbours(c):
                if n in prev or n not in near or not is_land(n):
                    continue
                prev[n] = c
                if n == b:
                    path = [b]
                    while prev[path[-1]] is not None:
                        path.append(prev[path[-1]])
                    return path[::-1]
                nxt.append(n)
        frontier = nxt
    return None


def fix_water(grid: HexGrid, path: list[int], is_land, stats=None) -> list[tuple[list[int], set]]:
    """Split a cell path at water hexes. Returns [(land-anchored path, bridge links)].

    Per maximal run of water hexes along the path:
      * at either end (a stub that ends in water): trimmed;
      * between land hexes A and B: rerouted over land when a land path A→B of at most
        max(3, water+1) links exists within 1 hex of the original cells (coastal lines through a mostly-water hex);
      * else if at most MAX_BRIDGE water hexes: kept, its links flagged as bridges (real short crossings);
      * else: dropped and the line is split (long crossings — ferries, mis-snapped shorelines)."""
    stats = stats if stats is not None else Counter()
    i, n = 0, len(path)
    while i < n and not is_land(path[i]):
        i += 1
    j = n
    while j > i and not is_land(path[j - 1]):
        j -= 1
    if i or j < n:
        stats["trimmed"] += (i > 0) + (j < n)
    out, cur, br = [], [], set()
    k = i
    while k < j:
        c = path[k]
        if is_land(c):
            cur.append(c)
            k += 1
            continue
        e = k
        while not is_land(path[e]):
            e += 1  # path[e] is land (path[j-1] is land)
        a, b, seg = path[k - 1], path[e], path[k:e]
        det = _land_detour(grid, is_land, a, b, [a, *seg, b], max(3, len(seg) + 1))
        if det:
            stats["rerouted"] += 1
            cur.extend(det[1:-1])
        elif len(seg) <= MAX_BRIDGE:
            stats["bridged"] += 1
            span = [a, *seg, b]
            br.update((min(u, v), max(u, v)) for u, v in zip(span, span[1:]))
            cur.extend(seg)
        else:
            stats["split"] += 1
            if len(cur) > 1:
                out.append((cur, br))
            cur, br = [], set()
        k = e
    if len(cur) > 1:
        out.append((cur, br))
    return out


def links_of(grid: HexGrid, run: list[int], is_land=None, bridges=None, stats=None) -> list[tuple[int, int]]:
    """Neighbour links along a run. With `is_land`, water hexes are fixed (see fix_water) and bridge links are added
    to the `bridges` set."""
    paths = [(cell_path(grid, run), set())]
    if is_land is not None:
        paths = fix_water(grid, paths[0][0], is_land, stats)
    out = []
    for path, br in paths:
        if bridges is not None:
            bridges |= br
        for u, v in zip(path, path[1:]):
            if u != v:
                out.append((u, v) if u < v else (v, u))
    return out


def reconnect(grid, raw: dict, fixed: dict, is_land, bridges: set, stats) -> None:
    """Restore connections that fix_water cut. Lines from different source features often meet in a water hex (a
    junction on a shoreline); trimming each one's water stub would split the network. For every cluster of water
    hexes in the raw link graph, each pair of its land neighbours that are no longer connected is rejoined by a land
    detour (<= 3 links, within 1 hex of the water cluster) or, when the water path is <= MAX_BRIDGE hexes, by a bridge
    through it. `raw`/`fixed` map (a, b) -> link attribute (class); `fixed` is updated in place."""
    parent = {}

    def find(c):
        parent.setdefault(c, c)
        while parent[c] != c:
            parent[c] = parent[parent[c]]
            c = parent[c]
        return c

    for a, b in fixed:
        parent[find(a)] = find(b)
    adj = defaultdict(set)
    for a, b in raw:
        adj[a].add(b)
        adj[b].add(a)
    seen = set()
    for w0 in sorted(adj):
        if is_land(w0) or w0 in seen:
            continue
        cluster, stack = {w0}, [w0]
        while stack:
            for n in adj[stack.pop()]:
                if not is_land(n) and n not in cluster:
                    cluster.add(n)
                    stack.append(n)
        seen |= cluster
        shore = sorted({n for c in cluster for n in adj[c] if is_land(n)})
        attr = min((t for (a, b), t in raw.items() if a in cluster or b in cluster), default=0)
        for i, u in enumerate(shore):
            for v in shore[i + 1:]:
                if find(u) == find(v):
                    continue
                det = _land_detour(grid, is_land, u, v, [u, *cluster, v], 3)
                if det:
                    span, kind = det, "rejoined"
                else:
                    prev, q = {u: None}, [u]  # water path u -> v through the cluster
                    while q and v not in prev:
                        c = q.pop(0)
                        for n in adj[c]:
                            if n not in prev and (n in cluster or n == v) and (c == u or c in cluster):
                                prev[n] = c
                                q.append(n)
                    if v not in prev:
                        stats["unresolved"] += 1
                        continue
                    span = [v]
                    while prev[span[-1]] is not None:
                        span.append(prev[span[-1]])
                    if len(span) - 2 > MAX_BRIDGE:
                        stats["unresolved"] += 1
                        stats[f"unresolved_{len(span) - 2}"] += 1
                        continue
                    kind = "rejoin_bridged"
                for x, y in zip(span, span[1:]):
                    k = (min(x, y), max(x, y))
                    fixed[k] = min(attr, fixed.get(k, 9))
                    if kind == "rejoin_bridged":
                        bridges.add(k)
                stats[kind] += 1
                parent[find(u)] = find(v)


# ------------------------------------------------------------------ roads and rail


def build_roads(grid, proj, owner, rr, is_land=None, bridges=None, stats=None, _raw=False):
    if is_land is not None:  # raw (unfixed) network, for reconnect()
        raw_rows = build_roads(grid, proj, owner, rr, _raw=True)
        raw = {(a, b): c for a, b, c, *_ in raw_rows}
        named = defaultdict(set)  # cell -> (class, name) of raw links through it, to name rejoined links
        for a, b, c, nm in raw_rows:
            if nm:
                named[a].add((c, nm))
                named[b].add((c, nm))
    cls_of = defaultdict(lambda: 9)
    names = defaultdict(Counter)
    for f in rr["roads"]:
        cls = f["class"]
        if cls not in (0, 1):
            continue  # other roads (2), winter roads (3)
        name = "Trans-Canada" if f.get("trans_canada") else None
        for line in f["lines"]:
            pts = [proj(lon, lat) for lon, lat in line]
            for run in sample_cells(grid, pts):
                for a, b in links_of(grid, run, is_land, bridges, stats):
                    if owner[a] < 0 and owner[b] < 0 and not _raw and (bridges is None or (a, b) not in bridges):
                        continue
                    if owner[a] == -2 or owner[b] == -2:
                        continue  # into the US
                    if cls < cls_of[(a, b)]:
                        cls_of[(a, b)] = cls
                        names[(a, b)].clear()
                    if cls == cls_of[(a, b)] and name:
                        names[(a, b)][name] += 1
    added = set()
    if is_land is not None:
        fixed = dict(cls_of)
        reconnect(grid, raw, fixed, is_land, bridges, stats)
        for k, c in fixed.items():
            if k not in cls_of:
                added.add(k)
                cls_of[k] = c
                nm = sorted(nm for cc, nm in named[k[0]] & named[k[1]] if cc == c)
                if nm:
                    names[k][nm[0]] += 1
    rows = [[a, b, cls, (names[(a, b)].most_common(1)[0][0] if names[(a, b)] else None)]
            for (a, b), cls in sorted(cls_of.items())]
    # Gap fill: a rerouted/bridged link whose BOTH ends continue a named route (e.g. the Confederation Bridge between
    # two Trans-Canada segments) carries that name, so the route doesn't read as broken.
    ends = defaultdict(Counter)
    for a, b, cls, nm in rows:
        if nm:
            ends[a][nm] += 1
            ends[b][nm] += 1
    nbr = defaultdict(set)
    for a, b, _c, _n in rows:
        nbr[a].add(b)
        nbr[b].add(a)

    def near(c):  # route names at a cell or one link away
        out = set(ends[c])
        for n in nbr[c]:
            out |= set(ends[n])
        return out

    for r in rows:
        if not r[3] and r[2] == 0 and ((r[0], r[1]) in added or (bridges and (r[0], r[1]) in bridges)):
            common = sorted(near(r[0]) & near(r[1]))
            if common:
                r[3] = sorted(common)[0]
    return rows


def build_rail(grid, proj, owner, rr, is_land=None, bridges=None, stats=None, _raw=False):
    if is_land is not None:
        raw = {(a, b): t for a, b, t in build_rail(grid, proj, owner, rr, _raw=True)}
    tier_of = {}
    for f in rr["rail"]:
        tier = f["class"]
        if tier not in (0, 1):
            continue
        for line in f["lines"]:
            pts = [proj(lon, lat) for lon, lat in line]
            for run in sample_cells(grid, pts):
                for a, b in links_of(grid, run, is_land, bridges, stats):
                    if owner[a] == -2 or owner[b] == -2 or (owner[a] < 0 and owner[b] < 0 and not _raw
                                                                          and (bridges is None or (a, b) not in bridges)):
                        continue
                    tier_of[(a, b)] = min(tier, tier_of.get((a, b), 9))
    if is_land is not None:
        reconnect(grid, raw, tier_of, is_land, bridges, stats)
    return [[a, b, t] for (a, b), t in sorted(tier_of.items())]


# ------------------------------------------------------------------ sites


class Locator:
    def __init__(self, world, grid, proj):
        self.grid, self.proj, self.world = grid, proj, world
        self.owner, self.county, self.geoids = world["owner"], world["county"], world["counties"]
        abbr_of = {p["pruid"]: p["abbr"] for p in load_interim("ca_boundaries")["provinces"]}
        self.abbrs = [abbr_of.get(f) for f in world["states"]]
        self.abbr_of = abbr_of
        city_ids = {c["id"] for c in json.loads((WEB_DATA / "cities.json").read_text())}
        self.cma, self.cmas, self.city_ids = world["cma"], world["cmas"], city_ids

    def land_cell(self, x, y, rings=SITE_RINGS) -> int:
        grid, owner = self.grid, self.owner
        cell = grid.cell_at(x, y)
        if cell < 0:
            return -1
        if owner[cell] >= 0:
            return cell
        seen, frontier = {cell}, [cell]
        for _ in range(rings):
            ring = [n for c in frontier for n in grid.neighbours(c) if n not in seen]
            ring = list(dict.fromkeys(ring))
            seen.update(ring)
            land = [n for n in ring if owner[n] >= 0]
            if land:
                return min(land, key=lambda n: math.dist(grid.center(*grid.col_row(n)), (x, y)))
            frontier = ring
        return -1

    def place(self, lon, lat, pruid=None) -> dict | None:
        """Hex placement; `state` is the source's province (PRUID) when given, since a 25 km hex can straddle a
        border (e.g. Ottawa airport's hex is mostly Gatineau, QC)."""
        if lon is None or lat is None:
            return None
        x, y = self.proj(lon, lat)
        cell = self.land_cell(x, y)
        if cell < 0:
            return None
        ci = self.county[cell]
        mi = self.cma[cell]
        cma = self.cmas[mi] if mi >= 0 else None
        return {"x": round(x, 1), "y": round(y, 1), "lon": round(lon, 5), "lat": round(lat, 5), "cell": cell, "county": self.geoids[ci] if ci >= 0 else None,
                "cbsa": cma if cma in self.city_ids else None,
                "state": self.abbr_of.get(pruid) or self.abbrs[self.owner[cell]]}


def build_ports(loc: Locator, ports: dict) -> list[dict]:
    out = []
    mixed = bool(ports.get("mixed_years"))
    for p in ports["ports"]:
        at = loc.place(p["lon"], p["lat"], p.get("province"))
        if at is None:
            print(f"    ! port {p['id']} not placed")
            continue
        ptype = "great_lakes" if p["id"] in GREAT_LAKES else "inland" if p["id"] in INLAND else "coastal"
        label = f"{p['name']} ({p['year']}{', mixed-year table' if mixed else ''})"
        out.append({"id": p["id"], "name": p["name"], "label": label, "type": ptype, "rank": p["rank"],
                    "tons": _int(p["tonnes"]), "tonnes": _int(p["tonnes"]), "units": "metric tonnes",
                    "domestic": None, "foreign": None, "imports": None, "exports": None, "year": p["year"],
                    "mixed_years": mixed, "t2022": p.get("t2022"), "t2023": p.get("t2023"), "t2024": p.get("t2024"),
                    **at})
    return out


def _hub(pax):
    if not pax:
        return None
    return next(h for lim, h in HUB_TIERS if pax >= lim)


def build_airports(loc: Locator, ap: dict) -> list[dict]:
    out = []
    for a in ap["airports"]:
        at = loc.place(a["lon"], a["lat"], a.get("province"))
        if at is None:
            print(f"    ! airport {a['id']} not placed")
            continue
        out.append({"id": a.get("iata") or a["id"], "icao": a.get("icao"), "name": a["name"],
                    "city": a["name"].split("/")[0].split(" International")[0].strip(), "hub": _hub(a["passengers"]),
                    "passengers": _int(a["passengers"]), "passengers_prev": _int(a["passengers_prev"]),
                    "domestic": _int(a.get("domestic")),
                    "transborder": _int(a.get("transborder")), "other_international": _int(a.get("other_international")),
                    "cargo_lbs": None, "cargo_tonnes": _int(a.get("cargo_tonnes")), "year": ap["year"], **at})
    out.sort(key=lambda a: -(a["passengers"] or 0))
    seen = Counter(a["id"] for a in out)
    for a in out:  # duplicate IATA (rare) → fall back to the source id
        if seen[a["id"]] > 1 and a["icao"]:
            a["id"] = a["icao"]
    return out


def _int(v):
    return None if v is None else int(round(v))


# ------------------------------------------------------------------ build


def build() -> None:
    world = load_interim("_world")
    grid, proj, owner = HexGrid(**world["grid"]), MapProjection(**world["projection"]), world["owner"]
    rr_p = load_interim_payload("ca_roads_rail")
    water = world["water"]

    def is_land(c):
        return water[c] == 0 and owner[c] >= 0

    rb, wb, rs, ws = set(), set(), Counter(), Counter()
    roads = build_roads(grid, proj, owner, rr_p["data"], is_land, rb, rs)
    rail = build_rail(grid, proj, owner, rr_p["data"], is_land, wb, ws)
    bridges = {"roads": sorted([a, b] for a, b, *_ in roads if (a, b) in rb),
               "rail": sorted([a, b] for a, b, *_ in rail if (a, b) in wb)}
    print(f"    water fixes: roads {dict(rs)}, rail {dict(ws)}; bridge links: {len(bridges['roads'])} road, "
          f"{len(bridges['rail'])} rail")
    bcells = {c for k in bridges.values() for l in k for c in l if water[c] != 0}
    for name, (lon, lat) in KNOWN_CROSSINGS.items():
        c = grid.cell_at(*proj(lon, lat))
        ring = {c, *grid.neighbours(c)}
        hit = bool(ring & bcells)
        land_link = any(a in ring and b in ring for a, b, *_ in rail + roads)
        state = "bridge" if hit else "land link (strait falls between land hexes)" if land_link else "MISSING"
        print(f"      crossing {name}: {state}")

    loc = Locator(world, grid, proj)
    ports_p = load_interim_payload("ca_ports")
    ap_p = load_interim_payload("ca_airports")
    ports = build_ports(loc, ports_p["data"])
    airports = build_airports(loc, ap_p["data"])

    pv = ports_p["vintage"] + (" — MIXED YEARS: top 9 ports 2024, ports 10-17 2022" if ports_p["data"].get("mixed_years") else "")
    doc = {
        "version": 1,
        "vintage": {"roads": rr_p["vintage"], "rail": rr_p["vintage"], "ports": pv,
                    "airports": f"{ap_p['vintage']} (passengers enplaned + deplaned, StatCan; ~3-4% below airport-authority counts)"},
        "sources": ["ca_roads_rail", "ca_ports", "ca_airports"],
        "rules": RULES,
        "road_classes": ROAD_CLASSES,
        "rail_tiers": RAIL_TIERS,
        "hubs": HUBS,
        "roads": roads,
        "rail": rail,
        "bridges": bridges,
        "ports": ports,
        "airports": airports,
    }
    write_web("infrastructure.json", doc)
    road_cells = {c for a, b, *_ in roads for c in (a, b) if owner[c] >= 0}
    rail_cells = {c for a, b, _ in rail for c in (a, b) if owner[c] >= 0}
    land = sum(1 for o in owner if o >= 0)
    n0 = sum(1 for r in roads if r[2] == 0)
    print(f"    roads: {n0} freeway + {len(roads) - n0} major links on {len(road_cells)} of {land} land hexes; "
          f"rail: {len(rail)} links on {len(rail_cells)} hexes; {len(ports)} ports, {len(airports)} airports")


# ------------------------------------------------------------------ check


def _neighbours(grid_doc):
    return HexGrid(grid_doc["radius"], grid_doc["cols"], grid_doc["rows"])


def check(web_dir: Path) -> list[tuple[str, str]]:
    path = Path(web_dir) / "infrastructure.json"
    if not path.exists():
        return [("NOTE", "infrastructure.json not built (optional; run: build infrastructure --deps)")]
    out = []
    doc = json.loads(path.read_text())
    for k in ("version", "vintage", "sources", "road_classes", "roads", "rail", "ports", "airports"):
        if k not in doc:
            out.append(("FAIL", f"infrastructure.json lacks '{k}'"))
    if any(lv == "FAIL" for lv, _ in out):
        return out
    if doc["version"] != 1:
        out.append(("FAIL", f"infrastructure.json version {doc['version']!r} (expected 1)"))
    wpath = Path(web_dir) / "world.json"
    world = json.loads(wpath.read_text()) if wpath.exists() else None
    if not world or "grid" not in world:
        return out + [("NOTE", "infrastructure.json: world.json unavailable, cell checks skipped")]
    grid = _neighbours(world["grid"])
    owner = world.get("owner") or []
    n = grid.size
    county_ids = {c["geoid"] for c in world.get("counties", [])}
    cpath = Path(web_dir) / "cities.json"
    city_ids = {c["id"] for c in json.loads(cpath.read_text())} if cpath.exists() else None
    spath = Path(web_dir) / "sources.json"
    if spath.exists():
        src = json.loads(spath.read_text())
        ids = {s["id"] for s in (src.get("sources", src) if isinstance(src, dict) else src) if isinstance(s, dict)}
        miss = [s for s in doc["sources"] if s not in ids]
        if ids and miss:
            out.append(("WARN", f"infrastructure.json cites sources missing from sources.json: {miss}"))

    bridge_pairs = {tuple(l) for k in (doc.get("bridges") or {}).values() for l in k}

    def bad_link(link, ncls):
        if not isinstance(link, list) or len(link) < 3:
            return "shape"
        a, b, c = link[:3]
        if not all(isinstance(v, int) for v in (a, b, c)):
            return "types"
        if not (0 <= a < b < n):
            return "order/range"
        if b not in grid.neighbours(a):
            return "not neighbours"
        if len(owner) == n and owner[a] < 0 and owner[b] < 0 and (a, b) not in bridge_pairs:
            return "no Canadian land end"
        if not 0 <= c < ncls:
            return "class"
        return None

    for key, ncls in (("roads", len(doc["road_classes"])), ("rail", len(doc.get("rail_tiers") or [0, 1]))):
        links = doc[key]
        bad = [(l, why) for l in links if (why := bad_link(l, ncls))]
        pairs = [tuple(l[:2]) for l in links if isinstance(l, list)]
        dup = len(pairs) - len(set(pairs))
        if bad or dup:
            out.append(("FAIL", f"infrastructure.json {key}: {len(bad)} bad links (e.g. {bad[:2]}), {dup} duplicates"))
        else:
            cells = {c for l in links for c in l[:2]}
            out.append(("PASS", f"infrastructure.json {key}: {len(links)} neighbour links on {len(cells)} hexes"))
    water = world.get("water") or []
    if len(water) == n:
        bset = doc.get("bridges") or {}
        for key in ("roads", "rail"):
            bl = {tuple(l) for l in bset.get(key, [])}
            wet = [l[:2] for l in doc[key] if (water[l[0]] or water[l[1]]) and tuple(l[:2]) not in bl]
            stale = [l for l in bl if l not in {tuple(x[:2]) for x in doc[key]}]
            if wet or stale:
                out.append(("FAIL", f"infrastructure.json {key}: {len(wet)} non-bridge links touch water (e.g. "
                                    f"{wet[:3]}), {len(stale)} bridges not in links"))
            else:
                out.append(("PASS", f"infrastructure.json {key}: no non-bridge link touches water ({len(bl)} bridges)"))
    if any(not (r[3] is None or isinstance(r[3], str)) for r in doc["roads"] if len(r) > 3):
        out.append(("FAIL", "infrastructure.json roads: route name must be a string or null"))

    def check_sites(key, num_keys):
        probs = []
        for s in doc[key]:
            c = s.get("cell")
            if not isinstance(c, int) or not 0 <= c < n or (len(owner) == n and owner[c] < 0):
                probs.append(f"{s.get('id')}: cell {c!r} is not Canadian land")
                continue
            if any(s.get(k) is not None and not isinstance(s.get(k), (int, float)) for k in num_keys):
                probs.append(f"{s.get('id')}: non-numeric value")
            cx, cy = grid.center(*grid.col_row(c))
            if not all(isinstance(s.get(k), (int, float)) for k in ("x", "y")) or \
                    math.dist((cx, cy), (s["x"], s["y"])) > (SITE_RINGS + 1) * world["grid"]["radius"] * 2:
                probs.append(f"{s.get('id')}: x/y far from its cell")
            if s.get("county") is not None and county_ids and s["county"] not in county_ids:
                probs.append(f"{s.get('id')}: unknown county {s['county']}")
            if s.get("cbsa") is not None and city_ids is not None and s["cbsa"] not in city_ids:
                probs.append(f"{s.get('id')}: unknown cbsa {s['cbsa']}")
        ids = [s.get("id") for s in doc[key]]
        if len(ids) != len(set(ids)):
            probs.append("duplicate ids")
        return probs

    for key, nums in (("ports", ("tons", "domestic", "foreign", "imports", "exports", "rank")),
                      ("airports", ("passengers", "passengers_prev", "cargo_lbs"))):
        probs = check_sites(key, nums)
        if probs:
            out.append(("FAIL", f"infrastructure.json {key}: {len(probs)} problems, e.g. {probs[:3]}"))
        else:
            metro = sum(1 for s in doc[key] if s.get("cbsa"))
            out.append(("PASS", f"infrastructure.json {key}: {len(doc[key])} sites, {metro} in a mapped metro"))
    hubs = Counter(a.get("hub") for a in doc["airports"])
    out.append(("NOTE", "infrastructure.json airports by hub: " + ", ".join(f"{k or 'cargo-only'} {v}" for k, v in
                                                                         sorted(hubs.items(), key=lambda kv: str(kv[0])))))
    size = path.stat().st_size
    if size > 300_000:
        out.append(("WARN", f"infrastructure.json is {size / 1e3:.0f} kB (eager files should stay under ~300 kB)"))
    return out
