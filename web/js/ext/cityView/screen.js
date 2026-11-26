// The city screen: a docked dashboard (a bottom sheet on phones) with the header (and its city-type badge),
// Citizens (figure rows from citizens.json), Districts (districts.json + military.json), Economy, Workforce,
// Resources and Compare. Plain HTML strings + inline SVG charts; render(el, model, handlers) fills `el`. The
// citizens and districts files load on demand (h.loadData) and fill their sections when they arrive.
import { dollars, esc, int, pct } from "../../format.js";
import { compact, money, popShort, yieldValue } from "./fmt.js";
import { icon, glyph } from "../../ui/icon.js";
import { css } from "../../color.js";
import { isCapital } from "../../world.js";
import { sparkline, meter, bar } from "./charts.js";
import { popSeries, rankCount, resourceValue, LAND } from "./model.js";
import { citizensHtml, mountCitizens } from "./citizens.js";
import { badgeHtml, cityDistricts, districtsHtml } from "./districts.js";
import { cityLivingHtml, loadLiving } from "../../ui/living.js";

const TABS = [
  ["profile", "Profile", "l-income"],
  ["citizens", "Citizens", "pop"],
  ["living", "Living", "l-poverty"],
  ["districts", "Districts", "l-developed"],
  ["economy", "Economy", "y-gold"],
  ["workforce", "Workforce", "y-production"],
  ["resources", "Resources", "resources"],
  ["compare", "Compare", "layers"],
];

// Rank group wording: "CMAs and CAs" for metros, "municipalities" for a municipality (set by render()).
let GROUP = "CMAs and CAs";
const tabsFor = (m) => TABS.filter(([id]) => id !== "profile" || m.city.muni);
const signed = (g, d = 1) => (g == null ? "–" : `${g >= 0 ? "+" : "−"}${Math.abs(g * 100).toFixed(d)}%`);
const rankCache = new WeakMap();
function countOf(cities, key) {
  let m = rankCache.get(cities);
  if (!m) rankCache.set(cities, (m = new Map()));
  if (!m.has(key)) m.set(key, rankCount(cities, key));
  return m.get(key);
}

function rankBadge(rank, of, label, tip) {
  if (rank == null) return "";
  const tier = rank <= 10 ? "gold" : rank <= 50 ? "silver" : "bronze";
  return `<div class="cv-rank ${tier}" title="${esc(tip || `${label}: #${rank} of ${of} ${GROUP} (1 = highest)`)}">
    <span class="cv-medal">#${rank}</span><span class="cv-rank-l">${esc(label)}</span></div>`;
}

function lqBadge(lq) {
  if (lq == null) return "";
  const tip = `Location quotient: this share is ${lq.toFixed(2)}× the Canadian share`;
  const cls = lq >= 1.25 ? "hi" : lq <= 0.75 ? "lo" : "mid";
  return `<span class="cv-lq ${cls}" title="${esc(tip)}">×${lq.toFixed(1)}</span>`;
}

function medallion(id, fallback, bg, size = 18) {
  return `<span class="cv-med" style="--bg:${esc(bg)}">${icon(id, fallback, { size })}</span>`;
}

