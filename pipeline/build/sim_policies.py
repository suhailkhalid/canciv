"""Play mode: policies as objects → web/data/sim/policies.json (README P0 4c, P1 items 5–8).

A *policy object* is a real instrument (bill, regulation, budget, program, plan, agreement, by-law) with a legislative
stage, dates, the levers/channels it moves, a lag curve, a delivery rate, a reversal risk and passage odds by stage. The
engine (web/js/sim/engine.js: applyPolicy / policyOutcome) applies a policy through its levers from its in-force year,
scaled by the lag curve and delivery rate; Monte Carlo samples passage (stage odds), delivery and reversal.

Kinds
* ``backing``  the object behind an existing lever's *current* setting. It is already inside the official baseline, so
               applying it changes nothing (status quo = zero Δ); it exists to show stage, dates and sources.
* ``pending``  a proposal / hypothetical / not-yet-modelled law: applying it moves levers or channels vs the baseline.
* ``event``    a real decision the model cannot quantify (non-numeric, or no data for that place): shown on the timeline
               ribbon with its stage; zero numeric effect, said so in plain words.

Passage base rates are SOURCED from research/policies/passage_rates.json (2026-11-26), computed from LEGISinfo bill JSON
(https://www.parl.ca/legisinfo/en/bills/json?parlsession=S): government bills excluding Appropriation Acts, completed
sessions only, pooled — majority 41-1 + 41-2 + 42-1, minority 43-1 + 43-2 + 44-1. P(Royal Assent | bill has passed
stage s) = assented / reached-s, with Wilson 95% intervals as the Monte-Carlo range. The two duration modifiers
(introduced_last_12m, stalled_2nd_over_1y) are not in that file and keep the earlier 41-2/42-1 vs 43-2/44-1 counts
(research/legislation/P1_policies.md §Base rates). Ontario government-bill rates come from the same file (ola.org). The current 45th Parliament is a majority since the April 2026 by-elections (CBC, 2026-04-14), so federal bills use
the majority table. Provincial and municipal adoption odds have no comparable public dataset: ASSUMED with ranges.

Every date/stage below was re-checked on 2026-11-26 against an official page where one is cited with ``verified: True``;
rows marked ``verified: False`` come from the research tables and are shown as "unverified" in the UI.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.store import write_web

REQUIRES: list[str] = []
PRODUCES = ["sim/policies.json"]
AS_OF = "2026-11-26"

STAGES = ["announced", "introduced", "2nd", "committee", "3rd", "senate", "assent", "in_force", "repealed", "died"]
INSTRUMENTS = ["bill", "regulation", "budget", "program", "plan", "agreement", "bylaw"]
KINDS = ["backing", "pending", "event"]
LEGIS = "https://www.parl.ca/legisinfo/en/bills/json?parlsession={}"

# ---------------------------------------------------------------- passage base rates (LEGISinfo government bills)
# [assented, reached] per "has passed" milestone, pooled by government type. Recomputed from the four session JSON files.
PASSAGE_SRC = "research/policies/passage_rates.json (pooled, excluding Appropriation Acts, completed sessions)"
COUNTS = {
    "majority": {"sessions": ["41-1", "41-2", "42-1"], "first_reading": [170, 226], "second_reading": [170, 183],
                 "third_reading": [170, 177], "second_chamber": [170, 173],
                 # duration modifiers: earlier P1 counts (41-2, 42-1 only, all government bills)
                 "introduced_last_12m": [36, 58], "stalled_2nd_over_1y": [3, 39]},
    "minority": {"sessions": ["43-1", "43-2", "44-1"], "first_reading": [73, 125], "second_reading": [73, 92],
                 "third_reading": [73, 85], "second_chamber": [73, 77],
                 "introduced_last_12m": [33, 62], "stalled_2nd_over_1y": [2, 31]},
}
# Ontario government bills, completed PC-majority sessions with ola.org status data (P42-S2 13/14, P43-S1 49/56)
ON_COUNTS = {"share_ra": [62, 70], "reached_3rd": [62, 62], "sessions": ["42-2", "43-1"]}
# Days from first reading to Royal Assent for assented government bills (median; share within 365 days)
ASSENT_LAG = {"41-2": [136, 0.754], "42-1": [209, 0.625], "43-2": [60, 1.0], "44-1": [56, 0.794]}
# Which milestone a bill *currently at* stage s has already passed
STAGE_MILESTONE = {"introduced": "first_reading", "2nd": "first_reading", "committee": "second_reading",
                   "3rd": "second_reading", "senate": "third_reading"}


def wilson(a: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [0.0, 1.0]
    p = a / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 3), round(min(1.0, c + h), 3)]


def base_rates() -> dict:
    out = {}
    for gov, c in COUNTS.items():
        rows = {}
        for k, v in c.items():
            if k == "sessions":
                continue
            a, n = v
            rows[k] = {"p": round(a / n, 3), "range": wilson(a, n), "assented": a, "n": n}
        by_stage = {s: rows[m] for s, m in STAGE_MILESTONE.items()}
        out[gov] = {"sessions": c["sessions"], "milestones": rows, "by_stage": by_stage,
                    "urls": [LEGIS.format(s) for s in c["sessions"]]}
    return {
        "federal_gov_bill": out,
        "assent_lag_days": {s: {"median": v[0], "share_within_365": v[1], "url": LEGIS.format(s)} for s, v in ASSENT_LAG.items()},
        "current_federal_government": {"type": "majority", "since": "2026-04-13", "seats": 174,
                                       "url": "https://cbc.ca/news/politics/livestory/byelections-terrebonne-university-rosedale-scarborough-southwest-9.7162168",
                                       "verified": True, "note": "Liberal majority after three by-election wins; Parliament 45-1."},
        "status": "SOURCED",
        "source_file": PASSAGE_SRC,
        "method": "P(Royal Assent | bill has passed milestone) = assented ÷ reached, government bills (House + Senate Government "
                  "Bill types, Appropriation Acts excluded) per LEGISinfo session JSON, pooled over completed sessions "
                  "(research/policies/passage_rates.json); ranges are Wilson 95% intervals. 'stalled_2nd_over_1y' = bills not "
                  "past second reading 365 days after first reading (includes sessions that ended earlier, so it is a lower bound).",
        "provincial_gov_bill": {"p": round(ON_COUNTS["share_ra"][0] / ON_COUNTS["share_ra"][1], 3),
                                "range": wilson(*ON_COUNTS["share_ra"]), "status": "SOURCED",
                                "assented": ON_COUNTS["share_ra"][0], "n": ON_COUNTS["share_ra"][1],
                                "reached_3rd": {"p": 1.0, "assented": 62, "n": 62},
                                "note": "Ontario PC-majority government bills reaching Royal Assent, completed sessions P42-S2 "
                                        "(13/14) + P43-S1 (49/56) = 62/70; every bill that reached third reading passed. "
                                        "ola.org status tables via research/policies/passage_rates.json (P43-S1 slightly "
                                        "under-estimated: 10 bills had no status data).",
                                "urls": ["https://www.ola.org/en/legislative-business/bills/parliament-42/session-2",
                                         "https://www.ola.org/en/legislative-business/bills/parliament-43/session-1"]},
        "municipal_budget": {"p": 0.97, "range": [0.9, 1.0], "status": "ASSUMED",
                             "note": "Councils adopt the tabled budget, usually with amendments; the rate is rarely changed by "
                                     "more than a few tenths of a point."},
    }


# ---------------------------------------------------------------- helpers
def src(url, title, verified=True, note=None):
    s = {"url": url, "title": title, "verified": verified, "as_of": AS_OF}
    if note:
        s["note"] = note
    return s


def dates(**kw):
    d = {k: None for k in ["announced", "introduced", "assent", "in_force", "repealed"]}
    d.update(kw)
    return d


def par(value, rng, status, basis, url=None):
    o = {"value": value, "range": rng, "status": status, "basis": basis}
    if url:
        o["url"] = url
    return o


NO_REVERSAL = par(0.0, [0.0, 0.0], "ASSUMED", "not sampled (status quo / event)")
LEVELS_URL = "https://www.canada.ca/en/immigration-refugees-citizenship/corporate/transparency/committees/cimm-oct-30-2025/admissions-category-year.html"
AR2026 = "https://www.canada.ca/en/immigration-refugees-citizenship/corporate/publications-manuals/annual-report-parliament-immigration-2026.html"
LEVELS_2027 = "https://www.canada.ca/en/immigration-refugees-citizenship/news/2026/11/building-a-stronger-canada-through-a-well-managed-predictable-immigration-system.html"
# Levels Plan delivery = admissions ÷ target, 2014–2025 excluding 2020 (pandemic): min 0.955 (2017), max 1.035 (2018)
LEVELS_DELIVERY = par(1.0, [0.955, 1.035], "SOURCED", "IRCC admissions ÷ Levels Plan target 2014–2025 (excl. 2020): "
                      "0.955–1.035, mean ≈1.00 (see scorecard 'levels')", LEVELS_URL)


def fed_bill_odds(note=""):
    return {"table": "federal_gov_bill", "government": "majority", "note": note}


def policies() -> list[dict]:
    P = []
    # ------------------------------------------------------------ backing objects (current lever settings)
    P.append({"id": "fed-levels-2027-29", "kind": "backing", "jurisdiction": "federal", "instrument": "plan", "role": "pm",
              "title": "2027–2029 Immigration Levels Plan (380K PR, 370K TR arrivals per year)", "stage": "assent",
              "dates": dates(announced="2026-11-05", assent="2026-11-05", in_force="2027-01-01"),
              "backs": ["L1", "L2"], "levers_affected": [{"lever": "L1", "value": 380000}, {"lever": "L2", "value": 370000}],
              "magnitude": {"value": 380000, "unit": "PR admissions/yr", "text": "380,000 PR and 370,000 new TR arrivals in each of 2027–2029"},
              "lag_curve": {"0": 1.0}, "delivery_rate": LEVELS_DELIVERY, "reversal_risk": NO_REVERSAL,
              "passage_prob_by_stage": {"explicit": {"assent": 1.0}, "note": "A Levels Plan is tabled under IRPA s.94; no vote."},
              "sources": [src(LEVELS_2027, "IRCC news release, 2027–2029 Levels Plan (2026-11)")]})
    P.append({"id": "fed-c4", "kind": "backing", "jurisdiction": "federal", "instrument": "bill", "role": "pm",
              "title": "Bill C-4 — first-time-buyer GST rebate (S.C. 2026, c. 2)", "stage": "in_force",
              "dates": dates(introduced="2025-06-05", assent="2026-03-12", in_force="2026-03-12"),
              "backs": ["L4"], "levers_affected": [{"lever": "L4", "value": "1m"}],
              "magnitude": {"value": 1.0, "unit": "$M price cap", "text": "Full GST rebate on new homes ≤ $1M, phased out to $1.5M"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "SOURCED", "tax measure: automatic once law"),
              "reversal_risk": NO_REVERSAL, "passage_prob_by_stage": fed_bill_odds(),
              "sources": [src("https://parl.ca/legisinfo/en/bill/45-1/c-4", "LEGISinfo C-4 (Royal Assent 2026-03-12)")]})
    P.append({"id": "fed-c14", "kind": "backing", "jurisdiction": "federal", "instrument": "bill", "role": "pm",
              "title": "Bill C-14 — Bail and Sentencing Reform Act", "stage": "in_force",
              "dates": dates(introduced="2025-10-23", assent="2026-06-15", in_force="2026-07-15"),
              "backs": ["csi"], "levers_affected": [],
              "magnitude": {"value": 0, "unit": "CSI Δ", "text": "No defensible numeric effect on the Crime Severity Index yet; shown as an event"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "SOURCED", "law in force"),
              "reversal_risk": NO_REVERSAL, "passage_prob_by_stage": fed_bill_odds(),
              "sources": [src("https://parl.ca/legisinfo/en/bill/45-1/c-14", "LEGISinfo C-14 (Royal Assent 2026-06-15)"),
                          src("https://www.canada.ca/en/department-justice/news/2026/06/canadas-sweeping-bail-and-sentencing-reforms-become-law.html",
                              "Justice Canada release: in force 2026-07-15")]})
    P.append({"id": "fed-bch", "kind": "backing", "jurisdiction": "federal", "instrument": "bill", "role": "pm",
              "title": "Bill C-20 — Build Canada Homes Act (agency launched 2025-09-14; Budget 2025 funding via C-15)", "stage": "assent",
              "dates": dates(announced="2025-09-14", introduced="2026-02-05", assent="2026-06-18"),
              "in_force_note": "C-20 in-force date not confirmed (LEGISinfo shows Royal Assent 2026-06-18); the agency has operated since 2025-09-14",
              "backs": ["L3"], "levers_affected": [{"lever": "L3", "value": 1.46}],
              "magnitude": {"value": 13, "unit": "$B over 5 yrs", "text": "$13B over 5 years (cash, incl. loans); $1.46B/yr accrual used as the lever's current value"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "ASSUMED", "already in the baseline"),
              "reversal_risk": NO_REVERSAL, "passage_prob_by_stage": fed_bill_odds(),
              "sources": [src("https://www.parl.ca/legisinfo/en/bill/45-1/c-20", "LEGISinfo C-20 Build Canada Homes Act (Royal Assent 2026-06-18)"),
                          src("https://parl.ca/legisinfo/en/bill/45-1/c-15", "LEGISinfo C-15 Budget 2025 Implementation Act No. 1 (Royal Assent 2026-03-26)"),
                          src("https://www.pm.gc.ca/en/news/news-releases/2025/09/14/prime-minister-carney-launches-build-canada-homes", "PMO: Build Canada Homes launch 2025-09-14")]})
    P.append({"id": "fed-surtax-2026", "kind": "backing", "jurisdiction": "federal", "instrument": "regulation", "role": "pm",
              "title": "United States Surtax Order (2026), SOR/2026-186 — counter-tariffs", "stage": "in_force",
              "dates": dates(announced="2026-08-25", in_force="2026-09-08"),
              "backs": ["L5"], "levers_affected": [{"lever": "L5", "value": "current"}],
              "magnitude": {"value": 27.6, "unit": "$B of US goods", "text": "Surtax on $27.6B of US goods from 2026-09-08 plus earlier steel/aluminum/auto measures"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "SOURCED", "regulation in force"),
              "reversal_risk": NO_REVERSAL, "passage_prob_by_stage": {"explicit": {"in_force": 1.0}, "note": "Order in council; no vote."},
              "sources": [src("https://gazette.gc.ca/rp-pr/p2/2026/2026-09-23/html/sor-dors186-eng.html", "Canada Gazette II, SOR/2026-186"),
                          src("https://www.cbsa-asfc.gc.ca/publications/cn-ad/cn26-23-eng.html", "CBSA Customs Notice 26-23")]})
    P.append({"id": "fed-defence-nato", "kind": "backing", "jurisdiction": "federal", "instrument": "agreement", "role": "pm",
              "title": "NATO defence-spending commitment (3.5% core + 1.5% related by 2035)", "stage": "announced",
              "dates": dates(announced="2025-06-25"),
              "backs": ["L6"], "levers_affected": [{"lever": "L6", "value": "current"}],
              "magnitude": {"value": 5, "unit": "% of GDP by 2035", "text": "2% in 2025-26, 4% by 2030, 5% by 2035 (PBO primer)"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "ASSUMED", "baseline path"),
              "reversal_risk": NO_REVERSAL, "passage_prob_by_stage": {"explicit": {"announced": 1.0}, "note": "Political commitment; no statute."},
              "sources": [src("https://www.pbo-dpb.ca/en/publications/NT-2627-013-S--canada-defence-spending-commitments-primer--engagements-canada-matiere-depenses-defense-guide-introduction", "PBO defence commitments primer"),
                          src("https://www.nato.int/cps/en/natohq/official_texts_236705.htm", "NATO Hague Summit Declaration (25 June 2025)", False)]})
    P.append({"id": "fed-cht", "kind": "backing", "jurisdiction": "federal", "instrument": "agreement", "role": "pm",
              "title": "Canada Health Transfer: 'Working Together' (5% floor to 2027-28, then GDP formula ≥3%)", "stage": "in_force",
              "dates": dates(announced="2023-02-07", in_force="2023-04-01"),
              "backs": ["L7"], "levers_affected": [{"lever": "L7", "value": "formula"}],
              "magnitude": {"value": 196, "unit": "$B over 10 yrs", "text": "$196B over 10 years incl. bilateral deals"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "SOURCED", "statutory transfer"),
              "reversal_risk": NO_REVERSAL, "passage_prob_by_stage": {"explicit": {"in_force": 1.0}},
              "sources": [src("https://www.canada.ca/en/health-canada/news/2023/02/working-together-to-improve-health-care-for-canadians.html", "Health Canada, Working Together (2023-02-07)"),
                          src("https://www.canada.ca/en/department-finance/programs/federal-transfers/history-health-social-transfers.html", "Finance: history of health and social transfers")]})
    P.append({"id": "fed-budget-2026", "kind": "backing", "jurisdiction": "federal", "instrument": "budget", "role": "pm",
              "title": "Budget 2026 fiscal plan (operating balance in 2027-28)", "stage": "announced",
              "dates": dates(announced="2026-11-05"),
              "backs": ["L8"], "levers_affected": [{"lever": "L8", "value": "2027"}],
              "magnitude": {"value": 62.3, "unit": "$B deficit 2026-27 (CBC)", "text": "Operating balance targeted for 2027-28 (official release). Deficit $62.3B in 2026-27 is CBC-reported, not on the official release"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "ASSUMED", "baseline path; see scorecard 'deficit' for history"),
              "reversal_risk": NO_REVERSAL,
              "passage_prob_by_stage": fed_bill_odds("No Budget 2026 implementation act in LEGISinfo 45-1 at 2026-11-26 "
                                                     "(Budget 2025 No. 2, C-31, still at third reading)"),
              "sources": [src("https://www.canada.ca/en/department-finance/news/2026/11/government-of-canada-releases-budget-2026-masters-of-our-destiny.html",
                              "Finance Canada release 2026-11-05 (operating balance 2027-28)"),
                          src("https://budget.canada.ca/2026/report-rapport/pdf/budget-2026-in-brief.pdf", "Budget 2026 in brief"),
                          src("https://www.cbc.ca/news/politics/highlights-federal-liberal-budget-2026-9.7411046", "CBC: $62.3B deficit 2026-27", False,
                              "secondary source; figure not on the official release")]})
    P.append({"id": "qc-plan-2026", "kind": "backing", "jurisdiction": "24", "instrument": "plan", "role": "pm",
              "title": "Plan d'immigration du Québec 2026 (Canada–Québec Accord)", "stage": "assent",
              "dates": dates(announced="2025-11-06", assent="2025-11-06", in_force="2026-01-01"),
              "backs": ["QC"], "levers_affected": [{"lever": "QC", "value": 0}],
              "magnitude": {"value": 45000, "unit": "PR/yr", "text": "≈45,000 permanent immigrants planned for 2026"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "ASSUMED", "baseline"),
              "reversal_risk": NO_REVERSAL, "passage_prob_by_stage": {"explicit": {"assent": 1.0}, "note": "Tabled by the Québec government; no vote."},
              "sources": [src("https://cdn-contenu.quebec.ca/cdn-contenu/adm/min/immigration/publications-adm/plan-immigration/PL_immigration_2026_MIFI.pdf", "MIFI, Plan d'immigration 2026")]})
    P.append({"id": "oak-dc-2022-068", "kind": "backing", "jurisdiction": "3524001", "instrument": "bylaw", "role": "mayor", "muni": "3524001",
              "title": "Oakville DC By-law 2022-068 + Halton Region DC By-law 25-22", "stage": "in_force",
              "dates": dates(assent="2022-06-01", in_force="2022-06-01"),
              "backs": ["M1"], "levers_affected": [{"lever": "M1", "value": 1.0}],
              "magnitude": {"value": 59108, "unit": "$ per single/semi (town, Apr 2026)", "text": "Town $59,108 per single/semi (Apr 2026), indexed each April; Halton regional + school DCs on top"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "SOURCED", "by-law in force"),
              "reversal_risk": NO_REVERSAL, "passage_prob_by_stage": {"explicit": {"in_force": 1.0}},
              "sources": [src("https://pub-oakville.escribemeetings.com/filestream.ashx?DocumentId=96174", "Oakville DC indexing memo (Apr 2026)", False,
                              "exact 2022 passage date unverified; 2022-06-01 is a placeholder month"),
                          src("https://halton.ca/getmedia/dd3ab58d-e476-453d-acb6-721345b71ed3/FIN-by-law-25-22.aspx", "Halton By-law 25-22 (repeals 36-17)")]})
    P.append({"id": "oak-budget-2026", "kind": "backing", "jurisdiction": "3524001", "instrument": "budget", "role": "mayor", "muni": "3524001",
              "title": "Oakville 2026 budget / tax-rate by-law (+4.91%)", "stage": "in_force",
              "dates": dates(assent="2025-12-15", in_force="2026-01-01"),
              "backs": ["M2"], "levers_affected": [{"lever": "M2", "value": 4.91}],
              "magnitude": {"value": 4.91, "unit": "% tax change", "text": "Residential tax +4.91% (town share)"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "SOURCED", "by-law in force"),
              "reversal_risk": NO_REVERSAL, "passage_prob_by_stage": {"explicit": {"in_force": 1.0}},
              "sources": [src("https://oakville.ca/getmedia/8eb62eea-7887-4701-83ae-e0dfa782c582/budget-draft-2026-budget-business-plans.pdf", "Oakville 2026 budget", False)]})

    # ------------------------------------------------------------ pending items (08 tests T1–T9)
    P.append({"id": "fed-b2026-homelessness", "test": "T1", "kind": "pending", "jurisdiction": "federal", "instrument": "program", "role": "pm",
              "title": "Budget 2026: path to end homelessness ($11.2B over 4 yrs from 2027-28)", "stage": "announced",
              "dates": dates(announced="2026-11-05", in_force="2027-04-01"),
              "levers_affected": [
                  {"channel": "prog_spend", "value": 2.8, "unit": "$B/yr", "years": [2027, 2030], "in_baseline": True,
                   "note": "$11.2B ÷ 4 (no annual profile published: equal split ASSUMED). Already inside the Budget 2026 deficit "
                           "baseline, so Δ = −(1 − passed × delivered) × spend: under-delivery shows as a smaller deficit."},
                  {"channel": "prog_units", "capital": 1.35, "unit": "$B/yr capital", "years": [2027, 2030], "in_baseline": False,
                   "cost_per_unit": par(400000, [250000, 600000], "ASSUMED", "federal capital per supportive/transitional unit; Rapid "
                                         "Housing Initiative-type projects ≈ $330–450K/unit (unverified)"),
                   "note": "Capital = Integrated Supports Fund $1.8B + supportive & transitional housing $3.6B over 4 yrs = $5.4B → "
                           "$1.35B/yr. Units add to starts (not in the PBO housing-gap baseline)."}],
              "magnitude": {"value": 11.2, "unit": "$B over 4 yrs", "text": "$11.2B over 4 years from 2027-28 (+$17.8B future years, not modelled: no profile)"},
              "lag_curve": {"0": 0.3, "1": 0.7, "2": 1.0}, "lag_note": "ASSUMED ramp: new capital programs take ~2 yrs to reach full flow",
              "delivery_rate": par(0.75, [0.5, 1.0], "ASSUMED", "Scorecard: Ontario delivered 58–100% of its annual housing targets "
                                   "2023–25; federal program delivery not yet measured for BCH"),
              "reversal_risk": par(0.02, [0.0, 0.05], "ASSUMED", "per year after start; majority government to 2029"),
              "passage_prob_by_stage": fed_bill_odds("Budget measure: needs a budget implementation act (majority government); "
                                                     "'announced' uses the first-reading base rate"),
              "replaces_proxy": "L3 +$2.8B/yr (pre-P1 T1 proxy)",
              "sources": [src("https://budget.canada.ca/2026/report-rapport/chap3-en.html", "Budget 2026, chapter 3, Pillar 1"),
                          src("https://www.pm.gc.ca/en/news/news-releases/2026/11/06/prime-minister-carney-launches-plan-put-canada-path-end-homelessness", "PMO release 2026-11-06")]})
    P.append({"id": "fed-levels-next-hyp", "test": "T2", "kind": "pending", "jurisdiction": "federal", "instrument": "plan", "role": "pm",
              "title": "Hypothetical next Levels Plan: PR 380K → 350K from 2028", "stage": "announced", "hypothetical": True,
              "dates": dates(announced="2027-11-01", in_force="2028-01-01"),
              "levers_affected": [{"lever": "L1", "value": 350000, "delivery_on": "level"}],
              "magnitude": {"value": -30000, "unit": "PR/yr", "text": "−30,000 PR admissions per year from 2028"},
              "lag_curve": {"0": 1.0}, "delivery_rate": LEVELS_DELIVERY,
              "reversal_risk": par(0.05, [0.0, 0.15], "ASSUMED", "per year: plans are re-tabled every November"),
              "passage_prob_by_stage": {"explicit": {"announced": 0.5}, "range": [0.2, 0.8], "status": "ASSUMED",
                                        "note": "Hypothetical: the chance a government tables it is a scenario assumption, not a base rate."},
              "sources": [src(LEVELS_2027, "Current plan the hypothetical departs from")]})
    P.append({"id": "fed-c2", "test": "T3", "kind": "event", "jurisdiction": "federal", "instrument": "bill", "role": "pm",
              "title": "Bill C-2 — Strong Borders Act (mail search, cash limits; lawful access split out to C-22)", "stage": "2nd",
              "dates": dates(introduced="2025-06-03"),
              "levers_affected": [], "effect": "none",
              "magnitude": {"value": None, "unit": None, "text": "Non-numeric: border and policing powers. No canciv indicator moves; shown as an event."},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "ASSUMED", "n/a"), "reversal_risk": NO_REVERSAL,
              "passage_prob_by_stage": {"table": "federal_gov_bill", "government": "majority", "modifier": "stalled_2nd_over_1y",
                                        "note": "At second reading since 2025-06-03 (>17 months). Government bills not past second reading a "
                                                "year after first reading rarely got assent (majority 3/39)."},
              "sources": [src("https://www.parl.ca/legisinfo/en/bill/45-1/c-2", "LEGISinfo C-2 (at second reading)")]})
    EV = dict(levers_affected=[], effect="none", lag_curve={"0": 1.0}, delivery_rate=par(1.0, [1.0, 1.0], "ASSUMED", "n/a"),
              reversal_risk=NO_REVERSAL)
    P.append({"id": "fed-c22", "kind": "event", "jurisdiction": "federal", "instrument": "bill", "role": "pm",
              "title": "Bill C-22 — Lawful Access Act, 2026 (split from C-2)", "stage": "senate",
              "dates": dates(introduced="2026-03-12"), **EV,
              "magnitude": {"value": None, "unit": None, "text": "Non-numeric: police/intelligence lawful-access powers. Passed the Commons 2026-06-18; in Senate committee."},
              "passage_prob_by_stage": fed_bill_odds("Passed third reading in the first chamber"),
              "sources": [src("https://www.parl.ca/legisinfo/en/bill/45-1/c-22", "LEGISinfo C-22 (Senate committee)")]})
    P.append({"id": "fed-c31", "kind": "event", "jurisdiction": "federal", "instrument": "bill", "role": "pm",
              "title": "Bill C-31 — Budget 2025 Implementation Act, No. 2", "stage": "3rd",
              "dates": dates(introduced="2026-05-06"), **EV,
              "magnitude": {"value": None, "unit": None, "text": "Second Budget 2025 act; its measures are already in the Budget 2026 baseline, so no Δ is modelled"},
              "passage_prob_by_stage": fed_bill_odds("At third reading in the Commons"),
              "sources": [src("https://www.parl.ca/legisinfo/en/bill/45-1/c-31", "LEGISinfo C-31 (third reading)")]})
    P.append({"id": "fed-c30-seu", "kind": "event", "jurisdiction": "federal", "instrument": "bill", "role": "pm",
              "title": "Bill C-30 — Spring Economic Update 2026 Implementation Act", "stage": "assent",
              "dates": dates(announced="2026-04-28", introduced="2026-04-29", assent="2026-06-18"), **EV,
              "magnitude": {"value": None, "unit": None, "text": "Enacted the Spring Economic Update 2026 measures; inside the Budget 2026 baseline"},
              "passage_prob_by_stage": {"explicit": {"assent": 1.0}},
              "sources": [src("https://www.parl.ca/legisinfo/en/bill/45-1/c-30", "LEGISinfo C-30 (Royal Assent 2026-06-18)"),
                          src("https://budget.canada.ca/update-miseajour/2026/home-accueil-en.html", "Spring Economic Update 2026", False,
                              "release date 2026-04-28 not confirmed on the landing page")]})
    P.append({"id": "on-fall-update-2026", "kind": "event", "jurisdiction": "35", "instrument": "budget", "role": "pm",
              "title": "Ontario 2026 Economic Outlook and Fiscal Review: $16.9B deficit, balance in 2029-30", "stage": "announced",
              "dates": dates(announced="2026-10-29"), **EV,
              "magnitude": {"value": -16.9, "unit": "$B balance 2026-27",
                            "text": "Deficit $16.9B (2026-27), $12.7B (2027-28), $6.7B (2028-29); balance projected 2029-30; 2025-26 actual $13.0B. No provincial fiscal channel in canciv: shown as an event."},
              "passage_prob_by_stage": {"explicit": {"announced": 1.0}, "note": "Fiscal update; no vote."},
              "sources": [src("https://budget.ontario.ca/2026/fallstatement/brief.html", "Ontario 2026 fall update, in brief"),
                          src("https://news.ontario.ca/en/release/1008214/a-plan-to-protect-ontario", "Ontario Newsroom 2026-10-29")]})
    P.append({"id": "fed-cusma-breakdown", "test": "T4", "kind": "pending", "jurisdiction": "federal", "instrument": "agreement", "role": "pm",
              "title": "Scenario: CUSMA review breaks down → US severe tariffs + Canada escalates", "stage": "announced", "hypothetical": True,
              "dates": dates(announced="2026-07-01", in_force="2027-07-01"),
              "levers_affected": [{"lever": "US", "value": "severe"}, {"lever": "L5", "value": "escalate"}],
              "magnitude": {"value": None, "unit": None, "text": "BoC Apr-2025 Scenario-2-style tariffs; provincial hit by sector exposure"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "ASSUMED", "scenario"),
              "reversal_risk": par(0.25, [0.1, 0.4], "ASSUMED", "per year: tariff escalations have been partly unwound within a year (2025 CUSMA-goods exemptions)"),
              "passage_prob_by_stage": {"explicit": {"announced": 0.15}, "range": [0.05, 0.35], "status": "ASSUMED",
                                        "note": "Chance the next annual joint review (2027-07-01) fails: a scenario weight, not a base rate."},
              "sources": [src("https://canada.ca/en/global-affairs/news/2026/07/statement-by-minister-leblanc-following-trilateral-cusma-joint-review-meeting.html", "GAC statement, CUSMA joint review 2026-07-01"),
                          src("https://www.bankofcanada.ca/publications/mpr/mpr-2025-04-16/", "BoC MPR Apr 2025 scenarios")]})
    P.append({"id": "qc-plan-cut-hyp", "test": "T5", "kind": "pending", "jurisdiction": "24", "instrument": "plan", "role": "pm",
              "title": "Hypothetical: Québec cuts its PR plan by 20,000 from 2027", "stage": "announced", "hypothetical": True,
              "dates": dates(announced="2027-11-01", in_force="2027-01-01"),
              "levers_affected": [{"lever": "QC", "delta": -20000}],
              "magnitude": {"value": -20000, "unit": "PR/yr", "text": "−20,000 PR/yr, lands in Quebec only (Accord carve-out)"},
              "lag_curve": {"0": 1.0}, "delivery_rate": LEVELS_DELIVERY,
              "reversal_risk": par(0.05, [0.0, 0.15], "ASSUMED", "per year"),
              "passage_prob_by_stage": {"explicit": {"announced": 0.5}, "range": [0.2, 0.8], "status": "ASSUMED", "note": "Hypothetical scenario weight."},
              "sources": [src("https://www.quebec.ca/en/news/actualites/detail/tabling-orientations-immigration-2026-2029-plan-2026-complementary-measures-66844", "Québec 2026–2029 orientations")]})
    P.append({"id": "mtl-budget-2027", "test": "T6", "kind": "pending", "jurisdiction": "2466023", "instrument": "budget", "role": "mayor", "muni": "2466023",
              "title": "Montréal Budget 2027: average residential tax +9.8%", "stage": "introduced",
              "dates": dates(introduced="2026-11-24", in_force="2027-01-01"),
              "levers_affected": [{"lever": "M2", "value": 9.8}],
              "magnitude": {"value": 9.8, "unit": "% avg residential tax", "text": "$8.0B budget, PDI 2027–2036 $23.4B; new infrastructure levy"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "SOURCED", "tax rate set by by-law"),
              "reversal_risk": NO_REVERSAL, "passage_prob_by_stage": {"table": "municipal_budget"},
              "sources": [src("https://montreal.ca/actualites/montreal-presente-son-budget-2027-et-son-pdi-2027-2036-122196", "Ville de Montréal, budget 2027"),
                          src("https://lapresse.ca/actualites/grand-montreal/2026-11-24/budget-2027-de-montreal/une-hausse-de-taxes-pour-retaper-la-metropole.php", "La Presse 2026-11-24")]})
    P.append({"id": "on-oakville-toc", "test": "T7", "kind": "pending", "jurisdiction": "35", "instrument": "plan", "role": "mayor", "muni": "3524001",
              "title": "Ontario transit-oriented community at Oakville GO (4 MZOs; 6,800+ homes)", "stage": "announced",
              "dates": dates(announced="2026-04-09", in_force="2027-01-01"),
              "levers_affected": [{"lever": "M4", "value": "on"}, {"lever": "M3", "value": 20,
                                   "note": "ASSUMED proxy: +20% approvals vs trend while MZO sites move through site plan"}],
              "magnitude": {"value": 6800, "unit": "homes", "text": "Province: >6,800 homes and ~4,400 jobs near Oakville GO"},
              "lag_curve": {"0": 0.25, "1": 0.5, "2": 0.75, "3": 1.0}, "lag_note": "ASSUMED: MZO → site plan → first starts ramp over ~3 yrs",
              "delivery_rate": par(0.7, [0.5, 1.0], "ASSUMED", "Scorecard: Ontario hit 58% of its 2025 target, 76% in 2024"),
              "reversal_risk": par(0.03, [0.0, 0.08], "ASSUMED", "per year: MZOs have been revoked (Greenbelt 2023)"),
              "passage_prob_by_stage": {"table": "provincial_gov_bill", "note": "MZOs are ministerial orders (no vote); the ASSUMED provincial rate stands in for follow-through."},
              "sources": [src("https://news.ontario.ca/en/release/1007271/ontario-building-more-homes-near-oakville-go-station", "Ontario Newsroom 2026-04-09", False,
                              "not re-confirmed 2026-11-26; the Town's Midtown page calls the provincial TOC 'under exploration'"),
                          src("https://www.infrastructureontario.ca/en/what-we-do/projectssearch/oakville-GO-transit-oriented-community", "Infrastructure Ontario project page")]})
    P.append({"id": "oak-opa70", "kind": "event", "jurisdiction": "3524001", "instrument": "bylaw", "role": "mayor", "muni": "3524001",
              "title": "Midtown Oakville OPA 70 (By-law 2025-037): adopted by Council, awaiting the Minister's decision — NOT in force",
              "stage": "introduced", "dates": dates(introduced="2025"), **EV,
              "magnitude": {"value": 19660, "unit": "planned homes (not yet approved)",
                            "text": "~19,660 units / ~38,150 residents at full build-out (OPA 70 Appendix D). Plan not yet approved: the Midtown placement "
                                    "card's capacity depends on the Minister's decision."},
              "passage_prob_by_stage": {"explicit": {"introduced": 0.85}, "range": [0.6, 0.95], "status": "ASSUMED",
                                        "note": "Ministerial approval of a Council-adopted OPA (no vote). No base-rate dataset for Minister's "
                                                "decisions on OPAs; ASSUMED high but < 1 (approvals often come with modifications)."},
              "sources": [src("https://ero.ontario.ca/public/2025-05/1_Certified%20Copy%20of%202025-037%20to%20Adopt%20OPA%2070.pdf", "Certified By-law 2025-037 adopting OPA 70 (ERO)"),
                          src("https://www.oakville.ca/business-development/planning-development/official-plan/official-plan-review/growth-area-reviews/midtown-oakville-growth-area-review/",
                              "Town of Oakville: Midtown growth area review (awaiting Minister's decision)")]})
    P.append({"id": "on-bill17-dc-deferral", "test": "T8", "kind": "pending", "jurisdiction": "35", "instrument": "bill", "role": "mayor", "muni": "3524001",
              "title": "Ontario Bill 17 (S.O. 2025, c. 9): residential DCs paid at occupancy, not permit", "stage": "assent",
              "dates": dates(introduced="2025-05-12", assent="2025-06-05", in_force="2026-01-01"),
              "levers_affected": [{"channel": "dc_defer",
                                   "years": par(2.0, [1.0, 3.0], "ASSUMED", "permit → occupancy ≈ 1–3 yrs (02_ontario.md)"),
                                   "fin_rate": par(0.06, [0.04, 0.08], "ASSUMED", "builder cost of carry on the deferred charge"),
                                   "note": "TIMING change: the Town's DC inflow arrives `years` later (reserve balance lower while it "
                                           "persists); the builder saves fin_rate × years of the charge, treated as a cost cut through eps_dc."}],
              "magnitude": {"value": None, "unit": "years deferred", "text": "No rate cut: same DC, collected later"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "SOURCED", "statutory"),
              "reversal_risk": par(0.03, [0.0, 0.1], "ASSUMED", "per year: Ontario changed DC rules in 2022, 2023, 2024, 2025"),
              "passage_prob_by_stage": {"explicit": {"assent": 1.0}},
              "in_force_note": "Royal Assent 2025-06-05; commencement of the s.26.1(3.1) deferral by proclamation (OIC 1373/2025) — "
                               "exact date unverified, 2026-01-01 used for the model year",
              "replaces_proxy": "M1 0.8 (pre-P1 T8 proxy: a rate cut)",
              "sources": [src("https://www.ontario.ca/laws/statute/s25009", "e-Laws S.O. 2025, c. 9 (assented 2025-06-05)"),
                          src("https://www.ola.org/en/legislative-business/bills/parliament-44/session-1/bill-17", "OLA Bill 17 status")]})
    P.append({"id": "cgy-rezoning-2024", "test": "T9", "kind": "event", "jurisdiction": "4806016", "instrument": "bylaw", "role": "mayor", "muni": "4806016",
              "title": "Calgary citywide rezoning (R-CG base district)", "stage": "repealed",
              "dates": dates(assent="2024-05-14", in_force="2024-08-04", repealed="2026-04-08"),
              "levers_affected": [], "effect": "none",
              "magnitude": {"value": None, "unit": None, "text": "No Calgary density channel in canciv (MTSA data Ontario-only): shown as an event"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "ASSUMED", "n/a"), "reversal_risk": NO_REVERSAL,
              "passage_prob_by_stage": {"explicit": {"repealed": 1.0}},
              "sources": [src("https://calgary.ca/planning/projects/rezoning.html", "City of Calgary: repeal of citywide rezoning"),
                          src("https://cbc.ca/news/canada/calgary/council-blanket-rezoning-vote-9.7156717", "CBC: council votes 12-3 to repeal")]})
    P.append({"id": "cgy-rezoning-repeal-2026", "test": "T9", "kind": "event", "jurisdiction": "4806016", "instrument": "bylaw", "role": "mayor", "muni": "4806016",
              "title": "Calgary council repeals blanket rezoning (12-3)", "stage": "assent",
              "dates": dates(introduced="2025-12-15", assent="2026-04-08"),
              "levers_affected": [], "effect": "none",
              "magnitude": {"value": None, "unit": None, "text": "Reverses R-CG default zoning; effect on starts not estimable here"},
              "lag_curve": {"0": 1.0}, "delivery_rate": par(1.0, [1.0, 1.0], "ASSUMED", "n/a"), "reversal_risk": NO_REVERSAL,
              "passage_prob_by_stage": {"explicit": {"assent": 1.0}},
              "sources": [src("https://calgary.citynews.ca/2026/04/08/calgary-blanket-rezoning-repeal-2", "CityNews 2026-04-08")]})
    return P


# ---------------------------------------------------------------- promised vs delivered scorecard
def scorecard() -> list[dict]:
    lv_t = {2014: 261000, 2015: 272500, 2016: 300000, 2017: 300000, 2018: 310000, 2019: 330800, 2020: 341000, 2021: 401000,
            2022: 431645, 2023: 465000, 2024: 485000, 2025: 395000}
    lv_a = {2014: 260404, 2015: 271845, 2016: 296365, 2017: 286479, 2018: 321035, 2019: 341180, 2020: 184606, 2021: 405999,
            2022: 437539, 2023: 471808, 2024: 483640, 2025: 393770}
    return [
        {"id": "levels", "title": "Immigration Levels Plan: PR target vs admissions", "unit": "persons", "jurisdiction": "federal",
         "promised": lv_t, "actual": lv_a, "status": "SOURCED",
         "note": "2015 target was a range (260–285K): midpoint shown. 2020 = pandemic. Delivery within −4.5%/+3.5% in every other year.",
         "sources": [src(LEVELS_URL, "IRCC to CIMM: Levels Plans targets and admissions 2014–2024"), src(AR2026, "2026 Annual Report: 393,770 admitted in 2025")]},
        {"id": "ontario", "title": "Ontario 1.5M homes: annual target vs 'new homes' (provincial definition)", "unit": "homes", "jurisdiction": "35",
         "promised": {2023: 110000, 2024: 125000, 2025: 150000}, "actual": {2023: 110600, 2024: 94753, 2025: 86760}, "status": "SOURCED",
         "note": "Province counts starts + ARUs + LTC/student/retirement beds. 2023 actual reported as 'just under 600' above target (≈110,600, rounded). 2025 from an FOI briefing note (Global News).",
         "sources": [src("https://www.ontario.ca/page/tracking-housing-supply-progress", "Ontario housing supply tracker"),
                     src("https://www.cbc.ca/news/canada/toronto/ontario-housing-starts-ford-goal-1.7605677", "CBC: 94,753 in 2024"),
                     src("https://globalnews.ca/news/12051237/ontario-housing-target-progress-2025", "Global News: 86,760 vs 150,000 in 2025")]},
        {"id": "haf", "title": "Housing Accelerator Fund: Halifax 3-yr unit target, share achieved", "unit": "% of target", "jurisdiction": "1209034",
         "promised": {2025: 100}, "actual": {2025: 77.5}, "status": "SOURCED",
         "note": "One city shown: CMHC publishes national HAF progress by agreement, not a single unit total; Halifax reported 77.5% of its 3-year target by Dec 2025.",
         "sources": [src("https://halifax.ca/sites/default/files/documents/about-the-city/regional-community-planning/info-21.1-housing-accelerator-fund-annual-update-2025.pdf", "HRM HAF annual update 2025")]},
        {"id": "bch", "title": "Build Canada Homes: announced units vs delivered", "unit": "homes", "jurisdiction": "federal",
         "promised": {2026: 5600}, "actual": {}, "status": "SOURCED",
         "note": "Toronto partnership (Aug 2026): 18 projects, >5,600 rental homes announced. No delivered-unit series published yet: the honest scorecard entry is 'unknown'.",
         "sources": [src("https://canada.ca/en/housing-infrastructure-communities/news/2026/08/canada-and-toronto-announce-new-partnership-to-build-thousands-of-new-homes.html", "HICC backgrounder 2026-08")]},
        {"id": "deficit", "title": "Federal deficit: budget plan vs Public Accounts outturn", "unit": "$B", "jurisdiction": "federal",
         "promised": {2023: 40.1, 2024: 39.8}, "actual": {2023: 61.9, 2024: 36.3}, "status": "SOURCED",
         "note": "Year = fiscal year starting April (2023 = 2023-24). 2023-24 objective from FES 2023; 2024-25 from Budget 2024.",
         "sources": [src("https://www.pbo-dpb.ca/en/publications/RP-2425-026-S--fall-economic-statement-issues-parliamentarians--enonce-economique-automne-enjeux-parlementaires", "PBO: 2023-24 deficit $61.9B vs $40.1B objective"),
                     src("https://publications.gc.ca/collections/collection_2025/spac-pspc/P51-1-2025-1-eng.pdf", "Public Accounts 2025: $36.3B deficit 2024-25"),
                     src("https://financialpost.com/economy/federal-deficit-hit-46-4-billion-above-ottawa-projections-pbo/", "Budget 2024 projected $39.8B")]},
    ]


PRIMER = [
    {"term": "Bill", "text": "A proposed law. It becomes an Act only after it passes every stage and gets Royal Assent."},
    {"term": "announced", "text": "The government said it will do something (budget, press release). Nothing is law yet."},
    {"term": "introduced", "text": "First reading: the bill is tabled and printed. No debate yet."},
    {"term": "2nd", "text": "Second reading: MPs debate and vote on the bill's principle."},
    {"term": "committee", "text": "A committee studies the bill clause by clause, hears witnesses, may amend it."},
    {"term": "3rd", "text": "Third reading: final vote in the first chamber."},
    {"term": "senate", "text": "The Senate repeats the readings (federal only; provinces have one chamber)."},
    {"term": "assent", "text": "Royal Assent: the bill becomes an Act. For plans, budgets and by-laws: final approval (tabling or council vote)."},
    {"term": "in_force", "text": "The day the rules actually apply. Can be the assent date or later (set by order)."},
    {"term": "repealed", "text": "Undone: the law, by-law or rule no longer applies."},
    {"term": "died", "text": "The bill was not passed before Parliament was prorogued or dissolved."},
    {"term": "Regulation", "text": "Rules made by cabinet or a minister under an existing Act (e.g. tariff orders). No vote in Parliament."},
    {"term": "Program", "text": "Spending the government runs (e.g. Build Canada Homes). Money comes through a budget act."},
    {"term": "Plan", "text": "A published target (e.g. Immigration Levels Plan). Tabled, not voted."},
    {"term": "By-law", "text": "A law passed by a municipal council (e.g. development charges)."},
    {"term": "Delivery rate", "text": "How much of what was promised actually happens. Promises are often only partly delivered."},
    {"term": "Reversal risk", "text": "Chance a measure is undone later (new government, council vote, court)."},
]


def build() -> None:
    out = {"version": 1, "as_of": AS_OF, "stages": STAGES, "instruments": INSTRUMENTS, "kinds": KINDS,
           "base_rates": base_rates(), "policies": policies(), "scorecard": scorecard(), "primer": PRIMER,
           "notes": ["backing objects are inside the official baseline: applying them is a no-op (status quo = 0).",
                     "Probabilities and lags are SOURCED (LEGISinfo, IRCC) or ASSUMED with a range; see each object's fields."]}
    write_web("sim/policies.json", out)


def validate(d: dict) -> list[str]:
    """Schema errors (empty list = valid). Shared by check() and tests."""
    errs = []
    ids = set()
    for p in d.get("policies", []):
        pid = p.get("id", "?")
        if pid in ids:
            errs.append(f"{pid}: duplicate id")
        ids.add(pid)
        for k in ["id", "kind", "jurisdiction", "instrument", "title", "stage", "dates", "levers_affected", "magnitude",
                  "lag_curve", "delivery_rate", "reversal_risk", "passage_prob_by_stage", "sources"]:
            if k not in p:
                errs.append(f"{pid}: missing {k}")
        if p.get("stage") not in STAGES:
            errs.append(f"{pid}: bad stage {p.get('stage')}")
        if p.get("instrument") not in INSTRUMENTS:
            errs.append(f"{pid}: bad instrument {p.get('instrument')}")
        if p.get("kind") not in KINDS:
            errs.append(f"{pid}: bad kind")
        if set(p.get("dates", {})) != {"announced", "introduced", "assent", "in_force", "repealed"}:
            errs.append(f"{pid}: dates keys")
        lc = p.get("lag_curve", {})
        if not lc or any(not (0 <= v <= 1) for v in lc.values()) or max(lc.values()) != 1.0:
            errs.append(f"{pid}: lag_curve must be fractions reaching 1.0")
        for f in ["delivery_rate", "reversal_risk"]:
            q = p.get(f, {})
            if q.get("status") not in ("SOURCED", "ASSUMED") or not (q["range"][0] <= q["value"] <= q["range"][1]):
                errs.append(f"{pid}: {f} needs value within range + status")
        if not p.get("sources") or not all(s.get("url", "").startswith("http") for s in p["sources"]):
            errs.append(f"{pid}: sources need URLs")
        if p.get("kind") == "event" and p.get("levers_affected"):
            errs.append(f"{pid}: events move no levers")
    return errs


def check(web_dir: Path) -> list[tuple[str, str]]:
    f = web_dir / "sim" / "policies.json"
    if not f.exists():
        return [("NOTE", "sim/policies.json not built")]
    d = json.loads(f.read_text())
    errs = validate(d)
    tests = sorted({p["test"] for p in d["policies"] if p.get("test")})
    lines = [("FAIL", e) for e in errs[:10]]
    lines.append(("PASS" if not errs else "FAIL", f"sim policies: {len(d['policies'])} objects, tests {','.join(tests)}, {len(d['scorecard'])} scorecard series"))
    return lines
