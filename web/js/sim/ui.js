// Play mode UI (research/08_sim_spec.md §0, §E, §G, §J). Lazy-loaded by web/js/ext/play/index.js.
// Reads web/data/sim/*.json only; never writes atlas data, lens settings or URL keys other than "play".
import * as S from "./engine.js";
import * as PU from "./policyUi.js";
import * as PL from "./place.js";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const TUT_KEY = "canciv.sim.tutorial.v1";
const DIV = ["#3b6fb0", "#86a8cf", "#8c8c8c", "#d6a466", "#b4591c"]; // sim-only diverging palette; grey = no difference
let G = null; // { app, ctx, glossary, st, pending, bands, el, ... }

function fmt(v, f) {
  if (v == null || !Number.isFinite(v)) return "–";
  const a = Math.abs(v);
  switch (f) {
    case "int": return Math.round(v).toLocaleString("en-CA");
    case "pct": return v.toFixed(2) + "%";
    case "pctd": return v.toFixed(2) + "%";
    case "bn": return "$" + v.toFixed(1) + "B";
    case "f1": return v.toFixed(1);
    default: return a >= 1000 ? Math.round(v).toLocaleString("en-CA") : v.toFixed(2);
  }
}
function fmtD(v, f) {
  if (v == null || !Number.isFinite(v)) return "–";
  if (Math.abs(v) < 1e-6) v = 0;
  const s = v > 0 ? "+" : v < 0 ? "−" : "±";
  const a = Math.abs(v);
  if (f === "pct") return `${s}${a.toFixed(2)} pp`;
  if (f === "pctd") return `${s}${a.toFixed(2)}%`;
  if (f === "bn") return `${s}$${a.toFixed(1)}B`;
  if (f === "f1") return `${s}${a.toFixed(2)}`;
  return `${s}${Math.round(a).toLocaleString("en-CA")}`;
}
function deltaColor(rel) {
  if (!Number.isFinite(rel) || Math.abs(rel) < 1e-6) return DIV[2];
  const k = Math.min(1, Math.abs(rel));
  return rel > 0 ? (k > 0.5 ? DIV[4] : DIV[3]) : (k > 0.5 ? DIV[0] : DIV[1]);
}
function chip(status, url, id) {
  const cls = status === "SOURCED" ? "src" : "asm";
  return `<a class="sim-chip ${cls}" href="${esc(url && !url.startsWith("research/") ? url : "#")}" ${url && !url.startsWith("research/") ? 'target="_blank" rel="noopener"' : `data-coef="${esc(id || "")}"`} title="${status === "SOURCED" ? "Published estimate — click for the source" : "Placeholder with a range — not yet sourced"}">${status}</a>`;
}

async function loadJSON(n) {
  const r = await fetch(`data/sim/${n}.json`);
  if (!r.ok) throw new Error(`data/sim/${n}.json: ${r.status}`);
  return r.json();
}
function injectCss() {
  if (document.getElementById("sim-css")) return;
  const l = document.createElement("link");
  l.id = "sim-css"; l.rel = "stylesheet"; l.href = "css/sim.css";
  document.head.appendChild(l);
}

// ---------------------------------------------------------------- lifecycle
export async function enter(app, params) {
  injectCss();
  const el = app.ui.dock("left", { width: innerWidth >= 1200 ? 470 : Math.round(Math.min(470, Math.max(340, innerWidth * 0.4))), label: "Play" });
  el.classList.add("sim-dock");
  el.innerHTML = `<p class="sim-note" style="padding:16px">Loading the simulator…</p>`;
  const [params_, baseline, glossary, exposure, policies] = await Promise.all([loadJSON("params"), loadJSON("baseline"), loadJSON("glossary"),
    loadJSON("exposure").catch(() => null), loadJSON("policies").catch(() => null)]); // optional: tariff exposure; P1 policy objects
  if (app.mode !== "play") return;
  const ctx = S.createContext(params_, baseline, { ...(exposure ? { exposure } : {}), ...(policies ? { policies } : {}) });
  G = { app, ctx, baseCtx: ctx, glossary, el, st: null, place: null, prevCam: app.cam ? { x: app.cam.x, y: app.cam.y, scale: app.cam.scale } : null, pending: {}, bands: null, view: "delta", mapInd: "pop", mapGeo: "prov", prevLens: app.state?.lens ?? null, preset: null, tut: null,
    sel: null, tabled: {}, prevPick: [], review: null };
  banner(true);
  el.onclick = onClick; el.oninput = onInput; el.onchange = onInput;
  const v = String(params.v || "");
  if (v.startsWith("pm")) startRun("pm");
  else if (v.startsWith("mayor")) startRun("mayor", v.split(":")[1] || "3524001");
  else renderPicker();
  // UX spec §9: no automatic coach-mark tutorial; it stays available under ? → Replay tutorial.
}
export function exit(app) {
  closeModal(); endTutorial(false); closeDock(); document.getElementById("sim-review")?.remove(); placeOff();
  banner(false);
  if (G?.el) { G.el.classList.remove("sim-dock"); G.el.onclick = G.el.oninput = G.el.onchange = null; }
  app.ui.undock("left");
  if (G) app.setLens(G.prevLens);
  // Mayor mode flies the map to the town; put the view back the way the atlas had it.
  const p = G?.prevCam;
  if (p && G.flew && app.cam) {
    const fs = app.cam.fitScale;
    if (fs > 0 && Math.abs(p.scale / fs - 1) < 0.03 && app.home) app.home();
    else { app.cam.flyTo(p.x, p.y, p.scale, 650); app.requestDraw?.(); }
  }
  G = null;
}
export function onEscape() {
  if (document.querySelector(".sim-modal")) { closeModal(); return true; }
  if (document.getElementById("sim-why-dock")) { closeDock(); return true; }
  if (document.getElementById("sim-review")) { document.getElementById("sim-review").remove(); return true; }
  return false;
}
export function hashValue() { return G?.st ? (G.st.role === "pm" ? "pm" : `mayor:${G.st.muni}`) : "1"; }

/** Top bar during Play: the atlas's observed stats are dimmed and labelled; the turn box shows the SIM year. */
function topbar(on) {
  const turn = document.getElementById("turn"), yields = document.getElementById("yields");
  document.body.classList.toggle("sim-on", on);
  let tag = document.getElementById("sim-tb-tag");
  if (!on) {
    tag?.remove();
    if (turn && turn.dataset.simSaved != null) { turn.innerHTML = turn.dataset.simSaved; delete turn.dataset.simSaved; }
    yields?.removeAttribute("title");
    return;
  }
  tag?.remove(); // UX spec §6.2: one disclaimer per surface — the Play ribbon; atlas yields are just dimmed
  if (yields) yields.title = "Observed atlas statistics (latest data). Simulated values are in the Play panel.";
  if (turn) {
    if (turn.dataset.simSaved == null) turn.dataset.simSaved = turn.innerHTML;
    const st = G?.st, y = st && st.year >= st.start ? st.year : null;
    turn.innerHTML = `<span class="sim-tb-sim">SIM</span> ${y ? `Year <b>${y}</b>` : "<b>start of 2026</b>"}`;
  }
}
function banner(on) {
  topbar(on);
  let b = document.getElementById("sim-banner");
  if (!on) { b?.remove(); return; }
  if (!b) { b = document.createElement("div"); b.id = "sim-banner"; document.body.appendChild(b); }
  const y = G?.st ? G.st.year : null;
  b.innerHTML = `<span class="sim-banner-t" title="Model estimates (◇) are compared with official baselines (◆). Educational, not a prediction — see ? → Coefficient table.">PLAY${y && y >= (G.st.start) ? ` · ${y}` : ""} · ◇ model estimates vs ◆ official baselines</span>`;
  b.onclick = null;
}

