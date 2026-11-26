// Progressive mastery (UX_SPEC §5): no tutorial. Concepts are earned by doing and revealed one at a time.
// Progress lives in localStorage (canciv.progress.v1; seen hints in canciv.hints.seen). Each feature unlocks by an
// event (e.g. 3 cities opened → Councils) or by active time (0/5/30/60/240 min milestones), whichever comes first.
// An unlocked feature sets body.rv-<feature> (CSS shows the control), gets a quiet gold "New" dot until first use,
// and may queue one one-line hint anchored next to it. Hints never stack, never block, and are ≥20 s apart.
//
//   reveal.init(); reveal.track(event); reveal.has(feature); reveal.used(feature); reveal.on(fn(feature))
//   reveal.hint(id, anchor, text); reveal.showAll(); reveal.reset(); reveal.tier(); reveal.state
const KEY = "canciv.progress.v1";
const HINTS_KEY = "canciv.hints.seen";
const MIN = 60;
export const MILESTONES = [
  { tier: 0, name: "Wonder", at: 0 },
  { tier: 1, name: "Explorer", at: 5 * MIN },
  { tier: 2, name: "Citizen", at: 30 * MIN },
  { tier: 3, name: "Legislator", at: 60 * MIN },
  { tier: 4, name: "Strategist", at: 240 * MIN },
];

// feature → {tier (time unlock), when(ev) (event unlock), anchor (selector for dot + hint), hint}
export const FEATURES = {
  lenses: { tier: 1, when: (e) => e.places >= 3 || e.explore >= 1, anchor: "#lens-dock", hint: "Recolour Canada by what matters to you." },
  yields: { tier: 1, when: (e) => e.places >= 3 || e.lenses >= 1, anchor: "#yields", hint: "Canada's headline numbers. Hover one to see where it comes from." },
  lensDepth: { tier: 2, when: (e) => e.lenses >= 1, anchor: "#btn-lenses", hint: "More lenses live here. Darker = more; grey = no data." },
  councils: { tier: 2, when: (e) => e.cities >= 3 || e.places >= 6, anchor: "#btn-advisors", hint: "You've seen enough to ask the councils." },
  layers: { tier: 2, when: (e) => e.lenses >= 3, anchor: ".map-toggle-btn, #btn-res", hint: "" },
  research: { tier: 3, when: (e) => e.lenses >= 8, anchor: "#btn-lenses", hint: "" },
  confidence: { tier: 4, when: () => false, anchor: "#btn-lenses", hint: "" },
};

const blank = () => ({ v: 1, t: 0, ev: { places: 0, cities: 0, states: 0, munis: 0, lenses: 0, explore: 0, councils: 0, codex: 0, play: 0 }, seenIds: {}, unlocked: {}, used: {}, all: false });
const load = () => {
  try {
    const s = JSON.parse(localStorage.getItem(KEY) || "null");
    if (s && s.v === 1) { const b = blank(); return { ...b, ...s, ev: { ...b.ev, ...s.ev } }; }
  } catch { /* private mode */ }
  return blank();
};
const loadHints = () => { try { return new Set(JSON.parse(localStorage.getItem(HINTS_KEY) || "[]")); } catch { return new Set(); } };

let S = blank();
let seenHints = new Set();
const subs = new Set();
let lastHintAt = 0;
let hintEl = null, hintTimer = 0;
const queue = [];
const save = () => {
  try { localStorage.setItem(KEY, JSON.stringify(S)); localStorage.setItem(HINTS_KEY, JSON.stringify([...seenHints])); } catch { /* fine */ }
};

function timeTier() {
  let t = 0;
  for (const m of MILESTONES) if (S.t >= m.at) t = m.tier;
  return t;
}
export function tier() {
  if (S.all) return 4;
  let t = timeTier();
  const e = S.ev;
  if (e.places >= 3 || e.lenses >= 1) t = Math.max(t, 1);
  if (has("councils") && e.states >= 1) t = Math.max(t, 2);
  if (e.play >= 1 && t >= 2) t = Math.max(t, 2);
  return t;
}

export function has(f) { return S.all || !!S.unlocked[f]; }

function evaluate(silent = false) {
  const tt = timeTier();
  const fresh = [];
  for (const [f, d] of Object.entries(FEATURES)) {
    if (S.unlocked[f]) continue;
    if (S.all || tt >= d.tier || d.when(S.ev)) { S.unlocked[f] = Date.now(); fresh.push(f); }
  }
  applyBody();
  if (fresh.length) {
    save();
    for (const f of fresh) {
      subs.forEach((fn) => fn(f));
      if (!silent && !S.all) {
        const d = FEATURES[f];
        if (d.hint) requestAnimationFrame(() => hint(`unlock:${f}`, d.anchor, d.hint));
      }
    }
  }
}

function applyBody() {
  const b = document.body;
  if (!b) return;
  for (const f of Object.keys(FEATURES)) b.classList.toggle(`rv-${f}`, has(f));
  b.classList.toggle("rv-all", S.all);
  b.dataset.tier = String(tier());
  paintDots();
}

