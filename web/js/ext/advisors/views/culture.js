// Culture advisor ("Keeper of Wonders"): wonders by published rule (wonders.json), the Faith and Amenities lenses with
// their caveats (counties.json columns), and disasters (disasters.json: Canadian Disaster Database events, CDD $1B+
// events, and the National Fire Database's wildfire record).
import { esc, fin, el as mk, colorScale } from "../core/util.js";
import { int, pct, money, count3 } from "../core/fmt.js";
import { barList, shareBar, histogram } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { section, tiles, segmented, mapPicker, sourcesHtml } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { frameBox, focusPoint } from "../core/frame.js";

const KIND = {
  natural: { label: "Nature", color: "#6aa84f" },
  university: { label: "Universities", color: "#4a86d6" },
  landmark: { label: "Landmarks", color: "#e0b54c" },
  monument: { label: "Heritage sites", color: "#c98a5a" },
  coastal: { label: "Coastal", color: "#4fa3c9" },
};
const RULE_TITLE = { national_park: "National parks", park_unit: "Other park units", world_heritage: "UNESCO World Heritage Sites", research_university: "Research universities (U15)", landmark: "National historic sites" };
const DIS_COLOR = { hurricane: "#4f9ad6", flood: "#2fa4b8", wildfire: "#e8774a", fire: "#e8774a", storm: "#9a7bc9", severe_storm: "#9a7bc9", winter: "#c9dcef", drought_heat: "#d9a441", other: "#9a9aa8" };
const PROV_NAME = { NL: "Newfoundland and Labrador", PE: "Prince Edward Island", NS: "Nova Scotia", NB: "New Brunswick", QC: "Quebec", ON: "Ontario", MB: "Manitoba", SK: "Saskatchewan", AB: "Alberta", BC: "British Columbia", YT: "Yukon", NT: "Northwest Territories", NU: "Nunavut", PC: "Parks Canada" };

