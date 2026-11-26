import { css } from "../color.js";
import { esc, popShort } from "../format.js";
import { isCapital } from "../world.js";
import { loadLiving, provinceHtml } from "./living.js";
import { yieldGrid, amenities, industries, gdpRow, popLine, growthSpan, showPanel } from "./infoPanel.js";

/**
 * Opens the panel for state `idx` (index into world.json states / states.json).
 * ctx: {w, nation, states (states.json or null), cities, onClose, onPedia, onCity(city)}
 */
export function openStatePanel(idx, ctx) {
  const { w, nation } = ctx;
  const n = nation.nation;
  const geo = w.raw.states[idx] || {};
  // states.json is in the same order as world.json states; fall back to matching by fips.
  let st = ctx.states?.[idx];
  if (st && geo.fips && st.fips && st.fips !== geo.fips) st = ctx.states.find((s) => s.fips === geo.fips);
  st = st || { ...geo };
  const name = st.name || geo.name || "Province";
  const abbr = st.abbr || geo.abbr || "";
  const count = ctx.states?.length || w.raw.states.length;

  // A city is listed under the province it is attributed to (`state`), so Ottawa–Gatineau is listed under ON only.
  const cities = (ctx.cities || []).filter((c) => (c.state || (c.states || [])[0]) === abbr).slice(0, 8);
  const cityRows = cities.length
    ? `<div class="city-list">${cities
        .map((c) => {
          const multi = (c.states || []).length > 1 ? `<span class="muted"> · ${esc(c.states.join("–"))}</span>` : "";
          return `<button class="city-row" data-city="${esc(c.id)}" title="${esc(c.full || c.name)}">
            <span class="cr-name">${isCapital(c) ? "★ " : ""}${esc(c.name)}${multi}</span>
            <span class="cr-pop">${popShort(c.population)}</span><span class="cr-go" aria-hidden="true">›</span></button>`;
        })
        .join("")}</div>`
    : `<p class="muted">No CMAs or CAs in this province's data.</p>`;

  // Biggest municipalities (census subdivisions, Census 2021 count; states.json top_municipalities), each with a link
  // to its parent CMA/CA. A row opens the municipality's City View once municipalities.json is loaded, else its CMA.
  const byId = ctx.cityById || new Map();
  const munis = Array.isArray(st.top_municipalities) ? st.top_municipalities : [];
  const muniRows = munis.length
    ? `<div class="city-list muni-list">${munis.map((t, k) => {
        const mu = byId.get(t.id);
        const parent = t.cma ? byId.get(t.cma) : null;
        const kind = parent ? (parent.metro === false ? "CA" : "CMA") : "";
        const link = parent
          ? `<button type="button" class="cr-parent" data-city="${esc(parent.id)}" title="Open ${esc(parent.full || parent.name)}">${esc(parent.name)} ${kind} ›</button>`
          : `<span class="cr-parent none">no CMA/CA</span>`;
        return `<div class="city-row muni-row"><button type="button" class="cr-main" data-muni="${esc(t.id)}" title="${esc(mu?.full || t.name)}">
            <span class="cr-rank">${k + 1}</span><span class="cr-name">${esc(mu?.name || t.name)}</span></button>
            <span class="cr-pop">${popShort(t.population)}</span>${link}</div>`;
      }).join("")}</div><p class="muted">Municipalities (census subdivisions), Census 2021 count.</p>`
    : "";

  const hasEcon = st.population != null || st.yields;
  showPanel({
    kind: "state",
    stripe: css(w.stateColor[idx] || [190, 190, 190]),
    title: name,
    sub: `${esc(abbr)}${geo.fips ? ` · PRUID ${esc(geo.fips)}` : ""}`,
    headExtra: hasEcon ? popLine(st, growthSpan(st, n)) : "",
    sections: [
      st.yields && { title: "Yields · rank among provinces & territories", html: `<div class="yield-grid">${yieldGrid(nation, st.yields, st.ranks, count)}</div>` },
      hasEcon && { title: "Amenities &amp; Housing", html: amenities(st, n) + gdpRow(st) },
      st.jobs && { title: "Top industries · where people work", html: industries(st, nation, 8) },
      { title: "Health, low income &amp; public finance", html: `<div data-living><p class="muted">Loading…</p></div>` },
      muniRows && { title: "Biggest municipalities", html: muniRows },
      { title: muniRows ? "Metro areas (CMAs &amp; CAs)" : "Biggest cities", html: cityRows },
      !hasEcon && { title: "Data", html: `<p class="muted">Provincial statistics are not in this data build (provincial data is missing).</p>` },
    ],
    foot: `Source: ${esc(nation.vintage)}${nation.gdp_vintage ? `; GDP: ${esc(nation.gdp_vintage)}` : ""}. Ranks are among the ${count} provinces and territories (1 = largest).`,
    onClose: ctx.onClose,
    onPedia: ctx.onPedia,
    wire(panel) {
      const host = panel.querySelector("[data-living]");
      if (host && ctx.loadData) {
        loadLiving(ctx.loadData).then(({ living, cihi }) => {
          if (host.isConnected) host.innerHTML = provinceHtml(living, cihi, geo.fips || st.fips);
        }, () => { if (host.isConnected) host.innerHTML = `<p class="muted">Not available.</p>`; });
      } else if (host) host.innerHTML = `<p class="muted">Not available.</p>`;
      panel.querySelectorAll("[data-city]").forEach((b) => {
        b.onclick = () => {
          const c = ctx.cities.find((x) => x.id === b.dataset.city);
          if (c) ctx.onCity(c);
        };
      });
      panel.querySelectorAll("[data-muni]").forEach((b) => {
        b.onclick = () => {
          const t = munis.find((x) => x.id === b.dataset.muni);
          const c = byId.get(b.dataset.muni) || (t?.cma ? byId.get(t.cma) : null);
          if (c) ctx.onCity(c);
        };
      });
    },
  });
}
