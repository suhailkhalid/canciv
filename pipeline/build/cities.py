"""Cities = Canada's 152 census metropolitan areas (CMAs) and census agglomerations (CAs), 2021 delineation.

Each city keeps its true position (x, y): the NRCan Geographical Names point of its core municipality (the CSD named
first in the CMA name, else the most populous member). It gets one land cell for its banner: the cell under that
point, snapped to the nearest Canadian land cell when that is water or foreign, and nudged up to 2 rings away when a
bigger city already holds it.

Population is Statistics Canada's July 1 2025 estimate (17-10-0148, 2021 borders), growth 2021 → 2025 from the same
series. Workers by industry (the non-Gold yields) are Census 2021. Gold is estimated GDP 2024 (gdp_estimate.py).
Unemployment is the Labour Force Survey rate (3-month moving average, 41 CMAs only). For the City view each city also
gets its member census divisions, a hex footprint (world.json `cma` cells), its yearly population series, ranks
among all cities and its 5 nearest peers by population (see docs/DATA_CONTRACTS.md).
"""

from __future__ import annotations

import math
import re

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, load_interim_payload, write_web
from .growth import rate
from .yields import GDP_INDUSTRIES, INDUSTRY_LINES, YIELDS, census_jobs, census_profile, economy, gdp_profile, sector_jobs

REQUIRES = ["_world", "_gdp_est", "ca_cma", "ca_gazetteer", "ca_popest", "ca_census2021", "ca_census_industry",
            "ca_lfs_cma"]
PRODUCES = ["cities.json", "nation.json"]

CAPITAL = "505"  # Ottawa - Gatineau
BASELINE_YEAR = 2021
# Core municipalities whose CGN point has another name (the CSD is a large rural/amalgamated municipality).
CORE_PLACE = {"Wood Buffalo": "Fort McMurray", "Cape Breton": "Sydney", "Chatham-Kent": "Chatham",
              "Kawartha Lakes": "Lindsay", "Norfolk": "Simcoe", "Centre Wellington": "Fergus", "Essa": "Angus",
              # municipality tier (municipalities.py): rural/amalgamated CSDs whose CGN point is not CSD-linked; the
              # banner goes on the main community (NRCan CGN by name, <= NAME_MATCH_KM from the CSD centroid), not
              # the outline centroid (Strathcona County's centroid is ~20 km east of Sherwood Park)
              "Strathcona County": "Sherwood Park", "West Hants": "Windsor", "East Hants": "Elmsdale",
              "Queens": "Liverpool", "Three Rivers": "Montague", "Springfield": "Oakbank", "Taché": "Lorette",
              "Cape Dorset": "Kinngait"}
CODE_RANK = {"CITY": 6, "TOWN": 5, "MUN1": 4, "MUN2": 4, "VILG": 3, "HAM": 2, "IR": 1}
CSD_SUFFIX = re.compile(r", (CY|T|V|MU|DM|RM|SM|CT|VL|M|P|C|TP|ID|CV|RGM|SV|HAM|NH|IRI|S-É|SÉ)$")


def display_name(name: str) -> str:
    """'Kitchener - Cambridge - Waterloo' → 'Kitchener'; 'Greater Sudbury / Grand Sudbury' → 'Greater Sudbury'."""
    return re.split(r" - | / ", name)[0].strip()


def ring_search(grid: HexGrid, start: int, max_rings: int):
    """Yield (ring, cell) for every cell within `max_rings` steps of `start`, nearest rings first."""
    seen = {start}
    frontier = [start]
    yield 0, start
    for ring in range(1, max_rings + 1):
        nxt = []
        for c in frontier:
            for n in grid.neighbours(c):
                if n not in seen:
                    seen.add(n)
                    nxt.append(n)
                    yield ring, n
        frontier = nxt


