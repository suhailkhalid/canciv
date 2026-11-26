"""States = Canada's 13 provinces and territories (world.json `states`, keyed by PRUID in `fips`): the same economic
profile as a city (population estimate July 1 2025, Census 2021 workers and incomes, LFS unemployment for the 10
provinces, GDP 2024 at basic prices from 36-10-0402 carried forward: an ESTIMATE), plus `gdp_market` (published GDP at
market prices, 36-10-0222), ranks, and a label anchor.

Also land-cover shares over the state's hexes and the MW of the power plants mapped in resources.json
(only the sites above each type's threshold, so not the state's total capacity).

Ranks are among the 13 provinces and territories (1 = largest). The label anchor is the state's
"pole of inaccessibility" on the hex map (the hex farthest from the border, by hex
steps, or one nearly as deep that fits a bigger name), turned along the state's long axis
when that helps, and sized to fit the run of the state's own hexes through the anchor.
`size` assumes ~0.6 em per character; for very small states (RI, DE) the 14 km minimum
can exceed the state, so the frontend should still clamp or hide those labels.
"""

from __future__ import annotations

import json
import math
from collections import deque

from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web
from .growth import BASELINE_YEAR, rate
from .yields import YIELDS, census_profile, economy, gdp_profile, sector_jobs

REQUIRES = ["_world", "_gdp_est", "ca_popest", "ca_census2021", "ca_census_industry", "ca_lfs_cma", "ca_gdp_prov",
            "ca_gazetteer", "resources.json"]
PRODUCES = ["states.json"]
TOP_MUNIS = 10

MIN_LABEL_KM, MAX_LABEL_KM = 14.0, 110.0  # suggested font height range, map km


def label_anchor(grid: HexGrid, owner: list[int], s: int, name: str) -> dict | None:
    """{x, y, angle, size} for state index `s`, or None if it owns no hex (e.g. DC).

    angle: degrees, clockwise on screen (y down), in (-90, 90]. size: suggested font height in map km.
    """
    cells = [i for i, o in enumerate(owner) if o == s]
    if not cells:
        return None
    # Multi-source BFS from the border hexes inward.
    dist = {}
    queue = deque()
    for c in cells:
        nb = grid.neighbours(c)
        if len(nb) < 6 or any(owner[n] != s for n in nb):
            dist[c] = 0
            queue.append(c)
    while queue:
        c = queue.popleft()
        for n in grid.neighbours(c):
            if owner[n] == s and n not in dist:
                dist[n] = dist[c] + 1
                queue.append(n)
    pts = {c: grid.center(*grid.col_row(c)) for c in cells}
    mx = sum(p[0] for p in pts.values()) / len(cells)
    my = sum(p[1] for p in pts.values()) / len(cells)

    # Principal axis of the hex centres. Labels stay horizontal unless tilting them
    # along a clearly elongated state (at most 45°) allows a much bigger name.
    sxx = sum((p[0] - mx) ** 2 for p in pts.values())
    syy = sum((p[1] - my) ** 2 for p in pts.values())
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pts.values())
    theta = 0.5 * math.atan2(2 * sxy, sxx - syy)  # (-90°, 90°], clockwise on screen
    angles = [0.0] + ([theta] if 1 <= abs(math.degrees(theta)) <= 45 else [])
    step = grid.radius / 4

    def reach(x: float, y: float, ux: float, uy: float) -> float:
        """Distance (km) from (x, y) along (ux, uy) before leaving the state's hexes."""
        t = 0.0
        while True:
            c = grid.cell_at(x + (t + step) * ux, y + (t + step) * uy)
            if c < 0 or owner[c] != s:
                return t + step / 2
            t += step

    def fit(c: int, t: float) -> float:
        """Font height (km) for a label centred on hex c at angle t: ~0.6 em per character
        over 90% of the local run through c, and no taller than 80% of the local breadth.
        The run is then re-measured along the label's top and bottom edges (twice), so the
        whole box, not just its centre line, stays inside the state."""
        (x, y), ux, uy = pts[c], math.cos(t), math.sin(t)
        across = 2 * min(reach(x, y, -uy, ux), reach(x, y, uy, -ux))
        h, offsets = 0.8 * across, [0.0]
        for _ in range(3):
            along = min(
                2 * min(reach(x - o * uy, y + o * ux, ux, uy), reach(x - o * uy, y + o * ux, -ux, -uy))
                for o in offsets
            )
            h = min(h, 0.9 * along / (0.6 * max(len(name), 4)))
            offsets = [0.0, h / 2, -h / 2]
        return h

    # Candidates: the pole of inaccessibility and hexes nearly as deep; pick the one (and angle)
    # that fits the biggest label, a tilted label only if it is 25% bigger than a flat one.
    far = max(dist.values())
    best = None
    for c in cells:
        if dist[c] < far - 1:
            continue
        for t in angles:
            size = fit(c, t) / (1.25 if t else 1.0)
            score = (round(size), -math.hypot(pts[c][0] - mx, pts[c][1] - my))
            if best is None or score > best[0]:
                best = (score, c, t, size * (1.25 if t else 1.0))
    _, pole, angle, size = best
    px, py = pts[pole]
    return {
        "x": round(px, 1),
        "y": round(py, 1),
        "angle": round(math.degrees(angle), 1),
        "size": round(max(MIN_LABEL_KM, min(MAX_LABEL_KM, size)), 1),
    }


