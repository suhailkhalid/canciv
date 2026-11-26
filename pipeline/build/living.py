"""living.json (+ cihi.json behind a flag): low income, rents, vacancy, starts, crime, life expectancy and provincial
government finance for the City View, the municipality view, the province panel and the advisors.

living.json
  version, cihi (bool: cihi.json was written by this build), vintages {block: text}, notes {block: text}
  low_income: {canada, provinces{PRUID}: {"2020": {pct, pct_bt}, "2015": {pct, pct_bt}}, pandemic_flag}
  cities{CMAUID}: {core_csd, core_name, low_income (core municipality), rent, vacancy, starts, crime, health_region}
  munis{CSDUID}: {low_income, rent (own CSD or parent CMA: `level`), vacancy, starts, crime (parent CMA),
                  health_region}
  provinces{PRUID} and canada: {life_expectancy, mortality, finance (provinces only)}
  crosswalk: the explicit 2011 → 2021 mapping of the CMHC tables (matched, notes, unmatched)

Rules: values are copied from the interims (published numbers); the only quantities computed here are labelled as
such — starts per 1,000 residents, government-finance per-capita values (÷ StatCan July 1 population, 17-10-0005),
and the unweighted mean life expectancy where a CD maps to several health regions. Health region ↔ municipality is
the approximate CD → health-region lookup of lenses.py (2023 regions), labelled `approx`.

cihi.json (only with CANCIV_CIHI=1 / --with-cihi; deleted otherwise; never packaged): CIHI values copied exactly as
published (no recalculation, no derived indicators), with CIHI's attribution and its licensor's credit.
"""

from __future__ import annotations

import json

from ..core.flags import cihi_enabled
from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web
from .housing_xwalk import cma_record, crosswalk
from .lenses import _HR, _SINGLE_HR

REQUIRES = ["ca_low_income", "ca_housing_market", "ca_crime", "ca_life_expectancy", "ca_gov_finance", "ca_popest",
            "ca_cma", "cities.json", "municipalities.json"]
PRODUCES = ["living.json"]
RUN_LAST = True  # cheap, and cihi.json follows the CIHI flag (which file mtimes cannot see)

CIHI_ATTRIBUTION = "Source: Canadian Institute for Health Information (CIHI)."
CIHI_LICENSOR = ("Physician data: Scott's Medical Database, CIHI, with raw data provided by OMP "
                 "(© Canadian Medical Directory).")
CIHI_RULE = ("CIHI values are reproduced exactly as published, not modified or recalculated; no indicator here is "
             "derived from them. Non-commercial, educational use. CIHI's terms require written authorization to "
             "include CIHI material in software (copyright@cihi.ca); this build includes it by explicit opt-in.")
WAIT_PROCS = ["Hip Replacement", "Knee Replacement", "Cataract Surgery", "Hip Fracture Repair", "CABG",
              "Radiation Therapy", "MRI Scan", "CT Scan"]
FIN_LINES = {"revenue": "revenue_1", "expense": "expense_2", "balance": "net_operating_balance"}


def _li(rec):
    if not rec:
        return None
    out = {}
    for y in ("2020", "2015"):
        a = (rec.get(y) or {}).get("all") or {}
        out[y] = {"pct": a.get("pct"), "pct_bt": a.get("pct_bt"), "pop": a.get("pop"), "low": a.get("low")}
        if y == "2020":
            out["ages_2020"] = {k: ((rec.get(y) or {}).get(k) or {}).get("pct") for k in ("0_17", "18_24", "25_54",
                                                                                         "55_64", "65_plus")}
    return out if any(out[y]["pct"] is not None for y in ("2020", "2015")) else None


def _hr_block(cd: str, lex: dict) -> dict | None:
    ids = _HR.get(cd) or _SINGLE_HR.get(cd[:2])
    ids = ids if isinstance(ids, list) else [ids] if ids else []
    le, mo = lex["le"], lex["mortality"]
    regions = []
    for h in ids:
        r = le["health_regions"].get(h)
        if not r:
            continue
        b = ((r.get("latest") or {}).get("at_birth") or {}).get("both") or {}
        pm = (((mo["health_regions"].get(h) or {}).get(mo["latest"]) or {}).get("premature") or {})
        regions.append({"hruid": h, "name": r["name"], "le": b.get("v"), "le_lo": b.get("lo"), "le_hi": b.get("hi"),
                        "series": r.get("series_at_birth_both"), "premature_asr": pm.get("asr")})
    if not regions:
        return None
    pr = le["provinces"].get(cd[:2]) or {}
    return {"approx": True, "period": le["latest"], "mortality_period": mo["latest"], "regions": regions,
            "province_le": (((pr.get("latest") or {}).get("at_birth") or {}).get("both") or {}).get("v")}


