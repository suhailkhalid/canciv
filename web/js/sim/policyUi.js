// Play UI for P1 policy objects (research/UX_SPEC.md §4 J2, §8, §12): policy cards with jurisdiction badge, stage track
// with passage odds, Royal Assent stamp, in-force countdown, ripple on landing, timeline ribbon, promised-vs-delivered
// scorecard (dotted promise / solid actual) and a plain-language stage primer. Pure render helpers + small DOM effects;
// state lives in ui.js's G (G.sel = selected card id, G.tabled = {id: year tabled}, G.prevPick = ids in preview).
import * as S from "./engine.js";

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const pct = (p) => `${Math.round(p * 100)}%`;

// ---------------------------------------------------------------- jurisdiction + instrument
export function juris(p) {
  const j = String(p.jurisdiction);
  if (j === "federal") return { cls: "fed", label: "FED", name: "Federal (Ottawa)" };
  if (/^\d{2}$/.test(j)) return { cls: "prov", label: "PROV", name: { 35: "Ontario", 24: "Québec", 48: "Alberta", 59: "British Columbia" }[j] || "Provincial" };
  return { cls: "muni", label: "MUNI", name: { 3524001: "Oakville", 2466023: "Montréal", 4806016: "Calgary" }[j] || "Municipal" };
}
const ICON = { bill: "📜", plan: "🗓", budget: "💰", regulation: "⚖", program: "🏗", agreement: "🤝", bylaw: "🏛" };
const INST = { bill: "Bill", plan: "Plan", budget: "Budget", regulation: "Regulation", program: "Program", agreement: "Agreement", bylaw: "By-law" };

// ---------------------------------------------------------------- stage tracks (LEGISinfo names)
const FED = [["introduced", "Introduced"], ["2nd", "2nd reading"], ["committee", "Committee"], ["3rd", "3rd reading"], ["senate", "Senate"], ["assent", "Royal Assent"], ["in_force", "In force"]];
const PROV = [["introduced", "Introduced"], ["2nd", "2nd reading"], ["committee", "Committee"], ["3rd", "3rd reading"], ["assent", "Royal Assent"], ["in_force", "In force"]];
const MUNI = [["announced", "Staff report"], ["introduced", "Tabled"], ["assent", "Council vote"], ["in_force", "In force"]];
const NOVOTE = [["announced", "Announced"], ["in_force", "In force"]];
export function track(p) {
  const j = juris(p).cls;
  if (["plan", "regulation", "agreement"].includes(p.instrument) || (p.instrument === "program" && p.kind !== "pending")) return { steps: NOVOTE, note: "Plans, regulations and agreements don't need a vote: announced, then in force." };
  if (j === "muni") return { steps: MUNI, note: "Council: staff report, budget or by-law tabled, council vote, in force." };
  if (j === "prov") return { steps: PROV, note: "Provinces have one chamber: no Senate stage." };
  return { steps: FED, note: "Federal bills pass both the House of Commons and the Senate, then get Royal Assent." };
}
function stageIndex(steps, stage) {
  const order = ["announced", "introduced", "2nd", "committee", "3rd", "senate", "assent", "in_force"];
  if (stage === "repealed" || stage === "died") return steps.length - 1;
  let k = -1; const r = order.indexOf(stage);
  steps.forEach(([s], i) => { if (order.indexOf(s) <= r) k = i; });
  return k;
}
/** Where the card is in the sim: real stage at the start, then one segment per turn after tabling until assent in the in-force year. */
export function simStage(G, p) {
  const t = G.tabled?.[p.id], tr = track(p), k0 = stageIndex(tr.steps, p.stage), y = Math.max(G.st.year, G.st.start - 1);
  if (t == null || ["assent", "in_force", "repealed", "died"].includes(p.stage)) return { k: k0, tr };
  const a = G.st.policies?.find((x) => x.id === p.id)?.draw, inF = a?.inForce ?? S.inForceYear(p);
  const kA = tr.steps.findIndex(([s]) => s === "assent"), last = tr.steps.length - 1, kEnd = kA >= 0 ? kA : last;
  if (y >= inF) return { k: last, tr };
  const span = Math.max(1, inF - 1 - t), prog = Math.min(1, Math.max(0, (y - t) / span));
  return { k: Math.min(kEnd, Math.round(k0 + (kEnd - k0) * prog)), tr };
}
function stepOdds(G, p, k) {
  // odds of eventually passing from each step onward (sourced table for federal bills; otherwise the policy's own p)
  const base = S.passProb(G.ctx, p), T = G.ctx.pol?.base_rates?.federal_gov_bill?.majority?.by_stage;
  const s = track(p).steps[k]?.[0];
  if (track(p).steps === FED && T && T[s] && !p.passage_prob_by_stage?.modifier) return T[s].p;
  if (["assent", "in_force"].includes(s)) return 1;
  return base.p;
}
export function stageTrackHtml(G, p) {
  const { k, tr } = simStage(G, p), rev = p.stage === "repealed";
  return `<div class="pc-track" title="${esc(tr.note)}">${tr.steps.map(([s, lab], i) => {
    const done = i <= k, cur = i === k, o = stepOdds(G, p, i);
    return `<span class="pc-step ${done ? "done" : ""} ${cur ? "cur" : ""} ${rev && i === tr.steps.length - 1 ? "rev" : ""}" title="${esc(lab)}${i > k ? ` — chance the measure gets through from here: ${pct(o)}` : ""}${PRIM[s] ? " · " + esc(PRIM[s]) : ""}"><i style="--o:${done ? 1 : o}"></i><b>${esc(lab)}</b></span>`;
  }).join("")}</div>`;
}

