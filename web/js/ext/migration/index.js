// Migration: how immigration and temporary residence changed 2021→2026, next to the 2027-2029 Levels Plan.
//
//   app mode "migration", params {year, lens}; URL hash #migration=<year>[,<lens>]; top-bar button "Migration".
//   Data: data/migration.json (pipeline/build/migration.py). Everything estimated is labelled "estimate" in the UI.
//
// The year slider drives the map lens (PR admissions per 1,000 by CMA/CA, NPR share by province, or the
// ESTIMATED NPR share by CMA/CA) and the year-marked charts: PR admissions vs the Levels Plan, the NPR stock
// by type, the population accounting (immigrants + net NPR), and top countries of citizenship.
import { esc } from "../../format.js";

const LENSES = [
  { id: "pr", label: "PR per 1,000 (CMA/CA)" },
  { id: "npr", label: "NPR share (province)" },
  { id: "npre", label: "NPR share (CMA/CA, estimate)" },
];
const TYPE_COLOR = { work: "#d0a040", study: "#4a86d6", work_study: "#7fb0e8", asylum: "#c2463d", other: "#8a8f9a" };
const RAMP = ["#1d2a4a", "#2c4f7c", "#3e7fa6", "#5fb3a6", "#a9d67a", "#f6e05a"];
const PR_COLOR = "#c9a45c", PLAN_COLOR = "#e8e2d0", OTI_COLOR = "#5fae6a";

const MON = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const thru = (M) => MON[+M.partial.through.slice(5)];
const fmtK = (v) => (v == null ? "–" : Math.abs(v) >= 1e6 ? `${(v / 1e6).toFixed(2)}M` : Math.abs(v) >= 1e4 ? `${Math.round(v / 1e3)}K` : Math.abs(v) >= 1e3 ? `${(v / 1e3).toFixed(1)}K` : String(Math.round(v)));
const fmtI = (v) => (v == null ? "–" : Math.round(v).toLocaleString("en-CA"));
const fmtP = (v, d = 1) => (v == null ? "–" : `${(v * 100).toFixed(d)}%`);
const sgn = (v, f = fmtK) => (v == null ? "–" : `${v >= 0 ? "+" : "−"}${f(Math.abs(v))}`);

function injectCss() {
  if (document.getElementById("migration-css")) return;
  const l = document.createElement("link");
  l.id = "migration-css";
  l.rel = "stylesheet";
  l.href = new URL("./migration.css", import.meta.url).href;
  document.head.appendChild(l);
}

function rampColor(t) {
  t = Math.max(0, Math.min(1, t));
  const x = t * (RAMP.length - 1), i = Math.min(RAMP.length - 2, Math.floor(x)), f = x - i;
  const a = RAMP[i].match(/\w\w/g).map((h) => parseInt(h, 16)), b = RAMP[i + 1].match(/\w\w/g).map((h) => parseInt(h, 16));
  return `rgb(${a.map((v, k) => Math.round(v + (b[k] - v) * f)).join(",")})`;
}

