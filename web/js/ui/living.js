// Low income, housing market, crime, life expectancy, government finance and (opt-in) CIHI health-system figures:
// HTML renderers shared by the province panel, the City View and the advisors. Data: living.json, cihi.json (only
// in builds made with the CIHI flag; living.cihi says whether it exists, so no 404 is ever requested).
import { esc, int, compact } from "../format.js";
import { sparkline } from "../ext/cityView/charts.js";

const fin = (v) => v != null && Number.isFinite(v);
const dash = "–";
export const pc = (v, d = 1) => (fin(v) ? `${v.toFixed(d)}%` : dash);
const cad = (v) => (fin(v) ? `${v < 0 ? "−" : ""}$${compact(Math.abs(v))}` : dash);
const cad0 = (v) => (fin(v) ? `${v < 0 ? "−" : ""}$${int(Math.abs(v))}` : dash);
const kv = (label, v, tip = "") => `<div class="cv-kv lv-kv"${tip ? ` title="${esc(tip)}"` : ""}><span>${esc(label)}</span><b>${v ?? dash}</b></div>`;
const note = (t) => `<p class="cv-note lv-note">${t}</p>`;

/** Last non-null [year, value] of a {year: value} series (CIHI keys like "2025 f" are kept as published). */
export function lastOf(series) {
  const e = Object.entries(series || {}).filter(([, v]) => fin(v));
  return e.length ? e[e.length - 1] : [null, null];
}
const seriesOf = (o, from = null) => Object.entries(o || {}).filter(([y, v]) => fin(v) && (from == null || +String(y).slice(0, 4) >= from))
  .map(([y, v]) => ({ year: String(y).replace(/^(\d{4})\/(\d{4})$/, (_, a, b) => `${a.slice(2)}–${b.slice(2)}`), value: v }));

let livingP = null, cihiP = null;
/** Loads living.json and, when that build has it, cihi.json. → {living, cihi} (either may be null). */
export function loadLiving(loadData) {
  livingP ??= Promise.resolve(loadData("living")).catch(() => null);
  return livingP.then((living) => {
    if (!living?.cihi) return { living, cihi: null };
    cihiP ??= Promise.resolve(loadData("cihi")).catch(() => null);
    return cihiP.then((cihi) => ({ living, cihi }));
  });
}

export function cihiCredit(cihi) {
  if (!cihi) return "";
  return `<p class="cv-note lv-cihi">${esc(cihi.attribution)} ${(cihi.licensors || []).map(esc).join(" ")} ${esc(cihi.rule)}</p>`;
}