// ---------------------------------------------------------------- run control
function startRun(role, muni = null, preset = null) {
  placeOff(); G.ctx = G.baseCtx;
  const { ctx } = G;
  G.st = S.initState(ctx, { role, muni, seed: 1, healthSupply: preset?.health_supply || 0 });
  G.pending = {};
  G.bands = null; G.preset = null; G.preview = null; G.sel = null; G.tabled = {}; G.prevPick = []; G.review = null;
  closeDock(); document.getElementById("sim-review")?.remove();
  if (preset) for (const [k, v] of Object.entries(preset.levers || {})) S.setLever(G.st, k, v);
  if (preset?.external && role === "pm") S.setLever(G.st, "US", preset.external);
  G.mapInd = role === "pm" ? "pop" : null;
  if (role === "mayor") { flyToMuni(muni); placeOn(muni); }
  G.app.hash?.soon?.();
  render();
  tutEvent("role");
}
function flyToMuni(id) {
  const m = G.ctx.B.municipalities[id], app = G.app, g = app.w?.grid;
  if (!m) return;
  let x = m.x, y = m.y;
  if (m.cell != null && g?.cx) { x = g.cx(m.cell); y = g.cy(m.cell); }
  if (x == null || y == null || !app.flyTo) return;
  app.flyTo(x, y, Math.max(app.cam?.scale || 0, 2.2), 900);
  G.flew = true;
}
function endTurn() {
  const { ctx, st } = G;
  const last = st.role === "pm" ? ctx.B.years[ctx.B.years.length - 1] : 2035;
  if (st.year >= last) return report();
  for (const [k, v] of Object.entries(G.pending)) S.setLever(st, k, v);
  G.pending = {};
  if (G.place) { G.place.card = null; G.place.sel = null; G.place.hover = null; placeMode(false); }
  const cards = PU.relevant(G).filter((p) => G.tabled[p.id] != null);
  const before = Object.fromEntries(cards.map((p) => [p.id, PU.simStage(G, p).k]));
  const wasActive = new Set(st.res[st.year]?.pol?.active || []);
  S.stepYear(ctx, st);
  G.bands = S.pathBands(ctx, st, { n: 200, geos: [st.role === "pm" ? "01" : st.muni] });
  G.preview = null;
  banner(true);
  // Royal Assent / council vote beat: a tabled card crossed its approval step this turn
  for (const p of cards) {
    const { k, tr } = PU.simStage(G, p), kA = tr.steps.findIndex(([s]) => s === "assent");
    if (kA >= 0 && before[p.id] < kA && k >= kA) { const inF = st.policies?.find((a) => a.id === p.id)?.draw?.inForce; PU.stamp(p.instrument === "bill" ? "Royal Assent" : "Approved", `${p.title}. Approval is not the same as in force${inF ? `: effects begin ${inF}` : ""}.`); }
  }
  // Landing: a policy's effects began this year → ripple from where it applies, and point the map at it
  const nowActive = st.res[st.year]?.pol?.active || [];
  const landed = nowActive.filter((id) => !wasActive.has(id));
  render();
  for (const id of landed) landRipple(ctx.polById[id]);
  yearInReview(landed);
  tutEvent("turn");
  if (st.year >= last) report();
}
function landRipple(p) {
  const { ctx, st, app } = G, B = ctx.B, g = app.w?.grid;
  const at = st.role === "mayor" ? st.muni : p.jurisdiction === "24" ? "2423027" : /^\d{2}$/.test(p.jurisdiction) ? null : "3506008";
  const m = B.municipalities[at || st.muni] || B.municipalities["3506008"];
  if (!m) return;
  let x = m.x, y = m.y; if (m.cell != null && g?.cx) { x = g.cx(m.cell); y = g.cy(m.cell); }
  if (st.role === "pm") {
    const L = (p.levers_affected || []).map((i) => i.lever || i.channel);
    const want = L.some((l) => ["L1", "L2", "QC"].includes(l)) ? "pop" : L.includes("prog_units") ? "starts" : L.includes("US") ? "gdp" : null;
    if (want && want !== G.mapInd) { G.mapInd = want; paintMap(st.year); }
  }
  PU.ripple(app, x, y);
}
/** Year in review (UX §4 J2.7): top 3 changes this turn with Why? links, non-blocking, beside the map. */
function yearInReview(landed = []) {
  const { st, ctx } = G, y = st.year;
  document.getElementById("sim-review")?.remove();
  const A = st.mayor?.avail;
  const rows = inds().filter((i) => !i.illustrative && !(A && i.needs && !A[i.needs])).map((ind) => {
    const v = val(ind.id, y), p = y > st.start ? val(ind.id, y - 1) : { delta: 0 };
    const ch = v.delta - p.delta, scale = Math.max(Math.abs(v.base || 0), ["pct", "pctd"].includes(ind.fmt) ? 100 : 1);
    return { ind, v, ch, score: Math.abs(ch) / scale };
  }).filter((r) => Math.abs(r.v.delta) > 1e-9).sort((a, b) => b.score - a.score).slice(0, 3);
  const d = document.createElement("div");
  d.id = "sim-review"; d.className = "sim-review"; d.setAttribute("role", "status"); d.setAttribute("aria-live", "polite");
  const lands = landed.map((id) => ctx.polById[id]?.title).filter(Boolean);
  d.innerHTML = `<header><b>${y} in review</b><button class="sim-x" data-close-review aria-label="Close">✕</button></header>
    ${lands.length ? `<p class="rv-land">Effects began: ${lands.map(esc).join("; ")}</p>` : ""}
    ${rows.length ? `<ol>${rows.map((r) => `<li><span>${esc(r.ind.label.replace(/ Δ$/, ""))}</span> <b>${fmtD(r.v.delta, r.ind.fmt)}</b> <span class="sim-dim">vs baseline</span> <button class="sim-btn sm" data-why="${r.ind.id}">Why?</button></li>`).join("")}</ol>`
      : `<p class="sim-note">Nothing differs from the official baseline yet: everything is at current policy.</p>`}`;
  d.onclick = (e) => { if (e.target.closest("[data-close-review]")) return d.remove(); onClick(e); };
  document.body.appendChild(d);
  G.review = y;
}
function runPreset(p) {
  const role = p.role;
  startRun(role, p.muni || null, p);
  const { ctx } = G;
  const end = role === "pm" ? 2040 : 2035;
  S.runTo(ctx, G.st, end);
  G.bands = S.pathBands(ctx, G.st, { n: 200 });
  let branch = null;
  if (p.branch) {
    const b = S.initState(ctx, { role, muni: p.muni || null, healthSupply: p.health_supply || 0 });
    for (const [k, v] of Object.entries(p.branch.levers || {})) S.setLever(b, k, v);
    if (p.branch.external) S.setLever(b, "US", p.branch.external);
    S.runTo(ctx, b, end);
    branch = b;
  }
  G.preset = { p, branch };
  if (role === "pm" && p.look_at?.[0]) G.mapInd = p.look_at.find((x) => ["pop", "gap_pbo", "price", "rent", "starts", "npr_share", "gdp", "health"].includes(x)) || "pop";
  banner(true);
  render();
  presetModal();
}

// ---------------------------------------------------------------- rendering
function inds() { return G.ctx.params.indicators[G.st.role === "pm" ? "pm" : "mayor"]; }
function levers() { return G.st.role === "pm" ? G.ctx.pmLevers : G.ctx.params.levers.mayor; }
function val(id, y) {
  const { ctx, st } = G;
  return st.role === "pm" ? S.indicator(ctx, st, id, "01", y) : S.mayorIndicator(ctx, st, id, y);
}

function primary() {
  const { st, ctx } = G, end = st.role === "pm" ? 2040 : 2035;
  if (G.place?.sel && G.place.card) return { act: "place", label: `${PL.card(G.place.card).verb} here` };
  const p = G.sel && ctx.polById[G.sel];
  if (p && p.kind === "pending" && !p.placed && G.tabled[p.id] == null) {
    if (["assent", "in_force"].includes(p.stage)) return { act: "table", label: "Apply this law" };
    const lab = { bill: "Table bill", budget: "Table budget", plan: "Table plan", program: "Fund program", agreement: "Adopt scenario", bylaw: "Pass by-law", regulation: "Make regulation" }[p.instrument] || "Table it";
    return { act: "table", label: lab };
  }
  if (st.year >= end) return { act: "report", label: "See report" };
  return { act: "turn", label: `Advance to ${Math.max(st.year, st.start - 1) + 1} ▸` };
}
function agendaHtml() {
  const all = PU.relevant(G), pend = all.filter((p) => p.kind === "pending"), rest = all.filter((p) => p.kind !== "pending");
  const sel = G.sel && pend.find((p) => p.id === G.sel);
  const shown = [...(sel ? [sel] : []), ...pend.filter((p) => p !== sel)].slice(0, 3);
  const more = pend.filter((p) => !shown.includes(p));
  return `<section class="sim-sec sim-agenda" data-tut="agenda"><h3>Agenda <button class="sim-btn sm" data-act="scorecard" title="Past promises against what actually happened">Promised vs delivered</button></h3>
    ${shown.length ? `<div class="pc-hand">${shown.map((p) => PU.cardHtml(G, p)).join("")}</div>` : `<p class="sim-note">No pending policies for this place yet.</p>`}
    ${more.length ? `<details class="pc-more"><summary>More proposals (${more.length})</summary><div class="pc-hand">${more.map((p) => PU.cardHtml(G, p, { compact: true })).join("")}</div></details>` : ""}
    ${rest.length ? `<details class="pc-more"><summary>Laws already in place and events (${rest.length})</summary><div class="pc-hand">${rest.map((p) => PU.cardHtml(G, p, { compact: true })).join("")}</div></details>` : ""}
  </section>`;
}
function render() {
  const { el, st } = G;
  if (!st) return renderPicker();
  const shown = st.year >= st.start ? st.year : null;
  const role = st.role, M = st.mayor;
  const title = role === "pm" ? "Prime Minister" : `Mayor of ${esc(M.name)}`;
  const end = role === "pm" ? 2040 : 2035;
  const P = primary();
  PU.primerHtml(G);
  el.innerHTML = `<div class="sim-root">
    <header class="sim-head">
      <div><div class="sim-kicker">${role === "pm" ? "Federal · 2026→2040" : `Town · 2026→2035`}</div>
        <h2>${title} <span class="sim-yr">${shown ? shown : "2026"}</span></h2></div>
      <div class="sim-head-btns">
        <button class="sim-btn" data-act="help" aria-haspopup="menu" title="Help, glossary, coefficient table">?</button>
        <button class="sim-btn" data-act="exit" title="Back to the atlas">✕</button>
      </div>
    </header>
    ${G.preset ? `<div class="sim-presetbar">Preset: <b>${esc(G.preset.p.label)}</b> (read-only) <button class="sim-btn sm" data-act="presetinfo">Story</button> <button class="sim-btn sm" data-act="makemine">Make this my run</button></div>` : ""}
    ${G.ctx.pol ? PU.ribbonHtml(G) : ""}
    ${role === "mayor" ? placeHtml() : ""}
    ${G.ctx.pol ? agendaHtml() : ""}
    ${G.preview ? previewHtml() : ""}
    <section class="sim-sec" data-tut="dash"><h3>Indicators <span class="sim-toggle" data-tut="toggle">
      <button class="sim-btn sm ${G.view === "delta" ? "on" : ""}" data-view="delta">Δ vs baseline</button><button class="sim-btn sm ${G.view === "level" ? "on" : ""}" data-view="level">Levels</button></span></h3>
      ${dashHtml(shown)}
    </section>
    ${role === "pm" ? `<section class="sim-sec"><h3>Map</h3>${mapCtlHtml()}</section>` : `<details class="sim-sec sim-fold"><summary>Data coverage</summary>${coverageHtml()}</details>`}
    <details class="sim-sec sim-fold" ${shown ? "" : "open"} data-tut="brief"><summary>Briefing ${shown ? `· end of ${shown}` : "· start of 2026"}</summary>${briefing()}</details>
    <details class="sim-sec sim-fold sim-levers-fold" data-tut="levers" ${Object.keys(G.pending).length ? "open" : ""}><summary>Fine-tune levers (advanced)${Object.keys(G.pending).length ? ` · ${Object.keys(G.pending).length} pending` : ""}</summary>${leversHtml()}</details>
    ${eventsHtml(shown)}
    <div class="sim-turnbar">
      <span class="sim-year">${shown ? `Year ${shown}` : "Start of 2026"} / ${end}</span>
      <button class="sim-btn" data-act="preview" data-tut="preview" ${G.preset ? "disabled" : ""}>Preview 5 yrs</button>
      <button class="sim-btn" data-act="report">End run</button>
      <button class="sim-btn primary sim-primary" data-act="${P.act}" data-tut="turn" ${G.preset ? "disabled" : ""}>${esc(P.label)}</button>
    </div>
  </div>`;
  if (role === "pm") paintMap(shown); else G.app.setLens(null);
  G.app.requestDraw?.();
}

