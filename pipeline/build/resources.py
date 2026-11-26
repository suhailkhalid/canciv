"""Tile resources (Canada): power plants, mines, oil sands and oil & gas plays, placed on the hex map.

Like strategic resources on a Civ tile, but only meaningful sites: each type has a size threshold (stated in its
description). Sources:

* Power plants: NRCan NACEI (August 2017 vintage; all plants >= 100 MW + renewables >= 1 MW). Wind, solar and tidal
  are summed per hex. NACEI has no generator counts or in-service years. Each province/territory with no plant above
  the thresholds still gets its largest plant, so every province with NACEI capacity shows some energy.
* Mines: NRCan Map 900A (75th ed., 2025): principal producing metal, non-metal and coal mines and oil sands mines.
  No tonnage or employment is published, so every listed mine is shown and the value is the number of mines in a hex.
* Oil sands areas (Government of Alberta polygons) and six major plays whose outlines were hand-drawn for this project
  (APPROXIMATE, about ±50 km), thinned to a regular lattice of hexes.

Each item is tagged with its province abbreviation (`state`) and, if any, the cities.json CMA/CA id whose
footprint holds its hex (`cbsa`). `summary` totals the mapped sites per type, nationally and per province;
`provinces` adds every province's full NACEI capacity by fuel next to Statistics Canada's installed-capacity totals.
`types` is listed in rank order (rarest/most significant first).
"""

from __future__ import annotations

import json
import re
from collections import defaultdict

from ..core.geo import MapProjection, Shape
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web

REQUIRES = ["_world", "ca_power_plants", "ca_mines", "ca_oil_gas_plays", "ca_gazetteer", "cities.json"]
PRODUCES = ["resources.json"]

# --- thresholds (MW = NACEI nameplate capacity) ----------------------------------
PLANT_MIN = {"hydro": 250, "coal": 300, "gas": 500, "oil": 300}  # single plants, by fuel (nuclear: all)
CLUSTER_MIN = {"wind": 150, "solar": 50, "tidal": 1}  # summed per hex
LATTICE = 2  # oil sands / plays: keep hexes whose axial q and r are both multiples of this (1 in 4)

ENERGY_SRC = "ca_power_plants"
VINTAGE = ("NACEI data are frozen at August 2017: newer wind and solar farms (notably in Alberta and Saskatchewan) "
           "are missing and coal units retired since (Alberta ended coal power in 2024) are still shown as coal.")
THINNED = ("thinned to about one hex in four on a regular lattice where no two icons touch; an area too small to "
           "hold a lattice hex gets one icon near its centre.")
ONE_ICON = ("A plant that qualifies under several fuels is shown once, as its largest qualifying fuel; "
            "the tooltip lists its other fuels.")
FLOOR = ("A province or territory with no plant above any threshold still shows its largest NACEI plant, so its "
         "energy is not blank.")
CLUSTER = "Plants are summed per hex, counting this technology's capacity in every plant."
MINE_RULE = ("Every principal producing mine on NRCan Map 900A (75th edition, 2025) whose first-listed commodity is "
             "this one; mines of the same type in one hex are combined and the value is the number of mines. Map 900A "
             "publishes no tonnage or employment, so mines are not ranked by size.")


def _t(id, name, category, emoji, color, unit, description, source):
    return {"id": id, "name": name, "category": category, "emoji": emoji, "icon": f"r-{id}", "color": color,
            "unit": unit, "description": description, "source": source}


def _mine(id, name, emoji, color, what):
    return _t(id, name, "mineral", emoji, color, "mines", f"{what} {MINE_RULE}", "ca_mines")