// The quiet "New" dot: a 6 px warm-gold dot on a newly unlocked control until its first use.
export function paintDots() {
  for (const [f, d] of Object.entries(FEATURES)) {
    const on = has(f) && !S.used[f] && !S.all;
    for (const el of document.querySelectorAll(d.anchor)) el.classList.toggle("new-dot", on && !!el.closest("#topbar, #lens-dock"));
  }
}

export function used(f) {
  if (S.used[f]) return;
  S.used[f] = Date.now();
  save();
  paintDots();
}

// events: place (with kind), lens (id), explore, councils, codex, play
export function track(name, info = {}) {
  const e = S.ev;
  if (name === "place") {
    const id = `${info.kind}:${info.id}`;
    if (!S.seenIds[id]) {
      S.seenIds[id] = 1;
      e.places++;
      if (info.kind === "city") e.cities++;
      else if (info.kind === "state") e.states++;
      else if (info.kind === "muni") e.munis++;
    }
  } else if (name === "lens") {
    const id = `lens:${info.id}`;
    if (info.id && !S.seenIds[id]) { S.seenIds[id] = 1; e.lenses++; }
  } else if (e[name] != null) e[name]++;
  save();
  evaluate();
}

export function on(fn) { subs.add(fn); return () => subs.delete(fn); }

// ---- hints -----------------------------------------------------------------------------------------------------
const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
export function hint(id, anchor, text, { force = false } = {}) {
  if (!text || (seenHints.has(id) && !force)) return false;
  if (queue.some((q) => q.id === id) || hintEl?.dataset.id === id) return false;
  queue.push({ id, anchor, text });
  pump();
  return true;
}
function pump() {
  if (hintEl || !queue.length) return;
  const wait = lastHintAt ? lastHintAt + 20000 - Date.now() : 0;
  if (wait > 0) { clearTimeout(hintTimer); hintTimer = setTimeout(pump, wait); return; }
  const q = queue.shift();
  const a = typeof q.anchor === "string" ? [...document.querySelectorAll(q.anchor)].find((x) => x.offsetParent || x.getClientRects().length) : q.anchor;
  if (!a) { if (queue.length) pump(); return; } // its control isn't on screen now; it will be offered again later
  seenHints.add(q.id);
  save();
  lastHintAt = Date.now();
  const el = document.createElement("div");
  el.className = "rv-hint" + (reduced() ? " still" : "");
  el.dataset.id = q.id;
  el.setAttribute("role", "status");
  el.innerHTML = `<span class="rv-hint-tx"></span><button type="button" class="rv-hint-ok">Got it</button>`;
  el.querySelector(".rv-hint-tx").textContent = q.text;
  document.body.appendChild(el);
  hintEl = el;
  const r = a.getBoundingClientRect();
  const w = el.offsetWidth, h = el.offsetHeight;
  let x = r.left + r.width / 2 - w / 2, y = r.bottom + 10, below = true;
  // A tall side panel: sit beside it (pointing right), never over the top bar.
  const side = r.height > innerHeight * 0.5 && r.left > w + 24;
  if (side) { x = r.left - w - 14; y = r.top + 24; }
  else if (y + h > innerHeight - 8) { y = r.top - h - 10; below = false; }
  if (!side && y < 48 && r.bottom + 10 + h < innerHeight) { y = r.bottom + 10; below = true; }
  x = Math.max(8, Math.min(innerWidth - w - 8, x));
  el.style.left = x + "px";
  el.style.top = Math.max(8, y) + "px";
  el.style.setProperty("--ax", Math.max(12, Math.min(w - 12, r.left + r.width / 2 - x)) + "px");
  el.classList.add(side ? "side" : below ? "below" : "above");
  requestAnimationFrame(() => el.classList.add("in"));
  const close = () => {
    if (hintEl !== el) return;
    hintEl = null;
    el.classList.remove("in");
    setTimeout(() => el.remove(), 320);
    if (queue.length) pump();
  };
  el.querySelector(".rv-hint-ok").onclick = close;
  setTimeout(close, 8000);
}
export const hintOpen = () => !!hintEl;

// ---- power users -----------------------------------------------------------------------------------------------
export function showAll(on = true) {
  S.all = !!on;
  if (on) for (const f of Object.keys(FEATURES)) S.unlocked[f] ||= Date.now();
  save();
  applyBody();
  subs.forEach((fn) => fn("*"));
}
export function reset() {
  S = blank();
  seenHints = new Set();
  try { localStorage.removeItem(KEY); localStorage.removeItem(HINTS_KEY); localStorage.removeItem("canciv.codex.learned"); } catch { /* fine */ }
  applyBody();
  subs.forEach((fn) => fn("*"));
}
export function firstVisit() { return S.ev.places === 0 && !S.all; }

let started = false;
export function init() {
  if (started) return;
  started = true;
  S = load();
  seenHints = loadHints();
  evaluate(true); // features unlocked in earlier sessions, quietly
  // Active time only: the clock runs while the tab is visible.
  setInterval(() => {
    if (document.visibilityState !== "visible") return;
    S.t += 15;
    save();
    evaluate();
  }, 15000);
}

export const state = () => JSON.parse(JSON.stringify(S));