// ---------------------------------------------------------------- cards
export function relevant(G) {
  const st = G.st, P = G.ctx.pol?.policies || [];
  return P.filter((p) => p.role === st.role && (st.role === "pm" || !p.muni || p.muni === st.muni));
}
export function countdown(G, p) {
  const a = G.st.policies?.find((x) => x.id === p.id), y = Math.max(G.st.year, G.st.start - 1);
  if (p.kind === "event") return p.stage === "repealed" ? `Repealed ${p.dates.repealed}` : p.dates.in_force ? `In force ${p.dates.in_force}` : "";
  if (p.kind === "backing") return "In the official baseline";
  const inF = a?.draw?.inForce ?? S.inForceYear(p);
  const full = inF + Math.min(...Object.entries(p.lag_curve).filter(([, v]) => v >= 1).map(([k]) => +k));
  if (y < inF) return `Effects begin ${inF}${full > inF ? ` · full ${full}` : ""} · in ${inF - y} yr${inF - y > 1 ? "s" : ""}`;
  if (y < full) return `In force since ${inF} · ramping to ${full}`;
  return `In force since ${inF}`;
}
export function cardHtml(G, p, { compact = false } = {}) {
  const J = juris(p), pp = S.passProb(G.ctx, p), tabled = G.tabled?.[p.id] != null, sel = G.sel === p.id;
  const trust = pp.status === "SOURCED" ? ["◆", "official odds"] : ["△", "assumption"];
  const eff = p.magnitude?.text || "";
  const picked = (G.prevPick || []).includes(p.id);
  return `<article class="pcard ${J.cls} ${sel ? "sel" : ""} ${tabled ? "tabled" : ""} ${p.kind}" data-card="${esc(p.id)}" tabindex="0">
    <header><span class="pc-badge ${J.cls}" title="${esc(J.name)} decides this">${J.label}</span><span class="pc-inst">${ICON[p.instrument] || ""} ${esc(INST[p.instrument] || p.instrument)}</span>
      ${p.hypothetical ? '<span class="pc-hyp" title="Hypothetical scenario, not a real proposal">what-if</span>' : ""}<span class="pc-cd">${esc(countdown(G, p))}</span></header>
    <h4>${esc(p.title)}</h4>
    ${compact ? "" : `<p class="pc-eff">${esc(eff)}</p>`}
    ${stageTrackHtml(G, p)}
    <div class="pc-foot"><span class="pc-odds" title="${esc(pp.basis)}"><span class="tr">${trust[0]}</span> ${p.kind === "backing" || ["assent", "in_force", "repealed"].includes(p.stage) ? "Decided" : `${pct(pp.p)} likely to pass`}</span>
      ${p.kind === "pending" ? `<label class="pc-pick" title="Include in the 5-year preview (passage, delivery and reversal are sampled)"><input type="checkbox" data-pick="${esc(p.id)}" ${picked ? "checked" : ""}> preview</label>` : ""}
      <button class="sim-btn sm" data-cardinfo="${esc(p.id)}">Details</button></div>
  </article>`;
}
export function cardDetailHtml(G, p) {
  const pp = S.passProb(G.ctx, p), d = p.dates;
  const row = (k, v) => (v ? `<tr><td>${esc(k)}</td><td>${v}</td></tr>` : "");
  const prm = (o) => `${esc(o.value)} (range ${esc(o.range[0])}–${esc(o.range[1])}; ${o.status === "SOURCED" ? "◆ sourced" : "△ assumed"}: ${esc(o.basis)})`;
  const lag = Object.entries(p.lag_curve).map(([k, v]) => `year ${k}: ${Math.round(v * 100)}%`).join(", ");
  const levers = (p.levers_affected || []).map((it) => it.channel ? `${esc(it.channel)} ${esc(it.note || "")}` : `${esc(it.lever)} → ${esc(it.value ?? (it.delta > 0 ? "+" : "") + it.delta)}${it.note ? ` (${esc(it.note)})` : ""}`).join("<br>");
  return `<h2>${esc(p.title)}</h2>
    <p class="sim-note">${esc(juris(p).name)} · ${esc(INST[p.instrument])} · ${p.kind === "backing" ? "already part of the official baseline" : p.kind === "event" ? "shown as an event: no number in the model moves" : "pending: a change versus the baseline"}</p>
    <table class="sim-dash"><tbody>
    ${row("Announced", esc(d.announced))}${row("Introduced", esc(d.introduced))}${row(p.instrument === "bill" ? "Royal Assent" : "Approved", esc(d.assent))}${row("In force", esc(d.in_force))}${row("Repealed", esc(d.repealed))}
    ${row("Chance it passes", `${pct(pp.p)} (range ${pp.range.map(pct).join("–")}; ${pp.status === "SOURCED" ? "◆" : "△"} ${esc(pp.basis)})`)}
    ${row("What it moves", levers || "nothing numeric")}
    ${row("Delay before full effect", esc(lag))}${row("Delivery (promised → delivered)", prm(p.delivery_rate))}${row("Chance of reversal per year", prm(p.reversal_risk))}
    </tbody></table>
    <h3>Sources</h3><ul class="sim-gl">${p.sources.map((s) => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a>${s.verified ? "" : ` <span class="tr" title="Not yet re-checked against the official page">△ date not re-checked</span>`}</li>`).join("")}</ul>`;
}

// ---------------------------------------------------------------- ribbon + primer
const MARK = { announced: ["•", "announced"], introduced: ["▸", "introduced"], assent: ["✓", "approved / Royal Assent"], in_force: ["●", "in force"], repealed: ["✕", "reversed"] };
export function ribbonHtml(G) {
  const st = G.st, end = st.role === "pm" ? 2040 : 2035, y0 = 2022;
  const ids = relevant(G).map((p) => p.id);
  const ms = S.policyMarkers(G.ctx, { role: st.role, muni: st.muni, ids }).filter((m) => m.year >= y0 && m.year <= end && m.mark !== "announced");
  // in-sim reversals of applied policies
  for (const a of st.policies || []) if (a.draw?.reversedYear && a.draw.reversedYear <= st.year) ms.push({ id: a.id, mark: "repealed", year: a.draw.reversedYear, date: String(a.draw.reversedYear), title: G.ctx.polById[a.id].title });
  const x = (yv) => ((yv - y0) / (end - y0)) * 100, cur = Math.max(st.year, st.start - 1);
  const byY = {}; for (const m of ms) (byY[m.year] ||= []).push(m);
  const tabled = new Set(Object.keys(G.tabled || {}));
  return `<div class="pc-ribbon" aria-label="Policy timeline"><div class="pc-rib-axis">
    <span class="pc-now" style="left:${x(cur + 0.5)}%" title="Simulation year ${cur}"></span>
    ${Object.entries(byY).map(([yy, L]) => { L.sort((a, b) => (tabled.has(b.id) - tabled.has(a.id)));
      return `<span class="pc-mg" style="left:${x(+yy + 0.5)}%">${L.slice(0, 3).map((m) => `<span class="pc-m ${m.mark} ${tabled.has(m.id) ? "mine" : ""}" data-cardinfo="${esc(m.id)}" title="${esc(m.date)}: ${esc(m.title)} — ${MARK[m.mark][1]}">${MARK[m.mark][0]}</span>`).join("")}${L.length > 3 ? `<span class="pc-m more" title="${esc(L.slice(3).map((m) => `${m.date}: ${m.title} — ${MARK[m.mark][1]}`).join("\n"))}">+${L.length - 3}</span>` : ""}</span>`; }).join("")}
    </div><div class="pc-rib-y">${[y0, 2026, 2030, 2035, end].filter((v, i, a) => a.indexOf(v) === i && v <= end).map((v) => `<span style="left:${x(v)}%">${v}</span>`).join("")}</div>
    <span class="pc-primer" tabindex="0">Stages?<span class="pc-primer-pop" role="tooltip">${primerHtml(G)}</span></span></div>`;
}
let PRIM = {};
export function primerHtml(G) {
  const P = G.ctx.pol?.primer || [];
  PRIM = Object.fromEntries(P.map((x) => [x.term, x.text]));
  return `<b>How a measure becomes real</b><dl>${P.map((x) => `<dt>${esc({ "2nd": "2nd reading", "3rd": "3rd reading", in_force: "In force", senate: "Senate", assent: "Royal Assent" }[x.term] || x.term.charAt(0).toUpperCase() + x.term.slice(1))}</dt><dd>${esc(x.text)}</dd>`).join("")}</dl>
    <p>Marks: ▸ introduced · ✓ approved · ● in force · ✕ reversed</p>`;
}

// ---------------------------------------------------------------- promised vs delivered
export function scorecardHtml(G) {
  const S2 = G.ctx.pol?.scorecard || [];
  const chart = (s) => {
    const ys = [...new Set([...Object.keys(s.promised), ...Object.keys(s.actual)].map(Number))].sort((a, b) => a - b);
    const vals = [...Object.values(s.promised), ...Object.values(s.actual)].map(Number);
    const hi = Math.max(...vals) * 1.08, lo = 0, W = 400, H = 120, L = 46;
    const x = (y) => (ys.length < 2 ? L + (W - L - 20) / 2 : L + ((y - ys[0]) * (W - L - 20)) / (ys[ys.length - 1] - ys[0]));
    const yv = (v) => 8 + ((hi - v) * (H - 28)) / (hi - lo || 1);
    const line = (o, cls) => { const pts = ys.filter((y) => o[y] != null); if (!pts.length) return "";
      return `<path class="${cls}" d="M${pts.map((y) => `${x(y)},${yv(o[y])}`).join("L")}"/>${pts.map((y) => `<circle class="${cls}-d" cx="${x(y)}" cy="${yv(o[y])}" r="3"><title>${y}: ${(+o[y]).toLocaleString("en-CA")} ${esc(s.unit)}</title></circle>`).join("")}`; };
    const f = (v) => (v >= 1e4 ? `${Math.round(v / 1000)}K` : (+v).toLocaleString("en-CA"));
    return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${esc(s.title)}"><line x1="${L}" x2="${W - 10}" y1="${yv(0)}" y2="${yv(0)}" class="sim-zero"/>
      ${line(s.promised, "pv-prom")}${line(s.actual, "pv-act")}
      ${ys.filter((y, i) => ys.length < 8 || i % 2 === 0).map((y) => `<text x="${x(y)}" y="${H - 4}" class="sim-ax" text-anchor="middle">${y}</text>`).join("")}
      <text x="${L - 4}" y="${yv(hi) + 8}" class="sim-ax" text-anchor="end">${f(hi)}</text><text x="${L - 4}" y="${yv(0)}" class="sim-ax" text-anchor="end">0</text></svg>`;
  };
  const single = (s) => { const y = Object.keys(s.promised)[0]; return `<p class="pv-none">${y}: promised <b>${(+s.promised[y]).toLocaleString("en-CA")}</b> ${esc(s.unit)}, delivered <b>${(+s.actual[y]).toLocaleString("en-CA")}</b> ${esc(s.unit)}.</p><div class="pv-bar"><i class="p" style="width:100%"></i><i class="a" style="width:${Math.min(100, (s.actual[y] / s.promised[y]) * 100)}%"></i></div>`; };
  return `<h2>Promised vs delivered</h2><p class="sim-note"><span class="pv-key prom"></span> promised (dotted) · <span class="pv-key act"></span> delivered (solid). Why it matters: forecasts of a new measure should allow for partial delivery, so canciv's policy cards carry a delivery rate.</p>
    <div class="pv-grid">${S2.map((s) => `<section class="pv-card"><h3>${esc(s.title)}</h3>${Object.keys(s.actual).length > 1 ? chart(s) : Object.keys(s.actual).length ? single(s) : `<p class="pv-none">Promised ${Object.entries(s.promised).map(([y, v]) => `${(+v).toLocaleString("en-CA")} ${esc(s.unit)} (${y})`).join(", ")}. Delivered: no published count yet.</p>`}
      <p class="sim-note">${esc(s.note)} ${s.sources.map((u) => `<a href="${esc(u.url)}" target="_blank" rel="noopener">${esc(u.title)}</a>`).join(" · ")}</p></section>`).join("")}</div>`;
}