TYPES = [
    _t("nuclear", "Nuclear plant", "energy", "☢️", "#e8d44d", "MW",
       f"Every nuclear generating station in NACEI (August 2017). Value is the station's capacity. {VINTAGE}",
       ENERGY_SRC),
    _t("hydro", "Hydroelectric dam", "energy", "💧", "#3fa7d6", "MW",
       f"Hydro stations (pumped storage included) of at least {PLANT_MIN['hydro']:,} MW (NACEI, August 2017). "
       f"Value is the whole station's capacity. {FLOOR}", ENERGY_SRC),
    _t("oil_sands", "Oil sands", "energy", "🛢️", "#3a2f2a", "km² area",
       "Hexes inside Alberta's three official Oil Sands Areas (Athabasca, Cold Lake, Peace River; Government of "
       f"Alberta boundaries), {THINNED} Value is the whole area's size; areas are not production.",
       "ca_oil_gas_plays"),
    _t("oil_sands_mine", "Oil sands mine", "energy", "🏗️", "#6b4f2a", "mines",
       "Open-pit oil sands mines north of Fort McMurray (NRCan Map 900A, 2025); in-situ projects are not mapped as "
       "points. Mines in one hex are combined; value is the number of mines.", "ca_mines"),
    _mine("uranium", "Uranium mine/mill", "⚛️", "#6fcf3f", "Uranium mines and mills (Athabasca Basin, SK)."),
    _mine("potash", "Potash mine", "🧂", "#d96f8a", "Potash mines (potassium chloride and sulphate)."),
    _mine("diamonds", "Diamond mine", "💎", "#bfe8f5", "Diamond mines."),
    _t("coal_mine", "Coal mine", "mineral", "⛏️", "#4a4038", "mines",
       f"Producing coal mines, metallurgical and thermal. {MINE_RULE}", "ca_mines"),
    _mine("gold", "Gold mine", "🥇", "#d4af37", "Gold mines."),
    _mine("nickel", "Nickel mine", "🪙", "#8fa39a", "Nickel (and nickel-copper-cobalt) mines."),
    _mine("copper", "Copper mine", "🥉", "#b87333", "Copper mines."),
    _mine("iron", "Iron mine", "⛓️", "#8a4b2a", "Iron-ore mines."),
    _mine("lead_zinc", "Zinc mine", "🪨", "#7d8a99", "Zinc and lead mines."),
    _mine("silver", "Silver mine", "🥈", "#b8c0c8", "Silver mines."),
    _mine("platinum", "Platinum-group mine", "💍", "#9fb4c7", "Platinum and palladium mines."),
    _mine("lithium", "Lithium mine", "🧪", "#c7e3f0", "Lithium (and cesium) mines."),
    _mine("rare_metal", "Specialty metal mine", "🧲", "#b05fc7", "Niobium, titanium and other specialty metal mines."),
    _mine("industrial", "Industrial mineral mine", "🏔️", "#c9b99a",
          "Non-metal mines: limestone, salt, gypsum, graphite and other industrial minerals."),
    _t("coal_plant", "Coal power plant", "energy", "🏭", "#5a5a5a", "MW",
       f"Plants with at least {PLANT_MIN['coal']:,} MW of coal capacity (NACEI, August 2017). Value is the whole "
       f"plant's capacity. {ONE_ICON} {VINTAGE}", ENERGY_SRC),
    _t("gas_plant", "Gas power plant", "energy", "⚡", "#f08a24", "MW",
       f"Plants with at least {PLANT_MIN['gas']:,} MW of natural-gas capacity (NACEI, August 2017). Value is the "
       f"whole plant's capacity. {ONE_ICON}", ENERGY_SRC),
    _t("oil_plant", "Oil-fired power plant", "energy", "🛢️", "#7a5c3a", "MW",
       f"Plants with at least {PLANT_MIN['oil']:,} MW of oil-fired capacity (NACEI, August 2017). {ONE_ICON}",
       ENERGY_SRC),
    _t("tidal", "Tidal power", "energy", "🌊", "#2f7fb8", "MW",
       f"Tidal generating stations (NACEI, August 2017). {CLUSTER}", ENERGY_SRC),
    _t("wind", "Wind farms", "energy", "🌬️", "#9fd8cb", "MW",
       f"Wind capacity, shown where a hex totals at least {CLUSTER_MIN['wind']} MW (NACEI, August 2017). {CLUSTER} "
       f"{FLOOR} {VINTAGE}", ENERGY_SRC),
    _t("solar", "Solar farms", "energy", "☀️", "#ffc93c", "MW",
       f"Utility-scale solar capacity, shown where a hex totals at least {CLUSTER_MIN['solar']} MW (NACEI, August "
       f"2017; rooftop solar is not included). {CLUSTER} {VINTAGE}", ENERGY_SRC),
    _t("oil", "Oil (play, approximate)", "energy", "🛢️", "#3a2f2a", "km² play area",
       "Hexes inside a major tight-oil play (Bakken in Saskatchewan, Cardium). The outlines are ESTIMATES hand-drawn "
       f"for this project from regulator maps (accurate to roughly 50 km), {THINNED} Outlines are geological plays, "
       "not production; value is the play's area.", "ca_oil_gas_plays"),
    _t("gas", "Natural gas (play, approximate)", "energy", "🔥", "#8fb3c9", "km² play area",
       "Hexes inside a major tight/shale-gas play (Montney, Duvernay, Horn River, Utica in Quebec, which does not "
       "produce: Quebec bans new oil and gas development). The outlines are ESTIMATES hand-drawn for this project "
       f"from regulator maps (accurate to roughly 50 km), {THINNED} Value is the play's area.", "ca_oil_gas_plays"),
]
RANK = {t["id"]: i for i, t in enumerate(TYPES)}