export async function mount(ctx) {
  const { app, data, el, link } = ctx;
  const disastersP = app.loadData("disasters").catch(() => null); // lazy: only this advisor needs it
  const won = await app.loadData("wonders");
  const { states: stLevel, counties } = data.levels;
  const lensFaith = app.lensById?.get("faith"), lensTrad = app.lensById?.get("faith_tradition");
  const lensAmen = app.lensById?.get("amenities"), lensDis = app.lensById?.get("disasters");

  // --- headline -------------------------------------------------------------------------------------------------
  const wonders = (won?.wonders || []).map((w) => ({ ...w, key: w.id }));
  const byKind = (k) => wonders.filter((w) => w.kind === k).length;
  let adherents = null;
  if (counties) {
    let a = 0, p = 0;
    for (const r of counties.rows) if (fin(r.v.faith) && fin(r.v.population)) { a += (r.v.faith / 100) * r.v.population; p += r.v.population; }
    adherents = p ? (a / p) * 100 : null;
  }
  const tileEl = mk("div");
  el.appendChild(tileEl);
  const drawTiles = (dis) => {
    tileEl.innerHTML = tiles([
      { label: "Wonders", value: int(wonders.length), sub: (() => { const byRule = (...ids) => wonders.filter((w) => ids.includes(w.rule)).length; return `${byRule("national_park", "park_unit")} parks · ${byRule("world_heritage")} UNESCO · ${byRule("research_university")} universities · ${byRule("landmark")} historic sites`; })() },
      { label: "Park visits", value: count3(won?.national?.park_visits), sub: `Parks Canada attendance, ${esc(won?.national?.park_visits_note || (won?.national?.park_visits_years || []).at(-1) || "")}`.slice(0, 80) },
      dis?.cdd?.national
        ? { label: "Disasters recorded", value: int(dis.cdd.national.events), sub: `CDD natural events, ${(dis.cdd.window || [])[0]?.slice(0, 4) || "2000"}–${(dis.cdd.window || [])[1]?.slice(0, 4) || ""}` }
        : { label: "With a religion ≈", value: fin(adherents) ? `${adherents.toFixed(0)} / 100` : "–", sub: "residents, Census 2021" },
    ]);
  };
  drawTiles(null);

  // --- map colour -----------------------------------------------------------------------------------------------
  const mapRow = mk("div", "adv-sec adv-mapsec");
  el.appendChild(mapRow);
  const picker = mapPicker(ctx, mapRow, {
    value: "terrain",
    options: [
      { value: "terrain", label: "Terrain", lens: () => null },
      ...(lensFaith ? [{ value: "faith", label: "Faith", lens: () => "faith" }] : []),
      ...(lensTrad ? [{ value: "trad", label: "Tradition", lens: () => "faith_tradition" }] : []),
      ...(lensAmen ? [{ value: "amen", label: "Amenities", lens: () => "amenities" }] : []),
      ...(lensDis ? [{ value: "dis", label: "Disasters", lens: () => "disasters" }] : []),
    ],
  });

  // --- wonders --------------------------------------------------------------------------------------------------
  let wonderBars = [];
  const bubbles = ctx.bubbles("wonders", {
    rMax: 9, minR: 9, alpha: 0.28,
    tip: (b) => `<b>${esc(b.it.name)}</b><br>${esc(RULE_TITLE[b.it.rule] || b.it.kind)}${b.it.rank != null ? ` #${b.it.rank}` : ""} · ${esc(metricText(b.it))}${b.it.curated ? `<br><span class="sub">hand-picked, not ranked by data</span>` : ""}`,
    onHover: (b) => { for (const w of wonderBars) w.setHot(b ? b.key : null); },
    onClick: (b) => flyTo(b.it),
  });
  if (won && wonders.length) {
    const wBody = section(el, { title: "Wonders", kicker: "Each chosen by a published rule", note: "Hover a wonder to find it on the map; click to fly there. Parks and historic sites are ranked by Parks Canada attendance, universities by Tri-Agency funding; UNESCO sites by year of inscription." });
    let kind = "all";
    segmented(wBody, {
      label: "Kind", value: kind,
      options: [{ value: "all", label: "All" }, ...Object.entries(KIND).filter(([k]) => byKind(k)).map(([k, v]) => ({ value: k, label: v.label }))],
      onChange: (v) => { kind = v; drawWonders(); },
    });
    const wHost = mk("div");
    wBody.appendChild(wHost);
    function drawWonders() {
      wHost.innerHTML = "";
      wonderBars = [];
      const vis = wonders.filter((w) => kind === "all" || w.kind === kind);
      for (const rule of won.rules || []) {
        const list = vis.filter((w) => w.rule === rule.id);
        if (!list.length) continue;
        wHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">${esc(RULE_TITLE[rule.id] || rule.id)}</h4><p class="adv-note adv-rule">${esc(rule.text || list[0]?.rule_text || "")}</p>`);
        const host = mk("div");
        wHost.appendChild(host);
        const val = (w) => (w.kind === "university" ? w.metrics?.triagency_cad ?? w.metrics?.rd_usd : fin(w.metrics?.visits) ? w.metrics.visits : null);
        wonderBars.push(barList(host, {
          rank: !rule.curated, compact: true, ariaLabel: RULE_TITLE[rule.id] || rule.id,
          rows: list.map((w) => ({ key: w.key, label: w.short || w.name, full: w.name, sub: w.state, value: val(w), text: metricText(w), color: KIND[w.kind]?.color })),
          onHover: (r) => {
            const w = r ? wonders.find((x) => x.key === r.key) : null;
            link.hover(w ? { cells: new Set(w.cells && w.cells.length ? w.cells : w.cell != null ? [w.cell] : []), label: w.short || w.name } : null);
            bubbles.setHot(w ? w.key : null);
          },
          onClick: (r) => flyTo(wonders.find((x) => x.key === r.key)),
        }));
      }
      bubbles.set(vis.filter((w) => fin(w.x) && fin(w.y)).map((w) => ({ key: w.key, x: w.x, y: w.y, value: 1, color: KIND[w.kind]?.color || "#ccc", it: w })), { vMax: 1 });
    }
    drawWonders();
    wBody.insertAdjacentHTML("beforeend", `<p class="adv-note">Map markers: <i class="dot" style="background:${KIND.natural.color}"></i>natural · <i class="dot" style="background:${KIND.university.color}"></i>university · <i class="dot" style="background:${KIND.landmark.color}"></i>historic site · <i class="dot" style="background:${KIND.monument.color}"></i>heritage site.</p>`);
  } else el.insertAdjacentHTML("beforeend", `<p class="adv-empty pad">This data is not in this build.</p>`);
  function flyTo(w) {
    if (!w) return;
    if (w.cells && w.cells.length > 2) {
      const b = app.highlightBounds({ cells: new Set(w.cells) });
      if (b) return frameBox(app, b, { pad: 60, maxScale: 3 });
    }
    focusPoint(app, w.x, w.y, Math.min(app.cam.maxScale, Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3.2)));
  }

  // --- faith ----------------------------------------------------------------------------------------------------
  let faithStates = null;
  if (counties && lensTrad) {
    const fBody = section(el, { title: "Faith", kicker: "Census 2021 religion" });
    fBody.insertAdjacentHTML("beforeend", `<p class="adv-callout adv-caveat">${esc(lensTrad.note || lensFaith?.note || "")}</p>`);
    const cats = lensTrad.categories || [];
    const catByName = new Map(cats.map((c) => [c.name, c]));
    const popBy = new Map();
    for (const r of counties.rows) {
      const c = catByName.get(r.v.faith_tradition);
      if (c && fin(r.v.population)) popBy.set(c.id, (popBy.get(c.id) || 0) + r.v.population);
    }
    fBody.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Residents of census divisions where each tradition is the largest</h4>`);
    const tradRows = (id) => counties.rows.filter((r) => catByName.get(r.v.faith_tradition)?.id === id);
    shareBar(fBody, {
      parts: cats.map((c) => ({ key: c.id, label: c.name, value: popBy.get(c.id) || 0, color: c.color, text: `${count3(popBy.get(c.id) || 0)} people` })),
      onHover: (p) => link.hover(p ? rowsHighlight(counties, tradRows(p.key), { dim: true, label: p.label }) : null),
      onClick: () => picker.set("trad"),
    });
    fBody.insertAdjacentHTML("beforeend", `<p class="adv-note">"Largest" can be a plurality of a small share of residents. Click to colour the map by tradition.</p>`);
    let order = "most";
    const sRow = mk("div", "adv-row");
    fBody.appendChild(sRow);
    sRow.insertAdjacentHTML("beforeend", `<span class="adv-note" style="margin:0">Provinces by residents with a religion, per 100 ≈</span>`);
    segmented(sRow, { label: "Order", value: order, options: [{ value: "most", label: "Most" }, { value: "fewest", label: "Fewest" }], onChange: (v) => { order = v; drawFaith(); } });
    const sHost = mk("div");
    fBody.appendChild(sHost);
    const fColor = colorScale({ type: "seq", domain: [0, 100], ramp: lensFaith?.ramp });
    function drawFaith() {
      sHost.innerHTML = "";
      const list = stLevel.rows.filter((r) => fin(r.v.faith)).sort((a, b) => (order === "most" ? b.v.faith - a.v.faith : a.v.faith - b.v.faith)).slice(0, 10);
      faithStates = barList(sHost, {
        rank: true, compact: true, max: 100, ariaLabel: "Provinces by residents with a religion per 100",
        rows: list.map((r) => ({ key: r.key, label: r.name, value: Math.min(100, r.v.faith), text: r.v.faith.toFixed(0), color: fColor(r.v.faith) })),
        onHover: (x) => link.hover(x ? rowsHighlight(stLevel, [stLevel.byKey.get(x.key)], { dim: true }) : null),
        onClick: (x) => { picker.set("faith"); stLevel.focus(stLevel.byKey.get(x.key)); },
      });
    }
    drawFaith();
    fBody.insertAdjacentHTML("beforeend", `<p class="adv-note">Province figures are population-weighted means of census-division rates (≈). Self-reported identity, not attendance or belief.</p>`);
  }

  // --- amenities ------------------------------------------------------------------------------------------------
  let amenHist = null, amenTable = null;
  if (counties && lensAmen) {
    const aBody = section(el, { title: "Amenities and wellbeing", kicker: "Canadian Community Health Survey" });
    aBody.insertAdjacentHTML("beforeend", `<p class="adv-callout adv-caveat">${esc(lensAmen.note || "")}</p><p class="adv-note">${esc(lensAmen.description || "")}</p>`);
    const rows = counties.rows.filter((r) => fin(r.v.amenities));
    const aColor = colorScale({ type: "seq", domain: lensAmen.domain || [85, 120], ramp: lensAmen.ramp });
    amenHist = histogram(aBody, {
      values: rows.map((r) => ({ key: r.key, v: r.v.amenities })), bins: 30, domain: lensAmen.domain ? [lensAmen.domain[0] - 10, lensAmen.domain[1] + 10] : undefined,
      fmt: (v) => v.toFixed(0), unitLabel: "census divisions", label: "Histogram of census-division wellbeing index",
      colorOf: (v) => aColor(v), markers: [{ v: 100, label: "average census division" }],
      onHover: (bin) => link.hover(bin ? rowsHighlight(counties, bin.keys.map((k) => counties.byKey.get(k)), { dim: true }) : null),
    });
    amenTable = createTable(aBody, {
      caption: "Census divisions by wellbeing", rank: true, maxHeight: 240, search: "Search census divisions",
      rows: rows.filter((r) => (r.v.population || 0) >= 50000),
      columns: [
        { key: "name", label: "Census division", align: "l", width: "minmax(0,1.6fr)", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
        { key: "amenities", label: "Index", value: (r) => r.v.amenities, text: (r) => r.v.amenities.toFixed(1), bar: { max: 130, color: "rgba(126,207,142,.3)" } },
        { key: "mhlth", label: "Poor MH", short: "Fair/poor mental health", value: (r) => r.v.mhlth, text: (r) => pct(r.v.mhlth), title: "Adults rating their mental health fair or poor (CCHS, by health region)" },
        { key: "loneliness", label: "Weak belonging", value: (r) => r.v.loneliness, text: (r) => pct(r.v.loneliness), title: "Adults whose sense of belonging to their local community is weak (CCHS)", hideBelow: 400 },
      ],
      sort: { key: "amenities", dir: "desc" },
      onHover: (r) => link.hover(r ? rowsHighlight(counties, [r]) : null),
      onClick: (r) => counties.focus(r),
    });
    aBody.insertAdjacentHTML("beforeend", `<p class="adv-note">Census divisions of 50,000+ people. Values are health-region survey estimates assigned to census divisions by an approximate lookup; missing regions are left blank, never filled in.</p>`);
  }

  // --- disasters (lazy) -----------------------------------------------------------------------------------------
  const dSec = section(el, { title: "Disasters", kicker: "Canadian Disaster Database · National Fire Database" });
  dSec.innerHTML = `<p class="adv-loading">Reading the disaster records…</p>`;
  const srcEl = mk("div");
  el.appendChild(srcEl);
  const drawSources = (dis) => {
    srcEl.innerHTML = sourcesHtml(data, [...(won?.sources || []), "ca_religion", "ca_health", ...(dis?.sources || ["ca_disasters"])], [
      `Faith: ${esc(lensFaith?.note || "self-reported religious identity in the 2021 census, not attendance or belief.")}`,
      `Amenities: ${esc(lensAmen?.note || "model-based estimates, not a happiness survey.")}`,
      "The Canadian Disaster Database records events that meet its significance criteria (10+ deaths, 100+ affected, a call for help…), not every hazard; recent years are incomplete.",
      "$1B+ events: Canadian Disaster Database events with recorded cost ≥ $1B (the database ends 2022; recent events like the 2023 wildfires and 2024 Jasper/Calgary hail are not included); only about 40% of CDD events carry any cost, costs are nominal (not inflation-adjusted), and recent large events are missing, so the list is incomplete. A multi-province event counts in each province: never add provinces up.",
      "Wildfire area is the National Fire Database's final reported size; reporting thresholds differ by agency and decade.",
      "Parks and historic sites are ranked by Parks Canada attendance, each within its own rule.",
      "Tri-Agency dollars (NSERC + SSHRC + CIHR, plus tri-agency programmes administered by SSHRC such as the Research Support Fund, Canada Research Chairs and CFREF, shown as a separate line) are a proxy for research size; CIHR grants paid to affiliated hospitals are not credited to the university.",
      `Tri-Agency fiscal years are mixed: each agency's latest open award file${(() => { const fy = wonders.find((w) => w.kind === "university")?.metrics?.fiscal_years; return fy ? ` (${Object.entries(fy).map(([k, v]) => `${k === "tips" ? "tri-agency programmes" : k.toUpperCase()} ${v}`).join(", ")})` : ""; })()}.`,
    ]);
  };
  drawSources(null);
  let dState = null, dCounty = null;
  // The disaster records arrive after the rest of the dashboard is up (the view may be gone by then).
  disastersP.then((dis) => {
    if (!active()) return;
    if (!dis) dSec.innerHTML = `<p class="adv-empty">This data is not in this build.</p>`;
    else drawDisasters(dis);
    drawTiles(dis);
    drawSources(dis);
  });

  function drawDisasters(D) {
    dSec.innerHTML = "";
    const cdd = D.cdd || {}, bil = D.billion || {}, wf = D.wildfire || {};
    dSec.insertAdjacentHTML("beforeend", `<p class="adv-callout adv-caveat">The Canadian Disaster Database records significant events, not every hazard, and is not a measure of damage.</p><p class="adv-note">${esc(cdd.rule || "")}</p>`);
    const cols = cdd.counties?.columns || [];
    const ci = Object.fromEntries(cols.map((k, j) => [k, j]));
    const cRows = new Map((cdd.counties?.rows || []).map((r) => [r[ci.geoid], r]));
    const types = cdd.types || [];
    const nat = cdd.national?.by_type || {};
    const natTotal = cdd.national?.events ?? Object.values(nat).reduce((a, v) => a + (v || 0), 0);
    const y0 = (cdd.window || [])[0]?.slice(0, 4) || "2000", y1 = (cdd.window || [])[1]?.slice(0, 4) || "";
    dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">${int(natTotal)} natural disasters recorded ${esc(y0)}–${esc(y1)}, by type${fin(cdd.national?.deaths) ? ` · ${int(cdd.national.deaths)} deaths` : ""}</h4>`);
    const typeCounties = (id) => counties ? counties.rows.filter((r) => { const x = cRows.get(r.key); return x && x[ci[id]] > 0; }) : [];
    shareBar(dSec, {
      parts: types.map((t) => ({ key: t.id, label: t.name, value: nat[t.id] || 0, color: DIS_COLOR[t.id] || "#999", text: int(nat[t.id] || 0) })),
      onHover: (p) => link.hover(p ? rowsHighlight(counties, typeCounties(p.key), { dim: true, label: `Census divisions with a recorded ${p.label.toLowerCase()} event` }) : null),
      onClick: () => picker.set("dis"),
    });

    // Provinces: CDD events, $1B+ events, wildfire area.
    const wfProv = wf.provinces || {};
    const abbrs = [...new Set([...Object.keys(cdd.states || {}), ...Object.keys(bil.states || {}), ...Object.keys(wfProv).filter((a) => a !== "PC")])];
    const sRows = abbrs.map((a) => {
      const c = cdd.states?.[a], b = bil.states?.[a], row = stLevel.byKey.get(a);
      return { key: a, name: row?.name || PROV_NAME[a] || a, row, cdd: c?.total ?? null, nEvents: b?.count ?? null, nCost: b?.cost_cad ?? null, burn: wfProv[a]?.area_ha_since_1990 ?? null };
    });
    dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">By province and territory</h4>`);
    dState = createTable(dSec, {
      caption: "Disasters by province", rank: true, maxHeight: 260, search: "Search provinces",
      rows: sRows,
      columns: [
        { key: "name", label: "Prov.", align: "l", width: "minmax(0,1.4fr)", value: (r) => r.name, html: (r) => `${esc(r.name)}${r.row ? "" : ` <span class="sub">off map</span>`}` },
        { key: "cdd", label: "Events", short: "CDD events", value: (r) => r.cdd, text: (r) => (fin(r.cdd) ? int(r.cdd) : "–"), title: `Natural-disaster events in the CDD that list the province, ${y0}–${y1}` },
        { key: "nEvents", label: "$1B+", short: "$1B+ events", value: (r) => r.nEvents, text: (r) => (fin(r.nEvents) ? int(r.nEvents) : "–"), title: `CDD events with recorded cost ≥ $1B (nominal CAD), ${(bil.years || []).join("–")}; the CDD ends ${esc((cdd.as_of || "2022").slice(0, 4))}, so recent events (2023 wildfires, 2024 Jasper/Calgary hail) are not included` },
        { key: "burn", label: "Burned", short: "Wildfire area since 1990", value: (r) => r.burn, text: (r) => (fin(r.burn) ? `${count3(r.burn)} ha` : "–"), bar: { max: Math.max(...sRows.map((r) => r.burn || 0), 1), color: "rgba(232,119,74,.3)" }, title: "Area burned 1990 onward (National Fire Database), hectares" },
      ],
      sort: { key: "cdd", dir: "desc" },
      onHover: (r) => link.hover(r?.row ? rowsHighlight(stLevel, [r.row], { dim: true }) : null),
      onClick: (r) => { if (r.row) stLevel.focus(r.row); },
    });

    // Census divisions with the most events.
    if (counties) {
      dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Census divisions with the most recorded events</h4>`);
      const rows = counties.rows.filter((r) => cRows.has(r.key)).map((r) => ({ ...r, dx: cRows.get(r.key) }));
      dCounty = createTable(dSec, {
        caption: "Census divisions by disaster events", rank: true, maxHeight: 240, search: "Search census divisions", rows,
        columns: [
          { key: "name", label: "Census division", align: "l", width: "minmax(0,1.6fr)", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
          { key: "total", label: "Events", value: (r) => r.dx[ci.total], text: (r) => int(r.dx[ci.total]), bar: { max: Math.max(...rows.map((r) => r.dx[ci.total] || 0), 1), color: "rgba(207,106,74,.3)" } },
          { key: "top", label: "Mostly", align: "l", width: "minmax(0,1fr)", hideBelow: 380, value: (r) => topType(r.dx), text: (r) => types.find((t) => t.id === topType(r.dx))?.name.split(/[ ,&]/)[0] || "–" },
          { key: "last", label: "Last", align: "l", width: "78px", value: (r) => r.dx[ci.last_date], text: (r) => r.dx[ci.last_date] || "–" },
        ],
        sort: { key: "total", dir: "desc" },
        onHover: (r) => link.hover(r ? rowsHighlight(counties, [counties.byKey.get(r.key)]) : null),
        onClick: (r) => counties.focus(counties.byKey.get(r.key)),
      });
      if (fin(cdd.counties?.unplaced_events)) dSec.insertAdjacentHTML("beforeend", `<p class="adv-note">${int(cdd.counties.unplaced_events)} events have no point inside a census division and count only for their provinces.</p>`);
      function topType(x) {
        let best = null, bv = 0;
        for (const t of types) if ((x[ci[t.id]] || 0) > bv) { bv = x[ci[t.id]]; best = t.id; }
        return best;
      }
    }

    // The latest recorded events.
    const recent = cdd.recent || [];
    const evProvs = (r) => (r.provinces || []).map((a) => stLevel.byKey.get(a)?.ref).filter((i) => i != null);
    if (recent.length) {
      dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">The ${int(recent.length)} most recent recorded events (to ${esc(cdd.as_of || "")})</h4>`);
      createTable(dSec, {
        caption: "Recent disasters", maxHeight: 220, rowKey: (r) => r.id,
        rows: recent,
        columns: [
          { key: "start", label: "Date", align: "l", width: "78px", value: (r) => r.start, text: (r) => r.start },
          { key: "prov", label: "Prov.", align: "l", width: "52px", value: (r) => (r.provinces || []).join(" "), text: (r) => ((r.provinces || []).length > 2 ? `${r.provinces.length} prov.` : (r.provinces || []).join(", ")) },
          { key: "type", label: "What", align: "l", width: "minmax(0,1.6fr)", value: (r) => r.place, html: (r) => `<i class="dot" style="background:${DIS_COLOR[r.type] || "#999"}"></i>${esc(r.cdd_type || r.type)} <span class="sub">${esc(r.place || "")}</span>`, tip: (r) => `${r.cdd_type || r.type}: ${r.place || ""}${fin(r.dead) ? ` · ${r.dead} dead` : ""}${fin(r.evacuated) ? ` · ${r.evacuated} evacuated` : ""}` },
          { key: "cost", label: "Cost", value: (r) => r.total_cost_cad ?? r.insurance_cad, text: (r) => (fin(r.total_cost_cad) ? money(r.total_cost_cad) : fin(r.insurance_cad) ? `${money(r.insurance_cad)}*` : "–"), title: "Total recorded cost, CAD nominal (* insured losses only)", hideBelow: 380 },
        ],
        sort: { key: "start", dir: "desc" },
        onHover: (r) => { const s = r ? evProvs(r) : []; link.hover(s.length ? { states: new Set(s), dimOthers: true, label: `${r.cdd_type || r.type}, ${r.place || ""}` } : null); },
        onClick: (r) => { const s = evProvs(r); const b = s.length ? app.highlightBounds?.({ states: new Set(s) }) : null; if (b) frameBox(app, b, { pad: 50, maxScale: 2.6 }); },
      });
    }

    // CDD events per year.
    const byYear = cdd.national?.by_year || [];
    if (byYear.length) {
      dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Recorded events per year, ${esc(byYear[0].year)}–${esc(byYear.at(-1).year)} (CDD)</h4>`);
      dSec.appendChild(columnChart(byYear, (y) => y.events, (y) => `${y.year}: ${y.events} events`));
    }
    // $1B+ events.
    const bev = [...(bil.events || [])].sort((a, b) => (b.total_cost_cad || 0) - (a.total_cost_cad || 0));
    if (bev.length) {
      dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Billion-dollar disasters, ${(bil.years || []).join("–")} (${esc(bil.unit || "CAD")})</h4>
        <p class="adv-note"><b>${esc(bil.label || "Canadian Disaster Database events with recorded cost ≥ $1B (database ends 2022; recent events like 2023 wildfires and 2024 Jasper/Calgary hail are not included)")}</b></p>
        <ol class="adv-olist">${bev.map((e) => `<li><b>${esc(e.cdd_type || e.type)}: ${esc(e.place || "")}</b> <span class="sub">${esc((e.start || "").slice(0, 4))} · ${money(e.total_cost_cad)}${fin(e.dead) ? ` · ${int(e.dead)} deaths` : ""}</span></li>`).join("")}</ol>
        <p class="adv-note">${esc(bil.rule || "")}</p>`);
    }
    // Wildfire.
    // Start at the first year the NFDB has continuous records; earlier years are null (no coverage), not zero.
    const wStart = wf.coverage_start ?? (wf.by_year || []).find((y) => y.area_ha != null)?.year ?? 0;
    const wy = (wf.by_year || []).filter((y) => y.year >= wStart && y.area_ha != null);
    if (wy.length) {
      dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Area burned by wildfire per year, ${esc(wy[0].year)}–${esc(wy.at(-1).year)} (National Fire Database)</h4>`);
      dSec.appendChild(columnChart(wy, (y) => y.area_ha, (y) => `${y.year}: ${count3(y.area_ha)} ha, ${int(y.fires)} fires`, "#e8774a", (v) => `${count3(v)} ha`));
      const big = (wf.largest || []).slice(0, 8);
      if (big.length) dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">The largest fires on record</h4><ol class="adv-olist">${big.map((f) => `<li><b>${esc(f.name || PROV_NAME[f.agency] || f.agency)}</b> <span class="sub">${esc(f.year)} · ${count3(f.area_ha)} ha · ${esc(PROV_NAME[f.agency] || f.agency)}${f.cause === "H" ? " · human-caused" : f.cause === "N" ? " · lightning" : ""}</span></li>`).join("")}</ol>`);
      dSec.insertAdjacentHTML("beforeend", `<p class="adv-note">${esc(wf.rule || "")} ${esc(wf.coverage_note || "")}</p>`);
    }
  }

  const api = {
    onMapHover(h) {
      const owner = h.cell >= 0 ? app.w.raw.owner[h.cell] : -1;
      const sr = owner >= 0 ? stLevel.rows[owner] : null;
      faithStates?.setHot(sr ? sr.key : null);
      dState?.setHot(sr ? sr.key : null, false);
      const c = h.cell >= 0 && counties ? counties.rowAtCell(h.cell) : null;
      amenHist?.setHot(c && amenHist.binOf ? amenHist.binOf(c.v.amenities)?.i ?? null : null);
      amenTable?.setHot(c ? c.key : null, false);
      dCounty?.setHot(c ? c.key : null, false);
      if (h.item?.kind === "wonder") for (const w of wonderBars) w.setHot(h.item.data?.id ?? null);
    },
    onMapClick(ev) {
      if (ev.item?.kind !== "wonder") return false;
      flyTo(wonders.find((w) => w.id === ev.item.data?.id));
      return true;
    },
  };
  return api;

  function active() { return el.isConnected; }
}

