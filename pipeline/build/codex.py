"""Civics codex (Civilopedia-style explainers) -> web/data/codex.json.

Hand-authored content; links verified by tests/test_codex.py inputs (see research/codex_sources.md).
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REQUIRES: list[str] = []
PRODUCES = ["codex.json"]

L = {
 "commons_process": ("House of Commons: the legislative process", "https://www.ourcommons.ca/procedure/our-procedure/LegislativeProcess/c_g_legislativeprocess-e.html"),
 "legisinfo": ("LEGISinfo: federal bills", "https://www.parl.ca/legisinfo/en/bills"),
 "senate": ("Senate of Canada: about", "https://sencanada.ca/en/about/"),
 "oic": ("Privy Council Office: Orders in Council", "https://www.canada.ca/en/privy-council/services/orders-in-council.html"),
 "oic_db": ("Orders in Council database", "https://orders-in-council.canada.ca/"),
 "gazette": ("Canada Gazette", "https://gazette.gc.ca/accueil-home-eng.html"),
 "justice_laws": ("Justice Laws website", "https://laws-lois.justice.gc.ca/eng/"),
 "constitution": ("Constitution Acts, 1867 to 1982", "https://laws-lois.justice.gc.ca/eng/const/page-1.html"),
 "s33": ("Charterpedia: section 33", "https://www.justice.gc.ca/eng/csj-sjc/rfc-dlc/ccrf-ccdl/check/art33.html"),
 "ola_bill": ("Ontario Legislature: how a bill becomes law", "https://ola.org/en/legislative-business/bills/how-ontario-bill-becomes-law"),
 "bc_bills": ("BC Legislature: bills and legislation", "https://www.leg.bc.ca/parliamentary-business/bills-and-legislation"),
 "ab_bills": ("Legislative Assembly of Alberta: bills", "https://www.assembly.ab.ca/assembly-business/bills"),
 "qc_bills": ("Assemblée nationale du Québec: bills", "https://www.assnat.qc.ca/en/travaux-parlementaires/projets-loi/index.html"),
 "on_laws": ("Ontario e-Laws", "https://www.ontario.ca/laws"),
 "bc_bylaws": ("BC: local government bylaws", "https://www2.gov.bc.ca/gov/content/governments/local-governments/governance-powers/bylaws"),
 "on_planning": ("Ontario: citizen's guide to land-use planning", "https://www.ontario.ca/document/citizens-guide-land-use-planning"),
 "on_pps": ("Ontario: Provincial Planning Statement, 2024", "https://www.ontario.ca/page/provincial-planning-statement-2024"),
 "on_dc": ("Ontario: development charges, community benefits and parkland", "https://www.ontario.ca/page/municipal-development-and-community-benefits-charges-and-parklands"),
 "on_strong": ("Ontario councillor's guide: strong-mayor powers", "https://www.ontario.ca/document/ontario-municipal-councillors-guide/10-strong-mayor-powers-and-duties"),
 "on_councillor": ("Ontario municipal councillor's guide", "https://www.ontario.ca/document/ontario-municipal-councillors-guide/"),
 "bc_toa": ("BC: transit-oriented areas", "https://www2.gov.bc.ca/gov/content/housing-tenancy/local-governments-and-housing/housing-initiatives/transit-oriented-areas"),
 "on_bia": ("Ontario: Business Improvement Area handbook", "https://www.ontario.ca/document/business-improvement-area-handbook"),
 "mpac": ("MPAC: property assessment in Ontario", "https://www.mpac.ca/"),
 "transfers": ("Finance Canada: federal transfers", "https://www.canada.ca/en/department-finance/programs/federal-transfers.html"),
 "major_transfers": ("Finance Canada: major federal transfers", "https://www.canada.ca/en/department-finance/programs/federal-transfers/major-federal-transfers.html"),
 "pbo": ("Parliamentary Budget Officer", "https://www.pbo-dpb.ca/en"),
 "fao": ("Financial Accountability Office of Ontario", "https://www.fao-on.org/en/"),
 "oag": ("Office of the Auditor General of Canada", "https://www.oag-bvg.gc.ca/"),
 "estimates": ("TBS: Government Expenditure Plan and Main Estimates", "https://www.canada.ca/en/treasury-board-secretariat/services/planned-government-spending/government-expenditure-plan-main-estimates.html"),
 "budget": ("Federal budget", "https://www.budget.canada.ca/"),
 "levels": ("IRCC: Immigration Levels Plan 2026–2028", "https://www.canada.ca/en/immigration-refugees-citizenship/corporate/immigration-system/levels/supplementary-immigration-levels-2026-2028.html"),
 "qc_accord": ("IRCC: the Canada–Québec Accord made easy", "https://www.canada.ca/en/immigration-refugees-citizenship/corporate/mandate/policies-operational-instructions-agreements/agreements/federal-provincial-territorial/quebec/canada-quebec-accord-made-easy.html"),
 "ircc": ("Immigration, Refugees and Citizenship Canada", "https://www.canada.ca/en/immigration-refugees-citizenship.html"),
 "cmhc": ("Canada Mortgage and Housing Corporation", "https://www.cmhc-schl.gc.ca/"),
 "cmhc_gap": ("CMHC: housing shortages in Canada", "https://www.cmhc-schl.gc.ca/professionals/housing-markets-data-and-research/housing-research/research-reports/accelerate-supply/housing-shortages-canada-updating-how-much-we-need-by-2030"),
 "health_sys": ("Health Canada: Canada's health care system", "https://www.canada.ca/en/health-canada/services/canada-health-care-system.html"),
 "cusma": ("Global Affairs: CUSMA", "https://www.international.gc.ca/trade-commerce/trade-agreements-accords-commerciaux/agr-acc/cusma-aceum/index.aspx?lang=eng"),
 "cfta": ("Canadian Free Trade Agreement", "https://www.cfta-alec.ca/"),
 "tariffs": ("Finance Canada: response to US tariffs", "https://www.canada.ca/en/department-finance/programs/international-trade-finance-policy/canadas-response-us-tariffs.html"),
 "policing": ("Public Safety Canada: policing", "https://www.publicsafety.gc.ca/cnt/cntrng-crm/plcng/index-en.aspx"),
 "justice_sys": ("Justice Canada: Canada's court system", "https://www.justice.gc.ca/eng/csj-sjc/just/07.html"),
 "cmec": ("CMEC: education in Canada", "https://www.cmec.ca/299/Education-in-Canada-An-Overview/index.html"),
 "infra": ("Housing, Infrastructure and Communities Canada", "https://www.infrastructure.gc.ca/"),
 "statcan_census": ("Statistics Canada: Census of Population", "https://www.statcan.gc.ca/en/census"),
 "pop_est": ("StatCan table 17-10-0009: population estimates", "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1710000901"),
 "lfs": ("StatCan table 14-10-0287: Labour Force Survey", "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1410028701"),
 "starts": ("CMHC: monthly housing starts data tables", "https://www.cmhc-schl.gc.ca/professionals/housing-markets-data-and-research/housing-data/data-tables/housing-market-data/monthly-housing-starts-construction-data-tables"),
 "sgc": ("StatCan: Standard Geographical Classification 2021", "https://www.statcan.gc.ca/en/subjects/standard/sgc/2021/introduction"),
 "statcan_pop": ("Statistics Canada: population and demography", "https://www.statcan.gc.ca/en/subjects-start/population_and_demography"),
 "boc_calc": ("Bank of Canada: inflation calculator", "https://www.bankofcanada.ca/rates/related/inflation-calculator/"),
 "crime": ("Statistics Canada: crime and justice", "https://www.statcan.gc.ca/en/subjects-start/crime_and_justice"),
 "gst_rebate": ("CRA: First-Time Home Buyers' GST/HST rebate", "https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/gst-hst-businesses/gst-hst-rebates/first-time-home-buyers-gst-hst-rebate/what-rebate.html"),
 "dnd": ("National Defence", "https://www.canada.ca/en/department-national-defence.html"),
 "bch": ("Housing, Infrastructure and Communities Canada: building affordable homes (Build Canada Homes)", "https://housing-infrastructure.canada.ca/campaign-campagne/homes-maisons/index-eng.html"),
 "simgrammar": ("SimGrammar (CC BY 4.0)", "https://simgrammar.com/"),
 "fiscal_ref": ("Finance Canada: Fiscal Reference Tables", "https://www.canada.ca/en/department-finance/services/publications/fiscal-reference-tables.html"),
 "oakville": ("Town of Oakville", "https://www.oakville.ca/"),
 "boc_rate": ("Bank of Canada: policy interest rate", "https://www.bankofcanada.ca/core-functions/monetary-policy/key-interest-rate/"),
 "dsr": ("Statistics Canada: household debt service ratio (11-10-0065)", "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1110006501"),
 "ab_deck": ("Alberta Treasury Board and Finance: investor update (resource revenue sensitivity)", "https://open.alberta.ca/dataset/ff95192a-5373-4510-9397-608e29be67e8/resource/dd976ede-ce38-4c77-a41b-c12d2bcf6fc5/download/tbf-investor-relations-presentations-province-of-alberta-investor-update-europe-2026-06.pdf"),
}

def lk(*keys): return [{"label": L[k][0], "url": L[k][1]} for k in keys]

E = []
def e(id, title, cat, level, summary, body, related, links, hint, terms=None, mechanic=None):
    d = {"id": id, "title": title, "category": cat, "summary": summary, "body": body,
         "related": related, "links": lk(*links), "level": level, "unlock_hint": hint}
    if terms: d["terms"] = terms
    if mechanic: d["mechanic"] = mechanic
    E.append(d)

LAW, WHO, DATA, MECH = "lawmaking", "who-controls", "data-literacy", "mechanics"
FIN = "public-finance"
MUNI = "municipal"

# ---------------- (1) Lawmaking ----------------
e("bill-to-law", "How a federal bill becomes law", LAW, 1,
  "A bill passes three readings and a committee in each chamber, gets Royal Assent, and then must come into force.",
  "Federal bills start in the House of Commons (C-numbers) or the Senate (S-numbers). Each chamber holds first reading (introduction), second reading (debate on the principle), committee study, report stage and third reading. Royal Assent makes the bill an Act. Many Acts then wait for a coming-into-force date or an Order in Council, and regulations fill in the details. In canciv, most levers are plans or programs rather than bills.",
  ["first-reading","second-reading","committee-stage","third-reading","senate","royal-assent","coming-into-force"], ["commons_process","legisinfo"],
  "Open any lever's legal-status chip.", ["bill","Act"])
e("first-reading", "First reading", LAW, 2,
  "The bill is formally introduced and printed, with no debate.",
  "First reading is a formality: the sponsor tables the bill, it gets a number, and the text becomes public. Nothing about its merit is decided yet. Watching first readings is a good early-warning signal that a policy may change, but plenty of bills never get further.",
  ["bill-to-law","second-reading","order-paper"], ["commons_process","legisinfo"], "Read 'How a federal bill becomes law'.")
e("second-reading", "Second reading", LAW, 2,
  "Members debate and vote on the bill's main idea.",
  "At second reading, the chamber debates the principle of the bill, not its clauses. If the vote passes, the bill goes to committee. In a majority Parliament, government bills usually pass this stage; in a minority, the outcome depends on other parties.",
  ["first-reading","committee-stage","confidence-vote"], ["commons_process"], "Read 'First reading'.")
e("committee-stage", "Committee stage and report stage", LAW, 2,
  "A committee hears witnesses and studies the bill clause by clause; the whole House then reviews any changes.",
  "Committees invite experts, officials and the public to testify, then vote on each clause and possible amendments. At report stage, the full House considers the committee's version and can amend it again. Committee transcripts are a useful source for how a policy is expected to work.",
  ["second-reading","third-reading"], ["commons_process"], "Read 'Second reading'.")
e("third-reading", "Third reading", LAW, 2,
  "The final debate and vote in a chamber.",
  "If third reading passes in the House of Commons, the bill goes to the Senate (or the reverse for S-bills). In provincial legislatures, passing third reading leads straight to Royal Assent because there is no upper house.",
  ["committee-stage","senate","royal-assent"], ["commons_process"], "Read 'Committee stage'.")
e("senate", "The Senate", LAW, 2,
  "Canada's appointed upper house reviews federal bills using the same stages.",
  "Senators are appointed on the Prime Minister's advice. The Senate can amend, delay or, rarely, defeat bills; amended bills go back to the House. Its studies often surface technical problems. No province has a senate today.",
  ["bill-to-law","provincial-lawmaking","royal-assent"], ["senate","commons_process"], "Read 'Third reading'.")
e("royal-assent", "Royal Assent", LAW, 1,
  "Formal approval by the Governor General (or a Lieutenant Governor) that turns a bill into an Act.",
  "Royal Assent is the last legislative step. It does not always mean the law applies yet: many Acts, or parts of them, come into force later. canciv shows Royal Assent and in-force dates separately for this reason.",
  ["coming-into-force","bill-to-law","order-in-council"], ["legisinfo","justice_laws"], "Read 'How a federal bill becomes law'.", ["Royal Assent"])
e("coming-into-force", "Coming into force and proclamation", LAW, 2,
  "The date an Act actually starts to apply. Royal Assent and coming into force are different steps.",
  "An Act can come into force on Royal Assent, on a date written in the Act, or on a date chosen later by cabinet through an Order in Council (called proclamation). Parts of one Act can start at different times. Effects on the real world, such as housing starts, often lag by years after that.",
  ["royal-assent","order-in-council","regulation"], ["justice_laws","oic_db"], "Read 'Royal Assent'.", ["in force"])
e("regulation", "Regulations", LAW, 2,
  "Detailed rules made by cabinet or a minister under an Act, without a new vote in the legislature.",
  "Acts often set the framework and leave the numbers to regulations: rates, eligibility, which cities are covered. Federal regulations are labelled SOR/ and published in the Canada Gazette (proposed in Part I, final in Part II). Ontario regulations are labelled O. Reg. and published on e-Laws.",
  ["order-in-council","canada-gazette","coming-into-force"], ["gazette","on_laws"], "Read 'Coming into force'.", ["regulation"])
e("order-in-council", "Order in Council (OIC)", LAW, 2,
  "A cabinet decision with legal force, issued formally by the Governor General or a Lieutenant Governor.",
  "Orders in Council make appointments, approve regulations, set some rates and bring Acts into force. They do not need a vote in the legislature, so they can change policy quickly within the limits an Act allows. Federal OICs are searchable online.",
  ["regulation","coming-into-force"], ["oic","oic_db"], "Read 'Regulations'.", ["OIC"])
e("canada-gazette", "Canada Gazette", LAW, 3,
  "The federal government's official newspaper for regulations, notices and new Acts.",
  "Part I publishes proposed regulations and notices, often with a comment period. Part II publishes final regulations. Part III publishes new Acts. It is the place to check when a rule officially changed.",
  ["regulation","order-in-council"], ["gazette"], "Read 'Regulations'.")
e("order-paper", "Order Paper, prorogation and dissolution", LAW, 3,
  "Unfinished bills die when a session is prorogued or Parliament is dissolved for an election.",
  "The Order Paper lists pending business. Prorogation ends a session without an election; dissolution ends a Parliament. In both cases, bills not yet passed die unless reinstated later. This is why a bill's stage alone does not guarantee it will become law.",
  ["bill-to-law","confidence-vote"], ["commons_process","legisinfo"], "Read 'First reading'.")
e("confidence-vote", "Confidence votes and minority governments", LAW, 3,
  "If a government loses a confidence vote, it normally resigns or an election is called.",
  "Budgets and some other key votes are matters of confidence. In a majority Parliament, the governing party can usually pass its bills; in a minority, it needs support from at least one other party. That changes how likely a bill is to pass and how fast.",
  ["order-paper","budget"], ["commons_process"], "Read 'Order Paper'.")
e("government-vs-private-bill", "Government bills vs private members' bills", LAW, 3,
  "Bills from ministers usually pass; bills from other MPs rarely do.",
  "A government bill is introduced by a cabinet minister and gets priority in the schedule. A private member's bill comes from any MP who is not a minister, gets limited debate time, and seldom becomes law, though some do.",
  ["bill-to-law"], ["legisinfo"], "Read 'How a federal bill becomes law'.")
e("provincial-lawmaking", "Provincial lawmaking", LAW, 2,
  "Provinces follow similar readings and committee steps, but with one chamber and no Senate.",
  "Every province has a single elected legislature. After third reading, a bill gets Royal Assent from the Lieutenant Governor. Bill numbering is simpler than federal C- and S-numbers and restarts each session. Provinces also govern through regulations and orders in council, and they create municipalities and set their powers.",
  ["bill-to-law","provincial-naming","royal-assent"], ["ola_bill","bc_bills","ab_bills","qc_bills"], "Read 'The Senate'.")
e("provincial-naming", "Legislature names: Ontario, BC, Alberta, Quebec", LAW, 3,
  "Provinces use different names for their legislatures and members.",
  "Ontario: Legislative Assembly; members are MPPs; regulations are O. Reg. BC: Legislative Assembly; members are MLAs. Alberta: Legislative Assembly; members are MLAs. Quebec: Assemblée nationale; members are MNAs (députés), and bills are 'projets de loi'. In all four, bills are numbered (Bill 23, projet de loi 31) and numbers restart each session, so always check the session too.",
  ["provincial-lawmaking"], ["ola_bill","bc_bills","ab_bills","qc_bills"], "Read 'Provincial lawmaking'.")
e("bylaw", "Municipal by-laws", MUNI, 1,
  "Cities and towns pass by-laws, not bills, by a vote of council.",
  "A by-law is a local law: zoning, development charges, property tax rates, parking. Councils can only act within powers given by provincial law, such as Ontario's Municipal Act or BC's Local Government Act and Vancouver Charter. A province can change those powers, or override local decisions, at any time.",
  ["official-plan","zoning","development-charges","strong-mayor"], ["on_councillor","bc_bylaws"], "Switch to the Mayor role.", ["by-law"])
e("official-plan", "Official Plan", MUNI, 2,
  "A municipality's long-range land-use policy: where homes, jobs, parks and transit should go.",
  "Ontario municipalities must have an Official Plan that follows provincial policy (the Provincial Planning Statement). Changes need an Official Plan Amendment (OPA). In BC the equivalent is an Official Community Plan. Zoning by-laws then turn the plan into lot-by-lot rules.",
  ["zoning","bylaw","mtsa-toa"], ["on_planning","on_pps"], "Read 'Municipal by-laws'.", ["Official Plan","OPA"])
e("zoning", "Zoning", MUNI, 1,
  "By-law rules on what can be built on each lot: use, height and density.",
  "Zoning decides whether a lot allows a house, a fourplex or a tower. 'As-of-right' means a project meeting the rules needs no rezoning vote, which saves time. Provinces have increasingly required minimum densities, for example several units per lot or towers near transit. In canciv, the Mayor's approvals and density levers stand in for zoning choices.",
  ["official-plan","mtsa-toa","mech-zoning","lever-m3"], ["on_planning","bc_toa"], "Move the Mayor's density lever.", ["zoning","as-of-right"])
e("mtsa-toa", "MTSA and TOA: density near transit", MUNI, 2,
  "Provincially required density zones around major transit stations.",
  "Ontario's Major Transit Station Areas (MTSAs) set minimum people-and-jobs densities around higher-order transit stops, delineated in Official Plans. BC's Transit-Oriented Areas (TOAs, under Bill 47, 2023) require municipalities to allow set heights and densities near rapid transit and bus exchanges. Both are provincial mandates; cities decide the details within them.",
  ["zoning","official-plan","lever-m4"], ["on_pps","bc_toa"], "Open the Mayor's MTSA lever.", ["MTSA","TOA","As-of-right density near transit (MTSA)"])
e("development-charges", "Development charges", MUNI, 1,
  "One-time fees on new construction that pay for growth-related infrastructure.",
  "Development charges (DCs) fund pipes, roads, transit and parks needed by new homes. Rates are set in a by-law and differ by unit type, and in two-tier areas the region and school boards charge too. Names vary: BC uses DCCs and ACCs, Vancouver DCLs, Alberta off-site levies. Lower DCs can help housing costs but shift the bill to existing taxpayers or delay infrastructure.",
  ["lever-m1","ind-m-dc","bylaw","two-tier"], ["on_dc"], "Open the Mayor's development-charge lever.", ["DC","development charge","Development-charge multiplier"])
e("strong-mayor", "Strong-mayor powers", MUNI, 2,
  "Ontario powers letting some mayors propose budgets, veto some by-laws and direct senior staff.",
  "Introduced in 2022–23 and extended to many more municipalities in 2025, these powers let a mayor table the budget, hire senior staff, and pass certain by-laws tied to provincial priorities such as housing with one-third of council's support. Council can still override some decisions with a two-thirds vote. canciv's Mayor role assumes these powers where they apply.",
  ["bylaw","municipal-budget"], ["on_strong"], "Start the Mayor role.", ["strong mayor"])
e("two-tier", "Upper- and lower-tier municipalities", MUNI, 3,
  "Some regions split local services between a regional (upper) tier and a city or town (lower) tier.",
  "In Ontario, for example, Halton Region handles water, wastewater and police while the Town of Oakville handles local roads, parks and planning. Both tiers can levy property tax and development charges, so a household's bill and a builder's fees combine both.",
  ["development-charges","property-tax","bylaw"], ["on_councillor","oakville"], "Read 'Development charges'.")
e("mzo", "Minister's Zoning Order (MZO)", MUNI, 4,
  "An Ontario minister can zone land directly, overriding local planning.",
  "An MZO lets the province set zoning without a municipal process or most appeals. It is fast but controversial. Other provinces have similar overrides. It shows that municipal powers are delegated by the province and can be taken back.",
  ["zoning","bylaw"], ["on_planning"], "Read 'Zoning'.")
e("notwithstanding", "The notwithstanding clause (section 33)", LAW, 3,
  "Lets Parliament or a legislature make a law apply despite certain Charter rights, for up to five years.",
  "Section 33 of the Charter covers fundamental freedoms (s.2) and legal and equality rights (ss.7–15). It cannot override democratic, mobility or language rights. A declaration expires after five years unless renewed. Provinces have used it more than Ottawa, which has never used it. Courts and voters remain the main checks.",
  ["provincial-lawmaking","who-justice"], ["s33","constitution"], "Read 'Provincial lawmaking'.", ["notwithstanding clause","s.33"])
e("budget", "Budgets and fiscal updates", FIN, 1,
  "A government's annual plan for taxes, spending and the deficit.",
  "The federal budget, and a mid-year Fall Economic Statement, set out new measures and the fiscal outlook. Budgets are confidence votes. Many measures still need a Budget Implementation Act to become law, and spending needs Parliament's approval through the Estimates. canciv's 'Budget balance' indicator compares against the latest budget and PBO outlook.",
  ["estimates","budget-implementation-act","ind-deficit","pbo"], ["budget","fiscal_ref"], "Watch the 'Budget balance' row.", ["Budget","Fall Economic Statement"])
e("budget-implementation-act", "Budget Implementation Act", FIN, 3,
  "An omnibus bill that turns budget measures into law.",
  "Tax changes and new legal authorities announced in a budget usually wait for a Budget Implementation Act. Because one bill covers many unrelated measures, it is worth checking which parts are in force and when.",
  ["budget","bill-to-law","coming-into-force"], ["legisinfo"], "Read 'Budgets'.")
e("estimates", "Main and Supplementary Estimates", FIN, 3,
  "The detailed spending requests that Parliament approves through supply (appropriation) bills.",
  "Main Estimates list what each department plans to spend in the fiscal year; Supplementary Estimates add money later. Parliament approves them through appropriation acts. The budget is the plan; the Estimates are the legal authority to spend. The PBO publishes plain-language reviews.",
  ["budget","pbo"], ["estimates","pbo"], "Read 'Budgets'.", ["Estimates"])
e("municipal-budget", "Municipal budgets, property tax and BIAs", MUNI, 2,
  "Cities must balance their operating budgets and fund most services through property tax.",
  "Ontario municipalities cannot run operating deficits; they borrow only for capital. Council (or a strong mayor) sets a levy, and each property's tax depends on its assessed value (by MPAC in Ontario) times the tax rate. Business Improvement Areas (BIAs) add a levy on local businesses to fund street-level improvements in a defined district.",
  ["property-tax","strong-mayor","lever-m5"], ["on_councillor","on_bia","mpac"], "Open the Mayor's budget levers.", ["BIA","levy"])
e("property-tax", "Property tax", MUNI, 2,
  "The main source of municipal revenue: assessed value times the tax rate.",
  "A rise in assessed value does not by itself raise total taxes; the levy needed to fund the budget does. Councils set rates for each property class. canciv's 'Residential tax-rate change' lever and 'Average residential tax bill' indicator model this.",
  ["municipal-budget","lever-m2","ind-m-tax"], ["mpac","on_councillor"], "Move the tax-rate lever.", ["property tax"])
e("levels-plan", "Immigration Levels Plan", WHO, 1,
  "Ottawa's annual multi-year target for permanent resident admissions, and recently temporary residents too.",
  "Tabled each fall, the plan sets targets and ranges for economic, family and refugee admissions over three years. Since 2024 it also targets temporary residents. It is a plan, not a law, so actual admissions can differ. Quebec sets its own permanent immigration numbers under the Canada–Québec Accord.",
  ["lever-l1","lever-l2","qc-accord","who-immigration"], ["levels","ircc"], "Open the 'PR admissions' lever.", ["Levels Plan"])
e("transfers", "Federal transfers: CHT, CST and equalization", FIN, 2,
  "Ottawa sends provinces large annual transfers for health, social programs and fiscal fairness.",
  "The Canada Health Transfer (CHT) supports health care and grows with an escalator (at least 5% a year to 2027–28). The Canada Social Transfer (CST) supports post-secondary education, social assistance and child programs. Equalization goes to provinces with less ability to raise revenue. Bilateral agreements add targeted money with conditions.",
  ["lever-l7","who-health","bilateral-agreement"], ["transfers","major_transfers"], "Open the 'CHT escalator' lever.", ["CHT","CST","equalization"])
e("bilateral-agreement", "Bilateral agreements and conditional funding", FIN, 3,
  "Deals between Ottawa and one province, or directly with cities, that trade money for commitments.",
  "Examples include health, child-care and housing agreements, and the Housing Accelerator Fund (HAF), which pays cities that reform zoning. Funding can be withheld if conditions are not met. Some provinces require approval before cities sign federal deals.",
  ["transfers","who-housing","zoning"], ["infra","major_transfers"], "Read 'Federal transfers'.", ["HAF"])
e("pbo", "PBO, FAO and Auditors General", FIN, 2,
  "Independent officers who cost policies, project budgets and audit results.",
  "The Parliamentary Budget Officer (PBO) gives MPs independent fiscal and economic analysis and costs proposals. Ontario's Financial Accountability Office (FAO) does the same for the legislature. Auditors General check whether programs did what they promised. canciv uses PBO and FAO numbers as reality checks and some baselines.",
  ["budget","estimates","forecast-official"], ["pbo","fao","oag"], "Hover a baseline label citing PBO.", ["PBO","FAO","Auditor General"])

# ---------------- (2) Who controls what ----------------
e("division-of-powers", "Who controls what: the division of powers", WHO, 1,
  "The Constitution splits powers between Ottawa and the provinces; municipalities get theirs from provinces.",
  "Sections 91 and 92 of the Constitution Act, 1867 list federal powers (trade, currency, defence, criminal law, immigration shared) and provincial ones (hospitals, education, property, municipalities). Municipalities are not in the Constitution, so provinces can create, merge or override them. Many real files, such as housing, health and transit, are shared through money and agreements.",
  ["who-housing","who-immigration","who-health","who-trade","who-justice","who-transit","who-education"], ["constitution"], "Look at any lever's 'who controls' badge.", ["Federal","Provincial","Municipal","Shared"])
e("who-housing", "Who controls housing?", WHO, 1,
  "Shared. Cities zone and approve, provinces set the rules, Ottawa mainly provides money and financing.",
  "Municipal: zoning, permits, development charges, property tax. Provincial: planning law, building code, rent rules, housing targets, power to override cities. Federal: mortgage rules, CMHC insurance and data, GST, programs such as Build Canada Homes and the Housing Accelerator Fund, and immigration, which drives demand. Interest rates are set by the Bank of Canada, independently.",
  ["zoning","development-charges","lever-l3","lever-l4","bilateral-agreement"], ["cmhc","infra","on_planning"], "Compare PM and Mayor housing levers.", ["housing"])
e("who-immigration", "Who controls immigration?", WHO, 1,
  "Shared, with Ottawa in charge. Provinces nominate some immigrants; Quebec selects most of its own.",
  "The Constitution makes immigration a shared power, but federal law prevails. IRCC sets the Levels Plan, admits permanent and temporary residents, and handles citizenship and refugees. Provinces run Provincial Nominee Programs within federal allocations. Quebec has extra powers under the Canada–Québec Accord.",
  ["levels-plan","qc-accord","lever-l1","lever-l2"], ["ircc","levels"], "Open the 'PR admissions' lever.", ["immigration"])
e("qc-accord", "The Canada–Québec Accord", WHO, 2,
  "A 1991 agreement giving Quebec the power to select most of its economic immigrants and run integration.",
  "Quebec sets its own permanent immigration levels and selects economic immigrants, while Ottawa handles admissibility (health, security), family class and refugee decisions. Quebec runs settlement and French-language integration with federal compensation, and must consent to some temporary residents. So national immigration levers do not fall on Quebec in proportion to its population.",
  ["who-immigration","levels-plan","lever-l1"], ["qc_accord"], "Look at Quebec under the PR lever.", ["Canada–Québec Accord","Quebec"])
e("who-health", "Who controls health care?", WHO, 1,
  "Mostly provincial. Provinces run hospitals and pay doctors; Ottawa funds and sets national conditions.",
  "Provinces and territories plan, deliver and pay for most care. The Canada Health Act sets conditions (such as public administration and universality) for full Canada Health Transfer payments. Ottawa regulates drugs, funds care for some groups, and adds targeted bilateral funding.",
  ["transfers","lever-l7","ind-health"], ["health_sys","major_transfers"], "Open the 'CHT escalator' lever.", ["health"])
e("who-trade", "Who controls trade?", WHO, 1,
  "International trade and tariffs are federal; provinces regulate much of internal commerce.",
  "Ottawa negotiates trade agreements such as CUSMA and sets tariffs and counter-tariffs. Provinces license professions, regulate many goods and services and buy for their own needs, which creates internal trade barriers. The Canadian Free Trade Agreement and recent mutual-recognition laws aim to reduce them.",
  ["lever-l5","mech-trade-routes"], ["cusma","cfta","tariffs"], "Open the 'Counter-tariff stance' lever.", ["trade","tariff","CUSMA"])
e("who-justice", "Who controls policing and justice?", WHO, 2,
  "Criminal law is federal; policing, prosecutions and most courts are provincial, often delivered locally.",
  "Parliament writes the Criminal Code. Provinces administer justice, run most prosecutions and courts, and decide policing: some have provincial forces (Ontario, Quebec), many contract the RCMP, and cities often run their own police services, funded by property tax. Federal prisons hold sentences of two years or more.",
  ["ind-csi","mech-crime-policing","notwithstanding"], ["policing","justice_sys"], "Read about the 'Crime Severity Index'.", ["policing","justice"])
e("who-transit", "Who controls transit?", WHO, 2,
  "Mostly municipal and provincial operation, with large federal capital funding.",
  "Cities or regional agencies run buses and subways, provinces often build and own regional rail and set planning rules around stations (MTSA, TOA), and Ottawa co-funds major capital projects. Fares and operating costs fall mainly on cities and provinces.",
  ["mtsa-toa","lever-m4"], ["infra","bc_toa"], "Read 'MTSA and TOA'.", ["transit"])
e("who-education", "Who controls education?", WHO, 2,
  "Provincial. There is no federal education department.",
  "Provinces set curriculum, fund schools and colleges, and oversee school boards and universities. Ottawa helps through the Canada Social Transfer, student loans and research funding, and runs schools for some First Nations. International student permits are federal, which links education to immigration.",
  ["transfers","who-immigration"], ["cmec"], "Read 'Federal transfers'.", ["education"])
e("who-defence", "Who controls defence?", WHO, 2,
  "Federal only.",
  "National Defence and the Canadian Armed Forces are federal. Spending targets, such as NATO's share-of-GDP goals, are set by the federal government and flow through the federal budget. Bases and contracts affect regional economies.",
  ["lever-l6","budget"], ["dnd"], "Open the 'Defence % of GDP' lever.", ["defence"])

# ---------------- (3) Data literacy ----------------
e("observed", "Observed data", DATA, 1,
  "A measured value from an official source, such as a census count or a survey estimate.",
  "Observed values come from agencies like Statistics Canada or CMHC, with a source link and a date. They can still be revised and have sampling error, but they are the best record of what happened. canciv's Atlas shows observed data by default and never fills missing values with guesses.",
  ["forecast-official","model-estimate","census-vs-estimates"], ["statcan_census","pop_est"], "Hover any number on the Atlas.", ["Observed","SOURCED"])
e("forecast-official", "Official forecast (baseline)", DATA, 1,
  "A projection published by an official body, used as the comparison point for the sim.",
  "Examples: StatCan population projections, the federal budget, PBO outlooks, CMHC estimates. canciv does not try to beat these forecasts. Instead it shows how a policy change would shift results relative to them. Colours on the Play map show the difference from the baseline, not a prediction of the level.",
  ["model-estimate","delta","pbo"], ["pbo","budget"], "Open Play and read the baseline line under any indicator.", ["baseline","Official forecast"])
e("model-estimate", "Model estimate (simulated)", DATA, 1,
  "A number produced by canciv's simple model; a 'what if', not a prediction.",
  "When you move a lever, the model applies sourced or assumed coefficients to the official baseline and reports a change (Δ). Model estimates are labelled SIMULATED and come with an uncertainty band. They are useful for comparing choices, not for knowing the future.",
  ["forecast-official","assumption","uncertainty","delta"], ["pbo"], "Move any lever in Play.", ["SIMULATED","Model estimate"])
e("assumption", "Assumption (ASSUMED)", DATA, 2,
  "A placeholder value with a range, used where no good published estimate exists yet.",
  "Some coefficients, such as how much prices respond to new supply, have no single agreed number. canciv marks these ASSUMED, shows the range, and draws across it in the Monte Carlo runs. Treat results that depend on ASSUMED values with extra caution.",
  ["model-estimate","uncertainty","monte-carlo"], ["pbo"], "Open the coefficients table.", ["ASSUMED"])
e("illustrative", "Illustrative indicators", DATA, 2,
  "Indicators shown to explain a mechanism, where evidence is too weak to model cause and effect.",
  "canciv labels some indicators ILLUSTRATIVE, such as the health access index and the Crime Severity Index trend. Levers do not move them causally. They show what a fuller model would track, not a result.",
  ["model-estimate","ind-health","ind-csi"], ["crime"], "Find an ILLUSTRATIVE chip in Play.", ["ILLUSTRATIVE","illustrative"])
e("census-vs-estimates", "Census vs estimates vs surveys", DATA, 2,
  "The census counts everyone every five years; estimates update between censuses; surveys sample.",
  "The Census of Population (2021, 2026) is the most detailed count. Population estimates update quarterly using births, deaths and migration. Surveys, such as the Labour Force Survey, ask a sample and scale up, so they carry sampling error. Each answers different questions at different times; do not mix vintages without saying so.",
  ["observed","geo-levels","uncertainty"], ["statcan_census","pop_est","lfs"], "Check the vintage line on a lens.", ["census","estimate","survey"])
e("geo-levels", "CMA vs CD vs CSD", DATA, 2,
  "Statistics Canada maps data at different geographic levels that do not match city limits exactly.",
  "A census subdivision (CSD) is roughly a municipality, such as Oakville. A census division (CD) is a county or region, such as Halton. A census metropolitan area (CMA) is a labour-market region around a core of at least 100,000 people, such as Toronto CMA; smaller ones are census agglomerations (CAs). canciv joins data by code, not by name.",
  ["census-vs-estimates","per-capita"], ["sgc","statcan_census"], "Switch the map to CMAs.", ["CMA","CMA/CA","CD","CSD","Census division"])
e("nominal-vs-real", "Nominal vs real dollars", DATA, 2,
  "Real values remove inflation so different years can be compared.",
  "Nominal dollars are what was actually paid at the time. Real dollars are adjusted to a base year's prices, such as '2025 $'. A home price that rose 10% while prices overall rose 8% grew only about 2% in real terms. canciv labels GDP and price indicators as real where they are adjusted.",
  ["per-capita","ind-gdp","ind-price"], ["boc_calc"], "Look at the 'Real GDP' unit.", ["real","nominal","2025 $"])
e("per-capita", "Per capita and rates", DATA, 2,
  "Dividing by population makes places of different size comparable.",
  "Total GDP can grow just because population grows; GDP per person shows whether people are better off on average. Likewise, crime rates and housing starts per 1,000 people compare fairly across regions. Watch the denominator: population, households and adults give different answers.",
  ["ind-gdp-pc","nominal-vs-real"], ["pop_est"], "Compare 'Real GDP' with 'Real GDP per person'.", ["per capita","per person","$ per resident"])
e("uncertainty", "Uncertainty bands (p10–p90)", DATA, 3,
  "A range showing where 80% of simulated outcomes fall.",
  "canciv runs the model many times with assumed coefficients drawn from their ranges. The p10 to p90 band covers the middle 80% of results. A narrow band does not mean certainty: the bands only include coefficient uncertainty, not delivery delays, reversals or surprise events.",
  ["monte-carlo","assumption","model-estimate"], ["pbo"], "Look at a fan chart in Play.", ["p10","p90","band","fan chart"])
e("delta", "Δ: change vs baseline", DATA, 1,
  "The Greek letter delta (Δ) means 'difference from the official baseline'.",
  "In Play, most results are deltas: '+12,000 starts' means 12,000 more than the official baseline in that year, not 12,000 total. Some indicators, like price and rent, have no official forecast, so canciv shows only the percentage change, never a predicted level.",
  ["forecast-official","model-estimate"], ["pbo"], "Read any Play dashboard row.", ["Δ","% vs baseline","SIMULATED Δ"])
e("vintage", "Vintages and revisions", DATA, 3,
  "Official numbers are revised; always note which release you used.",
  "GDP, population and housing data are revised as more information arrives, sometimes by a lot. canciv stores the retrieval date and source of each value so results can be reproduced and updated.",
  ["observed","census-vs-estimates"], ["pop_est"], "Open the sources panel.", ["vintage","retrieved"])
e("correlation-causation", "Correlation is not causation", DATA, 3,
  "Two things moving together on a map does not mean one causes the other.",
  "Atlas lenses let you compare places, but differences often reflect age, income, geography or history. The sim encodes causal links only where it has a sourced or clearly flagged assumed coefficient.",
  ["illustrative","assumption"], ["statcan_census"], "Compare two Atlas lenses.")

# ---------------- Indicators & levers (UI terms) ----------------
e("ind-pop", "Population", DATA, 1,
  "The number of people living in an area, from StatCan estimates and projections.",
  "canciv's baseline uses a StatCan projection scenario. Population changes through births, deaths and migration, with immigration now the main driver of growth in Canada. Households grow differently from population because household size changes.",
  ["lever-l1","census-vs-estimates","mech-lifecycle-aging"], ["pop_est"], "Watch the 'Population' row in Play.", ["pop","m_pop","Population","Households","m_hh"])
e("ind-npr", "Non-permanent residents (NPR share)", DATA, 2,
  "Temporary residents (students, workers, asylum claimants) as a share of the population.",
  "Non-permanent residents rose sharply in 2022–2024. Ottawa then set a goal to reduce them to 5% of the population. NPRs who become permanent residents move from one group to the other without changing the total population.",
  ["lever-l2","levels-plan"], ["levels","pop_est"], "Open 'Temporary-resident arrivals'.", ["npr_share","NPR share","NPR"])
e("ind-starts", "Housing starts", DATA, 1,
  "New homes on which construction began in a period, counted by CMHC.",
  "A start is counted when the foundation is poured. Completions follow months or years later. Starts react to interest rates, costs, approvals and fees, so policy effects take time.",
  ["ind-gap","lever-m3","mech-rci-demand","who-housing"], ["starts","cmhc"], "Watch the 'Housing starts' row.", ["starts","m_starts","Housing starts"])
e("ind-gap", "Housing gap", DATA, 2,
  "How many more homes are needed to meet a goal, which depends on the definition.",
  "CMHC estimates the homes needed to restore 2019-level affordability (around 2.6 million more than trend by 2035 in its 2025 update). The PBO estimates homes needed to bring vacancy back to its historical average (about 690,000 by 2035). canciv shows both side by side because they answer different questions.",
  ["ind-starts","pbo","forecast-official"], ["cmhc_gap","pbo"], "Compare the two housing-gap rows.", ["gap_pbo","gap_cmhc","Housing gap (PBO vacancy definition)","Housing gap (CMHC affordability definition)"])
e("ind-price", "Real home-price index and rent index", DATA, 2,
  "Changes in home prices and rents relative to the baseline, adjusted for inflation where marked real.",
  "There is no official forecast of home prices or rents, so canciv reports only the percentage difference from a no-change baseline. The price and rent responses are ASSUMED coefficients, so treat these results as directional.",
  ["mech-supply-demand-pricing","assumption","nominal-vs-real"], ["cmhc"], "Watch the price row while moving the PR lever.", ["price","rent","Real home-price index Δ","Rent index Δ"])
e("ind-gdp", "Real GDP", DATA, 1,
  "The inflation-adjusted value of everything produced in the economy.",
  "Gross domestic product measures output. 'Real' means adjusted for inflation to constant dollars. A bigger population usually raises total GDP, so compare it with GDP per person.",
  ["ind-gdp-pc","nominal-vs-real","mech-labor-market"], ["pbo","fiscal_ref"], "Watch the 'Real GDP' row.", ["gdp","Real GDP","GDP"])
e("ind-gdp-pc", "Real GDP per person", DATA, 2,
  "Real GDP divided by population: a rough measure of average living standards.",
  "GDP per person can fall even while total GDP rises, if population grows faster than output. It is not a measure of how income is shared.",
  ["ind-gdp","per-capita"], ["pbo"], "Compare with 'Real GDP'.", ["gdp_pc","Real GDP per person","GDP per person"])
e("ind-unemp", "Unemployment rate", DATA, 2,
  "Share of people in the labour force who are looking for work but have none.",
  "Measured monthly by the Labour Force Survey, a sample survey with a margin of error. People not looking for work are outside the labour force, so the rate can fall when discouraged workers stop searching.",
  ["mech-labor-market","census-vs-estimates"], ["lfs"], "Watch the 'Unemployment rate' row.", ["unemp","Unemployment rate"])
e("ind-deficit", "Budget balance", FIN, 1,
  "Revenue minus spending in a year: negative is a deficit, positive a surplus.",
  "Ottawa now also reports an 'operating balance' that excludes some capital investment. Deficits add to debt. canciv compares against the latest federal budget and PBO outlook.",
  ["budget","ind-debt","lever-l8","mech-budget-treasury"], ["budget","pbo"], "Watch the 'Budget balance' row.", ["deficit","Budget balance"])
e("ind-debt", "Federal debt", FIN, 2,
  "The accumulated total of past deficits, often shown as a share of GDP.",
  "Debt-to-GDP compares what is owed with the size of the economy. Interest costs depend on rates set in markets and by the Bank of Canada; pick a Bank of Canada world condition to see federal debt reprice.",
  ["ind-deficit","mech-loans-debt","lever-l8"], ["fiscal_ref","pbo"], "Watch the 'Federal debt' row.", ["debt","Federal debt","% of GDP"])
e("world-boc", "World condition: Bank of Canada policy rate", FIN, 2,
  "The Bank of Canada sets its policy rate independently. Ottawa and the provinces cannot set it; in Play it is a world condition, not a lever.",
  "A higher policy rate passes partly into 5-year mortgage rates. Fewer homes start the next year, prices ease, and the household debt-service ratio climbs as mortgages renew over about five years. Federal interest costs rise as debt is refinanced. The Bank publishes no rate path, so every path in canciv is a scenario, and most coefficients are estimates with ranges.",
  ["ind-debt","ind-starts","ind-price","mech-loans-debt"], ["boc_rate","dsr"], "Open World conditions in the PM panel.",
  ["BOC","Bank of Canada policy rate (world condition)","world condition","world conditions","mtg_rate","5-year mortgage rate Δ","dsr","Household debt-service ratio","debt service ratio"])
e("world-oil", "World condition: oil price", FIN, 2,
  "World markets set the oil price. Alberta, Saskatchewan and Newfoundland and Labrador plan their budgets on an assumed price and publish what each US$1 is worth.",
  "Alberta's Budget 2026 puts each US$1 a barrel of WTI at about $680 million a year; Saskatchewan's at about $16 million and Newfoundland and Labrador's (Brent) at about $33 million. canciv applies those budget sensitivities to a price change and adds an estimated effect on provincial GDP. They are straight-line approximations, less reliable far from the planned price.",
  ["ind-gdp","budget","division-of-powers"], ["ab_deck"], "Open World conditions in the PM panel.",
  ["WTI","Oil price vs provincial budget plans (world condition)","oil price","prov_rev","Provincial resource revenue Δ","resource revenue","royalties"])
e("ind-health", "Health access index (illustrative)", DATA, 3,
  "A placeholder index showing how health capacity might relate to population growth.",
  "Marked ILLUSTRATIVE: there is no agreed single measure of access, and levers do not move it causally. It points to real measures to explore, such as wait times and the share of people with a regular provider.",
  ["illustrative","who-health","lever-l7"], ["health_sys"], "Find the ILLUSTRATIVE health row.", ["health","Health access index (illustrative)"])
e("ind-csi", "Crime Severity Index trend (illustrative)", DATA, 3,
  "StatCan's Crime Severity Index weights police-reported crimes by seriousness.",
  "The CSI gives more weight to serious crimes than to minor ones, unlike a simple count. canciv shows its trend as ILLUSTRATIVE: no lever moves it causally. Police-reported data depend on reporting and enforcement as well as on crime.",
  ["illustrative","who-justice","mech-crime-policing"], ["crime"], "Find the ILLUSTRATIVE crime row.", ["csi","Crime Severity Index trend (illustrative)","CSI"])
e("ind-m-pledge", "Housing pledge vs homes started", MUNI, 2,
  "Progress of a municipality toward its provincial housing pledge.",
  "Ontario assigned large municipalities housing targets toward 1.5 million homes by 2031; Oakville's is 33,000. Progress counts housing starts (and some other units). Missing targets can affect provincial funding.",
  ["ind-starts","who-housing","strong-mayor"], ["oakville","on_planning"], "Start the Mayor role.", ["m_pledge","Homes started since 2023 vs pledge","pledge"])
e("ind-m-tax", "Average residential tax bill", MUNI, 2,
  "The typical home's annual property tax, combining tiers where relevant.",
  "Driven by the municipal levy, the region's levy and the education tax set by the province. canciv's Mayor lever changes only the local residential rate.",
  ["property-tax","lever-m2","two-tier"], ["mpac"], "Move the tax-rate lever.", ["m_tax","Average residential tax bill"])
e("ind-m-dc", "Development-charge reserve", MUNI, 3,
  "Money collected from development charges and held for growth infrastructure.",
  "DC revenue is restricted: it must be spent on the growth-related projects listed in the background study. A falling reserve can delay pipes and roads that new homes need.",
  ["development-charges","lever-m1","ind-m-backlog"], ["on_dc"], "Move the DC lever and watch the reserve.", ["m_dc","DC reserve"])
e("ind-m-backlog", "Infrastructure backlog", MUNI, 3,
  "The estimated cost of repairs and renewals that have been put off.",
  "Municipalities own most of Canada's public infrastructure. When capital spending falls short of what asset-management plans need, a backlog grows and tends to cost more later.",
  ["lever-m5","municipal-budget"], ["on_councillor","infra"], "Move capital spending.", ["m_backlog","Infrastructure backlog"])

e("lever-l1", "Lever: PR admissions", WHO, 1,
  "How many permanent residents Canada admits per year, set in the Levels Plan.",
  "Higher admissions raise population, housing demand and labour supply over time. Quebec sets its own number under the Canada–Québec Accord. In the sim this is a federal plan, not a bill: it can change each fall.",
  ["levels-plan","qc-accord","ind-pop","mech-immigration-attractiveness"], ["levels"], "Available from turn one as Prime Minister.", ["L1","PR admissions","PR"])
e("lever-l2", "Lever: temporary-resident arrivals", WHO, 2,
  "Arrivals of international students, temporary workers and others on temporary permits.",
  "Temporary residents count in the population while here. Some later become permanent residents. Ottawa has capped study permits and set targets to bring the NPR share down.",
  ["ind-npr","levels-plan","who-education"], ["levels"], "Unlocks after you move the PR lever.", ["L2","Temporary-resident arrivals"])
e("lever-l3", "Lever: federal housing $ (Build Canada Homes)", FIN, 2,
  "Federal money to build and finance housing, mainly through Build Canada Homes.",
  "Build Canada Homes, launched in 2025, finances and builds homes including affordable units, often on public land. Announced funding and money actually spent can differ; the PBO tracks the gap.",
  ["who-housing","budget","ind-starts"], ["bch","pbo"], "Open the PM housing panel.", ["L3","Federal housing $ (Build Canada Homes)","Build Canada Homes"])
e("lever-l4", "Lever: first-time-buyer GST rebate", FIN, 2,
  "Relief of the GST on new homes for first-time buyers, up to price limits.",
  "Lowering tax on new homes reduces buyers' costs and may encourage building, but part of the benefit can show up in prices. Tax changes need legislation; this one is law.",
  ["mech-taxation","who-housing","budget-implementation-act"], ["gst_rebate"], "Open the PM housing panel.", ["L4","First-time-buyer GST rebate","GST"])
e("lever-l5", "Lever: counter-tariff stance", WHO, 2,
  "How strongly Canada retaliates against foreign tariffs.",
  "Counter-tariffs put duties on imports from a country that tariffs Canadian goods. They pressure the other side and raise revenue, but also raise costs for Canadian buyers. Tariff policy is federal.",
  ["who-trade","mech-trade-routes"], ["tariffs","cusma"], "Try the tariff preset.", ["L5","Counter-tariff stance","counter-tariff"])
e("lever-l6", "Lever: defence % of GDP path", FIN, 2,
  "The planned path of defence spending as a share of the economy.",
  "Allies agreed NATO targets as a share of GDP. Raising spending changes the deficit; its effect on growth depends on where the money is spent. canciv flags the GDP multiplier on defence spending as a coefficient to check.",
  ["who-defence","ind-deficit","mech-budget-treasury"], ["dnd","budget"], "Open the PM fiscal panel.", ["L6","Defence % of GDP path","GDP multiplier on defence spending"])
e("lever-l7", "Lever: CHT escalator after 2027–28", FIN, 3,
  "How fast the Canada Health Transfer grows after the current guarantee ends.",
  "The CHT currently grows at least 5% a year to 2027–28, then follows a formula tied to GDP growth. A higher escalator gives provinces more for health care and raises federal spending.",
  ["transfers","who-health","ind-health"], ["major_transfers"], "Open the PM fiscal panel.", ["L7","CHT escalator after 2027-28","CHT escalator"])
e("lever-l8", "Lever: operating-balance target year", FIN, 3,
  "The year the federal government aims to balance its operating budget.",
  "An earlier target means less spending or more revenue sooner. The operating balance excludes some capital investment, so it differs from the overall budget balance.",
  ["ind-deficit","ind-debt","mech-loans-debt"], ["budget","pbo"], "Open the PM fiscal panel.", ["L8","Operating-balance target year","operating balance"])
e("lever-m1", "Lever: development-charge multiplier", MUNI, 2,
  "Scales the town's development charges relative to today's rates.",
  "Lower DCs can make projects pencil out, but the town must fund growth infrastructure another way: property tax, debt or delay. Provinces have also capped or discounted DCs by law.",
  ["development-charges","ind-m-dc"], ["on_dc"], "Start the Mayor role.", ["M1","Development-charge multiplier","× current"])
e("lever-m2", "Lever: residential tax-rate change", MUNI, 2,
  "The yearly change in the municipal residential tax rate.",
  "Raising it funds services and capital; lowering it means cuts or deferring work. Strong mayors propose the budget, but council still has a role.",
  ["property-tax","municipal-budget","ind-m-tax"], ["mpac"], "Start the Mayor role.", ["M2","Residential tax-rate change"])
e("lever-m3", "Lever: approvals throughput", MUNI, 2,
  "How fast the municipality processes planning and building applications compared with trend.",
  "Faster approvals reduce holding costs and can raise starts, but depend on staffing, zoning and provincial timelines. Ontario law sets fee refunds when some decisions are late.",
  ["zoning","ind-starts","mech-zoning"], ["on_planning"], "Start the Mayor role.", ["M3","Approvals throughput"])
e("lever-m4", "Lever: as-of-right density near transit", MUNI, 3,
  "Allows more homes near stations without case-by-case rezoning.",
  "Provinces mandate minimum densities (MTSA in Ontario, TOA in BC). Cities choose how far beyond the minimum to go and how fast. canciv separates the provincial mandate from the local choice.",
  ["mtsa-toa","zoning"], ["on_pps","bc_toa"], "Read 'MTSA and TOA'.", ["M4"])
e("lever-m5", "Lever: capital spending", MUNI, 2,
  "Yearly municipal spending on roads, parks and facilities.",
  "Capital spending can be funded by reserves, DCs, grants or debt. Spending less now can grow the infrastructure backlog.",
  ["municipal-budget","ind-m-backlog","mech-budget-treasury"], ["on_councillor","infra"], "Start the Mayor role.", ["M5","Capital spending (roads, parks, facilities)"])
e("lever-m6", "Lever: Affordable Housing CIP grants", MUNI, 3,
  "Local grants under a Community Improvement Plan to support affordable homes.",
  "Ontario municipalities can offer grants or fee relief within a Community Improvement Plan (CIP) area set out in their Official Plan. These support specific projects and cost the town money.",
  ["official-plan","municipal-budget","who-housing"], ["on_planning"], "Start the Mayor role.", ["M6","Affordable Housing CIP grants","CIP"])

# ---------------- (4) Game mechanics (SimGrammar) ----------------
G = json.loads((ROOT / "web/data/sim/glossary.json").read_text())
MECH_TEXT = {
 "budget-treasury": ("Money in, money out: canciv's treasury tracks revenue and spending flows against the official fiscal plan.", "Federal levers such as housing money, defence and transfers add spending; tax changes alter revenue. The difference is the budget balance, which feeds debt. The Mayor treasury works the same way with property tax, DCs and capital.", ["ind-deficit","budget","lever-l3","lever-m5"], ["budget","pbo"]),
 "taxation": ("Tax levers change revenue and also change behaviour, such as homebuying or construction.", "In canciv, taxation covers the GST rebate, property-tax rates and development charges. Each has a revenue effect and an assumed or sourced response.", ["lever-l4","lever-m1","lever-m2","property-tax"], ["gst_rebate","on_dc"]),
 "loans-debt": ("Deficits accumulate into debt, which grows with interest.", "canciv adds each year's deficit to federal debt and reports debt against GDP. Interest rates are not yet modelled, so debt costs are simplified.", ["ind-debt","lever-l8"], ["fiscal_ref"]),
 "trade-routes": ("Trade flows between Canada and partners respond to tariffs and agreements.", "canciv uses exposure by province and sector to estimate how tariffs and counter-tariffs shift output. Dated real events, not random shocks, drive scenarios.", ["lever-l5","who-trade"], ["cusma","tariffs"]),
 "supply-demand-pricing": ("Prices and rents move when demand (people) and supply (homes) change at different speeds.", "The size of these responses is ASSUMED in canciv, with ranges, because published estimates vary widely.", ["ind-price","assumption"], ["cmhc"]),
 "rci-demand": ("Demand for new housing builds up when population grows faster than the housing stock.", "Housing starts and the housing gap respond to population, approvals and costs. In city-builder games this is the residential/commercial/industrial demand meter.", ["ind-starts","ind-gap"], ["cmhc","starts"]),
 "immigration-attractiveness": ("Immigration levels set how many newcomers arrive and where they settle.", "In canciv, arrivals follow federal plans, with Quebec handled separately, and are spread across provinces and cities using observed settlement shares.", ["lever-l1","lever-l2","qc-accord"], ["levels"]),
 "lifecycle-aging": ("People are born, age and die; households form as people age.", "canciv's population baseline uses StatCan projections, and policy deltas are added on top. Ageing shapes labour supply and health demand.", ["ind-pop"], ["pop_est"]),
 "labor-market": ("Workers and jobs: labour supply meets demand to produce output.", "Population and participation drive potential output. canciv's link between immigration and unemployment is simple and flagged where assumed.", ["ind-gdp","ind-unemp"], ["lfs"]),
 "service-coverage": ("Public services such as health care have capacity that needs to keep up with population.", "canciv shows this channel as ILLUSTRATIVE for health access, linked to the CHT lever.", ["ind-health","lever-l7"], ["health_sys"]),
 "crime-policing": ("Crime and policing are shown as observed trends, not simulated outcomes.", "The Crime Severity Index trend is ILLUSTRATIVE; no lever claims a causal effect.", ["ind-csi","who-justice"], ["crime"]),
 "policy-toggles": ("Levers are on/off or slider policy choices compared against the official plan.", "Each lever has a legal status (law, plan, program, proposal) and a 'who controls' badge so you can see which government could actually make the change.", ["bill-to-law","division-of-powers"], ["legisinfo"]),
 "policy-influence-network": ("Policies affect each other through shared channels: population, housing, budgets.", "For example, higher immigration raises housing demand, which interacts with zoning and DCs. The 'Why?' view traces these links.", ["mech-policy-toggles","mech-causal"], ["simgrammar"]),
 "zoning": ("Rules about what can be built where, and how fast it gets approved.", "The Mayor's approvals and transit-density levers represent zoning choices within provincial mandates.", ["zoning","lever-m3","lever-m4"], ["on_planning"]),
 "data-overlays": ("Map layers that colour the country by a chosen measure.", "Atlas lenses show observed data; in Play, the map colours show simulated change versus the baseline, by province or CMA.", ["observed","geo-levels","delta"], ["statcan_census"]),
 "stats-dashboards": ("Tables and charts summarising every indicator with its source and status.", "Each row shows the baseline, the change, and the uncertainty band, with SOURCED or ASSUMED status.", ["delta","uncertainty"], ["pbo"]),
 "forecasting": ("Looking ahead by running the model across many plausible coefficient values.", "canciv's fan charts preview the next years; bands come from Monte Carlo draws over ASSUMED ranges.", ["uncertainty","monte-carlo","forecast-official"], ["pbo"]),
 "advisors": ("Advisors explain what a lever does and point to sources.", "In canciv, advisors are explainers, not partisan voices; they cite official sources and flag assumptions.", ["mech-stats-dashboards"], ["pbo"]),
 "triggered-event-chains": ("Dated real events, such as a bill coming into force or tariffs taking effect, that change the scenario.", "canciv uses only real, dated events with sources; it does not invent crises.", ["coming-into-force","lever-l5"], ["legisinfo"]),
}
for m in G["mechanics"]:
    s, b, rel, links = MECH_TEXT[m["id"]]
    e("mech-" + m["id"], "Mechanic: " + m["name"].replace("Labor", "Labour"), MECH, 3 if m["id"] in ("policy-influence-network","triggered-event-chains","forecasting") else 2,
      s, b, rel, links + ["simgrammar"], "Click a mechanic tag on any lever.", [m["id"], m["name"]], mechanic=m["id"])
    E[-1]["links"].append({"label": "SimGrammar: " + m["name"], "url": m["url"]})

e("monte-carlo", "Monte Carlo runs", MECH, 3,
  "Running the model many times with random draws from each assumed range.",
  "Each run picks values for ASSUMED coefficients within their ranges. Collecting the results gives a distribution, summarised by the median and the p10–p90 band.",
  ["uncertainty","assumption","mech-forecasting"], ["pbo"], "Open a fan chart.", ["Monte Carlo"])
e("mech-causal", "Why? queries", MECH, 3,
  "Ask why an indicator changed and see the chain of levers and coefficients behind it.",
  "The 'Why?' view reads the simulation's own log and lists each contribution, with links to each coefficient's source or assumption.",
  ["mech-policy-influence-network","assumption"], ["simgrammar"], "Click 'Why?' on any indicator.", ["Why?"])
e("presets", "Presets and scenarios", MECH, 2,
  "Ready-made, read-only scenarios built from real plans and debates.",
  "Presets such as 'Current federal plan' or 'US tariff escalation vs CUSMA renewal' load a set of lever values with a short story. 'Make this my run' copies them so you can change them.",
  ["mech-policy-toggles","forecast-official"], ["budget","levels"], "Open Play and pick a preset.", ["Preset","Make this my run"])
e("atlas-vs-play", "Atlas mode vs Play mode", MECH, 1,
  "Atlas shows real data; Play is an optional what-if simulator.",
  "Atlas is the default: every number is observed and sourced. Play lets you act as Prime Minister or Mayor and see simulated changes versus official forecasts. In Play, observed stats in the top bar are dimmed so they are not mistaken for simulated results.",
  ["observed","model-estimate","delta"], ["statcan_census"], "Always available.", ["Atlas","Play","SIM"])
e("roles", "Roles: Prime Minister and Mayor", MECH, 1,
  "Each role only gets levers that government actually controls.",
  "The Prime Minister role has federal levers: immigration, federal housing money, GST, tariffs, defence, transfers, fiscal targets. The Mayor role has municipal levers: DCs, property tax, approvals, density near transit, capital, grants. Provinces shape both through law.",
  ["division-of-powers","lever-l1","lever-m1"], ["constitution","on_councillor"], "Open Play.", ["Prime Minister","Mayor","Executive"])
e("status-chips", "Status chips: SOURCED, ASSUMED, baseline", DATA, 1,
  "Coloured chips show where every number comes from.",
  "SOURCED: taken from a published estimate, click for the citation. ASSUMED: a placeholder with a range, used in Monte Carlo draws. Baseline: the official forecast that results are compared against. ILLUSTRATIVE: shown for explanation only.",
  ["observed","assumption","forecast-official","illustrative"], ["pbo"], "Hover any chip in Play.", ["SOURCED","ASSUMED","baseline","ILLUSTRATIVE"])

def build() -> None:
    out = {"version": 1, "as_of": "2026-11-26", "language": "en-CA",
           "note": "canciv Civics codex: plain-English, non-partisan explainers. Each entry ≤120 words (summary+body). Mechanic definitions reference SimGrammar (CC BY 4.0).",
           "categories": [{"id": LAW, "name": "How laws are made"}, {"id": FIN, "name": "Public money"}, {"id": MUNI, "name": "Cities and towns"},
                          {"id": WHO, "name": "Who controls what"}, {"id": DATA, "name": "Reading the numbers"}, {"id": MECH, "name": "Game mechanics"}],
           "entries": E}
    (ROOT / "web/data/codex.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(len(E), "entries")


if __name__ == "__main__":
    build()
