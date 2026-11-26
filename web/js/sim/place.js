// Mayor mode: place a policy on the map (research/UX_SPEC.md J3; research/P2_spec.md §6).
// A placement = {id, card, target, year, mult?}. It becomes a synthetic by-law policy object (role "mayor") that the engine's
// P1 policy overlay applies from its in-force year with a lag curve — st.levers is never written, so a run with no
// placements is bit-identical to the status quo. Effects are scaled by the target area's real capacity
// (web/data/sim/oakville_sites.json: MTSA planned units, ward population shares, GO-station TOC homes); unknowns are
// ASSUMED with ranges (params.json mayor_params m_place_*). Pure functions here; ui.js owns the DOM.
import * as S from "./engine.js";

export const CARDS = [
  { id: "mtsa", icon: "▦", title: "MTSA upzoning", verb: "Upzone", lever: "M3", targets: "mtsa", needs: "mtsa",
    badge: "Ontario mandates · Town implements", what: "As-of-right mid- and high-rise zoning inside a Major Transit Station Area: builders skip the rezoning step.",
    law: "Planning Act s.16(15)–(16) (protected MTSAs); upper-tier official plans set density targets (Halton: ROPA 48 Table 2b)" },
  { id: "toc", icon: "◆", title: "Transit-oriented community", verb: "Fast-track", lever: "M3", targets: "station", needs: "mtsa",
    badge: "Province leads · Town approves site plans", what: "A dense mixed-use block on GO-station lands, built with Metrolinx/Infrastructure Ontario; the Town fast-tracks site plans.",
    law: "Transit-Oriented Communities Act, 2020 (Ontario)" },
  { id: "dc", icon: "$", title: "Development-charge zone", verb: "Set DC zone", lever: "M1", targets: "area", needs: "dc", dial: true,
    badge: "Town DC by-law · Region and school boards set theirs", what: "A different Town development charge inside one area: a discount pulls starts there, a premium raises reserve money.",
    law: "Development Charges Act, 1997 (area-specific charges, s.2(9))" },
  { id: "plex", icon: "⌂", title: "As-of-right 4-plex area", verb: "Allow 4-plexes", lever: "M3", targets: "ward", needs: null,
    badge: "Town zoning by-law · Ontario already allows 3 units", what: "Up to 4 homes on a residential lot without a rezoning, in one ward.",
    law: "Planning Act s.35.1 (3 units per lot since Bill 23, 2022); 4th unit by Town zoning" },
];
const CARD = Object.fromEntries(CARDS.map((c) => [c.id, c]));
export const card = (id) => CARD[id];

// Fallbacks mirror pipeline/build/sim_params.py (engine contract: code must work if a param is absent).
const DEF = { m_place_upzone: [0.3, 0.2, 0.6], m_place_horizon: [25, 20, 35], m_place_ramp: [3, 2, 5], m_place_toc_years: [10, 7, 15],
  m_place_toc_delivery: [0.7, 0.5, 1], m_place_plex_uptake: [0.03, 0.01, 0.1], m_place_plex_lots: [0.55, 0.45, 0.65], m_place_plex_net: [1.5, 1, 3],
  m_place_generic_cap: [0.03, 0.01, 0.06], eps_dc: [0.02, 0, 0.05], m_approval_elast: [0.5, 0.3, 0.8], m_dc_per_unit: [17090, 14921, 28608] };
function par(ctx, id) {
  const p = ctx.P?.find((x) => x.id === id);
  return p ? { v: p.value, lo: p.range[0], hi: p.range[1], status: p.status, label: p.label, id } : { v: DEF[id][0], lo: DEF[id][1], hi: DEF[id][2], status: "ASSUMED", label: id, id };
}

export async function loadSites(muni) {
  if (muni !== "3524001") return null; // only Oakville has site data; other towns get the generic whole-town version
  try { const r = await fetch("data/sim/oakville_sites.json"); return r.ok ? r.json() : null; } catch { return null; }
}

/** The card's availability for this run: null = ok, else a plain reason. */
export function cardBlocked(st, sites, c) {
  const A = st.mayor?.avail || {};
  if (c.needs && !A[c.needs]) return `${st.mayor.name}: no comparable public data for this (needs ${c.needs} data)`;
  if (c.targets === "station" && !sites) return "Needs GO-station data: only Oakville is set up";
  return null;
}

