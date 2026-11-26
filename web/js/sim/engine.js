// canciv Play-mode engine (research/08_sim_spec.md §C, §F, §I). Pure ES module: no DOM, runs in the browser and in Node.
//
// The sim models DIFFERENCES from official baselines (§C): X_t = X_t^baseline + ΔX_t(Δlevers). With every lever at its
// current setting and the external scenario at status quo, every Δ is exactly 0, so the engine reproduces the baseline.
// Every computed Δ is appended to an event log {id, t, geo, var, v, causes[], coef[]} (SimGrammar event-sourced runtime);
// "Why?" answers walk that log. State is a projection of [lever events + seed + engine version + data sha].

export const ENGINE_VERSION = "sim-0.1";
export const PROVS = ["10", "11", "12", "13", "24", "35", "46", "47", "48", "59", "60", "61", "62"];
const EPS = 1e-9;

// ---------------------------------------------------------------- RNG (deterministic)
export function createRng(seed = 1) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// ---------------------------------------------------------------- engine-side coefficients (P0, 2026-11-26)
// Used only when params.json does not (yet) carry a coefficient with the same id; params.json always wins. Same schema as
// params.json entries so why()/explain()/tornado()/Monte Carlo treat them identically. Every one is flagged ASSUMED with a
// range unless noted; see research/legislation/P0_engine_notes.md.
const BOC_MPR_JUL24 = "https://www.bankofcanada.ca/wp-content/uploads/2024/10/mpr-2024-07-print.pdf";
export const ENGINE_PARAMS = [
  { id: "qc_fed_only_share", label: "share of Quebec temporary arrivals outside Quebec's consent", value: 0.5, range: [0.3, 0.7], status: "ASSUMED", unit: "share", module: "C1",
    url: "https://www.canada.ca/en/immigration-refugees-citizenship/corporate/transparency/committees/secu-apr-30-2026/quebec-key-facts.html",
    note: "Fallback only (params.json defines it). Canada–Québec Accord: Quebec consents (CAQ) to students and TFWP, not to IMP/asylum. A federal L2 change reaches Quebec only through these federal-only streams: Quebec gets this share of its proportional share; the rest goes to the other provinces." },
  { id: "imm_u_excess", label: "newcomer unemployment gap (newcomers vs all workers)", value: 0.05, range: [0.02, 0.08], status: "ASSUMED", unit: "share", module: "labour",
    url: BOC_MPR_JUL24, note: "Bank of Canada MPR July 2024: newcomer unemployment 11.6% vs 6.4% overall (2024Q2) ≈ 5 pp gap; cyclical, so ranged 2–8 pp." },
  { id: "imm_lfpr", label: "labour-force participation of new arrivals", value: 0.65, range: [0.55, 0.75], status: "ASSUMED", unit: "share", module: "labour",
    url: "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1410008301", note: "LFS 14-10-0083 (immigrants landed ≤5 yrs) participation ≈ 65–70%; NPRs include students with lower participation." },
  { id: "imm_absorb", label: "share of last year's newcomer job-search gap still open after a year", value: 0.8, range: [0.65, 0.9], status: "ASSUMED", unit: "/yr", module: "labour",
    url: BOC_MPR_JUL24, note: "Absorption lag: BoC treats arrivals as 'newcomers' for 5 years; 0.8/yr retention ≈ 5-yr mean duration." },
  { id: "lf_share", label: "labour force as a share of population", value: 0.53, range: [0.52, 0.54], status: "ASSUMED", unit: "share", module: "labour",
    url: "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1410028701", note: "LFS 14-10-0287: ≈22M labour force / ≈41.5M population (2025)." },
  { id: "def_mult", label: "GDP multiplier on defence spending", value: 0.6, range: [0.3, 1.0], status: "ASSUMED", unit: "×", module: "fiscal",
    url: "https://www.elibrary.imf.org/display/book/9798229042758/CH002.xml", note: "IMF WEO Apr 2026 ch. 2: defence multiplier close to 1, lower with import leakage; StatCan I-O (CGAI 2021) GDP total multipliers 0.58 capital / 1.17 operational. Canada imports most major equipment, so 0.6 central." },
  { id: "m_backlog_carry", label: "annual cost of carrying infrastructure backlog (debt service)", value: 0.07, range: [0.05, 0.1], status: "ASSUMED", unit: "/yr", module: "mayor",
    url: "https://www.ontario.ca/document/financial-information-return-fir-municipalities", note: "20–30-yr debentures at ~4–5%: principal + interest ≈ 5–10% of the amount per year." },
  { id: "m_backlog_tax_share", label: "share of new backlog cost paid through the tax levy (rest debt-financed)", value: 0.5, range: [0, 1], status: "ASSUMED", unit: "share", module: "mayor",
    url: "https://www.ontario.ca/document/financial-information-return-fir-municipalities", note: "Council choice; 0 = all debt, 1 = all levy." },
];
const _warned = new Set();
function warnOnce(key, msg) { if (_warned.has(key)) return; _warned.add(key); if (typeof console !== "undefined") console.warn(`[canciv sim] ${msg}`); }
/** All coefficients: params.json first, then engine-side defaults for ids it lacks. */
export function allParams(params) {
  const base = [...params.params, ...(params.mayor_params || [])], have = new Set(base.map((p) => p.id));
  const eng = ENGINE_PARAMS.filter((p) => !have.has(p.id));
  const seen = new Set([...have, ...eng.map((p) => p.id)]);
  return [...base, ...eng, ...(params.world_params || []).filter((p) => !seen.has(p.id))];
}
/** Engine-defined PM lever: Quebec's own PR plan (Canada–Québec Accord). Used when params.json has no "QC" lever. */
export const QC_LEVER = { id: "QC", label: "Quebec PR plan change (set by Québec)", kind: "range", min: -30000, max: 30000, step: 1000, current: 0,
  unit: "persons/yr", status: "SOURCED", url: "https://www.quebec.ca/en/news/actualites/detail/tabling-orientations-immigration-2026-2029-plan-2026-complementary-measures-66844",
  note: "Québec sets its own permanent-immigration plan under the Canada–Québec Accord. Change vs its published plan; lands in Quebec only and adds to the national total. The federal L1 lever moves only the other provinces.",
  legal: { instrument: "plan", name: "Plan d'immigration du Québec 2026 + 2026–2029 orientations (Canada–Québec Accord, 1991)", stage: "tabled",
    dates: { tabled: "2025-11-06", assent: null, in_force: "2026-01-01" },
    source: "https://cdn-contenu.quebec.ca/cdn-contenu/adm/min/immigration/publications-adm/plan-immigration/PL_immigration_2026_MIFI.pdf", as_of: "2026-11-26" } };
export function pmLevers(params) { const L = params.levers.pm; return L.some((l) => l.id === "QC") ? L : [...L, QC_LEVER]; }

export function centralTheta(params) {
  const th = {};
  for (const p of allParams(params)) th[p.id] = p.value;
  return th;
}
/** One Monte-Carlo draw: triangular over [lo, hi] with mode = central value (uniform if central is outside). */
export function drawTheta(params, rng) {
  const th = {};
  // P2 world coefficients draw from a sub-stream seeded by this draw's core uniforms, so the main RNG stream (and hence
  // every pre-P2 Monte-Carlo band) is unchanged.
  const wIds = new Set((params.world_params || []).map((p) => p.id));
  let acc = 0, sub = null;
  for (const p of allParams(params)) {
    const [lo, hi] = p.range;
    const w = wIds.has(p.id);
    if (w && !sub) sub = createRng((Math.floor(acc * 2654435761) ^ 0x9e3779b9) >>> 0);
    const u = w ? sub() : rng();
    if (!w) acc = (acc + u) % 1e6;
    if (hi - lo < EPS) { th[p.id] = p.value; continue; }
    const c = Math.min(hi, Math.max(lo, p.value)), f = (c - lo) / (hi - lo);
    th[p.id] = u < f ? lo + Math.sqrt(u * (hi - lo) * (c - lo)) : hi - Math.sqrt((1 - u) * (hi - lo) * (hi - c));
  }
  return th;
}

export function defaultLevers(params, role = "pm") {
  const L = {};
  for (const l of role === "pm" ? pmLevers(params) : params.levers.mayor) L[l.id] = l.current;
  if (role === "pm") { L.US = params.levers.external.current; for (const w of worldLevers(params)) L[w.id] = w.current; }
  return L;
}

/** Year → value from a params entry that may carry {values|by_year|value:{year:v}} or a scalar. null if absent. */
function yearParam(params, id) {
  // sim_params.py emits year series under params.series[id].years[y] = {value, lo, hi, status, url}
  const ser = params.series?.[id];
  if (ser?.years) { const ys = Object.keys(ser.years).map(Number).sort((a, b) => a - b), last = ser.after_2029?.value;
    return (t) => { if (last != null && t > ys[ys.length - 1]) return +last; let v = ser.years[ys[0]].value; for (const y of ys) if (y <= t) v = ser.years[y].value; return +v; }; }
  const p = params.params.find((x) => x.id === id);
  if (!p) return null;
  const m = p.values || p.by_year || (p.value && typeof p.value === "object" ? p.value : null);
  if (m) { const ys = Object.keys(m).map(Number).sort((a, b) => a - b);
    return (t) => { let v = m[ys[0]]; for (const y of ys) if (y <= t) v = m[y]; return +v; }; }
  return typeof p.value === "number" ? () => p.value : null;
}

// ---------------------------------------------------------------- context (frozen read-only inputs)
/** extra: optional {exposure} (web/data/sim/exposure.json) and {policies} (web/data/sim/policies.json, P1 policy objects): sector-based provincial tariff exposure. Without it the
 *  engine falls back to baseline.gdp.tariff_exposure (manufacturing share) and warns once. */
export function createContext(params, baseline, extra = {}) {
  const B = baseline, yi = (y) => B.years.indexOf(y);
  const sh = (o) => { const s = PROVS.reduce((a, p) => a + (o[p] || 0), 0); return Object.fromEntries(PROVS.map((p) => [p, (o[p] || 0) / s])); };
  const shPR = sh(B.sh_pr.values), shSt = sh(B.starts.share);
  const shNPR = sh(Object.fromEntries(PROVS.map((p) => [p, B.npr_2025[p]])));
  const M1 = B.pop.scenarios.M1;
  // Quebec carve-out: federal L1 changes go to the other provinces only (shares renormalised without QC)
  const shPRx = Object.fromEntries(PROVS.map((p) => [p, p === "24" ? 0 : shPR[p] / (1 - shPR["24"])]));
  const shNPRx = Object.fromEntries(PROVS.map((p) => [p, p === "24" ? 0 : shNPR[p] / (1 - shNPR["24"])]));
  const qcPR = yearParam(params, "qc_pr"), qcTemp = yearParam(params, "qc_temp");
  if (!qcPR) warnOnce("qc_pr", "params.qc_pr absent: Quebec's plan level shown as its 2023–25 share of national PR (L1 still never moves Quebec)");
  const expo = extra.exposure?.tariff_exposure || (B.exposure?.tariff_exposure) || null;
  if (!expo) warnOnce("exposure", "exposure.json not supplied to createContext: provincial tariff exposure falls back to manufacturing share (baseline.gdp.tariff_exposure)");
  const P = allParams(params);
  const pol = extra.policies || null;
  const polById = pol ? Object.fromEntries(pol.policies.map((x) => [x.id, x])) : {};
  const l8 = params.levers.pm.find((l) => l.id === "L8");
  if (!l8?.shift) warnOnce("l8shift", "params L8.shift absent: using the P0 contract table (2027 = 0)");
  return deepFreeze({ shiftL8: l8?.shift || null, l3cur: params.levers.pm.find((l) => l.id === "L3")?.current ?? null, params, B, yi, shPR, shSt, shNPR, shPRx, shNPRx, M1, theta0: centralTheta(params), labels: labelMap(params),
    P, pmLevers: pmLevers(params), expo: expo || B.gdp.tariff_exposure, expoSrc: expo ? "sector" : "manufacturing", exposure: extra.exposure || null,
    qcPlan: (t) => (qcPR ? qcPR(t) : shPR["24"] * centralTheta(params).pr_base), qcPlanSrc: qcPR ? "param" : "share", qcTemp: qcTemp || null, pol, polById });
}
function deepFreeze(o) {
  if (o && typeof o === "object" && !Object.isFrozen(o)) { Object.freeze(o); for (const v of Object.values(o)) deepFreeze(v); }
  return o;
}
function labelMap(params) {
  const m = {};
  for (const r of ["pm", "mayor"]) { for (const l of params.levers[r]) m[l.id] = l.label; for (const i of params.indicators[r]) m[i.id] = i.label; }
  m.US = params.levers.external.label;
  for (const w of worldLevers(params)) m[w.id] = w.label;
  Object.assign(m, { dPR: "extra PR admissions", dTR: "extra temporary-resident arrivals", npr: "non-permanent residents", perm: "permanent residents added",
    hh: "households", compl: "completions", stock: "housing stock", bch: "Build Canada Homes units", gst: "GST-rebate starts effect",
    rev: "federal revenue", exp_def: "defence spending", exp_cht: "CHT", exp_bch: "federal housing spending", exp_gst: "GST rebate cost",
    exp_ei: "EI and automatic outlays", exp_cons: "spending restraint", interest: "interest on extra debt", customs: "customs revenue",
    bal: "budget balance ($B)", gdp_pop: "GDP from population", gdp_ext: "GDP from US tariffs", gdp_counter: "GDP from counter-tariffs", gdp_fis: "GDP from fiscal stance",
    health_sup: "physician supply (preset)", exp_pop: "spending on added residents", gdp_def: "GDP from defence spending",
    nc_lf: "newcomers still looking for work", u_imm: "unemployment from newcomer absorption", unemp: "unemployment rate", gdp_pc: "GDP per person",
    dQC: "Quebec PR plan change", QC: QC_LEVER.label, m_debt: "debt-financed share of backlog", m_levy: "levy needed to carry backlog",
    mtg_rate: "5-year mortgage rate", dsr: "household debt-service ratio", r_hh: "effective household interest rate", int_gov: "federal interest on repriced debt",
    gdp_oil: "GDP from the oil price", prov_rev: "provincial resource revenue", starts_rate: "starts response to mortgage rates", price_rate: "home-price response to mortgage rates",
    prog_units: "homes from a new spending program", exp_prog: "new program spending vs plan", dc_defer: "DC payment deferred to occupancy" });
  return m;
}

