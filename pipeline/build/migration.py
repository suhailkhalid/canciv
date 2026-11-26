"""Migration 2021→2026: permanent and temporary residents, by year, province, CMA/CA and country.

Writes web/data/migration.json for the Migration advisor (web/js/ext/migration*.js).

Every series is a calendar year (PR admissions, permit and claim flows, IRCC) or a July 1 stock
(non-permanent residents, StatCan 17-10-0121), years 2021…2026. 2026 IRCC flows cover January–September
only (`partial`); `*_annualized` multiplies them by 12/9 and is labelled an estimate.

Avoiding double counting
------------------------
* PR admissions (IRCC) count every new permanent resident, including people who were already in Canada
  on a work or study permit or as asylum claimants (temporary→permanent "transitions"). A transition
  adds a PR admission and removes an NPR at the same moment: population does not change.
* So population change from international migration = Immigrants + net NPR (StatCan 17-10-0040), never
  PR admissions + NPR *inflows* (that counts each transition twice). We publish both components and say so.
* Permit counts (new study / IMP / TFWP permits, asylum claims) are flows of documents, not people:
  one person can hold several permits in a year, and a permit holder who later becomes PR is in both.
  They are never added to PR admissions or to the NPR stock here.
* The 2027 one-time measure (up to 200,000 in-Canada temporary residents to PR, Budget 2026) moves people
  already counted in the NPR stock; it is shown as a reference band, not as new arrivals.

ESTIMATED CMA-level NPR stock
-----------------------------
StatCan publishes the NPR stock only by province. For CMA/CA c in province p, year Y (July 1):
    raw_c(Y) = max(0, NPR_c(Census 2021) + Σ net NPR_c, 2021/22 … (Y-1)/Y   [17-10-0149])
    est_c(Y) = raw_c(Y) × stock_p(Y) / Σ_{areas in p, incl. the rest of p} raw(Y)
i.e. each area's share of its province's stock follows its Census 2021 NPR count plus its share of the
province's net NPR inflow since then, calibrated so the areas (plus the non-CMA rest) add up to the
province total. CAs (no Census place-of-birth table) start from population × the province's non-CMA NPR
rate. 17-10-0149 ends at 2024/25, so 2026 reuses the 2025 shares scaled to the 2026 province stock.
Cross-province CMAs are assigned to the province holding most of their 2021 population.
All of this is an ESTIMATE and labelled so in the file and the UI.
"""

from __future__ import annotations

import re

from ..core.store import load_interim, write_web

REQUIRES = ["ca_immigration", "ca_popest", "ca_cma", "ca_census2021"]
PRODUCES = ["migration.json"]

YEARS = list(range(2021, 2027))
PARTIAL_LAST_MONTHS = None  # set from the data (2026 months available)
TOP_N = 15

PROV = {"10": "Newfoundland and Labrador", "11": "Prince Edward Island", "12": "Nova Scotia", "13": "New Brunswick",
        "24": "Quebec", "35": "Ontario", "46": "Manitoba", "47": "Saskatchewan", "48": "Alberta",
        "59": "British Columbia", "60": "Yukon", "61": "Northwest Territories", "62": "Nunavut"}
PROV_ABBR = {"10": "NL", "11": "PE", "12": "NS", "13": "NB", "24": "QC", "35": "ON", "46": "MB", "47": "SK",
             "48": "AB", "59": "BC", "60": "YT", "61": "NT", "62": "NU"}

NPR_TYPES = {
    "total": "Total, non-permanent residents",
    "asylum": "Total, asylum claimants, protected persons and related groups",
    "work": "Work permit holders only",
    "study": "Study permit holders only",
    "work_study": "Work and study permit holders",
    "other": "Other",
}
NPR_LABELS = {
    "asylum": "Asylum claimants, protected persons & related",
    "work": "Work permit only",
    "study": "Study permit only",
    "work_study": "Work + study permits",
    "other": "Other permit holders & family",
}