/** Valid targets for a card: [{id, name, kind, xy, ring?, blocked?, note?}]. Snaps to real sites where data exists. */
export function targets(ctx, st, sites, cardId) {
  const c = CARD[cardId], rec = ctx.B.municipalities[st.muni] || {};
  const whole = { id: "town", name: `All of ${st.mayor.name}`, kind: "town", xy: [rec.x, rec.y], ring: sites?.town?.ring || null };
  if (!sites) return c.targets === "station" ? [] : [whole];
  const mtsa = sites.sites.filter((s) => s.kind === "mtsa").map((s) => ({ id: s.id, name: s.name, kind: "mtsa", xy: s.xy, ring: s.ring, blocked: s.outside || null }));
  const wards = sites.wards.map((w) => ({ id: w.id, name: w.name, kind: "ward", xy: w.xy, ring: w.ring }));
  const stations = Object.entries(sites.stations).map(([id, s]) => ({ id, name: s.name, kind: "station", xy: s.xy, ring: null,
    blocked: s.muni !== st.muni ? `${s.name} is in another municipality: Oakville's council has no say there` : null }));
  if (c.targets === "mtsa") return mtsa;
  if (c.targets === "station") return stations;
  if (c.targets === "ward") return wards;
  return [...mtsa.filter((m) => !m.blocked), ...wards]; // DC zone: an MTSA or a ward
}

const hh = (st) => st.mayor.pop25 * 0.39; // households per resident = headship_perm (engine mayorBase uses 0.39)
function siteOf(sites, id) { return sites?.sites.find((s) => s.id === id) || null; }
function wardOf(sites, id) { return sites?.wards.find((w) => w.id === id) || null; }
export const lagCurve = (c, ramp) => (c === "dc" ? { 0: 0.5, 1: 1 } : Object.fromEntries(Array.from({ length: Math.round(ramp) + 1 }, (_, k) => [k, +(k / Math.round(ramp)).toFixed(4)])));

/**
 * Expected effect of a placement at full strength (central + 10–90-ish range from the ASSUMED param ranges).
 * Returns {extra, lo, hi, lever, delta, curve, inForce, full, dcRev?, basis:[text], params:[ids], blocked?}.
 * Deterministic: depends only on (ctx params, site data, run municipality, placement).
 */