def nearest_land(grid: HexGrid, owner: list[int], cell: int, x: float, y: float, state: int, max_rings=8):
    """Nearest Canadian land cell to (x, y), preferring `state`: the first ring with land, plus one more."""
    found_ring = None
    best = None
    for ring, c in ring_search(grid, cell, max_rings):
        if found_ring is not None and ring > found_ring + 1:
            break
        if owner[c] < 0:
            continue
        found_ring = ring if found_ring is None else found_ring
        cx, cy = grid.center(*grid.col_row(c))
        score = (owner[c] != state, math.hypot(cx - x, cy - y))
        if best is None or score < best[0]:
            best = (score, c)
    return best[1] if best else -1


def free_cell(grid: HexGrid, owner, taken: set, cell: int, x: float, y: float, state: int, max_rings=2):
    """Nearest untaken land cell within `max_rings`, preferring `state`; None if there is none."""
    best = None
    for ring, c in ring_search(grid, cell, max_rings):
        if owner[c] < 0 or c in taken:
            continue
        cx, cy = grid.center(*grid.col_row(c))
        score = (owner[c] != state, math.hypot(cx - x, cy - y))
        if best is None or score < best[0]:
            best = (score, c)
    return best[1] if best else None


PEERS = 5
RANK_KEYS = ["population", "gdp", "gdp_per_capita", "growth"] + [y["key"] for y in YIELDS]


def add_ranks(cities: list[dict]) -> None:
    """ranks: 1 = highest among all cities, null where the value is null (cities are sorted by population,
    so ties keep population order). peers: the PEERS cities closest in population (by ratio)."""
    def value(c, key):
        if key == "gdp_per_capita":
            return c["gdp"] / c["population"] if c.get("gdp") is not None and c.get("population") else None
        if key in ("population", "gdp", "growth"):
            return c.get(key)
        return c["yields"].get(key)

    for c in cities:
        c["ranks"] = {}
    for key in RANK_KEYS:
        have = [c for c in cities if value(c, key) is not None]
        have.sort(key=lambda c: -value(c, key))  # stable: ties stay in population order
        for r, c in enumerate(have, 1):
            c["ranks"][key] = r
        for c in cities:
            c["ranks"].setdefault(key, None)
    for i, c in enumerate(cities):
        lp = math.log(c["population"])
        near = sorted((abs(math.log(o["population"]) - lp), j) for j, o in enumerate(cities) if j != i)
        c["peers"] = [cities[j]["id"] for _, j in near[:PEERS]]


def core_csd(rec: dict, gaz_csd: dict, name: str) -> str:
    """The member CSD named like the CMA's first name (most populous if several), else the most populous member."""
    pops = rec.get("csd_pop") or {}
    named = [c for c in rec["csds"] if CSD_SUFFIX.sub("", (gaz_csd.get(c) or {}).get("name", "")) == name]
    pool = named or rec["csds"]
    return max(pool, key=lambda c: pops.get(c) or 0)


def core_point(places: list[dict], by_csd: dict, csd: str, name: str, pruid: str):
    """(lon, lat, how) of the core municipality from the CGN populated places, or None."""
    want = CORE_PLACE.get(name)
    if not want and csd in by_csd:
        p = max(by_csd[csd], key=lambda p: (p["name"] == name, CODE_RANK.get(p["code"], 0), p.get("pop2021") or 0))
        return p["lon"], p["lat"], "csd"
    target = want or name
    cands = [p for p in places if p["pruid"] == pruid and p["name"] == target]
    if not cands:
        return None
    p = max(cands, key=lambda p: (CODE_RANK.get(p["code"], 0), p.get("pop2021") or 0, -(p.get("scale") or 0)))
    return p["lon"], p["lat"], "name"


def pop_index(years: list[int], year: int) -> int | None:
    return years.index(year) if year in years else None