// ---------------------------------------------------------------- state
export function initState(ctx, { role = "pm", muni = null, seed = 1, levers = null, start = 2026, healthSupply = 0 } = {}) {
  const levs = levers ? { ...defaultLevers(ctx.params, role), ...levers } : defaultLevers(ctx.params, role);
  const st = { v: ENGINE_VERSION, role, muni, seed, start, year: start - 1, levers: levs, healthSupply,
    seq: 0, log: [], leverLog: [], res: {}, carry: null };
  if (role === "mayor") st.mayor = mayorSetup(ctx, muni);
  st.spec = leverSpec(ctx, st);
  return st;
}
/** Plain-JSON lever registry carried in the state (survives cloneState) so setLever can validate without ctx. */
function leverSpec(ctx, st) {
  const list = st.role === "pm" ? [...ctx.pmLevers, ctx.params.levers.external, ...worldLevers(ctx.params)] : ctx.params.levers.mayor;
  const A = st.mayor?.avail, note = ctx.params.mayor_data?.note || "no comparable public data";
  return Object.fromEntries(list.map((l) => [l.id, { options: l.options ? l.options.map((o) => String(o[0])) : null, labels: l.options ? l.options.map((o) => String(o[1])) : null,
    min: l.min ?? null, max: l.max ?? null, unavailable: A && l.needs && !A[l.needs] ? `${l.label} is unavailable for ${st.mayor.name}: ${note} (needs ${l.needs} data)` : null }]));
}
/** Validation result for a proposed lever value: null if OK, else {error, reason}. */
export function checkLever(st, id, value) {
  const S = st.spec;
  if (!S) return null;
  const s = S[id];
  if (!s) return { error: "unknown_lever", reason: `unknown lever "${id}" for role ${st.role}; valid: ${Object.keys(S).join(", ")}` };
  if (s.unavailable) return { error: "unavailable", reason: s.unavailable };
  if (s.options) {
    if (!s.options.includes(String(value))) {
      const k = s.labels.indexOf(String(value));
      return { error: "unknown_option", reason: `"${value}" is not an option id for ${id}; use one of ${s.options.join(", ")}${k >= 0 ? ` (you passed the label of "${s.options[k]}")` : ""}` };
    }
  } else if (typeof value !== "number" || !Number.isFinite(value)) return { error: "not_a_number", reason: `${id} takes a number, got ${JSON.stringify(value)}` };
  return null;
}
export function cloneState(st) { return JSON.parse(JSON.stringify(st)); }

function emit(st, ev, on) {
  if (!on) return null;
  const id = ++st.seq;
  st.log.push({ id, ...ev });
  return id;
}

/** Record a lever change (event-sourced input). Throws on an unknown lever id or option id (labels are not ids); for a
 *  Mayor lever without data for this municipality it records nothing, warns once and returns {error, reason}. */
export function setLever(st, id, value) {
  const bad = checkLever(st, id, value);
  if (bad) {
    if (bad.error === "unavailable") { warnOnce(`unavail:${st.muni}:${id}`, bad.reason); return bad; }
    throw new Error(`setLever: ${bad.reason}`);
  }
  const from = st.levers[id];
  if (from === value) return null;
  st.levers[id] = value;
  const id2 = ++st.seq;
  const ev = { id: id2, t: st.year + 1, kind: "lever", var: id, from, to: value };
  st.log.push(ev); st.leverLog.push(ev);
  return id2;
}

// ---------------------------------------------------------------- federal step
const DEF = { flat2: () => 2.0, "35by35": (y) => (y <= 2025 ? 2 : Math.min(3.5, 2 + (1.5 * (y - 2025)) / 10)), current: null };
function defencePct(B, opt, y) { return opt === "current" || !DEF[opt] ? B.fiscal.defence_pct[y] : DEF[opt](y); }
// L8: years of consolidation vs the official baseline. Read from params (levers.pm[L8].shift; the baseline already balances
// in 2027-28, so 2027 = 0). Fallback mirrors the P0 params contract.
const SHIFT_FALLBACK = { 2027: 0, 2028: -1, 2030: -3, 2032: -5, none: -6 };

