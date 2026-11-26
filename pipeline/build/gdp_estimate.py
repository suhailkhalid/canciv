"""Sub-provincial GDP by industry: an ESTIMATE (research/interim/gdp_method.md).

Statistics Canada publishes GDP by industry only for provinces, and total GDP only for 41 CMAs (2022). This builder
shares each province × sector control (ca_gdp_prov `nominal_est`, 2024 current $, basic prices, itself an estimate)
out to census subdivisions with an employment key, then rakes (IPF) the CSD values so that every published CMA
(grown to 2024 with its province's GDP growth) and each province's non-CMA residual match, while every province ×
sector total stays exact.

Employment key per province p and sector j: E = α·(business-count share) + (1−α)·(census residence share), α = 0.5,
α = 0 for agriculture (11), mining/oil & gas (21) and public administration (91); real estate (53) mixes in 60%
population share (imputed owner-occupied rent).

Writes the `_gdp_est` interim: CAD by sector for every CMA/CA (`cma`), census division (`cd`), province and the nation,
the 183 municipality-tier CSDs (`csd`, see build/municipalities.py), plus diagnostics (pre/post calibration error per CMA target, IPF iterations).
"""

from __future__ import annotations

from ..core.store import load_interim, save_interim

REQUIRES = ["ca_gdp_prov", "ca_gdp_cma", "ca_census_industry", "ca_business_counts", "ca_cma", "ca_gazetteer",
            "ca_census2021"]
PRODUCES = ["_gdp_est"]

ALPHA_DEFAULT = 0.5
ALPHA = {"11": 0.0, "21": 0.0, "91": 0.0}
REAL_ESTATE_POP = 0.6
MAX_ITER, TOL = 50, 0.001

ALMANAC = (
    "GDP below the province level is an estimate. Statistics Canada's GDP by industry for each province (2021 in "
    "current dollars, carried to 2024 with real growth and provincial prices) is shared out to municipalities in "
    "proportion to an employment estimate: Census 2021 workers by industry blended with business counts. The result "
    "is then adjusted so that each metro matches Statistics Canada's published metro GDP (2022, grown to 2024). "
    "Mining and oil and gas output is placed where the workers live, not at the mine or well. Values are GDP at "
    "basic prices (taxes less subsidies on products are not attributed to industries)."
)