PCT_KEYS = ["forest", "crop", "pasture", "grass", "shrub", "wetland", "developed"]
ENERGY_NOTE = ("Only the power plants and wind/solar/battery clusters mapped as resources, each above its type's "
               "size threshold (e.g. gas plants of 1,500 MW or more), are counted: this is not the province's total "
               "generating capacity.")


def land_shares(world: dict, s: int) -> dict | None:
    """Mean world `pct` (0..100) over the state's cells with land-cover samples, as 0..1 fractions."""
    pct, cover, owner = world.get("pct"), world.get("cover"), world["owner"]
    if not pct or not cover:
        return None
    cells = [i for i, o in enumerate(owner) if o == s and cover[i]]
    if not cells:
        return None
    return {k: round(sum(pct[k][i] for i in cells) / len(cells) / 100, 3) for k in PCT_KEYS}


def energy_by_state() -> dict[str, dict] | None:
    """abbr → {unit, total, by_type, sites, note} summed from resources.json items of every MW type
    (states without a mapped site get zeros under "", the default row); None if resources.json is not built."""
    path = WEB_DATA / "resources.json"
    if not path.exists():
        return None
    res = json.loads(path.read_text())
    mw_types = [t["id"] for t in res["types"] if t["unit"] == "MW"]
    mw: dict[str, dict] = {}
    sites: dict[str, dict] = {}
    for it in res["items"]:
        if it["type"] in mw_types and it.get("state"):
            mw.setdefault(it["state"], dict.fromkeys(mw_types, 0))[it["type"]] += it["value"] or 0
            sites.setdefault(it["state"], dict.fromkeys(mw_types, 0))[it["type"]] += 1
    out = {}
    for abbr in ["", *mw]:
        by_type = {k: round(v) for k, v in mw.get(abbr, dict.fromkeys(mw_types, 0)).items()}
        out[abbr] = {"unit": "MW", "total": sum(by_type.values()), "by_type": by_type,
                     "sites": sites.get(abbr, dict.fromkeys(mw_types, 0)), "note": ENERGY_NOTE}
    return out


def build() -> None:
    world = load_interim("_world")
    est = load_interim("_gdp_est")
    pe = load_interim("ca_popest")
    census = load_interim("ca_census2021")
    cind = load_interim("ca_census_industry")
    lfs = load_interim("ca_lfs_cma")
    gdp_prov = load_interim("ca_gdp_prov")
    gaz = load_interim("ca_gazetteer")
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    years = pe["years_pr"]
    end = max(pe["years_cma"])  # the year the panels show (nation.json "year")
    i0, i1 = years.index(BASELINE_YEAR), years.index(end)

    energy = energy_by_state()
    if energy is None:
        print("    resources.json not built yet: energy left null")
    states = []
    for i, pr in enumerate(world["states"]):
        pop = pe["provinces"][pr]["pop"]
        name = gaz["provinces"][pr].get("name") or pe["provinces"][pr]["name"]
        abbr = gaz["pr_abbr"][pr]
        jobs, employed = sector_jobs(cind["provinces"].get(pr))
        ur = lfs["ur_pr"].get(pr)
        econ = economy(
            {"population": pop[i1], "jobs": jobs, "employed": employed,
             "unemployment": round(ur / 100, 4) if ur is not None else None, **census_profile(census["pr"].get(pr))},
            gdp_profile(est["provinces"].get(pr), est["year"]),
        )
        market = gdp_prov["gdp_market_nominal"].get(pr)
        states.append(
            {
                "fips": pr,
                "abbr": abbr,
                "name": name,
                **econ,
                "gdp_market": round(market) if market is not None else None,
                "gdp_market_year": gdp_prov["year_chained"],
                "growth": rate(pop[i1], pop[i0]),
                "growth_years": [BASELINE_YEAR, end],
                "ranks": {},
                "label": label_anchor(grid, owner, i, name),
                "land": land_shares(world, i),
                "energy": dict(energy.get(abbr) or energy[""]) if energy is not None else None,
            }
        )
    # Biggest municipalities (CSDs, Census 2021 count) per province: the panel's "big cities" list. Same ranking as
    # municipalities.json `top_by_province` (population, then CSDUID); each links to its parent CMA/CA (or null).
    meta = census.get("csd_meta") or {}
    for s in states:
        mine = sorted((u for u, m in meta.items() if m["pr"] == s["fips"]), key=lambda u: (-meta[u]["pop"], u))
        s["top_municipalities"] = [
            {"id": u, "name": meta[u]["name"].split(" / ")[0], "population": meta[u]["pop"], "cma": meta[u].get("cma")}
            for u in mine[:TOP_MUNIS]]
    for y in YIELDS:
        key = y["key"]
        ranked = sorted((s for s in states if s["yields"][key] is not None), key=lambda s: -s["yields"][key])
        for r, s in enumerate(ranked, 1):
            s["ranks"][key] = r
        for s in states:
            s["ranks"].setdefault(key, None)
    write_web("states.json", states)
    total = sum(s["population"] for s in states)
    print(f"    {len(states)} provinces/territories; population {total:,} ({end}) vs Canada "
          f"{pe['canada']['pop'][i1]:,}; GDP {sum(s['gdp'] for s in states) / 1e12:.3f} T CAD basic prices "
          f"(market prices {sum(s['gdp_market'] or 0 for s in states) / 1e12:.3f} T)")