/** Advance one year. Pure in its inputs: (state, levers, θ) → state with res[year] and log events. */
export function stepYear(ctx, st, th = ctx.theta0, { log = true } = {}) {
  if (st.role === "mayor") return stepMayor(ctx, st, th, { log });
  const { B, M1, yi } = ctx, t = st.year + 1;
  if (t > B.years[B.years.length - 1]) return st;
  const i = yi(t);
  const C = st.carry || { perm: {}, npr: {}, starts: {}, stock: {}, debt: 0, lastEv: {} };
  const prevEv = C.lastEv;
  const PO = policyOverlay(ctx, st, t, log), L = PO ? PO.L : st.levers;
  const lv = (k) => { const e = st.leverLog.filter((x) => x.var === k); return [...(e.length ? [e[e.length - 1].id] : []), ...(PO?.ev[k] ? [PO.ev[k]] : [])]; };
  const E = (o) => emit(st, { t, ...o }, log);
  const out = { geo: {}, nat: {} };
  const dPR = L.L1 - th.pr_base, dTR = L.L2 - th.tr_base;
  const evPR = Math.abs(dPR) > EPS ? E({ geo: "01", var: "dPR", v: dPR, causes: lv("L1"), coef: ["pr_base"] }) : null;
  const evTR = Math.abs(dTR) > EPS ? E({ geo: "01", var: "dTR", v: dTR, causes: lv("L2"), coef: ["tr_base"] }) : null;
  // Quebec carve-out (Canada–Québec Accord): Québec's own plan lever QC lands only in Quebec; federal L1 goes to the rest.
  const dQC = +(L.QC ?? 0) || 0;
  const evQC = Math.abs(dQC) > EPS ? E({ geo: "24", var: "dQC", v: dQC, causes: lv("QC"), coef: [] }) : null;

  // US scenario / counter-tariff / fiscal stance (national level %, provincial via exposure)
  const ext = L.US === "severe" ? th.tariff_severe_level * (t === 2026 ? 0.5 : 1) : L.US === "deescalate" ? (t === 2026 ? 0.3 : 0.6) : 0;
  const counter = L.L5 === "escalate" ? th.counter_gdp : 0;
  const shift = (ctx.shiftL8 || SHIFT_FALLBACK)[L.L8] ?? 0;
  const ngdpB = B.gdp.nominal[t], rgdpB = B.gdp.real[t];
  const cons = t >= 2027 ? -shift * th.consolidation_step * ngdpB : 0; // $B: negative = restraint
  const gdpFis = th.fiscal_mult * (cons / ngdpB) * 100;
  // Defence spending multiplier (symmetric: a lower path than the official one is a GDP drag, a higher one a boost)
  const expDefB = ((defencePct(B, L.L6, t) - B.fiscal.defence_pct[t]) / 100) * ngdpB;
  const gdpDef = (th.def_mult ?? 0) * (expDefB / ngdpB) * 100;
  const evDef = Math.abs(gdpDef) > EPS ? E({ geo: "01", var: "gdp_def", v: gdpDef, causes: lv("L6"), coef: ["def_mult"] }) : null;
  const evExt = Math.abs(ext) > EPS ? E({ geo: "01", var: "gdp_ext", v: ext, causes: lv("US"), coef: [L.US === "severe" ? "tariff_severe_level" : "tariff_drag_now"] }) : null;
  const evCounter = Math.abs(counter) > EPS ? E({ geo: "01", var: "gdp_counter", v: counter, causes: lv("L5"), coef: ["counter_gdp"] }) : null;
  const evFis = Math.abs(gdpFis) > EPS ? E({ geo: "01", var: "gdp_fis", v: gdpFis, causes: lv("L8"), coef: ["consolidation_step", "fiscal_mult"] }) : null;

  // GST rebate & BCH
  const gstEff = L.L4 === "off" ? -th.eps_gst : L.L4 === "1.5m" ? 0.5 * th.eps_gst : 0;
  // Policy Δ is measured from the lever's current setting (accrual $1.46B/yr). bch_base's range [1.46, 2.6] is an
  // accounting-basis note (accrual vs cash, P0 contract §1), not an uncertainty on the policy change, so it is not drawn here.
  const bch0 = ctx.l3cur ?? th.bch_base;
  const bchUnits = ((L.L3 - bch0) * 1e9) / th.bch_cost_unit;
  const evBch = Math.abs(bchUnits) > EPS ? E({ geo: "01", var: "bch", v: bchUnits, causes: lv("L3"), coef: ["bch_cost_unit", "bch_base"] }) : null;
  const evGst = Math.abs(gstEff) > EPS ? E({ geo: "01", var: "gst", v: gstEff * B.starts.national_2025, causes: lv("L4"), coef: ["eps_gst"] }) : null;
  const WC = worldStep(ctx, st, th, t, L, C, E, lv); // P2 world conditions (BoC rate, oil); all-zero at status quo
  const progUnits = PO?.units || 0; // P1: homes from a new spending program (policy channel prog_units)
  const evProg = Math.abs(progUnits) > EPS ? E({ geo: "01", var: "prog_units", v: progUnits, causes: PO.chanEv.filter(Boolean), coef: ["policy: cost_per_unit, delivery_rate, lag_curve"] }) : null;

  let nat = { pop: 0, npr: 0, hh: 0, starts: 0, stock: 0, gdpPopW: 0, popB: 0, nprB: 0 };
  const w = [th.lag_w0, th.lag_w1, th.lag_w2, th.lag_w3];
  const healthSup = st.healthSupply ? st.healthSupply * Math.min(1, (t - 2025) / 10) : 0;
  const gdpPopByP = {};
  for (const p of PROVS) {
    const popB = M1[p][i], nprB = B.npr_share_path.values[t] * M1["01"][i] * ctx.shNPR[p];
    // L2: a federal TR change reaches Quebec only via federal-only streams (IMP, asylum): qc_fed_only_share of its
    // proportional share; the rest goes to the other provinces (Quebec-consent streams follow qc_temp, Québec's plan)
    const qcTr = th.qc_fed_only_share ?? 1;
    const dPRp = p === "24" ? dQC : dPR * ctx.shPRx[p];
    const dTRp = p === "24" ? dTR * ctx.shNPR[p] * qcTr : dTR * (ctx.shNPR[p] + ctx.shNPR["24"] * (1 - qcTr) * ctx.shNPRx[p]);
    const perm0 = C.perm[p] || 0, npr0 = C.npr[p] || 0;
    const perm = perm0 * (1 - th.emig_rate) + dPRp;
    const npr = npr0 * (1 - th.npr_outflow) + dTRp - th.tr_to_pr * dPRp;
    const dPop = perm + npr - th.tr_to_pr * dPRp * 0; // transitions move people NPR→PR: already netted in npr
    const pe = prevEv[p] || {};
    const evNpr = Math.abs(npr) > 1e-6 ? E({ geo: p, var: "npr", v: npr, causes: [evTR, p === "24" ? evQC : evPR, pe.npr].filter(Boolean), coef: ["npr_outflow", "tr_to_pr", ...(p === "24" ? ["qc_fed_only_share"] : [])] }) : null;
    const evPerm = Math.abs(perm) > 1e-6 ? E({ geo: p, var: "perm", v: perm, causes: [p === "24" ? evQC : evPR, pe.perm].filter(Boolean), coef: ["emig_rate"] }) : null;
    const evPop = Math.abs(dPop) > 1e-6 ? E({ geo: p, var: "pop", v: dPop, causes: [evPerm, evNpr].filter(Boolean), coef: [] }) : null;
    const dHH = th.headship_perm * perm + th.headship_npr * npr;
    const evHH = Math.abs(dHH) > 1e-6 ? E({ geo: p, var: "hh", v: dHH, causes: [evPerm, evNpr].filter(Boolean), coef: ["headship_perm", "headship_npr"] }) : null;
    const startsB = B.starts.national_2025 * ctx.shSt[p];
    const dStarts = startsB * gstEff + (bchUnits + progUnits) * ctx.shSt[p] + startsB * WC.startsF;
    const evSt = Math.abs(dStarts) > 1e-6 ? E({ geo: p, var: "starts", v: dStarts, causes: [evBch, evGst, evProg, WC.evStarts].filter(Boolean), coef: [...(evBch ? ["bch_cost_unit"] : []), ...(evGst ? ["eps_gst"] : []), ...(WC.evStarts ? ["eps_starts_rate"] : [])] }) : null;
    const hist = (C.starts[p] || []).concat([{ v: dStarts, ev: evSt }]);
    let compl = 0; const cc = [];
    for (let k = 0; k < 4; k++) { const h = hist[hist.length - 1 - k]; if (h) { compl += w[k] * h.v; if (h.ev && Math.abs(h.v) > EPS) cc.push(h.ev); } }
    const stock = (C.stock[p] || 0) * (1 - th.demolition) + compl;
    const evStock = Math.abs(stock) > 1e-6 ? E({ geo: p, var: "stock", v: stock, causes: [...cc, pe.stock].filter(Boolean), coef: ["lag_w0", "lag_w1", "lag_w2", "lag_w3", "demolition"] }) : null;
    const gap = dHH / (1 - th.vacancy_star) - stock;
    const evGap = Math.abs(gap) > 1e-6 ? E({ geo: p, var: "gap_pbo", v: gap, causes: [evHH, evStock].filter(Boolean), coef: ["vacancy_star"] }) : null;
    const hhB = th.headship_perm * (popB - nprB) + th.headship_npr * nprB, stockB = hhB / (1 - th.vacancy_star);
    const x = Math.log(1 + dHH / hhB) - Math.log(1 + stock / stockB);
    const price = (Math.exp(th.price_k * x + WC.priceL) - 1) * 100, rent = (Math.exp(th.rent_k * x) - 1) * 100;
    const evPrice = Math.abs(price) > 1e-9 ? E({ geo: p, var: "price", v: price, causes: [evHH, evStock, WC.evPrice].filter(Boolean), coef: ["price_k", ...(WC.evPrice ? ["eps_price_rate"] : [])] }) : null;
    const evRent = Math.abs(rent) > 1e-9 ? E({ geo: p, var: "rent", v: rent, causes: [evHH, evStock].filter(Boolean), coef: ["rent_k"] }) : null;
    const gdpPop = th.gdp_pop_elast * (dPop / popB) * 100;
    const expo = ctx.expo[p] ?? 1;
    const oilP = WC.oil[p]?.gdp || 0;
    const shockP = (ext + counter) * expo + gdpFis + gdpDef + oilP; // non-population GDP shock, % of provincial GDP
    const gdpPct = gdpPop + shockP;
    gdpPopByP[p] = gdpPop;
    const evGdp = Math.abs(gdpPct) > 1e-9 ? E({ geo: p, var: "gdp", v: gdpPct, causes: [evPop, evExt, evCounter, evFis, evDef, WC.oil[p]?.evGdp].filter(Boolean), coef: ["gdp_pop_elast", ...(evExt || evCounter ? [`tariff exposure ×${(+expo).toFixed(2)} (${ctx.expoSrc} mix)`] : []), ...(evDef ? ["def_mult"] : [])] }) : null;
    // Labour market: newcomers still searching (absorption lag) + Okun on the province's own GDP shock
    const arrivals = dPRp * (1 - th.tr_to_pr) + dTRp; // new arrivals (PR transitions from NPR are not new labour supply)
    const nc = (C.nc?.[p] || 0) * (th.imm_absorb ?? 0) + (th.imm_lfpr ?? 0) * arrivals;
    const uImm = (100 * (th.imm_u_excess ?? 0) * nc) / ((th.lf_share ?? 0.53) * popB);
    const uP = th.okun * shockP + uImm;
    const evU = Math.abs(uP) > 1e-9 ? E({ geo: p, var: "unemp", v: uP, causes: [evPop, evExt, evCounter, evFis, evDef, WC.oil[p]?.evGdp].filter(Boolean), coef: ["okun", "imm_u_excess", "imm_absorb", "imm_lfpr"] }) : null;
    const gdpPcP = ((B.gdp.real[t] * B.gdp.share[p] * 1e9) * (1 + gdpPct / 100)) / (popB + dPop) - (B.gdp.real[t] * B.gdp.share[p] * 1e9) / popB;
    const evGpc = Math.abs(gdpPcP) > 1e-6 ? E({ geo: p, var: "gdp_pc", v: gdpPcP, causes: [evGdp, evPop].filter(Boolean), coef: [] }) : null;
    (C.nc ||= {})[p] = nc; nat.nc = (nat.nc || 0) + nc;
    const nprShareD = (nprB + npr) / (popB + dPop) - nprB / popB;
    const evNs = Math.abs(nprShareD) > 1e-12 ? E({ geo: p, var: "npr_share", v: nprShareD * 100, causes: [evNpr, evPop].filter(Boolean), coef: [] }) : null;
    const health = -100 * th.health_use_new * (dPop / popB) + 100 * healthSup;
    const evHealth = Math.abs(health) > 1e-9 ? E({ geo: p, var: "health", v: health, causes: [evPop].filter(Boolean), coef: ["health_use_new"] }) : null;
    out.geo[p] = { pop: dPop, npr, perm, hh: dHH, starts: dStarts, compl, stock, gap_pbo: gap, gap_cmhc: gap, price, rent, gdp: gdpPct, gdp_pc: gdpPcP, unemp: uP, u_imm: uImm, npr_share: nprShareD * 100, health, csi: 0,
      mtg_rate: WC.dMtg, dsr: WC.dsr, prov_rev: WC.oil[p]?.rev || 0 };
    out.ev = out.ev || {}; out.ev[p] = { pop: evPop, npr: evNpr, perm: evPerm, hh: evHH, starts: evSt, stock: evStock, gap_pbo: evGap, gap_cmhc: evGap, price: evPrice, rent: evRent, gdp: evGdp, gdp_pc: evGpc, unemp: evU, npr_share: evNs, health: evHealth };
    C.perm[p] = perm; C.npr[p] = npr; C.starts[p] = hist.slice(-4); C.stock[p] = stock;
    C.lastEv[p] = { npr: evNpr, perm: evPerm, stock: evStock };
    nat.pop += dPop; nat.npr += npr; nat.hh += dHH; nat.starts += dStarts; nat.stock += stock; nat.popB += popB; nat.nprB += nprB;
    nat.gdpPopW += gdpPop * B.gdp.share[p];
  }
  // National macro + fiscal
  const gdpPct = nat.gdpPopW + ext + counter + gdpFis + gdpDef + WC.oilN;
  const uImmN = (100 * (th.imm_u_excess ?? 0) * (nat.nc || 0)) / ((th.lf_share ?? 0.53) * nat.popB);
  const evUImm = Math.abs(uImmN) > 1e-9 ? E({ geo: "01", var: "u_imm", v: uImmN, causes: [], coef: ["imm_u_excess", "imm_lfpr", "imm_absorb", "lf_share"] }) : null;
  const du = (th.okun * (ext + counter + gdpFis + gdpDef + WC.oilN) || 0) + uImmN;
  const dNGDP = (ngdpB * gdpPct) / 100;
  const customs = L.L5 === "none" ? (t <= 2027 ? -th.customs_counter : 0) : L.L5 === "escalate" ? th.customs_counter : 0;
  const rev = th.rev_share * th.beta_rev * dNGDP + customs;
  const ngdpS = ngdpB + dNGDP;
  const expDef = ((defencePct(B, L.L6, t) - B.fiscal.defence_pct[t]) / 100) * ngdpS; // (multiplier above uses the baseline-GDP $ to avoid circularity)
  const chtFixed = t <= 2027 ? B.fiscal.cht[t] : B.fiscal.cht[2027] * Math.pow(1.05, t - 2027);
  const expCht = L.L7 === "fixed5" ? chtFixed - B.fiscal.cht[t] : 0;
  const expBch = L.L3 - (ctx.l3cur ?? th.bch_base);
  const expGst = L.L4 === "off" ? -th.gst_cost : L.L4 === "1.5m" ? 0.5 * th.gst_cost : 0;
  const expEi = th.ei_per_pp * du;
  const interest = th.r_eff * C.debt;
  const expPop = 0.155 * ngdpB * th.exp_pop * (nat.pop / nat.popB);
  const expProg = PO?.spend || 0; // P1: Δ program spending vs the plan already in the Budget 2026 baseline
  const exp = expDef + expCht + expBch + expGst + expEi + cons + interest + expPop + expProg + WC.intGov;
  const bal = rev - exp;
  const debt = C.debt - bal;
  C.debt = debt;
  const balPct = (bal * 100 - B.fiscal.balance_pct[t] * dNGDP) / ngdpS;
  const debtPct = (debt * 100 - B.fiscal.debt_pct[t] * dNGDP) / ngdpS;
  const rgdpS = rgdpB * (1 + gdpPct / 100), popS = M1["01"][i] + nat.pop;
  const gdpPc = (rgdpS * 1e9) / popS - (rgdpB * 1e9) / M1["01"][i];
  const nprShare = ((nat.nprB + nat.npr) / popS - nat.nprB / M1["01"][i]) * 100;
  const pev = (k) => PROVS.map((p) => out.ev[p][k]).filter(Boolean);
  const ne = {};
  ne.pop = Math.abs(nat.pop) > 1e-6 ? E({ geo: "01", var: "pop", v: nat.pop, causes: pev("pop"), coef: ["pr_base"] }) : null;
  ne.npr_share = Math.abs(nprShare) > 1e-12 ? E({ geo: "01", var: "npr_share", v: nprShare, causes: pev("npr_share"), coef: [] }) : null;
  ne.starts = Math.abs(nat.starts) > 1e-6 ? E({ geo: "01", var: "starts", v: nat.starts, causes: pev("starts"), coef: [] }) : null;
  ne.gap_pbo = Math.abs(nat.hh / (1 - th.vacancy_star) - nat.stock) > 1e-6 ? E({ geo: "01", var: "gap_pbo", v: nat.hh / (1 - th.vacancy_star) - nat.stock, causes: pev("gap_pbo"), coef: ["vacancy_star"] }) : null;
  ne.gap_cmhc = ne.gap_pbo;
  const xN = Math.log(1 + nat.hh / (nat.popB * th.headship_perm)) - Math.log(1 + nat.stock / ((nat.popB * th.headship_perm) / (1 - th.vacancy_star)));
  const priceN = (Math.exp(th.price_k * xN + WC.priceL) - 1) * 100, rentN = (Math.exp(th.rent_k * xN) - 1) * 100;
  ne.price = Math.abs(priceN) > 1e-9 ? E({ geo: "01", var: "price", v: priceN, causes: pev("price"), coef: ["price_k"] }) : null;
  ne.rent = Math.abs(rentN) > 1e-9 ? E({ geo: "01", var: "rent", v: rentN, causes: pev("rent"), coef: ["rent_k"] }) : null;
  const evGdpPop = Math.abs(nat.gdpPopW) > 1e-9 ? E({ geo: "01", var: "gdp_pop", v: nat.gdpPopW, causes: [ne.pop].filter(Boolean), coef: ["gdp_pop_elast"] }) : null;
  ne.gdp = Math.abs(gdpPct) > 1e-9 ? E({ geo: "01", var: "gdp", v: (rgdpB * gdpPct) / 100, causes: [evGdpPop, evExt, evCounter, evFis, evDef, WC.evOilN].filter(Boolean), coef: [] }) : null;
  ne.gdp_pc = Math.abs(gdpPc) > 1e-6 ? E({ geo: "01", var: "gdp_pc", v: gdpPc, causes: [ne.gdp, ne.pop].filter(Boolean), coef: [] }) : null;
  ne.unemp = Math.abs(du) > 1e-9 ? E({ geo: "01", var: "unemp", v: du, causes: [evExt, evCounter, evFis, evDef, evUImm, WC.evOilN].filter(Boolean), coef: ["okun"] }) : null;
  const fe = [];
  const fev = (k, v, causes, coef) => { if (Math.abs(v) > 1e-9) fe.push(E({ geo: "01", var: k, v, causes: causes.filter(Boolean), coef })); };
  fev("rev", rev, [ne.gdp, ...lv("L5")], ["rev_share", "beta_rev", "customs_counter"]);
  fev("exp_def", -expDef, lv("L6"), []); fev("exp_cht", -expCht, lv("L7"), ["cht_2026"]); fev("exp_bch", -expBch, lv("L3"), ["bch_base"]);
  fev("exp_gst", -expGst, lv("L4"), ["gst_cost"]); fev("exp_ei", -expEi, [ne.unemp], ["ei_per_pp"]); fev("exp_cons", -cons, lv("L8"), ["consolidation_step"]);
  fev("exp_pop", -expPop, [ne.pop], ["exp_pop"]);
  fev("exp_prog", -expProg, PO ? PO.chanEv : [], []);
  fev("interest", -interest, [C.lastEv.debt], ["r_eff"]);
  fev("int_gov", -WC.intGov, [WC.evGov], ["gov_pass", "gov_roll", "fed_mkt_debt"]);
  ne.deficit = Math.abs(balPct) > 1e-12 ? E({ geo: "01", var: "deficit", v: balPct, causes: fe, coef: [] }) : null;
  ne.debt = Math.abs(debtPct) > 1e-12 ? E({ geo: "01", var: "debt", v: debtPct, causes: [ne.deficit, C.lastEv.debt].filter(Boolean), coef: [] }) : null;
  C.lastEv.debt = ne.debt;
  const healthN = PROVS.reduce((a, p) => a + out.geo[p].health * (M1[p][i] / M1["01"][i]), 0);
  ne.health = Math.abs(healthN) > 1e-9 ? E({ geo: "01", var: "health", v: healthN, causes: pev("health"), coef: ["health_use_new"] }) : null;
  out.nat = { pop: nat.pop, npr_share: nprShare, starts: nat.starts, gap_pbo: nat.hh / (1 - th.vacancy_star) - nat.stock, gap_cmhc: nat.hh / (1 - th.vacancy_star) - nat.stock,
    price: priceN, rent: rentN, gdp: (rgdpB * gdpPct) / 100, gdp_pct: gdpPct, gdp_pc: gdpPc, unemp: du, deficit: balPct, debt: debtPct, health: healthN, csi: 0,
    bal_bn: bal, debt_bn: debt, rev, exp, prog_units: progUnits, exp_prog: expProg,
    mtg_rate: WC.dMtg, dsr: WC.dsr, r_pol: WC.dPol, int_gov: WC.intGov, prov_rev: WC.provRevN, wti: WC.dW };
  ne.mtg_rate = WC.evMtg; ne.dsr = WC.evDsr; ne.prov_rev = WC.evRevN;
  if (PO) out.pol = { active: PO.active, levers: PO.diff };
  out.nev = ne;
  st.carry = C;
  st.res[t] = out;
  st.year = t;
  return st;
}

// ---------------------------------------------------------------- P2 world conditions (research/P2_spec.md §1, §4)
// External scenarios the PM does not set: Bank of Canada policy rate (BOC, % level) and the oil price (WTI, US$/bbl vs the
// provincial budget plans). Defined in params.levers.world; coefficients in params.world_params. At the status-quo
// setting every term below is exactly 0 and no event is emitted, so outputs are bit-identical to the pre-P2 engine.
export function worldLevers(params) { return params.levers?.world || []; }
export function isWorld(ctx, id) { return worldLevers(ctx.params).some((w) => w.id === id); }
const OIL_PROV = { "48": ["wti_rev_ab", "wti_gdp_ab"], "47": ["wti_rev_sk", "wti_gdp_sk"], "10": ["wti_rev_nl", "wti_gdp_nl"] };
/** Rate channel: Δ policy → Δ 5-yr mortgage (pass-through) → starts (1-yr lag), prices, effective household rate
 *  (variable share now + fixed renewals at mtg_roll/yr) → DSR; federal market debt repricing → interest. */