// ---------------------------------------------------------------- effects: assent stamp + ripple
const reduced = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;
export function stamp(text, sub) {
  const d = document.createElement("div");
  d.className = `pc-stamp ${reduced() ? "rm" : ""}`;
  d.setAttribute("role", "status");
  d.innerHTML = `<div class="pc-seal">✓</div><div><b>${esc(text)}</b><div>${esc(sub)}</div></div>`;
  document.body.appendChild(d);
  setTimeout(() => d.classList.add("out"), 1500);
  setTimeout(() => d.remove(), 2000);
}
export function ripple(app, wx, wy) {
  const cv = document.getElementById("map");
  if (!cv || !app?.cam?.toScreen) return;
  const r = cv.getBoundingClientRect(), p = app.cam.toScreen(wx, wy);
  if (!p) return;
  const sx = r.left + (p.x ?? p[0]), sy = r.top + (p.y ?? p[1]);
  for (let k = 0; k < (reduced() ? 1 : 3); k++) {
    const d = document.createElement("div");
    d.className = `pc-ripple ${reduced() ? "rm" : ""}`;
    d.style.left = sx + "px"; d.style.top = sy + "px"; d.style.animationDelay = `${k * 180}ms`;
    document.body.appendChild(d);
    setTimeout(() => d.remove(), 1400 + k * 180);
  }
}