// ---- province panel ---------------------------------------------------------------------------------------------
export function provinceHtml(living, cihi, pr) {
  if (!living) return `<p class="muted">Health, low-income and finance figures are not in this data build.</p>`;
  const r = living.regions?.[pr] || {}, ca = living.regions?.["01"] || {};
  const le = r.life_expectancy, cle = ca.life_expectancy, mo = r.mortality, cmo = ca.mortality;
  const li = living.low_income?.provinces?.[pr], cli = living.low_income?.canada;
  const f = r.finance;
  let html = `<div class="cv-kvs">
    ${kv(`Life expectancy at birth ${le?.period || ""}`, le ? `${le.at_birth.both?.toFixed(1) ?? dash} yrs <small>CA ${cle?.at_birth?.both?.toFixed(1) ?? dash}</small>` : null, "StatCan 13-10-0988, both sexes")}
    ${kv("… men / women", le ? `${le.at_birth.male?.toFixed(1) ?? dash} / ${le.at_birth.female?.toFixed(1) ?? dash}` : null)}
    ${kv(`Premature deaths ${mo?.period || ""}`, mo ? `${mo.premature?.toFixed(1) ?? dash} <small>CA ${cmo?.premature?.toFixed(1) ?? dash}</small>` : null, "Deaths under 75 per 100,000, age-standardized (13-10-0931)")}
    ${kv("Low income (LIM-AT) 2020", li ? `${pc(li["2020"].pct)} <small>2015 ${pc(li["2015"].pct)} · CA ${pc(cli?.["2020"]?.pct)}</small>` : null, living.notes?.low_income || "")}
  </div>
  ${note("2020 low income is lowered by pandemic benefits (CERB etc.); 2015 is the 2016 Census on 2021 boundaries.")}`;
  if (f) {
    const y = String(f.years.at(-1)), st = f.status?.[y] === "p" ? " (preliminary)" : "";
    const fy = (yy) => `FY${yy}/${String(+yy + 1).slice(2)}`;
    html += `<h4 class="cv-h4">Provincial government finance · ${fy(y)}${st}</h4><div class="cv-kvs">
      ${kv("Revenue", `${cad(f.revenue[y])} <small>${cad0(f.revenue_pc[y])} per person</small>`)}
      ${kv("Expense", `${cad(f.expense[y])} <small>${cad0(f.expense_pc[y])} per person</small>`)}
      ${kv("Net operating balance", `${cad(f.balance[y])} <small>${cad0(f.balance_pc[y])} per person</small>`)}
      ${kv("Net debt", `${cad(f.net_debt[y])} <small>${cad0(f.net_debt_pc[y])} per person</small>`, "Liabilities − financial assets")}
    </div>
    ${sparkline(seriesOf(f.net_debt_pc), { fmt: cad0, title: "Net debt per person by fiscal year", height: 84 })}
    ${note(`Net debt per person, ${fy(f.years[0])}–${fy(y)}. ${esc(living.notes?.finance || "")} ${esc(living.vintages?.finance || "")}.`)}`;
  }
  if (cihi) html += cihiProvince(cihi, pr);
  return html;
}

export function cihiProvince(cihi, pr) {
  const p = cihi?.provinces?.[pr];
  if (!p) return "";
  const [py, pv] = lastOf(p.physicians_per100k?.total);
  const nurse = Object.entries(p.nurses_direct_care_per10k || {}).map(([t, s]) => [t, ...lastOf(s)]).filter(([, y]) => y);
  const waits = ["Hip Replacement", "Knee Replacement", "Cataract Surgery"].map((k) => [k, ...lastOf(p.wait_pct_benchmark?.[k])]);
  const sp = p.health_spending_per_capita?.total || {};
  const fc = cihi.forecast_years || [];
  const spRow = fc.map((y) => `${esc(y)}: ${cad0(sp[y])}`).join(" · ");
  return `<h4 class="cv-h4">Health system (CIHI)</h4><div class="cv-kvs">
    ${kv(`Physicians per 100,000${py ? ` (${py})` : ""}`, fin(pv) ? pv.toFixed(1) : null, "Scott's Medical Database; as published by CIHI")}
    ${nurse.map(([t, y, v]) => kv(`${t} in direct care per 10,000 (${y})`, v.toFixed(1))).join("")}
    ${waits.map(([k, y, v]) => kv(`${k}: % within benchmark${y ? ` (${y})` : ""}`, fin(v) ? `${v.toFixed(1)}%` : null)).join("")}
    ${kv("Health spending per person (forecast)", spRow || null, "CIHI National Health Expenditure Trends: years marked f are CIHI forecasts")}
  </div>${cihiCredit(cihi)}`;
}