function metricText(w) {
  const m = w.metrics || {};
  if (w.kind === "university") return fin(m.triagency_cad) ? `${money(m.triagency_cad)} Tri-Agency` : fin(m.rd_usd) ? `${money(m.rd_usd)} R&D` : "–";
  if (fin(m.visits)) return `${count3(m.visits)} visits/yr`;
  if (fin(m.inscribed)) return `UNESCO ${m.inscribed}`;
  return "historic site";
}

const titleCase = (s) => String(s || "").toLowerCase().replace(/\b([a-z])/g, (c) => c.toUpperCase()).replace(/\b(And|Of|The|In)\b/g, (w) => w.toLowerCase());

/** A small SVG column chart (one column per item). */
function columnChart(items, val, label, color = "#cf6a4a", maxFmt = (v) => v) {
  const W = 400, H = 110, m = { l: 4, r: 4, t: 6, b: 18 };
  const max = Math.max(1, ...items.map(val));
  const bw = (W - m.l - m.r) / items.length;
  const div = document.createElement("div");
  div.className = "adv-hist adv-cols-chart";
  const first = items[0]?.year, last = items[items.length - 1]?.year;
  div.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%" preserveAspectRatio="none" role="img" aria-label="Events per year">
    ${items.map((it, i) => { const h = (val(it) / max) * (H - m.t - m.b); return `<g class="bin"><rect class="hit" x="${(m.l + i * bw).toFixed(2)}" y="${m.t}" width="${bw.toFixed(2)}" height="${H - m.t - m.b}"/><rect class="bar" x="${(m.l + i * bw + 0.4).toFixed(2)}" y="${(H - m.b - h).toFixed(2)}" width="${Math.max(0.5, bw - 0.8).toFixed(2)}" height="${h.toFixed(2)}" fill="${color}"/><title>${esc(label(it))}</title></g>`; }).join("")}
    <line x1="${m.l}" x2="${W - m.r}" y1="${H - m.b + 0.5}" y2="${H - m.b + 0.5}" class="axis"/>
    <text x="${m.l}" y="${H - 5}" class="tick">${first ?? ""}</text><text x="${W - m.r}" y="${H - 5}" text-anchor="end" class="tick">${last ?? ""}</text>
    <text x="${m.l + 2}" y="${m.t + 9}" class="tick">${esc(maxFmt(max))} max</text>
  </svg>`;
  return div;
}