// ---------------------------------------------------------------- map lenses (one object per lens/year, cached)
function makeLenses(app, M) {
  const cache = new Map();
  const w = app.w, n = w.grid.size, owner = w.raw.owner;
  const states = app.data.states || [];
  const cities = app.data.cities || [];
  const cellCity = new Map();
  for (let k = cities.length - 1; k >= 0; k--) for (const cell of cities[k].footprint || []) cellCity.set(cell, cities[k]);
  for (const c of cities) if (c.cell != null) cellCity.set(c.cell, c);
  const yi = (y) => M.years.indexOf(y);
  // A fixed domain across years so the slider shows change, not re-scaled colours.
  const allVals = (f) => M.years.flatMap((_, i) => f(i)).filter((v) => Number.isFinite(v)).sort((a, b) => a - b);
  const q = (s, p) => (s.length ? s[Math.min(s.length - 1, Math.floor(p * (s.length - 1)))] : 0);
  const cmaVals = (key) => (i) => Object.values(M.cmas).map((c) => c[key]?.[i]);
  const dom = {
    pr: [0, q(allVals(cmaVals("pr_per_1000")), 0.97)],
    npr: [0, q(allVals((i) => Object.values(M.provinces).map((p) => p.npr_share[i])), 1)],
    npre: [0, q(allVals(cmaVals("npr_est_share")), 0.98)],
  };
  return function lens(id, year) {
    const key = `${id}|${year}`;
    if (cache.has(key)) return cache.get(key);
    const i = yi(year);
    const values = new Array(n).fill(null);
    const part = M.partial && year === M.partial.year;
    let L;
    if (id === "npr") {
      for (let c = 0; c < n; c++) {
        const s = states[owner[c]];
        const v = s ? M.provinces[s.fips]?.npr_share?.[i] : null;
        if (owner[c] >= 0 && Number.isFinite(v)) values[c] = v;
      }
      L = { name: `NPR share of population, ${year}`, unit: "of residents", format: "pct",
        description: `Non-permanent residents (permit holders, families, asylum claimants) as a share of residents on July 1 ${year}, by province (StatCan 17-10-0121 ÷ population estimate). Province is the finest level StatCan publishes.` };
    } else {
      const field = id === "pr" ? "pr_per_1000" : "npr_est_share";
      for (const [cell, city] of cellCity) {
        const v = M.cmas[city.id]?.[field]?.[i];
        if (owner[cell] >= 0 && Number.isFinite(v)) values[cell] = v;
      }
      L = id === "pr"
        ? { name: `PR admissions per 1,000, ${year}${part ? " (annualized est.)" : ""}`, unit: "per 1,000 residents", format: "float",
          description: `New permanent residents admitted in ${year} per 1,000 residents, by CMA/CA of intended destination (IRCC).${part ? ` ${year} covers Jan–${thru(M)} only, ×12/${M.partial.months}: an ESTIMATE.` : ""} Includes people already in Canada on temporary permits. Grey hexes lie outside CMAs/CAs.` }
        : { name: `ESTIMATED NPR share by CMA/CA, ${year}`, unit: "of residents (estimate)", format: "pct",
          description: "ESTIMATE, not an official figure: province NPR stock (17-10-0121) shared out by each area's Census 2021 NPR count plus its cumulative net NPR (17-10-0149), calibrated to the province total. Grey hexes lie outside CMAs/CAs." };
    }
    const lensObj = {
      id: `mig-${id}-${year}`, group: "people", icon: "l-people", emoji: "🧭", scale: "linear",
      domain: dom[id], ramp: RAMP, higher_is: "neutral", source: "ca_immigration", values, ...L,
    };
    cache.set(key, lensObj);
    return lensObj;
  };
}

// ---------------------------------------------------------------- tiny SVG chart kit
const W = 420;
function svg(h, body, label) {
  return `<svg class="mig-svg" viewBox="0 0 ${W} ${h}" width="100%" role="img" aria-label="${esc(label)}">${body}</svg>`;
}
function axisY(x0, y0, y1, max, ticks = 4, f = fmtK) {
  let s = "";
  for (let k = 0; k <= ticks; k++) {
    const v = (max * k) / ticks, y = y0 - ((y0 - y1) * k) / ticks;
    s += `<line x1="${x0}" x2="${W - 6}" y1="${y}" y2="${y}" class="mig-grid"/><text x="${x0 - 4}" y="${y + 3}" class="mig-ax" text-anchor="end">${f(v)}</text>`;
  }
  return s;
}