// ---- City View: living section ----------------------------------------------------------------------------------
export function cityLivingHtml(living, c) {
  if (!living) return `<p class="muted cv-note">Living-conditions data are not in this data build.</p>`;
  const r = c.muni ? living.munis?.[c.id] : living.cities?.[c.id];
  if (!r) return `<p class="muted cv-note">No living-conditions data for ${esc(c.name)}.</p>`;
  const lvl = (x) => (x?.level === "cma" ? ` <small>(${esc(c.cma_name || "CMA")} ${esc(c.cma_kind || "CMA")})</small>` : "");
  const parts = [];
  const li = r.low_income;
  const liName = c.muni ? c.name : r.core_name;
  parts.push(`<h4 class="cv-h4">Low income (LIM-AT)${!c.muni && liName ? ` · ${esc(liName)}` : ""}</h4>`);
  if (li) {
    const pv = living.low_income?.provinces?.[(c.muni ? c.id : r.core_csd || "").slice(0, 2)];
    parts.push(`<div class="cv-kvs">
      ${kv("2020 (pandemic-benefit year)", `${pc(li["2020"].pct)} <small>${li["2020"].low != null ? `${compact(li["2020"].low)} people` : ""}${pv ? ` · province ${pc(pv["2020"].pct)}` : ""}</small>`)}
      ${kv("2015", pc(li["2015"].pct))}
      ${kv("Children 0–17 / seniors 65+ (2020)", `${pc(li.ages_2020?.["0_17"])} / ${pc(li.ages_2020?.["65_plus"])}`)}
    </div>${note(`${esc(living.notes?.low_income || "")}${c.muni ? "" : ` ${esc(living.notes?.core_low_income || "")}`}`)}`);
  } else parts.push(note("Not published (suppressed) for this place."));

  const rent = r.rent, vac = r.vacancy, st = r.starts;
  parts.push(`<h4 class="cv-h4">Rental market &amp; building</h4>`);
  if (rent || vac || st) {
    const [ry, rv] = lastOf(rent?.series_2br), [vy, vv] = lastOf(vac?.series), [sy, sv] = lastOf(st?.annual);
    parts.push(`<div class="cv-kvs">
      ${kv(`Average rent, 2-bedroom${ry ? ` (Oct ${ry})` : ""}`, rent ? `${cad0(rv)}${lvl(rent)}` : null, "CMHC purpose-built rentals, row + apartment 3+ units")}
      ${kv(`Vacancy rate${vy ? ` (Oct ${vy})` : ""}`, vac ? `${pc(vv)}${lvl(vac)}` : null)}
      ${kv(`Housing starts${sy ? ` (${sy})` : ""}`, st ? `${int(sv)} <small>${fin(st.per_1000?.[sy]) ? `${st.per_1000[sy].toFixed(1)} per 1,000 residents` : ""}</small>${lvl(st)}` : null, living.notes?.starts || "")}
    </div>`);
    if (rent) parts.push(sparkline(seriesOf(rent.series_2br), { fmt: cad0, title: `Average 2-bedroom rent, ${rent.name}`, height: 84 }));
    if (vac) parts.push(sparkline(seriesOf(vac.series), { fmt: (v) => pc(v), title: `Rental vacancy rate, ${vac.name}`, height: 72 }));
    if (st) parts.push(sparkline(seriesOf(st.annual), { fmt: (v) => int(v), title: `Housing starts per year, ${st.name}`, height: 72 }));
    parts.push(note(`Charts: 2-bedroom rent, vacancy rate and annual starts. ${esc(living.notes?.rent || "")} ${esc(living.vintages?.rent || "")}; ${esc(living.vintages?.starts || "")}.`));
  } else parts.push(note("CMHC does not publish rents, vacancy or starts for this place."));

  const cr = r.crime;
  parts.push(`<h4 class="cv-h4">Crime Severity Index${cr ? ` · ${esc(cr.name)}${lvl(cr)}` : ""}</h4>`);
  if (cr) {
    const [cy, cv] = lastOf(cr.csi), [ky, kvv] = lastOf(cr.clearance);
    parts.push(`<div class="cv-kvs">${kv(`Crime Severity Index (${cy})`, fin(cv) ? cv.toFixed(1) : null, "Canada 2006 = 100")}
      ${kv(`Violent CSI (${cy})`, fin(cr.csi_violent?.[cy]) ? cr.csi_violent[cy].toFixed(1) : null)}
      ${kv(`Weighted clearance rate (${ky})`, fin(kvv) ? `${kvv.toFixed(1)}%` : null, "Share of incidents solved, weighted by seriousness")}</div>
      ${sparkline(seriesOf(cr.csi), { fmt: (v) => v.toFixed(1), title: "Crime Severity Index by year", height: 72 })}
      ${sparkline(seriesOf(cr.clearance), { fmt: (v) => `${v.toFixed(1)}%`, title: "Weighted clearance rate by year", height: 72 })}
      ${note(`CSI and weighted clearance rate by year. ${esc(living.notes?.crime || "")} ${esc(living.vintages?.crime || "")}.`)}`);
  } else parts.push(note("Published for census metropolitan areas only."));

  const hr = r.health_region;
  parts.push(`<h4 class="cv-h4">Life expectancy · health region</h4>`);
  if (hr) {
    parts.push(`<div class="cv-kvs">${hr.regions.map((g) => kv(`${g.name} (${hr.period})`, fin(g.le) ? `${g.le.toFixed(1)} yrs <small>${fin(g.premature_asr) ? `premature deaths ${g.premature_asr.toFixed(0)}/100k` : ""}</small>` : null)).join("")}
      ${kv("Province", fin(hr.province_le) ? `${hr.province_le.toFixed(1)} yrs` : null)}</div>
      ${note(`Life expectancy at birth of the health region${hr.regions.length > 1 ? "s" : ""} that ${esc(c.name)} is assigned to (approximate). ${esc(living.notes?.health_region || "")} ${esc(living.vintages?.life_expectancy || "")}.`)}`);
  } else parts.push(note("No health-region figure."));
  return parts.join("");
}

