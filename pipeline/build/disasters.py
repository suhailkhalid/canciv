"""disasters.json – Canadian hazards (lazy-loaded by the Disasters advisor and the City View).

* cdd: Canadian Disaster Database natural events since 2000, per census division (event point) and per
  province/territory (every province the event lists), with the last 12 months of recorded events.
* billion: CDD events whose total cost is at least $1 billion (nominal CAD, not CPI-adjusted; the CDD is incomplete).
* wildfire: National Fire Database area burned by year and province/agency, the largest fires, and an optional 0.5°
  burned-area grid (1990 on) for a map layer.

Also `cd_counts()`, the per-CD count the `disasters` lens and counties.json use (same rule as lenses.disasters_by_cd:
Natural-group CDD events since 2000 whose point falls in the CD).
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from ..core.geo import Shape, ShapeIndex
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "ca_boundaries", "ca_disasters"]
PRODUCES = ["disasters.json"]

SINCE = 2000
BILLION = 1_000_000_000
TYPES = [
    {"id": "flood", "name": "Floods, storm surges & landslides", "cdd_types": ["FL", "SS", "LS"]},
    {"id": "wildfire", "name": "Wildfires", "cdd_types": ["WF"]},
    {"id": "storm", "name": "Storms, thunderstorms & tornadoes", "cdd_types": ["ST", "TO", "SO"]},
    {"id": "hurricane", "name": "Hurricanes & tropical storms", "cdd_types": ["HU"]},
    {"id": "winter", "name": "Winter storms, cold & avalanches", "cdd_types": ["SW", "CE", "AV"]},
    {"id": "drought_heat", "name": "Drought & heat", "cdd_types": ["DR", "HE"]},
    {"id": "other", "name": "Other (earthquakes, epidemics, geomagnetic storms, …)", "cdd_types": []},
]
TYPE_IDS = [t["id"] for t in TYPES]
_TYPE_OF = {c: t["id"] for t in TYPES for c in t["cdd_types"]}
RECENT_N = 25
CDD_RULE = (f"Natural-group events in the Canadian Disaster Database (Public Safety Canada) starting in {SINCE} or "
            "later. A census division counts an event when the event's single CDD point falls inside it; a province "
            "counts every event that lists it. The CDD records events that meet its significance criteria (10+ "
            "deaths, 100+ affected or evacuated, a call for national or international help, or historical "
            "significance), so counts reflect what was recorded, not every hazard. Recent years are incomplete.")
BILLION_RULE = ("CDD events whose recorded total cost (federal DFAA payments, insurance and other reported costs) is "
                "at least $1 billion in nominal Canadian dollars, not adjusted for inflation. Only about 40% of CDD "
                "events have any cost, and recent large events (2023 wildfires, 2024 Jasper fire and Calgary hail) "
                "are missing or uncosted, so this list is incomplete. Multi-province events are listed under every "
                "province they touch: never add provinces together.")
FIRE_RULE = ("Area burned (final reported size, hectares) and number of fires in the Canadian National Fire "
             "Database (CWFIS, Natural Resources Canada), by year of the fire and the reporting agency (provinces and "
             "territories, plus Parks Canada 'PC' as its own agency). Reporting thresholds vary by agency and decade; "
             "years before about 1970 are under-counted.")


def cdd_type(code: str) -> str:
    return _TYPE_OF.get(code, "other")


def _natural(events):
    return [e for e in events if e.get("group") == "Natural" and (e.get("year") or 0) >= SINCE]


def cd_counts(cdd: dict, counties: list[str], bounds: dict) -> tuple[dict[str, dict], int]:
    """CDUID → {"total", <type>: n, "last_date"} for every CD on the map, and the number of events not placed."""
    keep = set(counties)
    ids, shapes = [], []
    for cd in bounds["cds"]:
        if cd["cduid"] in keep:
            ids.append(cd["cduid"])
            shapes.append(Shape([[tuple(p) for p in r] for r in cd["rings"]]))
    index = ShapeIndex(shapes, 1.0)
    out = {g: {"total": 0, **{t: 0 for t in TYPE_IDS}, "last_date": None} for g in counties}
    miss = 0
    for e in _natural(cdd["events"]):
        k = index.locate(e["lon"], e["lat"]) if e.get("lon") is not None and e.get("lat") is not None else -1
        if k < 0:
            miss += 1
            continue
        rec = out[ids[k]]
        rec["total"] += 1
        rec[cdd_type(e["type"])] += 1
        if e.get("start") and (rec["last_date"] is None or e["start"] > rec["last_date"]):
            rec["last_date"] = e["start"]
    return out, miss


def _event(e: dict, abbr: dict) -> dict:
    return {"id": e["id"], "type": cdd_type(e["type"]), "cdd_type": e["type_desc"], "place": e["place"],
            "start": e["start"], "end": e["end"], "provinces": [abbr.get(p, p) for p in e.get("provinces") or []],
            "lon": e.get("lon"), "lat": e.get("lat"), "dead": e.get("dead"), "evacuated": e.get("evacuated"),
            "total_cost_cad": e.get("total_cost_cad"), "fed_dfaa_cad": e.get("fed_dfaa_cad"),
            "insurance_cad": e.get("insurance_cad")}


def build() -> None:
    world = load_interim("_world")
    bounds = load_interim("ca_boundaries")
    payload = load_interim_payload("ca_disasters")
    cdd, nfdb = payload["data"]["cdd"], payload["data"]["nfdb"]
    abbr = {p["pruid"]: p["abbr"] for p in bounds["provinces"]}
    counties = world["counties"]

    per, miss = cd_counts(cdd, counties, bounds)
    cols = ["geoid", "total", *TYPE_IDS, "last_date"]
    rows = [[g, *(per[g][c] for c in cols[1:])] for g in counties]

    nat = _natural(cdd["events"])
    states: dict[str, dict] = {}
    for e in nat:
        for p in sorted(set(e.get("provinces") or [])):
            s = states.setdefault(abbr.get(p, p), {"total": 0, "by_type": {t: 0 for t in TYPE_IDS}})
            s["total"] += 1
            s["by_type"][cdd_type(e["type"])] += 1
    dated = [e for e in nat if e.get("start")]
    last = max(e["start"] for e in dated)
    recent = [_event(e, abbr) for e in sorted(dated, key=lambda e: (e["start"], e["id"]), reverse=True)[:RECENT_N]]
    by_year = Counter(e["year"] for e in nat)
    national = {"events": len(nat), "by_type": dict(Counter(cdd_type(e["type"]) for e in nat)),
                "by_year": [{"year": y, "events": by_year.get(y, 0)} for y in range(SINCE, max(by_year) + 1)],
                "deaths": sum(e.get("dead") or 0 for e in nat)}

    # billion-dollar events (all years, any group, nominal)
    by_id = {e["id"]: e for e in cdd["events"]}
    big = [by_id[i] for i in cdd["billion_dollar"] if i in by_id and (by_id[i].get("total_cost_cad") or 0) >= BILLION]
    big.sort(key=lambda e: -e["total_cost_cad"])
    b_states: dict[str, dict] = {}
    for e in big:
        for p in sorted(set(e.get("provinces") or [])):
            s = b_states.setdefault(abbr.get(p, p), {"count": 0, "cost_cad": 0, "events": []})
            s["count"] += 1
            s["cost_cad"] += e["total_cost_cad"]
            s["events"].append(e["id"])
    years_costed = [e["year"] for e in cdd["events"] if e.get("total_cost_cad")]

    # wildfire (NFDB)
    y0, y1 = nfdb["years"]
    fire_years = []
    fire_prov: dict[str, dict] = {}
    for y in range(y0, y1 + 1):
        recs = nfdb["by_year"].get(str(y), {})
        bp = {abbr.get(k, k): {"fires": v["fires"], "area_ha": v["area_ha"]} for k, v in sorted(recs.items())}
        # A year with no NFDB records at all is outside the database's coverage: null, not 0.
        fire_years.append({"year": y, "fires": sum(v["fires"] for v in bp.values()) if bp else None,
                           "area_ha": sum(v["area_ha"] for v in bp.values()) if bp else None, "by_province": bp})
        for k, v in bp.items():
            fp = fire_prov.setdefault(k, {"fires": 0, "area_ha": 0, "fires_since_1990": 0, "area_ha_since_1990": 0})
            fp["fires"] += v["fires"]
            fp["area_ha"] += v["area_ha"]
            if y >= 1990:
                fp["fires_since_1990"] += v["fires"]
                fp["area_ha_since_1990"] += v["area_ha"]
    # first year from which every later year has records (1930 has one stray record, then a gap to 1946)
    cov = next(fy["year"] for i, fy in enumerate(fire_years) if all(f["fires"] is not None for f in fire_years[i:]))
    biggest = sorted(nfdb["fires_over_100k_ha"], key=lambda f: -f["area_ha"])[:50]
    grid = [[float(k.split(",")[0]), float(k.split(",")[1]), v] for k, v in sorted(nfdb["grid_area_ha"].items()) if v > 0]
    since = nfdb["grid_since"]
    grid_years = y1 - since + 1

    write_web("disasters.json", {
        "version": 1,
        "country": "CA",
        "vintage": {"cdd": payload.get("vintage"), "nfdb": payload.get("vintage")},
        "sources": ["ca_disasters"],
        "cdd": {
            "window": [f"{SINCE}-01-01", last], "as_of": last, "rule": CDD_RULE,
            "types": TYPES,
            "counties": {"columns": cols, "rows": rows, "unplaced_events": miss},
            "states": dict(sorted(states.items())),
            "national": national,
            "recent_n": RECENT_N, "recent": recent,
        },
        "billion": {
            "threshold_cad": BILLION, "unit": "CAD, nominal (not CPI-adjusted)", "rule": BILLION_RULE,
            "years": [min(years_costed), max(years_costed)], "complete": False,
            "label": f"Canadian Disaster Database events with recorded cost ≥ $1B (database ends {last[:4]}; recent "
                     "events like the 2023 wildfires and the 2024 Jasper fire and Calgary hail are not included)",
            "events": [_event(e, abbr) for e in big],
            "states": dict(sorted(b_states.items())),
            "national": {"events": len(big), "cost_cad": sum(e["total_cost_cad"] for e in big)},
        },
        "wildfire": {
            "rule": FIRE_RULE, "years": [y0, y1], "unit": "hectares", "fires": nfdb["fires"],
            "coverage_start": cov,
            "coverage_note": f"NFDB holds no records for most years before {cov} (years with no records are null, "
                             "not zero); agencies joined the database at different times (most provinces by the "
                             "late 1950s-1970s), so early decades are under-counted.",
            "causes": {"human": nfdb["causes"].get("H", 0), "natural": nfdb["causes"].get("N", 0),
                       "unknown": nfdb["causes"].get("U", 0)},
            "by_year": fire_years,
            "provinces": dict(sorted(fire_prov.items())),
            "largest": biggest,
            "grid": {"deg": nfdb["grid_deg"], "since": since, "until": y1,
                     "note": f"Total area burned {since}–{y1} by 0.5° cell (cell centre lon, lat, hectares), from "
                             "NFDB fire points: each fire's full size is put in the cell of its ignition point, so "
                             "this is an approximation of where land burned. Divide by "
                             f"{grid_years} for an annual average.",
                     "columns": ["lon", "lat", "area_ha"], "cells": grid},
        },
    })
    hit = sum(1 for r in rows if r[1])
    print(f"    CDD: {len(nat)} natural events since {SINCE}; {hit}/{len(rows)} CDs hit ({miss} unplaced); "
          f"billion-dollar: {len(big)}; NFDB {y0}-{y1}: {nfdb['fires']} fires, {len(grid)} grid cells")


# ---------------------------------------------------------------- check


def check(web_dir) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    path = web_dir / "disasters.json"
    if not path.exists():
        return [("NOTE", "disasters.json not built (optional; run: uv run python -m pipeline build disasters --deps)")]
    out = []
    fail = lambda m: out.append(("FAIL", f"disasters.json: {m}"))
    doc = json.loads(path.read_text())
    for k in ("version", "vintage", "sources", "cdd", "billion", "wildfire"):
        if k not in doc:
            fail(f"missing key {k!r}")
    if any(lv == "FAIL" for lv, _ in out):
        return out
    cdd, bil, fire = doc["cdd"], doc["billion"], doc["wildfire"]
    try:
        world = json.loads((web_dir / "world.json").read_text())
        geoids = [c.get("geoid") if isinstance(c, dict) else c for c in world.get("counties") or []] or None
    except (OSError, ValueError):
        geoids = None
    cols = cdd.get("counties", {}).get("columns")
    rows = cdd.get("counties", {}).get("rows")
    type_ids = [t.get("id") for t in cdd.get("types", [])]
    if cols != ["geoid", "total", *type_ids, "last_date"]:
        fail(f"cdd.counties.columns {cols} do not match the types")
    elif not isinstance(rows, list):
        fail("cdd.counties.rows missing")
    else:
        if isinstance(geoids, list) and [r[0] for r in rows] != geoids:
            fail("cdd.counties rows are not in world.json counties order")
        bad = [r[0] for r in rows if len(r) != len(cols) or not all(isinstance(v, int) and v >= 0 for v in r[1:-1])
               or sum(r[2:-1]) != r[1] or (r[-1] is not None and not isinstance(r[-1], str))]
        if bad:
            fail(f"{len(bad)} CD rows malformed or with types not summing to total (e.g. {bad[:3]})")
        else:
            hit = sum(1 for r in rows if r[1])
            out.append(("PASS", f"cdd: {len(rows)} census divisions, {hit} with at least one event, window "
                                f"{cdd.get('window')}, {len(cdd.get('recent', []))} recent events"))
    for st, v in (cdd.get("states") or {}).items():
        if sum(v.get("by_type", {}).values()) != v.get("total"):
            fail(f"cdd.states.{st}: by_type does not sum to total")
            break
    recent = cdd.get("recent", [])
    if [r.get("start") for r in recent] != sorted((r.get("start") for r in recent), reverse=True):
        fail("cdd.recent is not newest first")
    ev = bil.get("events") or []
    if any((e.get("total_cost_cad") or 0) < bil.get("threshold_cad", 1e9) for e in ev) or \
            len(ev) != (bil.get("national") or {}).get("events"):
        fail("billion.events below threshold or count mismatch")
    else:
        out.append(("PASS", f"billion: {len(ev)} CDD events ≥ $1B nominal, "
                            f"${bil['national']['cost_cad'] / 1e9:.1f}B total"))
    by_year = fire.get("by_year") or []
    if not by_year or any(abs(sum(p["area_ha"] for p in y["by_province"].values()) - (y["area_ha"] or 0)) > 1
                          for y in by_year) or any(y["area_ha"] is None and y["by_province"] for y in by_year):
        fail("wildfire.by_year missing or provinces do not sum to the year")
    else:
        top = max(by_year, key=lambda y: y["area_ha"] or 0)
        out.append(("PASS", f"wildfire: {fire.get('years')}, record {top['year']} "
                            f"({top['area_ha'] / 1e6:.1f} M ha), {len((fire.get('grid') or {}).get('cells') or [])} grid cells"))
    size = path.stat().st_size
    out.append(("PASS" if size < 600_000 else "NOTE", f"disasters.json is {size / 1e3:.0f} kB (lazy-loaded)"))
    return out