export function effect(ctx, st, sites, pl) {
  const c = CARD[pl.card], s0 = st.mayor.starts0, out = { lever: c.lever, basis: [], params: [] };
  const use = (...ids) => ids.map((id) => { out.params.push(id); return par(ctx, id); });
  const [ramp] = use("m_place_ramp");
  out.inForce = (pl.year ?? Math.max(st.year, st.start - 1)) + 1;
  out.curve = lagCurve(pl.card, ramp.v);
  out.full = out.inForce + Math.max(...Object.entries(out.curve).filter(([, v]) => v >= 1).map(([k]) => +k));
  const site = siteOf(sites, pl.target), ward = wardOf(sites, pl.target);
  if (pl.card === "mtsa") {
    const [u, H] = use("m_place_upzone", "m_place_horizon");
    if (site) {
      if (site.outside) return { ...out, extra: 0, lo: 0, hi: 0, delta: 0, blocked: site.outside };
      const ex = site.existing_units ?? 0, [exLo, exHi] = site.existing_range || [ex, ex];
      const rem = (e) => Math.max(0, site.capacity_units - e);
      out.extra = (u.v * rem(ex)) / H.v; out.lo = (u.lo * rem(exHi)) / H.hi; out.hi = (u.hi * rem(exLo)) / H.lo;
      out.basis.push(`${site.name}: ${fmtN(site.capacity_units)} planned homes (${site.capacity_src}) minus ~${fmtN(ex)} existing (${site.existing_status})`,
        `built on trend over ${H.v} yrs; upzoning speeds that up by ${Math.round(u.v * 100)}% (ASSUMED ${Math.round(u.lo * 100)}–${Math.round(u.hi * 100)}%)`,
        `${site.density_src}; transit: ${site.transit}`);
    } else {
      const [g] = use("m_place_generic_cap"), cap = g.v * hh(st);
      out.extra = (u.v * cap) / H.v; out.lo = (u.lo * g.lo * hh(st)) / H.hi; out.hi = (u.hi * g.hi * hh(st)) / H.lo;
      out.basis.push(`No transit-area data for ${st.mayor.name}: capacity ASSUMED at ${Math.round(g.v * 100)}% of today's ${fmtN(hh(st))} households (${Math.round(g.lo * 100)}–${Math.round(g.hi * 100)}%)`,
        `upzoning speeds build-out by ${Math.round(u.v * 100)}% (ASSUMED)`);
    }
  } else if (pl.card === "toc") {
    const stn = sites?.stations?.[pl.target];
    if (!stn) return { ...out, extra: 0, lo: 0, hi: 0, delta: 0, blocked: "no GO station here" };
    if (stn.muni !== st.muni) return { ...out, extra: 0, lo: 0, hi: 0, delta: 0, blocked: `${stn.name} is outside ${st.mayor.name}` };
    if (pl.target === "oakville_go" && (st.policies || []).some((a) => a.id === "on-oakville-toc")) {
      return { ...out, extra: 0, lo: 0, hi: 0, delta: 0, blocked: "Already counted: you applied the Province's Oakville GO TOC card" };
    }
    const [Y, d] = use("m_place_toc_years", "m_place_toc_delivery"), [uLo, uHi] = stn.toc_range || [stn.toc_units, stn.toc_units];
    out.extra = (stn.toc_units * d.v) / Y.v; out.lo = (uLo * d.lo) / Y.hi; out.hi = (uHi * d.hi) / Y.lo;
    out.basis.push(`${stn.name}: ${fmtN(stn.toc_units)} homes (${stn.toc_status}: ${stn.toc_src})`, `${Math.round(d.v * 100)}% delivered over ${Y.v} yrs (ASSUMED)`);
  } else if (pl.card === "dc") {
    const [e, dcu] = use("eps_dc", "m_dc_per_unit"), mult = pl.mult ?? 0.8;
    let share = 1, why = `all of ${st.mayor.name}`;
    if (ward) { share = ward.pop_share; why = `${ward.name}: ${(share * 100).toFixed(1)}% of the Town's eligible voters (2026), used as its share of starts (ASSUMED proxy; new growth leans north)`; }
    else if (site) { share = Math.min(1, ((site.capacity_units || 0) / par(ctx, "m_place_horizon").v) / s0); why = `${site.name}: its trend build-out (${fmtN(site.capacity_units / par(ctx, "m_place_horizon").v)}/yr) as a share of Town starts`; }
    out.share = share; out.mult = mult;
    out.extra = s0 * e.v * 10 * (1 - mult) * share; out.lo = s0 * e.lo * 10 * (1 - mult) * share; out.hi = s0 * e.hi * 10 * (1 - mult) * share;
    if (out.lo > out.hi) [out.lo, out.hi] = [out.hi, out.lo];
    out.delta = (mult - 1) * share;
    out.dcRev = (share * s0 * dcu.v * (mult - 1)) / 1e6;
    out.basis.push(why, `Town DC × ${mult.toFixed(2)} there; extra starts per −10% DC = ${e.v} (${e.status.toLowerCase()} ${e.lo}–${e.hi})`,
      `Halton Region's DCs (built-boundary vs greenfield rates) and school-board EDCs are not the Town's to change`);
    return out;
  } else if (pl.card === "plex") {
    const [upt, ls, net] = use("m_place_plex_uptake", "m_place_plex_lots", "m_place_plex_net"), share = ward ? ward.pop_share : 1;
    const lots = hh(st) * share * ls.v;
    out.extra = (lots * upt.v * net.v) / 10;
    out.lo = (hh(st) * share * ls.lo * upt.lo * net.lo) / 10; out.hi = (hh(st) * share * ls.hi * upt.hi * net.hi) / 10;
    out.basis.push(`${ward ? ward.name : `All of ${st.mayor.name}`}: ~${fmtN(lots)} eligible lots (${Math.round(ls.v * 100)}% of ${fmtN(hh(st) * share)} homes, ASSUMED)`,
      `${Math.round(upt.v * 100)}% convert within 10 yrs (ASSUMED ${Math.round(upt.lo * 100)}–${Math.round(upt.hi * 100)}%), +${net.v} homes each`);
  }
  // starts-type placements enter the engine directly through the mayor "place_starts" channel (homes/yr at full effect,
  // cited with their own m_place_* coefficients), not via M3 approvals. See research/mayor_place_contract.md.
  out.channel = "place_starts";
  out.delta = out.extra;
  return out;
}
const fmtN = (v) => Math.round(v).toLocaleString("en-CA");