def _crime(rec, years):
    if not rec:
        return None
    return {"name": rec["name"], "csi": rec.get("csi"), "csi_violent": rec.get("csi_violent"),
            "clearance": rec.get("clearance"), "years": years}


def _starts(rec, pop_of, years):
    if not rec:
        return None
    ann = ((rec.get("annual") or {}).get("starts") or {})
    per = {}
    for y in years:
        n, p = ann.get(y), pop_of(int(y))
        per[y] = round(n / p * 1000, 2) if n is not None and p else None
    return {"name": rec["name"], "annual": {y: ann.get(y) for y in years}, "per_1000": per,
            "completions": {y: ((rec.get("annual") or {}).get("completions") or {}).get(y) for y in years},
            "under_construction_latest": rec.get("under_construction_latest")}


def _rent(rec):
    if not rec:
        return None
    return {"name": rec["name"], "series_2br": (rec.get("series") or {}).get("2br"),
            "series_1br": (rec.get("series") or {}).get("1br"), "latest": (rec.get("latest") or {}).get("row_apt_3plus")}


def _vac(rec):
    return {"name": rec["name"], "series": rec.get("series")} if rec else None


def province_blocks(lex: dict, gf: dict, pe: dict) -> dict:
    out = {}
    le, mo = lex["le"], lex["mortality"]
    yl = pe["years_pr_long"]
    for u in sorted(set(le["provinces"]) | set(gf["provinces"]) | {"01"}):
        rec = le["canada"].get("01") if u == "01" else le["provinces"].get(u)
        mrec = (mo["canada"].get("01") if u == "01" else mo["provinces"].get(u)) or {}
        blk = {}
        if rec:
            lt = rec.get("latest") or {}
            blk["life_expectancy"] = {
                "period": le["latest"],
                "at_birth": {s: (lt.get("at_birth") or {}).get(s, {}).get("v") for s in ("both", "male", "female")},
                "at_65": {s: (lt.get("at_65") or {}).get(s, {}).get("v") for s in ("both", "male", "female")},
                "series": rec.get("series_at_birth_both"),
            }
        if mrec:
            m = mrec.get(mo["latest"]) or {}
            blk["mortality"] = {"period": mo["latest"], **{k: (m.get(k) or {}).get("asr")
                                                          for k in ("premature", "avoidable", "preventable", "treatable")}}
        g = gf["provinces"].get(u)
        if g:
            pop = (pe["provinces_long"].get(u) or {}).get("pop") or []
            fin = {"years": gf["years"], "status": gf["status"]}
            for k, line in FIN_LINES.items():
                fin[k] = (g["flows"].get(line) or {})
            fin["net_debt"] = g.get("net_debt") or {}
            fin["population"] = {str(y): pop[i] for i, y in enumerate(yl) if i < len(pop)}
            for k in ("revenue", "expense", "balance", "net_debt"):
                fin[k + "_pc"] = {y: (round(v / fin["population"][y]) if v is not None and fin["population"].get(y)
                                      else None) for y, v in fin[k].items()}
            blk["finance"] = fin
        out[u] = blk
    return out


def cihi_doc() -> dict:
    c = load_interim("ca_cihi")
    ph, nu, wt, nx = c["physicians"], c["nurses"], c["wait_times"], c["nhex"]
    provs = {}
    keys = set(ph["per100k_series"]["total"]) | set(nx["total"]["per_capita"]) | set(wt["provinces"])
    for u in sorted(k for k in keys if len(k) == 2):
        w = wt["provinces"].get(u) or {}
        provs[u] = {
            "physicians_per100k": {k: ph["per100k_series"][k].get(u) for k in ("total", "family", "specialist")},
            "nurses_direct_care_per10k": {t: s.get(u) for t, s in nu["direct_care_per10k"].items()},
            "wait_pct_benchmark": {p: (w.get(p) or {}).get("% meeting benchmark") for p in WAIT_PROCS
                                   if (w.get(p) or {}).get("% meeting benchmark")},
            "wait_median_days": {p: (w.get(p) or {}).get("50th percentile") for p in WAIT_PROCS
                                 if (w.get(p) or {}).get("50th percentile")},
            "health_spending_per_capita": {k: nx[k]["per_capita"].get(u) for k in ("total", "public", "private")},
            "health_spending_pct_gdp": nx["pct_gdp"].get(u),
        }
    return {
        "version": 1, "attribution": CIHI_ATTRIBUTION, "licensors": [CIHI_LICENSOR], "rule": CIHI_RULE,
        "terms_url": c.get("terms_url") or "https://www.cihi.ca/en/about-cihi/terms-of-use",
        "units": {"physicians_per100k": "physicians per 100,000 population (Scott's Medical Database)",
                  "nurses_direct_care_per10k": nu["unit"],
                  "wait_pct_benchmark": "% of patients treated within the benchmark (calendar year)",
                  "wait_median_days": "median wait, days (calendar year)",
                  "health_spending_per_capita": nx["unit"]["per_capita"],
                  "health_spending_pct_gdp": nx["unit"]["pct_gdp"]},
        "forecast_years": nx["forecast_years"],
        "notes": {"physicians": ph["notes"], "nurses": nu["notes"], "wait_times": wt["notes"], "nhex": nx["notes"]},
        "files": {"physicians": ph["file"], "nurses": nu["file"], "wait_times": wt["file"], "nhex": nx["file"]},
        "provinces": provs,
    }


