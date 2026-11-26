// Lakes & Bays advisor ("Keeper of the Waters"): Great Lakes levels 1918→ with record bands, maximum ice cover
// 1973→, Lake Erie's algal-bloom severity, the Canadian Areas of Concern, rivers to Hudson and James Bay, and Seaway
// cargo. Everything comes from lakes.json (pipeline/build/lakes.py), lazy-loaded; nulls are gaps, never zeros.
import { esc, fin, el as mk } from "../core/util.js";
import { int } from "../core/fmt.js";
import { barList } from "../core/charts.js";
import { section, tiles, segmented, sourcesHtml } from "../core/view.js";
import { focusPoint } from "../core/frame.js";
import { AOC_STATUS, monthLabel } from "../../lakes/index.js";

const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const LAKE_SHORT = { superior: "Superior", miHuron: "Michigan–Huron", clair: "St. Clair", erie: "Erie", ontario: "Ontario" };
const ICE_KEYS = [["bas", "All lakes"], ["sup", "Superior"], ["mic", "Michigan"], ["hur", "Huron"], ["eri", "Erie"], ["ont", "Ontario"]];

// --- a small SVG line / bar chart --------------------------------------------------------------------------------
// opts: {x0, x1, y0, y1, series: [{pts: [[x, y|null]], color, width, dash, label}], bars: [{x, y, color, title}],
//        bands: [{y0, y1, color, label}], hlines: [{y, color, dash, label}], points: [{x, y, color, label}],
//        xfmt, yfmt, height, label}
function chart(host, o) {
  const W = Math.max(280, host.clientWidth || 420), H = o.height || 170;
  const m = { l: 44, r: 10, t: 10, b: 22 };
  const sx = (x) => m.l + ((x - o.x0) / (o.x1 - o.x0 || 1)) * (W - m.l - m.r);
  const sy = (y) => H - m.b - ((y - o.y0) / (o.y1 - o.y0 || 1)) * (H - m.t - m.b);
  const yfmt = o.yfmt || String, xfmt = o.xfmt || String;
  const yt = niceTicks(o.y0, o.y1, 4), xt = niceTicks(o.x0, o.x1, 6).filter((v) => Number.isInteger(v));
  const path = (pts) => {
    let d = "", pen = false;
    for (const [x, y] of pts) {
      if (!fin(y)) { pen = false; continue; }
      d += `${pen ? "L" : "M"}${sx(x).toFixed(1)} ${sy(y).toFixed(1)}`;
      pen = true;
    }
    return d;
  };
  const bw = o.bars?.length ? Math.max(1, (W - m.l - m.r) / (o.x1 - o.x0 + 1) - 1.2) : 0;
  host.insertAdjacentHTML("beforeend", `<div class="adv-lchart"><svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(o.label || "Chart")}">
    ${(o.bands || []).map((b) => `<rect x="${m.l}" width="${W - m.l - m.r}" y="${sy(b.y1).toFixed(1)}" height="${Math.max(0.5, sy(b.y0) - sy(b.y1)).toFixed(1)}" fill="${b.color}"><title>${esc(b.label || "")}</title></rect>`).join("")}
    ${yt.map((v) => `<line x1="${m.l}" x2="${W - m.r}" y1="${sy(v).toFixed(1)}" y2="${sy(v).toFixed(1)}" class="grid"/><text x="${m.l - 4}" y="${(sy(v) + 3).toFixed(1)}" text-anchor="end" class="tick">${esc(yfmt(v))}</text>`).join("")}
    ${xt.map((v) => `<text x="${sx(v).toFixed(1)}" y="${H - 6}" text-anchor="middle" class="tick">${esc(xfmt(v))}</text>`).join("")}
    ${(o.bars || []).map((b) => fin(b.y) ? `<rect x="${(sx(b.x) - bw / 2).toFixed(1)}" y="${sy(Math.max(b.y, o.y0)).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(0.5, sy(o.y0) - sy(Math.max(b.y, o.y0))).toFixed(1)}" fill="${b.color}"><title>${esc(b.title || "")}</title></rect>` : "").join("")}
    ${(o.hlines || []).map((h) => `<line x1="${m.l}" x2="${W - m.r}" y1="${sy(h.y).toFixed(1)}" y2="${sy(h.y).toFixed(1)}" stroke="${h.color}" stroke-dasharray="${h.dash || "4 3"}" stroke-width="1"><title>${esc(h.label || "")}</title></line>`).join("")}
    ${(o.series || []).map((s) => `<path d="${path(s.pts)}" fill="none" stroke="${s.color}" stroke-width="${s.width || 1.2}" ${s.dash ? `stroke-dasharray="${s.dash}"` : ""} stroke-linejoin="round"><title>${esc(s.label || "")}</title></path>`).join("")}
    ${(o.points || []).map((p) => `<circle cx="${sx(p.x).toFixed(1)}" cy="${sy(p.y).toFixed(1)}" r="3.2" fill="${p.color}" stroke="#120d06"><title>${esc(p.label || "")}</title></circle>`).join("")}
    <line x1="${m.l}" x2="${W - m.r}" y1="${H - m.b + 0.5}" y2="${H - m.b + 0.5}" class="axis"/>
  </svg>${o.legend ? `<div class="adv-lleg">${o.legend.map((l) => `<span><i style="background:${l.color}${l.dash ? ";height:0;border-top:2px dashed " + l.color : ""}"></i>${esc(l.label)}</span>`).join("")}</div>` : ""}</div>`);
}
function niceTicks(a, b, n) {
  const span = b - a;
  if (!(span > 0)) return [a];
  const step0 = span / n, mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((s) => s >= step0) || mag * 10;
  const out = [];
  for (let v = Math.ceil(a / step) * step; v <= b + 1e-9; v += step) out.push(+v.toFixed(6));
  return out;
}
const ext = (vals) => { const v = vals.filter(fin); return [Math.min(...v), Math.max(...v)]; };
const m2 = (v) => (fin(v) ? `${v.toFixed(2)} m` : "–");
const signed = (v) => (fin(v) ? `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(2)} m` : "–");