export function bylawNo(pl, n) { return `${pl.year + 1}-P${n}`; }
export function title(st, sites, pl) {
  const c = CARD[pl.card], t = targets({ B: { municipalities: {} } }, st, sites, pl.card).find((x) => x.id === pl.target);
  const where = t?.name || (pl.target === "town" ? `all of ${st.mayor.name}` : pl.target);
  return `Your by-law: ${c.title}${pl.card === "dc" ? ` × ${(pl.mult ?? 0.8).toFixed(2)}` : ""} — ${where}`;
}

/** Synthetic policy object for the engine's P1 overlay (always in force, central delivery, no reversal). */
export function toPolicy(ctx, st, sites, pl) {
  const e = effect(ctx, st, sites, pl), c = CARD[pl.card];
  // A by-law on a site whose enabling plan is not yet approved (e.g. Midtown, OPA 70 awaiting the Minister) only
  // takes effect if that plan is approved: carry the site's approval odds as passage risk.
  const site = [...(sites?.sites || []), ...(sites?.wards || [])].find((x) => x.id === pl.target);
  const ap = site?.plan_status && site.plan_status.in_force === false ? site.plan_status.approval_prob?.value : null;
  const stage = ap != null ? "introduced" : "in_force";
  const pp = ap != null ? { explicit: { introduced: ap, in_force: 1 }, range: site.plan_status.approval_prob.range, status: "ASSUMED", note: site.plan_status.text } : { explicit: { in_force: 1 } };
  return { id: pl.id, kind: "pending", jurisdiction: st.muni, instrument: "bylaw", role: "mayor", muni: st.muni, placed: true,
    title: title(st, sites, pl), stage,
    dates: { announced: null, introduced: null, assent: `${e.inForce - 1}-12-15`, in_force: `${e.inForce}-01-01`, repealed: null },
    levers_affected: e.blocked || Math.abs(e.delta) < 1e-9 ? [] : e.channel ? [{ channel: e.channel, units: e.extra, coef: e.params.filter((k) => k !== "m_place_ramp") }] : [{ lever: c.lever, delta: e.delta }],
    magnitude: { value: Math.round(e.extra), unit: "homes/yr at full effect", text: e.basis.join("; ") },
    lag_curve: e.curve, delivery_rate: { value: 1, range: [1, 1], status: "ASSUMED", basis: "capacity × ASSUMED take-up (see magnitude)" },
    reversal_risk: { value: 0, range: [0, 0], status: "ASSUMED", basis: "your own by-law" },
    passage_prob_by_stage: pp, sources: [], place: { ...pl }, effect: e };
}

/** Context with the placed policies registered (ctx is frozen: a shallow copy with an extended polById). */
export function withPlaced(base, pols) {
  if (!pols.length) return base;
  return { ...base, polById: { ...base.polById, ...Object.fromEntries(pols.map((p) => [p.id, p])) } };
}

/** Central extra starts a placement contributes in year t (before the engine's m_cap clamp). */
export function extraIn(pol, t) { const e = pol.effect; return e.blocked ? 0 : e.extra * S.lagFrac(e.curve, t - e.inForce); }

/**
 * Homes built so far per placement, scaled to what the engine actually simulated: k_t = simulated m_starts Δ / Σ
 * expected placement starts (≤ 1 when other levers or m_cap interact). Returns {id: units}.
 */
export function builtByPlacement(ctx, st, pols) {
  const out = Object.fromEntries(pols.map((p) => [p.id, 0]));
  for (let t = st.start; t <= st.year; t++) {
    const exp = pols.map((p) => Math.max(0, extraIn(p, t))), sum = exp.reduce((a, b) => a + b, 0);
    if (sum <= 0) continue;
    const sim = st.res[t]?.m?.m_starts ?? 0, k = Math.max(0, Math.min(1.5, sim / sum));
    pols.forEach((p, i) => { out[p.id] += exp[i] * k; });
  }
  return out;
}