# Levels Plans. Targets are the plan's headline PR admissions for that year (the plan tabled the autumn before).
LEVELS = {
    "pr_targets": {"2021": 401000, "2022": 431645, "2023": 465000, "2024": 485000, "2025": 395000, "2026": 380000,
                   "2027": 380000, "2028": 380000, "2029": 380000},
    "pr_range_2027_2029": [352500, 422000],
    "tr_arrivals_2027_2029": {"total": 370000, "workers": 220000, "imp": 170000, "tfwp": 50000, "students": 150000},
    "one_time_2027": {"max": 148000,
                      "label": "Up to ~148,000 in-Canada temporary residents to PR (official one-time measures: up to 33K workers + ~115K protected persons; "
                               "in addition to the 380,000 target). These people are already in Canada: they leave the NPR "
                               "stock as they become PR, so they add to PR admissions but not to population."},
    "otis_2026_2027": {"protected_persons": 115000, "workers": 33000,
                       "label": "One-time initiatives announced in the 2026-2028 plan (remaining admissions in 2026-2027)."},
    "npr_target_share": 0.05,
    "economic_share_2027": 0.644,
    "urls": [
        "https://www.canada.ca/en/immigration-refugees-citizenship/corporate/immigration-system/levels/supplementary-immigration-levels-2027-2029.html",
        "https://www.canada.ca/en/immigration-refugees-citizenship/news/2026/11/building-a-stronger-canada-through-a-well-managed-predictable-immigration-system.html",
        "https://www.canada.ca/en/immigration-refugees-citizenship/corporate/publications-manuals/annual-report-parliament-immigration-2026.html",
        "https://www.cicnews.com/2026/11/breaking-canada-announces-plans-for-up-to-622000-new-permanent-residents-in-2027-1182044.html",
    ],
    "note": "2021-2026 targets are the headline PR target of each year's Levels Plan; 2027-2029 from the 2027-2029 plan "
            "(tabled 2026-11-05; 2028-29 notional). The 200,000 figure is from Budget 2026 as reported by CIC News; "
            "IRCC's supplementary page describes the measure without a number.",
}

_COUNTRY_FIX = {
    "China, People's Republic of": "China", "Korea, Republic of": "South Korea",
    "Korea, People's Democratic Republic of": "North Korea", "United States of America": "United States",
    "United Kingdom and Overseas Territories": "United Kingdom", "Hong Kong SAR": "Hong Kong",
    "Iran, Islamic Republic of": "Iran", "Viet Nam": "Vietnam", "Taiwan Republic of China": "Taiwan",
    "Congo, Democratic Republic of the": "DR Congo", "Congo, Republic of the": "Congo",
}


def country(name: str) -> str:
    if name in _COUNTRY_FIX:
        return _COUNTRY_FIX[name]
    n = re.sub(r",\s*(the\s+)?((Federal|Islamic|Democratic|Arab|Socialist|United|Cooperative|Kingdom|"
               r"Plurinational|Bolivarian|Federative|Oriental|Hashemite|Union|People's)\s+)*(Republic|State|Kingdom|"
               r"Commonwealth|Union|Sultanate|Emirates)\b.*$", "", name).strip()
    return n or name


def _yearly(series: list, months: list[str]) -> dict[int, int | None]:
    out: dict[int, int | None] = {}
    for y in YEARS:
        vals = [series[i] for i, m in enumerate(months) if m.startswith(f"{y}-")]
        out[y] = sum(v or 0 for v in vals) if vals and any(v is not None for v in vals) else (0 if vals else None)
    return out


def _ylist(series, months):
    d = _yearly(series, months)
    return [d[y] for y in YEARS]


def _per1000(v, pop):
    return round(v / pop * 1000, 2) if v is not None and pop else None