// ---- advisor tables -----------------------------------------------------------------------------------------------
const table = (head, rows, caption) => `<div class="lv-tablewrap"><table class="lv-table"><caption>${esc(caption)}</caption>
  <thead><tr>${head.map((h, k) => `<th${k ? ' class="n"' : ""}>${h}</th>`).join("")}</tr></thead>
  <tbody>${rows.join("")}</tbody></table></div>`;
const provName = (states, u) => (states || []).find((s) => s.fips === u)?.name || u;

export function financeTableHtml(living, states) {
  if (!living?.regions) return `<p class="adv-empty">Not in this data build.</p>`;
  const prs = Object.entries(living.regions).filter(([u, r]) => u !== "01" && r.finance);
  if (!prs.length) return `<p class="adv-empty">Not in this data build.</p>`;
  const y = String(prs[0][1].finance.years.at(-1));
  const status = prs[0][1].finance.status?.[y] === "p" ? " (preliminary)" : "";
  prs.sort((a, b) => (b[1].finance.net_debt_pc[y] ?? -Infinity) - (a[1].finance.net_debt_pc[y] ?? -Infinity));
  const rows = prs.map(([u, r]) => {
    const f = r.finance;
    return `<tr><td>${esc(provName(states, u))}</td><td class="n">${cad0(f.revenue_pc[y])}</td><td class="n">${cad0(f.expense_pc[y])}</td>
      <td class="n ${fin(f.balance_pc[y]) && f.balance_pc[y] < 0 ? "bad" : ""}">${cad0(f.balance_pc[y])}</td><td class="n">${cad0(f.net_debt_pc[y])}</td></tr>`;
  });
  const fy = `FY${y}/${String(+y + 1).slice(2)}`;
  return table(["Province / territory", "Revenue", "Expense", "Balance", "Net debt"], rows, `Per person, ${fy}${status}; sorted by net debt`)
    + note(`${esc(living.notes?.finance || "")} ${esc(living.vintages?.finance || "")}.`);
}

export function marketTableHtml(living, cities) {
  if (!living?.cities) return `<p class="adv-empty">Not in this data build.</p>`;
  const byId = new Map((cities || []).map((c) => [c.id, c]));
  const list = Object.entries(living.cities).filter(([, r]) => r.vacancy || r.starts)
    .map(([u, r]) => ({ u, c: byId.get(u), r, rent: lastOf(r.rent?.series_2br), vac: lastOf(r.vacancy?.series), st: lastOf(r.starts?.per_1000) }))
    .filter((x) => x.c).sort((a, b) => (b.rent[1] ?? -1) - (a.rent[1] ?? -1));
  const ry = list.find((x) => x.rent[0])?.rent[0], vy = list.find((x) => x.vac[0])?.vac[0], sy = list.find((x) => x.st[0])?.st[0];
  const rows = list.map((x) => `<tr><td><button type="button" class="adv-link" data-cma="${esc(x.u)}">${esc(x.c.name)}</button></td>
    <td class="n">${cad0(x.rent[1])}</td><td class="n">${pc(x.vac[1])}</td><td class="n">${fin(x.st[1]) ? x.st[1].toFixed(1) : dash}</td></tr>`);
  return table(["CMA", `2-bed rent ${ry || ""}`, `Vacancy ${vy || ""}`, `Starts /1,000 ${sy || ""}`], rows, "CMHC rental market and housing starts")
    + note(`${esc(living.notes?.rent || "")} ${esc(living.notes?.starts || "")}`);
}