// ---------------------------------------------------------------- map overlay (screen space, house style)
const GOLD = "#e8c66a", INK = "#2b2a33", CREAM = "#f3ead6";
function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
function hash(s) { let h = 2166136261; for (const ch of s) h = Math.imul(h ^ ch.charCodeAt(0), 16777619); return h >>> 0; }
export function inRing(ring, x, y) {
  let c = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) c = !c;
  }
  return c;
}
/** Deterministic building lots inside a target (km), seeded by the placement id. */
export function lots(pl, tgt, n) {
  const r = rng(hash(pl.id)), out = [];
  const ring = tgt.ring, [cx, cy] = tgt.xy;
  let x0 = cx - 0.5, x1 = cx + 0.5, y0 = cy - 0.5, y1 = cy + 0.5;
  if (ring) { x0 = Math.min(...ring.map((p) => p[0])); x1 = Math.max(...ring.map((p) => p[0])); y0 = Math.min(...ring.map((p) => p[1])); y1 = Math.max(...ring.map((p) => p[1])); }
  for (let k = 0; k < n * 30 && out.length < n; k++) {
    const x = x0 + r() * (x1 - x0), y = y0 + r() * (y1 - y0);
    if (!ring || inRing(ring, x, y)) out.push([x, y, r()]);
  }
  return out.sort((a, b) => a[1] - b[1]);
}

function path(g, cam, ring, fresh = true) { if (fresh) g.beginPath(); ring.forEach(([x, y], i) => { const [sx, sy] = cam.toScreen(x, y); i ? g.lineTo(sx, sy) : g.moveTo(sx, sy); }); g.closePath(); }
function hatch(g, cam, ring, color, alpha, step = 6) {
  g.save(); path(g, cam, ring); g.clip();
  const xs = ring.map((p) => cam.toScreen(...p)), x0 = Math.min(...xs.map((p) => p[0])), x1 = Math.max(...xs.map((p) => p[0])), y0 = Math.min(...xs.map((p) => p[1])), y1 = Math.max(...xs.map((p) => p[1]));
  g.strokeStyle = color; g.globalAlpha = alpha; g.lineWidth = 1;
  g.beginPath(); for (let x = x0 - (y1 - y0); x < x1; x += step) { g.moveTo(x, y1); g.lineTo(x + (y1 - y0), y0); } g.stroke();
  g.restore();
}
function label(g, x, y, text, { strong = false, dim = false } = {}) {
  g.font = `${strong ? "600 " : ""}12px "Source Sans 3", system-ui, sans-serif`;
  const w = g.measureText(text).width + 12;
  g.fillStyle = dim ? "rgba(32,30,38,.62)" : "rgba(24,22,30,.86)"; g.strokeStyle = strong ? GOLD : "rgba(232,198,106,.45)"; g.lineWidth = 1;
  g.beginPath(); g.roundRect(x - w / 2, y - 10, w, 20, 4); g.fill(); g.stroke();
  g.fillStyle = dim ? "#b9b3a6" : CREAM; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(text, x, y + 0.5);
}
function pin(g, x, y, on) {
  g.fillStyle = on ? GOLD : CREAM; g.strokeStyle = INK; g.lineWidth = 1.5;
  g.beginPath(); g.arc(x, y - 9, 5, 0, Math.PI * 2); g.fill(); g.stroke();
  g.beginPath(); g.moveTo(x, y - 4); g.lineTo(x, y); g.stroke();
}
/** One small isometric block (house style: cream/brick faces, dark outline, warm top light from the upper left). */
function block(g, x, y, w, h, tone) {
  const d = w * 0.5, faces = tone > 0.66 ? ["#d9c9a8", "#b9a684", "#efe3c8"] : tone > 0.33 ? ["#b86a4f", "#94523c", "#d38a6c"] : ["#9fb0bf", "#7f909f", "#c3d0db"];
  g.lineWidth = 0.8; g.strokeStyle = "rgba(43,42,51,.85)";
  g.fillStyle = faces[0]; g.beginPath(); g.moveTo(x - w, y); g.lineTo(x, y + d); g.lineTo(x, y + d - h); g.lineTo(x - w, y - h); g.closePath(); g.fill(); g.stroke();
  g.fillStyle = faces[1]; g.beginPath(); g.moveTo(x, y + d); g.lineTo(x + w, y); g.lineTo(x + w, y - h); g.lineTo(x, y + d - h); g.closePath(); g.fill(); g.stroke();
  g.fillStyle = faces[2]; g.beginPath(); g.moveTo(x - w, y - h); g.lineTo(x, y + d - h); g.lineTo(x + w, y - h); g.lineTo(x, y - d - h); g.closePath(); g.fill(); g.stroke();
}

/**
 * Overlay factory. get() returns the live view model: {st, sites, muniXY, placing: {card, targets, hover, sel, ghost},
 * pols: [policy objects], built: {id: units}, now: ms}.
 */