def build() -> None:
    im = load_interim("ca_immigration")
    pe = load_interim("ca_popest")
    cma_meta = load_interim("ca_cma")["cma"]
    cen = load_interim("ca_census2021")
    months = im["months"]
    last = months[-1]
    n_last = sum(1 for m in months if m.startswith(f"{YEARS[-1]}-"))
    ann = 12 / n_last if n_last else None
    partial = n_last < 12

    def annualize(lst):
        if not partial or ann is None:
            return list(lst)
        return lst[:-1] + [round(lst[-1] * ann) if lst[-1] is not None else None]

    # population (July 1)
    ypr = pe["years_pr"]
    ycma = pe["years_cma"]

    def popser(arr, years):
        return [arr[years.index(y)] if y in years else (arr[years.index(max(years))] if years else None) for y in YEARS]

    pop_ca = popser(pe["canada"]["pop"], ypr)

    # NPR stock, July 1 of each year
    q = im["npr_stock"]["quarters"]
    qi = [q.index(f"{y}-07-01") if f"{y}-07-01" in q else None for y in YEARS]

    def npr(geo):
        g = im["npr_stock"]["by_geo"].get(geo) or {}
        out = {}
        for k, lbl in NPR_TYPES.items():
            s = g.get(lbl)
            out[k] = [s[i] if (s and i is not None) else None for i in qi]
        return out

    # 17-10-0040 components, Jul–Jun years ending July 1 of Y (2021/22 → 2022 …)
    iq = im["intl_migration"]["quarters"]

    def comp_jy(geo, comp):
        s = (im["intl_migration"]["by_geo"].get(geo) or {}).get(comp)
        out = []
        for y in YEARS:
            want = [f"{y-1}-07", f"{y-1}-10", f"{y}-01", f"{y}-04"]
            idx = [iq.index(w) for w in want if w in iq]
            out.append(sum((s[i] or 0) for i in idx) if s and len(idx) == 4 else None)
        return out

    def comp_cal(geo, comp):
        s = (im["intl_migration"]["by_geo"].get(geo) or {}).get(comp)
        out = []
        for y in YEARS:
            idx = [iq.index(f"{y}-{m}") for m in ("01", "04", "07", "10") if f"{y}-{m}" in iq]
            out.append(sum((s[i] or 0) for i in idx) if s and idx else None)
        return out, [len(idx) for idx in ([iq.index(f"{y}-{m}") for m in ("01", "04", "07", "10") if f"{y}-{m}" in iq] for y in YEARS)]

    pa, sp, wi, wt, asy = (im["pr_admissions"], im["study_permits"], im["work_permits_imp"], im["work_permits_tfwp"],
                           im["asylum_claimants"])

    # ---------- Canada
    can_npr = npr("01")
    imm_cal, imm_q = comp_cal("01", "Immigrants")
    netnpr_cal, _ = comp_cal("01", "Net non-permanent residents")
    canada = {
        "pop": pop_ca,
        "pr": [pa["by_year_canada"].get(str(y)) for y in YEARS],
        "npr": can_npr,
        "npr_share": [round(n / p, 4) if n and p else None for n, p in zip(can_npr["total"], pop_ca)],
        "study": [sum(v for v in col if v) for col in zip(*[_ylist(s, months) for s in sp["by_province"].values()])],
        "work_imp": [sum(v for v in col if v) for col in zip(*[_ylist(s, months) for s in wi["by_province"].values()])],
        "work_tfwp": [sum(v for v in col if v) for col in zip(*[_ylist(s, months) for s in wt["by_province"].values()])],
        "asylum": [sum(v for v in col if v) for col in zip(*[_ylist(s, months) for s in asy["by_province"].values()])],
        "immigrants_component": imm_cal, "net_npr_component": netnpr_cal, "component_quarters": imm_q,
    }
    canada["pr"] = [v if v is not None else 0 for v in canada["pr"]]
    canada["pr_annualized"] = annualize(canada["pr"])
    canada["pr_per_1000"] = [_per1000(v, p) for v, p in zip(canada["pr_annualized"], pop_ca)]

    # ---------- provinces
    provinces = {}
    for p, name in PROV.items():
        pop = popser(pe["provinces"][p]["pop"], ypr)
        n = npr(p)
        prs = _ylist(pa["by_province"].get(p, [0] * len(months)), months)
        provinces[p] = {
            "name": name, "abbr": PROV_ABBR[p], "pop": pop, "npr": n,
            "npr_share": [round(a / b, 4) if a and b else None for a, b in zip(n["total"], pop)],
            "pr": prs, "pr_per_1000": [_per1000(v, pp) for v, pp in zip(annualize(prs), pop)],
            "study": _ylist(sp["by_province"].get(p, []), months) if p in sp["by_province"] else None,
            "work_imp": _ylist(wi["by_province"].get(p, []), months) if p in wi["by_province"] else None,
            "work_tfwp": _ylist(wt["by_province"].get(p, []), months) if p in wt["by_province"] else None,
            "asylum": _ylist(asy["by_province"].get(p, []), months) if p in asy["by_province"] else None,
            "net_npr_jy": comp_jy(p, "Net non-permanent residents"),
            "immigrants_jy": comp_jy(p, "Immigrants"),
        }

    # ---------- CMAs: PR per 1,000 + estimated NPR stock
    cc = im["cma_components"]
    cyears = cc["years"]
    cpop = pe["cma"]
    cen_npr_prov = {p: (cen["pr"].get(p, {}).get("immigration") or {}).get("Non-permanent residents") for p in PROV}

    def home_prov(uid):
        m = cma_meta.get(uid) or {}
        tally: dict[str, int] = {}
        for csd, v in (m.get("csd_pop") or {}).items():
            tally[csd[:2]] = tally.get(csd[:2], 0) + (v or 0)
        return max(tally, key=lambda k: tally[k]) if tally else (m.get("provinces") or ["99"])[0]

    def cen_npr_cma(uid):
        pob = (cen["cma"].get(uid) or {}).get("place_of_birth") or {}
        tot = next((v for k, v in pob.items() if k.startswith("Total")), None)
        return (tot or {}).get("Non-permanent residents") if isinstance(tot, dict) else None

    cmas = {}
    for uid, meta in cma_meta.items():
        pp = popser(cpop[uid]["pop"], ycma) if uid in cpop else [None] * len(YEARS)
        prs = _ylist(pa["by_cma"].get(uid, [0] * len(months)), months)
        comps = cc["by_cma"].get(uid) or {}
        net = comps.get("Net non-permanent residents")
        net_by_end = {}
        for i, lab in enumerate(cyears):
            net_by_end[int(lab.split("/")[1])] = net[i] if net else None
        cmas[uid] = {
            "name": meta.get("name") or pa.get("cma_names", {}).get(uid), "type": meta.get("type"),
            "province": home_prov(uid), "provinces": meta.get("provinces"),
            "pop": pp, "pop_2026_is_2025": YEARS[-1] not in ycma,
            "pr": prs, "pr_per_1000": [_per1000(v, p) for v, p in zip(annualize(prs), pp)],
            "net_npr": [net_by_end.get(y) for y in YEARS],  # Jul (Y-1) – Jun Y; 2021 = 2020/21
            "imm_component": [None] * len(YEARS),
            "census_npr_2021": cen_npr_cma(uid),
        }
        im_c = comps.get("Immigrants")
        if im_c:
            d = {int(lab.split("/")[1]): im_c[i] for i, lab in enumerate(cyears)}
            cmas[uid]["imm_component"] = [d.get(y) for y in YEARS]

    # estimated NPR stock by CMA
    pop2021 = {uid: (c["pop"][0] or 0) for uid, c in cmas.items()}
    for p in PROV:
        members = [u for u, c in cmas.items() if c["province"] == p]
        if not members:
            continue
        stock = provinces[p]["npr"]["total"]
        cma_base = {u: cmas[u]["census_npr_2021"] for u in members if cmas[u]["census_npr_2021"] is not None}
        prov_base = cen_npr_prov.get(p) or sum(cma_base.values())
        prov_pop = provinces[p]["pop"][0] or 1
        rest_pop = prov_pop - sum(pop2021[u] for u in cma_base)
        rest_rate = max(0.0, (prov_base - sum(cma_base.values())) / rest_pop) if rest_pop > 0 else 0.0
        base = {u: (cma_base[u] if u in cma_base else pop2021[u] * rest_rate) for u in members}
        rest_base = max(0.0, prov_base - sum(base.values()))
        prov_net = provinces[p]["net_npr_jy"]
        for u in members:
            cmas[u]["npr_est_base"] = "census2021" if u in cma_base else "pop_x_rest_rate"
            cmas[u]["npr_est"] = [None] * len(YEARS)
        cum = {u: 0.0 for u in members}
        cum_rest = 0.0
        for i, y in enumerate(YEARS):
            if i > 0:
                have = all(cmas[u]["net_npr"][i] is not None for u in members)
                if have and prov_net[i] is not None:
                    for u in members:
                        cum[u] += cmas[u]["net_npr"][i]
                    cum_rest += prov_net[i] - sum(cmas[u]["net_npr"][i] for u in members)
                # else: no 17-10-0149 year (2025/26) → keep the previous shares
            raw = {u: max(0.0, base[u] + cum[u]) for u in members}
            rest = max(0.0, rest_base + cum_rest)
            tot = sum(raw.values()) + rest
            if not stock[i] or tot <= 0:
                continue
            f = stock[i] / tot
            for u in members:
                cmas[u]["npr_est"][i] = round(raw[u] * f)
            provinces[p].setdefault("npr_est_rest", [None] * len(YEARS))[i] = round(rest * f)
        for u in members:
            c = cmas[u]
            c["npr_est_share"] = [round(a / b, 4) if a is not None and b else None for a, b in zip(c["npr_est"], c["pop"])]

    # ---------- countries (national)
    def by_country(src):
        acc: dict[str, list] = {}
        for k, s in src.items():
            nm = country(k)
            ys = _ylist(s, months)
            if nm in acc:
                acc[nm] = [(a or 0) + (b or 0) for a, b in zip(acc[nm], ys)]
            else:
                acc[nm] = [v or 0 for v in ys]
        drop = {"Not stated", "Stateless", "Unknown", "Other"}
        acc = {k: v for k, v in acc.items() if k not in drop and not k.lower().startswith(("not stated", "unknown"))}
        keep = set()
        for i in range(len(YEARS)):
            keep |= set(sorted(acc, key=lambda k: -acc[k][i])[:10])
        keep |= set(sorted(acc, key=lambda k: -sum(acc[k]))[:TOP_N])
        tot = [sum(v[i] for v in acc.values()) for i in range(len(YEARS))]
        rows = sorted(keep, key=lambda k: -sum(acc[k]))
        return {"total": tot, "rows": {k: acc[k] for k in rows},
                "rank": [sorted(acc, key=lambda k: -acc[k][i])[:10] for i in range(len(YEARS))]}

    countries = {
        "pr": by_country(pa["by_citizenship"]),
        "study": by_country(sp["by_citizenship"]),
        "work_imp": by_country(wi["by_citizenship"]),
    }

    doc = {
        "version": 1,
        "years": YEARS,
        "partial": {"year": YEARS[-1], "months": n_last, "through": last} if partial else None,
        "vintage": f"IRCC open data monthly to {last}; StatCan 17-10-0121 NPR stock to "
                   f"{q[-1]}; 17-10-0149 CMA components to {cyears[-1]}; population estimates July 1",
        "sources": ["ca_immigration", "ca_popest", "ca_census2021", "ca_cma"],
        "npr_types": NPR_LABELS,
        "levels": LEVELS,
        "canada": canada,
        "provinces": provinces,
        "cmas": cmas,
        "countries": countries,
        "notes": {
            "pr": "Permanent resident admissions (IRCC, by month of admission, rounded to 5, preliminary). Include "
                  "people who were already in Canada as temporary residents: a transition is a PR admission AND an "
                  "NPR exit, so it does not add to population.",
            "pr_2026": f"2026 = January–{['', 'January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][n_last]} only; per-1,000 rates and the plan comparison use 2026 × 12/{n_last} (ESTIMATE, annualized)." if partial else "",
            "pr_per_1000": "PR admissions per 1,000 residents (July 1 population estimate). CMA 2026 rates use the 2025 "
                           "population (latest CMA estimate) and annualized Jan–Sep admissions: ESTIMATE.",
            "npr": "Non-permanent residents on July 1 (StatCan 17-10-0121, an estimate itself): permit holders, their "
                   "families, asylum claimants and protected persons. Province is the finest level StatCan publishes.",
            "npr_est": "ESTIMATED CMA/CA NPR stock: province stock × the area's share (Census 2021 NPR count + cumulative "
                       "net NPR from 17-10-0149, CAs from population × the province's non-CMA rate), calibrated to the "
                       "province total. 2026 reuses 2025 shares (17-10-0149 ends 2024/25). Not an official figure.",
            "permits": "New study permits, IMP and TFWP work permits and asylum claims are FLOWS of documents by "
                       "effective month (a person can hold several, extensions and in-Canada changes included). "
                       "They are not people-counts and are never added to PR admissions or the NPR stock.",
            "double_count": "Population change from international migration = Immigrants + net NPR (17-10-0040). "
                            "Adding PR admissions to NPR inflows double-counts every temporary→permanent transition.",
            "countries": "Country of citizenship, national only (IRCC publishes no country × CMA table). Asylum claims "
                         "by country are not included.",
        },
    }
    write_web("migration.json", doc)
    print(f"    migration.json: {len(cmas)} CMA/CA, {len(provinces)} provinces, years {YEARS[0]}–{YEARS[-1]}"
          f"{' (2026 partial)' if partial else ''}")