// --- header --------------------------------------------------------------------------------------------------------
function header(m) {
  const c = m.city, n = m.nation.nation;
  const cities = m.cityList;
  const col = css(m.stateRGB);
  const chips = m.states.map((s) => (s.index >= 0
    ? `<button class="chip" data-state="${s.index}" title="Open ${esc(s.name)}">${esc(s.abbr)}</button>`
    : `<span class="chip">${esc(s.abbr)}</span>`)).join("");
  const g = Number.isFinite(c.growth) ? c.growth : null;
  const yrs = Array.isArray(c.growth_years) ? c.growth_years : null;
  const growth = g == null ? "" : `<span class="cv-growth ${g >= 0 ? "good" : "bad"}" title="Population change ${yrs ? `${yrs[0]}–${yrs[1]}` : ""}, ${c.muni ? "Census counts on 2021 boundaries" : "StatCan population estimates"}. Canada: ${signed(n.growth)}">${g >= 0 ? "▲" : "▼"} ${Math.abs(g * 100).toFixed(1)}%${yrs ? ` <small>since ${yrs[0]}</small>` : ""}</span>`;
  const perCap = c.gdp != null && c.population ? c.gdp / c.population : null;
  const r = c.ranks || {};
  const N = (k) => countOf(cities, k);
  return `
  <div class="sheet-grip cv-grip" aria-hidden="true"></div>
  <header class="cv-head" style="--sc:${col}">
    <div class="cv-ribbon" aria-hidden="true"></div>
    <button class="icon-btn cv-close" data-close aria-label="Close the City View (Esc)" title="Back to the map (Esc)">${icon("close", "✕", { size: 13 })}</button>
    <div class="cv-kind">City View · ${c.muni ? "Municipality (census subdivision)" : c.metro === false ? "Census agglomeration (CA)" : "Census metropolitan area (CMA)"}</div>
    <div class="cv-title">
      <div class="cv-crest" aria-hidden="true"><span>${esc(popShort(c.population))}</span></div>
      <div class="cv-tt">
        <h2 class="cv-name" tabindex="-1">${isCapital(c) ? `<span class="cv-cap" title="National capital">★</span> ` : ""}${esc(c.name)}</h2>
        <div class="cv-full">${esc(c.full || "")}</div>
        ${c.muni ? (c.cma ? `<button type="button" class="cv-parent" data-parent="${esc(c.cma)}" title="Open the ${esc(c.cma_name)} ${esc(c.cma_kind || "CMA")} in the City View">Part of ${esc(c.cma_name)} ${esc(c.cma_kind || "CMA")} ›</button>`
    : `<span class="cv-parent none">Not part of a CMA or CA</span>`) : ""}
        <div class="cv-typeslot" data-ctype></div>
        ${chips ? `<div class="chips">${chips}</div>` : ""}
      </div>
    </div>
    <div class="cv-headline">
      <div class="cv-big"><span class="lbl">${icon("pop", "👥", { size: 13 })} Population${c.muni ? ` ${c.population_year || 2021}` : ""}</span><b>${int(c.population)}</b>${growth}${c.muni && c.population_2025 != null ? `<small class="cv-est" title="${esc(c.population_note || "")}">2025 estimate: ${int(c.population_2025)}</small>` : ""}</div>
      <div class="cv-big"><span class="lbl" title="${c.muni ? esc(c.gdp_note || "Estimate") : ""}">${icon("y-gold", "💰", { size: 13 })} GDP${c.gdp_year ? ` ${c.gdp_year}` : ""}${c.muni ? " (est.)" : ""}</span><b>${money(c.gdp)}</b>${
        perCap != null ? `<span class="cv-sub">${money(perCap)} per person</span>` : ""}</div>
    </div>
    <div class="cv-ranks" aria-label="Ranks among ${cities.length} ${GROUP}">
      ${rankBadge(r.population, N("population"), "Population")}
      ${rankBadge(r.gdp, N("gdp"), "GDP")}
      ${rankBadge(r.gdp_per_capita, N("gdp_per_capita"), "GDP / person")}
      ${rankBadge(r.growth, N("growth"), "Growth", r.growth != null ? `Growth: #${r.growth} of ${N("growth")} (1 = fastest growing)` : "")}
    </div>
  </header>
  <nav class="cv-tabs" aria-label="City View sections">
    ${tabsFor(m).map(([id, label, ic]) => `<button type="button" data-tab="${id}">${icon(ic, "•", { size: 14 })}<span>${label}</span></button>`).join("")}
  </nav>`;
}

// --- citizens ------------------------------------------------------------------------------------------------------
function citizens(m) {
  const c = m.city, n = m.nation.nation;
  const series = popSeries(c);
  const ch = series.length >= 2 ? series.at(-1).value / series[0].value - 1 : null;
  // sub: the small line beside the value; by default the Canada value, left out when there is none.
  const row = (ic, fb, label, v, us, fmt, better, max, sub = us != null ? `CA ${fmt(us)}` : "", tick = us) => `
    <div class="cv-stat">
      <div class="cv-stat-top"><span class="sl">${icon(ic, fb, { size: 14 })}${esc(label)}</span>
        <span class="sv"><b>${v == null ? "–" : fmt(v)}</b>${sub ? `<small>${sub}</small>` : ""}</span></div>
      ${meter(v, tick, max ?? Math.max(v || 0, us || 0) * 1.35, better)}
    </div>`;
  // Employed residents: no Canada figure to set beside a count, so the share of residents (and the Canadian share).
  const empShare = c.employed != null && c.population > 0 ? c.employed / c.population : null;
  const usEmpShare = n.employed != null && n.population > 0 ? n.employed / n.population : null;
  const empSub = empShare == null ? ""
    : `${pct(empShare)} of residents${usEmpShare != null ? ` · CA ${pct(usEmpShare)}` : ""}`;
  const multi = m.tiles.length > 1;
  const tilesNote = c.muni
    ? `The municipality is shown as one map hex at its main settlement (about ${compact(m.hexArea)} km²; its own land area is ${c.land_km2 != null ? `${int(c.land_km2)} km²` : "not available"}). Municipal boundaries are not drawn.`
    : multi
    ? `On the map each metro hex shows <b>≈ residents</b> (county population density × hex area, an estimate) and its
       <b>main land use</b> (share of the hex's land)${m.residentsSum > 0
        ? `. Together the ${m.tiles.length} hexes hold about ${compact(m.residentsSum)} people by that estimate` : ""}.`
    : `This metro fits inside one map hex (about ${compact(m.hexArea)} km²), shown with its city.`;
  return `
  <section class="cv-sec" id="cv-citizens" data-sec="citizens" aria-labelledby="cv-h-citizens">
    <h3 id="cv-h-citizens">${icon("pop", "👥", { size: 15 })}Citizens</h3>
    <div class="cv-citizens" data-citizens>${citizensHtml(m, undefined)}</div>
    <h4 class="cv-h4">Population</h4>
    <div class="cv-card">
      <div class="cv-card-h"><span>Population ${series.length ? `${series[0].year}–${series.at(-1).year}` : ""}</span>${
        ch != null ? `<span class="${ch >= 0 ? "good" : "bad"}">${signed(ch)}</span>` : ""}</div>
      ${sparkline(series, { fmt: (v) => popShort(v), title: `Population of ${c.name} by year` })}
      <p class="cv-note">${c.muni ? esc(c.population_note || "Census counts.") : "StatCan population estimates (July 1, today's metro borders). They differ slightly from the Census 2021 count above."}</p>
    </div>
    <div class="cv-stats">
      ${row("pop", "👥", "Employed residents", c.employed, null, int, null, c.population, empSub, usEmpShare != null ? usEmpShare * c.population : null)}
      ${row("unemployment", "😐", "Unemployment", c.unemployment, n.unemployment, (x) => pct(x), "low")}
      ${row("l-income", "💵", "Median household income", c.median_income, n.median_income, dollars, "high")}
      ${row("l-homeownership", "🔑", "Median rent / month", c.median_rent, n.median_rent, dollars, null)}
      ${row(null, "⚖️", "Rent burden (rent ÷ income)", c.rent_burden, n.rent_burden, (x) => pct(x), "low")}
    </div>
    <div class="cv-legend-tiles">${tileLegend(m)}<p>${tilesNote}</p></div>
    <h4 class="cv-h4">Member census divisions <span class="muted">(${(c.counties || []).length})</span></h4>
    <div class="cv-counties" data-counties><p class="muted cv-note">Loading census divisions…</p></div>
  </section>`;
}

function tileLegend(m) {
  const counts = new Map();
  for (const t of m.tiles) if (t.land) counts.set(t.land.key, (counts.get(t.land.key) || 0) + 1);
  return `<div class="cv-tl">${LAND.filter((g) => counts.has(g.key)).map((g) =>
    `<span class="cv-tl-i"><i style="background:${esc(m.landColor(g.key))}"></i>${esc(g.label)} <small>${counts.get(g.key)}</small></span>`).join("")}</div>`;
}

export function countiesTable(m, data) {
  const c = m.city;
  if (!data || !Array.isArray(data.rows)) return `<p class="muted cv-note">Census division table not available.</p>`;
  const col = Object.fromEntries(data.columns.map((k, j) => [k, j]));
  const want = new Set(c.counties || []);
  const rows = data.rows.filter((r) => want.has(r[col.geoid])).sort((a, b) => (b[col.population] || 0) - (a[col.population] || 0));
  if (!rows.length) return `<p class="muted cv-note">No census-division rows for this metro.</p>`;
  const maxPop = rows[0][col.population] || 1;
  const show = rows.slice(0, 8);
  const vint = data.vintage ? ` (${esc(data.vintage)})` : "";
  return `<div class="cv-ctable" role="table" aria-label="Member census divisions">
    <div class="cv-cr cv-cr-h" role="row"><span role="columnheader">Census division</span><span role="columnheader">People</span><span role="columnheader">/km²</span><span role="columnheader">Income</span></div>
    ${show.map((r) => `<div class="cv-cr" role="row">
      <span role="cell" class="cv-cn">${esc(r[col.name])} <small>${esc(r[col.state])}</small>${bar(r[col.population] / maxPop, "var(--sc, #c9a45c)")}</span>
      <span role="cell">${compact(r[col.population])}</span><span role="cell">${r[col.density] != null ? int(r[col.density]) : "–"}</span>
      <span role="cell">${money(r[col.income])}</span></div>`).join("")}
    ${rows.length > show.length ? `<p class="muted cv-note">and ${rows.length - show.length} more.</p>` : ""}
    <p class="cv-note">Census 2021 census-division figures${vint}.</p>
  </div>`;
}

// --- districts -----------------------------------------------------------------------------------------------------
function districts(m) {
  return `
  <section class="cv-sec" id="cv-districts" data-sec="districts" aria-labelledby="cv-h-districts">
    <h3 id="cv-h-districts">${icon("l-developed", "🏙", { size: 15 })}Districts</h3>
    <div data-districts>${districtsHtml(m, undefined, null)}</div>
  </section>`;
}

// --- economy -------------------------------------------------------------------------------------------------------
function economy(m) {
  const c = m.city, nat = m.nation, n = nat.nation;
  const r = c.ranks || {};
  const cities = m.cityList;
  const perCap = c.gdp != null && c.population ? c.gdp / c.population : null;
  const usPerCap = n.gdp && n.population ? n.gdp / n.population : null;
  const yields = nat.yields.map((y) => {
    const v = c.yields?.[y.key];
    const rk = r[y.key];
    return `<div class="cv-yield" style="--yc:${esc(y.color)}" title="${esc(y.label)}: ${esc(y.description || "")}">
      <div class="ico">${glyph(y, 20)}</div><div class="val">${yieldValue(y, v)}</div>
      <div class="lbl">${esc(y.key === "gold" ? "GDP" : y.label)}</div>
      ${rk != null ? `<div class="rk">#${rk} <small>of ${countOf(cities, y.key)}</small></div>` : ""}</div>`;
  }).join("");
  const gi = m.gdpInds;
  const maxShare = gi.length ? Math.max(...gi.map((d) => Math.max(d.share, d.natShare))) : 1;
  const gdpRow = (d) => d.undisclosed
    ? `<div class="cv-ind und" title="Statistics Canada withholds some figures to protect individual businesses: ${esc(d.missing.map((k) => nat.industries?.[k] || k).join(", ") || "several industries")}. This is the metro's GDP minus every disclosed industry.">
      <span class="cv-ind-ic" style="--bg:${esc(d.color)}">${icon(d.icon, "?", { size: 13 })}</span>
      <span class="cv-ind-n">${esc(d.short)}</span>
      <span class="cv-ind-v">${money(d.value)} <small>${pct(d.share, 0)}</small></span>
      ${bar(d.share / maxShare, "#7c8494", 0)}
    </div>`
    : `<div class="cv-ind" title="${esc(d.label)}: ${money(d.value)} (${pct(d.share)} of the metro's GDP ; Canada ${pct(d.natShare)})${d.estimated ? ". Includes an estimate for small census divisions whose figure is withheld." : ""}">
      <span class="cv-ind-ic" style="--bg:${esc(d.color)}">${icon(d.icon, "•", { size: 13 })}</span>
      <span class="cv-ind-n">${esc(d.short)}${lqBadge(d.lq)}</span>
      <span class="cv-ind-v">${d.estimated ? "≈" : ""}${money(d.value)} <small>${pct(d.share, 0)}</small></span>
      ${bar(d.share / maxShare, d.lq != null && d.lq >= 1.25 ? "#9fd76a" : "#c9a45c", d.natShare / maxShare)}
    </div>`;
  return `
  <section class="cv-sec" id="cv-economy" data-sec="economy" aria-labelledby="cv-h-economy">
    <h3 id="cv-h-economy">${icon("y-gold", "💰", { size: 15 })}Economy</h3>
    <div class="cv-gdp">
      <div><span class="lbl">GDP${c.gdp_year ? ` (${c.gdp_year})` : ""}</span><b>${money(c.gdp)}</b>${r.gdp != null ? `<small>#${r.gdp} of ${countOf(cities, "gdp")}</small>` : ""}</div>
      <div><span class="lbl">GDP per person</span><b>${money(perCap)}</b>${
        usPerCap ? `<small class="${perCap >= usPerCap ? "good" : "bad"}">CA ${money(usPerCap)}</small>` : ""}</div>
      <div><span class="lbl">Share of Canadian GDP</span><b>${c.gdp != null && n.gdp ? pct(c.gdp / n.gdp, 2) : "–"}</b><small>${pct(c.population / n.population, 2)} of people</small></div>
    </div>
    <h4 class="cv-h4">Yields <span class="muted">rank among CMAs/CAs</span></h4>
    <div class="cv-yields">${yields}</div>
    <h4 class="cv-h4">GDP by industry <span class="muted">tick = Canadian share</span></h4>
    ${gi.length ? `<div class="cv-inds">${gi.slice(0, 8).map(gdpRow).join("")}</div>
      ${gi.length > 8 ? `<details class="cv-more"><summary>All ${gi.length} industries</summary><div class="cv-inds">${gi.slice(8).map(gdpRow).join("")}</div></details>` : ""}`
      : `<p class="muted cv-note">No industry breakdown for this metro.</p>`}
    <p class="cv-note">${esc(nat.gdp_vintage || "StatCan GDP (estimate below the province level)")}, current Canadian dollars, counted where the work is done; shares are of the metro's total GDP. ×N = the industry's share of GDP compared with its share of Canadian GDP.${
      gi.some((d) => d.estimated) ? " ≈ includes an estimate where a figure is withheld (its sector total, split in national proportions)." : ""}${
      gi.some((d) => d.undisclosed) ? " Undisclosed = GDP withheld for confidentiality." : ""}</p>
  </section>`;
}

// --- workforce -----------------------------------------------------------------------------------------------------
function workforce(m) {
  const cards = m.inds.map((d) => {
    const spec = d.lq != null && d.lq >= 1.25;
    return `<div class="cv-bld${spec ? " spec" : ""}" title="${esc(d.label)}: ${int(d.jobs)} residents work here (${pct(d.share)} ; Canada ${pct(d.natShare)})">
      ${medallion(d.icon, "•", d.color, 17)}
      <div class="cv-bld-t"><span class="cv-bld-n">${esc(d.short)}</span>
        <span class="cv-bld-v">${compact(d.jobs)} <small>${pct(d.share, 1)}</small></span></div>
      ${lqBadge(d.lq)}
    </div>`;
  }).join("");
  return `
  <section class="cv-sec" id="cv-workforce" data-sec="workforce" aria-labelledby="cv-h-workforce">
    <h3 id="cv-h-workforce">${icon("y-production", "⚙️", { size: 15 })}Workforce</h3>
    <p class="cv-lead">Where the metro's ${int(m.city.employed)} employed residents work, by industry. <span class="cv-lq hi">×N</span> compares an industry's share of jobs with its Canadian share.</p>
    <div class="cv-blds">${cards || `<p class="muted cv-note">No industry data.</p>`}</div>
    <p class="cv-note">${esc(m.nation.vintage)}, industry of employed residents (counted where they live). The map's districts come from jobs counted where the employers are (StatCan Business Counts, estimated): see Districts.</p>
  </section>`;
}

// --- resources -----------------------------------------------------------------------------------------------------
function resources(m) {
  const list = m.sites.map((s, k) => {
    const t = s.type;
    const val = resourceValue(s.item, t, compact);
    return `<button type="button" class="cv-site" data-site="${k}" title="Fly to ${esc(s.item.name)}">
      <span class="cv-med" style="--bg:${esc(t?.color || "#3a4a5e")}">${glyph(t, 16)}</span>
      <span class="cv-site-t"><b>${esc(s.item.name)}</b><small>${esc(t?.name || s.item.type)}${s.item.state ? ` · ${esc(s.item.state)}` : ""}</small>
        ${s.item.detail ? `<small class="cv-site-d">${esc(s.item.detail)}</small>` : ""}</span>
      <span class="cv-site-v">${esc(val)}<i aria-hidden="true">›</i></span>
    </button>`;
  }).join("");
  const cats = {};
  for (const s of m.sites) cats[s.type?.category || "other"] = (cats[s.type?.category || "other"] || 0) + 1;
  const mw = m.sites.filter((s) => s.type?.unit === "MW").reduce((a, s) => a + (s.item.value || 0), 0);
  const summary = m.sites.length
    ? `<p class="cv-lead">${m.sites.length} mapped site${m.sites.length === 1 ? "" : "s"}${
      mw ? ` · ${mw >= 1000 ? `${(mw / 1000).toFixed(1)} GW` : `${Math.round(mw)} MW`} of mapped generating capacity` : ""}. Click one to fly there.</p>`
    : `<p class="muted cv-note">No mapped resource sites in this metro. Only large sites are mapped (each type has a size threshold).</p>`;
  return `
  <section class="cv-sec" id="cv-resources" data-sec="resources" aria-labelledby="cv-h-resources">
    <h3 id="cv-h-resources">${icon("resources", "⛏️", { size: 15 })}Resources</h3>
    ${summary}
    <div class="cv-sites">${list}</div>
    ${m.sites.length ? `<p class="cv-note">Sites whose hex centre lies in one of the metro's census divisions. Mapped sites only, not the metro's full capacity.</p>` : ""}
  </section>`;
}

// --- compare -------------------------------------------------------------------------------------------------------
const COMPARE = {
  size: [
    ["Population", (c) => c.population, (v) => popShort(v)],
    ["GDP / person", (c) => (c.gdp != null && c.population ? c.gdp / c.population : null), money],
    ["Income", (c) => c.median_income, money],
    ["Growth", (c) => (Number.isFinite(c.growth) ? c.growth : null), (v) => signed(v)],
  ],
  housing: [
    ["Rent / mo", (c) => c.median_rent, (v) => (v == null ? "–" : "$" + int(v))],
    ["Rent burden", (c) => c.rent_burden, (v) => pct(v, 0)],
    ["Jobless", (c) => c.unemployment, (v) => pct(v)],
  ],
};

export function compareTable(m, set = "size") {
  const rows = [m.city, ...m.peers];
  const cols = COMPARE[set] || COMPARE.size;
  const max = cols.map(([, f]) => Math.max(...rows.map((c) => Math.abs(f(c) ?? 0))) || 1);
  return `<div class="cv-cmp" role="table" aria-label="${esc(m.city.name)} and its peers">
    <div class="cv-cmp-r cv-cmp-h" role="row"><span role="columnheader">${m.city.muni ? "Municipality" : "Metro"}</span>${cols.map(([l]) => `<span role="columnheader">${esc(l)}</span>`).join("")}</div>
    ${rows.map((c, k) => `<div class="cv-cmp-r${k === 0 ? " me" : ""}" role="row">
      <span role="cell">${k === 0 ? `<b class="cv-cmp-n">${esc(c.name)}</b>` : `<button type="button" class="cv-cmp-n" data-peer="${esc(c.id)}" title="Open ${esc(c.full || c.name)} in the City View">${esc(c.name)}</button>`}<small>${esc((c.states || []).join("–"))}</small></span>
      ${cols.map(([, f, fmt], j) => {
        const v = f(c);
        const col = v != null && v < 0 ? "#f08a6a" : k === 0 ? "#ecd08e" : "#8fa6bd";
        return `<span role="cell"><em>${v == null ? "–" : esc(fmt(v))}</em>${bar(v == null ? 0 : Math.abs(v) / max[j], col)}</span>`;
      }).join("")}
    </div>`).join("")}
  </div>`;
}

function compare(m) {
  return `
  <section class="cv-sec" id="cv-compare" data-sec="compare" aria-labelledby="cv-h-compare">
    <h3 id="cv-h-compare">${icon("layers", "⚖️", { size: 15 })}Compare</h3>
    <p class="cv-lead">The ${m.peers.length} ${m.city.muni ? "municipalities" : "metros"} closest in population. Click one to open it.</p>
    <div class="cv-seg" role="group" aria-label="Metrics">
      <button type="button" data-set="size" aria-pressed="true">Size &amp; wealth</button>
      <button type="button" data-set="housing" aria-pressed="false">Housing &amp; jobs</button>
    </div>
    <div data-compare>${compareTable(m, "size")}</div>
  </section>`;
}

function footer(m) {
  const nat = m.nation;
  return `<div class="cv-foot">Sources: ${esc(nat.vintage)}${nat.gdp_vintage ? `; GDP: ${esc(nat.gdp_vintage)}` : ""}; Census population
    estimates; Census 2021 census-division figures; NRCan power-plant and mine sites. Ranks are among all ${m.cityList.length} ${GROUP} on the map.${m.city.muni ? ` Municipality figures: Census 2021 census-subdivision tables; GDP is an ESTIMATE (${esc(m.city.gdp_note || "")}); immigration: IRCC open data.` : ""}
    <a href="#" data-pedia>Almanac ›</a></div>`;
}

/**
 * Fill the dock. handlers: {onClose, onState(idx), onPeer(id), onSite(site), onSiteHover(site|null), onPedia,
 * loadCounties() → Promise<counties.json|null>, loadData(name) → Promise<data|null>, onDistricts(list)} (the
 * metro's districts once districts.json is in, for the map plaques).
 */
/**
 * Scrolls the dock to a section (its tab id, e.g. "districts"). Citizens and districts arrive later and change the
 * heights above, so the section is re-aligned as they do, for up to 4 s or until the user scrolls themselves.
 */
export function goToSection(el, id) {
  const sec = el?.querySelector(`[data-sec="${id}"]`);
  if (!sec) return false;
  const align = () => {
    const nav = el.querySelector(".cv-tabs");
    el.scrollTop = Math.max(0, sec.offsetTop - (nav?.offsetHeight || 0) - 4);
    el.onscroll?.(); // the tab spy (a scroll event is not always sent for a programmatic jump)
  };
  align();
  let ro = null;
  const stop = () => {
    ro?.disconnect();
    ro = null;
    for (const t of ["wheel", "touchstart", "keydown", "pointerdown"]) el.removeEventListener(t, stop);
  };
  for (const t of ["wheel", "touchstart", "keydown", "pointerdown"]) el.addEventListener(t, stop, { passive: true });
  if (typeof ResizeObserver === "function") {
    ro = new ResizeObserver(() => { if (sec.isConnected) align(); else stop(); });
    for (const c of el.children) ro.observe(c);
  }
  setTimeout(stop, 4000);
  return true;
}

// A municipality carries its own citizens row and districts row (municipalities.json); the shared files' labels,
// groups and catalogue are reused, with the municipality's row under its id.
function muniCitizens(c, data) {
  if (!c.muni || !data) return data;
  const rows = { ...(data.rows || {}), ...(c._citizensRows || {}) };
  return { ...data, rows, vintage: "Census of Population 2021 (municipal tables)", cities: { [c.id]: c.citizens || null } };
}
function muniDistricts(c, dd) {
  if (!c.muni || !dd) return dd;
  return { ...dd, cities: { ...dd.cities, [c.id]: c.districts || null } };
}

// --- municipality profile --------------------------------------------------------------------------------------
function profile(m) {
  const c = m.city, p = c.profile || {};
  const kv = (label, v, tip = "") => `<div class="cv-kv"${tip ? ` title="${esc(tip)}"` : ""}><span>${esc(label)}</span><b>${v == null || v === "" ? "–" : v}</b></div>`;
  const P = (x, d = 0) => (x == null ? null : pct(x, d));
  const inc = p.income || {}, age = p.age || {}, edu = p.education || {}, cm = p.commute, hs = p.housing, im = p.immigrants;
  const vm = p.visible_minority, lang = p.language_home, rel = p.religion;
  const list = (rows) => rows.filter(Boolean).join("");
  const imm = c.immigration || {};
  const yearly = (o) => Object.entries(o || {}).filter(([, v]) => Number.isFinite(v)).map(([y, v]) => ({ year: +y, value: v }));
  const partial = imm.partial_year;
  const prSeries = yearly(imm.pr_yearly).filter((x) => String(x.year) !== partial);
  const pgSeries = yearly(imm.pgwp_yearly).filter((x) => String(x.year) !== partial);
  const comb = imm.combined;
  const immHtml = prSeries.length >= 2
    ? `${sparkline(prSeries, { fmt: (v) => compact(v), title: `New permanent residents to ${c.name} by year` })}
       <p class="cv-note">New permanent residents by intended destination, per calendar year${partial && imm.pr_yearly?.[partial] != null ? ` (${partial} so far: ${int(imm.pr_yearly[partial])} to ${esc(imm.months?.[1] || "")})` : ""}. Post-graduation work permits: ${pgSeries.length ? pgSeries.slice(-3).map((x) => `${x.year} ${int(x.value)}`).join(", ") : "–"}. ${esc(imm.note || "")}</p>`
    : comb
      ? `<p class="cv-note">IRCC reports ${esc(comb.names.join(" and "))} under one name, so ${esc(c.name)}'s own series is not available. Combined new permanent residents: ${yearly(comb.pr_yearly).filter((x) => String(x.year) !== partial).slice(-4).map((x) => `${x.year} ${int(x.value)}`).join(", ") || "–"}.</p>`
      : `<p class="muted cv-note">No IRCC series for this municipality.</p>`;
  return `
  <section class="cv-sec" id="cv-profile" data-sec="profile" aria-labelledby="cv-h-profile">
    <h3 id="cv-h-profile">${icon("l-income", "📋", { size: 15 })}Profile <span class="muted">Census 2021</span></h3>
    <div class="cv-kvs">
      ${kv("Median household income (2020)", inc.median_household != null ? dollars(inc.median_household) : null, "98-10-0057, 2020 constant dollars")}
      ${kv("… after tax", inc.median_household_after_tax != null ? dollars(inc.median_household_after_tax) : null)}
      ${kv("Median age", age.median != null ? age.median.toFixed(1) : null)}
      ${kv("Under 15 / 65+", age.under_15 != null ? `${P(age.under_15)} / ${P(age.over_65)}` : null)}
      ${kv("Adults 25-64 with a bachelor's or higher", P(edu.bachelors_plus))}
      ${kv("Immigrants", im ? `${P(im.immigrant_share, 1)} <small>(${compact(im.immigrants)})</small>` : null, "98-10-0348, share of residents in private households")}
      ${kv("Arrived 2016-2021", im ? P(im.recent_share, 1) : null)}
      ${kv("Non-permanent residents", im ? P(im.non_permanent_share, 1) : null)}
      ${kv("Visible minority", vm ? P(vm.share, 1) : null)}
      ${kv("Commute: drive alone / transit", cm ? `${P(cm.shares.drove_alone)} / ${P(cm.shares.transit)}` : null)}
      ${kv("Average commute", cm?.avg_minutes != null ? `${cm.avg_minutes.toFixed(1)} min` : null)}
      ${kv("Homeowners", hs ? P(hs.owner) : null)}
      ${kv("Households in unaffordable housing", hs?.unaffordable_pct != null ? `${hs.unaffordable_pct.toFixed(1)}%` : null, "Shelter costs 30%+ of income (98-10-0259)")}
      ${kv("In core housing need", hs?.core_need_pct != null ? `${hs.core_need_pct.toFixed(1)}%` : null)}
      ${kv("Home language: English / French / other", lang ? `${P(lang.english)} / ${P(lang.french)} / ${P(lang.non_official)}` : null, "Language spoken most often at home (98-10-0229)")}
      ${kv("Density", c.density != null ? `${int(c.density)} /km²` : null)}
    </div>
    ${p.top_birth_countries ? `<h4 class="cv-h4">Top places of birth (immigrants)</h4><div class="cv-tags">${p.top_birth_countries.slice(0, 8).map(([n, v]) => `<span>${esc(n)} <small>${compact(v)}</small></span>`).join("")}</div>` : ""}
    ${vm?.top?.length ? `<h4 class="cv-h4">Visible minority groups</h4><div class="cv-tags">${vm.top.map(([n, , s]) => `<span>${esc(n)} <small>${P(s, 1)}</small></span>`).join("")}</div>` : ""}
    ${rel?.groups?.length ? `<h4 class="cv-h4">Religion</h4><div class="cv-tags">${list(rel.groups.slice(0, 6).map(([, n, , s]) => `<span>${esc(n)} <small>${P(s, 1)}</small></span>`))}</div>` : `<p class="muted cv-note">Religion is not published for this municipality (98-10-0354 covers larger places only).</p>`}
    <h4 class="cv-h4">Immigration (IRCC)</h4>
    ${immHtml}
    <p class="cv-note">Census 2021 long-form figures are 25% sample estimates rounded to 5. A dash means Statistics Canada did not publish the figure.</p>
  </section>`;
}