function briefing() {
  const { ctx, st } = G, B = ctx.B;
  if (st.role === "pm") {
    const p25 = B.pop.scenarios.M1["01"][0];
    return `<ul class="sim-brief-l">
      <li>Population 1 Jul 2025: <b>${fmt(p25, "int")}</b>; StatCan M1 projection for 2040: <b>${fmt(B.pop.scenarios.M1["01"].at(-1), "int")}</b> (low ${fmt(B.pop.scenarios.LG["01"].at(-1), "int")} / high ${fmt(B.pop.scenarios.HG["01"].at(-1), "int")}) <a href="${esc(B.pop.url)}" target="_blank" rel="noopener">source</a></li>
      <li>NPRs 1 Jul 2025: <b>${fmt(B.npr_2025["01"], "int")}</b>; target 5% of population by end-2027 <a href="${esc(B.npr_share_path.url)}" target="_blank" rel="noopener">source</a></li>
      <li>Housing starts 2025: <b>259,028</b>; PBO gap ${fmt(B.housing_gap.pbo[2035], "int")} by 2035 vs CMHC ≈${fmt(B.housing_gap.cmhc[2035], "int")} — a definitional difference, not an error <a href="${esc(B.housing_gap.urls[0])}" target="_blank" rel="noopener">PBO</a> · <a href="${esc(B.housing_gap.urls[1])}" target="_blank" rel="noopener">CMHC</a></li>
      <li>Real GDP growth (PBO EFO): 0.9 / 1.5 / 1.7 / 1.8 / 1.8% for 2026–30 <a href="${esc(B.gdp.url)}" target="_blank" rel="noopener">source</a>; deficit −1.8% of GDP in 2026-27, debt ≈40% <a href="${esc(B.fiscal.url)}" target="_blank" rel="noopener">source</a></li>
    </ul>`;
  }
  const M = st.mayor, A = M.avail, o = B.oakville;
  return `<ul class="sim-brief-l">
    <li>Population 2021: <b>${fmt(B.municipalities[st.muni].pop_2021, "int")}</b> (Census); 2025: ${fmt(M.pop25, "int")} (${esc(M.pop25Src)})</li>
    <li>Trend starts: <b>${fmt(M.starts0, "int")}/yr</b> — ${esc(M.startsSrc)}</li>
    ${st.muni === o.id && st.year >= st.start ? (() => { const y = Math.min(st.year, o.pledge_year); const v = S.mayorIndicator(G.ctx, st, "m_pledge", y); return `<li>Pledge progress ${y}: <b>${fmt(v.sim, "int")}</b> of 33,000 homes started since 2023 (current pace ${fmt(v.base, "int")}; ${Math.round((v.sim / o.pledge) * 100)}%)</li>`; })() : ""}
    ${st.muni === o.id ? `<li>Pledge: <b>33,000 homes by 2031</b> (counted from 2023; ${fmt(M.done23_25, "int")} started 2023–25) <a href="${esc(o.url)}" target="_blank" rel="noopener">source</a>. Town levers move the pipeline by tens of percent at most; the market and interest rates drive the rest.</li>` : ""}
    ${st.muni === o.id ? `<li>Town finances 2025: tax levy <b>$${o.levy_2025}M</b>, overall residential tax increase 4.91% <a href="${esc(o.levy_url)}" target="_blank" rel="noopener">source</a>; capital budget $${o.capital_budget_2025}M; DC reserve $295.2M at end-2025 after $${o.dc_collections_2025}M collected <a href="${esc(o.dc_url)}" target="_blank" rel="noopener">source</a>; FIR 2024 <a href="${esc(o.fir_url)}" target="_blank" rel="noopener">open data</a>. Still assumed: infrastructure backlog level and CIP grant budget.</li>` : `<li>Fiscal ledger ${A.fiscal ? "available" : "unavailable — no comparable public data for this province"}.</li>`}
  </ul>`;
}

