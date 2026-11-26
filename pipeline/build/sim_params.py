"""Play mode (policy simulator) inputs: web/data/sim/{params,baseline,glossary,backtest}.json.

Spec: research/08_sim_spec.md (§B baselines, §C coefficients, §D levers, §E indicators, §F backtest, §I glossary).
Loaded by the browser ONLY in Play mode (§0); the atlas never reads web/data/sim/.

* params.json   every coefficient θ: value, range [lo, hi], status SOURCED | ASSUMED, citation URL, note; plus the
                lever and indicator registry (§J4: one name per thing) and the role definitions (PM, Mayor).
* baseline.json official baselines by province and year 2025→2040: StatCan 17-10-0057 projection scenarios
                (M1 = reference, plus LG/HG/FA/SA envelope), Budget 2026 / PBO EFO economic + fiscal path, housing-gap
                references (PBO RP-2526-007 vacancy definition, CMHC 2025 affordability definition), CSI log-linear
                trend (StatCan 35-10-0026 via ca_crime) and the 2025 starting point per province / CMA / municipality.
* glossary.json vendored SimGrammar subset (pipeline/vendor/simgrammar/subset.json, CC-BY-4.0, SimGrammar
                contributors, dataset_sha256 recorded).
* backtest.json actual 2015→2025 series the §F backtest feeds to the engine (population and its components,
                NPR stock, CMA starts/completions, CMHC rents, CSI, federal GFS balance).

No CIHI data is used (licence): health is an illustrative, trend-only module with ASSUMED coefficients.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web

REQUIRES = ["ca_projections", "ca_popest", "ca_immigration", "ca_housing_market", "ca_crime", "ca_gov_finance",
            "ca_gdp_prov", "ca_sim_history", "ca_fed_fiscal", "ca_popest_csd", "municipalities.json", "cities.json"]
PRODUCES = ["sim/params.json", "sim/baseline.json", "sim/glossary.json", "sim/backtest.json", "sim/fiscal_oneoffs.json"]

VENDOR = Path(__file__).resolve().parents[1] / "vendor" / "simgrammar" / "subset.json"
PROVS = ["10", "11", "12", "13", "24", "35", "46", "47", "48", "59", "60", "61", "62"]
ABBR = dict(zip(PROVS, ["NL", "PE", "NS", "NB", "QC", "ON", "MB", "SK", "AB", "BC", "YT", "NT", "NU"]))
PNAME = {"Newfoundland and Labrador": "10", "Prince Edward Island": "11", "Nova Scotia": "12", "New Brunswick": "13",
         "Quebec": "24", "Ontario": "35", "Manitoba": "46", "Saskatchewan": "47", "Alberta": "48",
         "British Columbia": "59", "Yukon": "60", "Northwest Territories": "61", "Nunavut": "62"}
YEARS = list(range(2025, 2041))
AS_OF = "2026-11-26"

# --- citations ------------------------------------------------------------------------------------------------
U = {
    "levels": "https://canada.ca/en/immigration-refugees-citizenship/corporate/immigration-system/levels/supplementary-immigration-levels-2027-2029.html",
    "fragomen": "https://www.fragomen.com/insights/canada-20272029-immigration-levels-plan-maintains-overall-targets-and-adds-permanent-residence-spaces.html",
    "cow": "https://www.canada.ca/en/immigration-refugees-citizenship/corporate/transparency/committees/cow-may-28-2026/immigration-levels-plan.html",
    "daily_pop": "https://www150.statcan.gc.ca/n1/daily-quotidien/260923/dq260923b-eng.htm",
    "proj": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1710005701",
    "proj_daily": "https://www150.statcan.gc.ca/n1/daily-quotidien/260127/dq260127a-eng.htm",
    "ircc_open": "https://open.canada.ca/data/en/dataset/f7e5498e-0ad8-4417-85c9-9b8aff9b9eda",
    "bch": "https://www.pm.gc.ca/en/news/news-releases/2025/09/14/prime-minister-carney-launches-build-canada-homes",
    "pbo_bch": "https://www.pbo-dpb.ca/en/publications/RP-2526-020-S--build-canada-homes-outlook-housing-programs-under-budget-2025--maisons-canada-perspectives-entourant-programmes-logement-dans-cadre-budget-2025",
    "gst": "https://canada.ca/en/department-finance/news/2025/05/gst-relief-for-first-time-home-buyers-on-new-homes-valued-up-to-15-million.html",
    "starts": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3410012601",
    "boc_tariff": "https://www.bankofcanada.ca/publications/mpr/mpr-2026-10-28/tariff-assumptions",
    "boc_mpr": "https://www.bankofcanada.ca/publications/mpr/mpr-2026-10-28",
    "boc_apr25": "https://www.bankofcanada.ca/publications/mpr/mpr-2025-04-16/",
    "pbo_anchor": "https://www.pbo-dpb.ca/en/publications/NT-2627-016-S--pbo-assessment-budget-2026-fiscal-anchors-fiscal-sustainability--evaluation-budget-2026-bdpb-cibles-budgetaires-viabilite-financiere",
    "pbo_track": "https://pbo-dpb.ca/en/publications/NT-2627-018-S--pbo-assessment-budget-2026-economic-fiscal-track--evaluation-budget-2026-bdpb-profil-evolution-economique-financiere",
    "budget_anx1": "https://budget.canada.ca/2026/report-rapport/anx1-en.html",
    "pbo_efo": "https://publications.gc.ca/collections/collection_2026/dpb-pbo/YN2-5-2026-2-eng.pdf",
    "cht": "https://www.canada.ca/en/department-finance/programs/federal-transfers/canada-health-transfer.html",
    "defence": "https://www.pbo-dpb.ca/en/publications/NT-2627-013-S--canada-defence-spending-commitments-primer--engagements-canada-matiere-depenses-defense-guide-introduction",
    "pbo_gap": "https://www.pbo-dpb.ca/en/publications/RP-2526-007-S--household-formation-housing-stock-estimating-housing-gap-in-2035--formation-menages-stock-logements-estimation-ecart-offre-logements-2035",
    "cmhc_gap": "https://www.cmhc-schl.gc.ca/media-newsroom/news-releases/2025/cmhc-releases-latest-housing-supply-gaps-report",
    "boc_supply": "https://bankofcanada.ca/wp-content/uploads/2021/09/san2021-21.pdf",
    "c14": "https://www.justice.gc.ca/eng/csj-sjc/pl/c14/index.html",
    "csi": "https://www150.statcan.gc.ca/n1/daily-quotidien/260722/dq260722a-eng.htm",
    "census": "https://www12.statcan.gc.ca/census-recensement/2021/dp-pd/prof/index.cfm",
    "oak_pledge": "https://oakville.ca/business-development/oakville-data-hub/housing-pledge",
    "oak_hub": "https://www.oakville.ca/business-development/oakville-data-hub",
    "fir": "https://efis.fma.csc.gov.on.ca/fir/index.php/en/open-data/",
    "bill17": "https://www.ontario.ca/laws/statute/s25009",
    "spec": "research/08_sim_spec.md",
    "gfs": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1010001501",
    "popest": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1710000901",
    "rents": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3410013301",
    "comp": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1710000801",
    "gdp_hist": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3610022201",
    "oak_dc_rates": "https://pub-oakville.escribemeetings.com/filestream.ashx?DocumentId=96174",
    "oak_dc_reserve": "https://www.oakville.ca/getmedia/c442314c-17db-4ad3-ae23-62447d46eb76/town-hall-development-charges-annual-report-2025-appendix-a.pdf",
    "oak_levy": "https://pub-oakville.escribemeetings.com/filestream.ashx?DocumentId=84657",
    "oak_budget": "https://oakville.ca/town-hall/news-notices/2024-news-releases-archive/oakville-council-adopts-2025-budget-to-build-a-more-vibrant-livable-town",
    "fir26": "https://efis.fma.csc.gov.on.ca/fir/wp-content/uploads/fir-files/open-data/by-schedule-and-year/2019-on/VIEWFIR2024-26.zip",
    "fir10": "https://efis.fma.csc.gov.on.ca/fir/wp-content/uploads/fir-files/open-data/by-schedule-and-year/2019-on/VIEWFIR2024-10.zip",
    "halton_egm25": "https://pub-oakville.escribemeetings.com/filestream.ashx?DocumentId=88390",
    "halton_egm26": "https://www.halton.ca/getmedia/2df4b1d3-0dea-46ac-932e-463abb683233/FN-enhanced-growth-monitoring-report-june-2026.pdf",
    "oak_camp": "https://www.oakville.ca/getmedia/a53dc6b3-4f0e-4834-af1a-c59f11cb64a7/town-hall-finance-asset-management-strategy-executive-summary.pdf",
    "oak_cip": "https://pub-oakville.escribemeetings.com/filestream.ashx?DocumentId=89574",
    # P0 re-sourcing (all retrieved 2026-11-26)
    "budget26_brief": "https://budget.canada.ca/2026/report-rapport/pdf/budget-2026-in-brief.pdf",
    "ircc_levels_nr": "https://www.canada.ca/en/immigration-refugees-citizenship/news/2026/11/building-a-stronger-canada-through-a-well-managed-predictable-immigration-system.html",
    "ircc_33k": "https://canada.ca/en/immigration-refugees-citizenship/corporate/transparency/committees/cow-may-28-2026/33k-ongoing-one-time-initiative-temporary-resident-permanent-resident-transition.html",
    "ircc_measures": "https://canada.ca/en/immigration-refugees-citizenship/corporate/immigration-system/measures.html",
    "hicc_bch": "https://housing-infrastructure.canada.ca/pd-dp/parl/2026/01/huma/huma-a-eng.html",
    "c15": "https://parl.ca/legisinfo/en/bill/45-1/c-15",
    "c20": "https://www.parl.ca/legisinfo/en/bill/45-1/c-20",
    "c31": "https://www.parl.ca/legisinfo/en/bill/45-1/c-31",
    "budget26_nr": "https://www.canada.ca/en/department-finance/news/2026/11/government-of-canada-releases-budget-2026-masters-of-our-destiny.html",
    "cbc_budget26": "https://www.cbc.ca/news/politics/highlights-federal-liberal-budget-2026-9.7411046",
    "levels_2628": "https://www.canada.ca/en/immigration-refugees-citizenship/corporate/immigration-system/levels/supplementary-immigration-levels-2026-2028.html",
    "levels_2527": "https://canada.ca/en/immigration-refugees-citizenship/news/notices/supplementary-immigration-levels-2025-2027.html",
    "c4": "https://parl.ca/DocumentViewer/en/45-1/bill/C-4/royal-assent",
    "c14_assent": "https://parl.ca/documentviewer/en/45-1/bill/C-14/royal-assent",
    "fin_counter26": "https://canada.ca/en/department-finance/news/2026/08/canada-announces-targeted-countermeasures-and-substantive-support-for-workers-and-businesses-in-response-to-us-tariffs.html",
    "fin_counter25": "https://www.canada.ca/en/department-finance/programs/international-trade-finance-policy/canadas-response-us-tariffs.html",
    "fin_remission": "https://www.canada.ca/en/department-finance/programs/international-trade-finance-policy/canadas-tariff-responses/tariff-relief-canadian-importing-goods-us.html",
    "cht_hist": "https://www.canada.ca/en/department-finance/programs/federal-transfers/history-health-social-transfers.html",
    "oak_dc_2026": "https://securepwa.oakville.ca/forms-inline/first/api/DevelopmentCharges?id=2026-09-16",
    "hdsb_edc": "https://hdsb.ca/media/rtfnirid/edc202320hdsb20notice20of20passing20by-law_may20202320edc20ad.pdf",
    "hcdsb_edc": "https://schoolplanning.hcdsb.org/education-development-charges",
    "rescon_dc": "https://www.rescon.ca/dev-charges",
    "rescon_mix": "https://cms.rescon.com/media/PDFs/2025%20Housing%20Report%20Card-2.pdf",
    "oak_soh": "https://oakville.ca/town-hall/news-notices/2026-news-releases-archive/oakville%E2%80%99s-state-of-housing-report-highlights-housing-activity-and-progress",
    "oak_budget26": "https://oakville.ca/getmedia/8eb62eea-7887-4701-83ae-e0dfa782c582/budget-draft-2026-budget-business-plans.pdf",
    "qc_plan26": "https://cdn-contenu.quebec.ca/cdn-contenu/adm/min/immigration/publications-adm/plan-immigration/PL_immigration_2026_MIFI.pdf",
    "qc_orient": "https://cdn-contenu.quebec.ca/cdn-contenu/adm/min/immigration/publications-adm/planif-pluriannuelle/Orientations_planification_pluriannuelle_immigration_2026-2029.pdf",
    "upzone_akl": "https://doi.org/10.1016/j.jue.2023.103555",
    "upzone_akl_wp": "https://www.auckland.ac.nz/assets/business/our-research/docs/economic-policy-centre/EPC-WP017.pdf",
    "ropa48": "https://ero.ontario.ca/public/2021-11/ROPA%2048%20-%20Final%20Decision%20-%20November%2010%202021%20SIGNED.pdf",
    "on_toc_oak": "https://news.ontario.ca/en/release/1007271/ontario-building-more-homes-near-oakville-go-station",
    "bill23": "https://www.ola.org/en/legislative-business/bills/parliament-43/session-1/bill-23",
    "qc_nr": "https://www.quebec.ca/nouvelles/actualites/details/planification-pluriannuelle-et-plan-dimmigration-2026-quebec-baisse-ses-seuils-dimmigration-66857",
    "qc_accord": "https://www.canada.ca/en/immigration-refugees-citizenship/corporate/transparency/committees/secu-apr-30-2026/quebec-key-facts.html",
    "pq_pledge": "https://www.noovo.info/nouvelles/politique/article/ce-quil-faut-savoir-sur-le-nouveau-conseil-des-ministres-de-paul-st-pierre-plamondon/",
}

# Oakville (CSD 3524001), sourced municipal facts used by Mayor mode. Each line cites its document.
OAK = {
    # Housing starts (CMHC + local municipal survey), Halton Enhanced Growth Monitoring reports 2025 (2015–24) and 2026 (2025)
    "starts": {"2015": 1830, "2016": 1490, "2017": 2150, "2018": 1680, "2019": 900, "2020": 2680, "2021": 2780,
               "2022": 1960, "2023": 2730, "2024": 2432, "2025": 2104},
    "completions": {"2022": 4050, "2023": 3800, "2024": 3981, "2025": 3543},  # 2025: Town State of Housing (3,543 completed; 1,994 = under construction — EGM 2026 text mislabels it)
    "dc_reserve_2025_open": 285.283, "dc_reserve_2025_close": 295.247, "dc_collections_2025": 35.958,  # $M, Town DC reserve funds
    "dc_rate_single_2025": 56998.79, "dc_rate_apt2_2025": 28608.17, "dc_rate_single_2026": 59107.74,  # $/unit, Town only (By-law 2022-068, indexed Apr 1)
    "levy_2025": 281.1, "tax_increase_2025": 4.91, "tax_per_100k_2025": 834.63,  # $M town levy; % overall residential; $ total per $100K CVA
    "capital_budget_2025": 202.2,  # $M
    "fir_res_levy_2024": 482946418, "fir_res_cva_2024": 60688111862, "fir_dc_earned_2024": 36287801,  # FIR 2024 S26 / S10
    "camp_renewal_need": 82.7, "camp_gap_increase": 11.7,  # $M/yr, 2026 CAMP 10-yr average renewal need; increase needed
}

# Plain-language names for every coefficient (shown in Why?, the coefficient table and the glossary; ids stay in the trace).
LABELS = {
    "pr_base": "planned permanent-resident admissions", "tr_base": "planned temporary-resident arrivals",
    "one_time_transitions": "one-time temporary→permanent transitions (2027)", "npr_target_share": "temporary-resident target share",
    "npr_outflow": "share of temporary residents who leave each year", "tr_to_pr": "share of new permanent residents already living here",
    "emig_rate": "yearly emigration rate of added residents",
    "headship_perm": "households per new resident", "headship_npr": "households per temporary resident",
    "vacancy_star": "healthy vacancy rate", "lag_w0": "homes finished the year they start", "lag_w1": "homes finished 1 year after start",
    "lag_w2": "homes finished 2 years after start", "lag_w3": "homes finished 3 years after start", "demolition": "yearly demolition rate",
    "supply_elast": "housing supply elasticity", "price_k": "price response to a housing shortfall", "rent_k": "rent response to a housing shortfall",
    "bch_cost_unit": "federal cost per Build Canada Homes unit", "bch_base": "current federal housing budget",
    "eps_gst": "extra starts from the GST rebate", "gst_cost": "yearly cost of the GST rebate", "eps_dc": "extra starts per 10% cut in development charges",
    "gdp_pop_elast": "GDP gain per 1% more residents", "tariff_drag_now": "growth drag from current US tariffs",
    "tariff_severe_level": "GDP loss in a severe tariff scenario", "counter_cpi": "inflation from counter-tariffs",
    "counter_gdp": "GDP cost of escalating counter-tariffs", "okun": "unemployment change per 1% GDP shock",
    "fiscal_mult": "GDP effect of spending restraint", "rev_share": "federal revenue as a share of GDP",
    "beta_rev": "revenue growth per 1% GDP growth", "r_eff": "interest rate on new federal debt",
    "customs_counter": "customs revenue from counter-tariffs", "exp_pop": "federal spending growth per 1% more residents",
    "ei_per_pp": "EI cost per point of unemployment", "deflator": "yearly price growth (GDP deflator)",
    "consolidation_step": "spending restraint per year of an earlier balance target", "cht_2026": "Canada Health Transfer 2026-27",
    "health_use_new": "health-care use of new residents vs average", "kappa_wait": "wait-time response to access",
    "csi_c14": "effect of Bill C-14 on crime",
    "m_approval_elast": "extra starts per 1% faster approvals", "m_mtsa": "extra starts from transit-area zoning",
    "m_cap": "most a town can raise starts",
    "m_place_upzone": "build-out speed-up from as-of-right upzoning (placed area)", "m_place_horizon": "years to build out an area's planned capacity",
    "m_place_ramp": "years from a placed by-law to its full effect", "m_place_toc_years": "years to build a GO-station transit-oriented community",
    "m_place_toc_delivery": "share of a transit-oriented community actually built", "m_place_plex_uptake": "share of eligible lots converted to multiplexes in 10 years",
    "m_place_plex_lots": "share of homes on lots eligible for a 4-plex", "m_place_plex_net": "net new homes per converted lot",
    "m_place_generic_cap": "transit-area capacity as a share of households (towns without site data)", "m_cip_per_unit": "grant cost per extra affordable home",
    "m_dc_per_unit": "development charges collected per home started", "m_infra_per_unit": "growth infrastructure cost per new home",
    "m_dc_statutory_per_start": "development charges per new home, all tiers (statutory, mix-weighted)",
    "m_dc_town_statutory_per_start": "Town development charge per new home (statutory, mix-weighted)",
    "qc_fed_only_share": "share of Quebec temporary arrivals outside Quebec's consent",
    "m_tax_bill": "average residential tax bill (2025)", "m_dc_reserve0": "development-charge reserve (end 2025)",
    "m_backlog0": "infrastructure backlog (2025)", "m_tax_elast": "starts change per point of tax increase",
    "m_dc_cap_share": "share of extra capital paid from DC reserve",
}


def P(pid, value, lo, hi, status, url, note, unit="", module=""):
    return {"id": pid, "label": LABELS[pid], "value": value, "range": [lo, hi], "status": status, "url": U.get(url, url), "note": note,
            "unit": unit, "module": module}


def params() -> list[dict]:
    """Every coefficient θ (§C). value = central; range = Monte-Carlo support; ASSUMED ones are placeholders."""
    return [
        # C1 population
        P("pr_base", 380000, 380000, 380000, "SOURCED", "levels", "2027–29 Levels Plan PR admissions (held to 2040: ASSUMED extension)", "persons/yr", "C1"),
        P("tr_base", 370000, 370000, 370000, "SOURCED", "levels", "Temporary-resident new arrivals 2027–29 (held to 2040: ASSUMED extension)", "persons/yr", "C1"),
        P("one_time_transitions", 148000, 33000, 148000, "ASSUMED", "levels_2628",
          "One-time TR→PR measures in the 2026–2028 Levels Plan (official): up to 33,000 work-permit holders (2026–27; IRCC COW 2026-05-28) + about 115,000 protected persons over 2 years (IRCC measures page) = ≤148,000. The earlier 'up to 200,000' figure is NOT on any official page and was removed (research/policies, 2026-11-26). Central = the official caps (realised number unknown, timing in 2027 ASSUMED); low = workers only. Lowers NPR; no population effect.", "persons", "C1"),
        P("qc_fed_only_share", 0.5, 0.3, 0.7, "ASSUMED", "qc_accord", "Share of temporary-resident arrivals to Quebec in federal-only streams (IMP, asylum) that bypass Quebec's CAQ consent; used only for the Quebec TR carve-out", "share", "C1"),
        P("npr_target_share", 0.05, 0.05, 0.05, "SOURCED", "levels_2628", "Temporary residents < 5% of population by end-2027 (official goal, 2026–2028 Levels Plan; first set in the 2025–2027 plan)", "share", "C1"),
        P("npr_outflow", 0.32, 0.20, 0.45, "ASSUMED", "spec", "NPR outflow rate per year (spec: solved for 5% by 2027; PBO: 2.8M leavers in 3 yrs)", "/yr", "C1"),
        P("tr_to_pr", 0.45, 0.30, 0.60, "ASSUMED", "spec", "Share of PR admissions already in Canada (transitions; no new arrival)", "share", "C1"),
        P("emig_rate", 0.0025, 0.0020, 0.0030, "ASSUMED", "proj", "Emigration rate applied to the extra (lever-driven) population; StatCan medium ≈ 0.25%", "/yr", "C1"),
        # C2 housing
        P("headship_perm", 0.39, 0.37, 0.41, "SOURCED", "census", "Households per resident, Census 2021 (16.0M households / 36.99M) ±5%", "hh/person", "C2"),
        P("headship_npr", 0.30, 0.22, 0.38, "ASSUMED", "pbo_gap", "Households per NPR (shared housing more common)", "hh/person", "C2"),
        P("vacancy_star", 0.03, 0.025, 0.035, "SOURCED", "pbo_gap", "Long-run total vacancy rate (PBO definition of the gap)", "share", "C2"),
        P("lag_w0", 0.15, 0.10, 0.20, "ASSUMED", "starts", "Completion lag weight, same year (calibrated to 34-10-0126/0135)", "", "C2"),
        P("lag_w1", 0.35, 0.30, 0.40, "ASSUMED", "starts", "Completion lag weight, 1 year", "", "C2"),
        P("lag_w2", 0.35, 0.30, 0.40, "ASSUMED", "starts", "Completion lag weight, 2 years", "", "C2"),
        P("lag_w3", 0.15, 0.10, 0.20, "ASSUMED", "starts", "Completion lag weight, 3 years", "", "C2"),
        P("demolition", 0.002, 0.001, 0.003, "ASSUMED", "spec", "Demolition rate δ", "/yr", "C2"),
        P("supply_elast", 2.2, 0.63, 2.2, "SOURCED", "boc_supply", "Housing supply elasticity, median Canada (Toronto 0.64–0.89, Vancouver 0.63); shown for context, not used in the delta model", "", "C2"),
        P("price_k", 2.0, 1.0, 4.0, "ASSUMED", "spec", "Real price response: +1% households/stock → +k% price", "", "C2"),
        P("rent_k", 1.2, 0.5, 2.0, "ASSUMED", "spec", "Rent response: +1% households/stock → +k% rent", "", "C2"),
        P("bch_cost_unit", 500000, 400000, 600000, "ASSUMED", "pbo_bch", "Federal cost per BCH unit (accrual spending SOURCED: $7.3B/5y)", "$/unit", "C2"),
        P("bch_base", 1.46, 1.46, 2.6, "SOURCED", "pbo_bch",
          "BCH accrual spending (what hits the deficit): $7.3B over 2025-26…2029-30 (PBO RP-2526-020, from Budget 2025 plans). Official headline is $13B over 5 yrs (HICC/PM) = $2.6B/yr in CASH, which PBO shows includes loans and asset development; +$1B transitional & supportive housing is separate. Range hi = cash basis.", "$B/yr", "C2"),
        P("eps_gst", 0.005, 0.0, 0.01, "ASSUMED", "gst", "Starts response to the FTHB GST rebate (share of starts)", "share", "C2"),
        P("gst_cost", 0.78, 0.78, 0.78, "SOURCED", "gst", "FTHB GST rebate cost $3.9B over 5 yrs", "$B/yr", "C2"),
        P("eps_dc", 0.02, 0.0, 0.05, "ASSUMED", "spec", "Multi-unit starts per −10% development charges (Mayor mode)", "share per −10%", "C2"),
        # C3 labour / GDP
        P("gdp_pop_elast", 0.75, 0.6, 0.9, "ASSUMED", "spec", "Real GDP % per 1% extra population from immigration (recent immigrants' lower initial employment)", "", "C3"),
        P("tariff_drag_now", -0.3, -0.6, -0.1, "SOURCED", "budget_anx1", "Current US measures: real GDP growth −0.3 pp in 2026 and 2027 (private-sector survey); in the baseline", "pp", "C3"),
        P("tariff_severe_level", -2.0, -2.5, -1.5, "SOURCED", "boc_apr25", "BoC Apr 2025 Scenario 2 style: real GDP level loss ≈1.5–2.5% (read exact level before shipping)", "% level", "C3"),
        P("counter_cpi", 0.2, 0.1, 0.3, "ASSUMED", "boc_tariff", "CPI pp per +1 pp average Canadian tariff", "pp", "C3"),
        P("counter_gdp", -0.1, -0.2, 0.0, "ASSUMED", "boc_tariff", "Real GDP level % from escalating counter-tariffs (input costs)", "% level", "C3"),
        P("okun", -0.5, -0.6, -0.3, "ASSUMED", "spec", "Unemployment pp per 1% real GDP demand shock", "pp per %", "C3"),
        P("fiscal_mult", 0.5, 0.3, 1.0, "ASSUMED", "spec", "Real GDP % per 1% of GDP fiscal consolidation", "", "C3"),
        # C4 fiscal
        P("rev_share", 0.16, 0.15, 0.17, "SOURCED", "pbo_track", "Federal revenue as share of nominal GDP", "share", "C4"),
        P("beta_rev", 1.0, 0.9, 1.2, "SOURCED", "budget_anx1", "Revenue elasticity to nominal GDP (Finance sensitivity table; page to cite)", "", "C4"),
        P("r_eff", 0.038, 0.028, 0.048, "SOURCED", "budget_anx1", "Effective interest rate on new debt (10-yr 3.8% in 2027)", "/yr", "C4"),
        P("customs_counter", 5.0, 5.0, 5.0, "SOURCED", "pbo_anchor", "Customs revenue from counter-tariffs ≈ $5B/yr", "$B/yr", "C4"),
        P("exp_pop", 0.9, 0.7, 1.1, "ASSUMED", "pbo_track", "Federal program spending elasticity to population (per-capita transfers, services); 15.5% of GDP base", "", "C4"),
        P("ei_per_pp", 4.0, 3.0, 5.0, "ASSUMED", "spec", "EI and other automatic outlays per +1 pp unemployment", "$B/yr", "C4"),
        P("deflator", 0.02, 0.015, 0.03, "ASSUMED", "boc_mpr", "GDP deflator growth after 2026 (BoC target)", "/yr", "C4"),
        P("consolidation_step", 0.002, 0.001, 0.003, "ASSUMED", "spec", "Spending restraint, share of GDP per year the operating-balance target moves earlier", "share of GDP", "C4"),
        P("cht_2026", 57.4, 57.4, 57.4, "SOURCED", "cht", "CHT 2026-27, +5% guaranteed to 2027-28 then formula max(3%, 3-yr NGDP)", "$B", "C4"),
        # C5 health (illustrative)
        P("health_use_new", 0.7, 0.5, 0.9, "ASSUMED", "spec", "Utilisation weight of added (younger) residents vs average", "", "C5"),
        P("kappa_wait", 1.0, 0.5, 1.5, "ASSUMED", "spec", "Wait response to access index (no credible causal estimate; illustrative)", "", "C5"),
        # C6 crime
        P("csi_c14", 0.0, -0.03, 0.03, "ASSUMED", "c14", "Bill C-14 (Bail and Sentencing Reform Act) is IN FORCE: Royal Assent 2026-06-15 (S.C. 2026, c. 11), in force 2026-07-15 (Justice Canada release, verified 2026-11-26). Its effect on the CSI is not estimable yet: 0 ± 3% band", "share", "C6"),
    ]


# --- Quebec immigration (P0 #3): Quebec sets its own PR levels under the Canada–Québec Accord ---
def _qs(v, lo, hi, status, url, note):
    return {"value": v, "lo": lo, "hi": hi, "status": status, "url": url, "note": note}


QC_SERIES = {
    "qc_pr": {"unit": "admissions/yr", "geo": "24",
              "years": {2026: _qs(45000, 43000, 47000, "SOURCED", U["qc_plan26"], "Plan d'immigration du Québec 2026 (tabled 2025-11-06): ~45,000 PR admissions (43–47K)"),
                        2027: _qs(45000, 35000, 47000, "SOURCED", U["qc_orient"], "2026–2029 multi-year orientations: ~45,000/yr (43–47K). The 2027 annual plan is not yet tabled; the PQ government elected 2026-10-05 pledges 35,000 (range low)"),
                        2028: _qs(45000, 35000, 47000, "SOURCED", U["qc_orient"], "2026–2029 orientations ~45,000; range low = PQ 35,000 pledge"),
                        2029: _qs(45000, 35000, 47000, "SOURCED", U["qc_orient"], "2026–2029 orientations ~45,000; range low = PQ 35,000 pledge")},
              "after_2029": {"value": 45000, "lo": 35000, "hi": 47000, "status": "ASSUMED", "url": U["qc_orient"], "note": "held at the last planned level"}},
    "qc_temp": {"unit": "temporary residents admitted/yr in Quebec-consent programs (TFWP + international students, incl. extensions; excludes IMP/asylum)", "geo": "24",
                "years": {2026: _qs(104550, 84900, 124200, "SOURCED", U["qc_plan26"], "Plan 2026 Tableau 2: TFWP 40,400–55,700 + students 44,500–68,500; central = midpoint"),
                          2027: _qs(104550, 84900, 124200, "ASSUMED", U["qc_orient"], "No annual 2027 plan yet: held at 2026 range"),
                          2028: _qs(104550, 84900, 124200, "ASSUMED", U["qc_orient"], "held at 2026 range"),
                          2029: _qs(104550, 84900, 124200, "ASSUMED", U["qc_orient"], "held at 2026 range")},
                "stock_cap": {2026: _qs(175500, 175500, 175500, "SOURCED", U["qc_orient"], "max valid permits 31 Dec 2026 (TFWP 69,100 + students 106,400)"),
                              2029: _qs(175000, 175000, 175000, "SOURCED", U["qc_orient"], "max valid permits 31 Dec 2029 (TFWP 65,000 + students 110,000)")}},
    "carve_out": {"applies_to": ["L1", "L2", "one_time_transitions"], "contract": "research/legislation/P0_params_contract.md",
                  "rule": "QC PR = qc_pr[y] (independent of L1); rest-of-Canada PR = L1 − qc_pr[y], downscaled to the other 12 P/Ts by their non-QC shares. QC TR = qc_temp[y] + L2 × qc_fed_only_share × QC population share.",
                  "urls": [U["qc_accord"], U["qc_nr"], U["pq_pledge"]]},
}

LEVERS_PM = [
    {"id": "L1", "label": "PR admissions", "unit": "persons/yr", "kind": "range", "min": 250000, "max": 500000, "step": 5000, "current": 380000,
     "mechanic": "immigration-attractiveness", "status": "SOURCED", "url": U["levels"], "note": "2027–29 Levels Plan: 380,000/yr (includes Quebec's own ~45K; see series.qc_pr for the carve-out)"},
    {"id": "L2", "label": "Temporary-resident arrivals", "unit": "persons/yr", "kind": "range", "min": 200000, "max": 700000, "step": 10000, "current": 370000,
     "mechanic": "immigration-attractiveness", "status": "SOURCED", "url": U["levels"], "note": "370,000/yr 2027–29. Official goal: temporary residents < 5% of population by end-2027 (2026–2028 Levels Plan; first set in the 2025–2027 plan). One-time TR→PR measures: up to 33,000 workers + ~115,000 protected persons (official caps): see one_time_transitions",
     "links": [{"label": "2026–2028 Levels Plan (TR < 5% goal, one-time measures)", "url": U["levels_2628"]}, {"label": "2025–2027 Levels Plan notice (tabled 2024-10-24)", "url": U["levels_2527"]}]},
    {"id": "L3", "label": "Federal housing $ (Build Canada Homes)", "unit": "$B/yr", "kind": "range", "min": 0, "max": 10, "step": 0.25, "current": 1.46,
     "mechanic": "budget-treasury", "status": "SOURCED", "url": U["pbo_bch"], "note": "Default $1.46B/yr = BCH accrual spending ($7.3B/5 yrs, PBO). Official headline $13B/5 yrs is cash incl. loans (= $2.6B/yr) + $1B supportive housing; see alt_values. DC-halving incentive not modelled",
     "alt_values": [{"label": "Official headline, cash basis ($13B/5 yrs)", "value": 2.6, "url": U["hicc_bch"]},
                    {"label": "+ transitional & supportive housing ($1B/5 yrs)", "value": 0.2, "additive": True, "url": U["bch"]},
                    {"label": "PBO accrual (deficit impact, $7.3B/5 yrs)", "value": 1.46, "url": U["pbo_bch"]}]},
    {"id": "L4", "label": "First-time-buyer GST rebate", "unit": "", "kind": "choice", "options": [["off", "Off"], ["1m", "≤$1M (phase-out to $1.5M)"], ["1.5m", "Full to $1.5M"]], "current": "1m",
     "mechanic": "taxation", "status": "SOURCED", "url": U["gst"], "note": "Full rebate ≤$1M, phased out to $1.5M"},
    {"id": "L5", "label": "Counter-tariff stance", "unit": "", "kind": "choice", "options": [["none", "None"], ["current", "Current ($27.6B @15–50% + steel/aluminum $15.6B @25% + autos)"], ["escalate", "Escalate"]], "current": "current",
     "mechanic": "trade-routes", "status": "SOURCED", "url": U["boc_tariff"],
     "note": "Since 2026-09-08: 15/25/50% (matching U.S. rates) on $27.6B; still in place from 2025: 25% on $12.6B steel + $3B aluminum (since 2025-03-13) and 25% on non-CUSMA U.S. vehicles / non-CA-MX content (since 2025-04-09). Some overlap with the 2026 steel list is possible; remission orders (latest 2026-11-09) cut the effective rate. BoC avg 3.9% is the modelled rate.",
     "exposure": [
         {"measure": "Counter-tariffs matching U.S. s.232/s.338 rates (15/25/50%)", "value_b": 27.6, "rate": "15–50%", "since": "2026-09-08", "url": U["fin_counter26"]},
         {"measure": "Steel products (25%)", "value_b": 12.6, "rate": "25%", "since": "2025-03-13", "url": U["fin_counter25"]},
         {"measure": "Aluminum products (25%)", "value_b": 3.0, "rate": "25%", "since": "2025-03-13", "url": U["fin_counter25"]},
         {"measure": "Autos: non-CUSMA vehicles + non-CA/MX content of CUSMA vehicles (25%), with producer remission framework", "value_b": None, "rate": "25%", "since": "2025-04-09", "url": U["fin_counter25"], "note": "value of covered imports not published on the source page"}],
     "exposure_total_b_quantified": 43.2},
    {"id": "L6", "label": "Defence % of GDP path", "unit": "", "kind": "choice", "options": [["flat2", "2% flat"], ["35by35", "3.5% by 2035"], ["current", "4% by 2030 → 5% by 2035"]], "current": "current",
     "mechanic": "budget-treasury", "status": "SOURCED", "url": U["defence"], "note": "Commitment SOURCED; funding mix ASSUMED"},
    {"id": "L7", "label": "CHT escalator after 2027-28", "unit": "", "kind": "choice", "options": [["formula", "Formula (≥3%)"], ["fixed5", "5% fixed"]], "current": "formula",
     "mechanic": "service-coverage", "status": "SOURCED", "url": U["cht"], "note": "Returns to formula after 2027-28"},
    {"id": "L8", "label": "Operating-balance target year", "unit": "", "kind": "choice", "options": [["2027", "2027-28"], ["2028", "2028-29"], ["2030", "2030-31"], ["2032", "2032-33"], ["none", "None"]], "current": "2027",
     "mechanic": "loans-debt", "status": "SOURCED", "url": U["budget26_brief"],
     "note": "Budget 2026 (2026-11-05, official release) targets operating balance by 2027-28, a year earlier than Budget 2025's 2028-29 anchor. Deficit $62.3B in 2026-27 is CBC-reported (not on the official release); the $11.2B 2027-28 operating surplus is PBO NT-2627-016",
     "links": [{"label": "Finance Canada release (operating balance 2027-28)", "url": U["budget26_nr"]}, {"label": "CBC: $62.3B deficit 2026-27 (secondary)", "url": U["cbc_budget26"]}],
     "shift": {"2027": 0, "2028": -1, "2030": -3, "2032": -5, "none": -6},
     "shift_note": "Years of consolidation vs the official baseline (which already balances in 2027-28). The engine reads this table (engine.js ctx.shiftL8)."},
]
EXTERNAL = {"id": "US", "label": "US tariff scenario (external, not a lever)", "kind": "choice",
            "options": [["status_quo", "BoC Oct 2026 status quo"], ["deescalate", "De-escalation (~0 avg tariff)"], ["severe", "BoC Apr 2025 Scenario-2 style"]],
            "current": "status_quo", "status": "SOURCED", "url": U["boc_apr25"]}

# Legal status of what each lever represents (P0 #1). stage ∈ plan|tabled|program|in_force|commitment|by-law; dates ISO or None (unknown).
LEGAL = {
    "L1": {"instrument": "plan", "name": "2027–2029 Immigration Levels Plan (IRPA s.94 report)", "stage": "tabled",
           "dates": {"tabled": "2026-11-05", "assent": None, "in_force": "2027-01-01"}, "source": U["ircc_levels_nr"]},
    "L2": {"instrument": "plan", "name": "2027–2029 Levels Plan, temporary-resident arrivals; one-time TR→PR measures from the 2026–2028 plan (≤33K workers + ~115K protected persons)", "stage": "tabled",
           "dates": {"tabled": "2026-11-05", "assent": None, "in_force": "2027-01-01"}, "source": U["ircc_levels_nr"]},
    "L3": {"instrument": "bill", "name": "Bill C-20, Build Canada Homes Act (45-1) — statutory mandate for the agency launched 2025-09-14; Budget 2025 funding via C-15 (assent 2026-03-26)", "stage": "assent",
           "dates": {"announced": "2025-09-14", "tabled": "2026-02-05", "assent": "2026-06-18", "in_force": None}, "source": U["c20"],
           "note": "in-force date of C-20 not confirmed (LEGISinfo shows Royal Assent only); the agency has operated since 2025-09-14"},
    "L4": {"instrument": "bill", "name": "Bill C-4 (FTHB GST/HST rebate), S.C. 2026, c. 2", "stage": "in_force",
           "dates": {"tabled": "2025-06-05", "assent": "2026-03-12", "in_force": "2026-03-12"}, "source": U["c4"],
           "note": "rebate applies to agreements 2025-03-20 → 2030 (per Finance); in_force = Royal Assent date"},
    "L5": {"instrument": "regulation", "name": "United States Surtax orders (Customs Tariff s.53) + remission orders", "stage": "in_force",
           "dates": {"announced": "2026-08-25", "assent": None, "in_force": "2026-09-08"}, "source": U["fin_counter26"]},
    "L6": {"instrument": "commitment", "name": "NATO defence-spending commitment (no statute)", "stage": "commitment",
           "dates": {"announced": None, "assent": None, "in_force": None}, "source": U["defence"]},
    "L7": {"instrument": "act", "name": "Federal-Provincial Fiscal Arrangements Act (CHT 5% guarantee to 2027-28, then formula)", "stage": "in_force",
           "dates": {"announced": "2023-02-07", "assent": None, "in_force": None}, "source": U["cht_hist"]},
    "L8": {"instrument": "budget", "name": "Budget 2026 fiscal plan: operating balance by 2027-28 (no Budget 2026 implementation act in LEGISinfo at 2026-11-26; Budget 2025 No. 2, C-31, at 3rd reading)", "stage": "tabled",
           "dates": {"tabled": "2026-11-05", "assent": None, "in_force": None}, "source": U["budget26_nr"]},
    "M1": {"instrument": "by-law", "name": "Town of Oakville DC By-law 2022-068 (indexed each Apr 1) + Halton Region DC by-law + HDSB/HCDSB 2023 EDC by-laws", "stage": "in_force",
           "dates": {"passed": "2022", "assent": None, "in_force": "2026-04-01"}, "source": U["oak_dc_2026"]},
    "M2": {"instrument": "by-law", "name": "Oakville 2026 Budget / tax-rate by-law", "stage": "in_force",
           "dates": {"passed": "2025-12-15", "assent": None, "in_force": "2026-01-01"}, "source": U["oak_budget26"]},
    "csi_c14": {"instrument": "bill", "name": "Bill C-14, Bail and Sentencing Reform Act, S.C. 2026, c. 11", "stage": "in_force",
                "dates": {"assent": "2026-06-15", "in_force": "2026-07-15"}, "source": U["c14"]},
}
for _l in LEVERS_PM:
    _l["legal"] = {**LEGAL[_l["id"]], "as_of": AS_OF}

LEVERS_MAYOR = [
    {"id": "M1", "label": "Development-charge multiplier", "unit": "× current", "kind": "range", "min": 0.5, "max": 1.5, "step": 0.05, "current": 1.0,
     "mechanic": "taxation", "needs": "dc", "status": "SOURCED", "url": U["bill17"], "note": "ON (Bill 17), BC DCCs, AB off-site levies only"},
    {"id": "M2", "label": "Residential tax-rate change", "unit": "%/yr", "kind": "range", "min": 0, "max": 10, "step": 0.25, "current": 4.91,
     "mechanic": "taxation", "needs": "fiscal", "status": "SOURCED", "url": U["oak_levy"], "note": "2025 overall residential increase 4.91% (Town + Region + education; By-law 2025-071); held flat after 2025 (ASSUMED)"},
    {"id": "M3", "label": "Approvals throughput", "unit": "% vs trend", "kind": "range", "min": 0, "max": 50, "step": 5, "current": 0,
     "mechanic": "zoning", "needs": None, "status": "ASSUMED", "url": U["spec"], "note": "Generic % lever, works everywhere"},
    {"id": "M4", "label": "As-of-right density near transit (MTSA)", "unit": "", "kind": "choice", "options": [["off", "Off"], ["on", "On"]], "current": "off",
     "mechanic": "zoning", "needs": "mtsa", "status": "ASSUMED", "url": U["oak_hub"], "note": "Major Transit Station Areas (Ontario)"},
    {"id": "M5", "label": "Capital spending (roads, parks, facilities)", "unit": "$M/yr", "kind": "range", "min": 100, "max": 350, "step": 10, "current": 202,
     "mechanic": "budget-treasury", "needs": "fiscal", "status": "SOURCED", "url": U["oak_budget"], "note": "Town 2025 capital budget $202.2M (water/wastewater are Halton Region's)"},
    {"id": "M6", "label": "Affordable Housing CIP grants", "unit": "$M/yr", "kind": "range", "min": 0, "max": 30, "step": 1, "current": 2,
     "mechanic": "budget-treasury", "needs": "fiscal", "status": "ASSUMED", "url": U["oak_cip"], "note": "No adopted CIP grant budget yet (options report Sep 2025): $2M/yr is a placeholder"},
]

for _l in LEVERS_MAYOR:
    if _l["id"] in LEGAL:
        _l["legal"] = {**LEGAL[_l["id"]], "as_of": AS_OF, "scope": "Oakville (3524001) only"}

# --- Oakville development charges by unit type and tier, rates effective 2026-04-01 (Town + Region) / 2026-06-01 (EDC) ---
# Columns of the Town's 2026 DC brochure (Town of Oakville, Region of Halton, Halton school boards).
DC_TYPES = ["single_semi", "multiple_3bed", "multiple_1_2bed", "apt_2bed", "apt_bach_1bed", "special_care"]
DC_LABELS = {"single_semi": "Single / semi-detached", "multiple_3bed": "Townhouse (multiple), 3+ bed", "multiple_1_2bed": "Townhouse (multiple), 1–2 bed",
             "apt_2bed": "Apartment, 2+ bed", "apt_bach_1bed": "Apartment, bachelor / 1 bed", "special_care": "Special care / accessory (with sanitary & culinary)"}
DC_TOWN = [59107.74, 43752.86, 43752.86, 29666.69, 22366.05, 22366.05]
DC_REGION_BUILT = [54695.43, 44293.56, 29274.76, 26570.36, 19672.56, 15961.39]       # built boundary (water/wastewater + roads + general)
DC_REGION_GREEN = [79880.67, 64680.21, 42748.82, 38790.51, 28720.29, 23282.69]       # greenfield urban
EDC_HDSB, EDC_HCDSB = 7052.25, 4969.00  # per unit, all types, 2026-06-01 → 2027-05-31


def dc_table() -> dict:
    rows = []
    for i, k in enumerate(DC_TYPES):
        edc = EDC_HDSB + EDC_HCDSB
        rows.append({"type": k, "label": DC_LABELS[k], "town": DC_TOWN[i], "region_built": DC_REGION_BUILT[i], "region_greenfield": DC_REGION_GREEN[i],
                     "edc_public": EDC_HDSB, "edc_catholic": EDC_HCDSB,
                     "total_built": round(DC_TOWN[i] + DC_REGION_BUILT[i] + edc, 2), "total_greenfield": round(DC_TOWN[i] + DC_REGION_GREEN[i] + edc, 2)})
    # Unit mix of starts: CMHC via uOttawa MMI/RESCON report card, Oakville Jan–Sep 2025: ground-oriented 476, condo apt 368, rental apt 600.
    g, ca, ra = 476, 368, 600
    n = g + ca + ra
    split_ground = 0.5  # ASSUMED: ground-oriented → 50% single/semi, 50% townhouse 3+ bed (range 0.3–0.7)
    split_apt2 = 0.6    # ASSUMED: apartments → 60% 2+ bed, 40% bachelor/1 bed (range 0.4–0.8)
    rental_disc = 0.20  # DCA s.26.2 rental discount 15–25% by bedrooms (Town + Region only); 20% ASSUMED average
    mix = {"single_semi": g / n * split_ground, "multiple_3bed": g / n * (1 - split_ground),
           "apt_2bed": (ca + ra) / n * split_apt2, "apt_bach_1bed": (ca + ra) / n * (1 - split_apt2)}
    rent_share_apt = ra / (ca + ra)

    def wavg(col):
        tot = 0.0
        for r in rows:
            w = mix.get(r["type"], 0.0)
            if not w:
                continue
            muni = r["town"] + r[col]
            if r["type"].startswith("apt"):
                muni *= 1 - rental_disc * rent_share_apt
            tot += w * (muni + r["edc_public"] + r["edc_catholic"])
        return round(tot)
    town_only = round(sum(mix.get(r["type"], 0) * r["town"] * ((1 - rental_disc * rent_share_apt) if r["type"].startswith("apt") else 1) for r in rows))
    return {"effective": {"town_region": "2026-04-01", "edc": "2026-06-01"}, "unit": "$/dwelling unit", "rows": rows,
            "mix": {k: round(v, 4) for k, v in mix.items()},
            "mix_source": "CMHC starts by type via uOttawa Missing Middle Initiative / RESCON 2025 Housing Report Card, Oakville Jan–Sep 2025 (ground-oriented 476, condo apt 368, rental apt 600). Splits within ground-oriented (50/50) and apartments (60/40 2+bed) are ASSUMED.",
            "mix_url": U["rescon_mix"],
            "weighted_per_start": {"built": wavg("region_built"), "greenfield": wavg("region_greenfield"), "town_only": town_only},
            "notes": ["Statutory rates before exemptions, deferrals (Bill 17), credits and the Canada-Ontario DC Reduction Program; realised Town collections per start are lower (m_dc_per_unit).",
                      "Rental apartments: DCA s.26.2 discount 15–25% on Town + Region DCs; 20% applied to the rental share of apartment starts (ASSUMED average).",
                      "Halton also levies a residential Front-ending Recovery Payment (not included).",
                      "Special care / accessory dwellings: the Town schedule has two rates — WITH sanitary & culinary facilities $22,366.05 (shown) and WITHOUT $17,649.78 (Apr 2026; $17,020 Apr 2025). Neither is a typical home.",
                      "Cross-check: RESCON (2026-07-01) Oakville single $151,010 = Town + Region greenfield + both EDCs; 2+bed apt $80,478 likewise."],
            "urls": {"town_region": U["oak_dc_2026"], "edc_public": U["hdsb_edc"], "edc_catholic": U["hcdsb_edc"], "crosscheck": U["rescon_dc"]}}


DC_TAB = dc_table()

MAYOR_PARAMS = [
    P("m_approval_elast", 0.5, 0.3, 0.8, "ASSUMED", "spec", "Starts % per 1% approvals throughput (market-limited)", "", "H"),
    P("m_mtsa", 0.10, 0.05, 0.20, "ASSUMED", "spec", "Starts uplift from MTSA as-of-right", "share", "H"),
    P("m_cap", 1.5, 1.3, 1.7, "ASSUMED", "spec", "Max multiple of trend starts municipal levers can reach (spec §H: tens of %)", "×", "H"),
    P("m_cip_per_unit", 50000, 30000, 80000, "ASSUMED", "spec", "CIP grant per additional affordable unit", "$/unit", "H"),
    P("m_dc_per_unit", 17090, 14921, 28608, "SOURCED", "oak_dc_reserve",
      "REALISED Town DC collected per housing start (reserve inflow): 2025 collections $35.958M ÷ 2,104 starts = $17,090. NOT a by-law rate: it only happens to sit near the Town's special-care/accessory-dwelling rate WITHOUT sanitary & culinary facilities ($17,020 Apr 2025 → $17,649.78 Apr 2026, By-law 2022-068 schedule). A typical new home pays far more: Town single/semi $59,107.74, apartment 2+ bed $29,666.69 (Apr 2026). Range: FIR 2024 DCs earned $36.3M ÷ 2,432 starts (low) to the Apr 2025 Town apartment 2+ bed rate $28,608 (high). Town tier only — see m_dc_statutory_per_start and baseline.oakville.dc_by_unit_type for statutory rates by unit type.", "$/start", "H"),
    P("m_dc_statutory_per_start", round((DC_TAB["weighted_per_start"]["built"] + DC_TAB["weighted_per_start"]["greenfield"]) / 2),
      DC_TAB["weighted_per_start"]["built"], DC_TAB["weighted_per_start"]["greenfield"], "ASSUMED", "oak_dc_2026",
      "All-tier statutory DC per start (Town + Halton Region + HDSB + HCDSB), weighted by Oakville's 2025 start mix: rates SOURCED (2026 brochure, EDC by-laws); mix splits and built/greenfield share ASSUMED (central = midpoint; low = all built-boundary, high = all greenfield).", "$/start", "H"),
    P("m_dc_town_statutory_per_start", DC_TAB["weighted_per_start"]["town_only"], 22366, 59108, "ASSUMED", "oak_dc_2026",
      "Town-only statutory DC per start, same weighting (rates SOURCED, mix ASSUMED). Compare with realised m_dc_per_unit.", "$/start", "H"),
    P("m_infra_per_unit", 70000, 50000, 100000, "ASSUMED", "spec", "Growth-related capital need per new unit", "$/unit", "H"),
    P("m_tax_bill", 5757, 5200, 6400, "SOURCED", "fir26",
      "Average residential property tax per home, 2025 (Town + Region + education): FIR 2024 Schedule 26 residential levy $482,946,418 ÷ ≈88,000 homes (2021 Census 76,179 + 2022–24 completions 11,831), × 1.0491 (2025 increase). Re-verified 2026-11-26 against the FIR file; implied average CVA ≈$690K × 2025 rate $834.63/$100K = $5,756. 2026: $850.96/$100K (+1.96%, Town 2026 Budget) → ≈$5,870. A derived average, not a median.", "$/yr", "H"),
    P("m_dc_reserve0", 295.2, 285.3, 295.2, "SOURCED", "oak_dc_reserve", "Town DC reserve funds, closing balance 31 Dec 2025 $295.247M (opening $285.283M, range low); $92.796M after approved commitments (still in the reserve, so not used as the range). Re-verified 2026-11-26 against Appendix A.", "$M", "H"),
    P("m_backlog0", 600, 400, 900, "ASSUMED", "oak_camp",
      "Infrastructure backlog 2025: no published stock figure. The 2026 Corporate Asset Management Plan gives a $4.9B asset base and an $82.7M/yr renewal need; the backlog level stays a placeholder.", "$M", "H"),
    P("m_dc_cap_share", 0.4, 0.2, 0.6, "ASSUMED", "oak_dc_reserve", "Share of extra capital spending drawn from the DC reserve (2025: $32.1M of $202.2M capital came from DCs ≈ 16%; growth-heavy projects use more)", "share", "H"),
    P("m_tax_elast", -0.05, -0.1, 0.0, "ASSUMED", "spec", "Starts % per +1 pp tax-rate change", "", "H"),
    # Placed policies (Mayor: place a policy on the map; research/P2_spec.md §6, web/data/sim/oakville_sites.json)
    P("m_place_upzone", 0.3, 0.2, 0.6, "ASSUMED", "upzone_akl",
      "Faster build-out of a placed area's remaining planned capacity after as-of-right upzoning (0.3 = 30% faster than trend). P2 spec §6 range from Auckland's 2016 upzoning (Greenaway-McGrevy & Phillips 2023, J. Urban Econ. 136:103555); the magnitude has not been extracted from the paper.", "share", "H"),
    P("m_place_horizon", 25, 20, 35, "ASSUMED", "ropa48",
      "Years over which an area's planned capacity is built on trend (2026→2051, the Growth Plan / Halton ROP horizon)", "yr", "H"),
    P("m_place_ramp", 3, 2, 5, "ASSUMED", "spec", "Years from a placed zoning by-law to full effect (pre-application, site plan, permit); first starts the year after it is in force", "yr", "H"),
    P("m_place_toc_years", 10, 7, 15, "ASSUMED", "on_toc_oak", "Years to build out a GO-station transit-oriented community once it is fast-tracked", "yr", "H"),
    P("m_place_toc_delivery", 0.7, 0.5, 1.0, "ASSUMED", "on_toc_oak", "Share of a transit-oriented community's announced homes actually built (same as the Province's Oakville GO TOC object)", "share", "H"),
    P("m_place_plex_uptake", 0.03, 0.01, 0.1, "ASSUMED", "spec",
      "Share of eligible lots converted to 4-plexes within 10 years of an as-of-right by-law (P2 spec §6: 0.02–0.10; no Canadian causal estimate verified, so widened down to 0.01). Ontario already allows 3 units per lot (Bill 23, 2022).", "share", "H"),
    P("m_place_plex_lots", 0.55, 0.45, 0.65, "ASSUMED", "spec", "Share of a ward's homes on detached/semi lots eligible for a 4-plex (Census structure-type split not ingested)", "share", "H"),
    P("m_place_plex_net", 1.5, 1.0, 3.0, "ASSUMED", "spec", "Net new homes per converted lot (a 4-plex replaces a house that already has up to 3 permitted units)", "homes", "H"),
    P("m_place_generic_cap", 0.03, 0.01, 0.06, "ASSUMED", "spec", "Planned transit-area capacity as a share of today's households, for towns without site data", "share", "H"),
]

INDICATORS = [
    {"id": "pop", "label": "Population", "unit": "persons", "fmt": "int", "mechanic": "lifecycle-aging", "geo": "P/T, CMA", "baseline": "StatCan 17-10-0057 M1"},
    {"id": "npr_share", "label": "NPR share", "unit": "% of population", "fmt": "pct", "mechanic": "immigration-attractiveness", "geo": "P/T", "baseline": "IRCC target path (5% by end-2027)"},
    {"id": "starts", "label": "Housing starts", "unit": "homes/yr", "fmt": "int", "mechanic": "rci-demand", "geo": "P/T, CMA", "baseline": "2025 actual held (≈ CMHC BAU)"},
    {"id": "gap_pbo", "label": "Housing gap (PBO vacancy definition)", "unit": "homes", "fmt": "int", "mechanic": "rci-demand", "geo": "Canada, P/T", "baseline": "PBO RP-2526-007: 690K by 2035"},
    {"id": "gap_cmhc", "label": "Housing gap (CMHC affordability definition)", "unit": "homes", "fmt": "int", "mechanic": "rci-demand", "geo": "Canada", "baseline": "CMHC 2025: ≈2.6M by 2035"},
    {"id": "price", "label": "Real home-price index Δ", "unit": "% vs baseline", "fmt": "pctd", "mechanic": "supply-demand-pricing", "geo": "P/T, CMA", "baseline": "no official forecast: Δ only"},
    {"id": "rent", "label": "Rent index Δ", "unit": "% vs baseline", "fmt": "pctd", "mechanic": "supply-demand-pricing", "geo": "P/T, CMA", "baseline": "no official forecast: Δ only"},
    {"id": "gdp", "label": "Real GDP", "unit": "$B (2025 $)", "fmt": "bn", "mechanic": "labor-market", "geo": "Canada, P/T", "baseline": "PBO EFO Oct 2026"},
    {"id": "gdp_pc", "label": "Real GDP per person", "unit": "$ (2025 $)", "fmt": "int", "mechanic": "labor-market", "geo": "Canada", "baseline": "PBO EFO / StatCan M1"},
    {"id": "unemp", "label": "Unemployment rate", "unit": "%", "fmt": "pct", "mechanic": "labor-market", "geo": "Canada", "baseline": "Budget 2026 track"},
    {"id": "deficit", "label": "Budget balance", "unit": "% of GDP", "fmt": "pct", "mechanic": "budget-treasury", "geo": "Canada", "baseline": "Budget 2026"},
    {"id": "debt", "label": "Federal debt", "unit": "% of GDP", "fmt": "pct", "mechanic": "loans-debt", "geo": "Canada", "baseline": "Budget 2026"},
    {"id": "health", "label": "Health access index (illustrative)", "unit": "index 2025=100", "fmt": "f1", "mechanic": "service-coverage", "geo": "P/T", "baseline": "flat (trend-only)", "illustrative": True},
    {"id": "csi", "label": "Crime Severity Index trend (illustrative)", "unit": "index", "fmt": "f1", "mechanic": "crime-policing", "geo": "P/T", "baseline": "2015–25 log-linear trend", "illustrative": True},
]
MAYOR_INDICATORS = [
    {"id": "m_pledge", "label": "Homes started since 2023 vs pledge", "unit": "homes", "fmt": "int", "mechanic": "zoning"},
    {"id": "m_starts", "label": "Housing starts", "unit": "homes/yr", "fmt": "int", "mechanic": "rci-demand"},
    {"id": "m_pop", "label": "Population", "unit": "persons", "fmt": "int", "mechanic": "lifecycle-aging"},
    {"id": "m_hh", "label": "Households", "unit": "households", "fmt": "int", "mechanic": "lifecycle-aging"},
    {"id": "m_tax", "label": "Average residential tax bill", "unit": "$/yr", "fmt": "int", "mechanic": "taxation", "needs": "fiscal"},
    {"id": "m_dc", "label": "DC reserve", "unit": "$M", "fmt": "f1", "mechanic": "budget-treasury", "needs": "dc"},
    {"id": "m_backlog", "label": "Infrastructure backlog", "unit": "$M", "fmt": "f1", "mechanic": "budget-treasury", "needs": "fiscal"},
]

PRESETS = [
    {"id": "current", "role": "pm", "label": "Current federal plan", "levers": {}, "external": "status_quo",
     "narrative": ["This is the plan as announced: 380K PR, 370K temporary arrivals, NPR 5% by end-2027.",
                   "Deltas are ~0 by construction because the sim models differences from official baselines.",
                   "Bands are zero at status quo; StatCan's low/high scenarios show baseline uncertainty instead."],
     "look_at": ["pop", "gap_pbo", "deficit"]},
    {"id": "imm2023", "role": "pm", "label": "Return to 2023 immigration levels", "levers": {"L1": 465000, "L2": 600000}, "external": "status_quo",
     "narrative": ["What if inflows went back to the 2023 pace (471K PR actual; the 2024–26 plan targeted 485K for 2024)?",
                   "More residents raise total GDP but households grow faster than the housing stock.",
                   "Watch the housing gap and rents rise while GDP per person barely moves."],
     "look_at": ["npr_share", "gap_pbo", "gdp", "gdp_pc", "rent"]},
    {"id": "bch", "role": "pm", "label": "Build Canada Homes: plan vs miss by 30%", "levers": {"L3": 1.46 * 0.7}, "external": "status_quo",
     "branch": {"label": "BCH hits plan", "levers": {}},
     "narrative": ["Federal non-market building is small relative to ~260K annual starts.",
                   "Missing the plan by 30% cuts only a few thousand homes per year.",
                   "Compare the two branches: the gap barely moves either way."],
     "look_at": ["starts", "gap_pbo", "price"]},
    {"id": "tariff", "role": "pm", "label": "US tariff escalation vs CUSMA renewal", "levers": {}, "external": "severe",
     "branch": {"label": "De-escalation", "levers": {}, "external": "deescalate"},
     "narrative": ["Trade shocks hit Ontario and Quebec manufacturing hardest.",
                   "A Scenario-2-style escalation cuts the level of real GDP by about 2% and raises unemployment.",
                   "Lower revenue and higher EI widen the deficit relative to Budget 2026."],
     "look_at": ["gdp", "unemp", "deficit"]},
    {"id": "health", "role": "pm", "label": "Health workforce expansion (illustrative)", "levers": {}, "external": "status_quo", "health_supply": 0.10,
     "narrative": ["+10% physician supply (graduates + economic-class IMGs) by 2035, phased in.",
                   "Evidence linking supply to wait times is weak; this shows the direction, not a forecast.",
                   "The access index is hatched: treat it as illustrative."],
     "look_at": ["health"]},
    {"id": "oakville", "role": "mayor", "muni": "3524001", "label": "Oakville: 33,000-homes pledge vs current pace", "levers": {"M3": 50, "M4": "on", "M1": 0.8, "M6": 10},
     "narrative": ["Approvals and MTSA density at maximum, DCs cut 20%, CIP grants raised.",
                   "Municipal levers move starts by tens of percent at most; the market sets the rest.",
                   "Look at what the DC reserve and backlog do when growth outpaces charges."],
     "look_at": ["m_pledge", "m_dc", "m_tax", "m_backlog"]},
]


# --- P2 world conditions (externals, not levers): Bank of Canada policy rate (P2 #1) and oil price (P2 #4) ---
# The PM does not set either. Each is a scenario the player can choose; status quo = 0 delta vs the official baselines.
# Coefficients live in WORLD_PARAMS (appended after every other coefficient so Monte-Carlo draws of existing params are
# unchanged). Spec: research/P2_spec.md §1, §4. Verified 2026-11-26 (secondary sources tagged in notes).
U_P2 = {
    "boc_fad": "https://www.bankofcanada.ca/2026/10/fad-press-release-2026-10-28/",
    "boc_rates": "https://www.bankofcanada.ca/rates/interest-rates/canadian-interest-rates/",
    "mtg5": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3410014501",
    "fin_mkt": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1010012201",
    "dsr": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1110006501",
    "boc_fsr": "https://www.bankofcanada.ca/publications/fsr/",
    "dms": "https://budget.canada.ca/2026/report-rapport/anx2-en.html",
    "ab_nbc": "https://www.nbc.ca/content/dam/bnc/taux-analyses/analyse-eco/budget/alberta-budget.pdf",
    "ab_bmo": "https://economics.bmo.com/en/publications/detail/c193a93d-d6f6-4b3b-9b9b-b90ab7055afd",
    "ab_deck": "https://open.alberta.ca/dataset/ff95192a-5373-4510-9397-608e29be67e8/resource/dd976ede-ce38-4c77-a41b-c12d2bcf6fc5/download/tbf-investor-relations-presentations-province-of-alberta-investor-update-europe-2026-06.pdf",
    "sk_nbc": "https://www.nbc.ca/content/dam/bnc/taux-analyses/analyse-eco/budget/saskatchewan-budget.pdf",
    "sk_budget": "https://budget.saskatchewan.ca/f/47i547mqkjc4xevocxv2v7hr9ptn36/2026-27-Budget-Document-WEB.pdf",
    "nl_nbc": "https://nbc.ca/content/dam/bnc/taux-analyses/analyse-eco/budget/new-found-land-budget.pdf",
    "gdp_ind": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3610040201",
}
for _k, _v in {
    "boc_pass": "pass-through of the policy rate to the 5-year mortgage rate", "mtg_roll": "share of fixed-rate mortgages renewing each year",
    "hh_var_share": "share of household debt at variable rates", "eps_starts_rate": "housing-starts response to mortgage rates (next year)",
    "eps_price_rate": "home-price response to mortgage rates", "kappa_dsr": "debt-service ratio per point of effective household rate",
    "gov_pass": "pass-through of the policy rate to federal borrowing costs", "gov_roll": "share of federal market debt repriced each year",
    "fed_mkt_debt": "federal market debt", "wti_rev_ab": "Alberta revenue per US$1 WTI", "wti_rev_sk": "Saskatchewan revenue per US$1 WTI",
    "wti_rev_nl": "Newfoundland and Labrador revenue per US$1 oil", "wti_ref": "oil price the provincial budgets plan on",
    "wti_gdp_ab": "Alberta real GDP elasticity to the oil price", "wti_gdp_sk": "Saskatchewan real GDP elasticity to the oil price",
    "wti_gdp_nl": "Newfoundland and Labrador real GDP elasticity to the oil price",
}.items():
    LABELS[_k] = _v


def world_params() -> list[dict]:
    W = lambda pid, v, lo, hi, st, url, note, unit, mod: P(pid, v, lo, hi, st, U_P2.get(url, url), note, unit, mod)
    return [
        # rates (P2 #1)
        W("boc_pass", 0.6, 0.4, 0.9, "ASSUMED", "mtg5", "Δ 5-yr conventional mortgage rate (StatCan 34-10-0145, v733833) per Δ overnight target (10-10-0122). Not yet regressed; 2022–23 hikes moved the 5-yr rate ≈0.85× (range hi).", "pp/pp", "P2r"),
        W("mtg_roll", 0.2, 0.15, 0.3, "ASSUMED", "boc_fsr", "5-year terms dominate, so ≈1/5 of fixed-rate balances renew each year (BoC FSR renewal discussion; share not extracted).", "/yr", "P2r"),
        W("hh_var_share", 0.3, 0.2, 0.4, "ASSUMED", "boc_fsr", "Variable-rate mortgages + HELOCs + other floating debt reprice with the policy rate within the year (BoC FSR: ≈1/3 of mortgages variable in 2022).", "share", "P2r"),
        W("eps_starts_rate", -0.08, -0.15, -0.03, "ASSUMED", "spec", "Semi-elasticity of starts to the 5-yr mortgage rate, applied with a 1-year lag. No verified Canadian peer-reviewed estimate (P2 spec §1).", "per pp", "P2r"),
        W("eps_price_rate", -0.05, -0.10, -0.02, "ASSUMED", "spec", "Semi-elasticity of real home prices to the 5-yr mortgage rate; stacks on the supply/demand price channel.", "per pp", "P2r"),
        W("kappa_dsr", 0.9, 0.6, 1.2, "ASSUMED", "dsr", "pp of household debt-service ratio (StatCan 11-10-0065) per pp of effective household interest rate. Backtest 2021→2023: DSR 13.72%→15.13% (SA, v1001696813).", "pp/pp", "P2r"),
        W("gov_pass", 0.8, 0.5, 1.0, "ASSUMED", "fin_mkt", "Pass-through of the policy rate to the average yield on new federal borrowing (T-bills ≈1, long bonds less).", "pp/pp", "P2r"),
        W("gov_roll", 0.25, 0.2, 0.35, "ASSUMED", "dms", "Share of federal market debt repriced per year (T-bills + maturing bonds); Debt Management Strategy, Budget 2026 Annex 2 (share not extracted).", "/yr", "P2r"),
        W("fed_mkt_debt", 1400.0, 1300.0, 1500.0, "ASSUMED", "dms", "Federal market debt stock, $B (order of magnitude from the Debt Management Strategy; exact figure not extracted). Interest on the baseline stock is in the Budget 2026 baseline; only the Δ from a rate change is added.", "$B", "P2r"),
        # oil (P2 #4)
        W("wti_rev_ab", 0.68, 0.60, 0.80, "SOURCED", "ab_nbc", "Alberta Budget 2026 sensitivity: US$1/bbl WTI ≈ $680M/yr (NBC 2026-02-26 and BMO both report it; down from $750M in Budget 2025 = range hi). Primary fiscal-plan table not fetched.", "$B per US$1", "P2o"),
        W("wti_rev_sk", 0.016, 0.014, 0.018, "SOURCED", "sk_nbc", "Saskatchewan Budget 2026-27 sensitivity: US$1/bbl WTI ≈ $16.0M (NBC 2026-03-18; $17.9M in Budget 2025 = range hi).", "$B per US$1", "P2o"),
        W("wti_rev_nl", 0.033, 0.029, 0.037, "SOURCED", "nl_nbc", "Newfoundland and Labrador Budget 2026 sensitivity: US$1/bbl Brent ≈ $33M (NBC; $29M in Budget 2025 = range lo). Brent and WTI are assumed to move together.", "$B per US$1", "P2o"),
        W("wti_ref", 65.0, 59.75, 79.0, "SOURCED", "ab_deck", "Budget oil-price plans: AB WTI US$60.50 (2026-27) → 67.50 (2028-29), SK WTI 59.75, NL Brent 79. Used only to turn a US$ change into a % change for the GDP channel.", "US$/bbl", "P2o"),
        W("wti_gdp_ab", 0.10, 0.05, 0.20, "ASSUMED", "gdp_ind", "% real GDP per % oil price (Alberta; mining/oil & gas ≈ a quarter of GDP, StatCan 36-10-0402).", "", "P2o"),
        W("wti_gdp_sk", 0.06, 0.03, 0.12, "ASSUMED", "gdp_ind", "% real GDP per % oil price (Saskatchewan; oil smaller than in AB, potash separate).", "", "P2o"),
        W("wti_gdp_nl", 0.08, 0.04, 0.16, "ASSUMED", "gdp_ind", "% real GDP per % oil price (Newfoundland and Labrador offshore).", "", "P2o"),
    ]


WORLD = [
    {"id": "BOC", "label": "Bank of Canada policy rate (world condition)", "kind": "range", "min": 0.25, "max": 6.0, "step": 0.25, "current": 2.5,
     "unit": "% policy rate", "world": True, "status": "SOURCED", "url": U_P2["boc_fad"], "controller": "Bank of Canada (independent of the government)",
     "presets": [[2.5, "boc_hold: hold at 2.50%"], [3.5, "boc_hike100: +100 bp"], [1.5, "boc_cut100: −100 bp"]],
     "note": "Not a lever: the Bank of Canada sets it independently. Raised 25 bp to 2.50% on 2026-10-28. The MPR publishes no rate path, so any path here is a canciv scenario held from the year you set it, anchored to the Oct 2026 MPR (CPI ≈3% through 2027, ≈2% by mid-2028).",
     "channels": ["5-yr mortgage rate", "housing starts (1-yr lag)", "home prices", "household debt-service ratio", "federal interest costs"]},
    {"id": "WTI", "label": "Oil price vs provincial budget plans (world condition)", "kind": "range", "min": -25, "max": 35, "step": 5, "current": 0,
     "unit": "US$/bbl vs plan", "world": True, "status": "SOURCED", "url": U_P2["ab_deck"], "controller": "World oil market",
     "presets": [[0, "Budget plans (AB WTI 60.50, SK 59.75, NL Brent 79)"], [10, "+US$10/bbl"], [-10, "−US$10/bbl"]],
     "linear_band": 10,
     "note": "Not a lever: set by world markets. Change vs each province's Budget 2026 oil-price plan, held for every year. Revenue uses the budgets' own US$1 sensitivities (AB $680M, SK $16M, NL $33M); they are linear approximations, less reliable beyond ±US$10.",
     "channels": ["AB/SK/NL resource revenue", "AB/SK/NL real GDP", "provincial unemployment (Okun)", "federal revenue via GDP"]},
]

WORLD_INDICATORS = [
    {"id": "mtg_rate", "label": "5-year mortgage rate Δ", "unit": "pp vs baseline", "fmt": "pct", "mechanic": "loans-debt", "geo": "Canada", "baseline": "no official forecast: Δ only (StatCan 34-10-0145)", "trust": "model"},
    {"id": "dsr", "label": "Household debt-service ratio", "unit": "% of disposable income", "fmt": "pct", "mechanic": "loans-debt", "geo": "Canada", "baseline": "StatCan 11-10-0065, 2026Q2 14.52% held", "trust": "model"},
    {"id": "prov_rev", "label": "Provincial resource revenue Δ", "unit": "$B/yr", "fmt": "bn", "mechanic": "budget-treasury", "geo": "AB, SK, NL", "baseline": "Budget 2026 plans: Δ only", "trust": "model"},
]
DSR_BASE = {"value": 14.52, "period": "2026Q2", "vector": "v1001696813", "url": U_P2["dsr"]}
# Backtest anchors for the rate channel (P2 §1 test 3): annual averages of the BoC target and SA DSR (11-10-0065, v1001696813).
BOC_BACKTEST = {"policy_avg": {"2021": 0.25, "2022": 1.98, "2023": 4.77}, "policy_url": U_P2["boc_rates"],
                "dsr_avg": {"2021": 13.72, "2022": 14.22, "2023": 15.13}, "dsr_url": U_P2["dsr"],
                "note": "Policy averages computed from BoC announcement dates (0.25→4.25% during 2022; 4.50→5.00% in 2023). DSR = mean of the four SA quarters."}

PRESETS += [
    {"id": "boc_hike100", "role": "pm", "label": "World: Bank of Canada +100 bp vs −100 bp", "levers": {"BOC": 3.5}, "external": "status_quo",
     "branch": {"label": "boc_cut100: −100 bp", "levers": {"BOC": 1.5}},
     "narrative": ["The Bank of Canada, not the Prime Minister, sets the policy rate. This is a world condition you can only react to.",
                   "A hike passes partly into 5-year mortgage rates, cools starts the following year and nudges prices down.",
                   "Debt-service ratios climb as mortgages renew over about five years; federal interest costs rise as debt reprices."],
     "look_at": ["mtg_rate", "starts", "price", "dsr", "deficit"]},
    {"id": "oil10", "role": "pm", "label": "World: oil +US$10 vs −US$10", "levers": {"WTI": 10}, "external": "status_quo",
     "branch": {"label": "−US$10/bbl", "levers": {"WTI": -10}},
     "narrative": ["Oil prices are set by world markets; provinces budget on a plan price and publish how much each US$1 is worth.",
                   "Alberta gains about $0.68B a year per US$1; Saskatchewan and Newfoundland and Labrador far less.",
                   "Other provinces see no direct effect; the federal budget moves only through national GDP."],
     "look_at": ["prov_rev", "gdp", "unemp"]},
]

EVENTS = [
    {"year": 2026, "label": "Bill C-14 (bail & sentencing) in force 15 Jul 2026 — effect not estimable yet; see literature", "url": U["c14"]},
    {"year": 2027, "label": "One-time TR→PR measures (2026–2028 Levels Plan): up to 33,000 workers + ~115,000 protected persons", "url": U["levels_2628"]},
    *[{"year": y, "label": f"CUSMA annual joint review (1 Jul {y})", "url": "https://ustr.gov/about/policy-offices/press-office/press-releases/2026/july/ambassador-greer-issues-statement-usmca-joint-review"} for y in range(2027, 2036)],
    {"year": 2036, "label": "CUSMA expiry unless renewed", "url": "https://ustr.gov/about/policy-offices/press-office/press-releases/2026/july/ambassador-greer-issues-statement-usmca-joint-review"},
]


def _fit_trend(series: dict) -> tuple[float, float, float]:
    """Log-linear fit 2015–2025: (g, intercept at 2025, residual σ)."""
    pts = [(int(y), math.log(v)) for y, v in series.items() if v and int(y) >= 2015]
    n = len(pts)
    mx = sum(x for x, _ in pts) / n
    my = sum(y for _, y in pts) / n
    g = sum((x - mx) * (y - my) for x, y in pts) / sum((x - mx) ** 2 for x, _ in pts)
    a = my - g * mx
    res = [y - (a + g * x) for x, y in pts]
    sd = (sum(r * r for r in res) / max(1, n - 2)) ** 0.5
    return g, a + g * 2025, sd


def _annual_jul_jun(quarters, vals, year):
    """Sum quarterly flows Jul(year)…Apr(year+1): the July 1→July 1 change."""
    keys = [f"{year}-07", f"{year}-10", f"{year + 1}-01", f"{year + 1}-04"]
    idx = [quarters.index(k) for k in keys if k in quarters]
    if len(idx) < 4:
        return None
    out = [vals[i] for i in idx]
    return None if any(v is None for v in out) else sum(out)


def baseline() -> tuple[dict, dict]:
    proj = load_interim("ca_projections")
    pe = load_interim("ca_popest")
    im = load_interim("ca_immigration")
    hm = load_interim("ca_housing_market")
    cr = load_interim("ca_crime")
    gp = load_interim("ca_gdp_prov")
    munis = json.loads((WEB_DATA / "municipalities.json").read_text())["municipalities"]
    csd_pop = load_interim("ca_popest_csd")["csds"]
    hist = load_interim("ca_sim_history")

    ys = [str(y) for y in YEARS]
    scen = {}
    for sc in ["M1", "LG", "HG", "FA", "SA"]:
        scen[sc] = {g: [proj["geos"][g]["by_scenario"][sc]["All ages"][y] for y in ys] for g in ["01", *PROVS]
                    if sc in proj["geos"][g]["by_scenario"]}
    age65 = {g: [proj["geos"][g]["by_scenario"]["M1"]["65 years and over"][y] for y in ys] for g in ["01", *PROVS]}

    # NPR stock (StatCan 17-10-0121), July 1 2025
    q = im["npr_stock"]["quarters"]
    j25 = q.index("2025-07-01")
    npr25 = {g: im["npr_stock"]["by_geo"][g]["Total, non-permanent residents"][j25] for g in ["01", *PROVS]}

    # PR provincial share 2023–25 (IRCC open data)
    months = im["pr_admissions"]["months"] if "months" in im["pr_admissions"] else im["months"]
    sel = [i for i, m in enumerate(months) if m[:4] in ("2023", "2024", "2025")]
    tot = {p: sum((im["pr_admissions"]["by_province"].get(p) or [0] * len(months))[i] or 0 for i in sel) for p in PROVS}
    s = sum(tot.values())
    sh_pr = {p: tot[p] / s for p in PROVS}

    # Starts by province: CMA starts 2023-25 mapped to province (proxy; non-CMA starts not in table), scaled to the
    # national 2025 total 259,028 (34-10-0126). Territories (no CMA) by population share.
    cma_prov = {}
    for k, c in hm["starts"]["cmas"].items():
        tail = c["name"].split(", ")[-1].split("/")[0]
        cma_prov[k] = PNAME.get(tail)
    st = {p: 0.0 for p in PROVS}
    for k, c in hm["starts"]["cmas"].items():
        if cma_prov.get(k):
            st[cma_prov[k]] += sum(c["annual"]["starts"].get(y) or 0 for y in ("2023", "2024", "2025"))
    terr = sum(scen["M1"][p][0] for p in ("60", "61", "62")) / scen["M1"]["01"][0]
    sst = sum(st.values())
    starts_share = {p: (st[p] / sst) * (1 - terr) for p in PROVS}
    for p in PROVS:
        if p in ("60", "61", "62") or st[p] == 0:  # no CMA in the table (territories, PEI): population share
            starts_share[p] = scen["M1"][p][0] / scen["M1"]["01"][0]
    starts_nat = 259028

    # GDP shares (nominal, market prices) and manufacturing exposure (31-33 share of provincial GDP)
    gm = gp["gdp_market_nominal"]
    gdp_share = {p: gm[p] / gm["01"] for p in PROVS}
    mfg = {p: (gp["current"][p].get("31-33") or 0) / gp["current"][p]["T001"] for p in PROVS}
    nat_mfg = sum(mfg[p] * gdp_share[p] for p in PROVS)
    tariff_expo = {p: round(mfg[p] / nat_mfg, 3) for p in PROVS}

    # CSI trend (35-10-0026)
    csi = {}
    for g in ["01", *PROVS]:
        src = cr["canada"]["01"] if g == "01" else cr["provinces"][g]
        gr, lvl, sd = _fit_trend(src["csi"])
        csi[g] = {"g": round(gr, 5), "csi_2025": src["csi"]["2025"], "sigma": round(sd, 4)}

    # Economic + fiscal track
    real_g = {2025: None, 2026: 0.9, 2027: 1.5, 2028: 1.7, 2029: 1.8, 2030: 1.8}
    ngdp, rgdp = {}, {}
    ngdp[2026] = 3427.0
    rgdp[2026] = 3427.0 / 1.028  # in 2025 $ (≈2.8% deflator 2026; ASSUMED)
    rgdp[2025] = rgdp[2026] / 1.009
    ngdp[2025] = rgdp[2025]
    for y in range(2027, 2041):
        g = real_g.get(y, 1.8)
        rgdp[y] = rgdp[y - 1] * (1 + g / 100)
        ngdp[y] = ngdp[y - 1] * (1 + g / 100) * 1.02
    defl = {2025: -1.2, 2026: -1.8, 2027: -1.8, 2028: -1.6, 2029: -1.4, 2030: -1.3}
    bal = {y: defl.get(y, -1.3) for y in YEARS}
    debt = {2025: 39.6}
    for y in YEARS[1:]:
        g = ngdp[y] / ngdp[y - 1] - 1
        debt[y] = debt[y - 1] / (1 + g) - bal[y]
    unemp = {2025: 6.9, 2026: 6.6, 2027: 6.4, 2028: 6.2, 2029: 6.0, 2030: 5.8}
    unemp = {y: unemp.get(y, 5.8) for y in YEARS}
    cht = {2026: 57.4, 2027: 57.4 * 1.05}
    for y in range(2028, 2041):
        g3 = sum(ngdp[k] / ngdp[k - 1] - 1 for k in (y - 3, y - 2, y - 1) if k - 1 in ngdp) / 3
        cht[y] = cht[y - 1] * (1 + max(0.03, g3))
    defence = {}
    for y in YEARS:
        defence[y] = 2.0 if y <= 2025 else (2 + (4 - 2) * (y - 2025) / 5 if y <= 2030 else (4 + (y - 2030) / 5 if y <= 2035 else 5.0))

    # Housing gap references
    gap_pbo = {y: round(690000 * max(0, y - 2024) / 11) for y in YEARS}
    gap_cmhc = {y: round(2_600_000 * max(0, y - 2024) / 11) for y in YEARS}

    # NPR baseline share path: 2025 actual → 5% end-2027 → PR=1%/yr era, held at 5% (ASSUMED after 2027)
    n25 = npr25["01"] / scen["M1"]["01"][0]
    npr_path = {2025: n25, 2026: n25 + (0.05 - n25) * 0.5, 2027: 0.05}
    npr_path = {y: npr_path.get(y, 0.05) for y in YEARS}

    # CMAs (for downscaling by population share within province)
    cmas = {}
    for k, c in pe["cma"].items():
        tail = c["name"].split(", ")[-1].split("/")[0]
        p = PNAME.get(tail)
        if p:
            cmas[k] = {"name": c["name"].split(" (")[0], "prov": p, "pop_2025": c["pop"][-1]}
    for k, c in hm["starts"]["cmas"].items():
        if k in cmas:
            cmas[k]["starts"] = {y: c["annual"]["starts"].get(y) for y in ("2016", "2017", "2018", "2019", "2020", "2021", "2022", "2023", "2024", "2025")}
    mun = {}
    for m in munis:
        p = m["state"] if m.get("state") in PROVS else None
        if not p:
            p = next((PNAME.get(s) or s for s in (m.get("states") or [])), None)
        p = p if p in PROVS else {v: k for k, v in ABBR.items()}.get(p)
        mun[m["id"]] = {"name": m["name"], "prov": p, "pop_2021": m.get("population"), "pop_2016": m.get("population_2016"),
                        "pop_2025": (csd_pop.get(m["id"], {}).get("pop") or {}).get("2025"),
                        "x": m.get("x"), "y": m.get("y"), "cell": m.get("cell"),
                        "cma": m.get("cma"), "cma_name": m.get("cma_name")}

    base = {
        "version": 1, "as_of": AS_OF, "years": YEARS, "provinces": PROVS, "abbr": ABBR,
        "footer": "Policy inventory as of 26 Nov 2026; baselines: Budget 2026, PBO EFO Oct 2026, BoC MPR Oct 2026, StatCan 17-20-0003 (Jan 2026)",
        "pop": {"source": "StatCan 17-10-0057 (projections, Jan 2026)", "url": U["proj"], "reference": "M1", "scenarios": scen},
        "pop65": {"source": "StatCan 17-10-0057 M1, 65+", "by_geo": age65},
        "npr_2025": npr25, "npr_share_path": {"values": npr_path, "source": "IRCC target: 5% by end-2027; held after (ASSUMED)", "url": U["cow"]},
        "sh_pr": {"values": sh_pr, "source": "IRCC PR admissions by province, 2023–25", "url": U["ircc_open"]},
        "starts": {"national_2025": starts_nat, "share": starts_share, "url": U["starts"],
                   "source": "34-10-0126 2025 total held flat (≈ CMHC BAU 2.7M completions 2025–35); provincial split = CMA starts share 2023–25 (proxy, ASSUMED)"},
        "gdp": {"real": {y: round(rgdp[y], 1) for y in YEARS}, "nominal": {y: round(ngdp[y], 1) for y in YEARS},
                "share": gdp_share, "tariff_exposure": tariff_expo,
                "source": "PBO EFO Oct 2026 real growth 0.9/1.5/1.7/1.8/1.8 (2026–30), 1.8 after (ASSUMED); nominal $3,427B 2026 (Budget 2026)",
                "url": U["pbo_efo"]},
        "unemp": {"values": unemp, "source": "Budget 2026 track 6.6 → 5.8% (2026–30), held after", "url": U["budget_anx1"]},
        "fiscal": {"balance_pct": bal, "debt_pct": {y: round(v, 2) for y, v in debt.items()}, "cht": {y: round(v, 2) for y, v in cht.items()},
                   "defence_pct": defence, "source": "Budget 2026 deficit path (PBO NT-2627-016); −1.3% held after 2030-31 (ASSUMED); debt rolled forward",
                   "url": U["pbo_anchor"]},
        "housing_gap": {"pbo": gap_pbo, "cmhc": gap_cmhc,
                        "note": "Both definitions shown. PBO (vacancy target): 690K by 2035; CMHC (restore 2019 affordability): ≈2.6M by 2035. The ≈4× difference is a definitional choice, not an error.",
                        "urls": [U["pbo_gap"], U["cmhc_gap"]]},
        "csi": {"by_geo": csi, "source": "StatCan CSI 2015–25 log-linear trend", "url": U["csi"]},
        "cmas": cmas, "municipalities": mun,
        "popest_pr": {g: {y: v for y, v in zip(pe["years_pr"], (pe["canada"] if g == "01" else pe["provinces"][g])["pop"]) if y in (2016, 2021, 2025)} for g in ["01", *PROVS]},
        "oakville": {"id": "3524001", "pledge": 33000, "pledge_year": 2031, "pledge_from": 2023, "url": U["oak_pledge"],
                     "starts": OAK["starts"], "completions": OAK["completions"],
                     "starts_src": "Halton Region Enhanced Growth Monitoring 2025/2026 (CMHC + Town survey)", "starts_url": U["halton_egm26"],
                     "levy_2025": OAK["levy_2025"], "capital_budget_2025": OAK["capital_budget_2025"],
                     "dc_collections_2025": OAK["dc_collections_2025"], "tax_per_100k_2025": OAK["tax_per_100k_2025"],
                     "fir_dc_earned_2024": OAK["fir_dc_earned_2024"], "fir_url": U["fir10"], "levy_url": U["oak_levy"], "dc_url": U["oak_dc_reserve"],
                     "dc_rates": {"single": OAK["dc_rate_single_2025"], "apt2": OAK["dc_rate_apt2_2025"], "url": U["oak_dc_rates"]},
                     "dc_by_unit_type": DC_TAB,
                     "starts_baseline": 2104, "completions_2025": 3543,
                     "starts_baseline_src": "2025 actual (Town State of Housing, Council 2026-09-08; Halton EGM 2026): 2,104 starts, 3,543 completions, 1,994 under construction",
                     "starts_baseline_url": U["oak_soh"],
                     "tax_per_100k": {"2025": OAK["tax_per_100k_2025"], "2026": 850.96}, "tax_per_100k_2026_url": U["oak_budget26"]},
        "events": EVENTS,
    }

    # --- backtest inputs (actuals) ---
    yrs = list(range(2015, 2026))
    im_q = im["intl_migration"]["quarters"]
    comp = {}
    for g in ["01", *PROVS]:
        bg = im["intl_migration"]["by_geo"][g]
        comp[g] = {k: {y: _annual_jul_jun(im_q, bg[k], y) for y in range(2015, 2025)} for k in
                   ["Immigrants", "Net emigration", "Net non-permanent residents", "Non-permanent residents, inflows", "Non-permanent residents, outflows"]}
    pops = {g: dict(zip(pe["years_pr"], (pe["canada"] if g == "01" else pe["provinces"][g])["pop"])) for g in ["01", *PROVS]}
    nq = im["npr_stock"]["quarters"]
    npr_act = {y: im["npr_stock"]["by_geo"]["01"]["Total, non-permanent residents"][nq.index(f"{y}-07-01")] for y in range(2021, 2027)}
    un = hm["starts"]["unkeyed"]["Census metropolitan areas"]["annual"]
    rent_nat = {}
    for y in [str(v) for v in yrs]:
        vals = [c["series"]["2br"].get(y) for c in hm["rents"]["cmas"].values()]
        w = [cmas.get(k, {}).get("pop_2025", 0) for k in hm["rents"]["cmas"]]
        pairs = [(v, ww) for v, ww in zip(vals, w) if v and ww]
        rent_nat[y] = sum(v * ww for v, ww in pairs) / sum(ww for _, ww in pairs) if pairs else None
    gf = load_interim("ca_gov_finance")
    fed_bal = gf["federal"]["flows"]["net_operating_balance"]
    # 17-10-0008 annual components (start-year keys) and 36-10-0222 GDP history; longer population for pre-sample rates
    hc = hist["components"]
    comp_annual = {g: {k: {int(y): v for y, v in hc[g][k].items()} for k in hc[g]} for g in ["01", *PROVS]}
    pop_long = {g: dict(zip(pe["years_pr_long"], pe["provinces_long"][g]["pop"])) for g in ["01", *PROVS]}
    gdp_hist = {k: {g: {int(y): v for y, v in hist["gdp"][k][g].items()} for g in ["01", *PROVS]} for k in ("nominal", "real_2017")}
    fl = gf["federal"]["flows"]
    fiscal_hist = {k: {int(y): v for y, v in fl[k].items() if v is not None} for k in ("revenue_1", "expense_2", "net_operating_balance")}
    bt = {"years": yrs, "pop": pops, "components": comp, "npr_stock": npr_act,
          "components_annual": comp_annual, "pop_long": pop_long, "gdp_hist": gdp_hist, "fiscal_hist": fiscal_hist,
          "cma_starts": un["starts"], "cma_completions": un["completions"], "rent_2br_cma_weighted": rent_nat,
          "csi": {y: cr["canada"]["01"]["csi"][y] for y in cr["canada"]["01"]["csi"]},
          "federal_net_operating_balance": fed_bal,
          "levels_plan_pr": {2016: 300000, 2017: 300000, 2018: 310000, 2019: 330000, 2020: 341000, 2021: 401000, 2022: 431645, 2023: 465000, 2024: 485000},
          "notes": {"pop": "StatCan 17-10-0009/0005 July 1 estimates (ca_popest)", "components": "17-10-0040 quarterly components, July→June sums",
                    "npr_stock": "17-10-0121 revised NPR series (Sep 2026)", "starts": "34-10-0126 CMA total", "rents": "CMHC avg 2br rent, CMA pop-weighted",
                    "components_annual": "17-10-0008 births, deaths, net interprovincial migration etc., July→June, keyed by start year",
                    "gdp": "36-10-0222 GDP at market prices, current and chained 2017 $", "fiscal": "GFS federal revenue, expense, net operating balance (10-10-0015), fiscal year keyed by start year"},
          "urls": [U["popest"], U["starts"], U["rents"], U["csi"], U["gfs"], U["comp"], U["gdp_hist"]]}
    # backtest fix contract (research/backtest_fix_contract.md §2): Public Accounts basis, revenue composition, one-off
    #   register, Finance / private-sector / BoC forecast benchmarks, hours worked (36-10-0480), BoC commodity prices.
    ff = load_interim("ca_fed_fiscal")
    bt["fiscal_pa"] = ff["frt_pa"]
    bt["rev_comp"] = ff["frt_rev_comp"]
    bt["oneoffs_note"] = ff["oneoffs_note"]
    bt["bench_fin"], bt["bench_psf"], bt["bench_boc"] = ff["bench_fin"], ff["bench_psf"], ff["bench_boc"]
    bt["hours"] = {"source": "StatCan 36-10-0480, hours worked for all jobs, all industries (thousands)", "url": ff["urls"]["hours"],
                   "status": "SOURCED", "by_geo": ff["hours"]}
    bt["bcpi"] = {"source": "Bank of Canada commodity price index, annual (USD, 1972=100)", "url": ff["urls"]["bcpi"],
                  "status": "SOURCED", "years": ff["bcpi"]}
    bt["oneoffs_fed"] = ff["oneoffs_fed"]
    return base, bt


def build() -> None:
    base, bt = baseline()
    th = params()
    reg = {
        "version": 1, "as_of": AS_OF, "engine_version": "sim-0.1",
        "badge": "Forecast — educational, not a prediction",
        "params": th, "mayor_params": MAYOR_PARAMS,
        "levers": {"pm": LEVERS_PM, "mayor": LEVERS_MAYOR, "external": EXTERNAL, "world": WORLD},
        "world_params": world_params(), "world_base": {"dsr": DSR_BASE},
        "series": QC_SERIES, "legal": {k: {**v, "as_of": AS_OF} for k, v in LEGAL.items()},
        "indicators": {"pm": INDICATORS + WORLD_INDICATORS, "mayor": MAYOR_INDICATORS},
        "presets": PRESETS,
        "status_defs": {"SOURCED": "Taken from a published estimate; click for the citation.",
                        "ASSUMED": "A plausible placeholder with a range; not yet sourced. Monte Carlo draws across the range.",
                        "baseline": "The official forecast (StatCan, Budget 2026, PBO, CMHC) the sim compares against; colours show the difference from it."},
        "mayor_data": {"fiscal": ["3524001"], "dc": ["35", "59", "48"], "mtsa": ["35"],
                       "note": "no comparable public data for this province"},
    }
    bt["boc_dsr"] = BOC_BACKTEST
    for p in th + MAYOR_PARAMS + reg["world_params"]:
        assert p["status"] in ("SOURCED", "ASSUMED") and p["url"], p["id"]
    gl = json.loads(VENDOR.read_text())
    write_web("sim/params.json", reg)
    write_web("sim/baseline.json", base)
    write_web("sim/glossary.json", gl)
    write_web("sim/backtest.json", bt)
    write_web("sim/fiscal_oneoffs.json", {"note": bt["oneoffs_note"], "items": bt["oneoffs_fed"]})


def check(web_dir: Path) -> list[tuple[str, str]]:
    out = []
    d = web_dir / "sim"
    if not (d / "params.json").exists():
        return [("NOTE", "sim/params.json not built (Play mode)")]
    reg = json.loads((d / "params.json").read_text())
    bad = [p["id"] for p in reg["params"] + reg["mayor_params"] + reg.get("world_params", []) if p["status"] not in ("SOURCED", "ASSUMED") or not p.get("url")]
    out.append(("FAIL" if bad else "PASS", f"sim params: {len(reg['params']) + len(reg['mayor_params'])} coefficients, all cited and flagged" if not bad else f"sim params uncited/unflagged: {bad}"))
    gl = json.loads((d / "glossary.json").read_text())
    out.append(("PASS" if gl.get("dataset_sha256") and gl.get("attribution") else "FAIL", f"sim glossary: {len(gl['mechanics'])} SimGrammar mechanics, CC-BY attribution + dataset sha"))
    b = json.loads((d / "baseline.json").read_text())
    ok = all(len(v) == len(b["years"]) for v in b["pop"]["scenarios"]["M1"].values())
    out.append(("PASS" if ok else "FAIL", f"sim baseline: {len(b['pop']['scenarios'])} StatCan scenarios × {len(b['pop']['scenarios']['M1'])} geos, {b['years'][0]}–{b['years'][-1]}"))
    lg = [l["id"] for l in reg["levers"]["pm"] if not (l.get("legal") or {}).get("stage")]
    out.append(("FAIL" if lg else "PASS", f"sim levers: legal-status metadata on all {len(reg['levers']['pm'])} PM levers" if not lg else f"levers without legal status: {lg}"))
    qs = (reg.get("series") or {}).get("qc_pr", {}).get("years", {})
    okq = bool(qs) and all(v.get("url") and v.get("status") in ("SOURCED", "ASSUMED") for v in qs.values())
    out.append(("PASS" if okq else "FAIL", f"sim series: qc_pr {sorted(qs)} cited" if okq else "sim series qc_pr missing/uncited"))
    dc = (b.get("oakville") or {}).get("dc_by_unit_type") or {}
    okd = len(dc.get("rows", [])) == 6 and dc.get("weighted_per_start", {}).get("built", 0) > 0
    out.append(("PASS" if okd else "FAIL", f"sim Oakville DCs: {len(dc.get('rows', []))} unit types x 3 tiers, weighted/start {dc.get('weighted_per_start')}" if okd else "Oakville dc_by_unit_type missing"))
    wl = (reg["levers"].get("world") or [])
    okw = len(wl) >= 2 and all(l.get("world") and l.get("url") and l.get("status") and l.get("current") is not None for l in wl)
    out.append(("PASS" if okw else "FAIL", f"sim world conditions: {[l['id'] for l in wl]} flagged world, cited, {len(reg.get('world_params', []))} coefficients" if okw else "sim world conditions missing/uncited"))
    sp = d / "oakville_sites.json"
    if sp.exists():
        S = json.loads(sp.read_text())
        bad = [x["id"] for x in S["sites"] if not x.get("url") or len(x.get("ring") or []) < 3 or len(x.get("xy") or []) != 2]
        bad += [w["id"] for w in S["wards"] if len(w["ring"]) < 3 or w.get("pop_share") is None]
        out.append(("FAIL" if bad or not S.get("sources") else "PASS", f"sim placement sites: {len(S['sites'])} MTSAs, {len(S['stations'])} GO stations, {len(S['wards'])} wards, cited" if not bad else f"sim placement sites malformed: {bad}"))
    return out