// --- living: low income, rents/vacancy/starts, crime, health-region life expectancy (living.json, on demand) -----
function livingSec(m) {
  return `
  <section class="cv-sec" id="cv-living" data-sec="living" aria-labelledby="cv-h-living">
    <h3 id="cv-h-living">${icon("l-poverty", "🏘", { size: 15 })}Living</h3>
    <div data-living><p class="muted cv-note">Loading…</p></div>
  </section>`;
}

export function render(el, m, h) {
  el.classList.add("cv-dock");
  el.style.setProperty("--sc", css(m.stateRGB));
  GROUP = m.city.muni ? "municipalities" : "CMAs and CAs";
  el.innerHTML = header(m) + (m.city.muni ? profile(m) : "") + citizens(m) + livingSec(m) + districts(m) + economy(m) + workforce(m) + resources(m) + compare(m) + footer(m);
  el.scrollTop = 0;

  el.querySelector("[data-close]").onclick = () => h.onClose();
  el.querySelector("[data-parent]")?.addEventListener("click", (e) => h.onPeer(e.currentTarget.dataset.parent));
  el.querySelectorAll("[data-state]").forEach((b) => (b.onclick = () => h.onState(+b.dataset.state)));
  el.querySelector("[data-pedia]").onclick = (e) => { e.preventDefault(); h.onPedia(); };

  // Sites: hover lights the hex on the map, click flies there.
  el.querySelectorAll("[data-site]").forEach((b) => {
    const s = m.sites[+b.dataset.site];
    b.onclick = () => h.onSite(s);
    b.onmouseenter = b.onfocus = () => h.onSiteHover(s);
    b.onmouseleave = b.onblur = () => h.onSiteHover(null);
  });

  // Compare: metric sets and peer links (delegated, the table is re-rendered).
  const cmp = el.querySelector("[data-compare]");
  el.querySelectorAll("[data-set]").forEach((b) => (b.onclick = () => {
    el.querySelectorAll("[data-set]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    cmp.innerHTML = compareTable(m, b.dataset.set);
  }));
  cmp.addEventListener("click", (e) => {
    const b = e.target.closest("[data-peer]");
    if (b) h.onPeer(b.dataset.peer);
  });

  // Tabs scroll to their section; the active tab follows the scroll position.
  const nav = el.querySelector(".cv-tabs");
  const tabs = [...el.querySelectorAll("[data-tab]")];
  const secs = tabs.map((t) => el.querySelector(`[data-sec="${t.dataset.tab}"]`));
  tabs.forEach((t, k) => (t.onclick = () => {
    const top = secs[k].offsetTop - nav.offsetHeight - 4;
    el.scrollTo({ top, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }));
  const spy = () => {
    const y = el.scrollTop + nav.offsetHeight + 24;
    let k = 0;
    secs.forEach((s, j) => { if (s.offsetTop <= y) k = j; });
    if (el.scrollTop + el.clientHeight >= el.scrollHeight - 4) k = secs.length - 1;
    tabs.forEach((t, j) => t.classList.toggle("on", j === k));
  };
  el.onscroll = spy;
  spy();

  // Citizens and districts arrive with their files (each loaded once, on demand).
  const czHost = el.querySelector("[data-citizens]");
  Promise.resolve(h.loadData?.("citizens")).then((d) => muniCitizens(m.city, d)).then((data) => {
    if (!czHost.isConnected) return;
    czHost.innerHTML = citizensHtml(m, data ?? null);
    mountCitizens(czHost, m, data);
  }, () => { if (czHost.isConnected) czHost.innerHTML = citizensHtml(m, null); });
  const dHost = el.querySelector("[data-districts]");
  const typeSlot = el.querySelector("[data-ctype]");
  Promise.all([h.loadData?.("districts"), Promise.resolve(h.loadData?.("military")).catch(() => null)]).then(([d0, mil]) => {
    const dd = muniDistricts(m.city, d0);
    if (!dHost.isConnected) return;
    dHost.innerHTML = districtsHtml(m, dd ?? null, mil ?? null);
    typeSlot.innerHTML = badgeHtml(m, dd ?? null);
    h.onDistricts?.(dd ? cityDistricts(dd, mil, m.city.id) : []);
  }, () => { if (dHost.isConnected) dHost.innerHTML = districtsHtml(m, null, null); });

  const lvHost = el.querySelector("[data-living]");
  if (h.loadData) {
    loadLiving(h.loadData).then(({ living }) => {
      if (lvHost.isConnected) lvHost.innerHTML = cityLivingHtml(living, m.city);
    }, () => { if (lvHost.isConnected) lvHost.innerHTML = cityLivingHtml(null, m.city); });
  } else lvHost.innerHTML = cityLivingHtml(null, m.city);

  // Member census divisions arrive with counties.json (loaded once, on demand).
  const host = el.querySelector("[data-counties]");
  Promise.resolve(h.loadCounties()).then((data) => {
    if (host.isConnected) host.innerHTML = countiesTable(m, data);
  }, () => { if (host.isConnected) host.innerHTML = `<p class="muted cv-note">Census division table not available.</p>`; });
}