# Play name → kind, in priority order: where areas overlap, the first listed names the hex.
PLAYS = [
    ("Athabasca oil sands", "oil_sands"), ("Cold Lake oil sands", "oil_sands"),
    ("Peace River #1 oil sands", "oil_sands"), ("Peace River #2 oil sands", "oil_sands"),
    ("Bakken (Saskatchewan)", "oil"), ("Cardium", "oil"),
    ("Montney", "gas"), ("Duvernay", "gas"), ("Horn River", "gas"), ("Utica (Quebec)", "gas"),
]

# Map 900A first-listed commodity → type id
COMMODITY = [
    ("uranium", "uranium"), ("potash", "potash"), ("diamond", "diamonds"), ("gold", "gold"), ("nickel", "nickel"),
    ("copper", "copper"), ("iron", "iron"), ("zinc", "lead_zinc"), ("lead", "lead_zinc"), ("silver", "silver"),
    ("platinum", "platinum"), ("palladium", "platinum"), ("lithium", "lithium"), ("cesium", "lithium"),
]

# Statistics Canada table 25-10-0022-01, total installed generating capacity, all producer classes (MW; kW ÷ 1000),
# downloaded 2026-11-25 from https://www150.statcan.gc.ca/n1/tbl/csv/25100022-eng.zip. Used only to cross-check
# NACEI's provincial totals; (2017, 2025).
STATCAN_25100022 = {
    "10": (7404, 8247), "11": (350, 379), "12": (2977, 3092), "13": (4222, 4513), "24": (45369, 46281),
    "35": (40489, 39672), "46": (6288, 6776), "47": (4642, 5782), "48": (15395, 21927), "59": (17665, 18717),
    "60": (131, 152), "61": (203, 216), "62": (78, 153),
}
STATCAN_CANADA = (145214, 155906)
PROVINCE_NOTE = ("Full NACEI capacity (August 2017; every plant in the source, not only the mapped ones) by fuel, beside "
                 "Statistics Canada's total installed capacity (table 25-10-0022-01) for 2017 and 2025. NACEI lists "
                 "non-renewable plants only from 100 MW, so diesel-powered territories (Nunavut) are nearly or "
                 "entirely missing; the 2017→2025 gap is mostly new wind, solar and gas in Alberta and Saskatchewan.")


def _fmt(n: float) -> str:
    return f"{n:,.0f}"


GENERIC = {"solar", "wind", "energy", "project", "farm", "centre", "center", "the", "power", "parc", "éolien",
           "eolien", "plant", "station", "generating"}
_SUFFIX = re.compile(r",?\s+(LLC|Inc\.?|Ltd\.?|LP|L\.P\.)$", re.I)