def build() -> None:
    li = load_interim("ca_low_income")
    hm = load_interim("ca_housing_market")
    crime = load_interim("ca_crime")
    lex = load_interim("ca_life_expectancy")
    gf = load_interim("ca_gov_finance")
    pe = load_interim("ca_popest")
    cma21 = load_interim("ca_cma")["cma"]
    csd21 = {u: r["name"] for u, r in li["csds"].items()}
    xw = crosswalk(hm, cma21, csd21)
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    munis = json.loads((WEB_DATA / "municipalities.json").read_text())["municipalities"]
    ycm = pe["years_cma"]
    syears = hm["starts"]["complete_years"]
    cyears = crime["years"]

    def cma_pop(u):
        p = (pe["cma"].get(u) or {}).get("pop") or []
        return lambda y: p[ycm.index(y)] if y in ycm and ycm.index(y) < len(p) else None

    def market(u):
        return {
            "rent": _rent(cma_record(hm, "rents", u, xw)),
            "vacancy": _vac(cma_record(hm, "vacancy", u, xw)),
            "starts": _starts(cma_record(hm, "starts", u, xw), cma_pop(u), syears),
            "crime": _crime(crime["cmas"].get(u), cyears),
        }

    out_c = {}
    for c in cities:
        u = c["id"]
        m = cma21.get(u) or {}
        core = max((m.get("csd_pop") or {}).items(), key=lambda kv: kv[1] or 0, default=(None, None))[0]
        out_c[u] = {"core_csd": core, "core_name": csd21.get(core), "low_income": _li(li["csds"].get(core)),
                    **market(u), "health_region": _hr_block(core[:4], lex) if core else None}
    inv_csd = {v: k for k, v in xw["csd"].items()}
    out_m = {}
    for mu in munis:
        u, parent = mu["id"], mu.get("cma")
        own_rent = hm["rents"]["csds"].get(inv_csd[u]) if u in inv_csd else None
        pm = market(parent) if parent else {"rent": None, "vacancy": None, "starts": None, "crime": None}
        rent = _rent(own_rent)
        out_m[u] = {
            "low_income": _li(li["csds"].get(u)),
            "rent": {**rent, "level": "csd"} if rent else ({**pm["rent"], "level": "cma"} if pm["rent"] else None),
            "vacancy": {**pm["vacancy"], "level": "cma"} if pm["vacancy"] else None,
            "starts": {**pm["starts"], "level": "cma"} if pm["starts"] else None,
            "crime": {**pm["crime"], "level": "cma"} if pm["crime"] else None,
            "health_region": _hr_block(mu["cd"], lex),
        }
    flag = cihi_enabled()
    doc = {
        "version": 1,
        "cihi": flag,
        "vintages": {
            "low_income": "Census 2021, income years 2020 and 2015 (98-10-0103)",
            "rent": f"CMHC Rental Market Survey, October {hm['rents']['years'][0]}–{hm['rents']['latest']} (34-10-0133)",
            "vacancy": f"CMHC Rental Market Survey, October {hm['vacancy']['years'][0]}–{hm['vacancy']['latest']} "
                       "(34-10-0127)",
            "starts": f"CMHC Starts and Completions Survey, {syears[0]}–{syears[-1]} (34-10-0154)",
            "crime": f"Uniform Crime Reporting Survey, {cyears[0]}–{crime['latest']} (35-10-0026)",
            "life_expectancy": f"Life expectancy {lex['le']['latest']} (13-10-0988); premature mortality "
                               f"{lex['mortality']['latest']} (13-10-0931); 2023 health regions",
            "finance": f"Canadian Government Finance Statistics, FY{gf['years'][0]}/"
                       f"{str(int(gf['years'][0]) + 1)[2:]}–FY{gf['latest']}/{str(int(gf['latest']) + 1)[2:]} "
                       f"(10-10-0017); {gf['latest']} preliminary, {int(gf['latest']) - 1} revised",
        },
        "notes": {
            "low_income": li["pandemic_flag"]["2020"],
            "rent": "Average rent, purpose-built row and apartment structures of 3+ units (not asking rents; excludes "
                    "condo and secondary rentals). 2011 geography codes mapped explicitly to 2021 (see crosswalk).",
            "starts": "Starts per 1,000 residents is computed here: starts ÷ StatCan July 1 CMA population estimate "
                      "(17-10-0148).",
            "crime": "Police-reported; CMAs follow police-service boundaries (approximately the 2021 CMA).",
            "health_region": "Health regions do not nest in municipalities: the region is found through an "
                             "approximate census division → health region lookup (2023 regions).",
            "finance": "GFS basis (not Public Accounts or budget figures). Fiscal year starting April 1 of the year "
                       "shown. Net debt = liabilities − financial assets (−net financial worth). Per-capita values "
                       "are computed here with StatCan July 1 population (17-10-0005).",
            "core_low_income": "Low income is published by municipality (CSD), not by CMA: a CMA shows its largest "
                               "municipality's value.",
        },
        "low_income": {"canada": _li(li["canada"]), "provinces": {u: _li(r) for u, r in li["provinces"].items()}},
        "regions": province_blocks(lex, gf, pe),
        "cities": out_c,
        "munis": out_m,
        "crosswalk": {"cma": xw["cma"], "csd": xw["csd"], "notes": xw["notes"], "unmatched": xw["unmatched"]},
    }
    write_web("living.json", doc)
    cpath = WEB_DATA / "cihi.json"
    if flag:
        write_web("cihi.json", cihi_doc())
        print("    CIHI flag ON: wrote cihi.json (not for redistribution; `package` strips it)")
    elif cpath.exists():
        cpath.unlink()
        print("    CIHI flag off: removed cihi.json")
    um = xw["unmatched"]
    print(f"    {len(out_c)} cities, {len(out_m)} municipalities; CMHC crosswalk: {len(xw['cma'])} CMA/CA + "
          f"{len(xw['csd'])} CSD codes matched, {len(um)} unmatched: "
          + "; ".join(f"{x['tier']} {x['code']} {x['name']}" for x in um))