function prChart(M, year) {
  const L = M.levels, yrs = [...M.years, 2027, 2028, 2029];
  const pr = M.canada.pr, ann = M.canada.pr_annualized;
  const maxV = 650000;
  const H = 210, x0 = 44, y0 = H - 26, y1 = 12, bw = (W - x0 - 10) / yrs.length;
  const Y = (v) => y0 - ((y0 - y1) * v) / maxV;
  let s = axisY(x0, y0, y1, maxV);
  yrs.forEach((y, k) => {
    const x = x0 + k * bw + bw * 0.18, bwi = bw * 0.64, i = M.years.indexOf(y);
    const sel = y === year ? " sel" : "";
    if (i >= 0) {
      if (ann[i] !== pr[i]) s += `<rect x="${x}" y="${Y(ann[i])}" width="${bwi}" height="${y0 - Y(ann[i])}" class="mig-est" ><title>${y} annualized ESTIMATE: ${fmtI(ann[i])}</title></rect>`;
      s += `<rect x="${x}" y="${Y(pr[i])}" width="${bwi}" height="${y0 - Y(pr[i])}" fill="${PR_COLOR}" class="mig-bar${sel}"><title>${y}: ${fmtI(pr[i])} PR admissions${ann[i] !== pr[i] ? ` (Jan–${thru(M)})` : ""}</title></rect>`;
    } else {
      // future: 380K target (planned) + up to 200K one-time in-Canada transitions in 2027 only
      const t = L.pr_targets[String(y)];
      s += `<rect x="${x}" y="${Y(t)}" width="${bwi}" height="${y0 - Y(t)}" class="mig-plan"><title>${y} Levels Plan target ${fmtI(t)}${y > 2027 ? " (notional)" : ""}</title></rect>`;
      if (y === 2027) {
        const top = t + L.one_time_2027.max;
        s += `<rect x="${x}" y="${Y(top)}" width="${bwi}" height="${Y(t) - Y(top)}" class="mig-oti"><title>Up to ${fmtI(L.one_time_2027.max)} one-time in-Canada transitions (already here: no population added)</title></rect>`;
        s += `<text x="${x + bwi / 2}" y="${Y(top) - 3}" class="mig-ax" text-anchor="middle">≤${fmtK(top)}</text>`;
      }
      const [lo, hi] = L.pr_range_2027_2029;
      s += `<line x1="${x + bwi / 2}" x2="${x + bwi / 2}" y1="${Y(lo)}" y2="${Y(hi)}" class="mig-range"/>`;
    }
    const t = L.pr_targets[String(y)];
    if (t) s += `<line x1="${x - 2}" x2="${x + bwi + 2}" y1="${Y(t)}" y2="${Y(t)}" class="mig-target"><title>${y} plan target ${fmtI(t)}</title></line>`;
    s += `<text x="${x + bwi / 2}" y="${y0 + 13}" class="mig-ax${sel}" text-anchor="middle">${String(y).slice(2)}'</text>`;
  });
  return svg(H, s, "Permanent resident admissions by year against Levels Plan targets");
}

function nprChart(M, year) {
  const keys = ["work", "work_study", "study", "asylum", "other"];
  const N = M.canada.npr, share = M.canada.npr_share;
  const H = 200, x0 = 44, y0 = H - 26, y1 = 12, bw = (W - x0 - 40) / M.years.length;
  const max = 3200000;
  const Y = (v) => y0 - ((y0 - y1) * v) / max;
  let s = axisY(x0, y0, y1, max);
  M.years.forEach((y, i) => {
    const x = x0 + i * bw + bw * 0.15, bwi = bw * 0.7;
    let acc = 0;
    for (const k of keys) {
      const v = N[k][i] || 0;
      s += `<rect x="${x}" y="${Y(acc + v)}" width="${bwi}" height="${Y(acc) - Y(acc + v)}" fill="${TYPE_COLOR[k]}" class="mig-bar${y === year ? " sel" : ""}"><title>July 1 ${y} · ${esc(M.npr_types[k])}: ${fmtI(v)}</title></rect>`;
      acc += v;
    }
    s += `<text x="${x + bwi / 2}" y="${Y(N.total[i]) - 3}" class="mig-ax" text-anchor="middle">${fmtP(share[i])}</text>`;
    s += `<text x="${x + bwi / 2}" y="${y0 + 13}" class="mig-ax${y === year ? " sel" : ""}" text-anchor="middle">${y}</text>`;
  });
  // the "under 5% of population" goal at the latest population
  const pop = M.canada.pop[M.canada.pop.length - 1];
  const t5 = pop * M.levels.npr_target_share;
  s += `<line x1="${x0}" x2="${W - 36}" y1="${Y(t5)}" y2="${Y(t5)}" class="mig-target dash"/><text x="${W - 34}" y="${Y(t5) + 3}" class="mig-ax" text-anchor="end" dy="-4" dx="30">5% goal</text>`;
  return svg(H, s, "Non-permanent resident stock by type, July 1 each year");
}