export function rateChannel(th, dPol, prev = {}) {
  const dMtg = (th.boc_pass ?? 0) * dPol;
  const fix = (prev.fix || 0) + (th.mtg_roll ?? 0) * (dMtg - (prev.fix || 0));
  const rHH = (th.hh_var_share ?? 0) * dPol + (1 - (th.hh_var_share ?? 0)) * fix;
  const gov = (prev.gov || 0) + (th.gov_roll ?? 0) * ((th.gov_pass ?? 0) * dPol - (prev.gov || 0));
  return { dMtg, fix, rHH, dsr: (th.kappa_dsr ?? 0) * rHH, gov, intGov: ((th.fed_mkt_debt ?? 0) * gov) / 100,
    startsF: Math.exp((th.eps_starts_rate ?? 0) * (prev.dMtg || 0)) - 1, priceL: (th.eps_price_rate ?? 0) * dMtg };
}
/** Oil channel for one province: revenue $B = s·ΔUS$, real GDP % = η·ΔUS$/ref·100. Linear near the plan price. */
export function oilChannel(th, p, dW) {
  const k = OIL_PROV[p]; if (!k || !dW) return null;
  return { rev: (th[k[0]] ?? 0) * dW, gdp: (th[k[1]] ?? 0) * (dW / (th.wti_ref || 65)) * 100, coef: k };
}
function worldStep(ctx, st, th, t, L, C, E, lv) {
  const W = worldLevers(ctx.params), cur = Object.fromEntries(W.map((w) => [w.id, w.current]));
  const z = { startsF: 0, priceL: 0, dMtg: 0, dsr: 0, intGov: 0, dPol: 0, dW: 0, oil: {}, oilN: 0, provRevN: 0 };
  if (!W.length) return z;
  const prev = C.w || {};
  const dPol = cur.BOC != null && L.BOC != null ? L.BOC - cur.BOC : 0;
  const R = dPol || prev.fix || prev.gov || prev.dMtg ? rateChannel(th, dPol, prev) : null;
  if (R) {
    Object.assign(z, { dPol, dMtg: R.dMtg, dsr: R.dsr, intGov: R.intGov, startsF: R.startsF, priceL: R.priceL });
    const c = lv("BOC");
    z.evMtg = Math.abs(R.dMtg) > EPS ? E({ geo: "01", var: "mtg_rate", v: R.dMtg, causes: c, coef: ["boc_pass"] }) : null;
    z.evStarts = Math.abs(R.startsF) > EPS ? E({ geo: "01", var: "starts_rate", v: R.startsF * 100, causes: [prev.evMtg].filter(Boolean), coef: ["eps_starts_rate"] }) : null;
    z.evPrice = Math.abs(R.priceL) > EPS ? E({ geo: "01", var: "price_rate", v: (Math.exp(R.priceL) - 1) * 100, causes: [z.evMtg].filter(Boolean), coef: ["eps_price_rate"] }) : null;
    const evR = Math.abs(R.rHH) > EPS ? E({ geo: "01", var: "r_hh", v: R.rHH, causes: [z.evMtg, ...c].filter(Boolean), coef: ["hh_var_share", "mtg_roll"] }) : null;
    z.evDsr = Math.abs(R.dsr) > EPS ? E({ geo: "01", var: "dsr", v: R.dsr, causes: [evR].filter(Boolean), coef: ["kappa_dsr"] }) : null;
    z.evGov = Math.abs(R.intGov) > EPS ? E({ geo: "01", var: "int_gov", v: -R.intGov, causes: c, coef: ["gov_pass", "gov_roll", "fed_mkt_debt"] }) : null;
    C.w = { fix: R.fix, gov: R.gov, dMtg: R.dMtg, evMtg: z.evMtg };
  }
  const dW = cur.WTI != null && L.WTI != null ? L.WTI - cur.WTI : 0;
  if (dW) {
    z.dW = dW; const c = lv("WTI"), evs = [];
    for (const p of Object.keys(OIL_PROV)) {
      const o = oilChannel(th, p, dW); if (!o) continue;
      const evRev = E({ geo: p, var: "prov_rev", v: o.rev, causes: c, coef: [o.coef[0]] });
      const evGdp = E({ geo: p, var: "gdp_oil", v: o.gdp, causes: c, coef: [o.coef[1], "wti_ref"] });
      z.oil[p] = { ...o, evRev, evGdp }; evs.push(evRev);
      z.oilN += o.gdp * ctx.B.gdp.share[p]; z.provRevN += o.rev;
    }
    z.evRevN = E({ geo: "01", var: "prov_rev", v: z.provRevN, causes: evs.filter(Boolean), coef: [] });
    z.evOilN = E({ geo: "01", var: "gdp_oil", v: z.oilN, causes: Object.values(z.oil).map((o) => o.evGdp).filter(Boolean), coef: [] });
  }
  return z;
}

/** Run forward to `toYear` (inclusive) with the current levers. */
export function runTo(ctx, st, toYear, th = ctx.theta0, opts = {}) {
  while (st.year < toYear) stepYear(ctx, st, th, opts);
  return st;
}

// ---------------------------------------------------------------- baseline + indicator values
export function baseValue(ctx, id, geo, t) {
  const { B, M1, yi } = ctx, i = yi(t), th = ctx.theta0;
  if (i < 0) return null;
  const nat = geo === "01";
  switch (id) {
    case "pop": return M1[geo][i];
    case "npr_share": return B.npr_share_path.values[t] * 100;
    case "starts": return B.starts.national_2025 * (nat ? 1 : ctx.shSt[geo]);
    case "gap_pbo": return B.housing_gap.pbo[t] * (nat ? 1 : M1[geo][i] / M1["01"][i]);
    case "gap_cmhc": return B.housing_gap.cmhc[t] * (nat ? 1 : M1[geo][i] / M1["01"][i]);
    case "price": case "rent": case "mtg_rate": case "prov_rev": return 0;
    case "dsr": return ctx.params.world_base?.dsr?.value ?? 0;
    case "gdp": return B.gdp.real[t] * (nat ? 1 : B.gdp.share[geo]);
    case "gdp_pc": return (B.gdp.real[t] * 1e9 * (nat ? 1 : B.gdp.share[geo])) / M1[geo][i];
    case "unemp": return B.unemp.values[t]; // provinces: national track (no provincial official path ingested)
    case "deficit": return B.fiscal.balance_pct[t];
    case "debt": return B.fiscal.debt_pct[t];
    case "health": return 100;
    case "csi": { const c = B.csi.by_geo[geo]; return c ? c.csi_2025 * Math.exp(c.g * (t - 2025)) : null; }
    default: return th[id] ?? null;
  }
}
/** {base, sim, delta, pct} for an indicator at geo/year from a run state. */
export function indicator(ctx, st, id, geo, t) {
  const base = baseValue(ctx, id, geo, t);
  const r = st.res[t];
  let d = 0;
  if (r) {
    if (geo === "01") d = r.nat[id] ?? 0;
    else if (id === "gdp") d = (base * (r.geo[geo]?.gdp || 0)) / 100;
    else d = r.geo[geo]?.[id] ?? 0;
  }
  d = d || 0;
  const sim = base == null ? null : base + d;
  return { base, sim, delta: d, pct: base ? (d / Math.abs(base)) * 100 : null };
}

// ---------------------------------------------------------------- Monte Carlo + branch preview
function pct(a, q) { const s = [...a].sort((x, y) => x - y); const k = (s.length - 1) * q, lo = Math.floor(k), hi = Math.ceil(k); return s[lo] + (s[hi] - s[lo]) * (k - lo); }

/** N draws of θ from the current state with a lever set held to toYear. Returns {years, bands:{id:{geo:[{y,p10,p50,p90}]}}}. */
export function monteCarlo(ctx, st0, { n = 200, seed = 7, toYear = 2040, levers = null, external = null, ids = null, geos = ["01"],
  policies = null, samplePolicies = true, conditional = false } = {}) {
  const rng = createRng(seed);
  // P1: policy draws (passage by stage odds, delivery, reversal) use their own stream so θ draws, and therefore every
  // status-quo band, are unchanged by the policy layer.
  const prng = createRng((seed * 2654435761 + 0x51ed27) >>> 0);
  const role = st0.role;
  const list = ids || ctx.params.indicators[role === "mayor" ? "mayor" : "pm"].map((x) => x.id);
  const years = []; for (let y = st0.year + 1; y <= toYear; y++) years.push(y);
  const acc = {};
  for (let k = 0; k < n; k++) {
    const th = drawTheta(ctx.params, rng);
    const s = cloneState(st0);
    // a clean replay of the past with this θ would be ideal; we fork from the current state (branch semantics)
    if (levers) for (const [a, b] of Object.entries(levers)) setLever(s, a, b);
    if (external) setLever(s, "US", external);
    if (policies) for (const pid of policies) applyPolicy(ctx, s, pid);
    if (samplePolicies && s.policies) for (const a of s.policies) if (a.effect === "levers") a.draw = drawPolicy(ctx, ctx.polById[a.id], prng, { conditional, from: s.year + 1 });
    runTo(ctx, s, toYear, th, { log: false });
    for (const id of list) for (const g of geos) for (const y of years) {
      const v = role === "mayor" ? mayorIndicator(ctx, s, id, y).delta : indicator(ctx, s, id, g, y).delta;
      ((acc[id] ||= {})[g] ||= {})[y] ||= [];
      acc[id][g][y].push(v);
    }
  }
  const bands = {};
  for (const id of list) for (const g of geos) bands[id] = { ...(bands[id] || {}), [g]: years.map((y) => { const a = acc[id][g][y]; return { y, p10: pct(a, 0.1), p50: pct(a, 0.5), p90: pct(a, 0.9) }; }) };
  return { years, n, seed, bands };
}

/** Full-path bands: replay the run's lever history from its start under N θ draws (10/50/90 per year). */
export function pathBands(ctx, st, { n = 200, seed = 7, ids = null, geos = ["01"], toYear = null } = {}) {
  const rng = createRng(seed), role = st.role, Y = toYear ?? st.year;
  const list = ids || ctx.params.indicators[role === "mayor" ? "mayor" : "pm"].map((x) => x.id);
  const years = []; for (let y = st.start; y <= Y; y++) years.push(y);
  const acc = {};
  for (let k = 0; k < n; k++) {
    const th = drawTheta(ctx.params, rng);
    const s = freshLike(ctx, st);
    replay(ctx, s, st, Y, th, { log: false });
    for (const id of list) for (const g of geos) for (const y of years) {
      const v = role === "mayor" ? mayorIndicator(ctx, s, id, y).delta : indicator(ctx, s, id, g, y).delta;
      (((acc[id] ||= {})[g] ||= {})[y] ||= []).push(v);
    }
  }
  const bands = {};
  for (const id of list) { bands[id] = {}; for (const g of geos) bands[id][g] = Object.fromEntries(years.map((y) => { const a = acc[id][g][y]; return [y, { p10: pct(a, 0.1), p50: pct(a, 0.5), p90: pct(a, 0.9) }]; })); }
  return { n, seed, years, bands };
}
export function freshLike(ctx, st) {
  const s = initState(ctx, { role: st.role, muni: st.muni, seed: st.seed, start: st.start, healthSupply: st.healthSupply });
  if (st.policies?.length) s.policies = JSON.parse(JSON.stringify(st.policies));
  return s;
}

/** Branch preview (SimGrammar branch-preview-forecasts): 5-yr fan, current levers vs proposed. */
export function branchPreview(ctx, st, proposed, { n = 64, years = 5, ids = null, seed = 11, policies = null } = {}) {
  const toYear = Math.min(st.year + years, ctx.B.years[ctx.B.years.length - 1]);
  const t0 = typeof performance !== "undefined" ? performance.now() : Date.now();
  const cur = monteCarlo(ctx, st, { n, toYear, ids, seed });
  const ext = proposed.US; const lev = { ...proposed }; delete lev.US;
  const prop = monteCarlo(ctx, st, { n, toYear, ids, seed, levers: lev, external: ext, policies: policies?.length ? policies : null });
  const ms = (typeof performance !== "undefined" ? performance.now() : Date.now()) - t0;
  return { current: cur, proposed: prop, toYear, ms };
}

/** Sensitivity tornado: swing of an indicator's Δ when each non-fixed θ goes lo→hi (others central). */
export function tornado(ctx, st0, id, geo, year, { top = 3 } = {}) {
  // Defaults (P0 #4): Canada, and the state's current year (or the last simulated year when the run has not started).
  geo = geo ?? (st0.role === "mayor" ? st0.muni : "01");
  if (year == null) year = st0.year >= st0.start ? st0.year : (st0.role === "mayor" ? 2035 : ctx.B.years[ctx.B.years.length - 1]);
  const rows = [];
  for (const p of ctx.P) {
    if (p.range[1] - p.range[0] < EPS) continue;
    const val = (v) => {
      const s = freshLike(ctx, st0);
      const th = { ...ctx.theta0, [p.id]: v };
      replay(ctx, s, st0, year, th, { log: false });
      return s.role === "mayor" ? mayorIndicator(ctx, s, id, year).delta : indicator(ctx, s, id, geo, year).delta;
    };
    const a = val(p.range[0]), b = val(p.range[1]);
    if (Math.abs(b - a) > 1e-9) rows.push({ id: p.id, status: p.status, lo: a, hi: b, swing: Math.abs(b - a) });
  }
  return rows.sort((x, y) => y.swing - x.swing).slice(0, top);
}
/** Re-run the lever history of `src` into fresh state `s` up to `year` with θ (event-sourced replay). */
export function replay(ctx, s, src, year, th = ctx.theta0, { log = true } = {}) {
  const byYear = {};
  for (const e of src.leverLog) (byYear[e.t] ||= []).push(e);
  s.levers = { ...(src.leverLog.length ? Object.fromEntries(Object.entries(src.levers).map(([k]) => [k, firstValue(src, k)])) : src.levers) };
  s.leverLog = [];
  while (s.year < year) {
    for (const e of byYear[s.year + 1] || []) setLever(s, e.var, e.to);
    stepYear(ctx, s, th, { log });
  }
  return s;
}
function firstValue(src, k) { const e = src.leverLog.find((x) => x.var === k); return e ? e.from : src.levers[k]; }

/** Stable state hash (determinism tests / saves). */
export function hashState(st) {
  const s = JSON.stringify({ y: st.year, res: st.res, log: st.log });
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
  return (h >>> 0).toString(16);
}

// ---------------------------------------------------------------- Why? (causal-why-query over the log)
function fmtV(v, k) {
  const a = Math.abs(v);
  if (["price", "rent", "gdp_ext", "gdp_counter", "gdp_fis", "gdp_pop", "health"].includes(k)) return `${v >= 0 ? "+" : "−"}${a.toFixed(2)}%`;
  if (["npr_share", "deficit", "debt", "unemp", "mtg_rate", "dsr", "r_hh", "r_pol"].includes(k)) return `${v >= 0 ? "+" : "−"}${a.toFixed(2)} pp`;
  if (["prov_rev", "int_gov"].includes(k)) return `${v >= 0 ? "+" : "−"}$${a.toFixed(2)}B`;
  if (["gdp_oil", "starts_rate", "price_rate"].includes(k)) return `${v >= 0 ? "+" : "−"}${a.toFixed(2)}%`;
  if (["rev", "exp_pop", "exp_def", "exp_cht", "exp_bch", "exp_gst", "exp_ei", "exp_cons", "interest", "gdp"].includes(k)) return `${v >= 0 ? "+" : "−"}$${a.toFixed(2)}B`;
  if (k === "gdp_pc") return `${v >= 0 ? "+" : "−"}$${Math.round(a).toLocaleString("en-CA")}`;
  return `${v >= 0 ? "+" : "−"}${Math.round(a).toLocaleString("en-CA")}`;
}
/** Returns [{text, ids:[eventId...], depth}]; every sentence cites ≥1 event id. */
export function why(ctx, st, id, geo, year, { maxDepth = 3, maxLines = 14 } = {}) {
  const byId = new Map(st.log.map((e) => [e.id, e]));
  const names = { "01": "Canada", ...ctx.B.abbr };
  const target = [...st.log].reverse().find((e) => e.var === id && e.geo === geo && e.t === year && e.kind !== "lever");
  if (!target) return [{ text: `${ctx.labels[id] || id} in ${names[geo] || geo}, ${year}: no difference from the baseline was computed (all inputs at current policy), so the value equals the official baseline.`, ids: [], depth: 0 }];
  const lines = [], seen = new Set();
  const coefTxt = (c) => c.map((cid) => { const p = ctx.P.find((x) => x.id === cid); return p ? `${p.label || cid} = ${p.value} (${p.status.toLowerCase()})` : cid; }).join(", ");
  const walk = (e, d) => {
    if (!e || seen.has(e.id) || lines.length >= maxLines) return;
    seen.add(e.id);
    let text;
    if (e.kind === "policy") text = `${d === 0 ? "" : "← "}Policy ${e.titles.map((x) => `“${x}”`).join(", ")} moved ${ctx.labels[e.var] || e.var} to ${fmtLever(e.to)} in ${e.t} (your setting: ${fmtLever(e.from)}).`;
    else if (e.kind === "lever" && isWorld(ctx, e.var)) text = `World condition (not a lever — ${worldLevers(ctx.params).find((w) => w.id === e.var).controller} sets it): scenario ${ctx.labels[e.var] || e.var} = ${fmtLever(e.to)} from ${e.t} (status quo ${fmtLever(e.from)}).`;
    else if (e.kind === "lever") text = `You set ${ctx.labels[e.var] || e.var} to ${fmtLever(e.to)} for ${e.t} onward (was ${fmtLever(e.from)}).`;
    else text = `${d === 0 ? "" : "← "}${ctx.labels[e.var] || e.var}${e.geo !== "01" ? ` in ${names[e.geo] || e.geo}` : ""}, ${e.t}: ${fmtV(e.v, e.var)} vs baseline${e.coef?.length ? ` · via ${coefTxt(e.coef)}` : ""}.`;
    lines.push({ text, ids: [e.id], depth: d, coef: e.coef || [] });
    if (d >= maxDepth) return;
    const kids = (e.causes || []).map((c) => byId.get(c)).filter(Boolean).sort((a, b) => Math.abs(b.v ?? 1) - Math.abs(a.v ?? 1)).slice(0, 4);
    for (const k of kids) walk(k, d + 1);
  };
  walk(target, 0);
  return lines;
}
/** Plain-language answer for "Why?": a one-sentence headline, up to 3 causes (counterfactual: re-run without each lever
 *  change) and the coefficients the answer leans on, all with human labels. The full event trace stays in why(). */
