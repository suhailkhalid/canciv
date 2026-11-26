// Trust markers (UX_SPEC §6): every number carries one of five provenance levels, drawn as a small glyph to its left.
// Shape carries the meaning (colour-blind safe); colour is secondary. Hover shows the source card; click pins it with
// an "Open source ↗" link (sources.json). One shared formatter so the top bar, panels, legends and advisors agree.
//
//   trustMark(level, {src, note})            → html glyph (span[data-trust])
//   trustNum(text, level, {src, note})       → html <span class="num" data-trust>glyph text</span>
//   lensTrust(lens)                          → level of a lens (illustrative/estimate/observed)
//   initTrust({sources})                     → installs the delegated hover/click card once
import { esc } from "../format.js";

export const LEVELS = {
  observed: { glyph: "●", label: "Observed", color: "#EDE6D6", what: "Measured by an official statistical agency, with a dated vintage." },
  forecast: { glyph: "◆", label: "Official forecast", color: "#8FB3D9", what: "A published projection by PBO, Finance Canada, the Bank of Canada, StatCan or CMHC." },
  estimate: { glyph: "◇", label: "Model estimate", color: "#E0B45C", what: "Computed by canciv from sourced figures (an index, a blend or a simulation). Treat as approximate." },
  assumption: { glyph: "△", label: "Assumption", color: "#D98A5C", what: "A coefficient or placeholder we assumed, with a range. Not sourced." },
  illustrative: { glyph: "✎", label: "Illustrative", color: "#9a958a", what: "Direction only; the evidence is weak. Hidden by default." },
};
export const LEVEL_IDS = Object.keys(LEVELS);
const norm = (l) => (LEVELS[l] ? l : String(l || "").toLowerCase() === "sourced" ? "observed" : String(l || "").toLowerCase() === "assumed" ? "assumption" : "observed");

// Lens provenance. Most lenses are census/admin measurements; a few are canciv-built indices or approximate lookups.
const LENS_LEVEL = {
  amenities: "estimate", // survey index re-assigned to CDs by an approximate lookup
  data_confidence: "estimate",
  faith_tradition: "observed",
};
export function lensTrust(lens) {
  if (!lens) return "observed";
  if (lens.trust && LEVELS[lens.trust]) return lens.trust;
  return LENS_LEVEL[lens.id] || "observed";
}

export function trustMark(level, { src = "", note = "", vintage = "" } = {}) {
  const k = norm(level);
  const L = LEVELS[k];
  return `<span class="trust t-${k}" data-trust="${k}"${src ? ` data-src="${esc(src)}"` : ""}${note ? ` data-note="${esc(note)}"` : ""}${vintage ? ` data-vintage="${esc(vintage)}"` : ""}
    tabindex="0" role="button" aria-label="${esc(L.label)}${src ? ": show source" : ""}">${L.glyph}</span>`;
}
export const trustNum = (text, level, o = {}) => `<span class="num" data-trust="${norm(level)}">${trustMark(level, o)}${text}</span>`;

let SOURCES = [];
let card = null, pinned = false, hideT = 0;
const listeners = new Set();
export const onTrustSeen = (fn) => listeners.add(fn);

function cardHtml(t) {
  const k = t.dataset.trust;
  const L = LEVELS[k] || LEVELS.observed;
  const s = SOURCES.find((x) => x.id === t.dataset.src);
  const url = s?.homepage || s?.files?.[0]?.url || "";
  const vintage = t.dataset.vintage || s?.vintage || "";
  return `<div class="tc-head"><span class="trust t-${k}">${L.glyph}</span><b>${esc(L.label)}</b></div>
    <p class="tc-what">${esc(L.what)}</p>
    ${s ? `<div class="tc-src"><b>${esc(s.publisher || s.title)}</b><span>${esc(s.title || "")}</span></div>` : t.dataset.src ? `<div class="tc-src"><b>${esc(t.dataset.src)}</b></div>` : ""}
    ${vintage ? `<div class="tc-row"><span>Vintage</span>${esc(vintage)}</div>` : ""}
    ${s?.license ? `<div class="tc-row"><span>Licence</span>${esc(s.license.replace(/\s*\(https?:[^)]*\)/, ""))}</div>` : ""}
    ${t.dataset.note ? `<p class="tc-note">${esc(t.dataset.note)}</p>` : ""}
    <div class="tc-foot">${url ? `<a href="${esc(url)}" target="_blank" rel="noopener">Open source ↗</a>` : ""}<button type="button" class="tc-codex" data-codex="trust-${k}">What do the markers mean?</button></div>`;
}

function place(t) {
  const r = t.getBoundingClientRect();
  card.hidden = false;
  const w = card.offsetWidth, h = card.offsetHeight;
  let x = r.left - 8, y = r.bottom + 6;
  if (x + w > innerWidth - 8) x = innerWidth - w - 8;
  if (y + h > innerHeight - 8) y = Math.max(8, r.top - h - 6);
  card.style.left = Math.max(8, x) + "px";
  card.style.top = y + "px";
}
function show(t, pin) {
  clearTimeout(hideT);
  card.innerHTML = cardHtml(t);
  card.classList.toggle("pinned", !!pin);
  pinned = !!pin;
  place(t);
  listeners.forEach((fn) => fn(t.dataset.trust, t));
}
function hide(force) {
  if (pinned && !force) return;
  pinned = false;
  if (card) card.hidden = true;
}

export function initTrust({ sources = [], onCodex } = {}) {
  SOURCES = Array.isArray(sources) ? sources : [];
  if (card) return;
  card = document.createElement("div");
  card.className = "panel trust-card";
  card.setAttribute("role", "dialog");
  card.setAttribute("aria-label", "Where this number comes from");
  card.hidden = true;
  document.body.appendChild(card);
  const target = (e) => e.target.closest?.(".trust[data-trust]");
  document.addEventListener("pointerover", (e) => {
    const t = target(e);
    if (t && !card.contains(t) && !pinned && e.pointerType === "mouse") show(t, false);
  });
  document.addEventListener("pointerout", (e) => {
    const t = target(e);
    if (t && !pinned) hideT = setTimeout(() => { if (!card.matches(":hover")) hide(); }, 250);
  });
  card.addEventListener("pointerleave", () => { if (!pinned) hide(); });
  // Capture phase: a marker inside a button (a top-bar stat) shows its source instead of the button's action.
  document.addEventListener("click", (e) => {
    const t = target(e);
    if (t && !card.contains(t)) {
      e.preventDefault();
      e.stopPropagation();
      show(t, true);
      return;
    }
    const c = e.target.closest?.(".tc-codex");
    if (c) { hide(true); onCodex?.(c.dataset.codex); return; }
    if (!card.contains(e.target)) hide(true);
  }, true);
  document.addEventListener("keydown", (e) => {
    const t = target(e);
    if (t && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); e.stopPropagation(); show(t, true); }
    else if (e.key === "Escape" && !card.hidden) { e.stopPropagation(); hide(true); }
  }, true);
}

export const trustOpen = () => !!card && !card.hidden;
