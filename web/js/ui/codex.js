// Codex (UX_SPEC §5.4): a Civilopedia-style glossary with a quiet "Learned" journal of terms you have met.
// Reads web/data/codex.json (written by the codex worker; any of these shapes: [entry] | {entries: [entry]} |
// {terms: [entry]}). An entry needs an id and a term/name/title; optional: plain/summary/short, definition/body/text,
// category, example, aliases[], source{name,url} | sources[] | url. Without codex.json the built-in starter set below
// is used, so the UI never breaks. "Learned" entries are recorded when a term appears in a panel, legend or report
// you open (and when a trust marker is explained). The learned count is the only progression number shown.
import { esc } from "../format.js";
import { LEVELS } from "./trust.js";

const LEARNED_KEY = "canciv.codex.learned";

// Starter entries (plain definitions only; the codex worker's codex.json replaces and extends these).
const STARTER = [
  { id: "bill", term: "Bill", category: "Lawmaking", plain: "A proposed law. It is not law until it passes every stage and receives Royal Assent.", source: { name: "LEGISinfo — How a bill becomes law", url: "https://www.parl.ca/legisinfo/en/overview" } },
  { id: "act", term: "Act", category: "Lawmaking", plain: "A bill that has passed and received Royal Assent. Parts of an Act may still wait to come into force.", source: { name: "Department of Justice — Laws website", url: "https://laws-lois.justice.gc.ca/" } },
  { id: "royal-assent", term: "Royal Assent", aliases: ["assent"], category: "Lawmaking", plain: "The final step that turns a passed bill into an Act. Royal Assent is not the same as being in force.", source: { name: "LEGISinfo", url: "https://www.parl.ca/legisinfo/en/overview" } },
  { id: "in-force", term: "In force", aliases: ["coming into force"], category: "Lawmaking", plain: "The date a law actually starts to apply. It can be the day of Royal Assent, a fixed date, or a date set later by order.", source: { name: "Department of Justice", url: "https://laws-lois.justice.gc.ca/" } },
  { id: "regulation", term: "Regulation", category: "Lawmaking", plain: "Detailed rules made by a government under the authority of an Act, without a new vote in Parliament.", source: { name: "Canada Gazette", url: "https://gazette.gc.ca/" } },
  { id: "by-law", term: "By-law", aliases: ["bylaw"], category: "Lawmaking", plain: "A law passed by a municipal council, such as a zoning by-law, within powers the province gives it." },
  { id: "reading", term: "Reading", aliases: ["second reading", "third reading"], category: "Lawmaking", plain: "A stage of debate on a bill. Bills get three readings in each chamber, with committee study in between.", source: { name: "LEGISinfo", url: "https://www.parl.ca/legisinfo/en/overview" } },
  { id: "jurisdiction", term: "Jurisdiction", aliases: ["federal", "provincial", "municipal"], category: "Government", plain: "Which level of government decides something. Ottawa decides immigration; provinces decide zoning rules; municipalities apply them locally." },
  { id: "province", term: "Province", aliases: ["territory", "provinces"], category: "Government", plain: "Canada has 10 provinces and 3 territories. Provinces have their own powers under the Constitution; territories get theirs from Parliament." },
  { id: "municipality", term: "Municipality", aliases: ["census subdivision", "municipalities"], category: "Places", plain: "A city, town or other local government. Statistics Canada counts them as census subdivisions (CSDs).", source: { name: "Statistics Canada — Census dictionary", url: "https://www12.statcan.gc.ca/census-recensement/2021/ref/dict/index-eng.cfm" } },
  { id: "cma", term: "CMA", aliases: ["census metropolitan area", "CMA/CA", "census agglomeration"], category: "Places", plain: "A census metropolitan area: a core city of 50,000+ and the towns tied to it by commuting (100,000+ people in total). Smaller ones are census agglomerations (CAs).", source: { name: "Statistics Canada — Census dictionary", url: "https://www12.statcan.gc.ca/census-recensement/2021/ref/dict/az/Definition-eng.cfm?ID=geo009" } },
  { id: "census-division", term: "Census division", aliases: ["census divisions", "CD"], category: "Places", plain: "A county-sized region (a county, regional district or similar) used to publish census data.", source: { name: "Statistics Canada — Census dictionary", url: "https://www12.statcan.gc.ca/census-recensement/2021/ref/dict/index-eng.cfm" } },
  { id: "census", term: "Census", aliases: ["Census 2021"], category: "Data", plain: "Statistics Canada's count of everyone, every five years. Most map colours come from the 2021 Census.", source: { name: "Statistics Canada", url: "https://www12.statcan.gc.ca/census-recensement/index-eng.cfm" } },
  { id: "gdp", term: "GDP", aliases: ["gross domestic product"], category: "Economy", plain: "The value of everything produced in a year. On the map it is the Gold yield." },
  { id: "unemployment", term: "Unemployment rate", aliases: ["unemployment"], category: "Economy", plain: "People looking for work, as a share of everyone working or looking for work." },
  { id: "lens", term: "Lens", aliases: ["lenses"], category: "Using canciv", plain: "A way of recolouring the map by one measure. Darker means more; grey means no data." },
  { id: "csd", term: "CSD", aliases: ["census subdivision", "CSDs"], category: "Places", plain: "A census subdivision: Statistics Canada's unit for one municipality (a city, town, township or reserve)." , source: { name: "Statistics Canada: Standard Geographical Classification", url: "https://www.statcan.gc.ca/en/subjects/standard/sgc/2021/introduction" } },
  { id: "pr", term: "Permanent resident (PR)", aliases: ["PR", "permanent residents", "PR admissions"], category: "Immigration", plain: "Someone allowed to live in Canada permanently, but not yet a citizen. Ottawa sets how many are admitted each year in the Immigration Levels Plan." },
  { id: "npr", term: "Non-permanent resident (NPR)", aliases: ["NPR", "NPRs", "non-permanent residents"], category: "Immigration", plain: "People in Canada on a temporary permit: international students, temporary workers and asylum claimants." },
  { id: "dc", term: "Development charge (DC)", aliases: ["DC", "DCs", "development charges"], category: "Cities and towns", plain: "A one-time fee a municipality charges on new building to pay for the pipes, roads and parks growth needs." },
  { id: "mtsa", term: "MTSA", aliases: ["major transit station area"], category: "Cities and towns", plain: "Major transit station area: the land around a rapid-transit stop where Ontario requires minimum densities." },
  { id: "low-income", term: "Low income (LIM-AT)", aliases: ["low income", "LIM-AT"], category: "Economy", plain: "People whose after-tax household income, adjusted for household size, is below half the national median." },
  ...Object.entries(LEVELS).map(([k, L]) => ({ id: `trust-${k}`, term: `${L.glyph} ${L.label}`, category: "Trust markers", plain: L.what })),
];

