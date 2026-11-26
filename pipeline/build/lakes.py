"""lakes.json – Great Lakes & Hudson Bay (lazy-loaded by the Lakes & Bays advisor, lake tooltips and the AOC layer).

* levels: lake-wide monthly mean levels 1918→latest (NOAA GLERL dashboard, coordinated USACE + CHS), the long-term
  monthly mean and monthly record high/low per calendar month, and the period-of-record extremes; the latest month is
  the current month and provisional. Each lake lists the map hexes it covers (`cells`).
* ice: annual maximum ice cover (% of lake area), winters 1973→latest (GLERL GLICD).
* hab: Lake Erie cyanobacteria bloom severity index 2000→ (NOAA NCCOS re-curated series).
* aoc: the 17 Canadian/binational Areas of Concern (ECCC CESI), status and beneficial-use impairments, at label points
  (not boundaries) projected to map km.
* rivers: monthly mean discharge of rivers flowing to Hudson and James Bay (WSC HYDAT), annual means of complete
  years, a mean monthly hydrograph, and flags for regulated rivers and discontinued gauges.
* seaway: St. Lawrence Seaway cargo by section (Transport Canada TDIH table M14), million tonnes.

Every number is copied from the interims; missing values stay null. Derived numbers (anomalies, hydrographs) are
computed here and say so.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["world.json", "natural_earth", "ca_water_levels", "ca_water_ice", "ca_water_aoc", "ca_water_hab",
            "ca_water_hudson_rivers", "ca_water_seaway"]
PRODUCES = ["lakes.json"]
SOURCES = ["ca_water_levels", "ca_water_ice", "ca_water_aoc", "ca_water_hab", "ca_water_hudson_rivers",
           "ca_water_seaway"]

# level-file key → (Natural Earth lake names, GLICD ice keys, a point inside the lake for small lakes)
LAKES = {
    "superior": (["Lake Superior"], ["sup"], (-87.5, 47.7)),
    "miHuron": (["Lake Michigan", "Lake Huron"], ["mic", "hur"], (-82.4, 44.8)),
    "clair": (["Lake Saint Clair"], [], (-82.68, 42.45)),
    "erie": (["Lake Erie"], ["eri"], (-81.2, 42.2)),
    "ontario": (["Lake Ontario"], ["ont"], (-77.9, 43.6)),
}
LAKE_WATER = 3
# Regulation notes for the Hudson/James Bay gauges (shown beside the charts).
REGULATED = {
    "05UF007": "Regulated: Lake Winnipeg regulation (1976) and the Churchill River Diversion (1976–77) feed the Nelson; "
               "this gauge sits at Long Spruce generating station.",
    "06FD001": "Regulated: most of the Churchill's flow has been diverted into the Nelson since 1976–77 "
               "(Churchill River Diversion); flows before and after are not comparable.",
    "03DF001": "Gauge record ends 1978-09, before the La Grande complex (LG-2 filling from 1978) regulated the river; "
               "today's flows are regulated and much larger in winter.",
}
MONTH_LABEL = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _months_between(a: str, b: str) -> list[str]:
    y, m = map(int, a.split("-"))
    y1, m1 = map(int, b.split("-"))
    out = []
    while (y, m) <= (y1, m1):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def lake_cells(world: dict, ne: dict) -> dict[str, list[int]]:
    """Map hexes per level lake: lake/water hexes whose centre lies in the Natural Earth outline; a lake too small to
    own a water hex (Lake St. Clair) gets the single hex that holds its centre point."""
    g = world["grid"]
    grid = HexGrid(g["radius"], g["cols"], g["rows"])
    p = world["projection"]
    proj = MapProjection(p["min_x"], p["max_y"], p["margin"])
    water = world["water"]
    by_name = {l["name"]: l for l in ne["lakes"]}
    out = {}
    for key, (names, _, pt) in LAKES.items():
        shapes = [Shape([[proj(lon, lat) for lon, lat in r] for r in by_name[n]["rings"]]) for n in names if n in by_name]
        idx = ShapeIndex(shapes) if shapes else None
        cells = []
        if idx:
            for i in range(grid.size):
                if not water[i]:
                    continue
                x, y = grid.center(*grid.col_row(i))
                if idx.locate(x, y) >= 0:
                    cells.append(i)
        if not cells:
            cells = [grid.cell_at(*proj(*pt))]
        out[key] = cells
    # a hex can only belong to one lake (St. Clair's fallback hex never overrides a big lake's water hex)
    seen = {}
    for key in ("superior", "miHuron", "erie", "ontario", "clair"):
        out[key] = [c for c in out[key] if seen.setdefault(c, key) == key]
    return out


def _levels(lv: dict, ice: dict, cells: dict) -> dict:
    lakes = []
    for key, (_, ice_keys, _) in LAKES.items():
        L = lv["lakes"][key]
        months = sorted(L["months"])
        span = _months_between(months[0], months[-1])
        series = [L["months"].get(m) for m in span]
        lt = L["latest"]
        mi = int(lt["month"][5:]) - 1
        lakes.append({
            "key": key, "name": L["name"], "cells": cells[key],
            "start": span[0], "end": span[-1], "monthly": series,
            "annual": {y: v for y, v in sorted(L["annual"].items())},
            "lt_monthly_mean": L["lt_monthly_mean"], "record_high": L["record_high"], "record_low": L["record_low"],
            "chart_datum": L["chart_datum"],
            "derived": L["derived"],
            "latest": {
                "month": lt["month"], "level": lt["level"], "provisional": True,
                "lt_mean": L["lt_monthly_mean"][mi], "vs_lt_mean_m": lt["vs_lt_mean_m"],
                "month_record_high": L["record_high"][mi], "month_record_low": L["record_low"][mi],
            },
            "ice_keys": ice_keys,
        })
    return {"unit": lv["unit"], "datum": lv["datum"], "lakes": lakes}


def _ice(ice: dict) -> dict:
    years = sorted({int(y) for l in ice["lakes"].values() for y in l["series"]})
    years = list(range(years[0], years[-1] + 1))
    out = {"unit": ice["unit"], "years": years, "lakes": {}}
    for k, l in ice["lakes"].items():
        s = l["series"]
        out["lakes"][k] = {
            "name": l["name"], "mean": l["mean"], "max": l["max"], "min": l["min"],
            "pct": [s.get(str(y), {}).get("pct") for y in years],
            "date": [s.get(str(y), {}).get("date") for y in years],
        }
    return out


def _aoc(aoc: dict, world: dict) -> dict:
    g = world["grid"]
    grid = HexGrid(g["radius"], g["cols"], g["rows"])
    p = world["projection"]
    proj = MapProjection(p["min_x"], p["max_y"], p["margin"])
    items = []
    for a in aoc["aocs"]:
        x, y = proj(a["lon"], a["lat"]) if a.get("lat") is not None else (None, None)
        items.append({**{k: a[k] for k in ("id", "name", "lake", "binational", "status", "status_key", "assessed",
                                            "lat", "lon", "anchor", "buis", "n_impaired", "n_restored")},
                      "n_buis": len(a["buis"]),
                      "x": round(x, 2) if x is not None else None, "y": round(y, 2) if y is not None else None,
                      "cell": grid.cell_at(x, y) if x is not None else None})
    return {"items": items, "totals": aoc["totals"],
            "note": "Label points (a named bay, river or community from the CGNDB), not AOC boundaries."}


def _rivers(rv: dict) -> dict:
    out = []
    for sid, s in rv["stations"].items():
        clim = []
        for m in range(1, 13):
            vals = [v for k, v in s["monthly"].items() if int(k[5:]) == m and v is not None]
            clim.append(round(sum(vals) / len(vals), 1) if vals else None)
        out.append({
            "id": sid, "river": s["river"], "name": s["name"], "prov": s["prov"], "lat": s["lat"], "lon": s["lon"],
            "drainage_km2": s["drainage_km2"], "status": s["status"], "first": s["first"], "last": s["last"],
            "mean_annual": s["mean_annual"], "annual": dict(sorted(s["annual"].items())),
            "monthly_mean": clim, "regulated": sid in ("05UF007", "06FD001"), "note": REGULATED.get(sid),
        })
    out.sort(key=lambda r: -(r["mean_annual"] or 0))
    return {"unit": rv["unit"], "stations": out,
            "rule": "Annual = mean of the 12 monthly means, complete years only (WSC's own day-weighted annual differs "
                    "by ≲0.2%). The hydrograph is the mean of each calendar month over the gauge's record (computed "
                    "by canciv). Gaps stay empty."}


def build() -> None:
    world = json.loads((WEB_DATA / "world.json").read_text())
    ne = load_interim("natural_earth")
    vint = {s: load_interim_payload(s).get("vintage") for s in SOURCES}
    lv, ice = load_interim("ca_water_levels"), load_interim("ca_water_ice")
    cells = lake_cells(world, ne)
    hab = load_interim("ca_water_hab")
    sw = load_interim("ca_water_seaway")
    doc = {
        "version": 1,
        "vintage": vint,
        "sources": SOURCES,
        "levels": _levels(lv, ice, cells),
        "ice": _ice(ice),
        "hab": {"years": [{"year": int(y), **v} for y, v in sorted(hab["years"].items())],
                "worst": hab["worst"], "latest": hab["latest"],
                "note": "NOAA NCCOS re-curated series (some years differ from the bulletins first announced); "
                        "severity floored at 0.3, 2011 = 10 by construction; mostly the western basin."},
        "aoc": _aoc(load_interim("ca_water_aoc"), world),
        "rivers": _rivers(load_interim("ca_water_hudson_rivers")),
        "seaway": {"unit": sw["unit"], "years": [{"year": int(y), **v} for y, v in sorted(sw["years"].items())],
                   "sections": {"mlo": "Montreal–Lake Ontario", "welland": "Welland Canal"}},
    }
    write_web("lakes.json", doc)
    print("    lakes: " + ", ".join(f"{l['name']} {len(l['cells'])} hexes" for l in doc["levels"]["lakes"]))


# ---------------------------------------------------------------- check


def check(web_dir) -> list[tuple[str, str]]:
    path = Path(web_dir) / "lakes.json"
    if not path.exists():
        return [("NOTE", "lakes.json not built (optional; run: uv run python -m pipeline build lakes --deps)")]
    out = []
    fail = lambda m: out.append(("FAIL", f"lakes.json: {m}"))
    doc = json.loads(path.read_text())
    for k in ("version", "vintage", "sources", "levels", "ice", "hab", "aoc", "rivers", "seaway"):
        if k not in doc:
            fail(f"missing key {k!r}")
    if out:
        return out
    lakes = doc["levels"]["lakes"]
    if [l["key"] for l in lakes] != list(LAKES):
        fail("levels.lakes keys/order")
    used = set()
    for l in lakes:
        n = len(_months_between(l["start"], l["end"]))
        if len(l["monthly"]) != n or not l["cells"] or used & set(l["cells"]):
            fail(f"{l['key']}: monthly length / cells")
        used |= set(l["cells"])
        lt = l["latest"]
        if lt["level"] is None or abs(lt["level"] - lt["lt_mean"] - lt["vs_lt_mean_m"]) > 0.011:
            fail(f"{l['key']}: latest anomaly does not match level − long-term mean")
        if any(len(l[k]) != 12 for k in ("lt_monthly_mean", "record_high", "record_low")):
            fail(f"{l['key']}: monthly normals not 12 long")
    ice = doc["ice"]
    if any(len(v["pct"]) != len(ice["years"]) for v in ice["lakes"].values()):
        fail("ice series length")
    aoc = doc["aoc"]
    t = aoc["totals"]
    if len(aoc["items"]) != t["aocs"] or sum(a["n_buis"] for a in aoc["items"]) != t["buis"] \
            or sum(a["n_restored"] for a in aoc["items"]) != t["restored"]:
        fail("aoc totals do not match items")
    if any(a["status_key"] not in ("listed", "in_recovery", "restored") for a in aoc["items"]):
        fail("aoc status_key")
    if not any(fl == "FAIL" for fl, _ in out):
        out.append(("PASS", f"lakes: {len(lakes)} level series to {lakes[0]['end']} (provisional), "
                            f"{sum(len(l['cells']) for l in lakes)} lake hexes, ice {ice['years'][0]}–{ice['years'][-1]}, "
                            f"{len(aoc['items'])} AOCs, {len(doc['rivers']['stations'])} river gauges, "
                            f"HAB {len(doc['hab']['years'])} yrs, Seaway {len(doc['seaway']['years'])} yrs"))
    size = path.stat().st_size
    out.append(("PASS" if size < 400_000 else "NOTE", f"lakes.json is {size / 1e3:.0f} kB (lazy-loaded)"))
    return out
