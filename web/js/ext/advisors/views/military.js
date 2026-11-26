// Military advisor ("Chief of the Defence Staff"): CAF bases and wings (DND footprint page + Wikidata), personnel and
// defence spending by province (DND Defence Economic Presence), garrison CMAs/CAs, and veterans and armed-forces
// residents by census division (Census 2021, counties.json; published for CMAs/CAs only).
import { esc, fin, el as mk } from "../core/util.js";
import { int, pct, money, count3, dollars } from "../core/fmt.js";
import { stackedBars, sizeLegend, swatchLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { section, tiles, chips, segmented, mapPicker, sourcesHtml } from "../core/view.js";
import { rowsHighlight, extendData } from "../core/data.js";
import { countyLens, stateLens } from "../core/lenses.js";
import { frameBox, focusPoint } from "../core/frame.js";

// Original colours per CAF service.
const COMP_COLOR = { army: "#7d9a46", navy: "#3f6fc2", air_force: "#6fb3e0", joint: "#c9a45c", other: "#9a9aa8" };
const COMP_SHORT = { army: "Army", navy: "Navy", air_force: "RCAF", joint: "Joint / training", other: "Other DND" };
const TIER_LABEL = { major: "Major", base: "Base", site: "Site" };
// No base boundaries or headcounts are published: markers are sized by editorial tier only.
const TIER_SIZE = { major: 3, base: 1.4, site: 0.6 };
const STEEL_RAMP = ["#141b26", "#2a3a52", "#46627f", "#6f91ad", "#a9c3d6", "#eef4f8"];
const SPEND_RAMP = ["#1b1410", "#3e2a1c", "#6e4626", "#a66f34", "#d9a457", "#f8e2a6"];

export async function mount(ctx) {
  const { app, data, el, link } = ctx;
  await extendData(data, ["military"]);
  const mil = app.data.military;
  if (!mil) {
    el.innerHTML = `<p class="adv-empty pad">This data is not in this build, so there is nothing to report.</p>`;
    return {};
  }
  const { states: stLevel, metros, counties } = data.levels;
  const comps = (mil.components || []).map((c) => ({ ...c, color: COMP_COLOR[c.id] || "#9a9aa8", short: COMP_SHORT[c.id] || c.name }));
  const compById = new Map(comps.map((c) => [c.id, c]));
  const insts = (mil.installations || []).map((it, i) => ({ ...it, key: it.id || String(i) }));
  const instByKey = new Map(insts.map((it) => [it.key, it]));
  const nat = mil.national || {};
  const vint = mil.vintage || {};
  const stateIdx = (abbr) => stLevel.byKey.get(abbr)?.ref ?? null;
  const stateName = (abbr) => stLevel.byKey.get(abbr)?.name || STATE_NAMES[abbr] || abbr;
  const instCells = (it) => (it.cells && it.cells.length ? it.cells : it.cell != null ? [it.cell] : []);
  // cell → the installation boundaries covering it (largest first), for map → dashboard.
  const cellInst = new Map();
  for (const it of insts) for (const c of it.cells || []) if (!cellInst.has(c)) cellInst.set(c, it);
  const cellRange = new Map();
  for (const r of mil.ranges || []) for (const c of r.cells || []) if (!cellRange.has(c)) cellRange.set(c, r);

  const st = { comps: new Set(comps.map((c) => c.id)), tier: "big", state: null };

  // --- headline -------------------------------------------------------------------------------------------------
  const P = nat.personnel || {}, S = nat.spending || {};
  el.insertAdjacentHTML("beforeend", tiles([
    { label: "CAF personnel", value: count3(P.military ?? P.total), sub: `Regular + Reserve, by province${fin(P.ncr_public_servants) ? ` · + ${count3(P.ncr_public_servants)} NCR public servants` : ""}`, color: "#a9c3d6" },
    { label: "DND spending in provinces", value: money(S.total), sub: `C$ · located in provinces (CAF footprint, FY not stated, likely 2023-24) · ${dollars(S.per_resident)}/resident` },
    ...(nat.department_total ? [{ label: "DND/CAF total", value: money(nat.department_total.spending), sub: `C$ · actual ${esc(nat.department_total.fiscal_year)} · Departmental Results Report` }] : []),
    { label: "Bases & wings", value: int(insts.length), sub: `${int(insts.filter((i) => i.tier === "major").length)} major · DND footprint` },
  ]) + `<p class="adv-callout">DND publishes no per-base headcount and no open base boundaries, so markers are sized by an editorial tier, not people or land. Personnel and spending are by province.</p><p class="adv-note">${esc(S.label || "DND spending and personnel located in provinces (DND CAF footprint, fiscal year not stated, likely 2023-24)")}: excludes National Capital Region headquarters, unallocated and overseas spending, so it is not the department's total.${nat.department_total ? ` The national DND/CAF total is shown separately: <a href="${esc(nat.department_total.url)}" target="_blank" rel="noopener">${esc(nat.department_total.label)}</a>.` : ""}</p>`);

  // --- map colour -----------------------------------------------------------------------------------------------
  const mapRow = mk("div", "adv-sec adv-mapsec");
  el.appendChild(mapRow);
  const afLens = () => countyLens(data, "armed_forces_pct", {
    name: "Armed forces residents", emoji: "🎖️", ramp: STEEL_RAMP,
    description: "Share of residents currently serving in the Canadian Armed Forces, counted where they live (Census 2021 military-service question), published for CMAs and CAs only. Each hex takes the census division at its centre.",
  });
  const perResLens = () => stateLens(data, "def-per-resident", (abbr) => mil.states?.[abbr]?.spending?.per_resident ?? null, {
    name: "Defence $ per resident", emoji: "💵", format: "usd", unit: "C$ per resident", ramp: SPEND_RAMP, source: (mil.sources || [])[0],
    description: `DND spending per resident, by province (${vint.spending || "DND Defence Economic Presence"}): personnel, operations and maintenance, capital, grants and contributions.`,
  });
  const hasAf = !!counties && counties.rows.some((r) => fin(r.v.armed_forces_pct));
  mapPicker(ctx, mapRow, {
    value: "terrain",
    options: [
      { value: "terrain", label: "Terrain", lens: () => null },
      ...(app.lensById?.get("veterans") ? [{ value: "veterans", label: "Veterans", lens: () => "veterans" }] : []),
      ...(hasAf ? [{ value: "af", label: "Troops at home", lens: afLens }] : []),
      { value: "dollars", label: "$ per resident", lens: perResLens },
    ],
  });

  // --- installations --------------------------------------------------------------------------------------------
  const iBody = section(el, {
    title: "Bases and wings", kicker: esc(vint.installations || "DND CAF footprint"),
    note: `Every mapped CAF base, wing and northern site. ${esc(mil.rules?.installations || "")} ${esc(mil.rules?.tier || "")}`,
  });
  const counts = new Map();
  for (const it of insts) counts.set(it.component, (counts.get(it.component) || 0) + 1);
  const compChips = chips(iBody, {
    label: "Services",
    items: comps.filter((c) => counts.get(c.id)).map((c) => ({ key: c.id, label: c.short, color: c.color, count: counts.get(c.id) })),
    onChange: (on) => { st.comps = on; apply(); },
  });
  const qRow = mk("div", "adv-row");
  qRow.innerHTML = `<button type="button" class="adv-mini" data-g="all">All services</button>`;
  iBody.appendChild(qRow);
  qRow.addEventListener("click", (e) => {
    if (!e.target.closest("[data-g]")) return;
    st.comps = new Set(comps.map((c) => c.id));
    compChips.set(st.comps);
    apply();
  });
  const tRow = mk("div", "adv-row");
  iBody.appendChild(tRow);
  segmented(tRow, {
    label: "Size", value: st.tier,
    options: [{ value: "major", label: "Major" }, { value: "big", label: "Major & bases" }, { value: "all", label: "Incl. northern sites" }],
    onChange: (v) => { st.tier = v; apply(); },
  });
  const stateChip = mk("div", "adv-row adv-filterbar");
  iBody.appendChild(stateChip);
  stateChip.addEventListener("click", (e) => { if (e.target.closest("[data-clear-state]")) setState(null); });
  const legend = mk("div");
  legend.innerHTML = sizeLegend([TIER_SIZE.site, TIER_SIZE.base, TIER_SIZE.major], (v) => 14 * Math.sqrt(v / TIER_SIZE.major), (v) => (v === TIER_SIZE.major ? "major" : v === TIER_SIZE.base ? "base" : "site"), "Circle size = editorial tier (no headcounts published)");
  iBody.appendChild(legend);
  const instTable = createTable(iBody, {
    caption: "CAF bases and wings", search: "Search bases, provinces", rank: true, maxHeight: 280,
    searchText: (r) => `${r.name} ${r.state} ${compById.get(r.component)?.name || ""}`,
    columns: [
      { key: "name", label: "Installation", align: "l", width: "minmax(0,1.9fr)", value: (r) => r.name, html: (r) => `<i class="dot" style="background:${esc(compById.get(r.component)?.color || "#999")}"></i>${esc(r.name)}${r.joint ? ` <span class="sub">joint</span>` : ""}`, tip: (r) => `${r.name} · ${compById.get(r.component)?.name || r.component}${r.status !== "act" ? ` · ${STATUS[r.status] || r.status}` : ""}` },
      { key: "component", label: "Service", align: "l", width: "minmax(0,.9fr)", hideBelow: 400, value: (r) => compById.get(r.component)?.short, text: (r) => compById.get(r.component)?.short || r.component },
      { key: "tier", label: "Tier", align: "l", width: "46px", value: (r) => ({ major: 0, base: 1, site: 2 })[r.tier], text: (r) => TIER_LABEL[r.tier] || r.tier },
      { key: "state", label: "Prov.", align: "l", width: "40px", value: (r) => r.state, text: (r) => r.state || "–" },
    ],
    rows: [], sort: { key: "tier", dir: "asc" },
    onHover: (r) => {
      link.hover(r ? { cells: new Set(instCells(r)), label: r.name } : null);
      bubbles.setHot(r ? r.key : null);
    },
    onClick: (r) => flyTo(r),
  });
  function flyTo(r) {
    if (r.cells && r.cells.length > 2) {
      const b = app.highlightBounds({ cells: new Set(r.cells) });
      if (b) return frameBox(app, b, { pad: 60, maxScale: 3 });
    }
    focusPoint(app, r.x, r.y, Math.min(app.cam.maxScale, Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3)));
  }

  // --- by province -------------------------------------------------------------------------------------------------
  const sBody = section(el, {
    title: "Personnel and dollars by province",
    note: `CAF personnel (Regular and Reserve) and DND spending by province, from DND's Defence Economic Presence (${esc(vint.personnel || "DND footprint")}). Click a province to see its detail and filter the bases to it.`,
  });
  const sCtl = mk("div", "adv-row");
  sBody.appendChild(sCtl);
  let metric = "troops", showAll = false;
  segmented(sCtl, {
    label: "Measure", value: metric,
    options: [{ value: "troops", label: "Personnel" }, { value: "dollars", label: "Dollars" }, { value: "perres", label: "Per resident" }, { value: "gdp", label: "% of GDP" }],
    onChange: (v) => { metric = v; drawStates(); },
  });
  const allBtn = mk("button", "adv-mini");
  allBtn.type = "button";
  sCtl.appendChild(allBtn);
  allBtn.addEventListener("click", () => { showAll = !showAll; drawStates(); });
  const sHost = mk("div");
  sBody.appendChild(sHost);
  const sLegend = mk("div");
  sBody.appendChild(sLegend);
  const detail = mk("div", "adv-detail");
  sBody.appendChild(detail);
  let stacks = null;
  const METRICS = {
    troops: {
      keys: [{ key: "mil", label: "CAF members (Regular + Reserve)", color: "#6f91ad" }, { key: "civ", label: "DND public servants", color: "#9a9aa8" }],
      parts: (s) => ({ mil: s.personnel?.military ?? s.personnel?.total, civ: s.personnel?.civilian?.total }),
      total: (s) => (s.personnel ? (s.personnel.military ?? s.personnel.total ?? 0) + (s.personnel.civilian?.total || 0) : null), fmt: count3,
    },
    dollars: {
      keys: [{ key: "total", label: "DND spending located in province (C$)", color: "#d9a457" }],
      parts: (s) => ({ total: s.spending?.total }),
      total: (s) => s.spending?.total, fmt: money,
    },
    perres: { keys: [{ key: "v", label: "$ per resident", color: "#d9a457" }], parts: (s) => ({ v: s.spending?.per_resident }), total: (s) => s.spending?.per_resident, fmt: dollars },
    gdp: { keys: [{ key: "v", label: "Share of provincial GDP", color: "#c46a4f" }], parts: (s) => ({ v: s.spending?.pct_gdp }), total: (s) => s.spending?.pct_gdp, fmt: (v) => pct(v) },
  };
  const milStates = Object.entries(mil.states || {}).filter(([, s]) => s);
  function drawStates() {
    const M = METRICS[metric];
    const rows = milStates
      .map(([abbr, s]) => ({ key: abbr, label: stateName(abbr), sub: stateIdx(abbr) == null ? "off map" : "", parts: M.parts(s), total: M.total(s), text: M.fmt(M.total(s)) }))
      .filter((r) => fin(r.total))
      .sort((a, b) => b.total - a.total);
    const shown = showAll ? rows : rows.slice(0, 15);
    allBtn.textContent = showAll ? "Top 15" : `All ${rows.length}`;
    sHost.innerHTML = "";
    stacks = stackedBars(sHost, {
      rows: shown, keys: M.keys, fmt: (v) => M.fmt(v), ariaLabel: "Defence by province",
      onHover: (x) => {
        if (!x) return link.hover(null);
        const i = stateIdx(x.row.key);
        link.hover(i != null ? { states: new Set([i]), dimOthers: true, label: x.row.label } : null);
      },
      onClick: (x) => setState(st.state === x.row.key ? null : x.row.key, true),
    });
    if (st.state) stacks.setSelected(st.state);
    sLegend.innerHTML = M.keys.length > 1 ? swatchLegend(M.keys) : "";
  }

  function drawDetail() {
    const abbr = st.state;
    const s = abbr ? mil.states?.[abbr] : null;
    if (!abbr) { detail.innerHTML = ""; return; }
    if (!s) { detail.innerHTML = `<p class="adv-empty">No defence figures for ${esc(stateName(abbr))}.</p>`; return; }
    const p = s.personnel, sp = s.spending;
    const nInst = insts.filter((it) => it.state === abbr).length;
    detail.innerHTML = `<div class="adv-card-detail">
      <h4 class="adv-h4">${esc(stateName(abbr))}</h4>
      ${tiles([
        { label: "CAF personnel", value: p ? int(p.military ?? p.total) : "–", sub: p ? (fin(p.civilian?.total) ? `+ ${int(p.civilian.total)} DND public servants` : "Regular + Reserve") : "no DND figure" },
        { label: "Defence $", value: sp ? money(sp.total) : "–", sub: sp ? `C$ · ${pct(sp.pct_gdp)} of GDP · ${dollars(sp.per_resident)}/resident` : "no DND figure" },
        { label: "Bases & wings", value: int(nInst), sub: "on DND's footprint page" },
      ])}
      ${insts.some((it) => it.state === abbr) ? `<p class="adv-note"><b>Bases:</b> ${insts.filter((it) => it.state === abbr).map((it) => esc(it.name)).join(" · ")}</p>` : ""}
      ${sp?.top_vendors?.length ? `<p class="adv-note"><b>Top contractors:</b> ${sp.top_vendors.map((v) => `${esc(v.name)} ${money(v.contracts)}`).join(" · ")}</p>` : ""}
      ${sp?.top_counties?.length ? `<h4 class="adv-h4">Contract dollars by census division</h4><div class="adv-chiplist">${sp.top_counties.map((c, i) => `<button type="button" class="adv-mini" data-county="${i}"${c.county ? "" : " disabled title=\"Not a census division on the map\""}>${esc(c.name)} <b>${money(c.contracts)}</b></button>`).join("")}</div>` : ""}
    </div>`;
    detail.querySelectorAll("[data-county]").forEach((b) => {
      const c = sp.top_counties[+b.dataset.county];
      const row = c.county ? counties?.byKey.get(c.county) : null;
      if (!row) return;
      b.addEventListener("pointerenter", () => link.hover(rowsHighlight(counties, [row])));
      b.addEventListener("pointerleave", () => link.hover(null));
      b.addEventListener("click", () => counties.focus(row));
    });
  }

  // --- garrisons ------------------------------------------------------------------------------------------------
  const gBody = section(el, {
    title: "Garrison cities",
    note: `${esc(mil.rules?.encampment || mil.rule || "")}`,
  });
  const garrisons = Object.entries(mil.cities || {}).map(([id, c]) => ({ ...c, key: id, row: metros.byKey.get(id) })).filter((g) => g.row);
  const gTable = createTable(gBody, {
    caption: "Garrison cities", rank: true, maxHeight: 250, search: "Search CMAs",
    searchText: (g) => g.row.name,
    columns: [
      { key: "name", label: "CMA/CA", align: "l", width: "minmax(0,1.8fr)", value: (g) => g.row.name, html: (g) => `${esc(g.row.name)} <span class="sub">${esc(g.row.sub)}</span>`, tip: (g) => `${g.row.name}: ${(g.installations || []).map((id) => instByKey.get(id)?.name || id).join(", ")}` },
      { key: "tier", label: "Tier", align: "l", width: "minmax(0,.8fr)", value: (g) => (g.tier === "fortress" ? 0 : 1), text: (g) => `${g.tier === "fortress" ? "Fortress" : "Garrison"}${g.naval ? " ⚓" : ""}` },
      { key: "bases", label: "Bases", align: "l", width: "minmax(0,1.6fr)", hideBelow: 380, value: (g) => (g.installations || []).length, text: (g) => (g.installations || []).map((id) => instByKey.get(id)?.name || id).join(", ") },
    ],
    rows: garrisons, sort: { key: "tier", dir: "asc" },
    onHover: (g) => link.hover(g ? rowsHighlight(metros, [g.row]) : null),
    onClick: (g) => metros.focus(g.row),
  });
  gBody.insertAdjacentHTML("beforeend", `<p class="adv-note">⚓ naval: the CMA/CA's Navy installations outweigh its Army and Air Force ones (a major installation counts 4, a base 1). Fortress = a major installation in a place under 150,000 people.</p>`);

  // --- ranges ---------------------------------------------------------------------------------------------------
  // DND publishes no open boundaries, so there are usually no ranges to list: show the rule instead of an empty table.
  const ranges = (mil.ranges || []).map((r) => ({ ...r, key: r.id }));
  let rTable = null;
  if (ranges.length) {
    const rBody = section(el, { title: "Ranges and training areas", note: esc(mil.rules?.ranges || "") });
    rTable = createTable(rBody, {
      caption: "Largest training areas", rank: true, maxHeight: 240,
      columns: [
        { key: "name", label: "Area", align: "l", width: "minmax(0,2fr)", value: (r) => r.name, html: (r) => `<i class="dot" style="background:${esc(compById.get(r.component)?.color || "#999")}"></i>${esc(r.name)}` },
        { key: "state", label: "Prov.", align: "l", width: "40px", value: (r) => r.state, text: (r) => r.state || "–" },
        { key: "area", label: "Area", width: "minmax(0,.9fr)", value: (r) => r.area_km2, text: (r) => `${count3(r.area_km2)} km²` },
      ],
      rows: ranges, sort: { key: "area", dir: "desc" },
      onHover: (r) => link.hover(r ? { cells: new Set(r.cells || []), dimOthers: true, color: "#f09a7f", label: r.name } : null),
      onClick: (r) => { const b = app.highlightBounds({ cells: new Set(r.cells || []) }); if (b) frameBox(app, b, { pad: 60, maxScale: 2.6 }); },
    });
  } else if (mil.rules?.ranges) gBody.insertAdjacentHTML("beforeend", `<p class="adv-note"><b>Training areas:</b> ${esc(mil.rules.ranges)}</p>`);

  // --- veterans -------------------------------------------------------------------------------------------------
  const vBody = section(el, {
    title: "Veterans and troops at home",
    note: `Veterans and currently-serving CAF members among residents 17+, counted where they live (Census 2021). StatCan publishes these for CMAs and CAs only, so each census division here carries its CMA/CA's share and rural areas are blank.`,
  });
  const vHas = (lv) => !!data.levels[lv]?.rows.some((r) => fin(r.v.veterans_pct));
  const vLevels = ["states", "metros", "counties"].filter(vHas);
  let vLevel = vLevels[0] || "counties";
  const vCtl = mk("div", "adv-row");
  vBody.appendChild(vCtl);
  segmented(vCtl, {
    label: "Places", value: vLevel,
    options: [{ value: "states", label: "Provinces" }, { value: "metros", label: "CMAs/CAs" }, { value: "counties", label: "Census divisions" }].filter((o) => vLevels.includes(o.value)),
    onChange: (v) => { vLevel = v; vTable.setRows(vRows()); },
  });
  const vRows = () => (data.levels[vLevel]?.rows || []).filter((r) => fin(r.v.veterans_pct) && (vLevel !== "counties" || (r.v.population || 0) >= 10000));
  const vTable = createTable(vBody, {
    caption: "Veterans and armed forces", rank: true, maxHeight: 260, search: "Search places",
    columns: [
      { key: "name", label: "Place", align: "l", width: "minmax(0,1.7fr)", value: (r) => r.name, html: (r) => `${esc(r.name)}${r.level !== "states" && r.sub ? ` <span class="sub">${esc(r.sub)}</span>` : ""}` },
      { key: "veterans_pct", label: "Veterans", value: (r) => r.v.veterans_pct, text: (r) => pct(r.v.veterans_pct), bar: { max: 0.06, color: "rgba(135,150,171,.35)" }, title: "CAF veterans among residents 17+" },
      { key: "armed_forces_pct", label: "Serving", value: (r) => r.v.armed_forces_pct, text: (r) => pct(r.v.armed_forces_pct), title: "Currently serving CAF members among residents 17+" },
    ],
    rows: vRows(), sort: { key: "veterans_pct", dir: "desc" },
    onHover: (r) => link.hover(r ? rowsHighlight(data.levels[vLevel], [r]) : null),
    onClick: (r) => data.levels[vLevel].focus(r),
  });
  vBody.insertAdjacentHTML("beforeend", `<p class="adv-note">Census divisions of 10,000+ people only; a census division shows its CMA/CA's figure.</p>`);

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, mil.sources || ["ca_military"], [
    esc(mil.caveats || ""),
    `Personnel and spending: ${esc(vint.personnel || "DND CAF footprint page")}.`,
    esc(mil.rules?.names || ""),
    "Installation tiers are editorial (DND publishes no per-base headcount or boundary): a 'major' base is not necessarily the most populous.",
    "Sites are filed under the province DND lists; figures are by province where DND publishes them.",
  ].filter(Boolean)));

  // --- map ------------------------------------------------------------------------------------------------------
  const bubbles = ctx.bubbles("bases", {
    rMax: 14, minR: 2.6, alpha: 0.6,
    tip: (b) => {
      const it = b.it, c = compById.get(it.component);
      return `<b>${esc(it.name)}</b><br>${esc(c?.name || it.component)} · ${esc(TIER_LABEL[it.tier] || it.tier)}${it.state ? ` · ${esc(it.state)}` : ""}${it.status !== "act" ? `<br><span class="sub">${esc(STATUS[it.status] || it.status)}</span>` : ""}`;
    },
    onHover: (b) => {
      instTable.setHot(b ? b.key : null);
      link.hover(b && b.it.cells?.length ? { cells: new Set(b.it.cells), noBeacon: true } : null);
    },
    onClick: (b) => { instTable.setHot(b.key); flyTo(b.it); },
  });

  function visible() {
    return insts.filter((it) => st.comps.has(it.component) && (st.tier === "all" || it.tier === "major" || (st.tier === "big" && it.tier === "base")) && (!st.state || it.state === st.state));
  }
  function setState(abbr, fly = false) {
    st.state = abbr;
    stacks?.setSelected(abbr);
    if (!abbr) stacks?.setSelected(null);
    apply();
    drawDetail();
    const i = abbr ? stateIdx(abbr) : null;
    if (i != null && fly) {
      const b = app.highlightBounds({ states: new Set([i]) });
      if (b) frameBox(app, b, { pad: 30, maxScale: 2.6 });
    }
  }
  function apply() {
    const vis = visible();
    instTable.setRows(vis);
    bubbles.set(vis.map((it) => ({ key: it.key, x: it.x, y: it.y, value: TIER_SIZE[it.tier] || TIER_SIZE.site, color: compById.get(it.component)?.color || "#999", it })), { vMax: TIER_SIZE.major });
    const i = st.state ? stateIdx(st.state) : null;
    link.base(i != null ? { states: new Set([i]), dimOthers: true } : null);
    stateChip.innerHTML = st.state
      ? `<span class="adv-fchip">Province: <b>${esc(stateName(st.state))}</b> · ${int(vis.length)} sites<button type="button" data-clear-state aria-label="Clear the province filter">✕</button></span>`
      : "";
  }
  drawStates();
  apply();

  return {
    onMapHover(h) {
      const owner = h.cell >= 0 ? app.w.raw.owner[h.cell] : -1;
      const abbr = owner >= 0 ? stLevel.rows[owner]?.key : null;
      stacks?.setHot(abbr || null);
      const r = h.cell >= 0 ? cellRange.get(h.cell) : null;
      rTable?.setHot(r ? r.id : null, !!r);
      // A fort or range drawn by the map-art layer names its record; otherwise the boundary under the pointer.
      const inst = h.item?.kind === "fort" ? instByKey.get(h.item.data?.id) : h.cell >= 0 ? cellInst.get(h.cell) : null;
      if (inst) instTable.setHot(inst.key);
      if (h.item?.kind === "range") rTable?.setHot(h.item.data?.id ?? null);
      const m = h.cell >= 0 ? metros.rowAtCell(h.cell) : null;
      gTable.setHot(m && mil.cities?.[m.key] ? m.key : null, false);
      const vr = h.cell >= 0 ? data.levels[vLevel]?.rowAtCell(h.cell) : null;
      vTable.setHot(vr ? vr.key : null, false);
    },
    onMapClick(ev) {
      const fort = ev.item?.kind === "fort" ? instByKey.get(ev.item.data?.id) : null;
      if (fort) { instTable.setHot(fort.key); flyTo(fort); return true; }
      // A click on a province (not a city) filters the view to it; a second click clears it.
      if (ev.city || ev.state == null) return false;
      const abbr = stLevel.rows[ev.state]?.key;
      if (!abbr) return false;
      setState(st.state === abbr ? null : abbr);
      return true;
    },
    onEscape() {
      if (st.state) { setState(null); return true; }
      return false;
    },
  };
}

const STATUS = { act: "Active", semi: "Semi-active", care: "Caretaker status" };
const STATE_NAMES = { NL: "Newfoundland and Labrador", PE: "Prince Edward Island", NS: "Nova Scotia", NB: "New Brunswick", QC: "Quebec", ON: "Ontario", MB: "Manitoba", SK: "Saskatchewan", AB: "Alberta", BC: "British Columbia", YT: "Yukon", NT: "Northwest Territories", NU: "Nunavut" };