export function explain(ctx, st, id, geo, year) {
  const P = ctx.P;
  const coef = (cid) => P.find((x) => x.id === cid);
  const coefName = (cid) => { const p = coef(cid); return p ? `${p.label} (${p.status === "SOURCED" ? "sourced" : "assumed"})` : cid; };
  const names = { "01": "Canada", ...ctx.B.abbr };
  const mayor = st.role === "mayor";
  const delta = (s) => (mayor ? mayorIndicator(ctx, s, id, year) : indicator(ctx, s, id, geo, year)).delta;
  const ind = ctx.params.indicators[mayor ? "mayor" : "pm"].find((i) => i.id === id) || { label: ctx.labels[id] || id, fmt: "int" };
  const cur = mayor ? mayorIndicator(ctx, st, id, year) : indicator(ctx, st, id, geo, year);
  const place = mayor ? st.mayor.name : names[geo] || geo;
  const lab = ind.label.charAt(0).toLowerCase() + ind.label.slice(1);
  const levs = [...(mayor ? ctx.params.levers.mayor : ctx.pmLevers), ...(mayor ? [] : [ctx.params.levers.external, ...worldLevers(ctx.params)])];
  const changed = [...new Set(st.leverLog.filter((e) => e.t <= year).map((e) => e.var))];
  const causes = [];
  for (const k of changed) {
    const first = st.leverLog.find((e) => e.var === k).from;
    if (st.levers[k] === first && !st.leverLog.some((e) => e.var === k && e.t <= year && e.to !== first)) continue;
    const src = { ...st, leverLog: st.leverLog.filter((e) => e.var !== k), levers: { ...st.levers, [k]: first } };
    const s = freshLike(ctx, st); replay(ctx, s, src, year, ctx.theta0, { log: false });
    const contrib = cur.delta - delta(s);
    const L = levs.find((l) => l.id === k) || { label: ctx.labels[k] || k };
    const last = [...st.leverLog].reverse().find((e) => e.var === k && e.t <= year);
    causes.push({ lever: k, label: L.label, world: !!L.world, from: first, to: last ? last.to : st.levers[k], unit: L.unit || "", options: L.options, contrib });
  }
  for (const a of (st.policies || []).filter((x) => x.effect === "levers")) {
    const src = { ...st, policies: st.policies.filter((x) => x.id !== a.id) };
    const s = freshLike(ctx, src); replay(ctx, s, src, year, ctx.theta0, { log: false });
    const pol = ctx.polById[a.id];
    causes.push({ lever: a.id, label: pol?.title || a.id, policy: true, stage: pol?.stage, contrib: cur.delta - delta(s) });
  }
  causes.sort((a, b) => Math.abs(b.contrib) - Math.abs(a.contrib));
  const total = cur.delta;
  const optTxt = (c, v) => (c.options ? (c.options.find((o) => String(o[0]) === String(v)) || [0, v])[1] : fmtLever(v) + (c.unit && !c.unit.startsWith("×") ? (c.unit.startsWith("%") ? "%" : c.unit.startsWith("$") ? "" : "") : ""));
  const valTxt = (c, v) => { if (c.options) return `“${optTxt(c, v)}”`; const n = Number(v);
    if (c.unit === "persons/yr") return `${n >= 1000 ? Math.round(n / 1000) + "K" : n}/yr`;
    if (c.unit === "$B/yr") return `$${n.toFixed(2)}B/yr`; if (c.unit === "$M/yr") return `$${n}M/yr`;
    if (c.unit === "% policy rate") return `${n.toFixed(2)}%`; if (c.unit === "US$/bbl vs plan") return `${n >= 0 ? "+" : "−"}US$${Math.abs(n)}/bbl vs plan`;
    if (c.unit === "%/yr") return `${n}%/yr`; if (c.unit === "× current") return `${n}× today's rate`; if (c.unit === "% vs trend") return `+${n}% vs trend`; return String(v); };
  const verb = (c) => c.world ? `the world condition “${c.label.replace(/ \(world condition\)$/, "")}” was set to ${valTxt(c, c.to)} (not a lever)` : c.policy ? `the policy “${c.label}” was applied` : (c.options ? `${c.label} was set to ${valTxt(c, c.to)}` : `${c.label} ${Number(c.to) > Number(c.from) ? "were raised" : "were lowered"} to ${valTxt(c, c.to)}`.replace(/^(.*?) were (raised|lowered)/, (m, a, b) => `${a} ${/s$/.test(a.trim()) ? "were" : "was"} ${b}`));
  const fmtI = (v) => { const a = Math.abs(v), f = ind.fmt;
    if (f === "pct") return `${a.toFixed(2)} percentage points`; if (f === "pctd") return `${a.toFixed(1)}%`;
    if (f === "bn") return `$${a.toFixed(1)}B`; if (ind.unit === "$M") return `$${a.toFixed(1)}M`; if (f === "f1") return a.toFixed(1);
    if (ind.unit && ind.unit.startsWith("$")) return `$${Math.round(a).toLocaleString("en-CA")}`;
    if (ind.unit === "$M") return `$${a.toFixed(1)}M`;
    return a >= 10000 ? `${Math.round(a / 1000).toLocaleString("en-CA")}K` : Math.round(a).toLocaleString("en-CA"); };
  if (Math.abs(total) < 1e-9) {
    return { headline: `${ind.label.replace(/ Δ$/, "")} in ${place} in ${year} equals the ${mayor ? "current-pace" : "official"} baseline: none of your changes so far affect it.`, causes: [], depends: [], total };
  }
  const dir = total > 0 ? "above" : "below";
  const iname = ind.label.replace(/ Δ$/, "");
  let head = `${iname} in ${place} is ${fmtI(total)} ${dir} ${mayor ? "the current-pace baseline" : "the official baseline"} in ${year}`;
  const top = causes.find((c) => Math.sign(c.contrib) === Math.sign(total));
  const mixed = causes.some((c) => Math.sign(c.contrib) !== Math.sign(total) && Math.abs(c.contrib) > 0.2 * Math.abs(total));
  // where it lands: top provinces for national PM indicators
  let where = "";
  if (!mayor && geo === "01" && st.res[year]) {
    const pk = { gap_pbo: "hh", gap_cmhc: "hh", price: "hh", rent: "hh", pop: "pop", starts: "starts", npr_share: "npr" }[id];
    if (pk) {
      const arr = PROVS.map((p) => [p, st.res[year].geo[p]?.[pk] || 0]).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
      const sum = arr.reduce((a, x) => a + x[1], 0);
      const two = arr.slice(0, 2), word = { hh: "households", pop: "residents", starts: "housing starts", npr: "temporary residents" }[pk];
      if (Math.abs(sum) > 0.5) where = `, which ${sum > 0 ? "adds" : "removes"} about ${Math.round(Math.abs(sum) / 1000).toLocaleString("en-CA") || "<1"}K ${word} nationally (${Math.round((Math.abs(two[0][1] + two[1][1]) / Math.abs(sum)) * 100)}% of them in ${names[two[0][0]]} and ${names[two[1][0]]})`;
    }
  }
  if (top) {
    const share = Math.abs(top.contrib) / Math.max(Math.abs(total), 1e-12);
    const v = verb(top);
    head += `, ${mixed ? "on balance, " : ""}${share > 0.6 && !mixed ? "mostly" : "partly"} because ${/^[A-Z][a-z]/.test(v) ? v[0].toLowerCase() + v.slice(1) : v}${where}.`;
  } else if (st.healthSupply) head += ", because the preset assumes more physicians (an illustrative assumption, not a lever).";
  else head += ".";
  const bullets = causes.slice(0, 3).map((c) => ({ text: c.policy ? `Policy “${c.label}” (stage: ${c.stage}, if enacted as planned): ${c.contrib >= 0 ? "+" : "−"}${fmtI(c.contrib)} on its own.` : `${verb(c).replace(/^./, (m) => m.toUpperCase())} (was ${valTxt(c, c.from)}): ${c.contrib >= 0 ? "+" : "−"}${fmtI(c.contrib)} on its own.`, lever: c.lever }));
  // Coefficients along the causal chain from the target event, ranked by how often they appear near the top
  const byId = new Map(st.log.map((e) => [e.id, e]));
  const target = [...st.log].reverse().find((e) => e.var === id && e.geo === geo && e.t === year && e.kind !== "lever");
  const seen = new Set(), cs = [];
  const walk = (e, d) => { if (!e || seen.has(e.id) || d > 4) return; seen.add(e.id); for (const c of e.coef || []) if (coef(c) && !cs.includes(c) && coef(c).range[1] > coef(c).range[0]) cs.push(c);
    for (const k of (e.causes || []).map((c) => byId.get(c)).filter(Boolean).sort((a, b) => Math.abs(b.v ?? 1) - Math.abs(a.v ?? 1)).slice(0, 2)) walk(k, d + 1); };
  walk(target, 0);
  if (bullets.length < 3 && cs.length) bullets.push({ text: `It works through ${cs.slice(0, 3).map(coefName).join(", ")}.`, coef: cs.slice(0, 3) });
  return { headline: head, causes: bullets, depends: cs.slice(0, 6).map((c) => ({ id: c, name: coefName(c), value: coef(c).value, unit: coef(c).unit, status: coef(c).status, url: coef(c).url })), total };
}
function fmtLever(v) { return typeof v === "number" ? (v >= 1000 ? v.toLocaleString("en-CA") : String(Math.round(v * 100) / 100)) : String(v); }