function accountChart(M, year) {
  // Population change from international migration: Immigrants + net NPR (no double count of transitions).
  const imm = M.canada.immigrants_component, net = M.canada.net_npr_component, nq = M.canada.component_quarters;
  const H = 170, x0 = 44, y1 = 10, y0 = H - 22, bw = (W - x0 - 10) / M.years.length;
  const max = 1300000, min = -200000;
  const Y = (v) => y0 - ((y0 - y1) * (v - min)) / (max - min);
  let s = "";
  for (const v of [-200000, 0, 400000, 800000, 1200000]) s += `<line x1="${x0}" x2="${W - 6}" y1="${Y(v)}" y2="${Y(v)}" class="mig-grid${v === 0 ? " zero" : ""}"/><text x="${x0 - 4}" y="${Y(v) + 3}" class="mig-ax" text-anchor="end">${fmtK(v)}</text>`;
  M.years.forEach((y, i) => {
    const x = x0 + i * bw + bw * 0.12, b = bw * 0.36;
    const a = imm[i] || 0, n = net[i] || 0;
    s += `<rect x="${x}" y="${Y(a)}" width="${b}" height="${Y(0) - Y(a)}" fill="${PR_COLOR}" class="mig-bar${y === year ? " sel" : ""}"><title>${y}: immigrants ${fmtI(a)}${nq[i] < 4 ? ` (${nq[i]} quarters)` : ""}</title></rect>`;
    s += `<rect x="${x + b + 2}" y="${Math.min(Y(n), Y(0))}" width="${b}" height="${Math.abs(Y(0) - Y(n))}" fill="${n >= 0 ? "#4a86d6" : "#c2463d"}" class="mig-bar${y === year ? " sel" : ""}"><title>${y}: net NPR ${sgn(n, fmtI)}${nq[i] < 4 ? ` (${nq[i]} quarters)` : ""}</title></rect>`;
    s += `<text x="${x + b}" y="${y0 + 13}" class="mig-ax${y === year ? " sel" : ""}" text-anchor="middle">${y}${nq[i] < 4 ? "*" : ""}</text>`;
  });
  return svg(H, s, "Immigrants and net non-permanent residents per calendar year");
}

function countryBars(M, kind, year, n = 10) {
  const C = M.countries[kind], i = M.years.indexOf(year), i0 = 0;
  const rows = Object.entries(C.rows).map(([k, v]) => ({ k, v: v[i], v0: v[i0] })).sort((a, b) => b.v - a.v).slice(0, n);
  const rank0 = C.rank[0];
  const max = rows[0]?.v || 1;
  return `<div class="mig-cbars">${rows.map((r, j) => {
    const r0 = rank0.indexOf(r.k);
    const mv = r0 < 0 ? `<em class="up" title="not in the 2021 top 10">new</em>` : r0 > j ? `<em class="up">▲${r0 - j}</em>` : r0 < j ? `<em class="down">▼${j - r0}</em>` : `<em>=</em>`;
    const ch = r.v0 ? (r.v / (year === M.partial?.year ? M.partial.months / 12 : 1)) / r.v0 - 1 : null;
    return `<div class="mig-crow" title="${esc(r.k)}: ${fmtI(r.v)} in ${year}; ${fmtI(r.v0)} in 2021${ch != null ? ` (${ch >= 0 ? "+" : ""}${Math.round(ch * 100)}%${year === M.partial?.year ? ", annualized estimate" : ""})` : ""}; ${(r.v / C.total[i] * 100).toFixed(1)}% of all">
      <span class="n">${j + 1}</span><span class="c">${esc(r.k)}</span>${mv}
      <span class="b"><i style="width:${(r.v / max) * 100}%"></i></span><span class="v">${fmtK(r.v)}</span><span class="s">${fmtP(r.v / C.total[i], 0)}</span></div>`;
  }).join("")}</div>`;
}