def _tidy(name: str, recase: bool = False) -> str:
    name = _SUFFIX.sub("", " ".join((name or "").split())).rstrip(",")
    return name.title() if recase and name.isupper() else name


def _cluster_name(group: list[tuple[str, float]]) -> str | None:
    by_prefix = defaultdict(lambda: [0, 0.0])
    for name, mw in group:
        words = name.split()[:2]
        if len(words) == 2 and any(w.lower().strip(",") not in GENERIC for w in words):
            key = " ".join(words).rstrip(",")
            by_prefix[key][0] += 1
            by_prefix[key][1] += mw
    if not by_prefix:
        return None
    prefix, (n, mw) = max(by_prefix.items(), key=lambda kv: kv[1][1])
    total = sum(mw for _, mw in group)
    return prefix if n >= 2 and mw >= 0.4 * total else None


class Placer:
    """lon/lat → (x, y, Canadian land cell). Points just offshore snap to a nearby land hex."""

    def __init__(self, world):
        self.proj = MapProjection(**world["projection"])
        self.grid = HexGrid(**world["grid"])
        self.owner = world["owner"]

    def land_cell(self, x, y, rings: int = 1) -> int:
        cell = self.grid.cell_at(x, y)
        if cell < 0:
            return -1
        if self.owner[cell] >= 0:
            return cell
        seen, frontier = {cell}, [cell]
        for _ in range(rings):
            ring = []
            for c in frontier:
                for n in self.grid.neighbours(c):
                    if n not in seen:
                        seen.add(n)
                        ring.append(n)
            land = [n for n in ring if self.owner[n] >= 0]
            if land:
                return min(land, key=lambda n: _dist2(self.grid.center(*self.grid.col_row(n)), (x, y)))
            frontier = ring
        return -1

    def __call__(self, lon, lat, rings: int = 1):
        x, y = self.proj(lon, lat)
        return x, y, self.land_cell(x, y, rings)


def _dist2(a, b) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


def _item(type_id, name, x, y, cell, value, detail, state=None):
    """`state`: the PRUID the source files the site under, used by locate(); not published."""
    return {"type": type_id, "name": _tidy(name), "x": x, "y": y, "cell": cell, "value": value, "detail": detail,
            "_state": state}


PLANT_TYPE = {"coal": "coal_plant", "gas": "gas_plant", "oil": "oil_plant"}


def _wmean(group, weight) -> tuple[float, float]:
    total = sum(weight(g[0]) for g in group) or 1
    return (sum(g[1] * weight(g[0]) for g in group) / total, sum(g[2] * weight(g[0]) for g in group) / total)


def _plant_detail(p, fuel, abbr) -> str:
    also = [f"{k} {_fmt(v['mw'])} MW" for k, v in p["fuels"].items() if k != fuel and v["mw"] >= 1]
    who = _tidy(p["operator"] or p["owner"]) or "operator not given"
    return f"{who}, {abbr.get(p['state'], p['province_name'])}" + (f"; also {', '.join(also)}" if also else "") \
        + " (NACEI 2017)"