// ---------------------------------------------------------------- P1: policies as objects (web/data/sim/policies.json)
// A policy object (bill, regulation, budget, program, plan, agreement, by-law) moves levers or channels from its in-force
// year, scaled by lag_curve (years since in force → fraction) and delivery_rate; Monte Carlo samples passage (stage odds),
// delivery and reversal. Policy effects are an overlay computed each year: st.levers (the player's settings) is never
// overwritten, so replay/explain stay event-sourced. "backing" objects are already in the baseline → no-op.
const DONE_STAGES = ["assent", "in_force", "repealed"];
function triDraw(rng, v, r) {
  const [lo, hi] = r || [v, v], u = rng();
  if (hi - lo < EPS) return v;
  const c = Math.min(hi, Math.max(lo, v)), f = (c - lo) / (hi - lo);
  return u < f ? lo + Math.sqrt(u * (hi - lo) * (c - lo)) : hi - Math.sqrt((1 - u) * (hi - lo) * (hi - c));
}
const yr = (d) => (d ? +String(d).slice(0, 4) : null);
/** Year the policy would take effect if passed (dates.in_force, else the year after announcement/introduction). */
export function inForceYear(p) { const d = p.dates || {}; return yr(d.in_force) ?? ((yr(d.assent) ?? yr(d.introduced) ?? yr(d.announced) ?? 2026) + 1); }
export function lagFrac(curve, k) {
  if (k < 0) return 0;
  let f = 0; for (const [y, v] of Object.entries(curve || { 0: 1 }).sort((a, b) => +a[0] - +b[0])) if (k >= +y) f = v;
  return f;
}
/** Passage probability at the policy's current stage: {p, range, status, basis}. */
export function passProb(ctx, p) {
  const pp = p.passage_prob_by_stage || {}, BR = ctx.pol?.base_rates || {};
  if (pp.explicit && pp.explicit[p.stage] != null) { const v = pp.explicit[p.stage]; return { p: v, range: pp.range || [v, v], status: pp.status || "SOURCED", basis: pp.note || "explicit" }; }
  if (p.stage === "died") return { p: 0, range: [0, 0], status: "SOURCED", basis: "bill died on the Order Paper" };
  if (DONE_STAGES.includes(p.stage)) return { p: 1, range: [1, 1], status: "SOURCED", basis: `already at ${p.stage}` };
  if (pp.table === "federal_gov_bill") {
    const T = BR.federal_gov_bill?.[pp.government || BR.current_federal_government?.type || "majority"];
    const r = pp.modifier ? T?.milestones?.[pp.modifier] : T?.by_stage?.[p.stage === "announced" ? "introduced" : p.stage];
    if (r) return { p: r.p, range: r.range, status: "SOURCED", basis: `LEGISinfo ${pp.government || "majority"} government bills: ${r.assented}/${r.n} got Royal Assent${pp.modifier ? ` (${pp.modifier.replace(/_/g, " ")})` : ""}` };
  }
  const R = BR[pp.table];
  if (R) return { p: R.p, range: R.range, status: R.status, basis: R.note };
  warnOnce(`pass:${p.id}`, `policy ${p.id}: no passage odds for stage ${p.stage}; assuming 0.5 [0.2, 0.8]`);
  return { p: 0.5, range: [0.2, 0.8], status: "ASSUMED", basis: "no table" };
}
function coefItems(p) { const out = []; for (const it of p.levers_affected || []) for (const [k, v] of Object.entries(it)) if (v && typeof v === "object" && "range" in v && "value" in v) out.push([k, v]); return out; }
/** Deterministic "if enacted as planned" draw: passed, central delivery, no reversal. */
export function centralDraw(ctx, p) { return { passed: true, delivery: p.delivery_rate.value, inForce: inForceYear(p), reversedYear: null, coefs: Object.fromEntries(coefItems(p).map(([k, v]) => [k, v.value])) }; }
/** One Monte-Carlo draw of a policy's fate. conditional=true → passage forced (an "if enacted" band). */
export function drawPolicy(ctx, p, rng, { conditional = false, from = 2026, last = 2040 } = {}) {
  const pp = passProb(ctx, p);
  const pr = triDraw(rng, pp.p, pp.range), u = rng();
  const passed = conditional || u < pr;
  const delivery = triDraw(rng, p.delivery_rate.value, p.delivery_rate.range);
  const hz = triDraw(rng, p.reversal_risk.value, p.reversal_risk.range);
  let inForce = inForceYear(p);
  // federal bills not yet assented: assent can slip a year (LEGISinfo: majority-session share assented within 365 days of first reading)
  if ((p.passage_prob_by_stage?.table === "federal_gov_bill") && !DONE_STAGES.includes(p.stage)) {
    const L = ctx.pol?.base_rates?.assent_lag_days || {}, maj = ["41-2", "42-1"].map((s) => L[s]?.share_within_365).filter((x) => x != null);
    const within = maj.length ? maj.reduce((a, b) => a + b, 0) / maj.length : 1;
    if (rng() > within) inForce += 1;
  }
  let reversedYear = null;
  for (let y = inForce + 1; y <= last; y++) if (rng() < hz) { reversedYear = y; break; }
  const coefs = Object.fromEntries(coefItems(p).map(([k, v]) => [k, triDraw(rng, v.value, v.range)]));
  return { passed, delivery, inForce, reversedYear, coefs, pass_p: pr };
}
/** Apply a policy object to a run (from its in-force year). Returns {ok, effect:"levers"|"none", reason} or {error, reason}. */
export function applyPolicy(ctx, st, id, draw = null) {
  const p = ctx.polById?.[id];
  if (!p) throw new Error(`applyPolicy: unknown policy "${id}"${ctx.pol ? "" : " (createContext was not given {policies})"}`);
  if (p.role && p.role !== st.role) return { error: "wrong_role", reason: `${p.title} is a ${p.role === "pm" ? "federal/provincial" : "municipal"} object; this run is ${st.role}` };
  if (st.role === "mayor" && p.muni && p.muni !== st.muni) return { error: "wrong_place", reason: `${p.title} applies to CSD ${p.muni}, not ${st.muni}` };
  st.policies = (st.policies || []).filter((a) => a.id !== id);
  const none = (reason, extra = {}) => { st.policies.push({ id, effect: "none", reason }); return { ok: true, effect: "none", reason, ...extra }; };
  if (p.kind === "backing") return none("already in the official baseline (status quo): no change vs baseline");
  if (p.kind === "event" || !(p.levers_affected || []).length) return none(p.magnitude?.text || "non-numeric: shown as an event");
  for (const it of p.levers_affected) {
    if (!it.lever) continue;
    const v = typeof it.value === "string" ? it.value : it.delta != null ? (st.levers[it.lever] ?? 0) + it.delta : it.value;
    const bad = checkLever(st, it.lever, v);
    if (bad) {
      if (bad.error === "unavailable") { warnOnce(`polunavail:${st.muni}:${id}`, `policy ${id}: ${bad.reason}`); return { ...none(`${bad.reason} — shown as an event, no numeric effect`), error: "unavailable" }; }
      throw new Error(`applyPolicy ${id}: ${bad.reason}`);
    }
  }
  st.policies.push({ id, effect: "levers", draw: draw || centralDraw(ctx, p) });
  return { ok: true, effect: "levers" };
}
export function removePolicy(st, id) { if (st.policies) st.policies = st.policies.filter((a) => a.id !== id); }
/** Effective levers/channels for year t from the applied policies (null if none move anything). */
function policyOverlay(ctx, st, t, log) {
  const act = (st.policies || []).filter((a) => a.effect === "levers");
  if (!act.length) return null;
  const L = { ...st.levers }, by = {}, out = { L, ev: {}, spend: 0, units: 0, defer: null, active: [], diff: {}, chanEv: [] };
  const chanIds = [];
  for (const a of act) {
    const p = ctx.polById[a.id], d = a.draw;
    if (!p || !d) continue;
    const on = d.passed && t >= d.inForce && (d.reversedYear == null || t < d.reversedYear);
    const f = on ? lagFrac(p.lag_curve, t - d.inForce) : 0;
    if (on) out.active.push(a.id);
    for (const it of p.levers_affected) {
      if (it.channel) {
        const inWin = !it.years || (t >= it.years[0] && t <= it.years[1]);
        if (it.channel === "prog_spend" && inWin) { const del = on ? it.value * d.delivery : 0; out.spend += it.in_baseline ? del - it.value : del; if (Math.abs(del - (it.in_baseline ? it.value : 0)) > EPS) chanIds.push(a.id); }
        else if (it.channel === "prog_units" && inWin && f > 0) { out.units += ((it.capital * 1e9) / (d.coefs.cost_per_unit || it.cost_per_unit?.value)) * d.delivery * f; chanIds.push(a.id); }
        else if (it.channel === "place_starts" && f > 0) { out.placeUnits = (out.placeUnits || 0) + it.units * d.delivery * f; (out.placeCoef ||= []).push(...(it.coef || [])); chanIds.push(a.id); }
        else if (it.channel === "dc_defer" && f > 0) { out.defer = { years: d.coefs.years ?? it.years?.value, fin: d.coefs.fin_rate ?? it.fin_rate?.value, since: d.inForce, f }; chanIds.push(a.id); }
        continue;
      }
      const k = it.lever, base = L[k];
      if (typeof it.value === "string") { if (f >= 0.5 && L[k] !== it.value) { L[k] = it.value; (by[k] ||= []).push(p.title); } continue; }
      const tgt = it.delta != null ? base + it.delta * d.delivery : it.delivery_on === "level" ? it.value * d.delivery : base + (it.value - base) * d.delivery;
      const v = base + (tgt - base) * f;
      if (Math.abs(v - base) > EPS) { L[k] = v; (by[k] ||= []).push(p.title); }
    }
  }
  st.polPrev ||= {}; st.polEv ||= {};
  for (const k of Object.keys(L)) {
    if (L[k] !== st.levers[k]) out.diff[k] = L[k];
    const prev = st.polPrev[k] ?? st.levers[k];
    if (L[k] !== prev) { const id = emit(st, { t, kind: "policy", var: k, from: st.levers[k], to: L[k], titles: by[k] || ["(policy ended)"], policies: act.map((a) => a.id) }, log); if (id) st.polEv[k] = id; }
    if (L[k] !== st.levers[k]) { st.polPrev[k] = L[k]; out.ev[k] = st.polEv[k] || null; } else { delete st.polPrev[k]; }
  }
  if (chanIds.length && log) { const titles = [...new Set(chanIds)].map((i) => ctx.polById[i].title); out.chanEv.push(emit(st, { t, kind: "policy", var: "policy_channels", from: null, to: null, titles, policies: [...new Set(chanIds)] }, log)); }
  return out;
}
/** Timeline markers for the ribbon: [{id, year, date, mark: introduced|assent|in_force|repealed|announced, title, stage}]. */
export function policyMarkers(ctx, { role = "pm", muni = null, ids = null } = {}) {
  const out = [];
  for (const p of ctx.pol?.policies || []) {
    if (ids && !ids.includes(p.id)) continue;
    if (p.role && p.role !== role) continue;
    if (role === "mayor" && p.muni && muni && p.muni !== muni) continue;
    for (const m of ["announced", "introduced", "assent", "in_force", "repealed"]) { const d = p.dates?.[m]; if (d) out.push({ id: p.id, mark: m, date: d, year: yr(d), title: p.title, stage: p.stage, kind: p.kind }); }
  }
  return out.sort((a, b) => String(a.date).localeCompare(String(b.date)));
}
/** Outcome of one policy from state st: passage odds, P(in force by year), central "if enacted" Δ, and MC bands
 *  (status quo vs unconditional vs if-enacted) for the requested indicators. */
export function policyOutcome(ctx, st, id, { n = 200, seed = 7, ids = null, geos = null, toYear = null } = {}) {
  const p = ctx.polById?.[id];
  if (!p) throw new Error(`policyOutcome: unknown policy "${id}"`);
  const mayor = st.role === "mayor";
  const Y = toYear ?? (mayor ? 2035 : 2031);
  const G = geos ?? [mayor ? st.muni : "01"];
  const pass = passProb(ctx, p);
  const probe = cloneState(st), res = applyPolicy(ctx, probe, id);
  const out = { id, title: p.title, stage: p.stage, kind: p.kind, instrument: p.instrument, pass, effect: res.effect, reason: res.reason || null, toYear: Y };
  const prng = createRng(seed + 99991), years = []; for (let y = st.year + 1; y <= Y; y++) years.push(y);
  const inF = Object.fromEntries(years.map((y) => [y, 0]));
  for (let k = 0; k < n; k++) { const d = drawPolicy(ctx, p, prng, { from: st.year + 1, last: Y }); for (const y of years) if (d.passed && y >= d.inForce && (d.reversedYear == null || y < d.reversedYear)) inF[y] += 1 / n; }
  out.p_in_force_by = inF;
  if (res.effect !== "levers") return out;
  const list = ids || ctx.params.indicators[mayor ? "mayor" : "pm"].map((x) => x.id);
  const val = (s, iid, g, y) => (mayor ? mayorIndicator(ctx, s, iid, y) : indicator(ctx, s, iid, g, y)).delta;
  const c = cloneState(probe); runTo(ctx, c, Y, ctx.theta0, { log: true });
  const b = cloneState(st); runTo(ctx, b, Y, ctx.theta0, { log: false });
  out.central = Object.fromEntries(list.map((iid) => [iid, Object.fromEntries(G.map((g) => [g, val(c, iid, g, Y) - val(b, iid, g, Y)]))]));
  out.state = c;
  out.status_quo = monteCarlo(ctx, st, { n, seed, toYear: Y, ids: list, geos: G });
  out.unconditional = monteCarlo(ctx, st, { n, seed, toYear: Y, ids: list, geos: G, policies: [id] });
  out.if_enacted = monteCarlo(ctx, st, { n, seed, toYear: Y, ids: list, geos: G, policies: [id], conditional: true });
  out.fixed = monteCarlo(ctx, st, { n, seed, toYear: Y, ids: list, geos: G, policies: [id], samplePolicies: false }); // θ only (no passage/delivery/reversal)
  return out;
}

// ---------------------------------------------------------------- downscaling (CMA / municipality by population share)
export function downscale(ctx, st, id, kind, key, t) {
  const B = ctx.B;
  const rec = kind === "cma" ? B.cmas[key] : B.municipalities[key];
  if (!rec || !rec.prov) return null;
  const p = rec.prov, i = ctx.yi(t);
  const pop = kind === "cma" ? rec.pop_2025 : rec.pop_2021;
  const share = pop / ctx.M1[p][0];
  const v = indicator(ctx, st, id, p, t);
  if (["price", "rent", "npr_share", "gdp", "health"].includes(id)) return { ...v, share, note: "same % as province (share downscaling)" };
  return { base: v.base * share, sim: v.sim * share, delta: v.delta * share, pct: v.pct, share, note: `province × ${(share * 100).toFixed(2)}% population share` };
}