def estimate() -> dict:
    prov = load_interim("ca_gdp_prov")
    cmag = load_interim("ca_gdp_cma")
    cind = load_interim("ca_census_industry")
    bc = load_interim("ca_business_counts")["est_emp"]["csds"]
    cma = load_interim("ca_cma")
    gaz = load_interim("ca_gazetteer")["csd"]
    sectors = list(prov["sectors"])
    G = {p: {j: float(prov["nominal_est"][p].get(j) or 0.0) for j in sectors} for p in prov["nominal_est"]}
    Gt = {p: float(prov["nominal_est"][p].get("T001") or sum(G[p].values())) for p in G}
    csds = sorted(cind["csds"])
    pr_of = {c: c[:2] for c in csds}

    # Step 1-2: employment key and the first allocation.
    gdp: dict[str, dict[str, float]] = {c: {} for c in csds}
    for p in G:
        mine = [c for c in csds if pr_of[c] == p]
        popsum = sum((gaz.get(c) or {}).get("pop2021") or 0 for c in mine)
        for j in sectors:
            C = {c: float(cind["csds"][c].get(j) or 0) for c in mine}
            B = {c: float((bc.get(c) or {}).get(j) or 0) for c in mine}
            sc, sb = sum(C.values()), sum(B.values())
            a = ALPHA.get(j, ALPHA_DEFAULT)
            if sc == 0:
                a = 1.0
            if sb == 0:
                a = 0.0
            for c in mine:
                e = a * (B[c] / sb if sb else 0) + (1 - a) * (C[c] / sc if sc else 0)
                if j == "53" and popsum:
                    e = REAL_ESTATE_POP * ((gaz.get(c) or {}).get("pop2021") or 0) / popsum + (1 - REAL_ESTATE_POP) * e
                gdp[c][j] = G[p][j] * e

    # Step 3: targets and areas.
    T: dict[str, float] = {}
    for m, rec in cmag["cmas"].items():
        parts = cmag.get("cma_parts", {}).get(m)
        if parts:
            for p, v in parts.items():
                T[f"{m}_{p}"] = v * Gt[p] / cmag["provinces"][p]
        else:
            p = rec["pruid"]
            T[m] = rec["gdp"] * Gt[p] / cmag["provinces"][p]
    csd_to_cma = cma["csd_to_cma"]
    area = {}
    for c in csds:
        m = csd_to_cma.get(c)
        key = f"{m}_{pr_of[c]}" if m in cmag.get("cma_parts", {}) else m
        area[c] = key if key in T else f"r{pr_of[c]}"
    for p in G:
        T[f"r{p}"] = sum(G[p].values()) - sum(v for k, v in T.items() if not k.startswith("r") and _area_pr(k, cmag) == p)
    members: dict[str, list[str]] = {}
    for c in csds:
        members.setdefault(area[c], []).append(c)

    def area_total(a):
        return sum(sum(gdp[c].values()) for c in members.get(a, []))

    pre = {a: round(area_total(a) / T[a] - 1, 4) for a in T if not a.startswith("r") and T[a]}
    iters, err = 0, 1.0
    while iters < MAX_ITER:
        iters += 1
        for a, cs in members.items():
            tot = area_total(a)
            if tot > 0 and T.get(a, 0) > 0:
                f = T[a] / tot
                for c in cs:
                    for j in gdp[c]:
                        gdp[c][j] *= f
        for p in G:
            mine = [c for c in csds if pr_of[c] == p]
            for j in sectors:
                s = sum(gdp[c][j] for c in mine)
                if s > 0:
                    f = G[p][j] / s
                    for c in mine:
                        gdp[c][j] *= f
        err = max(abs(area_total(a) / T[a] - 1) for a in T if T[a] > 0 and members.get(a))
        if err < TOL:
            break
    post = {a: round(area_total(a) / T[a] - 1, 5) for a in pre}

    # Step 4: aggregate.
    def agg(groups: dict[str, list[str]]) -> dict:
        out = {}
        for k, cs in groups.items():
            by = {j: round(sum(gdp[c].get(j, 0) for c in cs)) for j in sectors}
            out[k] = {"total": sum(by.values()), "by": by}
        return out

    cd_groups: dict[str, list[str]] = {}
    for c in csds:
        cd_groups.setdefault(c[:4], []).append(c)
    cma_groups = {m: [c for c in rec["csds"] if c in gdp] for m, rec in cma["cma"].items()}
    pr_out = {p: {"total": round(sum(G[p].values())), "by": {j: round(G[p][j]) for j in sectors}} for p in G}
    nat_by = {j: round(sum(G[p][j] for p in G)) for j in sectors}
    calibrated = sorted({a.split("_")[0] for a in T if not a.startswith("r")})
    # The municipality tier (ca_census2021 csd_meta, 183 CSDs): their own CSD values before roll-up (ESTIMATE).
    tier = sorted(load_interim("ca_census2021").get("csd_meta") or {})
    csd_out = agg({c: [c] for c in tier if c in gdp})
    return {
        "year": prov["year_chained"],
        "unit": "cad",
        "prices": "basic prices, current dollars",
        "sectors": sectors,
        "cma": agg(cma_groups),
        "cd": agg(cd_groups),
        "csd": csd_out,
        "provinces": pr_out,
        "nation": {"total": sum(nat_by.values()), "by": nat_by},
        "calibrated_cmas": calibrated,
        "targets": {a: round(v) for a, v in T.items()},
        "pre_error": pre,
        "post_error": post,
        "iterations": iters,
        "max_error": round(err, 6),
        "almanac": ALMANAC,
    }


def _area_pr(key: str, cmag: dict) -> str:
    if "_" in key:
        return key.split("_")[1]
    return cmag["cmas"][key]["pruid"]


def build() -> None:
    out = estimate()
    bad = {a: e for a, e in out["pre_error"].items() if abs(e) > 0.30}
    print(f"    GDP estimate {out['year']}: nation {out['nation']['total'] / 1e12:.3f} T CAD (basic prices); "
          f"{len(out['calibrated_cmas'])} CMAs calibrated, IPF {out['iterations']} iterations, max error {out['max_error']:.2%}")
    if bad:
        print(f"    WARN uncalibrated error > 30% for {len(bad)} targets: {bad}")
    neg = {a: v for a, v in out["targets"].items() if v < 0}
    if neg:
        print(f"    WARN negative residual targets: {neg}")
    save_interim("_gdp_est", out, vintage=f"ESTIMATE: canciv GDP by industry {out['year']} (gdp_method.md)")