function countryLines(M, kind) {
  const C = M.countries[kind];
  const top = Object.entries(C.rows).sort((a, b) => b[1].reduce((x, y) => x + y, 0) - a[1].reduce((x, y) => x + y, 0)).slice(0, 6);
  const cols = ["#c9a45c", "#4a86d6", "#c2463d", "#5fae6a", "#9a7bc9", "#2fa4b8"];
  const H = 150, x0 = 44, y0 = H - 20, y1 = 10, ny = M.years.length;
  // shares of the year's total, so the partial 2026 year compares fairly
  const sh = top.map(([, v]) => v.map((x, i) => x / (C.total[i] || 1)));
  const max = Math.max(...sh.flat()) * 1.08;
  const X = (i) => x0 + 8 + (i * (W - x0 - 80)) / (ny - 1), Y = (v) => y0 - ((y0 - y1) * v) / max;
  let s = axisY(x0, y0, y1, max, 3, (v) => fmtP(v, 0));
  // end labels, pushed apart so they never overlap
  const ly = top.map((_, j) => ({ j, y: Y(sh[j][ny - 1]) + 3 })).sort((p, q2) => p.y - q2.y);
  for (let k = 1; k < ly.length; k++) ly[k].y = Math.max(ly[k].y, ly[k - 1].y + 10);
  const shift = Math.max(0, ly[ly.length - 1].y - (y0 + 4));
  ly.forEach((o) => (o.y -= shift));
  top.forEach(([k], j) => {
    s += `<polyline fill="none" stroke="${cols[j]}" stroke-width="2" points="${sh[j].map((v, i) => `${X(i)},${Y(v)}`).join(" ")}"><title>${esc(k)}</title></polyline>`;
    const yy = ly.find((o) => o.j === j).y;
    s += `<text x="${X(ny - 1) + 4}" y="${yy}" class="mig-ax" style="fill:${cols[j]}">${esc(k.length > 12 ? k.slice(0, 11) + "…" : k)}</text>`;
  });
  M.years.forEach((y, i) => (s += `<text x="${X(i)}" y="${y0 + 13}" class="mig-ax" text-anchor="middle">${y}</text>`));
  return svg(H, s, "Share of the year's total, top six countries");
}