// ---------------------------------------------------------------- Mayor (§H, §J2): one municipality, 2026→2035
export function mayorAvailability(ctx, muni) {
  const md = ctx.params.mayor_data, rec = ctx.B.municipalities[muni] || {};
  return { fiscal: md.fiscal.includes(muni), dc: md.dc.includes(rec.prov), mtsa: md.mtsa.includes(rec.prov) };
}
function mayorSetup(ctx, muni) {
  const B = ctx.B, rec = B.municipalities[muni];
  if (!rec) throw new Error(`unknown municipality ${muni}`);
  const p = rec.prov, pp = B.popest_pr[p];
  const gProv = Math.pow(pp["2021"] / pp["2016"], 1 / 5), gMun = rec.pop_2016 ? Math.pow(rec.pop_2021 / rec.pop_2016, 1 / 5) : gProv;
  const rel = gMun / gProv; // relative growth persistence (ASSUMED)
  const pop25 = rec.pop_2025 || rec.pop_2021 * Math.pow(gMun, 4);
  const pop25Src = rec.pop_2025 ? "StatCan July 1 estimate (17-10-0155)" : "2016–21 Census trend (ASSUMED)";
  const O = B.oakville;
  const cma = rec.cma && B.cmas[rec.cma];
  let starts0, startsSrc, done = null;
  if (muni === O.id && O.starts) {
    if (O.starts_baseline) { starts0 = O.starts_baseline; startsSrc = `Oakville 2025 starts (${O.starts_baseline_src || O.starts_src})`; }
    else { starts0 = ["2021", "2022", "2023", "2024", "2025"].reduce((a, y) => a + O.starts[y], 0) / 5; startsSrc = `Oakville's own 2021–25 starts average (${O.starts_src})`; }
    done = ["2023", "2024", "2025"].reduce((a, y) => a + O.starts[y], 0);
  } else if (cma && cma.starts) {
    const sh = pop25 / cma.pop_2025;
    const avg = ["2021", "2022", "2023", "2024", "2025"].map((y) => cma.starts[y] || 0).reduce((a, b) => a + b, 0) / 5;
    starts0 = avg * sh; startsSrc = `CMA ${cma.name} starts 2021–25 avg × ${(sh * 100).toFixed(1)}% population share (34-10-0126; CSD starts not ingested)`;
  } else {
    starts0 = Math.max(0, pop25 * (gMun - 1)) * 0.39 / 0.97; startsSrc = "household growth implied by 2016–21 Census growth (no CMHC starts for this place)";
  }
  const done23_25 = done ?? starts0 * 3; // starts 2023–25: sourced for Oakville, trend × 3 elsewhere (ASSUMED)
  const cur = Object.fromEntries(ctx.params.levers.mayor.map((l) => [l.id, l.current]));
  return { muni, name: rec.name, prov: p, rel, gMun, pop25, pop25Src, starts0, startsSrc, done23_25, cur, avail: mayorAvailability(ctx, muni) };
}
function mayorBase(ctx, M, t) {
  const B = ctx.B, p = M.prov, i = ctx.yi(t);
  const pr = ctx.M1[p][i] / ctx.M1[p][0];
  const pop = M.pop25 * Math.pow(pr, M.rel);
  return { pop, hh: pop * 0.39, starts: M.starts0, pledge: M.done23_25 + M.starts0 * (t - 2025) };
}
function stepMayor(ctx, st, th, { log = true } = {}) {
  const t = st.year + 1;
  if (t > 2035) return st;
  const M = st.mayor, A = M.avail;
  const C = st.carry || { pledge: 0, pop: 0, dc: 0, backlog: 0, tax: 0, lastEv: {} };
  const E = (o) => emit(st, { t, geo: M.muni, ...o }, log);
  const PO = policyOverlay(ctx, st, t, log), L = PO ? PO.L : st.levers;
  const lv = (k) => { const e = st.leverLog.filter((x) => x.var === k); return [...(e.length ? [e[e.length - 1].id] : []), ...(PO?.ev[k] ? [PO.ev[k]] : [])]; };
  const DF = A.dc ? PO?.defer : null; // P1 (T8, Ontario Bill 17): DCs paid at occupancy — a timing change, not a rate cut
  const b = mayorBase(ctx, M, t);
  const K = M.cur || { M2: 3, M5: 120, M6: 2 };
  const dcMult = A.dc ? L.M1 : 1, taxCh = A.fiscal ? L.M2 - K.M2 : 0, cip = A.fiscal ? L.M6 - K.M6 : 0, cap = A.fiscal ? L.M5 - K.M5 : 0;
  // M1 acts on the builder's cost: the all-tier statutory DC per start (m_dc_statutory_per_start). eps_dc = starts response
  // per 10% cut in that cost. The reserve inflow below uses the realised Town collections per start (m_dc_per_unit) × M1.
  const dcStat = th.m_dc_statutory_per_start ?? th.m_dc_per_unit;
  const dDcCost = (dcMult - 1) * dcStat; // $/start change in what a builder pays
  // Deferral: the builder carries the charge `years` less → saving fin_rate × years of it, a cost cut through eps_dc
  const deferSave = DF ? DF.fin * DF.years * DF.f : 0;
  let mult = 1 + th.eps_dc * (-dDcCost / dcStat + deferSave) * 10 + th.m_approval_elast * (L.M3 / 100) + (A.mtsa && L.M4 === "on" ? th.m_mtsa : 0) + th.m_tax_elast * taxCh;
  mult = Math.min(th.m_cap, Math.max(0.5, mult));
  const cipUnits = (cip * 1e6) / th.m_cip_per_unit;
  const placeUnits = PO?.placeUnits || 0; // Mayor placed by-laws: homes enter starts directly (own m_place_* coefs, not via M3)
  const dStarts = b.starts * (mult - 1) + cipUnits + placeUnits;
  // cite only the coefficients of levers actually moved (why() for Mayor names the numbers it used)
  const stCoef = [...(dcMult !== 1 || deferSave ? ["eps_dc", "m_dc_statutory_per_start"] : []), ...(deferSave ? ["dc_defer"] : []), ...(L.M3 ? ["m_approval_elast"] : []), ...(A.mtsa && L.M4 === "on" ? ["m_mtsa"] : []),
    ...(taxCh ? ["m_tax_elast"] : []), ...(cip ? ["m_cip_per_unit"] : []), ...(placeUnits ? [...new Set(PO.placeCoef || [])] : []), ...(mult >= th.m_cap - 1e-12 ? ["m_cap"] : [])];
  const evSt = Math.abs(dStarts) > 1e-6 ? E({ var: "m_starts", v: dStarts, causes: [...lv("M1"), ...lv("M3"), ...lv("M4"), ...lv("M2"), ...lv("M6"), ...(PO?.chanEv || [])].filter(Boolean), coef: stCoef }) : null;
  const pledge = C.pledge + dStarts * 0.9 + (C.lastStarts || 0) * 0.1; // ~1-yr completion lag (ASSUMED)
  const evPl = Math.abs(pledge) > 1e-6 ? E({ var: "m_pledge", v: pledge, causes: [evSt, C.lastEv.pledge].filter(Boolean), coef: stCoef }) : null;
  const dPop = C.pop + (dStarts * 0.97) / 0.39;
  const evPop = Math.abs(dPop) > 1e-6 ? E({ var: "m_pop", v: dPop, causes: [evSt, C.lastEv.pop].filter(Boolean), coef: ["headship_perm"] }) : null;
  const evHH = Math.abs(dPop) > 1e-6 ? E({ var: "m_hh", v: dPop * 0.39, causes: [evPop].filter(Boolean), coef: ["headship_perm"] }) : null;
  // ledger (Δ vs baseline trend, $M)
  const baseDcIn = (b.starts * th.m_dc_per_unit) / 1e6;
  let dDcIn = A.dc ? ((b.starts + dStarts) * th.m_dc_per_unit * dcMult) / 1e6 - baseDcIn : 0;
  // Deferral cash flow: for the first `years` after it starts, this year's charges arrive later (reserve stays lower by
  // ≈ years × annual inflow while the rule lasts); partial years pro rata.
  if (DF) dDcIn -= (((b.starts + dStarts) * th.m_dc_per_unit * dcMult) / 1e6) * Math.min(1, Math.max(0, DF.years - (t - DF.since)));
  const dc = C.dc + dDcIn - (A.fiscal ? cap * (th.m_dc_cap_share ?? 0.4) : 0);
  const evDc = A.dc && Math.abs(dc) > 1e-9 ? E({ var: "m_dc", v: dc, causes: [evSt, ...lv("M1"), ...lv("M5"), ...(DF ? PO.chanEv : []), C.lastEv.dc].filter(Boolean), coef: ["m_dc_per_unit", "m_dc_cap_share", ...(DF ? ["dc_defer"] : [])] }) : null;
  const backlog = C.backlog + (dStarts * th.m_infra_per_unit) / 1e6 - cap;
  const evBl = A.fiscal && Math.abs(backlog) > 1e-9 ? E({ var: "m_backlog", v: backlog, causes: [evSt, ...lv("M5"), C.lastEv.backlog].filter(Boolean), coef: ["m_infra_per_unit"] }) : null;
  const gT = 1 + K.M2 / 100;
  const taxBase = th.m_tax_bill * Math.pow(gT, t - 2025);
  const taxSim = (C.taxLevel || th.m_tax_bill * Math.pow(gT, t - 2026)) * (1 + (A.fiscal ? L.M2 : K.M2) / 100);
  // Fiscal loop (P0 4b/T7): carrying the extra backlog costs m_backlog_carry/yr; m_backlog_tax_share of that is raised on
  // the levy (a surcharge on this year's bill, re-computed each year, not compounded); the rest is debt-financed.
  const levy25 = ctx.B.oakville?.id === M.muni ? ctx.B.oakville.levy_2025 : null;
  if (A.fiscal && !levy25) warnOnce(`levy:${M.muni}`, `no tax levy for ${M.name}: backlog→tax loop off`);
  const levyT = levy25 ? levy25 * Math.pow(gT, t - 2025) : null;
  const carryM = A.fiscal ? backlog * (th.m_backlog_carry ?? 0) : 0; // $M/yr
  const levyNeed = carryM * (th.m_backlog_tax_share ?? 0);
  const surcharge = levyT ? (taxSim * levyNeed) / levyT : 0; // $ per household bill
  const mDebt = A.fiscal ? backlog * (1 - (th.m_backlog_tax_share ?? 0)) : 0;
  const evLevy = Math.abs(levyNeed) > 1e-9 ? E({ var: "m_levy", v: levyNeed, causes: [evBl].filter(Boolean), coef: ["m_backlog_carry", "m_backlog_tax_share"] }) : null;
  const evDebt = Math.abs(mDebt) > 1e-9 ? E({ var: "m_debt", v: mDebt, causes: [evBl].filter(Boolean), coef: ["m_backlog_tax_share"] }) : null;
  const dTax = taxSim + surcharge - taxBase;
  const evTax = A.fiscal && Math.abs(dTax) > 1e-6 ? E({ var: "m_tax", v: dTax, causes: [...lv("M2"), evLevy].filter(Boolean), coef: ["m_tax_bill", ...(evLevy ? ["m_backlog_carry", "m_backlog_tax_share"] : [])] }) : null;
  st.res[t] = { m: { m_starts: dStarts, m_pledge: pledge, m_pop: dPop, m_hh: dPop * 0.39, m_dc: A.dc ? dc : 0, m_backlog: A.fiscal ? backlog : 0, m_tax: A.fiscal ? dTax : 0, m_debt: mDebt, m_levy: levyNeed },
    ev: { m_starts: evSt, m_pledge: evPl, m_pop: evPop, m_hh: evHH, m_dc: evDc, m_backlog: evBl, m_tax: evTax, m_debt: evDebt, m_levy: evLevy },
    ...(PO ? { pol: { active: PO.active, levers: PO.diff } } : {}) };
  st.carry = { pledge, pop: dPop, dc, backlog, taxLevel: taxSim, lastStarts: dStarts, lastEv: { pledge: evPl, pop: evPop, dc: evDc, backlog: evBl } };
  st.year = t;
  return st;
}
export function mayorBaseValue(ctx, M, id, t, th = ctx.theta0) {
  const b = mayorBase(ctx, M, t);
  switch (id) {
    case "m_pledge": return b.pledge;
    case "m_starts": return b.starts;
    case "m_pop": return b.pop;
    case "m_hh": return b.hh;
    case "m_tax": return th.m_tax_bill * Math.pow(1 + (M.cur?.M2 ?? 3) / 100, t - 2025);
    case "m_dc": return th.m_dc_reserve0;
    case "m_backlog": return th.m_backlog0;
    default: return null;
  }
}
export function mayorIndicator(ctx, st, id, t) {
  const base = mayorBaseValue(ctx, st.mayor, id, t);
  const d = st.res[t]?.m?.[id] ?? 0;
  return { base, sim: base == null ? null : base + d, delta: d, pct: base ? (d / Math.abs(base)) * 100 : null };
}