def check(web_dir) -> list[tuple[str, str]]:
    import json
    p = web_dir / "migration.json"
    if not p.exists():
        return [("NOTE", "migration.json missing (optional)")]
    d = json.loads(p.read_text())
    out = []
    ny = len(d["years"])
    bad = [k for k, v in d["provinces"].items() if len(v["pr"]) != ny]
    out.append(("FAIL" if bad else "PASS", f"province series length {ny}" + (f" bad: {bad}" if bad else "")))
    if len(d["cmas"]) != 152:
        out.append(("WARN", f"{len(d['cmas'])} CMA/CA, expected 152"))
    else:
        out.append(("PASS", "152 CMA/CA"))
    # estimated CMA stock never exceeds the province stock
    over = []
    for i, y in enumerate(d["years"]):
        for p, pv in d["provinces"].items():
            s = pv["npr"]["total"][i]
            tot = sum((c["npr_est"][i] or 0) for c in d["cmas"].values() if c["province"] == p and c.get("npr_est"))
            if s and tot > s * 1.001:
                over.append(f"{p}/{y}")
    out.append(("FAIL" if over else "PASS", "estimated CMA NPR ≤ province stock" + (f": {over[:5]}" if over else "")))
    can = d["canada"]["npr"]["total"]
    sm = [sum(pv["npr"]["total"][i] or 0 for pv in d["provinces"].values()) for i in range(ny)]
    off = [y for y, a, b in zip(d["years"], can, sm) if a and abs(a - b) / a > 0.01]
    out.append(("WARN" if off else "PASS", "province NPR stocks sum to Canada" + (f" (off: {off})" if off else "")))
    return out