def power_plants(place: Placer, abbr: dict) -> list[dict]:
    plants = load_interim("ca_power_plants")["plants"]
    items, clusters, mapped_prov, placed = [], defaultdict(list), set(), []
    for p in plants:
        x, y, cell = place(p["lon"], p["lat"], rings=2)
        if cell < 0:
            continue
        placed.append((p, x, y, cell))
        fuels = p["fuels"]
        if "nuclear" in fuels:
            fuel = "nuclear"
        else:
            fuel = next((k for k, f in fuels.items() if k in PLANT_MIN and f["mw"] >= PLANT_MIN[k]), None)
        if fuel:
            items.append(_item(PLANT_TYPE.get(fuel, fuel), p["name"], x, y, cell, round(p["mw"]),
                               _plant_detail(p, fuel, abbr), p["state"]))
            mapped_prov.add(p["state"])
        for cat in CLUSTER_MIN.keys() & fuels.keys():
            clusters[(cat, cell)].append((p, x, y))

    for (cat, cell), group in clusters.items():
        mw = sum(p["fuels"][cat]["mw"] for p, _, _ in group)
        if mw < CLUSTER_MIN[cat]:
            continue
        group.sort(key=lambda g: -g[0]["fuels"][cat]["mw"])
        x, y = _wmean(group, lambda p: p["fuels"][cat]["mw"])
        lead = group[0][0]
        st = abbr.get(lead["state"], lead["province_name"])
        if len(group) == 1:
            name, detail = lead["name"], f"{_tidy(lead['operator'] or lead['owner'])}, {st} (NACEI 2017)"
        else:
            name = _cluster_name([(p["name"], p["fuels"][cat]["mw"]) for p, _, _ in group]) \
                or f"{_tidy(lead['name'])} (+{len(group) - 1})"
            ops = list(dict.fromkeys(_tidy(p["operator"] or p["owner"]) for p, _, _ in group))
            detail = (f"{len(group)} plants incl. {lead['name']} ({_fmt(lead['fuels'][cat]['mw'])} MW); "
                      f"{', '.join(ops[:2])}{f' and {len(ops) - 2} more' if len(ops) > 2 else ''}; {st} (NACEI 2017)")
        items.append(_item(cat, name, x, y, cell, round(mw), detail, lead["state"]))
        mapped_prov.add(lead["state"])

    # Floor: a province/territory with NACEI capacity but nothing above the thresholds shows its largest plant.
    for pr in sorted({p["state"] for p, *_ in placed} - mapped_prov):
        p, x, y, cell = max((t for t in placed if t[0]["state"] == pr), key=lambda t: t[0]["mw"])
        fuel = next(iter(p["fuels"]))
        tid = PLANT_TYPE.get(fuel, fuel)
        if tid not in RANK:
            continue
        items.append(_item(tid, p["name"], x, y, cell, round(p["mw"]),
                           _plant_detail(p, fuel, abbr) + "; the province or territory's largest plant (shown below the size "
                           "threshold)", pr))
    return items


def mine_type(commodity: str, layer: str) -> str:
    first = commodity.split(",")[0].strip().lower()
    for key, tid in COMMODITY:
        if key in first:
            return tid
    return "rare_metal" if layer == "metal" else "industrial"


def mines(place: Placer, abbr: dict) -> list[dict]:
    data = load_interim("ca_mines")
    groups = defaultdict(list)
    for layer in ("metal", "nonmetal", "coal", "oil_sands"):
        for m in data[layer]:
            tid = {"coal": "coal_mine", "oil_sands": "oil_sands_mine"}.get(layer) or mine_type(m["commodity"], layer)
            x, y, cell = place(m["lon"], m["lat"], rings=2)
            if cell >= 0:
                groups[(tid, cell)].append((m, x, y))
    items = []
    for (tid, cell), group in groups.items():
        lead = group[0][0]
        st = abbr.get(lead["state"], lead["province_name"])
        what = "; ".join(s for s in (lead["facilities"], lead["commodity"]) if s)
        op = _tidy(lead["operator"]) or "operator not given"
        if len(group) == 1:
            name = lead["name"]
            detail = f"{what}; {op}; " + (f"near {lead['city']}, {st}" if lead["city"] else st)
        else:
            name = f"{lead['name']} (+{len(group) - 1})"
            detail = f"{len(group)} mines incl. {', '.join(m['name'] for m, _, _ in group[1:4])}; {op}; {st}"
        x, y = _wmean(group, lambda m: 1)
        items.append(_item(tid, name, x, y, cell, len(group), detail + " (Map 900A, 2025)", lead["state"]))
    return items


def _on_lattice(grid: HexGrid, cell: int) -> bool:
    col, row = grid.col_row(cell)
    q = col - (row - (row & 1)) // 2  # odd-r offset → axial
    return q % LATTICE == 0 and row % LATTICE == 0