def build() -> None:
    world = load_interim("_world")
    est_payload = load_interim_payload("_gdp_est")
    est = est_payload["data"]
    cmas = load_interim("ca_cma")["cma"]
    gaz = load_interim("ca_gazetteer")
    pe_payload = load_interim_payload("ca_popest")
    pe = pe_payload["data"]
    census_payload = load_interim_payload("ca_census2021")
    census = census_payload["data"]
    cind = load_interim("ca_census_industry")
    lfs_payload = load_interim_payload("ca_lfs_cma")
    lfs = lfs_payload["data"]
    proj = MapProjection(**world["projection"])
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    abbr_of = gaz["pr_abbr"]
    state_index = {pr: i for i, pr in enumerate(world["states"])}

    years = pe["years_cma"]
    end = max(years)
    i0, i1 = pop_index(years, BASELINE_YEAR), pop_index(years, end)
    growth_years = [BASELINE_YEAR, end]

    places = gaz["places"]
    by_csd: dict[str, list] = {}
    for p in places:
        if p.get("csduid"):
            by_csd.setdefault(p["csduid"], []).append(p)
    cma_index = {u: i for i, u in enumerate(world["cmas"])}
    cells_of: dict[int, list[int]] = {}
    for cell, k in enumerate(world["cma"]):
        if k >= 0 and owner[cell] >= 0:
            cells_of.setdefault(k, []).append(cell)

    cities = []
    by_name, centroid, no_pop = [], [], []
    for uid, rec in sorted(cmas.items()):
        name = display_name(rec["name"])
        csd = core_csd(rec, gaz["csd"], name)
        pr = csd[:2]
        pt = core_point(places, by_csd, csd, name, pr)
        if pt and pt[2] == "name":
            by_name.append(name)
        if pt:
            x, y = proj(pt[0], pt[1])
            pos_src = "NRCan CGN point " + ("linked to the core CSD" if pt[2] == "csd" else "matched by name")
        else:
            pos_src = "centroid of the CMA's hexes"
            cells = cells_of.get(cma_index.get(uid, -1)) or []
            if not cells:
                raise RuntimeError(f"cannot place CMA {uid} {name}")
            pts = [grid.center(*grid.col_row(c)) for c in cells]
            x, y = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
            centroid.append(name)
        prov_pop: dict[str, int] = {}
        for c, v in (rec.get("csd_pop") or {}).items():
            prov_pop[c[:2]] = prov_pop.get(c[:2], 0) + (v or 0)
        provs = [pr] + sorted((p for p in rec["provinces"] if p != pr), key=lambda p: -prov_pop.get(p, 0))

        pop_rec = pe["cma"].get(uid) or {}
        series = pop_rec.get("pop") or []
        population = series[i1] if i1 is not None and i1 < len(series) else None
        if not population:
            population = rec["pop2021"]
            no_pop.append(name)
        geo = census["cma"].get(uid)
        jobs, employed = census_jobs((geo or {}).get("industry_occupation"))
        if employed is None:  # fall back to the CSD-level industry table
            jobs, employed = _sum_csds(cind["csds"], rec["csds"])
        ur = lfs["ur"].get(uid)
        lfs_emp = (lfs["emp"].get(uid) or {}).get("total")
        econ = economy(
            {"population": population, "jobs": jobs, "employed": employed,
             "unemployment": round(ur / 100, 4) if ur is not None else None, **census_profile(geo)},
            gdp_profile(est["cma"].get(uid), est["year"]),
        )
        kind = "CMA" if rec["type"] == "CMA" else "CA"
        cities.append(
            {
                "id": uid,
                "name": name,
                "full": f"{rec['name']} ({kind}), {', '.join(abbr_of[p] for p in provs)}",
                "states": [abbr_of[p] for p in provs],
                # Province the city is attributed to (panels, banner colour): the CMA's own province, not the
                # owner of its banner hex (Ottawa's anchor hex is shaded QC by Gatineau's CD, but Ottawa is ON).
                "state": abbr_of[provs[0]],
                "metro": kind == "CMA",
                "kind": kind,
                "capital": uid == CAPITAL,
                "x": round(x, 1),
                "y": round(y, 1),
                "lon": round(proj.inverse(x, y)[0], 5),
                "lat": round(proj.inverse(x, y)[1], 5),
                "pos_src": pos_src,
                "cell": grid.cell_at(x, y),
                **econ,
                "lfs_employed": lfs_emp,
                "lfs_year": lfs["emp_year"] if lfs_emp is not None else None,
                "growth": rate(series[i1], series[i0]) if series and i0 is not None else None,
                "growth_years": growth_years,
                "counties": sorted(rec.get("cds") or []),
                "pop_series": {str(y): v for y, v in zip(years, series)} if series else None,
                "gdp_calibrated": uid in est["calibrated_cmas"],
            }
        )
    cities.sort(key=lambda c: -c["population"])

    # Banner cells: on Canadian land, one city per cell where possible (bigger cities choose first).
    taken: set[int] = set()
    snapped, moved, shared = [], [], []
    abbr_index = {abbr_of[p]: state_index[p] for p in state_index}
    for c in cities:
        state = abbr_index.get(c["states"][0], -1)
        cell = c["cell"]
        if cell < 0 or owner[cell] < 0:
            cell = nearest_land(grid, owner, max(cell, 0), c["x"], c["y"], state)
            snapped.append(c["name"])
        if cell in taken:
            alt = free_cell(grid, owner, taken, cell, c["x"], c["y"], state)
            if alt is None:
                shared.append(c["name"])
            else:
                cell = alt
                moved.append(c["name"])
        taken.add(cell)
        c["cell"] = cell

    own_only = []
    for c in cities:
        cells = set(cells_of.get(cma_index.get(c["id"], -1)) or [])
        if not cells:
            own_only.append(c["name"])
        c["footprint"] = sorted(cells | {c["cell"]})
    add_ranks(cities)

    print(f"    {len(cities)} cities ({sum(c['metro'] for c in cities)} CMAs); "
          f"population {sum(c['population'] for c in cities):,} ({end}); GDP {sum(c['gdp'] or 0 for c in cities) / 1e12:.3f} T CAD")
    for label, items in (
        ("placed by CGN name match (no CSD-linked point)", by_name),
        ("placed at the centroid of their world.json cma cells", centroid),
        ("without a population estimate (census 2021 used)", no_pop),
        ("snapped off water/foreign cells", snapped),
        ("moved to a free neighbouring cell", moved),
        ("still sharing a cell", shared),
        ("with a one-hex footprint (no world.json cma cell)", own_only),
    ):
        if items:
            print(f"    {len(items)} {label}: {', '.join(items[:8])}{' …' if len(items) > 8 else ''}")

    nat_jobs, nat_emp = sector_jobs(cind["nation"])
    canada = pe["canada"]
    ur = lfs["ur_pr"].get("01")
    nation = economy(
        {"population": canada["pop"][pe["years_pr"].index(end)] if "years_pr" in pe else None,
         "jobs": nat_jobs, "employed": nat_emp, "unemployment": round(ur / 100, 4) if ur is not None else None,
         **census_profile(census["canada"])},
        gdp_profile(est["nation"], est["year"]),
    )
    nation["growth"] = rate(canada["pop"][pe["years_pr"].index(end)], canada["pop"][pe["years_pr"].index(BASELINE_YEAR)])
    nation["growth_years"] = growth_years
    write_web("cities.json", cities)
    write_web(
        "nation.json",
        {
            "vintage": f"Census of Population 2021; population estimates July 1 {end}",
            "year": end,
            "gdp_vintage": f"ESTIMATE: GDP at basic prices {est['year']}, CAD (StatCan 36-10-0402 carried to "
                           f"{est['year']}; sub-provincial values estimated)",
            "currency": "CAD",
            "gdp_note": est["almanac"],
            "nation": nation,
            "yields": YIELDS,
            "industries": {k: label for k, (_, label) in INDUSTRY_LINES.items()},
            "gdp_industries": GDP_INDUSTRIES,
        },
    )


def _sum_csds(csds: dict, members: list[str]) -> tuple[dict, int | None]:
    from .yields import SECTORS

    have = [csds[c] for c in members if c in csds]
    if not have:
        return {key: None for _, (key, _) in SECTORS.items()}, None
    jobs = {key: sum(r.get(code) or 0 for r in have) for code, (key, _) in SECTORS.items()}
    return jobs, sum(r.get("total") or 0 for r in have)