function leverChip(l) { return chip(l.status, l.url, l.id); }
// Who controls this? Jurisdiction that legally sets each lever (constitutional head of power / enabling statute).
const CONTROL = {
  L1: ["Federal", "IRPA s.94: the federal Immigration Minister tables the Levels Plan (Quebec selects its own share under the Canada–Québec Accord)"],
  L2: ["Federal", "IRPA: temporary-resident permits are federal (Quebec co-consents via CAQ for students/TFWP)"],
  L3: ["Federal", "Federal spending power; Build Canada Homes is a federal agency"], L4: ["Federal", "Excise Tax Act (GST) is federal"],
  L5: ["Federal", "Customs Tariff s.53 surtax orders (Governor in Council)"], L6: ["Federal", "National defence, Constitution Act 1867 s.91(7)"],
  L7: ["Federal", "Canada Health Transfer under the Federal-Provincial Fiscal Arrangements Act"], L8: ["Federal", "Federal budget / fiscal anchor"],
  QC: ["Provincial", "Québec's own immigration plan (Canada–Québec Accord); the Prime Minister cannot set it"],
  US: ["Foreign", "Set by the U.S. government; you can only respond"],
  BOC: ["Bank of Canada", "Bank of Canada Act: the Bank sets the policy rate independently; the Prime Minister cannot set it — this is a world condition you choose a scenario for"],
  WTI: ["World market", "Set by world oil markets; provinces budget on a plan price — this is a world condition you choose a scenario for"],
  M1: ["Municipal", "Town DC by-law under Ontario's Development Charges Act (Province sets the rules, e.g. Bill 17; Region and school boards set their own tiers)"],
  M2: ["Municipal", "Council's tax-rate by-law (Municipal Act; education rate is provincial)"], M3: ["Municipal", "Planning approvals (Planning Act, with provincial timelines)"],
  M4: ["Municipal", "As-of-right zoning by-law; MTSAs are delineated in the official plan and approved by the Province"],
  M5: ["Municipal", "Council's capital budget"], M6: ["Municipal", "Community improvement plan grants (Planning Act s.28)"],
};
const STAGE = { tabled: "Tabled", in_force: "In force", commitment: "Commitment", passed: "Passed" };
function legalHtml(l) {
  const c = CONTROL[l.id];
  const who = c ? `<span class="sim-who ${c[0].toLowerCase()}" data-who="${esc(l.id)}" title="Who controls this? ${esc(c[1])}">${esc(c[0])}</span>` : "";
  const g = l.legal || G.ctx.params.legal?.[l.id];
  if (!g) return who ? `<div class="sim-legal">${who}</div>` : "";
  const d = g.dates || {}, bits = [];
  if (g.instrument) bits.push(`<span class="sim-lc inst" title="Instrument">${esc(g.instrument)}</span>`);
  if (g.stage) bits.push(`<span class="sim-lc stage ${esc(g.stage)}" title="Legislative stage, as of ${esc(g.as_of || "")}">${esc(STAGE[g.stage] || g.stage)}</span>`);
  const first = d.tabled || d.announced || d.passed;
  if (first) bits.push(`<span class="sim-lc" title="${d.tabled ? "Tabled" : d.announced ? "Announced" : "Passed"}">${d.tabled ? "tabled" : d.announced ? "announced" : "passed"} ${esc(first)}</span>`);
  bits.push(`<span class="sim-lc ${d.assent ? "" : "none"}" title="Royal Assent">assent ${d.assent ? esc(d.assent) : "—"}</span>`);
  bits.push(`<span class="sim-lc ${d.in_force ? "" : "none"}" title="In force">in force ${d.in_force ? esc(d.in_force) : "—"}</span>`);
  if (g.source) bits.push(`<a class="sim-lc src" href="${esc(g.source)}" target="_blank" rel="noopener" title="${esc(g.name || "source")}">source</a>`);
  const alt = (l.alt_values || []).map((a) => `${esc(a.label)}: <b>${esc(a.additive ? "+" : "")}${esc(a.value)}</b>${l.unit ? " " + esc(l.unit) : ""}${a.url ? ` <a href="${esc(a.url)}" target="_blank" rel="noopener">src</a>` : ""}`);
  const exp = (l.exposure || []).map((x) => `${esc(x.measure)} — ${x.value_b != null ? `$${esc(x.value_b)}B` : "value n/p"} @ ${esc(x.rate)} since ${esc(x.since)}${x.url ? ` <a href="${esc(x.url)}" target="_blank" rel="noopener">src</a>` : ""}`);
  return `<div class="sim-legal" data-legal="${esc(l.id)}">${who}${bits.join("")}<div class="sim-dim sim-legal-n">${esc(g.name || "")}${g.scope ? ` · ${esc(g.scope)}` : ""}</div>
    ${alt.length ? `<details class="sim-alt"><summary>Official figures (${alt.length})</summary><ul>${alt.map((x) => `<li>${x}</li>`).join("")}</ul></details>` : ""}
    ${exp.length ? `<details class="sim-alt"><summary>Goods covered: $${esc(l.exposure_total_b_quantified ?? "?")}B quantified (${exp.length} measures)</summary><ul>${exp.map((x) => `<li>${x}</li>`).join("")}</ul></details>` : ""}</div>`;
}
function leversHtml() {
  const { st, ctx } = G;
  const list = [...levers()];
  if (st.role === "pm") list.push(ctx.params.levers.external);
  const A = st.mayor?.avail;
  return `<div class="sim-levers">${list.map(leverRow).join("")}${st.role === "pm" && A == null ? worldHtml() : ""}</div>`;
}
function leverRow(l, k) {
    const { st, ctx } = G, A = st.mayor?.avail;
    const cur = G.pending[l.id] ?? st.levers[l.id];
    const off = A && l.needs && !A[l.needs];
    const why = off ? (st.spec?.[l.id]?.unavailable || ctx.params.mayor_data.note) : "";
    const changed = G.pending[l.id] != null && G.pending[l.id] !== st.levers[l.id];
    const ctl = l.kind === "range"
      ? `<input type="range" min="${l.min}" max="${l.max}" step="${l.step}" value="${cur}" data-lever="${l.id}" ${off || G.preset ? "disabled" : ""} ${off ? `title="${esc(why)}"` : ""} aria-label="${esc(l.label)}"><output>${fmt(+cur, l.max >= 1000 ? "int" : "f1")}${l.unit ? " " + esc(l.unit) : ""}</output>`
      : `<select data-lever="${l.id}" ${off || G.preset ? "disabled" : ""} ${off ? `title="${esc(why)}"` : ""} aria-label="${esc(l.label)}">${l.options.map(([v, t]) => `<option value="${esc(v)}" ${String(cur) === String(v) ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>`;
    return `<div class="sim-lever ${off ? "off" : ""} ${changed ? "changed" : ""}" ${k === 0 ? 'data-tut="lever1"' : ""}>
      <div class="sim-lever-h"><span>${l.id === "US" ? "" : `<b>${esc(l.id)}</b> `}${esc(l.label)}</span>${leverChip(l)}${l.mechanic ? `<span class="sim-mech" data-mech="${esc(l.mechanic)}" title="Game mechanic (SimGrammar: ${esc(l.mechanic)}) — click for the glossary">${esc(mechName(l.mechanic))}</span>` : ""}</div>
      ${legalHtml(l)}
      <div class="sim-lever-c">${ctl}</div>
      <div class="sim-lever-n">${off ? `<i>Unavailable: ${esc(why)}</i>` : `${l.world ? "Status quo" : "Current policy"}: ${esc(l.kind === "range" ? fmt(+l.current, l.max >= 1000 ? "int" : l.step < 1 ? "pct" : "f1") + (l.unit ? " " + l.unit : "") : (l.options.find((o) => o[0] === l.current) || [])[1])} · ${esc(l.note || "")}`}${changed ? " · <b>pending: applies when you end the turn</b>" : ""}</div>
      ${l.world ? worldTrust(l, cur) : ""}
    </div>`;
}
// P2: world conditions (Bank of Canada rate, oil price) — scenarios the player picks, never levers the PM controls.
function worldTrust(l, cur) {
  const ps = (l.presets || []).map(([v, t]) => `<button class="sim-btn sm" data-world="${esc(l.id)}" data-v="${esc(v)}" ${G.preset ? "disabled" : ""}>${esc(t)}</button>`).join(" ");
  const P = G.ctx.P, used = { BOC: ["boc_pass", "mtg_roll", "hh_var_share", "eps_starts_rate", "eps_price_rate", "kappa_dsr", "gov_pass", "gov_roll", "fed_mkt_debt"], WTI: ["wti_rev_ab", "wti_rev_sk", "wti_rev_nl", "wti_ref", "wti_gdp_ab", "wti_gdp_sk", "wti_gdp_nl"] }[l.id] || [];
  const co = used.map((id) => P.find((x) => x.id === id)).filter(Boolean).map((p) => `<li>${chip(p.status, p.url, p.id)} ${esc(p.label)}: <b>${esc(p.value)}</b> ${esc(p.unit || "")} <span class="sim-dim">(${p.status === "SOURCED" ? "sourced" : "estimated"}, range ${esc(p.range[0])}–${esc(p.range[1])})</span></li>`).join("");
  const lin = l.linear_band && Math.abs(+cur - +l.current) > l.linear_band ? `<div class="sim-note"><span class="tr" title="Linear approximation">≈</span> Linear approximation outside ±US$${l.linear_band}: treat as indicative.</div>` : "";
  return `<div class="sim-world-x">${ps ? `<div>Scenarios: ${ps}</div>` : ""}${lin}<div class="sim-dim">Feeds: ${esc((l.channels || []).join(" · "))}</div>${co ? `<details class="sim-alt"><summary>How it moves the model (${used.length} coefficients)</summary><ul>${co}</ul></details>` : ""}</div>`;
}
function worldHtml() {
  const W = G.ctx.params.levers.world || [];
  if (!W.length) return "";
  return `<section class="sim-world" data-world-sec><h3>World conditions <span class="sim-dim">— not levers: the Bank of Canada and world markets set these. Pick a scenario to see how Canada is exposed.</span></h3>${W.map((l, k) => leverRow(l, 100 + k)).join("")}</section>`;
}

function dashHtml(y) {
  const { st } = G;
  const A = st.mayor?.avail;
  const rows = inds().map((ind) => {
    const off = A && ind.needs && !A[ind.needs];
    const v = y ? val(ind.id, y) : null;
    const b = y && G.bands?.bands?.[ind.id] ? (G.bands.bands[ind.id]["01"] || G.bands.bands[ind.id][st.muni])?.[y] : null;
    const rel = v && v.base ? v.delta / (Math.abs(v.base) * 0.02 || 1) : v ? v.delta : 0;
    const look = G.preset?.p.look_at?.includes(ind.id);
    const cell = !v || off ? "–" : G.view === "delta" ? fmtD(v.delta, ind.fmt) : `${fmt(v.sim, ind.fmt)} <span class="sim-dim">base ${fmt(v.base, ind.fmt)}</span>`;
    const band = b && !off ? `${fmtD(b.p10, ind.fmt)} … ${fmtD(b.p90, ind.fmt)}` : "";
    return `<tr class="${ind.illustrative ? "illus" : ""} ${off ? "off" : ""} ${look ? "look" : ""}" data-ind="${ind.id}">
      <td>${esc(ind.label)}${ind.illustrative ? ' <span class="tr" title="Illustrative: direction only, weak evidence">✎</span>' : ""}<div class="sim-dim">${esc(ind.unit)}${ind.baseline ? ` · baseline: ${esc(ind.baseline)}` : ""}</div></td>
      <td class="sim-d" style="--dc:${off ? "transparent" : deltaColor(rel)}">${cell}</td>
      <td class="sim-band">${band}</td>
      <td>${y && !off && v && Math.abs(v.delta) > 1e-9 ? `<button class="sim-btn sm" data-why="${ind.id}" data-tut="why">Why?</button>` : ""}</td></tr>`;
  }).join("");
  return `<table class="sim-dash"><thead><tr><th>Indicator</th><th>${G.view === "delta" ? "Δ vs baseline" : "Level"}</th><th>10–90% band</th><th></th></tr></thead><tbody>${rows}</tbody></table>${y ? "" : `<p class="sim-note">Advance once to compute 2026. At current policy every Δ is 0.</p>`}`;
}

function eventsHtml(y) {
  const evs = G.ctx.B.events.filter((e) => e.year === (y || 2026) && G.st.role === "pm");
  if (!evs.length) return "";
  return `<section class="sim-sec"><h3>Dated events ${y || 2026}</h3><ul class="sim-ev">${evs.map((e) => `<li>${esc(e.label)} <a href="${esc(e.url)}" target="_blank" rel="noopener">source</a></li>`).join("")}</ul></section>`;
}

function coverageHtml() {
  const A = G.st.mayor.avail;
  const row = (k, t) => `<li>${A[k] ? "✓" : "✗"} ${t}${A[k] ? "" : ` — <i>${esc(G.ctx.params.mayor_data.note)}</i>`}</li>`;
  return `<ul class="sim-ev"><li>✓ Population, households, starts pipeline, approvals lever (all 183 municipalities; province × share downscaling)</li>${row("dc", "Development charges (ON, BC DCCs, AB levies)")}${row("mtsa", "MTSA as-of-right (Ontario)")}${row("fiscal", "Property-tax / budget ledger (Oakville only: FIR 2024 + Town reports; backlog and CIP still assumed)")}</ul>`;
}

// ---------------------------------------------------------------- map (province / CMA delta lens)
function mapCtlHtml() {
  const opts = inds().filter((i) => ["pop", "npr_share", "starts", "gap_pbo", "price", "rent", "gdp", "health"].includes(i.id));
  return `<div class="sim-mapctl"><label>Colour the map by <select data-map="ind">${opts.map((i) => `<option value="${i.id}" ${G.mapInd === i.id ? "selected" : ""}>${esc(i.label)}</option>`).join("")}</select></label>
    <label><select data-map="geo"><option value="prov" ${G.mapGeo === "prov" ? "selected" : ""}>Provinces (% Δ)</option><option value="cma" ${G.mapGeo === "cma" ? "selected" : ""}>CMAs (Δ, share-downscaled)</option></select></label></div>
    <p class="sim-note">Blue = below baseline, grey = no difference, orange = above.</p>`;
}
function paintMap(y) {
  const { app, ctx, st } = G;
  if (!y || !G.mapInd) { app.setLens(null); return; }
  const w = app.w, n = w.grid.size, owner = w.raw.owner, states = w.raw.states;
  const values = new Array(n).fill(null);
  const id = G.mapInd;
  const ind = inds().find((i) => i.id === id);
  let max = 0;
  if (G.mapGeo === "prov") {
    const byP = {};
    for (const p of S.PROVS) { const v = S.indicator(ctx, st, id, p, y); byP[p] = ["price", "rent", "health", "npr_share"].includes(id) ? v.delta : v.pct ?? 0; }
    for (let c = 0; c < n; c++) { const s = states[owner[c]]; if (owner[c] >= 0 && s) { const v = byP[s.fips]; if (Number.isFinite(v)) { values[c] = v; max = Math.max(max, Math.abs(v)); } } }
  } else {
    for (const city of app.data.cities || []) {
      const d = S.downscale(ctx, st, id, "cma", city.id, y);
      if (!d) continue;
      const v = ["price", "rent", "health", "npr_share", "gdp"].includes(id) ? d.delta : d.delta;
      for (const cell of [...(city.footprint || []), city.cell]) if (cell != null && owner[cell] >= 0) { values[cell] = v; max = Math.max(max, Math.abs(v)); }
    }
  }
  max = max || 1;
  const unit = G.mapGeo === "prov" && !["price", "rent", "health", "npr_share"].includes(id) ? "% vs baseline" : ind.unit + " (Δ)";
  app.setLens({ id: `sim-${id}-${G.mapGeo}-${y}`, group: "sim", icon: "l-people", emoji: "🎲", scale: "linear", domain: [-max, max], ramp: DIV, higher_is: "neutral",
    source: "sim", format: "float", unit, values, name: `SIMULATED Δ ${ind.label}, ${y}`,
    description: `Model output, not an observation: difference from the official baseline (${ind.baseline || ""}) in ${y}. ${G.mapGeo === "cma" ? "CMA values are the province's Δ × the CMA's population share (downscaling)." : ""}` });
}

// ---------------------------------------------------------------- preview (branch forecast)
function previewHtml() {
  const P = G.preview;
  const id = P.id, ind = inds().find((i) => i.id === id);
  const cur = P.res.current.bands[id]["01"], pro = P.res.proposed.bands[id]["01"];
  const all = [...cur, ...pro].flatMap((b) => [b.p10, b.p90]);
  let lo = Math.min(0, ...all), hi = Math.max(0, ...all); if (hi - lo < 1e-9) { hi += 1; lo -= 1; }
  const W = 420, H = 150, x = (k) => 40 + (k * (W - 60)) / Math.max(1, cur.length - 1), yv = (v) => 10 + ((hi - v) * (H - 30)) / (hi - lo);
  const fan = (b, cls) => `<path class="${cls}" d="M${b.map((r, k) => `${x(k)},${yv(r.p90)}`).join("L")}L${[...b].reverse().map((r, k) => `${x(b.length - 1 - k)},${yv(r.p10)}`).join("L")}Z"/><path class="${cls}-l" d="M${b.map((r, k) => `${x(k)},${yv(r.p50)}`).join("L")}"/>`;
  return `<section class="sim-sec sim-preview"><h3>Preview: ${esc(ind.label)} to ${P.res.toYear} <select data-prevind>${inds().filter((i) => !i.illustrative).map((i) => `<option value="${i.id}" ${i.id === id ? "selected" : ""}>${esc(i.label)}</option>`).join("")}</select></h3>
    <svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Fan chart"><line x1="40" x2="${W - 20}" y1="${yv(0)}" y2="${yv(0)}" class="sim-zero"/>${fan(cur, "fan-cur")}${fan(pro, "fan-pro")}
      ${cur.map((r, k) => `<text x="${x(k)}" y="${H - 4}" class="sim-ax" text-anchor="middle">${r.y}</text>`).join("")}<text x="36" y="${yv(hi) + 8}" class="sim-ax" text-anchor="end">${fmtD(hi, ind.fmt)}</text><text x="36" y="${yv(lo)}" class="sim-ax" text-anchor="end">${fmtD(lo, ind.fmt)}</text></svg>
    <p class="sim-note"><span class="sw cur"></span> current policy · <span class="sw pro"></span> proposed (pending levers + picked policies). Shaded = 10–90% of ${P.res.current.n} draws${P.pols.length ? "; picked policies may fail to pass, under-deliver or be reversed, so their band is wider" : ""}.</p>
    ${pickerHtml(P.pols)}</section>`;
}
/** Policy picker inside the preview pane: pending cards for this role/place, with passage odds and in-force year. */
function pickerHtml(pols) {
  const list = PU.relevant(G).filter((p) => p.kind === "pending");
  if (!list.length) return "";
  return `<div class="pv-picker"><b>Proposed policies to include</b>${list.map((p) => { const pp = S.passProb(G.ctx, p);
    return `<label><input type="checkbox" data-pick="${esc(p.id)}" ${pols.includes(p.id) ? "checked" : ""}> <span class="pc-badge ${PU.juris(p).cls}">${PU.juris(p).label}</span> ${esc(p.title)} <span class="sim-dim">· ${Math.round(pp.p * 100)}% to pass · from ${S.inForceYear(p)}</span></label>`; }).join("")}</div>`;
}
function openPreview(id) {
  const { ctx, st } = G;
  const proposed = { ...G.pending };
  const ids = inds().map((i) => i.id);
  const pols = (G.prevPick || []).filter((pid) => !(st.policies || []).some((a) => a.id === pid));
  const res = S.branchPreview(ctx, st, proposed, { n: 64, years: 5, ids, policies: pols });
  const L = pols.flatMap((pid) => (ctx.polById[pid].levers_affected || []).map((i) => i.lever || i.channel));
  const auto = st.role === "pm" ? ([...Object.keys(proposed), ...L].some((k) => ["L1", "L2", "QC", "prog_units"].includes(k)) ? "gap_pbo" : L.includes("US") ? "gdp_pc" : "deficit") : "m_pledge";
  G.preview = { id: id || auto, res, pols };
  render();
  tutEvent("preview");
}

// ---------------------------------------------------------------- Why? panel
function openWhy(id) {
  const { ctx, st } = G;
  const y = st.year;
  const geo = st.role === "pm" ? "01" : st.muni;
  const ex = S.explain(ctx, st, id, geo, y);
  const lines = S.why(ctx, st, id, geo, y);
  const ind = inds().find((i) => i.id === id);
  const tor = S.tornado(ctx, st, id, geo, y);
  const all = ctx.P || [...ctx.params.params, ...ctx.params.mayor_params]; // all coefficients incl. engine-side + P2 world
  const pc = (cid) => all.find((x) => x.id === cid);
  const nm = (cid) => pc(cid)?.label || cid;
  dock(`<h2>Why? ${esc(ind.label)}, ${y}</h2>
    <p class="sim-why-lead">${esc(ex.headline)}</p>
    ${ex.causes.length ? `<h3>Main causes</h3><ul class="sim-why-causes">${ex.causes.map((c) => `<li>${esc(c.text)}${(c.coef || []).filter(pc).map((k) => " " + chip(pc(k).status, pc(k).url, k)).join("")}</li>`).join("")}</ul>` : ""}
    ${tor.length ? `<h3>What the answer depends on most</h3><p class="sim-note">Each assumption moved across its range, everything else unchanged.</p>
      <table class="sim-dash"><thead><tr><th>Assumption</th><th>Low end</th><th>High end</th></tr></thead><tbody>${tor.map((r) => `<tr><td>${esc(nm(r.id))} ${chip(r.status, pc(r.id)?.url, r.id)}</td><td>${fmtD(r.lo, ind.fmt)}</td><td>${fmtD(r.hi, ind.fmt)}</td></tr>`).join("")}</tbody></table>` : ""}
    <details class="sim-trace"><summary>Full trace (${lines.length} steps from the simulation's event log)</summary>
      <p class="sim-note">Every step cites the event IDs it comes from (SimGrammar causal-why-query).</p>
      <ol class="sim-why">${lines.map((l) => `<li style="margin-left:${l.depth * 14}px">${esc(l.text)} ${l.ids.map((i) => `<code class="sim-eid">#${i}</code>`).join(" ")}</li>`).join("")}</ol>
      ${(ex.depends || []).length ? `<p class="sim-note">Coefficient ids: ${ex.depends.map((d) => `${esc(d.name)} = <code>${esc(d.id)}</code>`).join("; ")}</p>` : ""}
    </details>`);
  document.querySelectorAll(".sim-dash tr.why-on").forEach((r) => r.classList.remove("why-on"));
  document.querySelector(`.sim-dash tr[data-ind="${id}"]`)?.classList.add("why-on");
  tutEvent("why");
}

/** UX §6.4 slop rule: research debris like "[verify]" never reaches user copy. */
const clean = (t) => String(t ?? "").replace(/\s*\[(?:verify|unverified|todo)[^\]]*\]/gi, "").replace(/\s+\)/g, ")").replace(/\(\s*\)\??/g, "");
// ---------------------------------------------------------------- modals
function modal(html, cls = "") {
  closeModal();
  const m = document.createElement("div");
  m.className = `sim-modal ${cls}`;
  m.innerHTML = `<div class="sim-modal-card" role="dialog" aria-modal="true"><button class="sim-x" data-close aria-label="Close">✕</button>${html}</div>`;
  m.addEventListener("click", (e) => {
    if (e.target === m || e.target.closest("[data-close]")) return closeModal();
    onClick(e);
  });
  m.addEventListener("input", onInput); m.addEventListener("change", onInput);
  document.body.appendChild(m);
  return m;
}
/** Why? docked beside the map (UX §14 #11), not a modal over it. */
function dock(html) {
  let d = document.getElementById("sim-why-dock");
  if (!d) { d = document.createElement("aside"); d.id = "sim-why-dock"; d.className = "sim-why-dock"; d.setAttribute("aria-label", "Why?"); document.body.appendChild(d);
    d.addEventListener("click", (e) => { if (e.target.closest("[data-close]")) return closeDock(); onClick(e); }); }
  d.innerHTML = `<button class="sim-x" data-close aria-label="Close">✕</button>${html}`;
  d.scrollTop = 0;
}
function closeDock() { document.getElementById("sim-why-dock")?.remove(); document.querySelectorAll(".sim-dash tr.why-on").forEach((r) => r.classList.remove("why-on")); }
function closeModal() { document.querySelectorAll(".sim-modal").forEach((m) => m.remove()); }

function renderPicker() {
  const { ctx } = G;
  const munis = Object.entries(ctx.B.municipalities).sort((a, b) => a[1].name.localeCompare(b[1].name));
  if (G.el) G.el.innerHTML = `<div class="sim-root"><header class="sim-head"><div><div class="sim-kicker">Play</div><h2>Choose a role</h2></div><div class="sim-head-btns"><button class="sim-btn" data-act="help">?</button><button class="sim-btn" data-act="exit">✕</button></div></header></div>`;
  modal(`<h2 data-tut="picker">Choose who you are</h2>
    <p class="sim-note">Prime Minister sets federal policy; a Mayor runs one town. No score, no elections: you explore trade-offs against official forecasts.</p>
    <div class="sim-roles">
      <div class="sim-role"><h3>🏛 Prime Minister</h3><p>8 federal levers, preset to current policy (Nov 2026). 15 annual turns, 2026→2040.</p><button class="sim-btn primary" data-role="pm">Play as Prime Minister</button> <button class="sim-btn sm" data-howto="pm">How to play</button></div>
      <div class="sim-role"><h3>🏘 Mayor</h3><p>Oakville is fully set up (33,000-homes pledge). Any of the 183 municipalities works; levers without public data are greyed out.</p>
        <select data-muni aria-label="Municipality">${munis.map(([id, m]) => `<option value="${id}" ${id === "3524001" ? "selected" : ""}>${esc(m.name)} (${esc(ctx.B.abbr[m.prov] || "")})</option>`).join("")}</select>
        <button class="sim-btn primary" data-role="mayor">Play as Mayor</button> <button class="sim-btn sm" data-howto="mayor">How to play</button></div>
    </div>
    <h3>Or one-click scenario presets</h3>
    <div class="sim-presets">${ctx.params.presets.map((p) => `<button class="sim-preset" data-preset="${p.id}"><b>${esc(p.label)}</b><span>${esc(clean(p.narrative[0]))}</span></button>`).join("")}</div>
`, "sim-picker");
}

function presetModal() {
  const { p, branch } = G.preset;
  const y = G.st.year;
  const rows = p.look_at.map((id) => {
    const ind = inds().find((i) => i.id === id);
    const a = val(id, y);
    const b = branch ? (G.st.role === "pm" ? S.indicator(G.ctx, branch, id, "01", y) : S.mayorIndicator(G.ctx, branch, id, y)) : null;
    const band = G.bands?.bands?.[id] ? Object.values(G.bands.bands[id])[0][y] : null;
    return `<tr><td>${esc(ind.label)}</td><td>${fmtD(a.delta, ind.fmt)}${band ? `<div class="sim-dim">${fmtD(band.p10, ind.fmt)} … ${fmtD(band.p90, ind.fmt)}</div>` : ""}</td>${branch ? `<td>${fmtD(b.delta, ind.fmt)}</td>` : ""}</tr>`;
  }).join("");
  modal(`<h2>${esc(p.label)}</h2><ol class="sim-story">${p.narrative.map((s) => `<li>${esc(clean(s))}</li>`).join("")}</ol>
    <h3>Look at (${y}, Δ vs baseline)</h3><table class="sim-dash"><thead><tr><th>Indicator</th><th>This run</th>${branch ? `<th>${esc(p.branch.label)}</th>` : ""}</tr></thead><tbody>${rows}</tbody></table>
    <p><button class="sim-btn primary" data-close>Explore</button> <button class="sim-btn" data-act="makemine">Make this my run</button></p>`, "sim-preset-modal");
}

function report() {
  const { st } = G;
  const y = st.year;
  if (y < st.start) return G.app.ui.toast?.("Nothing to report yet: end at least one turn.");
  const rows = inds().map((ind) => {
    const v = val(ind.id, y), b = G.bands?.bands?.[ind.id] ? Object.values(G.bands.bands[ind.id])[0][y] : null;
    return `<tr class="${ind.illustrative ? "illus" : ""}"><td>${esc(ind.label)}</td><td>${fmt(v.base, ind.fmt)}</td><td style="--dc:${deltaColor(v.base ? v.delta / (Math.abs(v.base) * 0.02) : v.delta)}" class="sim-d">${fmtD(v.delta, ind.fmt)}</td><td>${b ? `${fmtD(b.p10, ind.fmt)} … ${fmtD(b.p90, ind.fmt)}` : ""}</td></tr>`;
  }).join("");
  modal(`<h2>Report card, ${y}</h2><p class="sim-note">Deltas vs the official baseline with 10–90% bands. Not a score, not an election.</p>
    <table class="sim-dash"><thead><tr><th>Indicator</th><th>Baseline</th><th>Δ</th><th>Band</th></tr></thead><tbody>${rows}</tbody></table>
    <p><button class="sim-btn" data-close>Close</button> <button class="sim-btn" data-act="newrun">New run</button></p>`, "sim-report");
}

function helpMenu() {
  modal(`<h2>Help</h2><div class="sim-menu">
    <button class="sim-btn" data-act="tutorial">Replay tutorial</button>
    <button class="sim-btn" data-howto="pm">How to play: Prime Minister</button>
    <button class="sim-btn" data-howto="mayor">How to play: Mayor</button>
    <button class="sim-btn" data-act="glossary">Glossary</button>
    <button class="sim-btn" data-act="coefs">Coefficient table</button>
    <button class="sim-btn" data-act="picker">Choose another role / preset</button></div>`);
}

const MODULE = { C1: "population", C2: "housing", C3: "economy", C4: "federal budget", C5: "health (illustrative)", C6: "crime (illustrative)", H: "town (Mayor)" };
/** SimGrammar mechanic ids → readable words (the id stays in the glossary link). */
const mechName = (m) => String(m || "").replace(/-/g, " ").replace(/^./, (c) => c.toUpperCase()).replace(/\brci\b/i, "RCI");

const HOWTO = {
  pm: `<h2>How to play: Prime Minister (federal)</h2><ul>
    <li><b>Goal:</b> none scored. Explore trade-offs between housing, population, the economy and the deficit. Optional self-set targets: close the PBO housing gap by 2035, keep deficit-to-GDP declining, or NPR at 5%.</li>
    <li><b>Levers:</b> L1–L8 (PR admissions, temporary-resident arrivals, federal housing $, FTHB GST rebate, counter-tariffs, defence path, CHT escalator, operating-balance target) plus the US tariff scenario, which is external, not a lever.</li>
    <li><b>Indicators:</b> population, NPR share, starts, housing gap (PBO and CMHC), price/rent Δ, real GDP and per person, unemployment, deficit and debt, plus illustrative health access and CSI trend.</li>
    <li><b>Turn:</b> 1 year, 2026→2040, 15 turns. Lever changes are pending until you end the turn; preview them first.</li>
    <li><b>End:</b> reaching 2040, or “End run”. The end screen is a report card of deltas vs baseline with bands.</li></ul>`,
  mayor: `<h2>How to play: Mayor</h2><ul>
    <li><b>Goal:</b> none scored. In Oakville (CSD 3524001) the reference line is the <b>33,000-homes-by-2031 pledge</b>.</li>
    <li><b>Levers:</b> DC multiplier, residential tax rate, approvals throughput, MTSA as-of-right density, capital spending, Affordable Housing CIP grants.</li>
    <li><b>Indicators:</b> homes started since 2023 vs pledge, starts, population, households, average residential tax bill, DC reserve, infrastructure backlog.</li>
    <li><b>Any municipality:</b> population, households, the starts pipeline and the approvals lever work everywhere (province × share downscaling). Fiscal and DC levers unlock only where data exists; the rest are greyed out with “no comparable public data for this province”.</li>
    <li><b>Turn:</b> 1 year, 2026→2035. <b>End:</b> 2035 or “End run”: a report card of deltas vs baseline.</li></ul>`,
};

function openGlossary() {
  const { ctx, glossary: g } = G;
  const reg = [...ctx.params.levers.pm, ...ctx.params.levers.mayor].map((l) => `<li><b>${esc(l.label)}</b> (${esc(l.unit || "choice")}) — ${esc(l.note || "")} <span class="sim-mech">${esc(mechName(l.mechanic))}</span></li>`).join("");
  const coefs = [...ctx.params.params, ...ctx.params.mayor_params].map((p) => `<li><b>${esc(p.label || p.id)}</b> (${p.status === "SOURCED" ? "sourced" : "assumed"}) — ${esc(p.note)} <span class="sim-dim"><code>${esc(p.id)}</code></span></li>`).join("");
  const indl = [...ctx.params.indicators.pm, ...ctx.params.indicators.mayor].map((i) => `<li><b>${esc(i.label)}</b> — ${esc(i.unit)}${i.baseline ? `; baseline ${esc(i.baseline)}` : ""}</li>`).join("");
  modal(`<h2>Glossary</h2>
    <p><b>SOURCED</b>: ${esc(ctx.params.status_defs.SOURCED)} <b>ASSUMED</b>: ${esc(ctx.params.status_defs.ASSUMED)} <b>Baseline</b>: ${esc(ctx.params.status_defs.baseline)}</p>
    <h3>Levers</h3><ul class="sim-gl">${reg}</ul><h3>Indicators</h3><ul class="sim-gl">${indl}</ul><h3>Assumptions (coefficients)</h3><ul class="sim-gl">${coefs}</ul>
    <h3>Game mechanics (SimGrammar)</h3><ul class="sim-gl">${g.mechanics.map((m) => `<li id="mech-${esc(m.id)}"><b><a href="${esc(m.url)}" target="_blank" rel="noopener">${esc(mechName(m.id))}</a></b> — ${esc(m.summary)}</li>`).join("")}</ul>
    <h3>Adopted bets</h3><ul class="sim-gl">${g.opportunities.map((m) => `<li><b><a href="${esc(m.url)}" target="_blank" rel="noopener">${esc(m.id)}</a></b> — ${esc(m.summary)}</li>`).join("")}</ul>
    <p class="sim-attr">${esc(g.attribution)} — <a href="https://simgrammar.com" target="_blank" rel="noopener">simgrammar.com</a> · <a href="${esc(g.license_url)}" target="_blank" rel="noopener">CC BY 4.0</a> · dataset_sha256 <code>${esc(g.dataset_sha256)}</code> (contract ${esc(g.contract_version)}).</p>`, "sim-gloss");
}

function openCoefs(focus) {
  const { ctx } = G;
  const rows = [...ctx.params.params, ...ctx.params.mayor_params].map((p) => `<tr id="coef-${esc(p.id)}" class="${p.id === focus ? "look" : ""}"><td>${esc(p.label || p.id)}<div class="sim-dim"><code>${esc(p.id)}</code> · ${esc(MODULE[p.module] || p.module)}</div></td><td>${esc(p.value)} ${esc(p.unit)}</td><td>${esc(p.range[0])} … ${esc(p.range[1])}</td><td>${chip(p.status, p.url, p.id)}</td><td>${esc(p.note)}${p.url && !p.url.startsWith("research/") ? ` <a href="${esc(p.url)}" target="_blank" rel="noopener">source</a>` : " (spec)"}</td></tr>`).join("");
  modal(`<h2>Forecast — educational, not a prediction</h2>
    <ul class="sim-gl"><li>Default view = deltas vs official baseline; levels one click away with the baseline beside them.</li><li>Every number carries provenance: SOURCED / ASSUMED chips open the citation.</li><li>“Why?” answers come from the sim's own event log, never free text.</li><li>No approval ratings, elections or voter happiness. Neutral lever names.</li><li>Health and crime are illustrative (hatched); their causal levers are disabled.</li></ul>
    <h3>Coefficient table</h3><div class="sim-scroll"><table class="sim-dash sim-coefs"><thead><tr><th>Assumption</th><th>Value</th><th>Range</th><th>Status</th><th>Note / source</th></tr></thead><tbody>${rows}</tbody></table></div>`, "sim-coefs-modal");
  if (focus) document.getElementById(`coef-${focus}`)?.scrollIntoView({ block: "center" });
}

// ---------------------------------------------------------------- tutorial (§J1)
const TUT = [
  { sel: "[data-tut=picker]", text: "Choose who you are. Prime Minister sets federal policy; a Mayor runs one town.", done: "role" },
  { sel: "[data-tut=brief]", text: "This is your starting briefing: where Canada stands today and what the official forecasts expect. Every number links to its source.", done: null },
  { sel: "[data-tut=lever1]", text: "Levers are the policies you control. Try moving permanent-resident admissions.", done: "lever" },
  { sel: "[data-tut=preview]", text: "Before you commit, preview the next 5 years. The shaded band shows the range of plausible outcomes.", done: "preview" },
  { sel: "[data-tut=turn]", text: "End the turn to advance one year.", done: "turn" },
  { sel: "[data-tut=why]", text: "Something changed. Ask why: the answer is traced from the simulation's own log, step by step.", done: "why" },
  { sel: "[data-tut=toggle]", text: "Colours show the difference from the official forecast (Budget 2026, PBO, StatCan). Grey means no difference.", done: "toggle" },
];
function startTutorial() {
  if (!G) return;
  G.tut = { k: 0, sandbox: true };
  if (G.st) { closeModal(); renderPicker(); }
  showTut();
}
function endTutorial(done = true) {
  document.getElementById("sim-coach")?.remove();
  if (!G?.tut) return;
  const sandbox = G.tut.sandbox;
  G.tut = null;
  if (done) localStorage.setItem(TUT_KEY, "1");
  if (sandbox && done && G.st) { const r = G.st.role, m = G.st.muni; startRun(r, m); } // the tutorial run is a sandbox: discard it
}
function showTut() {
  document.getElementById("sim-coach")?.remove();
  if (!G?.tut) return;
  const step = TUT[G.tut.k];
  if (!step) return endTutorial(true);
  const target = document.querySelector(step.sel);
  const c = document.createElement("div");
  c.id = "sim-coach"; c.setAttribute("role", "dialog"); c.setAttribute("aria-label", "Tutorial");
  c.innerHTML = `<div class="sim-coach-n">Tutorial ${G.tut.k + 1} / ${TUT.length}</div><p>${esc(step.text)}</p>
    <div><button class="sim-btn sm" data-tut-skip>Skip tutorial</button> <button class="sim-btn sm primary" data-tut-next>Next</button></div>`;
  document.body.appendChild(c);
  document.querySelectorAll(".sim-tut-hl").forEach((e) => e.classList.remove("sim-tut-hl"));
  if (target) {
    target.classList.add("sim-tut-hl");
    target.scrollIntoView?.({ block: "nearest" });
    const r = target.getBoundingClientRect();
    const left = Math.min(innerWidth - 330, Math.max(8, r.right + 12 > innerWidth - 320 ? r.left : r.right + 12));
    c.style.left = left + "px"; c.style.top = Math.min(innerHeight - 160, Math.max(50, r.top)) + "px";
  } else { c.style.left = "50%"; c.style.top = "40%"; }
  c.onclick = (e) => {
    if (e.target.closest("[data-tut-skip]")) return endTutorial(true);
    if (e.target.closest("[data-tut-next]")) advanceTut();
  };
}
function advanceTut() {
  if (!G?.tut) return;
  G.tut.k++;
  // keep the UI in the state the next coach mark points at
  const step = TUT[G.tut.k];
  if (step && !G.st) startRun("pm");
  if (step?.done === "why" && G.st && G.st.year < G.st.start) endTurn();
  setTimeout(showTut, 30);
}
function tutEvent(kind) { if (G?.tut && TUT[G.tut.k]?.done === kind) advanceTut(); else if (G?.tut) setTimeout(showTut, 30); }

// ---------------------------------------------------------------- events
function onClick(e) {
  if (!G) return;
  if (e.target.closest("[data-pick],.pc-pick")) return; // checkbox: handled on change
  const t = e.target.closest("[data-act],[data-role],[data-preset],[data-why],[data-view],[data-howto],[data-mech],[data-coef],[data-cardinfo],[data-card],[data-world],[data-pcard],[data-ptarget],[data-pundo],[data-pwhy]");
  if (!t) return;
  if (t.dataset.world) { const v = +t.dataset.v; if (v === G.st.levers[t.dataset.world]) delete G.pending[t.dataset.world]; else G.pending[t.dataset.world] = v; return render(); }
  if (t.dataset.cardinfo) { const pol = G.ctx.polById[t.dataset.cardinfo]; return pol && modal(PU.cardDetailHtml(G, pol), "sim-card-modal"); }
  if (t.dataset.card) { const pol = G.ctx.polById[t.dataset.card]; G.sel = G.sel === pol.id ? null : pol.id; return render(); }
  if (t.dataset.coef != null) { e.preventDefault(); return openCoefs(t.dataset.coef); }
  if (t.dataset.mech) { openGlossary(); document.getElementById(`mech-${t.dataset.mech}`)?.scrollIntoView({ block: "center" }); return; }
  if (t.dataset.role) {
    const muni = document.querySelector("[data-muni]")?.value || "3524001";
    closeModal(); return startRun(t.dataset.role, t.dataset.role === "mayor" ? muni : null);
  }
  if (t.dataset.preset) { closeModal(); return runPreset(G.ctx.params.presets.find((p) => p.id === t.dataset.preset)); }
  if (t.dataset.why) return openWhy(t.dataset.why);
  if (t.dataset.pcard) return pickCard(t.dataset.pcard);
  if (t.dataset.ptarget) return pickTarget(t.dataset.ptarget);
  if (t.dataset.pundo) return undoPlaced(t.dataset.pundo);
  if (t.dataset.pwhy) return placeWhy(t.dataset.pwhy);
  if (t.dataset.view) { G.view = t.dataset.view; render(); return tutEvent("toggle"); }
  if (t.dataset.howto) return modal(HOWTO[t.dataset.howto], "sim-howto");
  switch (t.dataset.act) {
    case "turn": return endTurn();
    case "place": return commitPlace();
    case "pcancel": return pickCard(null);
    case "table": return tableSelected();
    case "scorecard": return modal(PU.scorecardHtml(G), "sim-score-modal");
    case "preview": return openPreview();
    case "report": return report();
    case "exit": return G.app.setMode(null);
    case "help": return helpMenu();
    case "tutorial": closeModal(); return startTutorial();
    case "glossary": return openGlossary();
    case "coefs": return openCoefs();
    case "picker": closeModal(); G.st = null; return renderPicker();
    case "presetinfo": return presetModal();
    case "newrun": closeModal(); return startRun(G.st.role, G.st.muni);
    case "makemine": { closeModal(); const p = G.preset?.p; if (p) { startRun(p.role, p.muni || null, p); } return; }
  }
}
function tableSelected() {
  const { ctx, st } = G, p = ctx.polById[G.sel];
  if (!p) return;
  const r = S.applyPolicy(ctx, st, p.id);
  G.tabled[p.id] = Math.max(st.year, st.start - 1);
  if (r.effect === "none") G.app.ui.toast?.(`${p.title}: ${r.reason}`);
  G.sel = null; G.preview = null;
  render();
}
function onInput(e) {
  const t = e.target;
  if (!G) return;
  if (t.dataset.pmult != null && G.place) {
    G.place.mult = +t.value;
    const o = document.getElementById("pc-mult-o"); if (o) o.textContent = `× ${G.place.mult.toFixed(2)}`;
    if (e.type === "change") render(); else G.app.requestDraw?.();
    return;
  }
  if (t.dataset.lever) {
    const l = [...levers(), G.ctx.params.levers.external, ...(G.ctx.params.levers.world || [])].find((x) => x.id === t.dataset.lever);
    const v = l.kind === "range" ? +t.value : t.value;
    if (e.type === "input" && l.kind === "range") { const o = t.parentElement.querySelector("output"); if (o) o.textContent = fmt(v, l.max >= 1000 ? "int" : "f1") + (l.unit ? " " + l.unit : ""); return; }
    if (v === G.st.levers[l.id]) delete G.pending[l.id]; else G.pending[l.id] = v;
    render();
    return tutEvent("lever");
  }
  if (t.dataset.map) { if (t.dataset.map === "ind") G.mapInd = t.value; else G.mapGeo = t.value; return paintMap(G.st.year >= G.st.start ? G.st.year : null); }
  if (t.dataset.prevind != null) { G.preview.id = t.value; render(); }
  if (t.dataset.pick && e.type === "change") {
    const id = t.dataset.pick; G.prevPick = t.checked ? [...new Set([...G.prevPick, id])] : G.prevPick.filter((x) => x !== id);
    if (G.preview) openPreview(G.preview.id); else render();
  }
}


// ---------------------------------------------------------------- Mayor: place a policy on the map (place.js, UX J3)
// One card at a time: pick a card → valid real sites light up (others dimmed) → hover/click a site for a preview band →
// one primary action places the by-law (undo until the turn ends). Placed by-laws enter the engine as policy objects.
function placeOn(muni) {
  G.place = { muni, sites: null, card: null, hover: null, sel: null, mult: 0.8, placed: [], n: 0, prevMax: G.app.cam?.maxScale ?? null };
  G.placeOverlayOff = G.app.registerOverlay?.(PL.overlay(placeView)) || null;
  PL.loadSites(muni).then((s) => { if (G?.place?.muni === muni) { G.place.sites = s; if (G.st) render(); } });
}
function placeOff() {
  if (!G) return;
  placeMode(false);
  G.placeOverlayOff?.(); G.placeOverlayOff = null;
  if (G.place?.prevMax != null && G.app.cam) G.app.cam.maxScale = G.place.prevMax;
  G.place = null;
}
function placedPols() { return (G.place?.placed || []).map((x) => x.pol); }
function rebuildCtx() { G.ctx = PL.withPlaced(G.baseCtx, placedPols()); }
function placeTargets() { const P = G.place; return P?.card ? PL.targets(G.ctx, G.st, P.sites, P.card) : []; }
function draftPlacement(target = G.place.sel) {
  const P = G.place, y = Math.max(G.st.year, G.st.start - 1);
  return { id: `place-${P.n + 1}-${P.card}-${target}-${y + 1}`, card: P.card, target, year: y, ...(P.card === "dc" ? { mult: P.mult } : {}) };
}
function bandTxt(e) {
  if (e.blocked) return e.blocked;
  const u = (v) => `${v >= 0 ? "+" : "−"}${Math.round(Math.abs(v)).toLocaleString("en-CA")}`;
  return `${u(e.extra)} homes/yr (range ${u(e.lo)} to ${u(e.hi)})`;
}
function placeView() {
  const P = G?.place;
  if (!P || !G.st) return null;
  const list = placeTargets();
  let ghost = null;
  const gid = P.sel || P.hover, gt = gid && list.find((t) => t.id === gid);
  if (gt) ghost = gt.blocked ? `${gt.name} · not yours to zone` : `${gt.name} · ${bandTxt(PL.effect(G.ctx, G.st, P.sites, draftPlacement(gt.id))).replace(/ \(range.*$/, "")}`;
  const pols = placedPols().map((p, i) => {
    const t = PL.targets(G.ctx, G.st, P.sites, p.place.card).find((x) => x.id === p.place.target);
    return Object.assign(Object.create(p), { _tgt: t ? (t.kind === "town" && !t.ring ? { ...t, ring: null } : t) : null, _no: G.place.placed[i].no });
  });
  return { st: G.st, sites: P.sites, placing: P.card ? { card: P.card, targets: list, hover: P.hover, sel: P.sel, ghost } : null,
    pols, built: PL.builtByPlacement(G.ctx, G.st, placedPols()) };
}
function pickCard(id) {
  const P = G.place;
  if (!P) return;
  P.card = id && P.card !== id ? id : null; P.sel = null; P.hover = null;
  if (P.card) { const c = PL.card(P.card), b = PL.cardBlocked(G.st, P.sites, c); if (b) { G.app.ui?.toast?.(b); P.card = null; } }
  placeMode(!!P.card);
  if (P.card) flyToTown();
  render();
}
function pickTarget(id) {
  const P = G.place, t = placeTargets().find((x) => x.id === id);
  if (!t) return;
  if (t.blocked) { G.app.ui?.toast?.(t.blocked); return; }
  P.sel = P.sel === id ? null : id;
  render();
}
function commitPlace() {
  const P = G.place;
  if (!P?.card || !P.sel) return;
  const pl = draftPlacement();
  const pol = PL.toPolicy(G.baseCtx, G.st, P.sites, pl);
  if (pol.effect.blocked) { G.app.ui?.toast?.(pol.effect.blocked); return; }
  P.n += 1;
  P.placed.push({ pol, no: `By-law ${PL.bylawNo(pl, P.n)}`, turn: pl.year });
  rebuildCtx();
  const r = S.applyPolicy(G.ctx, G.st, pol.id);
  if (r.error) G.app.ui?.toast?.(r.reason);
  const t = placeTargets().find((x) => x.id === pl.target);
  if (t) PU.ripple?.(G.app, t.xy[0], t.xy[1]);
  P.card = null; P.sel = null; P.hover = null; placeMode(false);
  G.preview = null;
  render();
}
function undoPlaced(id) {
  const P = G.place, k = P?.placed.findIndex((x) => x.pol.id === id);
  if (k == null || k < 0) return;
  if (P.placed[k].turn !== Math.max(G.st.year, G.st.start - 1)) return; // only this turn's placements can be undone
  S.removePolicy(G.st, id);
  P.placed.splice(k, 1);
  if (k === P.placed.length) P.n -= 1; // the newest by-law number is free again
  rebuildCtx();
  render();
}
function placeWhy(id) {
  const x = G.place?.placed.find((q) => q.pol.id === id);
  if (!x) return;
  const p = x.pol, e = p.effect, st = G.st, y = Math.max(st.year, st.start);
  const built = PL.builtByPlacement(G.ctx, st, placedPols())[id] || 0;
  const ex = st.year >= st.start ? S.explain(G.ctx, st, "m_starts", st.muni, st.year) : null;
  const mine = ex?.causes.find((c) => c.lever === id);
  const pc = (cid) => [...G.ctx.params.params, ...G.ctx.params.mayor_params].find((q) => q.id === cid);
  dock(`<h2>Why here? ${esc(x.no)}</h2>
    <p class="sim-why-lead">${esc(p.title.replace(/^Your by-law: /, ""))}. In force ${e.inForce}, full effect ${e.full}. ${st.year >= st.start ? `Homes started here so far: <b>${Math.round(built).toLocaleString("en-CA")}</b> (simulated, vs current pace).` : "Advance a year to see it work."}</p>
    ${mine ? `<p>${esc(mine.text)}</p>` : ""}
    <h3>How big, and why</h3><ul class="sim-why-causes">${e.basis.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>
    <p>At full effect: <b>${esc(bandTxt(e))}</b>${e.dcRev != null ? `; Town DC revenue ${e.dcRev >= 0 ? "+" : "−"}$${Math.abs(e.dcRev).toFixed(1)}M/yr before the starts response` : ""}.</p>
    <p class="sim-note">Modelled as ${e.lever === "M1" ? "a change to the Town's development charge weighted by this area's share of starts" : "extra starts entering through the approvals channel (the same route the Province's Oakville GO TOC card uses)"}; the engine still caps all Town levers together at ${pc("m_cap")?.value ?? 1.5}× trend starts.</p>
    <h3>Assumptions it leans on</h3><ul class="sim-why-causes">${[...new Set(e.params)].map((k) => pc(k)).filter(Boolean).map((q) => `<li>${esc(q.label)} = ${esc(q.value)} (${esc(q.range[0])}–${esc(q.range[1])}) ${chip(q.status, q.url, q.id)}</li>`).join("")}</ul>
    ${G.place.sites ? `<p class="sim-note">Sites: ${G.place.sites.sources.map((s) => `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.label)}</a>`).join(" · ")}</p>` : ""}`);
  void y;
}
function placeHtml() {
  const P = G.place;
  if (!P) return "";
  const st = G.st, y = Math.max(st.year, st.start - 1);
  const cards = PL.CARDS.map((c) => {
    const b = PL.cardBlocked(st, P.sites, c);
    return `<button class="pc-tool ${P.card === c.id ? "on" : ""}" data-pcard="${c.id}" ${b ? `disabled title="${esc(b)}"` : `title="${esc(c.what)}"`} aria-pressed="${P.card === c.id}">
      <span class="pc-tool-i" aria-hidden="true">${c.icon}</span><span class="pc-tool-t">${esc(c.title)}</span></button>`;
  }).join("");
  let body = "";
  if (P.card) {
    const c = PL.card(P.card), list = placeTargets();
    const t = P.sel && list.find((x) => x.id === P.sel);
    body = `<div class="pc-place">
      <div class="pc-badge">${esc(c.badge)}</div>
      <p class="sim-note">${esc(c.what)} <span class="sim-dim">${esc(c.law)}</span></p>
      ${c.dial ? `<label class="pc-dial">Town DC in the zone <input type="range" min="0.5" max="1.5" step="0.05" value="${P.mult}" data-pmult> <output id="pc-mult-o">× ${P.mult.toFixed(2)}</output></label>` : ""}
      ${t ? (() => { const e = PL.effect(G.ctx, st, P.sites, draftPlacement()); return `<div class="pc-preview" data-ptarget-sel="${esc(t.id)}">
          <div class="pc-prev-h">${esc(t.name)}</div>
          <div class="pc-prev-band">${esc(bandTxt(e))} <span class="sim-chip asm" title="Model estimate built on ASSUMED take-up rates">ESTIMATE</span></div>
          <div class="sim-note">By-law passes ${y + 1}; first starts ${e.inForce + (P.card === "dc" ? 0 : 1)}; full effect ${e.full}.${e.dcRev != null ? ` Town DC revenue ${e.dcRev >= 0 ? "+" : "−"}$${Math.abs(e.dcRev).toFixed(1)}M/yr before the starts response.` : ""}</div>
          <ul class="pc-basis">${e.basis.map((b) => `<li>${esc(b)}</li>`).join("")}</ul></div>`; })()
        : `<p class="pc-hint">${P.sites ? "Pick a highlighted place on the map, or here:" : `No site data for ${esc(st.mayor.name)}: the by-law covers the whole town.`}</p>`}
      <div class="pc-targets">${list.map((x) => `<button class="sim-btn sm ${P.sel === x.id ? "on" : ""}" data-ptarget="${esc(x.id)}" ${x.blocked ? `title="${esc(x.blocked)}" aria-disabled="true"` : ""}>${esc(x.name.replace(/ \(.*\)$/, ""))}${x.blocked ? " ⨯" : ""}</button>`).join("")}</div>
      <div class="pc-actions"><button class="sim-btn sm" data-act="pcancel">Cancel</button></div>
    </div>`;
  }
  const placed = P.placed.length ? `<ul class="pc-placed">${P.placed.map((x) => {
    const e = x.pol.effect, cur = x.turn === y;
    return `<li><span class="pc-no">${esc(x.no)}</span> ${esc(x.pol.title.replace(/^Your by-law: /, ""))}
      <div class="sim-note">${esc(bandTxt(e))} at full effect · ${st.year >= e.inForce ? `in force since ${e.inForce}` : `in force ${e.inForce}`}</div>
      <span class="pc-li-btns"><button class="sim-btn sm" data-pwhy="${esc(x.pol.id)}">Why here?</button>${cur ? ` <button class="sim-btn sm" data-pundo="${esc(x.pol.id)}">Undo</button>` : ""}</span></li>`; }).join("")}</ul>` : "";
  return `<section class="sim-sec pc-sec" data-tut="place"><h3>Place a policy <span class="sim-dim">${P.sites ? "real Oakville sites" : "whole town"}</span></h3>
    <div class="pc-tools">${cards}</div>${body}${placed}</section>`;
}
// map interaction while a card is in hand: hover → ghost preview, click → select (a drag still pans the map)
let PM = null;
function placeMode(on) {
  const cv = document.getElementById("map");
  if (!cv) return;
  if (on && !PM) {
    const st = { down: null };
    const xy = (e) => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
    const over = (e) => (e.target === cv ? PL.hit(G.app.cam, placeTargets(), ...xy(e)) : null);
    const move = (e) => { if (!G?.place?.card) return; const t = over(e), id = t?.id || null;
      cv.style.cursor = t ? (t.blocked ? "not-allowed" : "pointer") : "";
      // the atlas hover tooltip is noise while a card is in hand: keep it for places that aren't targets
      if (t && !st.down && !e.buttons) { e.stopPropagation(); if (!st.hid) { cv.dispatchEvent(new PointerEvent("pointerleave")); st.hid = true; } } else st.hid = false;
      if (id !== G.place.hover) { G.place.hover = id; G.app.requestDraw?.(); } };
    const down = (e) => { const t = over(e); st.down = t ? { id: t.id, x: e.clientX, y: e.clientY } : null; };
    const up = (e) => { const d = st.down; st.down = null; if (!d || !G?.place?.card) return;
      if (Math.hypot(e.clientX - d.x, e.clientY - d.y) > 5) return; const t = over(e);
      if (t && t.id === d.id) { e.stopPropagation(); cv.dispatchEvent(new PointerEvent("pointercancel", { pointerId: e.pointerId, bubbles: true })); pickTarget(t.id); setTimeout(() => cv.dispatchEvent(new PointerEvent("pointerleave")), 0); } };
    document.addEventListener("pointermove", move, true); document.addEventListener("pointerdown", down, true); document.addEventListener("pointerup", up, true);
    PM = () => { document.removeEventListener("pointermove", move, true); document.removeEventListener("pointerdown", down, true); document.removeEventListener("pointerup", up, true); cv.style.cursor = ""; };
  } else if (!on && PM) { PM(); PM = null; }
  G?.app?.requestDraw?.();
}
/** Frame the Town (real boundary) in the map area right of the dock; allow street-level zoom while placing. */
function flyToTown() {
  const app = G.app, cam = app.cam, P = G.place;
  if (!cam || !app.flyTo) return;
  const ring = P.sites?.town?.ring;
  if (!ring) return flyToMuni(G.st.muni);
  const xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const dockW = G.el?.getBoundingClientRect?.().width || 0, w = Math.max(200, cam.w - dockW), h = cam.h;
  const s = Math.min((w * 0.7) / (x1 - x0), (h * 0.7) / (y1 - y0));
  if (cam.maxScale < s) cam.maxScale = Math.max(s * 1.6, cam.maxScale);
  app.flyTo((x0 + x1) / 2 - dockW / 2 / s, (y0 + y1) / 2, s, 900);
  G.flew = true;
}