export async function mount(ctx) {
  const { app, data, el, link } = ctx;
  const doc = await app.loadData("lakes").catch(() => null);
  if (!doc) {
    el.insertAdjacentHTML("beforeend", `<p class="adv-empty pad">lakes.json is not in this build (run <code>uv run python -m pipeline build lakes --deps</code>).</p>`);
    return {};
  }
  const { levels, ice, hab, aoc, rivers, seaway } = doc;
  const iceY = ice.years.at(-1);
  const winter = (y) => `${y - 1}–${String(y).slice(2)}`;
  const bas = ice.lakes.bas;

  // --- headline -------------------------------------------------------------------------------------------------
  const t = aoc.totals;
  const habLast = hab.years.at(-1);
  el.insertAdjacentHTML("beforeend", tiles([
    { label: "AOCs restored", value: `${t.by_status.restored} / ${t.aocs}`, sub: `${t.by_status.in_recovery} in recovery · ${t.by_status.listed} listed (ECCC, Mar 2025)` },
    { label: "Beneficial uses", value: `${t.restored} / ${t.buis}`, sub: "impairments restored across the 17 AOCs" },
    { label: `Max ice ${winter(iceY)}`, value: fin(bas.pct.at(-1)) ? `${bas.pct.at(-1).toFixed(1)}%` : "–", sub: `all Great Lakes; mean ${bas.mean.toFixed(1)}% since ${ice.years[0]}` },
    { label: `Erie bloom ${habLast.year}`, value: fin(habLast.severity) ? `${habLast.severity}` : "–", sub: "NOAA severity index (worst 2011 = 10)" },
  ]));

  // --- map row ----------------------------------------------------------------------------------------------------
  const aocOn = () => !!app.lakes?.on.aoc;
  const mapRow = mk("div", "adv-sec adv-mapsec");
  el.appendChild(mapRow);
  const drawMapRow = () => {
    mapRow.innerHTML = `<button type="button" class="adv-mini" data-aoc aria-pressed="${aocOn()}">${aocOn() ? "Hide" : "Show"} Areas of Concern on the map</button>
      <span class="adv-note">Hover a lake below to light up its hexes; hover a lake hex on the map for its level and ice.</span>`;
  };
  drawMapRow();
  mapRow.addEventListener("click", (e) => {
    if (!e.target.closest("[data-aoc]")) return;
    app.ui.setMapToggle?.("aoc", !aocOn());
    drawMapRow();
  });
  const lakeHi = (l) => (l ? { cells: new Set(l.cells), color: "#8fd3ff", label: l.name } : null);

  // --- levels -----------------------------------------------------------------------------------------------------
  const lvBody = section(el, {
    title: "Lake levels, 1918 to now",
    note: `Lake-wide monthly mean levels (metres, ${esc(levels.datum)}), coordinated by the US Army Corps of Engineers and the Canadian Hydrographic Service (NOAA GLERL). The band spans each lake's lowest and highest month on record; the dashed line is the mean of all months. ${esc(monthLabel(levels.lakes[0].end))} is the current month and provisional. Michigan and Huron are one lake hydraulically and share one level.`,
  });
  let lakeKey = "superior";
  const lakeBy = new Map(levels.lakes.map((l) => [l.key, l]));
  const lvPick = mk("div");
  const lvCard = mk("div", "adv-lakecard");
  const lvChart = mk("div");
  lvBody.append(lvPick, lvCard, lvChart);
  segmented(lvPick, { options: levels.lakes.map((l) => ({ value: l.key, label: LAKE_SHORT[l.key] })), value: lakeKey, label: "Lake", onChange: (v) => { lakeKey = v; drawLevels(); link.base(lakeHi(lakeBy.get(v))); } });
  lvPick.addEventListener("pointerover", (e) => { const b = e.target.closest("[data-v]"); link.hover(b ? lakeHi(lakeBy.get(b.dataset.v)) : null); });
  lvPick.addEventListener("pointerleave", () => link.hover(null));
  function drawLevels() {
    const l = lakeBy.get(lakeKey);
    const lt = l.latest, mon = MON[+lt.month.slice(5, 7) - 1];
    const d = l.derived;
    lvCard.innerHTML = `<div class="adv-kv">
      <div><span class="k">${esc(monthLabel(lt.month))} <em>provisional</em></span><b>${m2(lt.level)}</b></div>
      <div><span class="k">vs ${mon} long-term mean (${m2(lt.lt_mean)})</span><b class="${lt.vs_lt_mean_m >= 0 ? "up" : "down"}">${signed(lt.vs_lt_mean_m)}</b></div>
      <div><span class="k">${mon} record low / high</span><b>${m2(lt.month_record_low)} / ${m2(lt.month_record_high)}</b></div>
      <div><span class="k">All-time low / high</span><b>${m2(d.record_low.level)} <small>${esc(monthLabel(d.record_low.month))}</small> / ${m2(d.record_high.level)} <small>${esc(monthLabel(d.record_high.month))}</small></b></div>
    </div>`;
    const y0 = +l.start.slice(0, 4), m0 = +l.start.slice(5, 7) - 1;
    const pts = l.monthly.map((v, i) => [y0 + (m0 + i) / 12, v]);
    const ann = Object.entries(l.annual).map(([y, v]) => [+y + 0.5, v]);
    const [lo, hi] = [d.record_low.level, d.record_high.level];
    const pad = (hi - lo) * 0.08;
    const at = (ym) => +ym.slice(0, 4) + (+ym.slice(5, 7) - 1) / 12;
    lvChart.innerHTML = "";
    chart(lvChart, {
      x0: y0, x1: at(l.end) + 1 / 12, y0: lo - pad, y1: hi + pad, height: 180,
      label: `${l.name} monthly level ${l.start} to ${l.end}`,
      bands: [{ y0: lo, y1: hi, color: "rgba(143,211,255,.10)", label: `Record range ${lo.toFixed(2)}–${hi.toFixed(2)} m` }],
      hlines: [{ y: d.mean_all_months, color: "#c9a45c", label: `Mean of all months ${d.mean_all_months.toFixed(2)} m` }, { y: lo, color: "rgba(240,120,110,.7)", dash: "1 2", label: "Record low" }, { y: hi, color: "rgba(240,120,110,.7)", dash: "1 2", label: "Record high" }],
      series: [{ pts, color: "rgba(143,211,255,.55)", width: 0.8, label: "Monthly mean" }, { pts: ann, color: "#8fd3ff", width: 1.8, label: "Annual mean (complete years)" }],
      points: [{ x: at(d.record_high.month), y: hi, color: "#f07a6e", label: `Record high ${hi} m, ${monthLabel(d.record_high.month)}` }, { x: at(d.record_low.month), y: lo, color: "#f07a6e", label: `Record low ${lo} m, ${monthLabel(d.record_low.month)}` }, { x: at(lt.month), y: lt.level, color: "#ffe08a", label: `${monthLabel(lt.month)} (provisional) ${lt.level} m` }],
      yfmt: (v) => v.toFixed(1), xfmt: String,
      legend: [{ color: "rgba(143,211,255,.55)", label: "monthly" }, { color: "#8fd3ff", label: "annual mean" }, { color: "#c9a45c", dash: 1, label: "mean of all months" }, { color: "rgba(143,211,255,.3)", label: "record range" }, { color: "#ffe08a", label: "latest (provisional)" }],
    });
  }
  drawLevels();
  link.base(lakeHi(lakeBy.get(lakeKey)));

  // --- ice ----------------------------------------------------------------------------------------------------------
  const iceBody = section(el, {
    title: `Maximum ice cover, ${ice.years[0]}–${iceY}`,
    note: `The winter's highest share of lake area covered by ice (NOAA GLERL Great Lakes Ice Cover Database, from US and Canadian Ice Service charts). Year = the winter's end (${iceY} = winter ${winter(iceY)}). Lake St. Clair is not in the series.`,
  });
  let iceKey = "bas";
  const icePick = mk("div"), iceChart = mk("div"), iceTable = mk("div");
  iceBody.append(icePick, iceChart, iceTable);
  segmented(icePick, { options: ICE_KEYS.map(([value, label]) => ({ value, label })), value: iceKey, label: "Lake", onChange: (v) => { iceKey = v; drawIce(); } });
  function drawIce() {
    const L = ice.lakes[iceKey];
    iceChart.innerHTML = "";
    chart(iceChart, {
      x0: ice.years[0], x1: iceY, y0: 0, y1: 100, height: 150, label: `${L.name} annual maximum ice cover`,
      bars: ice.years.map((y, i) => ({ x: y, y: L.pct[i], color: L.pct[i] < L.mean ? "#5b8fb8" : "#cfe6f5", title: `${winter(y)}: ${fin(L.pct[i]) ? L.pct[i].toFixed(1) + "%" : "no data"}${L.date[i] ? ` (${L.date[i]})` : ""}` })),
      hlines: [{ y: L.mean, color: "#c9a45c", label: `Mean ${L.mean.toFixed(1)}%` }],
      yfmt: (v) => `${v}%`,
      legend: [{ color: "#cfe6f5", label: "above the mean" }, { color: "#5b8fb8", label: "below the mean" }, { color: "#c9a45c", dash: 1, label: `mean ${L.mean.toFixed(1)}%` }],
    });
  }
  drawIce();
  iceTable.innerHTML = `<table class="adv-simple"><thead><tr><th>Lake</th><th>${winter(iceY)}</th><th>date</th><th>mean</th><th>lowest</th><th>highest</th></tr></thead><tbody>${ICE_KEYS.map(([k]) => {
    const L = ice.lakes[k];
    return `<tr><td>${esc(L.name)}</td><td><b>${fin(L.pct.at(-1)) ? L.pct.at(-1).toFixed(1) + "%" : "–"}</b></td><td>${esc(L.date.at(-1) || "–")}</td><td>${L.mean.toFixed(1)}%</td><td>${L.min.toFixed(1)}%</td><td>${L.max.toFixed(1)}%</td></tr>`;
  }).join("")}</tbody></table>`;

  // --- HAB --------------------------------------------------------------------------------------------------------
  const habBody = section(el, {
    title: `Lake Erie algal blooms, ${hab.years[0].year}–${habLast.year}`,
    note: `NOAA NCCOS cyanobacteria bloom severity index, mostly the western basin (2011, the worst, = 10 by construction; floored at 0.3). Re-curated series: some years differ from the bulletins first announced.`,
  });
  const habMax = Math.max(...hab.years.map((y) => y.severity).filter(fin));
  chart(habBody, {
    x0: hab.years[0].year, x1: habLast.year, y0: 0, y1: Math.ceil(habMax), height: 140, label: "Lake Erie bloom severity by year",
    bars: hab.years.map((y) => ({ x: y.year, y: y.severity, color: y.severity >= 7 ? "#3fa34d" : y.severity >= 4 ? "#7cc46a" : "#b9dca0", title: `${y.year}: severity ${fin(y.severity) ? y.severity : "–"}${fin(y.area_km2_max) ? ` · peak ${int(y.area_km2_max)} km²` : ""}${y.date_max ? ` on ${y.date_max}` : ""}` })),
    yfmt: String,
  });

  // --- AOCs ---------------------------------------------------------------------------------------------------------
  const aocBody = section(el, {
    title: "Areas of Concern",
    note: `The ${aoc.items.length} Great Lakes Areas of Concern in Canada, status as of 31 March 2025 (ECCC Canadian Environmental Sustainability Indicators). An AOC is delisted (restored) when all its impaired beneficial uses are restored; an Area in Recovery has done all the actions it can and awaits the environment's response. Click a row to fly to it.`,
  });
  const order = { listed: 0, in_recovery: 1, restored: 2 };
  const rows = [...aoc.items].sort((a, b) => order[a.status_key] - order[b.status_key] || a.n_restored / a.n_buis - b.n_restored / b.n_buis);
  aocBody.insertAdjacentHTML("beforeend", `<table class="adv-simple adv-aoc"><thead><tr><th>Area of Concern</th><th>Lake</th><th>Status</th><th title="Beneficial use impairments restored of the total identified">Uses restored</th></tr></thead><tbody>${rows.map((a) => {
    const st = AOC_STATUS[a.status_key];
    const w = a.n_buis ? (a.n_restored / a.n_buis) * 100 : 0;
    return `<tr data-aoc="${esc(a.id)}" tabindex="0" title="${esc(a.buis.map((b) => `${b.status === "Restored" ? "✓" : b.status === "Impaired" ? "✗" : "·"} ${b.use}${b.year ? ` (${b.year})` : ""}${b.status !== "Restored" && b.status !== "Impaired" ? ` (${b.status})` : ""}`).join("\n"))}"><td>${esc(a.name)}${a.binational ? ` <span class="sub">binational</span>` : ""}</td><td>${esc(a.lake || "river")}</td><td><span class="adv-dot" style="background:${st.color}"></span>${esc(st.short)}</td><td><span class="adv-frac"><i style="width:${w.toFixed(0)}%"></i></span> ${a.n_restored} / ${a.n_buis}</td></tr>`;
  }).join("")}</tbody></table>`);
  const aocById = new Map(aoc.items.map((a) => [a.id, a]));
  const goAoc = (tr) => {
    const a = aocById.get(tr.dataset.aoc);
    if (!a || a.x == null) return;
    if (!aocOn()) { app.ui.setMapToggle?.("aoc", true); drawMapRow(); }
    focusPoint(app, a.x, a.y, Math.max(app.cam.scale, 0.9));
  };
  aocBody.addEventListener("click", (e) => { const tr = e.target.closest("tr[data-aoc]"); if (tr) goAoc(tr); });
  aocBody.addEventListener("keydown", (e) => { const tr = e.target.closest("tr[data-aoc]"); if (tr && e.key === "Enter") goAoc(tr); });
  aocBody.addEventListener("pointerover", (e) => {
    const tr = e.target.closest("tr[data-aoc]");
    const a = tr && aocById.get(tr.dataset.aoc);
    link.hover(a && a.cell >= 0 ? { cells: new Set([a.cell]), label: a.name } : null);
  });
  aocBody.addEventListener("pointerleave", () => link.hover(null));

  // --- Hudson / James Bay rivers ------------------------------------------------------------------------------------
  const rvBody = section(el, {
    title: "Rivers to Hudson and James Bay",
    note: `Mean discharge (m³/s) at Water Survey of Canada gauges (HYDAT). ${esc(rivers.rule)} Regulated rivers are flagged ⚑; discontinued gauges show the years they cover.`,
  });
  const stById = new Map(rivers.stations.map((s) => [s.id, s]));
  let stSel = rivers.stations[0].id;
  const yr = (ym) => ym.slice(0, 4);
  barList(rvBody, {
    rows: rivers.stations.map((s) => ({
      key: s.id, label: `${s.regulated ? "⚑ " : ""}${s.river}`, value: s.mean_annual, text: `${int(s.mean_annual)} m³/s`,
      sub: `${s.prov} · ${yr(s.first)}–${yr(s.last)}${s.status === "Discontinued" ? " (gauge closed)" : ""}`,
      color: s.regulated ? "#e8a33a" : "#5b9fd0",
    })),
    selected: stSel, compact: true, ariaLabel: "Mean annual discharge by river",
    onClick: (r) => { stSel = r.key; drawRiver(); },
  });
  const rvDetail = mk("div", "adv-river");
  rvBody.appendChild(rvDetail);
  function drawRiver() {
    const s = stById.get(stSel);
    rvBody.querySelectorAll(".adv-bar").forEach((b) => b.classList.toggle("sel", b.dataset.key === stSel));
    rvDetail.innerHTML = `<h4 class="adv-h4">${esc(s.river)} <span class="sub">${esc(s.name.toLowerCase())} (${esc(s.id)}), ${int(s.drainage_km2)} km² gross drainage area (WSC) · record ${esc(s.first)} – ${esc(s.last)}${s.status === "Discontinued" ? ", gauge discontinued" : ""}</span></h4>${s.note ? `<p class="adv-note warn">⚑ ${esc(s.note)}</p>` : ""}`;
    const ann = Object.entries(s.annual).map(([y, v]) => [+y, v]);
    const grid = mk("div", "adv-two");
    rvDetail.appendChild(grid);
    const a = mk("div"), b = mk("div");
    grid.append(a, b);
    a.insertAdjacentHTML("beforeend", `<div class="adv-cap">Annual mean, complete years</div>`);
    if (ann.length) {
      const hi = ext(ann.map((p) => p[1]))[1];
      const y0 = +yr(s.first), y1 = +yr(s.last);
      chart(a, {
        x0: y0, x1: y1, y0: 0, y1: hi * 1.08, height: 130, label: `${s.river} annual mean discharge`,
        bars: Array.from({ length: y1 - y0 + 1 }, (_, i) => ({ x: y0 + i, y: s.annual[String(y0 + i)] ?? null, color: s.regulated ? "#e8a33a" : "#5b9fd0", title: `${y0 + i}: ${fin(s.annual[String(y0 + i)]) ? int(s.annual[String(y0 + i)]) + " m³/s" : "incomplete year"}` })),
        hlines: [{ y: s.mean_annual, color: "#c9a45c", label: `Mean ${int(s.mean_annual)} m³/s` }],
        yfmt: (v) => int(v),
      });
    } else a.insertAdjacentHTML("beforeend", `<p class="adv-empty">No complete year.</p>`);
    b.insertAdjacentHTML("beforeend", `<div class="adv-cap">Mean by month (hydrograph)</div>`);
    const mm = s.monthly_mean;
    chart(b, {
      x0: 0.5, x1: 12.5, y0: 0, y1: Math.max(...mm.filter(fin)) * 1.1, height: 130, label: `${s.river} mean monthly discharge`,
      bars: mm.map((v, i) => ({ x: i + 1, y: v, color: "#8fd3ff", title: `${MON[i]}: ${fin(v) ? int(v) + " m³/s" : "–"}` })),
      yfmt: (v) => int(v), xfmt: (v) => (v >= 1 && v <= 12 ? MON[v - 1] : ""),
    });
  }
  drawRiver();

  // --- Seaway -------------------------------------------------------------------------------------------------------
  const swBody = section(el, {
    title: `St. Lawrence Seaway cargo, ${seaway.years[0].year}–${seaway.years.at(-1).year}`,
    note: "Million tonnes through each section per navigation season (Transport Canada, table M14, from SLSMC). The two sections overlap (much cargo passes both), so never add them.",
  });
  const swVals = seaway.years.flatMap((y) => [y.mlo, y.welland]);
  const [slo, shi] = ext(swVals);
  chart(swBody, {
    x0: seaway.years[0].year, x1: seaway.years.at(-1).year, y0: Math.floor(slo - 2), y1: Math.ceil(shi + 1), height: 140, label: "Seaway cargo by section",
    series: [{ pts: seaway.years.map((y) => [y.year, y.mlo]), color: "#2fa4b8", width: 2, label: seaway.sections.mlo }, { pts: seaway.years.map((y) => [y.year, y.welland]), color: "#e0b54c", width: 2, label: seaway.sections.welland }],
    points: seaway.years.flatMap((y) => [{ x: y.year, y: y.mlo, color: "#2fa4b8", label: `${y.year} ${seaway.sections.mlo}: ${y.mlo} Mt` }, { x: y.year, y: y.welland, color: "#e0b54c", label: `${y.year} ${seaway.sections.welland}: ${y.welland} Mt` }]),
    yfmt: (v) => `${v} Mt`,
    legend: [{ color: "#2fa4b8", label: `${seaway.sections.mlo} (${seaway.years.at(-1).mlo} Mt in ${seaway.years.at(-1).year})` }, { color: "#e0b54c", label: `${seaway.sections.welland} (${seaway.years.at(-1).welland} Mt)` }],
  });

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, doc.sources, [
    `Lake levels are lake-wide averages in metres above IGLD 1985; the latest month (${esc(monthLabel(levels.lakes[0].end))}) is provisional and will be revised.`,
    "Records and long-term means come from GLERL's files (period of record since 1918); the mean of all months is computed by canciv.",
    "Areas of Concern are drawn at label points (a named bay, river or community), not their boundaries. US-only AOCs are not included.",
    "Nelson and Churchill flows are regulated (Churchill River Diversion, 1976–77); La Grande's gauge stops in 1978, before the La Grande dams; Severn and Nottaway gauges are discontinued.",
    "The NOAA bloom index was re-curated; some years differ from the bulletins first published.",
  ]));
  return { destroy() { link.clear(); } };
}