// ---------------------------------------------------------------- the dock
function render(app, M, st, el, setLens) {
  const i = M.years.indexOf(st.year), c = M.canada, last = M.years.length - 1;
  const part = M.partial && st.year === M.partial.year;
  const P = Object.entries(M.provinces);
  const provRows = P.map(([k, p]) => ({ k, ...p, s: p.npr_share[i], s0: p.npr_share[0], r: p.pr_per_1000[i] }))
    .sort((a, b) => (b.s ?? 0) - (a.s ?? 0));
  const cm = Object.entries(M.cmas).filter(([, x]) => x.type === "CMA" && (x.pop[0] || 0) >= 100000);
  const topPr = cm.map(([k, x]) => ({ k, x, v: x.pr_per_1000[i] })).filter((r) => r.v != null).sort((a, b) => b.v - a.v).slice(0, 10);
  const topNpr = cm.map(([k, x]) => ({ k, x, v: x.npr_est[i], s: x.npr_est_share[i] })).filter((r) => r.v != null).sort((a, b) => b.v - a.v).slice(0, 8);
  const dNpr = c.npr.total[i] - c.npr.total[0];
  const L = M.levels;
  const N = M.notes;
  el.innerHTML = `
  <div class="mig-root">
    <header class="mig-head"><div><small>Migration</small><h2>Who came, who stayed: 2021 → ${M.years[last]}</h2></div>
      <button class="mig-x" type="button" aria-label="Close" data-close>✕</button></header>
    <div class="mig-slider">
      <label for="mig-year">Year <b>${st.year}${part ? ` <span class="est">Jan–${thru(M)}</span>` : ""}</b></label>
      <input id="mig-year" type="range" min="${M.years[0]}" max="${M.years[last]}" step="1" value="${st.year}" list="mig-ticks">
      <div class="mig-ticks">${M.years.map((y) => `<span class="${y === st.year ? "on" : ""}">${y}</span>`).join("")}</div>
      <div class="mig-seg" role="radiogroup" aria-label="Map">${LENSES.map((l) => `<button type="button" role="radio" aria-checked="${l.id === st.lens}" data-lens="${l.id}" class="${l.id === st.lens ? "on" : ""}${l.id === "npre" ? " estl" : ""}">${esc(l.label)}</button>`).join("")}</div>
      <div class="mig-legend"><span>${st.lens === "pr" ? "0" : "0%"}</span><i style="background:linear-gradient(90deg,${RAMP.join(",")})"></i><span data-dmax></span>${st.lens === "npre" ? `<b class="est">ESTIMATE</b>` : ""}</div>
    </div>

    <div class="mig-tiles">
      <div><small>PR admissions ${st.year}</small><b>${fmtK(c.pr[i])}</b><span>${part ? `Jan–${thru(M)} · ≈${fmtK(c.pr_annualized[i])}/yr <em class="est">est.</em>` : `target ${fmtK(L.pr_targets[String(st.year)])}`}</span></div>
      <div><small>NPR stock, July 1 ${st.year}</small><b>${fmtK(c.npr.total[i])}</b><span>${fmtP(c.npr_share[i])} of residents · ${i ? `${sgn(dNpr)} vs 2021` : "baseline"}</span></div>
      <div><small>Asylum-related NPRs</small><b>${fmtK(c.npr.asylum[i])}</b><span>${i ? `${(c.npr.asylum[i] / c.npr.asylum[0]).toFixed(1)}× 2021` : "baseline"}</span></div>
    </div>

    <section class="mig-sec"><h3>Permanent residents vs the Levels Plan</h3>
      ${prChart(M, st.year)}
      <div class="mig-key"><span><i style="background:${PR_COLOR}"></i>Admitted</span><span><i class="k-est"></i>2026 annualized (est.)</span><span><i class="k-plan"></i>Plan target</span><span><i class="k-oti"></i>2027 one-time in-Canada transitions (≤200K)</span><span><i class="k-line"></i>Target / range</span></div>
      <p class="mig-note">${esc(N.pr)} ${esc(N.pr_2026)} 2027–29: ${fmtK(L.pr_targets["2027"])} a year (range ${fmtK(L.pr_range_2027_2029[0])}–${fmtK(L.pr_range_2027_2029[1])}), plus ${esc(L.one_time_2027.label)} New temporary arrivals: ${fmtK(L.tr_arrivals_2027_2029.workers)} workers + ${fmtK(L.tr_arrivals_2027_2029.students)} students a year.</p>
    </section>

    <section class="mig-sec"><h3>Non-permanent residents by type <small>July 1 · StatCan estimate</small></h3>
      ${nprChart(M, st.year)}
      <div class="mig-key">${["work", "work_study", "study", "asylum", "other"].map((k) => `<span><i style="background:${TYPE_COLOR[k]}"></i>${esc(M.npr_types[k])}</span>`).join("")}</div>
      <p class="mig-note">${esc(N.npr)} Students fell from ${fmtK(c.npr.study[3])} (2024) to ${fmtK(c.npr.study[last])}; asylum-related rose every year.</p>
    </section>

    <section class="mig-sec"><h3>What actually added to the population</h3>
      ${accountChart(M, st.year)}
      <div class="mig-key"><span><i style="background:${PR_COLOR}"></i>Immigrants (new PRs)</span><span><i style="background:#4a86d6"></i>Net NPR (+)</span><span><i style="background:#c2463d"></i>Net NPR (−)</span></div>
      <p class="mig-note">${esc(N.double_count)} A temporary resident who becomes PR is +1 immigrant and −1 net NPR, so the two bars add up without counting them twice. StatCan 17-10-0040, calendar years${c.component_quarters[last] < 4 ? `; *${M.years[last]} = ${c.component_quarters[last]} quarters` : ""}.</p>
    </section>

    <section class="mig-sec"><h3>Where they came from <small>country of citizenship · national</small></h3>
      <div class="mig-seg small" role="radiogroup" aria-label="Flow">${[["pr", "New PRs"], ["study", "Study permits"], ["work_imp", "IMP work permits"]].map(([k, l]) => `<button type="button" data-ck="${k}" class="${k === st.ck ? "on" : ""}" aria-checked="${k === st.ck}" role="radio">${l}</button>`).join("")}</div>
      ${countryBars(M, st.ck, st.year)}
      <h4>Share of each year's total, top six</h4>
      ${countryLines(M, st.ck)}
      <p class="mig-note">${esc(N.countries)} ▲▼ = rank change vs 2021. ${st.ck !== "pr" ? esc(N.permits) : ""}</p>
    </section>

    <section class="mig-sec"><h3>CMAs: new PRs per 1,000 residents, ${st.year}${part ? ` <span class="est">annualized est.</span>` : ""}</h3>
      <div class="mig-cbars">${topPr.map((r, j) => `<div class="mig-crow" data-city="${r.k}" title="${esc(r.x.name)}: ${fmtI(r.x.pr[i])} PR admissions in ${st.year}"><span class="n">${j + 1}</span><span class="c">${esc(r.x.name)}</span><span class="b"><i style="width:${(r.v / topPr[0].v) * 100}%"></i></span><span class="v">${r.v.toFixed(1)}</span><span class="s">${fmtK(r.x.pr[i])}</span></div>`).join("")}</div>
      <p class="mig-note">${esc(N.pr_per_1000)} CMAs of 100,000+ in 2021. Click a row to open its City View.</p>
    </section>

    <section class="mig-sec"><h3>CMAs: non-permanent residents, July 1 ${st.year} <span class="est">ESTIMATE</span></h3>
      <div class="mig-cbars">${topNpr.map((r, j) => `<div class="mig-crow" data-city="${r.k}" title="${esc(r.x.name)}: ≈${fmtI(r.v)} NPRs (estimate); Census 2021 counted ${fmtI(r.x.census_npr_2021)}"><span class="n">${j + 1}</span><span class="c">${esc(r.x.name)}</span><span class="b est"><i style="width:${(r.v / topNpr[0].v) * 100}%"></i></span><span class="v">≈${fmtK(r.v)}</span><span class="s">${fmtP(r.s)}</span></div>`).join("")}</div>
      <p class="mig-note">${esc(N.npr_est)}</p>
    </section>

    <section class="mig-sec"><h3>Provinces, ${st.year}</h3>
      <table class="mig-tab"><thead><tr><th>Province</th><th title="NPR share, July 1">NPR %</th><th>Δ since 2021</th><th title="PR admissions per 1,000">PR /1k</th><th>Asylum claims</th></tr></thead><tbody>
      ${provRows.map((p) => `<tr data-prov="${p.k}"><td>${esc(p.name)}</td><td>${fmtP(p.s)}</td><td class="${(p.s - p.s0) >= 0 ? "up" : "down"}">${p.s != null && p.s0 != null ? `${p.s - p.s0 >= 0 ? "+" : "−"}${Math.abs((p.s - p.s0) * 100).toFixed(1)} pt` : "–"}</td><td>${p.r != null ? p.r.toFixed(1) : "–"}${part ? "*" : ""}</td><td>${fmtK(p.asylum?.[i])}</td></tr>`).join("")}
      </tbody></table>
      <p class="mig-note">Asylum claims = claims made in the province that year (IRCC; a flow, not a stock). ${part ? "*annualized estimate." : ""}</p>
    </section>

    <footer class="mig-foot"><b>Sources</b> · ${esc(M.vintage)}. IRCC open data (OGL-Canada), counts rounded to 5. Levels Plans: ${L.urls.map((u, k) => `<a href="${esc(u)}" target="_blank" rel="noopener">[${k + 1}]</a>`).join(" ")}. ${esc(L.note)}</footer>
  </div>`;
  const dmax = el.querySelector("[data-dmax]");
  const lensObj = setLens();
  if (dmax && lensObj) dmax.textContent = lensObj.format === "pct" ? fmtP(lensObj.domain[1], 0) : lensObj.domain[1].toFixed(0);
}