def plays(place: Placer) -> list[dict]:
    grid, proj = place.grid, place.proj
    order = {n: (k, kind) for k, (n, kind) in enumerate(PLAYS)}
    found = []
    for p in load_interim("ca_oil_gas_plays")["plays"]:
        if p["name"] in order:
            k, kind = order[p["name"]]
            found.append((k, kind, p, Shape([[proj(lon, lat) for lon, lat in ring] for ring in p["rings"]])))
        else:
            print(f"    ! play {p['name']!r} not in PLAYS: skipped")
    found.sort(key=lambda t: t[0])

    in_cell = defaultdict(list)
    for k, (_, _, _, shape) in enumerate(found):
        x0, y0, x1, y1 = shape.bbox
        for row in range(max(0, int(y0 / (1.5 * grid.radius))), min(grid.rows, int(y1 / (1.5 * grid.radius)) + 2)):
            for col in range(grid.cols):
                cx, cy = grid.center(col, row)
                if x0 <= cx <= x1 and shape.contains(cx, cy) and place.owner[grid.index(col, row)] >= 0:
                    in_cell[grid.index(col, row)].append(k)

    cells_of = defaultdict(list)
    for cell, ks in in_cell.items():
        cells_of[ks[0]].append(cell)
    keep = {c for c in in_cell if _on_lattice(grid, c)}
    for k, cells in sorted(cells_of.items()):
        if keep.intersection(cells):
            continue
        free = [c for c in cells if not keep.intersection(grid.neighbours(c))]
        if not free and any(k in in_cell[c] for c in keep):
            continue
        pts = [grid.center(*grid.col_row(c)) for c in cells]
        mid = (sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts))
        keep.add(min(free or cells, key=lambda c: _dist2(grid.center(*grid.col_row(c)), mid)))

    print(f"    oil sands/plays: {len(in_cell)} hexes inside an area, {len(keep)} carry an icon")
    items = []
    for cell in sorted(keep):
        ks = in_cell[cell]
        _, kind, p, _ = found[ks[0]]
        also = list(dict.fromkeys(found[k][2]["name"] for k in ks[1:] if found[k][2]["name"] != p["name"]))
        x, y = grid.center(*grid.col_row(cell))
        label = p["name"] if kind == "oil_sands" else f"{p['name']} play"
        detail = f"{p['basin']}; {p['lithology']}, {p['age']}"
        if p.get("approximate"):
            detail += "; APPROXIMATE outline (hand-drawn, ±~50 km)"
        if also:
            detail += f"; also over {', '.join(also)}"
        items.append(_item(kind, label, x, y, cell, round(p["area_km2"]) if p["area_km2"] else None, detail))
    return items


def _settle(items: list[dict], grid: HexGrid) -> int:
    moved = 0
    for it in items:
        x, y = round(it["x"], 1), round(it["y"], 1)
        if grid.cell_at(x, y) != it["cell"]:
            x, y = (round(v, 1) for v in grid.center(*grid.col_row(it["cell"])))
            moved += 1
        it["x"], it["y"] = x, y
    return moved


NOT_ADDITIVE = {"oil", "gas", "oil_sands"}  # each item carries its whole area: a sum would count it many times
SUMMARY_NOTE = ("Totals of the mapped sites only: each type has a size threshold (see its description), so these are "
                "not a province's or the nation's full capacity or output (the province totals give full NACEI capacity). "
                "Oil sands and play values are areas, not summed. Mine values are counts of mines.")


def locate(items: list[dict], world: dict, abbr: dict) -> None:
    """Set `state` (province abbr: the one the source files the site under, else the hex owner's) and `cbsa`
    (cities.json CMA/CA id whose world.json footprint holds the hex, or None)."""
    abbrs = [abbr.get(pr) for pr in world["states"]]
    city_ids = {c["id"] for c in json.loads((WEB_DATA / "cities.json").read_text())}
    cmas, cma, owner = world.get("cmas") or [], world.get("cma") or [], world["owner"]
    for it in items:
        c = it["cell"]
        filed = abbr.get(it.pop("_state", None) or "")
        it["state"] = filed or (abbrs[owner[c]] if owner[c] >= 0 else None)
        k = cma[c] if c < len(cma) else -1
        it["cbsa"] = cmas[k] if k is not None and k >= 0 and cmas[k] in city_ids else None