def check(web_dir) -> list[tuple[str, str]]:
    from pathlib import Path

    path = Path(web_dir) / "living.json"
    if not path.exists():
        return [("NOTE", "living.json missing")]
    d = json.loads(path.read_text())
    out = []
    cihi_file = (Path(web_dir) / "cihi.json").exists()
    if d.get("cihi") != cihi_file:
        out.append(("FAIL", f"living.json cihi={d.get('cihi')} but cihi.json {'exists' if cihi_file else 'absent'}"))
    if cihi_file:
        c = json.loads((Path(web_dir) / "cihi.json").read_text())
        if "Canadian Institute for Health Information" not in c.get("attribution", "") or not c.get("licensors"):
            out.append(("FAIL", "cihi.json: CIHI attribution / licensor credit missing"))
        else:
            out.append(("NOTE", "cihi.json present (CIHI flag on): not for redistribution, package strips it"))
    for u, r in d.get("munis", {}).items():
        lo = (r.get("low_income") or {}).get("2020", {}).get("pct")
        if lo is not None and not 0 <= lo <= 100:
            out.append(("FAIL", f"living munis {u}: low income {lo} out of range"))
    n = lambda tier, k: sum(1 for r in d.get(tier, {}).values() if r.get(k))  # noqa: E731
    out.append(("PASS", f"living: cities rent {n('cities', 'rent')}, vacancy {n('cities', 'vacancy')}, starts "
                        f"{n('cities', 'starts')}, crime {n('cities', 'crime')}; munis low income "
                        f"{n('munis', 'low_income')}, health region {n('munis', 'health_region')}; provinces "
                        f"{len(d.get('regions', {}))}"))
    um = d.get("crosswalk", {}).get("unmatched", [])
    out.append(("NOTE", f"CMHC 2011→2021 crosswalk unmatched ({len(um)}): "
                        + ", ".join(f"{x['code']} {x['name'].split(',')[0]}" for x in um)))
    return out