export function overlay(get) {
  return {
    id: "sim-place", z: 90, space: "screen",
    draw(g, cam) {
      const V = get();
      if (!V || !V.st) return;
      const { sites, placing } = V;
      const town = sites?.town?.ring;
      if (placing && town) { // arrival: the Town outlined, everything else dimmed (spec J3.1)
        g.save(); g.beginPath(); g.rect(0, 0, cam.w, cam.h); path(g, cam, town, false); g.fillStyle = "rgba(14,12,20,.4)"; g.fill("evenodd"); g.restore();
      }
      if (town) { g.save(); path(g, cam, town); g.strokeStyle = GOLD; g.globalAlpha = placing ? 0.95 : 0.55; g.lineWidth = placing ? 2 : 1.2; g.stroke(); g.restore(); }
      if (placing) {
        for (const t of placing.targets) {
          const on = placing.hover === t.id || placing.sel === t.id;
          if (t.ring && t.kind !== "town") {
            g.save(); path(g, cam, t.ring);
            g.fillStyle = t.blocked ? "rgba(120,120,120,.10)" : on ? "rgba(232,198,106,.30)" : "rgba(232,198,106,.10)"; g.fill();
            g.setLineDash(t.blocked ? [2, 4] : on ? [] : [5, 4]); g.strokeStyle = t.blocked ? "rgba(200,200,200,.5)" : GOLD; g.lineWidth = on ? 2 : 1.2; g.stroke(); g.restore();
            if (on && !t.blocked) hatch(g, cam, t.ring, GOLD, 0.5);
          }
          const [sx, sy] = cam.toScreen(...t.xy);
          if (t.kind === "station") pin(g, sx, sy, on && !t.blocked);
          if (t.kind !== "ward" || on) label(g, sx, sy + (t.kind === "station" ? -24 : 0), on && placing.ghost ? placing.ghost : t.name, { strong: on, dim: !!t.blocked });
          else { g.font = "11px system-ui, sans-serif"; g.fillStyle = "rgba(243,234,214,.8)"; g.textAlign = "center"; g.fillText(t.name.replace("Ward ", "W"), sx, sy); }
        }
      }
      // placed by-laws: hatch + pin with the by-law number; buildings rise with simulated starts
      for (const p of V.pols) {
        const tgt = p._tgt;
        if (!tgt) continue;
        if (tgt.ring) { hatch(g, cam, tgt.ring, GOLD, tgt.kind === "mtsa" ? 0.4 : 0.16, tgt.kind === "mtsa" ? 6 : 9); g.save(); path(g, cam, tgt.ring); g.strokeStyle = GOLD; g.globalAlpha = 0.8; g.lineWidth = 1.2; g.stroke(); g.restore(); }
        const units = V.built[p.id] || 0, per = p.place.card === "plex" ? 12 : p.place.card === "dc" ? 60 : 150;
        const n = Math.min(36, Math.floor(units / per + 1e-9)), frac = units / per - Math.floor(units / per);
        if (n > 0 || frac > 0) {
          const L = lots(p, tgt, n + 1), s = Math.max(0.8, Math.min(4.5, cam.scale / 10));
          L.forEach(([x, y, tone], i) => {
            const [sx, sy] = cam.toScreen(x, y), grow = i < n ? 1 : frac; // the newest block is still rising
            if (grow <= 0.02) return;
            const hgt = (p.place.card === "plex" ? 5 : p.place.card === "toc" ? 16 + tone * 14 : 9 + tone * 10) * s * grow;
            block(g, sx, sy, (p.place.card === "plex" ? 3.2 : 4.2) * s, hgt, tone);
          });
        }
        const [sx, sy] = cam.toScreen(...tgt.xy);
        pin(g, sx, sy - (tgt.kind === "station" ? 0 : 6), true);
        label(g, sx, sy - 34, p._no, { strong: true });
      }
    },
  };
}

/** Hit test in world km: the target under (wx, wy), stations by screen distance (≤ 14 px). */
export function hit(cam, list, sx, sy) {
  const [wx, wy] = cam.toWorld(sx, sy);
  let best = null;
  for (const t of list) {
    if (t.kind === "station") { const [px, py] = cam.toScreen(...t.xy); if (Math.hypot(px - sx, py - 9 - sy) <= 14) return t; continue; }
    if (t.ring && inRing(t.ring, wx, wy) && (!best || t.kind === "mtsa")) best = t; // MTSAs sit inside wards: prefer them
  }
  return best;
}