def summarize(items: list[dict], types: list[dict]) -> dict:
    def blank(t):
        return {"count": 0, "value": None if t["id"] in NOT_ADDITIVE else 0, "unit": t["unit"]}

    by_id = {t["id"]: t for t in types}
    national = {t["id"]: blank(t) for t in types}
    states: dict[str, dict] = {}
    for it in items:
        t = by_id[it["type"]]
        rows = [national[t["id"]]]
        if it["state"]:
            rows.append(states.setdefault(it["state"], {}).setdefault(t["id"], blank(t)))
        for row in rows:
            row["count"] += 1
            if row["value"] is not None and it["value"] is not None:
                row["value"] += it["value"]
    for row in [*national.values(), *(r for st in states.values() for r in st.values())]:
        if row["value"] is not None:
            row["value"] = round(row["value"])
    return {"note": SUMMARY_NOTE, "national": national, "states": dict(sorted(states.items()))}


def provinces_block(abbr: dict) -> dict:
    """abbr → full NACEI capacity by fuel + StatCan 25-10-0022 totals (cross-check)."""
    by, n = defaultdict(lambda: defaultdict(float)), defaultdict(int)
    for p in load_interim("ca_power_plants")["plants"]:
        n[p["state"]] += 1
        for k, v in p["fuels"].items():
            by[p["state"]][k] += v["mw"]
    out = {}
    for pr, a in abbr.items():
        fuels = {k: round(v) for k, v in sorted(by[pr].items(), key=lambda kv: -kv[1])}
        sc = STATCAN_25100022.get(pr, (None, None))
        total = sum(fuels.values())
        out[a] = {"nacei_mw": total, "nacei_plants": n[pr], "nacei_by_fuel": fuels,
                  "statcan_mw_2017": sc[0], "statcan_mw_2025": sc[1],
                  "nacei_share_of_statcan_2017": round(total / sc[0], 3) if sc[0] else None}
    return out


def build() -> None:
    world = load_interim("_world")
    abbr = load_interim("ca_gazetteer")["pr_abbr"]
    place = Placer(world)
    items = power_plants(place, abbr) + mines(place, abbr) + plays(place)
    items.sort(key=lambda it: (RANK[it["type"]], -(it["value"] or 0)))
    moved = _settle(items, place.grid)

    locate(items, world, abbr)
    present = {it["type"] for it in items}
    types = [t for t in TYPES if t["id"] in present]
    provinces = provinces_block(abbr)
    write_web("resources.json", {
        "types": types, "items": items, "summary": summarize(items, types),
        "vintage": {"power_plants": "NRCan NACEI, August 2017", "mines": "NRCan Map 900A, 75th edition (2025)",
                    "plays": "Government of Alberta oil sands areas; play outlines hand-drawn (approximate)"},
        "provinces": {"note": PROVINCE_NOTE, "statcan_table": "25-10-0022-01",
                      "canada": {"nacei_mw": sum(p["nacei_mw"] for p in provinces.values()),
                                 "statcan_mw_2017": STATCAN_CANADA[0], "statcan_mw_2025": STATCAN_CANADA[1]},
                      "by_province": provinces},
    })
    counts = defaultdict(int)
    for it in items:
        counts[it["type"]] += 1
    print("    " + ", ".join(f"{t['id']} {counts[t['id']]}" for t in TYPES))
    energy = sum(n for t, n in counts.items() if TYPES[RANK[t]]["source"] == ENERGY_SRC)
    mw = sum(it["value"] for it in items if TYPES[RANK[it["type"]]]["unit"] == "MW")
    print(f"    {len(items)} items ({energy} power plants/clusters, {mw:,} MW mapped of "
          f"{sum(p['nacei_mw'] for p in provinces.values()):,} MW in NACEI); {moved} moved to their hex centre")
    off = [a for a, p in provinces.items() if p["nacei_share_of_statcan_2017"] is not None
           and abs(p["nacei_share_of_statcan_2017"] - 1) > 0.15]
    if off:
        print(f"    NACEI vs StatCan 2017 off by >15%: {off}")