export function lifeTableHtml(living, states) {
  if (!living?.regions) return `<p class="adv-empty">Not in this data build.</p>`;
  const ca = living.regions["01"] || {};
  const prs = Object.entries(living.regions).filter(([u, r]) => u !== "01" && r.life_expectancy)
    .sort((a, b) => (b[1].life_expectancy.at_birth.both ?? -1) - (a[1].life_expectancy.at_birth.both ?? -1));
  const period = ca.life_expectancy?.period || prs[0]?.[1].life_expectancy.period || "";
  const rows = [["01", ca], ...prs].map(([u, r]) => {
    const le = r.life_expectancy, mo = r.mortality;
    return `<tr${u === "01" ? ' class="tot"' : ""}><td>${u === "01" ? "Canada" : esc(provName(states, u))}</td>
      <td class="n">${fin(le?.at_birth?.both) ? le.at_birth.both.toFixed(1) : dash}</td>
      <td class="n">${fin(le?.at_birth?.male) ? le.at_birth.male.toFixed(1) : dash} / ${fin(le?.at_birth?.female) ? le.at_birth.female.toFixed(1) : dash}</td>
      <td class="n">${fin(mo?.premature) ? mo.premature.toFixed(0) : dash}</td></tr>`;
  });
  return table(["", `Life exp. ${esc(period)}`, "Men / women", "Premature /100k"], rows, "Life expectancy at birth and premature mortality")
    + note(`${esc(living.vintages?.life_expectancy || "")}. Premature mortality = deaths under 75 per 100,000, age-standardized. Yukon's latest life expectancy is not published.`);
}

export function cihiTableHtml(cihi, states) {
  if (!cihi) return "";
  const prs = Object.entries(cihi.provinces || {}).filter(([u]) => u !== "01");
  const rows = [["01", cihi.provinces?.["01"]], ...prs].filter(([, p]) => p).map(([u, p]) => {
    const [py, pv] = lastOf(p.physicians_per100k?.total);
    const [ny, nv] = lastOf(p.nurses_direct_care_per10k?.["Registered nurses"]);
    const [hy, hv] = lastOf(p.wait_pct_benchmark?.["Hip Replacement"]);
    const [ky, kv2] = lastOf(p.wait_pct_benchmark?.["Knee Replacement"]);
    const fy = (cihi.forecast_years || []).at(-1);
    const sp = p.health_spending_per_capita?.total?.[fy];
    const yr = (y) => (y ? ` <small>${esc(y)}</small>` : "");
    return `<tr${u === "01" ? ' class="tot"' : ""}><td>${u === "01" ? "Canada" : esc(provName(states, u))}</td>
      <td class="n">${fin(pv) ? pv.toFixed(1) : dash}${yr(py)}</td><td class="n">${fin(nv) ? nv.toFixed(1) : dash}${yr(ny)}</td>
      <td class="n">${fin(hv) ? hv.toFixed(0) + "%" : dash} / ${fin(kv2) ? kv2.toFixed(0) + "%" : dash}${yr(hy || ky)}</td><td class="n">${cad0(sp)}</td></tr>`;
  });
  const fy = (cihi.forecast_years || []).at(-1) || "";
  return table(["", "Doctors /100k", "RNs /10k (direct care)", "Hip / knee in benchmark", `Spend /person ${esc(fy)}`], rows, "Health system (CIHI), values as published")
    + note(`Years marked “f” are CIHI forecasts. A dash: not published by CIHI (e.g. Ontario's 2025 physician count is delayed, so the latest published year is shown).`)
    + cihiCredit(cihi);
}