// ---------------------------------------------------------------- backtest (§F): actual levers 2016→2025 vs actuals
export function backtest(ctx, BT, th = ctx.theta0) {
  const out = {};
  const ape = (m, a) => Math.abs(m - a) / Math.abs(a) * 100;
  // Population, sourced flows (17-10-0008, July→June): P_{t+1} = P_t + births − deaths + immigrants − net emigration
  //   + net NPR + net interprovincial. Immigration flows are the "levers"; births, deaths and interprovincial moves are the
  //   baseline flows StatCan's projections already contain. Variant "rates": births/deaths/interprovincial as 2011–15
  //   average rates of the population (pre-sample, out-of-sample test); immigration flows actual.
  const CA = BT.components_annual;
  const f = (g, k, y) => (CA?.[g]?.[k]?.[String(y)] ?? 0);
  const preRate = (g, k) => { let a = 0; for (let y = 2011; y <= 2015; y++) a += f(g, k, y) / BT.pop_long[g][String(y)]; return a / 5; };
  const popRun = (mode) => {
    const res = {};
    for (const g of ["01", ...PROVS]) {
      let P = BT.pop[g]["2016"]; const errs = [], rows = [];
      const r = { b: preRate(g, "Births"), d: preRate(g, "Deaths"), m: preRate(g, "Net interprovincial migration") };
      for (let y = 2016; y < 2025; y++) {
        const intl = f(g, "Immigrants", y) - f(g, "Net emigration", y) + f(g, "Net non-permanent residents", y);
        const nat = mode === "flows" ? f(g, "Births", y) - f(g, "Deaths", y) + f(g, "Net interprovincial migration", y) : P * (r.b - r.d + (g === "01" ? 0 : r.m));
        P = P + intl + nat;
        const a = BT.pop[g][String(y + 1)];
        errs.push(ape(P, a)); rows.push({ y: y + 1, model: Math.round(P), actual: a });
      }
      res[g] = { mape: errs.reduce((a, b) => a + b, 0) / errs.length, rows };
    }
    return res;
  };
  out.pop = popRun("flows");
  out.pop_rates = popRun("rates");
  // Real GDP level 2016→2025 (36-10-0222, chained 2017 $): ΔlnY = per-capita trend (2007–15 average, pre-sample)
  //   + gdp_pop_elast · ΔlnPop (actual). 2020–21 (pandemic) shown but also excluded in a second MAPE.
  { const G = BT.gdp_hist?.real_2017;
    if (G) {
      out.gdp = {};
      for (const g of ["01", ...PROVS]) {
        const R = (y) => G[g][String(y)], Pl = (y) => BT.pop_long[g][String(y)];
        let tr = 0; for (let y = 2008; y <= 2015; y++) tr += Math.log(R(y) / Pl(y)) - Math.log(R(y - 1) / Pl(y - 1)); tr /= 8;
        let Y = R(2016); const rows = [], errs = [], errsX = [];
        for (let y = 2017; y <= 2025; y++) {
          Y = Y * Math.exp(tr + th.gdp_pop_elast * Math.log(Pl(y) / Pl(y - 1)));
          const e = ape(Y, R(y)); errs.push(e); if (y !== 2020 && y !== 2021) errsX.push(e);
          rows.push({ y, model: Y, actual: R(y) });
        }
        out.gdp[g] = { trend_pc: tr, mape: errs.reduce((a, b) => a + b, 0) / errs.length, mape_ex: errsX.reduce((a, b) => a + b, 0) / errsX.length, rows };
      }
    }
  }
  // Federal fiscal (GFS 10-10-0015, FY starting in year y ≈ calendar-year nominal GDP y). One-step-ahead from the
  //   previous actual: revenue R_y = R_{y−1}·(N_y/N_{y−1})^beta_rev; expense E_y = E_{y−1}·(Pop_y/Pop_{y−1})^exp_pop·(1+π_y)
  //   with π = actual GDP deflator growth. Balance % GDP error in pp, excluding FY2020-21.
  { const F = BT.fiscal_hist, N = BT.gdp_hist?.nominal?.["01"], R2 = BT.gdp_hist?.real_2017?.["01"];
    if (F && N) {
      const rows = [], errs = [], revErr = [];
      for (let y = 2016; y <= 2025; y++) {
        const k = String(y), k0 = String(y - 1);
        if (!F.revenue_1[k] || !F.revenue_1[k0] || !N[k] || !N[k0]) continue;
        const g = N[k] / N[k0];
        const rev = F.revenue_1[k0] * Math.pow(g, th.beta_rev);
        const pi = (N[k] / R2[k]) / (N[k0] / R2[k0]);
        const exp = F.expense_2[k0] * Math.pow(BT.pop_long["01"][k] / BT.pop_long["01"][k0], th.exp_pop) * pi;
        const bal = ((rev - exp) / N[k]) * 100, act = (F.net_operating_balance[k] / N[k]) * 100;
        rows.push({ y, rev_model: rev, rev_actual: F.revenue_1[k], bal_model: bal, bal_actual: act, rev_share: F.revenue_1[k] / N[k] });
        revErr.push(ape(rev, F.revenue_1[k]));
        if (y !== 2020) errs.push(Math.abs(bal - act));
      }
      out.fiscal = { rows, rev_mape: revErr.reduce((a, b) => a + b, 0) / revErr.length, bal_mae_pp: errs.reduce((a, b) => a + b, 0) / errs.length,
        bal_max_pp: Math.max(...errs), rev_share_mean: rows.reduce((a, r) => a + r.rev_share, 0) / rows.length };
    }
  }
  // ---- backtest fix contract (research/backtest_fix_contract.md §4) ----
  const mean = (a) => a.length ? a.reduce((s, v) => s + v, 0) / a.length : null;
  const rmse = (a) => a.length ? Math.sqrt(a.reduce((s, v) => s + v * v, 0) / a.length) : null;
  // E1–E3. Federal balance, Public Accounts basis (FRT 2025 / AFR 2025-26), one step ahead, conditional on actual
  //   nominal GDP, population, deflator and the effective interest rate. No new coefficient:
  //   revenue  R_y = R_{y−1}^clean·(N_y/N_{y−1})^beta_rev
  //   program  P_y = P_{y−1}^clean·(Pop_y/Pop_{y−1})^exp_pop·π_y   (clean = minus registered one-offs of y−1)
  //   PDC      PDC_y = r_y·IBD_{y−1}, r_y = PDC_y/IBD_{y−1} (sourced effective rate; identity in this test)
  //   forecast balance excludes year-y one-offs (not forecastable); actual compared raw and ex-one-offs.
  { const PA = BT.fiscal_pa?.years, N = BT.gdp_hist?.nominal?.["01"], R2 = BT.gdp_hist?.real_2017?.["01"];
    if (PA && N) {
      const OO = BT.oneoffs_fed || [];
      const oo = (y, side) => OO.filter((o) => o.fy === y && o.side === side).reduce((s, o) => s + (o.amount_bn ?? NaN) * 1e3, 0);
      const pdcRate = {}; for (const k of Object.keys(PA)) { const p = PA[String(+k - 1)]; if (p?.ibd) pdcRate[k] = PA[k].pdc / p.ibd; }
      const rows = [];
      for (let y = 2016; y <= 2025; y++) {
        const k = String(y), k0 = String(y - 1), a = PA[k], a0 = PA[k0];
        if (!a || !a0 || !N[k] || !N[k0]) continue;
        const nal0 = a0.nal, oo0 = oo(y - 1, "exp") - nal0;           // registered one-offs inside program expense (NAL is its own line)
        const rev = (a0.rev - oo(y - 1, "rev")) * Math.pow(N[k] / N[k0], th.beta_rev);
        const pi = (N[k] / R2[k]) / (N[k0] / R2[k0]);
        const prog = (a0.prog_ex_nal - oo0) * Math.pow(BT.pop_long["01"][k] / BT.pop_long["01"][k0], th.exp_pop) * pi;
        const r = pdcRate[k] ?? null, pdc = r != null ? r * a0.ibd : null, pdcAct = a.pdc;
        const bal = rev - prog - (pdc ?? pdcAct);                       // model forecast: excludes year-y one-offs (incl. NAL)
        const ooY = oo(y, "exp") - oo(y, "rev");
        const actRaw = a.bal, actEx = a.bal + ooY;
        const g = N[k] / 1e6 / 100;                                      // $M per 1% of GDP
        rows.push({ y, rev_model: rev, rev_actual: a.rev, prog_model: prog, prog_actual: a.prog_ex_nal, pdc_model: pdc, pdc_actual: pdcAct, r_eff: r,
          oneoffs: ooY, bal_model: bal / g, bal_actual_raw: actRaw / g, bal_actual_ex: actEx / g, err_ex: Math.abs(bal - actEx) / g, err_raw: Math.abs(bal - actRaw) / g });
      }
      const sel = (f) => rows.filter((x) => x.y !== 2020).map(f);
      const pdcIdent = rows.filter((x) => x.pdc_model != null).map((x) => Math.abs(x.pdc_model - x.pdc_actual) / x.pdc_actual * 100);
      out.fiscal_pa = { rows, mae_ex_pp: mean(sel((x) => x.err_ex)), mae_raw_pp: mean(sel((x) => x.err_raw)),
        max_ex_pp: Math.max(...sel((x) => x.err_ex)), rev_mape: mean(rows.map((x) => ape(x.rev_model, x.rev_actual))),
        pdc_identity_max_pct: pdcIdent.length ? Math.max(...pdcIdent) : null, years: rows.map((x) => x.y) };
      // E5. Finance's own forecasts (bench_fin, PA basis) scored against the same FRT/AFR actuals and GDP.
      const BF = BT.bench_fin?.years;
      if (BF) {
        const fy = rows.filter((x) => x.y !== 2020 && BF[String(x.y)]);
        const errFin = (h) => fy.filter((x) => BF[String(x.y)][h] != null).map((x) => ({ y: x.y, e: Math.abs(BF[String(x.y)][h] * 1e3 - PA[String(x.y)].bal) / (N[String(x.y)] / 1e8), raw: x.err_raw }));
        const cy = errFin("current_year"), o1 = errFin("one_year_ahead");
        out.fiscal_pa.bench = { years: fy.map((x) => x.y),
          fin_cy_mae_pp: mean(cy.map((x) => x.e)), fin_1y_mae_pp: mean(o1.map((x) => x.e)),
          model_raw_mae_pp_cy_years: mean(cy.map((x) => x.raw)), model_raw_mae_pp_1y_years: mean(o1.map((x) => x.raw)),
          model_ex_mae_pp_cy_years: mean(fy.filter((x) => BF[String(x.y)].current_year != null).map((x) => x.err_ex)),
          rows: fy.map((x) => ({ y: x.y, fin_cy: BF[String(x.y)].current_year, fin_1y: BF[String(x.y)].one_year_ahead, actual: PA[String(x.y)].bal / 1e3,
            fin_cy_err_pp: cy.find((c) => c.y === x.y)?.e ?? null, fin_1y_err_pp: o1.find((c) => c.y === x.y)?.e ?? null })) };
      }
      // E3. Revenue residual (reported, not fitted) against ΔBCPI and the CIT share (FRT Table 3).
      const RC = BT.rev_comp?.years, BC = BT.bcpi?.years;
      if (RC && BC) {
        const pts = rows.filter((x) => x.y !== 2020 && RC[String(x.y)] && BC[String(x.y)] && BC[String(x.y - 1)])
          .map((x) => ({ y: x.y, res: Math.log(x.rev_actual / x.rev_model) * 100, dbcpi: Math.log(BC[String(x.y)].total / BC[String(x.y - 1)].total) * 100,
            dcit: Math.log(RC[String(x.y)].cit / RC[String(x.y - 1)].cit) * 100 }));
        const corr = (a, b) => { const ma = mean(a), mb = mean(b); let sab = 0, sa = 0, sb = 0; a.forEach((v, i) => { sab += (v - ma) * (b[i] - mb); sa += (v - ma) ** 2; sb += (b[i] - mb) ** 2; }); return sab / Math.sqrt(sa * sb); };
        out.fiscal_pa.rev_residual = { rows: pts, corr_bcpi: corr(pts.map((p) => p.res), pts.map((p) => p.dbcpi)), corr_cit: corr(pts.map((p) => p.res), pts.map((p) => p.dcit)) };
      }
    }
  }
  // E4. Real GDP. (a) one-step growth with a rolling trailing 8-yr per-capita trend ending y−1 (no window choice);
  //   (b) hours × productivity: ΔlnY = ΔlnHours (actual, 36-10-0480) + trailing 8-yr labour-productivity trend;
  //   (c) ToT: residual vs ΔBCPI; (d) open-loop level window sensitivity (info only).
  { const G = BT.gdp_hist?.real_2017;
    if (G) {
      const R = (g, y) => G[g]?.[String(y)], Pl = (g, y) => BT.pop_long[g]?.[String(y)];
      const step = (g, y, elast) => { let tr = 0; for (let j = y - 8; j < y; j++) tr += Math.log(R(g, j) / Pl(g, j)) - Math.log(R(g, j - 1) / Pl(g, j - 1)); tr /= 8;
        return (tr + elast * Math.log(Pl(g, y) / Pl(g, y - 1))) * 100; };
      out.gdp_step = {};
      for (const g of ["01", ...PROVS]) {
        const rows = [];
        for (let y = 2017; y <= 2025; y++) { if (!R(g, y) || !R(g, y - 9)) continue; const a = Math.log(R(g, y) / R(g, y - 1)) * 100; rows.push({ y, model: step(g, y, th.gdp_pop_elast), actual: a }); }
        const ex = rows.filter((x) => x.y !== 2020 && x.y !== 2021);
        out.gdp_step[g] = { rows, rmse_ex: rmse(ex.map((x) => x.model - x.actual)), rmse_all: rmse(rows.map((x) => x.model - x.actual)) };
      }
      // PSF current-year forecasts on the same years
      const PS = BT.bench_psf?.years;
      if (PS) {
        const ex = out.gdp_step["01"].rows.filter((x) => x.y !== 2020 && x.y !== 2021 && PS[String(x.y)]);
        const psfErr = ex.map((x) => PS[String(x.y)].real_gdp_growth - x.actual);
        out.gdp_step["01"].psf = { years: ex.map((x) => x.y), psf_rmse: rmse(psfErr), model_rmse_same: rmse(ex.map((x) => x.model - x.actual)),
          rows: ex.map((x) => ({ y: x.y, psf: PS[String(x.y)].real_gdp_growth, model: x.model, actual: x.actual })) };
      }
      // (b) hours × productivity, Canada and provinces (36-10-0480 ends 2024)
      const H = BT.hours?.by_geo;
      out.gdp_hours = {};
      for (const g of ["01", ...PROVS]) {
        const h = H?.[g];
        if (!h) { out.gdp_hours[g] = { status: "NOT RUN" }; continue; }
        const Hh = (y) => h[String(y)];
        const rows = [];
        for (let y = 2017; y <= 2025; y++) {
          if (!Hh(y) || !Hh(y - 9) || !R(g, y)) continue;
          let lp = 0; for (let j = y - 8; j < y; j++) lp += Math.log(R(g, j) / Hh(j)) - Math.log(R(g, j - 1) / Hh(j - 1)); lp /= 8;
          rows.push({ y, model: (lp + Math.log(Hh(y) / Hh(y - 1))) * 100, actual: Math.log(R(g, y) / R(g, y - 1)) * 100 });
        }
        const ex = rows.filter((x) => x.y !== 2020 && x.y !== 2021);
        out.gdp_hours[g] = rows.length ? { rows, rmse_ex: rmse(ex.map((x) => x.model - x.actual)) } : { status: "NOT RUN" };
      }
      // (c) ToT row: residual of (a) vs ΔBCPI, Canada and resource provinces
      const BC = BT.bcpi?.years;
      if (BC) {
        const corr = (a, b) => { const ma = mean(a), mb = mean(b); let sab = 0, sa = 0, sb = 0; a.forEach((v, i) => { sab += (v - ma) * (b[i] - mb); sa += (v - ma) ** 2; sb += (b[i] - mb) ** 2; }); return sab / Math.sqrt(sa * sb); };
        out.gdp_tot = {};
        for (const g of ["01", "10", "47", "48", "61"]) {
          const ex = out.gdp_step[g].rows.filter((x) => x.y !== 2020 && x.y !== 2021 && BC[String(x.y)]);
          out.gdp_tot[g] = { n: ex.length, corr: corr(ex.map((x) => x.actual - x.model), ex.map((x) => Math.log(BC[String(x.y)].total / BC[String(x.y - 1)].total) * 100)) };
        }
      } else out.gdp_tot = { status: "NOT RUN" };
      // (d) window sensitivity of the 9-yr open-loop level MAPE (info; shows the level test is not identified)
      const lvl = (w0, w1, skip, elast) => { let tr = 0, n = 0; for (let y = w0; y <= w1; y++) { if (y === skip) continue; tr += Math.log(R("01", y) / Pl("01", y)) - Math.log(R("01", y - 1) / Pl("01", y - 1)); n++; } tr /= n;
        let Y = R("01", 2016); const e = []; for (let y = 2017; y <= 2025; y++) { Y *= Math.exp(tr + elast * Math.log(Pl("01", y) / Pl("01", y - 1))); e.push(ape(Y, R("01", y))); } return mean(e); };
      out.gdp_window = [["2008–15", 2008, 2015, null], ["2010–15", 2010, 2015, null], ["2008–15 excl. 2009", 2008, 2015, 2009]]
        .map(([lab, a, b, s]) => ({ window: lab, e075: lvl(a, b, s, 0.75), e100: lvl(a, b, s, 1.0) }));
    }
  }
  // NPR stock 2021→2025: NPR_{t+1} = NPR_t (1 − outflow) + inflows (actual inflows; outflow rate θ)
  { let N = BT.npr_stock["2021"]; const errs = [], rows = [];
    for (let y = 2021; y < 2025; y++) {
      const inflow = BT.components["01"]["Non-permanent residents, inflows"][y];
      N = N * (1 - th.npr_outflow) + inflow;
      const a = BT.npr_stock[String(y + 1)]; errs.push(ape(N, a)); rows.push({ y: y + 1, model: Math.round(N), actual: a });
    }
    out.npr = { mape: errs.reduce((a, b) => a + b, 0) / errs.length, rows };
  }
  // Completions (CMA total): Σ w_k starts_{t−k}, 2018–2025
  { const w = [th.lag_w0, th.lag_w1, th.lag_w2, th.lag_w3]; const errs = [], rows = [];
    for (let y = 2018; y <= 2025; y++) {
      let m = 0; for (let k = 0; k < 4; k++) m += w[k] * BT.cma_starts[String(y - k)];
      const a = BT.cma_completions[String(y)]; errs.push(ape(m, a)); rows.push({ y, model: Math.round(m), actual: a });
    }
    out.completions = { mape: errs.reduce((a, b) => a + b, 0) / errs.length, rows };
  }
  // Rent direction (real, vs 2% CPI proxy): sign of rent_k·(ΔlnHH − ΔlnStock) vs sign of actual (Δln rent − 2%)
  { let hits = 0, n = 0; const rows = [];
    const scale = 259028 / BT.cma_starts["2025"]; // CMA completions → national (ASSUMED ratio)
    let stock = (BT.pop["01"]["2016"] * th.headship_perm) / (1 - th.vacancy_star);
    for (let y = 2016; y < 2025; y++) {
      const hh0 = BT.pop["01"][String(y)] * th.headship_perm, hh1 = BT.pop["01"][String(y + 1)] * th.headship_perm;
      const add = BT.cma_completions[String(y + 1)] * scale; const s1 = stock * (1 - th.demolition) + add;
      const model = th.rent_k * (Math.log(hh1 / hh0) - Math.log(s1 / stock));
      stock = s1;
      const r0 = BT.rent_2br_cma_weighted[String(y)], r1 = BT.rent_2br_cma_weighted[String(y + 1)];
      const actual = Math.log(r1 / r0) - 0.02;
      const ok = Math.sign(model) === Math.sign(actual); hits += ok ? 1 : 0; n++;
      rows.push({ y: y + 1, model_pct: model * 100, actual_real_pct: actual * 100, ok });
    }
    out.rent_direction = { hits, n, rows };
  }
  // CSI: in-sample trend fit (illustrative, no threshold)
  { const ys = Object.keys(BT.csi).map(Number).filter((y) => y >= 2016 && y <= 2025); const c = ctx.B.csi.by_geo["01"];
    const errs = ys.map((y) => ape(c.csi_2025 * Math.exp(c.g * (y - 2025)), BT.csi[String(y)]));
    out.csi = { mape: errs.reduce((a, b) => a + b, 0) / errs.length, note: "in-sample trend fit; illustrative, no threshold" };
  }
  return out;
}
