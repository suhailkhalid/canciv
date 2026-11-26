"""Play mode: provincial exposure of US tariff / trade shocks, by sector → web/data/sim/exposure.json.

Spec: research/08_sim_spec.md §C; research/legislation/README.md P0 4b (T4: provinces got 0 GDP/unemployment under tariff
shocks). The engine scales a national tariff/counter-tariff GDP shock to province p by

    expo_p = Σ_s w_s · share_{p,s}  /  Σ_q gdp_share_q · Σ_s w_s · share_{q,s}

so the GDP-weighted mean of expo_p is exactly 1 (the national shock is preserved; only its geography changes).

* share_{p,s}  SOURCED: sector s's share of province p's GDP at basic prices, StatCan 36-10-0402 (current $, latest year in
               data/interim/ca_gdp_prov.json). Sectors are NAICS lines that face distinct US measures.
* w_s          ASSUMED: relative tariff intensity of each sector (other manufacturing = 1), with a [lo, hi] range, keyed to
               the 2025–26 US measures (Section 232 autos 25%, steel/aluminum 50%, lumber AD/CVD + 232, energy 10% with
               CUSMA-compliant goods exempt). Not estimated; flagged ASSUMED everywhere.

Limitation (recorded in the file): provincial exports to the US (StatCan 12-10-0011) are not ingested, so exposure is
GDP-composition based, not export-destination based.
"""

from __future__ import annotations

from ..core.store import load_interim, write_web

REQUIRES = ["ca_gdp_prov"]
PRODUCES = ["sim/exposure.json"]

PROVS = ["10", "11", "12", "13", "24", "35", "46", "47", "48", "59", "60", "61", "62"]
URL_GDP = "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3610040201"
URL_232 = "https://www.federalregister.gov/documents/2025/06/09/2025-10524/adjusting-imports-of-aluminum-and-steel-into-the-united-states"
URL_AUTO = "https://www.federalregister.gov/documents/2025/03/28/2025-05529/adjusting-imports-of-automobiles-and-autoparts-into-the-united-states"
URL_BOC = "https://www.bankofcanada.ca/publications/mpr/mpr-2025-04-16/"

# id, label, NAICS lines (sum), lines subtracted, w, [lo, hi], note
SECTORS = [
    ("autos", "Motor vehicles and parts", ["336Y"], [], 4.0, [2.5, 5.0], "US Section 232 25% on non-US content of autos/parts (2025)", URL_AUTO),
    ("metals", "Primary metals (steel, aluminum)", ["331"], [], 4.0, [3.0, 5.0], "US Section 232 50% on steel and aluminum (June 2025)", URL_232),
    ("wood", "Wood products (lumber)", ["321"], [], 2.0, [1.0, 3.0], "softwood AD/CVD duties plus Section 232 on lumber", URL_BOC),
    ("mfg_other", "Other manufacturing", ["31-33"], ["336Y", "331", "321"], 1.0, [0.5, 1.5], "reference sector; mostly CUSMA-exempt goods", URL_BOC),
    ("oil_gas", "Oil and gas extraction", ["211"], [], 0.3, [0.0, 0.6], "10% energy tariff, CUSMA-compliant energy exempt", URL_BOC),
    ("mining", "Mining except oil and gas", ["21"], ["211"], 0.5, [0.2, 0.8], "metals/potash: partial exposure", URL_BOC),
    ("agri", "Agriculture, forestry, fishing", ["11"], [], 0.5, [0.2, 0.8], "partial exposure; mostly CUSMA-exempt", URL_BOC),
]


def build() -> None:
    g = load_interim("ca_gdp_prov")
    g = g.get("data", g)
    cur, yr = g["current"], g["year_current"]
    share, raw = {}, {}
    for p in PROVS:
        row = cur[p]
        tot = row["T001"]
        share[p] = {}
        for sid, _lab, plus, minus, *_ in SECTORS:
            v = sum(row.get(k, 0.0) or 0.0 for k in plus) - sum(row.get(k, 0.0) or 0.0 for k in minus)
            share[p][sid] = round(max(0.0, v) / tot, 5)
    gw = {p: cur[p]["T001"] for p in PROVS}
    gs = sum(gw.values())
    W = {s[0]: s[4] for s in SECTORS}
    for p in PROVS:
        raw[p] = sum(W[s] * share[p][s] for s in W)
    mean = sum(gw[p] / gs * raw[p] for p in PROVS)
    expo = {p: round(raw[p] / mean, 4) for p in PROVS}
    contrib = {p: {s: round(W[s] * share[p][s] / mean, 4) for s in W} for p in PROVS}
    out = {
        "version": 1,
        "as_of": f"StatCan 36-10-0402, {yr} current-dollar GDP at basic prices by industry",
        "method": "expo_p = Σ_s w_s·share_ps normalised so the GDP-weighted mean is 1; national shock preserved, geography changes",
        "status": "share SOURCED (36-10-0402); sector weights w ASSUMED (ranges given)",
        "url": URL_GDP,
        "sectors": [{"id": s[0], "label": s[1], "naics": s[2], "minus": s[3], "w": s[4], "range": s[5], "status": "ASSUMED",
                     "note": s[6], "url": s[7]} for s in SECTORS],
        "gdp_share_by_sector": share,
        "contrib": contrib,
        "tariff_exposure": expo,
        "limitations": ["Provincial exports to the US (StatCan 12-10-0011) not ingested: exposure is GDP-composition based.",
                        "Sector weights are relative tariff intensities (ASSUMED), not estimated elasticities."],
    }
    write_web("sim/exposure.json", out)


def check(web_dir) -> list[tuple[str, str]]:
    import json
    f = web_dir / "sim" / "exposure.json"
    if not f.exists():
        return [("NOTE", "sim/exposure.json not built")]
    d = json.loads(f.read_text())
    ok = set(d["tariff_exposure"]) == set(PROVS) and all(s["status"] == "ASSUMED" and s["range"][0] <= s["w"] <= s["range"][1] for s in d["sectors"])
    return [("PASS" if ok else "FAIL", f"sim exposure: {len(d['sectors'])} sectors × {len(d['tariff_exposure'])} provinces, weights ASSUMED with ranges")]