let CATS = new Map(); // category id → display name, from codex.json "categories"
const norm = (e) => {
  if (!e) return null;
  const term = e.term || e.name || e.title;
  if (!term) return null;
  const src = e.source && typeof e.source === "object" ? e.source : Array.isArray(e.sources) ? e.sources[0] : Array.isArray(e.links) && e.links[0] ? { name: e.links[0].label, url: e.links[0].url } : e.url ? { url: e.url } : typeof e.source === "string" ? { name: e.source } : null;
  return {
    id: String(e.id || term).toLowerCase().replace(/[^a-z0-9]+/g, "-"),
    term,
    category: CATS.get(e.category) || e.category || e.group || "Terms",
    plain: e.plain || e.summary || e.short || e.definition || "",
    body: e.definition && (e.plain || e.summary) ? e.definition : e.body || e.text || "",
    example: e.example || e.canciv_example || "",
    aliases: [...(Array.isArray(e.aliases) ? e.aliases : []), ...(Array.isArray(e.terms) ? e.terms.filter((t) => typeof t === "string" && !/_/.test(t)) : [])],
    source: src ? { name: src.name || src.title || src.publisher || "Source", url: src.url || src.href || "" } : null,
    trust: e.trust || "",
  };
};

export function initCodex({ onFly } = {}) {
  let entries = STARTER.map(norm);
  let byId = new Map(entries.map((e) => [e.id, e]));
  let fromFile = false;
  let learned = {};
  try { learned = JSON.parse(localStorage.getItem(LEARNED_KEY) || "{}") || {}; } catch { learned = {}; }
  const saveL = () => { try { localStorage.setItem(LEARNED_KEY, JSON.stringify(learned)); } catch { /* fine */ } };
  const subs = new Set();

  // Fetched on first use (opening the Codex), so a build without codex.json costs nothing at landing.
  let fetched = false;
  const fetchFile = () => { if (fetched) return; fetched = true;
    // A directory listing (dev servers) tells us whether codex.json exists, so a build without it logs no 404.
    fetch("data/", { cache: "no-store" }).then((r) => (r.ok && /html/.test(r.headers.get("content-type") || "") ? r.text() : "?")).catch(() => "")
      .then((list) => (list === "?" || list.includes("codex.json") ? fetch("data/codex.json").then((r) => (r.ok ? r.json() : null)) : null))
      .catch(() => null).then((d) => {
    if (Array.isArray(d?.categories)) CATS = new Map(d.categories.map((c) => [c.id, c.name]));
    const list = Array.isArray(d) ? d : d?.entries || d?.terms || null;
    if (!Array.isArray(list) || !list.length) return;
    const got = list.map(norm).filter(Boolean);
    const ids = new Set(got.map((e) => e.id));
    const words = new Set(got.flatMap((e) => [e.term, ...e.aliases].map((w) => w.toLowerCase())));
    const keep = entries.filter((e) => !ids.has(e.id) && (e.category === "Trust markers" || ![e.term, ...e.aliases].some((w) => words.has(w.toLowerCase()))));
    entries = [...got, ...keep];
    byId = new Map(entries.map((e) => [e.id, e]));
    fromFile = true;
    matcher = null;
    if (!modal.hidden) render();
    subs.forEach((fn) => fn("loaded"));
  }); };

  (window.requestIdleCallback || ((f) => setTimeout(f, 1500)))(() => fetchFile(), { timeout: 4000 });

  // ---- modal ---------------------------------------------------------------------------------------------------
  const modal = document.createElement("div");
  modal.id = "codex";
  modal.className = "modal codex-modal";
  modal.hidden = true;
  modal.innerHTML = `<div class="codex-card panel" role="dialog" aria-modal="true" aria-labelledby="codex-title">
    <button class="close icon-btn" data-close aria-label="Close the Codex">✕</button>
    <h2 id="codex-title"><span aria-hidden="true">📖</span> Codex <span class="cx-count"></span></h2>
    <div class="cx-tabs" role="tablist"><button role="tab" data-tab="learned">Learned</button><button role="tab" data-tab="all">All terms</button>
      <input type="search" class="cx-q" placeholder="Find a term" aria-label="Find a term"></div>
    <div class="cx-body"><nav class="cx-list" aria-label="Terms"></nav><article class="cx-entry" tabindex="-1"></article></div>
  </div>`;
  document.body.appendChild(modal);
  let tab = "learned", sel = null, restore = null;
  const q = modal.querySelector(".cx-q");

  function render() {
    const n = Object.keys(learned).filter((id) => byId.has(id)).length;
    modal.querySelector(".cx-count").textContent = `${n} / ${entries.length} learned`;
    modal.querySelectorAll("[data-tab]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === tab)));
    const needle = q.value.trim().toLowerCase();
    let list = tab === "learned" ? entries.filter((e) => learned[e.id]).sort((a, b) => learned[b.id].at - learned[a.id].at) : [...entries].sort((a, b) => a.category.localeCompare(b.category) || a.term.localeCompare(b.term));
    if (needle) list = list.filter((e) => (e.term + " " + e.plain + " " + e.aliases.join(" ")).toLowerCase().includes(needle));
    const nav = modal.querySelector(".cx-list");
    if (!list.length) {
      nav.innerHTML = `<p class="muted">${tab === "learned" ? "Nothing yet. Terms you meet on the map land here." : "No match."}</p>`;
    } else {
      let cat = "";
      nav.innerHTML = list.map((e) => {
        const h = tab === "all" && e.category !== cat ? `<h4>${esc((cat = e.category))}</h4>` : "";
        return `${h}<button type="button" data-id="${esc(e.id)}" class="${e.id === sel ? "on" : ""}">${learned[e.id] ? "" : '<i class="cx-new" aria-hidden="true"></i>'}${esc(e.term)}</button>`;
      }).join("");
    }
    const e = byId.get(sel) || list[0];
    const art = modal.querySelector(".cx-entry");
    if (!e) { art.innerHTML = `<p class="muted">The Codex fills in as you explore: open places, try lenses, hover the small marks beside numbers.</p>`; return; }
    sel = e.id;
    nav.querySelector(`[data-id="${CSS.escape(e.id)}"]`)?.classList.add("on");
    const L = learned[e.id];
    art.innerHTML = `<div class="cx-cat">${esc(e.category)}</div><h3>${esc(e.term)}</h3>
      <p class="cx-plain">${esc(e.plain)}</p>${e.body ? `<p>${esc(e.body)}</p>` : ""}
      ${e.example ? `<p class="cx-ex"><b>In canciv:</b> ${esc(e.example)}</p>` : ""}
      ${L ? `<p class="cx-met">You met this ${L.where ? `in ${esc(L.where)}` : "while exploring"} · ${new Date(L.at).toLocaleDateString("en-CA")}</p>` : ""}
      ${e.source ? `<p class="cx-src">Source: ${e.source.url ? `<a href="${esc(e.source.url)}" target="_blank" rel="noopener">${esc(e.source.name)} ↗</a>` : esc(e.source.name)}</p>` : ""}
      ${!fromFile ? `<p class="cx-foot muted">Starter Codex: the full civics Codex loads here when it is built.</p>` : ""}`;
  }
  modal.addEventListener("click", (e) => {
    if (e.target === modal || e.target.closest("[data-close]")) return close();
    const t = e.target.closest("[data-tab]");
    if (t) { tab = t.dataset.tab; sel = null; return render(); }
    const b = e.target.closest(".cx-list [data-id]");
    if (b) { sel = b.dataset.id; render(); }
  });
  q.addEventListener("input", () => { sel = null; render(); });

  function open(id) {
    if (id && byId.has(id)) { sel = id; tab = learned[id] ? "learned" : "all"; learn(id, "the Codex"); }
    else if (!Object.keys(learned).length) tab = "all";
    fetchFile();
    restore = document.activeElement;
    modal.hidden = false;
    render();
    modal.querySelector("[data-close]").focus();
    subs.forEach((fn) => fn("open"));
  }
  function close() {
    if (modal.hidden) return;
    modal.hidden = true;
    if (restore && document.contains(restore)) restore.focus();
  }

  // ---- learning ------------------------------------------------------------------------------------------------
  function learn(id, where = "") {
    if (!byId.has(id) || learned[id]) return false;
    learned[id] = { at: Date.now(), where };
    saveL();
    subs.forEach((fn) => fn("learn", id));
    return true;
  }
  let matcher = null;
  const buildMatcher = () => {
    const pairs = [];
    for (const e of entries) {
      if (e.category === "Trust markers") continue;
      for (const w of [e.term, ...e.aliases]) if (w && w.length >= 3) pairs.push([w, e.id]);
    }
    pairs.sort((a, b) => b[0].length - a[0].length);
    const rx = new RegExp(`\\b(${pairs.map(([w]) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})\\b`, "gi");
    const map = new Map(pairs.map(([w, id]) => [w.toLowerCase(), id]));
    return { rx, map };
  };
  // Record terms that appear in a surface the user opened (e.g. "Ontario panel"). Silent: no popups.
  function scan(el, where) {
    if (!el || !el.textContent) return 0;
    matcher ||= buildMatcher();
    let n = 0;
    const text = el.textContent.slice(0, 20000);
    for (const m of text.matchAll(matcher.rx)) {
      const id = matcher.map.get(m[1].toLowerCase());
      if (id && learn(id, where)) n++;
    }
    return n;
  }

  // Resolve a word ("CMA", "development charges") to an entry id.
  function resolve(word) {
    if (!word) return null;
    if (byId.has(word)) return word;
    matcher ||= buildMatcher();
    return matcher.map.get(String(word).toLowerCase()) || null;
  }
  // HTML for a jargon term that opens its Codex entry (dotted underline; quiet).
  function link(word, label = word) {
    const id = resolve(word);
    return id ? `<button type="button" class="cx-term" data-codex="${esc(id)}" title="What is ${esc(word)}? Open the Codex">${esc(label)}</button>` : esc(label);
  }
  // Wrap the first occurrence of each listed acronym inside el in a Codex link. Idempotent.
  const ACRO = ["LIM-AT", "MTSA", "CMAs", "CMA", "CSDs", "CSD", "NPRs", "NPR", "PR", "DCs", "DC", "CDs", "CD"];
  const acroRx = new RegExp(`(^|[^\\w-])(${ACRO.join("|")})(?![\\w-])`);
  function annotate(el) {
    if (!el) return 0;
    const seen = new Set([...el.querySelectorAll(".cx-term")].map((b) => b.dataset.codex));
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => n.parentElement?.closest("button, a, input, textarea, select, svg, script, style, .cx-term, [data-no-codex], canvas") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT,
    });
    const todo = [];
    for (let n; (n = walker.nextNode()) && todo.length < 40;) if (acroRx.test(n.nodeValue)) todo.push(n);
    let k = 0;
    for (const n of todo) {
      const m = n.nodeValue.match(acroRx);
      if (!m) continue;
      const id = resolve(m[2]) || resolve(m[2].replace(/s$/, ""));
      if (!id || seen.has(id)) continue;
      seen.add(id);
      const at = m.index + m[1].length;
      const rest = n.splitText(at);
      rest.nodeValue = rest.nodeValue.slice(m[2].length);
      const b = document.createElement("button");
      b.type = "button"; b.className = "cx-term"; b.dataset.codex = id; b.textContent = m[2];
      b.title = `What is ${m[2]}? Open the Codex`;
      rest.parentNode.insertBefore(b, rest);
      k++;
    }
    return k;
  }
  // Any [data-codex] in the page opens that entry (trust cards, advisor copy, panels).
  document.addEventListener("click", (e) => {
    const t = e.target.closest?.("[data-codex]");
    if (!t || t.closest("#codex .cx-list, .tc-codex")) return;
    e.preventDefault(); e.stopPropagation();
    open(resolve(t.dataset.codex) || t.dataset.codex);
  }, true);

  return {
    resolve, link, annotate, load: fetchFile,
    open, close, toggle: (id) => (modal.hidden ? open(id) : close()), learn, scan, render,
    on: (fn) => (subs.add(fn), () => subs.delete(fn)),
    get isOpen() { return !modal.hidden; },
    get learnedCount() { return Object.keys(learned).filter((id) => byId.has(id)).length; },
    get size() { return entries.length; },
    get fromFile() { return fromFile; },
    has: (id) => byId.has(id),
  };
}