export function install(app) {
  injectCss();
  let M = null, lens = null, el = null;
  const st = { year: 2026, lens: "pr", ck: "pr" };

  const btn = app.ui.addTopButton({
    id: "btn-migration", icon: "🧭", label: "Migration", title: "Migration 2021→2026: permanent and temporary residents, and the Levels Plan",
    onClick: () => (app.mode === "migration" ? app.setMode(null) : app.setMode("migration", {})),
  });
  app.on("mode", ({ name }) => btn?.setAttribute("aria-pressed", String(name === "migration")));

  const draw = () => {
    if (!el || !M) return;
    const scroll = el.scrollTop;
    render(app, M, st, el, () => { const l = lens(st.lens, st.year); app.setLens(l); return l; });
    el.scrollTop = scroll;
    app.hash?.soon?.();
  };

  async function enter(params) {
    if (params?.year) st.year = +params.year;
    if (params?.lens && LENSES.some((l) => l.id === params.lens)) st.lens = params.lens;
    el = app.ui.dock("left", { width: innerWidth >= 1200 ? 460 : Math.round(Math.min(460, Math.max(340, innerWidth * 0.38))), label: "Migration" });
    el.classList.add("mig-dock");
    el.innerHTML = `<p class="mig-note" style="padding:16px">Loading migration data…</p>`;
    M = M || (await app.loadData("migration"));
    if (app.mode !== "migration") return;
    if (!M) { el.innerHTML = `<p class="mig-note" style="padding:16px">Migration data is not in this build.</p>`; return; }
    if (!M.years.includes(st.year)) st.year = M.years[M.years.length - 1];
    lens = lens || makeLenses(app, M);
    draw();
    el.oninput = (e) => {
      if (e.target.id === "mig-year") { st.year = +e.target.value; draw(); el.querySelector("#mig-year")?.focus(); }
    };
    el.onclick = (e) => {
      const t = e.target.closest("[data-lens],[data-ck],[data-close],[data-city],[data-prov]");
      if (!t) return;
      if (t.dataset.close != null) return app.setMode(null);
      if (t.dataset.lens) { st.lens = t.dataset.lens; draw(); }
      else if (t.dataset.ck) { st.ck = t.dataset.ck; draw(); }
      else if (t.dataset.city) {
        const city = (app.data.cities || []).find((c) => c.id === t.dataset.city);
        if (city && app.cityView?.open) app.cityView.open(city);
        else if (city) app.selectCity?.(city);
      } else if (t.dataset.prov) app.selectState?.(t.dataset.prov);
    };
  }

  app.registerMode("migration", {
    enter,
    exit() {
      if (el) { el.classList.remove("mig-dock"); el.oninput = el.onclick = null; }
      el = null;
      app.ui.undock("left");
      app.setLens(null);
    },
  });

  app.hash.register("migration", {
    get: () => (app.mode === "migration" ? `${st.year},${st.lens}` : null),
    set(v) {
      if (v) {
        const [y, l] = String(v).split(",");
        if (app.mode !== "migration") app.setMode("migration", { year: y, lens: l });
        else { if (+y) st.year = +y; if (l) st.lens = l; draw(); }
      } else if (app.mode === "migration") app.setMode(null);
    },
  });
  app.migration = { get data() { return M; }, state: st, redraw: draw };
}
