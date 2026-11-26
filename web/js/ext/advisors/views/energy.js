// Energy & Resources advisor: the mapped power sites (NRCan NACEI, 2017 vintage) with a Statistics Canada capacity
// cross-check by province (resources.json `provinces`), mines (NRCan Map 900A) and oil sands / oil & gas plays.
import { esc, fin } from "../core/util.js";
import { fmtValue, mw, int, count3 } from "../core/fmt.js";
import { barList, shareBar, stackedBars, sizeLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { section, tiles, chips, sourcesHtml } from "../core/view.js";
import { frameBox, focusPoint } from "../core/frame.js";
import { glyph } from "../../../ui/icon.js";

const GROUPS = [
  { id: "thermal", label: "Power plants", types: ["nuclear", "coal_plant", "gas_plant", "oil_plant", "geothermal"] },
  { id: "water", label: "Hydro & tidal", types: ["hydro", "pumped_storage", "tidal"] },
  { id: "renew", label: "Wind, solar & batteries", types: ["wind", "solar", "battery"] },
  { id: "mines", label: "Mines", types: ["oil_sands_mine", "coal_mine", "potash", "uranium", "diamonds", "gold", "nickel", "copper", "iron", "lead_zinc", "silver", "platinum", "lithium", "rare_metal", "industrial", "molybdenum", "rare_earths"] },
  { id: "plays", label: "Oil sands & plays", types: ["oil_sands", "oil", "gas"] },
];

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const res = app.data.resources;
  if (!res) {
    el.innerHTML = `<p class="adv-empty pad">This data is not in this build, so there is nothing to show here.</p>`;
    return {};
  }
  const types = res.types;
  const typeById = new Map(types.map((t) => [t.id, t]));
  const items = res.items.map((it, i) => ({ ...it, idx: i, key: String(i) }));
  const nat = res.summary?.national || {};
  const isMW = (t) => typeById.get(t)?.unit === "MW";
  const mwTypes = types.filter((t) => t.unit === "MW");
  const states = app.data.states || [];
  const stateIdx = new Map(states.map((s, i) => [s.abbr, i]));
  // Draw groups in GROUPS order, plus any type the groups do not list.
  const listed = new Set(GROUPS.flatMap((g) => g.types));
  const groups = GROUPS.map((g) => ({ ...g, types: g.types.filter((t) => typeById.has(t)) })).filter((g) => g.types.length);
  const extra = types.filter((t) => !listed.has(t.id)).map((t) => t.id);
  if (extra.length) groups.push({ id: "other", label: "Other", types: extra });

  const st = { on: new Set(types.map((t) => t.id)), min: 0, state: null };
  ctx.setShowResources(true);

  // --- headline -------------------------------------------------------------------------------------------------
  const PV = res.provinces || null; // NACEI full capacity vs StatCan 25-10-0022 cross-check
  const totalMW = mwTypes.reduce((a, t) => a + (nat[t.id]?.value || 0), 0);
  const sites = mwTypes.reduce((a, t) => a + (nat[t.id]?.count || 0), 0);
  const top = el.appendChild(document.createElement("div"));
  top.innerHTML = tiles([
    { label: "Mapped power", value: mw(totalMW), sub: `${int(sites)} sites · ${esc(res.vintage?.power_plants || "NRCan NACEI 2017")}` },
    { label: "Mines", value: int(groups.find((g) => g.id === "mines")?.types.reduce((a, t) => a + (nat[t]?.count || 0), 0) || 0), sub: esc(res.vintage?.mines || "NRCan Map 900A") },
    PV?.canada ? { label: "Installed capacity", value: mw(PV.canada.statcan_mw_2025), sub: `StatCan 2025 · ${mw(PV.canada.statcan_mw_2017)} in 2017` } : { label: "Oil & gas plays", value: int((nat.oil?.count || 0) + (nat.gas?.count || 0) + (nat.oil_sands?.count || 0)), sub: "oil sands & play areas" },
  ]) + `<p class="adv-callout">${esc(res.summary?.note || "Totals of the mapped sites only.")}</p>`;

  // --- national mix ---------------------------------------------------------------------------------------------
  const mixBody = section(el, { title: "The national power mix", kicker: "Mapped sites above thresholds", note: `Capacity of the power sites on the map, by type (${esc(res.vintage?.power_plants || "NRCan NACEI, 2017")}: the plant list is an <b>August 2017</b> snapshot, so newer wind, solar and gas plants are missing). Small plants are not mapped, so this is <b>not</b> the country's total generating capacity; see the Statistics Canada cross-check by province below.` });
  const mixParts = mwTypes.map((t) => ({ key: t.id, label: t.name, value: nat[t.id]?.value || 0, color: t.color, text: mw(nat[t.id]?.value), icon: glyph(t, 14) })).sort((a, b) => b.value - a.value);
  const mixHover = (p) => {
    if (!p) { link.hover(null); bubbles.setSelected(null); return; }
    const set = new Set(visible().filter((it) => it.type === p.key).map((it) => it.idx));
    link.hover({ resources: set, dimOthers: true });
    bubbles.setSelected(new Set(visible().filter((it) => it.type === p.key).map((it) => it.key)));
  };
  const solo = (typeId) => {
    const only = st.on.size === 1 && st.on.has(typeId);
    st.on = only ? new Set(types.map((t) => t.id)) : new Set([typeId]);
    typeChips.set(st.on);
    apply();
  };
  shareBar(mixBody, { parts: mixParts, legend: false, onHover: mixHover, onClick: (p) => solo(p.key) });
  const mixBars = barList(mixBody, {
    rows: mixParts.map((p) => ({ ...p, sub: `${int(nat[p.key]?.count || 0)} sites` })),
    onHover: mixHover, onClick: (p) => solo(p.key), ariaLabel: "Mapped capacity by type",
  });

  // --- filters --------------------------------------------------------------------------------------------------
  const fBody = section(el, { title: "Filter the map", note: "Toggle types (Alt-click to show only one). The map dims the terrain and draws each power site as a circle sized by its capacity." });
  const typeChips = chips(fBody, {
    label: "Resource types",
    items: groups.flatMap((g) => g.types.map((t) => {
      const ty = typeById.get(t);
      return { key: t, label: ty.name.replace(/ \(shale play\)/, ""), color: ty.color, icon: glyph(ty, 13), count: nat[t]?.count ?? null };
    })),
    onChange: (on) => { st.on = on; apply(); },
  });
  const quick = document.createElement("div");
  quick.className = "adv-row";
  quick.innerHTML = groups.map((g) => `<button type="button" class="adv-mini" data-g="${g.id}">${esc(g.label)}</button>`).join("") +
    `<button type="button" class="adv-mini" data-g="all">All</button><button type="button" class="adv-mini" data-g="none">None</button>`;
  fBody.appendChild(quick);
  quick.addEventListener("click", (e) => {
    const g = e.target.closest("[data-g]")?.dataset.g;
    if (!g) return;
    st.on = g === "all" ? new Set(types.map((t) => t.id)) : g === "none" ? new Set() : new Set(groups.find((x) => x.id === g).types);
    typeChips.set(st.on);
    apply();
  });
  const slider = document.createElement("div");
  slider.className = "adv-slider";
  slider.innerHTML = `<label><span>Minimum size</span><input type="range" min="0" max="3000" step="100" value="0" aria-label="Minimum power-site capacity in MW"><b>Any size</b></label>
    <p class="adv-note adv-min-note" hidden>Mines and oil &amp; gas plays are hidden while a minimum is set: they are not measured in MW.</p>`;
  fBody.appendChild(slider);
  const range = slider.querySelector("input");
  range.addEventListener("input", () => {
    st.min = +range.value;
    slider.querySelector("b").textContent = st.min ? `≥ ${int(st.min)} MW` : "Any size";
    slider.querySelector(".adv-min-note").hidden = !st.min;
    apply();
  });
  const stateChip = document.createElement("div");
  stateChip.className = "adv-row adv-filterbar";
  fBody.appendChild(stateChip);
  stateChip.addEventListener("click", (e) => { if (e.target.closest("[data-clear-state]")) setState(null); });
  const legendBox = document.createElement("div");
  fBody.appendChild(legendBox);

  // --- top sites ------------------------------------------------------------------------------------------------
  const tBody = section(el, { title: "Sites", note: "Every mapped site that passes the filters. Hover to find it on the map; click to fly there." });
  const sizeSort = (r) => (isMW(r.type) && fin(r.value) ? r.value : null);
  const table = createTable(tBody, {
    caption: "Mapped resource sites",
    search: "Search sites, provinces, operators",
    searchText: (r) => `${r.name} ${r.state || ""} ${r.detail || ""} ${typeById.get(r.type)?.name || ""}`,
    rank: true,
    columns: [
      { key: "name", label: "Site", align: "l", width: "minmax(0,1.7fr)", value: (r) => r.name, html: (r) => `<span class="ic">${glyph(typeById.get(r.type), 13)}</span>${esc(r.name)}` },
      { key: "type", label: "Type", align: "l", width: "minmax(0,1fr)", value: (r) => typeById.get(r.type)?.name, text: (r) => typeById.get(r.type)?.name.replace(/ \(shale play\)/, "") || r.type },
      { key: "state", label: "Prov.", align: "l", width: "46px", value: (r) => r.state, text: (r) => r.state || "–" },
      { key: "value", label: "Size", width: "minmax(0,.95fr)", value: sizeSort, text: (r) => sizeText(r), title: "Sort by capacity (MW; other units sort last)" },
    ],
    rows: [],
    sort: { key: "value", dir: "desc" },
    maxHeight: 300,
    onHover: (r) => {
      link.hover(r ? { resources: new Set([r.idx]), dimOthers: true, label: r.name } : null);
      bubbles.setHot(r ? r.key : null);
    },
    onClick: (r) => flyTo(r),
  });
  function sizeText(r) {
    const t = typeById.get(r.type);
    if (!fin(r.value)) return "–";
    if (t?.unit === "MW") return mw(r.value);
    if (t?.unit === "employees") return `${int(r.value)} staff`;
    if (/tons|tonnes/.test(t?.unit || "")) return `${count3(r.value)} t/yr`;
    if (t?.unit === "mines") return "mine";
    if (/km/.test(t?.unit || "")) return `${count3(r.value)} km²`;
    return fmtValue("float", r.value);
  }
  function flyTo(r) {
    focusPoint(app, r.x, r.y, Math.min(app.cam.maxScale, Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3.2)));
  }

  // --- per province ------------------------------------------------------------------------------------------------
  const sBody = section(el, { title: "Power by province", note: "Mapped capacity per province, by type (NACEI 2017 sites above thresholds). Click a province to filter everything to it; click it again to clear." });
  const stateRows = states
    .map((s, i) => ({ key: s.abbr, label: s.name, idx: i, parts: s.energy?.by_type || {}, total: s.energy?.total || 0, text: mw(s.energy?.total) }))
    .filter((r) => r.total > 0)
    .sort((a, b) => b.total - a.total);
  const stacks = stackedBars(sBody, {
    rows: stateRows, keys: mwTypes.map((t) => ({ key: t.id, label: t.name, color: t.color })), fmt: (v) => mw(v),
    ariaLabel: "Mapped power capacity by province",
    onHover: (x) => {
      if (!x) return link.hover(null);
      const sIdx = x.row.idx;
      const set = x.part ? new Set(items.filter((it) => it.state === x.row.key && it.type === x.part).map((it) => it.idx)) : undefined;
      link.hover({ states: new Set([sIdx]), resources: set, dimOthers: true, label: x.part ? `${x.row.label}: ${typeById.get(x.part)?.name || x.part}` : x.row.label });
    },
    onClick: (x) => setState(st.state === x.row.key ? null : x.row.key, true),
  });
  const noPower = states.filter((s) => !(s.energy?.total > 0)).map((s) => s.abbr);
  if (noPower.length) sBody.insertAdjacentHTML("beforeend", `<p class="adv-note">No mapped power site: ${esc(noPower.join(", "))}.</p>`);

  // --- StatCan cross-check -------------------------------------------------------------------------------------------
  if (PV?.by_province) {
    const xBody = section(el, { title: "Cross-check: all generating capacity", kicker: `StatCan ${esc(PV.statcan_table || "25-10-0022-01")} vs NACEI 2017`, note: esc(PV.note || "") });
    const FUEL = { hydro: "#4f9ad6", nuclear: "#b36ad9", gas: "#e0a040", coal: "#6b5a4a", oil: "#8a6a4a", wind: "#8fcbb8", solar: "#f2d14a", bio: "#6aa84f", other: "#9a9aa8" };
    const fuels = [...new Set(Object.values(PV.by_province).flatMap((p) => Object.keys(p.nacei_by_fuel || {})))];
    const xRows = Object.entries(PV.by_province).map(([abbr, p]) => ({
      key: abbr, label: states[stateIdx.get(abbr)]?.name || abbr, idx: stateIdx.get(abbr), parts: p.nacei_by_fuel || {}, total: p.nacei_mw || 0,
      text: `${mw(p.nacei_mw)} / ${mw(p.statcan_mw_2017)}`, p,
    })).sort((a, b) => (b.p.statcan_mw_2025 || 0) - (a.p.statcan_mw_2025 || 0));
    xBody.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">NACEI 2017 capacity by fuel (all plants in the source), against StatCan's 2017 total</h4>`);
    stackedBars(xBody, {
      rows: xRows, keys: fuels.map((f) => ({ key: f, label: f[0].toUpperCase() + f.slice(1), color: FUEL[f] || "#9a9aa8" })), fmt: (v) => mw(v),
      ariaLabel: "NACEI capacity by fuel and province",
      onHover: (x) => link.hover(x && x.row.idx != null ? { states: new Set([x.row.idx]), dimOthers: true, label: x.row.label } : null),
      onClick: (x) => setState(st.state === x.row.key ? null : x.row.key, true),
    });
    createTable(xBody, {
      caption: "Installed capacity by province", rank: true, maxHeight: 280,
      rows: xRows,
      columns: [
        { key: "label", label: "Province", align: "l", width: "minmax(0,1.5fr)", value: (r) => r.label, text: (r) => r.label },
        { key: "nacei", label: "NACEI '17", value: (r) => r.p.nacei_mw, text: (r) => mw(r.p.nacei_mw), title: "All plants in NACEI (Aug 2017)" },
        { key: "sc17", label: "StatCan '17", value: (r) => r.p.statcan_mw_2017, text: (r) => mw(r.p.statcan_mw_2017), title: "Statistics Canada installed capacity, 2017" },
        { key: "share", label: "Covered", value: (r) => r.p.nacei_share_of_statcan_2017, text: (r) => (fin(r.p.nacei_share_of_statcan_2017) ? `${Math.round(r.p.nacei_share_of_statcan_2017 * 100)}%` : "–"), title: "NACEI as a share of StatCan 2017" },
        { key: "sc25", label: "StatCan '25", value: (r) => r.p.statcan_mw_2025, text: (r) => mw(r.p.statcan_mw_2025), title: "Statistics Canada installed capacity, 2025" },
      ],
      sort: { key: "sc25", dir: "desc" },
      onHover: (r) => link.hover(r && r.idx != null ? { states: new Set([r.idx]), dimOthers: true, label: r.label } : null),
      onClick: (r) => setState(st.state === r.key ? null : r.key, true),
    });
    if (PV.canada) xBody.insertAdjacentHTML("beforeend", `<p class="adv-note">Canada: NACEI ${mw(PV.canada.nacei_mw)} (2017) · StatCan ${mw(PV.canada.statcan_mw_2017)} (2017) → ${mw(PV.canada.statcan_mw_2025)} (2025).</p>`);
  }

  // --- explainer ------------------------------------------------------------------------------------------------
  const eBody = section(el, { title: "What the symbols mean", note: "Each resource type, the threshold a site must pass to be mapped, and where the data comes from." });
  eBody.innerHTML = groups.map((g) => `<h4 class="adv-h4">${esc(g.label)}</h4>${g.types.map((t) => {
    const ty = typeById.get(t);
    const s = nat[t] || {};
    const src = data.source(ty.source);
    const total = fin(s.value) ? (ty.unit === "MW" ? mw(s.value) : `${count3(s.value)} ${ty.unit}`) : ty.unit === "km² play area" ? "areas not additive" : "";
    return `<div class="adv-explain" style="--cc:${esc(ty.color)}"><span class="ic">${glyph(ty, 22)}</span><div>
      <b>${esc(ty.name)}</b> <span class="sub">${int(s.count || 0)} mapped${total ? ` · ${esc(total)}` : ""} · measured in ${esc(ty.unit)}</span>
      <p>${esc(ty.description)}</p><span class="src">Source: ${esc(src ? `${src.title} (${src.vintage || src.publisher})` : ty.source)}</span></div></div>`;
  }).join("")}`).join("");

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["ca_power_plants", "ca_mines", "ca_oil_gas_plays"], [
    "Only sites above each type's threshold are mapped, so totals are <b>not</b> provincial or national capacity.",
    `Power plants are NRCan's North American Cooperation on Energy Information (NACEI) list, August 2017: plants built since are missing. The Statistics Canada cross-check (table ${esc(PV?.statcan_table || "25-10-0022-01")}) gives total installed capacity for 2017 and 2025.`,
    "Capacity is installed capacity (MW), not how much electricity a site produces: a 1,000 MW wind farm generates far less in a year than a 1,000 MW nuclear plant.",
    "Mines are counted (NRCan Map 900A, principal mines); oil sands and plays are areas. These units cannot be added to MW.",
    "A site counts in the province it is filed under; a few border sites sit in a hex another province owns.",
  ]));

  // --- map ------------------------------------------------------------------------------------------------------
  const bubbles = ctx.bubbles("sites", {
    rMax: 24,
    tip: (b) => {
      const it = b.it, t = typeById.get(it.type);
      return `<b>${esc(it.name)}</b><br>${esc(t.name)} · <b>${esc(mw(it.value))}</b>${it.state ? ` · ${esc(it.state)}` : ""}${it.detail ? `<br><span class="sub">${esc(it.detail)}</span>` : ""}`;
    },
    onHover: (b) => table.setHot(b ? b.key : null),
    onClick: (b) => { table.setHot(b.key); flyTo(b.it); },
  });

  function visible() {
    return items.filter((it) => st.on.has(it.type) && (!st.min || (isMW(it.type) && fin(it.value) && it.value >= st.min)) && (!st.state || it.state === st.state));
  }

  function setState(abbr, fly = false) {
    st.state = abbr;
    stacks.setSelected(abbr);
    apply();
    if (abbr && fly) {
      const b = app.highlightBounds({ states: new Set([stateIdx.get(abbr)]) });
      if (b) frameBox(app, b, { pad: 30, maxScale: 2.6 });
    }
  }

  function apply() {
    const typesOn = st.min ? new Set([...st.on].filter(isMW)) : st.on;
    const all = typesOn.size === types.length && !st.min;
    ctx.setResourceFilter(all ? null : { types: new Set(typesOn), minValue: st.min || undefined });
    const vis = visible();
    table.setRows(vis);
    const mwVis = vis.filter((it) => isMW(it.type) && fin(it.value));
    const vMax = Math.max(1, ...items.filter((it) => isMW(it.type) && fin(it.value)).map((it) => it.value));
    bubbles.set(mwVis.map((it) => ({ key: it.key, x: it.x, y: it.y, value: it.value, color: typeById.get(it.type).color, it })), { vMax });
    const sIdx = st.state ? stateIdx.get(st.state) : null;
    link.base({ dimOthers: true, states: sIdx != null ? new Set([sIdx]) : undefined });
    stateChip.innerHTML = st.state
      ? `<span class="adv-fchip">Province: <b>${esc(states[sIdx]?.name || st.state)}</b> · ${int(vis.length)} sites<button type="button" data-clear-state aria-label="Clear the province filter">✕</button></span>`
      : "";
    const r = (v) => 24 * Math.sqrt(v / vMax);
    legendBox.innerHTML = sizeLegend([250, 1000, 4000].filter((v) => v <= vMax * 1.2), r, (v) => `${int(v)} MW`, "Circle area = capacity");
    mixBars.setSelected(st.on.size === 1 ? [...st.on][0] : null);
  }
  apply();

  return {
    onMapHover(h) {
      if (h.resource) {
        const it = items[res.items.indexOf(h.resource)];
        if (it) table.setHot(it.key);
      }
    },
    onEscape() {
      if (st.state) { setState(null); return true; }
      return false;
    },
    destroy() {},
  };
}
