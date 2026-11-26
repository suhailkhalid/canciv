"""Citizens: each city's mix of people for the City View's person icons (Canada).

Five rows per CMA/CA: workers by occupation (Census 2021, NOC 2021 broad categories, 98-10-0456 summed over member
CSDs), people by age (StatCan population estimates, July 1 2025, 17-10-0148), how commuters get to work (Census 2021,
98-10-0457), adults 25-64 by highest certificate (Census 2021, 98-10-0384) and ORIGIN: residents by immigrant status
and place of birth (Census 2021, 98-10-0302), plus the top 10 countries of birth of immigrants.

Icon counts (`figures`) are computed here with largest-remainder rounding, so each row's figures add up exactly to
its icon count and the frontend only draws them. A row is null when the source has no table for that area (place of
birth is published for the 41 CMAs only, not for the 111 CAs): never zeros.

`specialists` lists the categories whose share is at least SPECIALIST_HIGH or at most SPECIALIST_LOW times the
national share (up to MAX_HIGH over-represented, strongest first, then up to MAX_LOW under-represented; categories
under MIN_SHARE in both the city and the nation are skipped as noise). Census figures are 25% sample estimates randomly
rounded to 5; every row is `reliable` (no small-sample survey here, unlike ACS 1-year micro areas).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["ca_census2021", "ca_popest", "ca_cma", "cities.json"]
PRODUCES = ["citizens.json"]

FIGURES = {"workforce": 20, "age": 10, "commute": 10}
SPECIALIST_HIGH = 1.5
SPECIALIST_LOW = 0.67
MIN_SHARE = 0.01
MAX_HIGH, MAX_LOW = 4, 2  # specialists kept: the strongest over- and under-represented categories

PROVINCE_NAMES = {
    "10": "Newfoundland and Labrador", "11": "Prince Edward Island", "12": "Nova Scotia", "13": "New Brunswick",
    "24": "Quebec", "35": "Ontario", "46": "Manitoba", "47": "Saskatchewan", "48": "Alberta",
    "59": "British Columbia", "60": "Yukon", "61": "Northwest Territories", "62": "Nunavut",
}
NOC = "Total - Industry - Sectors - North American Industry Classification System (NAICS) 2017"
POB_TOTAL, IMM_TOTAL = "Total \u2013 Place of birth", "Total - Immigrant status and period of immigration"
BACH_PLUS = "Bachelor\u2019s degree or higher"


def _noc(geo, *digits):
    io = geo.get("industry_occupation") or {}
    out = 0
    for d in digits:
        row = next((v for k, v in io.items() if k.startswith(f"{d} ")), None)
        if row is None or row.get(NOC) is None:
            return None
        out += row[NOC]
    return out


def _commute(geo, *modes, minus=()):
    c = geo.get("commuting") or {}
    try:
        return sum(c[m]["Total - Commuting duration"] for m in modes) - sum(c[m]["Total - Commuting duration"] for m in minus)
    except (KeyError, TypeError):
        return None


def _edu(geo, *keys, minus=()):
    e = (geo.get("education") or {}).get("25 to 64 years") or {}
    try:
        return sum(e[k] for k in keys) - sum(e[k] for k in minus)
    except (KeyError, TypeError):
        return None


def _pob(geo, place, col):
    v = ((geo.get("place_of_birth") or {}).get(place) or {}).get(col)
    return v


def _born_here(geo, pr):
    if pr is None:  # the nation: everyone born in the province they live in, summed by the caller
        return geo.get("_born_here")
    return _pob(geo, PROVINCE_NAMES[pr], "Non-immigrants")


def _g(key, label, icon, lines, fn):
    return {"key": key, "label": label, "icon": icon, "lines": lines, "_fn": fn}


GROUPS = {
    "workforce": [
        _g("executive", "Legislators & senior managers", "c-executive", "98-10-0456 NOC 0", lambda g, p: _noc(g, 0)),
        _g("engineer", "Engineers, coders & scientists", "c-engineer", "98-10-0456 NOC 2", lambda g, p: _noc(g, 2)),
        _g("scholar", "Teachers, lawyers, social & government services, artists & athletes", "c-scholar",
           "98-10-0456 NOC 4 + 5", lambda g, p: _noc(g, 4, 5)),
        _g("healer", "Health workers", "c-healer", "98-10-0456 NOC 3", lambda g, p: _noc(g, 3)),
        _g("service", "Sales & service workers", "c-service", "98-10-0456 NOC 6", lambda g, p: _noc(g, 6)),
        _g("clerk", "Business, finance & administration", "c-clerk", "98-10-0456 NOC 1", lambda g, p: _noc(g, 1)),
        _g("farmer", "Natural resources & agriculture", "c-farmer", "98-10-0456 NOC 8", lambda g, p: _noc(g, 8)),
        _g("builder", "Trades, transport & equipment operators", "c-builder", "98-10-0456 NOC 7", lambda g, p: _noc(g, 7)),
        _g("maker", "Manufacturing & utilities workers", "c-maker", "98-10-0456 NOC 9", lambda g, p: _noc(g, 9)),
    ],
    "age": [
        _g("child", "Children (0-14)", "c-child", "17-10-0148 0 to 14 years", lambda g, p: g["_age"].get("0_14")),
        _g("adult", "Working age (15-64)", "c-midlife", "17-10-0148 15 to 64 years", lambda g, p: g["_age"].get("15_64")),
        _g("elder", "Elders (65+)", "c-elder", "17-10-0148 65 years and older", lambda g, p: g["_age"].get("65p")),
    ],
    "commute": [
        _g("drove_alone", "Drive alone", "c-car", "98-10-0457 Driver (only worker in vehicle)",
           lambda g, p: _commute(g, "Driver (only worker in vehicle)")),
        _g("carpool", "Carpool (driver with passengers, or passenger)", "c-carpool",
           "98-10-0457 Car, truck or van − Driver (only worker in vehicle)",
           lambda g, p: _commute(g, "Car, truck or van", minus=["Driver (only worker in vehicle)"])),
        _g("transit", "Public transit", "c-transit", "98-10-0457 Public transit", lambda g, p: _commute(g, "Public transit")),
        _g("walk", "Walk", "c-walk", "98-10-0457 Walked", lambda g, p: _commute(g, "Walked")),
        _g("other", "Bike, motorcycle & other", "c-bike", "98-10-0457 Bicycle + Motorcycle, scooter or moped + Other method",
           lambda g, p: _commute(g, "Bicycle", "Motorcycle, scooter or moped", "Other method")),
    ],
    "education": [
        _g("less_than_hs", "No certificate, diploma or degree", "c-edu0", "98-10-0384 No certificate",
           lambda g, p: _edu(g, "No certificate, diploma or degree")),
        _g("high_school", "High school diploma", "c-edu1", "98-10-0384 High (secondary) school diploma",
           lambda g, p: _edu(g, "High (secondary) school diploma or equivalency certificate")),
        _g("some_college", "Trades, college, CEGEP or university below bachelor", "c-edu2",
           "98-10-0384 Postsecondary − Bachelor's degree or higher",
           lambda g, p: _edu(g, "Postsecondary certificate, diploma or degree", minus=[BACH_PLUS])),
        _g("bachelors", "Bachelor's degree", "c-edu3", "98-10-0384 Bachelor's degree", lambda g, p: _edu(g, "Bachelor's degree")),
        _g("graduate", "Above bachelor (certificate, medicine, master's, doctorate)", "c-edu4",
           "98-10-0384 Bachelor's degree or higher − Bachelor's degree",
           lambda g, p: _edu(g, BACH_PLUS, minus=["Bachelor's degree"])),
    ],
    "nativity": [
        _g("born_in_state", "Born in this province", "c-local", "98-10-0302 <province of residence> × Non-immigrants",
           lambda g, p: _born_here(g, p)),
        _g("other_state", "Born in another province or territory", "c-newcomer",
           "98-10-0302 Inside Canada × Non-immigrants − born in this province",
           lambda g, p: None if _born_here(g, p) is None or _pob(g, "Inside Canada", "Non-immigrants") is None
           else _pob(g, "Inside Canada", "Non-immigrants") - _born_here(g, p)),
        _g("native_abroad", "Canadian by birth, born abroad", "c-abroad",
           "98-10-0302 Total × Non-immigrants − Inside Canada × Non-immigrants",
           lambda g, p: None if _pob(g, "Inside Canada", "Non-immigrants") is None
           else _pob(g, POB_TOTAL, "Non-immigrants") - _pob(g, "Inside Canada", "Non-immigrants")),
        _g("foreign_born", "Immigrants (landed, born in another country)", "c-immigrant", "98-10-0302 Total × Immigrants",
           lambda g, p: _pob(g, POB_TOTAL, "Immigrants")),
        _g("non_permanent", "Non-permanent residents (work & study permits, asylum claimants)", "c-visitor",
           "98-10-0302 Total × Non-permanent residents", lambda g, p: _pob(g, POB_TOTAL, "Non-permanent residents")),
    ],
}
TOTAL_FN = {
    "workforce": lambda g: _noc(g, *range(10)),
    "age": lambda g: g["_age"].get("pop"),
    "commute": lambda g: _commute(g, "Total - Main mode of commuting"),
    "education": lambda g: _edu(g, "Total - Highest certificate, diploma or degree"),
    "nativity": lambda g: _pob(g, POB_TOTAL, IMM_TOTAL),
}
ROW_LABELS = {
    "workforce": "Employed persons 15+ by occupation (Census 2021)",
    "age": "Residents by age (population estimate, July 1 2025)",
    "commute": "Commuters by main mode (Census 2021; people working from home are not commuters)",
    "education": "Adults 25-64 by highest certificate, diploma or degree (Census 2021)",
    "nativity": "Residents by immigrant status and place of birth (Census 2021; CMAs only)",
}


def largest_remainder(values: dict[str, float], n: int) -> dict[str, int]:
    """Integer counts summing exactly to n, proportional to `values` (Hamilton's method).

    Ties in the remainders go to the larger value, then to the earlier key, so the result is deterministic.
    Negative values count as 0. All-zero input → all zeros.
    """
    keys = list(values)
    vals = [max(0.0, float(values[k] or 0)) for k in keys]
    total = sum(vals)
    if total <= 0 or n <= 0:
        return {k: 0 for k in keys}
    quotas = [v * n / total for v in vals]
    base = [math.floor(q) for q in quotas]
    left = n - sum(base)
    order = sorted(range(len(keys)), key=lambda i: (-(quotas[i] - base[i]), -vals[i], i))
    for i in order[:left]:
        base[i] += 1
    return dict(zip(keys, base))


def row(geo: dict | None, name: str, pr: str | None) -> dict | None:
    if not geo:
        return None
    try:
        total = TOTAL_FN[name](geo)
    except (KeyError, TypeError):
        return None
    if not total or total <= 0:
        return None
    counts = {}
    for g in GROUPS[name]:
        v = g["_fn"](geo, pr)
        if v is None:
            return None
        counts[g["key"]] = max(0, round(v))
    # Census random rounding: the categories may miss the published total by a few people; the row total is their sum.
    total = sum(counts.values())
    out = {"total": total, "counts": counts, "shares": {k: round(v / total, 3) for k, v in counts.items()}}
    if name in FIGURES:
        out["figures"] = largest_remainder(counts, FIGURES[name])
    if name == "age":
        med = geo["_age"].get("median_age")
        out["median"] = round(med, 1) if med is not None else None
    if name == "education":
        out["bachelors_plus"] = round((counts["bachelors"] + counts["graduate"]) / total, 4)
    if name == "nativity":
        out["foreign_born"] = out["shares"]["foreign_born"]
        out["born_in_state"] = out["shares"]["born_in_state"]
    return out


def specialists(r: dict, nat: dict) -> list[dict]:
    hi, lo = [], []
    for name in GROUPS:
        a, b = r.get(name), nat.get(name)
        if not a or not b:
            continue
        for k, n in a["counts"].items():
            s, ns = n / a["total"], b["counts"][k] / b["total"]
            if not ns or (s < MIN_SHARE and ns < MIN_SHARE):
                continue
            ratio = s / ns
            item = {"row": name, "key": k, "share": round(s, 3), "national": round(ns, 3), "ratio": round(ratio, 2)}
            if ratio >= SPECIALIST_HIGH:
                hi.append(item)
            elif ratio <= SPECIALIST_LOW:
                lo.append(item)
    hi.sort(key=lambda x: -x["ratio"])
    lo.sort(key=lambda x: x["ratio"])
    return hi[:MAX_HIGH] + lo[:MAX_LOW]


def full_row(geo: dict | None, pr: str | None, nat: dict | None) -> dict | None:
    parts = {name: row(geo, name, pr) for name in GROUPS}
    if all(v is None for v in parts.values()):
        return None
    if nat is not None:
        parts["specialists"] = specialists(parts, nat)
    parts["top_birth_countries"] = [list(x) for x in (geo or {}).get("top_birth_countries") or []] or None
    parts["reliable"] = True
    return parts


def _age(rec: dict | None, i: int) -> dict:
    if not rec:
        return {}
    return {k: (rec[k][i] if isinstance(rec.get(k), list) and i < len(rec[k]) else None)
            for k in ("pop", "0_14", "15_64", "65p", "median_age")}


def build() -> None:
    census = load_interim_payload("ca_census2021")
    c = census["data"]
    pe = load_interim("ca_popest")
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    end = max(pe["years_cma"])
    i_cma, i_pr = pe["years_cma"].index(end), pe["years_pr"].index(end)

    nat_geo = dict(c["canada"], _age=_age(pe["canada"], i_pr))
    nat_geo["_born_here"] = sum(_pob(c["pr"][p], PROVINCE_NAMES[p], "Non-immigrants") or 0 for p in PROVINCE_NAMES)
    national = full_row(nat_geo, None, None)
    national.pop("reliable", None)
    national["specialists"] = []
    pr_of = {abbr: pr for pr, abbr in load_interim("ca_gazetteer")["pr_abbr"].items()}
    out = {}
    for city in cities:
        geo = c["cma"].get(city["id"])
        geo = dict(geo, _age=_age(pe["cma"].get(city["id"]), i_cma)) if geo else None
        out[city["id"]] = full_row(geo, pr_of.get(city["states"][0]), national)
    groups = {name: [{k: v for k, v in g.items() if k != "_fn"} for g in gs] for name, gs in GROUPS.items()}
    doc = {
        "version": 1,
        "vintage": f"Census of Population 2021; population estimates July 1 {end}",
        "year": end,
        "sources": ["ca_census2021", "ca_popest"],
        "figures": dict(FIGURES),
        "rows": dict(ROW_LABELS),
        "groups": groups,
        "rule": {
            "specialist_high": SPECIALIST_HIGH, "specialist_low": SPECIALIST_LOW, "min_share": MIN_SHARE,
            "max_high": MAX_HIGH, "max_low": MAX_LOW,
            "text": f"Figures are rounded with the largest-remainder method so each row adds up exactly. A "
                    f"specialist is a category whose share is at least {SPECIALIST_HIGH:g}× or at most "
                    f"{SPECIALIST_LOW:g}× the national share (categories under {MIN_SHARE:.0%} both here and "
                    f"nationally are skipped); up to {MAX_HIGH} over- and {MAX_LOW} under-represented are listed. "
                    f"Census 2021 long-form figures are 25% sample estimates rounded to 5. Commute shares are of "
                    f"commuters (working from home is not a commute mode in the Census). Place of birth is published "
                    f"for the 41 CMAs only. For Ottawa - Gatineau and other cross-border areas, \"born in this "
                    f"province\" means the province of the area's core city.",
        },
        "national": national,
        "cities": out,
    }
    write_web("citizens.json", doc)
    rows = {n: sum(1 for r in out.values() if r and r.get(n)) for n in GROUPS}
    print(f"    {len(out)} cities; rows present: {rows}")


# ---------------------------------------------------------------------------------------------- check


def _check_row(cid: str, r: dict, bad) -> None:
    for name in GROUPS:
        if name not in r:
            bad(f"{cid}: missing row {name!r}")
            continue
        v = r[name]
        if v is None:
            continue
        keys = [g["key"] for g in GROUPS[name]]
        if list(v.get("counts", {})) != keys or list(v.get("shares", {})) != keys:
            bad(f"{cid}: {name} categories differ from groups")
            continue
        if any(x is None or x < 0 for x in v["counts"].values()):
            bad(f"{cid}: {name} has negative or null counts")
        if abs(sum(v["counts"].values()) - v["total"]) > max(2, 0.001 * v["total"]):
            bad(f"{cid}: {name} counts sum {sum(v['counts'].values())} != total {v['total']}")
        if name in FIGURES:
            f = v.get("figures") or {}
            if list(f) != keys or sum(f.values()) != FIGURES[name]:
                bad(f"{cid}: {name} figures must cover every category and sum to {FIGURES[name]}")


def check(web_dir: Path) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    p = web_dir / "citizens.json"
    if not p.exists():
        return [("NOTE", "citizens.json: missing (optional, skipped)")]
    out: list[tuple[str, str]] = []
    bad = lambda m: out.append(("FAIL", f"citizens.json: {m}"))  # noqa: E731
    try:
        doc = json.loads(p.read_text())
    except ValueError as exc:
        return [("FAIL", f"citizens.json: invalid JSON ({exc})")]
    if not isinstance(doc, dict):
        return [("FAIL", "citizens.json: top level is not an object")]
    for k in ("version", "vintage", "year", "sources", "figures", "groups", "national", "cities"):
        if k not in doc:
            bad(f"missing key {k!r}")
    if out:
        return out
    sp = web_dir / "sources.json"
    if sp.exists() and isinstance(doc["sources"], list):
        try:
            known = {x.get("id") for x in json.loads(sp.read_text()) if isinstance(x, dict)}
        except (ValueError, AttributeError):
            known = None
        if known is not None and set(doc["sources"]) - known:
            out.append(("WARN", f"citizens.json: sources missing from sources.json: {sorted(set(doc['sources']) - known)}"))
    if doc["version"] != 1:
        bad(f"version {doc['version']!r} != 1")
    if doc["figures"] != FIGURES:
        bad(f"figures {doc['figures']} != {FIGURES}")
    for name, gs in GROUPS.items():
        got = [g.get("key") for g in doc["groups"].get(name, [])]
        if got != [g["key"] for g in gs]:
            bad(f"groups.{name} keys {got} differ from the contract")
        for g in doc["groups"].get(name, []):
            if not g.get("label") or not g.get("lines"):
                bad(f"groups.{name}.{g.get('key')}: label and lines are required")
    if not isinstance(doc["national"], dict):
        bad("national row missing")
    else:
        _check_row("national", doc["national"], bad)
    cities = doc["cities"] if isinstance(doc["cities"], dict) else {}
    cp = web_dir / "cities.json"
    if cp.exists():
        try:
            ids = {c.get("id") for c in json.loads(cp.read_text()) if isinstance(c, dict)}
        except (ValueError, TypeError, AttributeError):
            ids = None
        if ids is not None:
            if ids - set(cities):
                bad(f"{len(ids - set(cities))} cities.json ids missing, e.g. {sorted(ids - set(cities))[:3]}")
            if set(cities) - ids:
                bad(f"{len(set(cities) - ids)} ids not in cities.json")
    n_null = 0
    row_null = {name: 0 for name in GROUPS}
    for cid, r in cities.items():
        if r is None:
            n_null += 1
            continue
        _check_row(cid, r, bad)
        for name in GROUPS:
            if r.get(name) is None:
                row_null[name] += 1
        if not isinstance(r.get("reliable"), bool):
            bad(f"{cid}: reliable must be a boolean")
    if any(lv == "FAIL" for lv, _ in out[:50]):
        return out[:50]
    out.append(("PASS", f"citizens.json: {len(cities)} cities, {n_null} with no ACS 1-year citizen tables"))
    out.append(("NOTE", "citizens.json: cities without a row (Census left them out): "
                + ", ".join(f"{k} {v}" for k, v in row_null.items())))
    return out
