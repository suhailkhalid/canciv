// Hover tooltips for the map-art layers (HTML strings; every data value is escaped). Each says where the number comes
// from and the caveat that matters for it (CFAF values are model estimates; bases have no published headcount; the
// trade arc is a drawing aid; curated landmarks are an editorial pick).
import { esc, compact, int, pct } from "../../format.js";
import { FORT_KINDS, fortKind, WONDER_KINDS } from "../../render/art/sites.js";
import { MODE_STYLE } from "../../render/art/improvements.js";

const muted = (s) => `<span class="muted">${s}</span>`;
const num = (n, d = 1) => (n == null || !Number.isFinite(n) ? "–" : compact(n));
const sign = (x) => (x > 0 ? "+" : x < 0 ? "−" : "±");

function usd(n) {
  if (n == null || !Number.isFinite(n)) return "–";
  const a = Math.abs(n);
  if (a >= 1e12) return `$${(n / 1e12).toFixed(2)} trillion`;
  if (a >= 1e9) return `$${(n / 1e9).toFixed(a >= 1e10 ? 1 : 2)} billion`;
  if (a >= 1e6) return `$${(n / 1e6).toFixed(1)} million`;
  return `$${int(n)}`;
}

const HUB_NAME = { L: "Major airport", M: "Large airport", S: "Mid-size airport", N: "Small airport" };
const PORT_TYPE = { coastal: "Coastal port", great_lakes: "Great Lakes–St. Lawrence port", inland: "Inland port" };

export const tips = {
  port(p, m) {
    const yr = p.year ?? "";
    const t = p.tonnes ?? p.tons;
    const lines = [
      `<b>${esc(p.name)}</b> ${muted(`${esc(PORT_TYPE[p.type] || "Port")}, ${esc(p.state || "")}`)}`,
      `#${esc(p.rank)} by tonnage · <b>${num(t)}</b> tonnes (${esc(yr)}${p.mixed_years ? ", mixed-year table" : ""})`,
    ];
    if (p.foreign != null || p.domestic != null) lines.push(`International ${num(p.foreign)} · domestic ${num(p.domestic)} tonnes`);
    if (p.imports != null || p.exports != null) lines.push(`Imports ${num(p.imports)} · exports ${num(p.exports)} tonnes`);
    const yrs = [2022, 2023, 2024].filter((y) => p[`t${y}`] != null).map((y) => `${y}: ${p[`t${y}`]} Mt`);
    if (yrs.length > 1) lines.push(muted(yrs.join(" · ")));
    lines.push(muted(`Canada Port Authority, metric tonnes (Transport Canada table M17)${p.mixed_years ? ". Mixed years: the top 9 ports show 2024, the rest 2022" : ""}. Placed at the harbour (approximate).`));
    return lines.join("<br>");
  },
  airport(a) {
    const lines = [`<b>${esc(a.id)} · ${esc(a.name)}</b> ${muted(esc([a.city, a.state].filter(Boolean).join(", ")))}`];
    lines.push(a.hub ? esc(HUB_NAME[a.hub] || a.hub) : "Cargo airport");
    const pax = a.passengers;
    if (pax != null) {
      let ch = "";
      if (a.passengers_prev > 0) {
        const r = a.passengers / a.passengers_prev - 1;
        ch = ` (${sign(r)}${Math.abs(r * 100).toFixed(1)}% on ${a.year - 1})`;
      }
      lines.push(`<b>${num(pax)}</b> passengers enplaned + deplaned in ${esc(a.year)}${ch}`);
      const parts = [["domestic", a.domestic], ["transborder (US)", a.transborder], ["other international", a.other_international]].filter(([, v]) => v != null);
      if (parts.length) lines.push(parts.map(([k, v]) => `${k} ${num(v)}`).join(" · "));
    }
    if (a.cargo_tonnes != null) lines.push(`Cargo ${num(a.cargo_tonnes)} tonnes loaded + unloaded`);
    else if (a.cargo_lbs != null) lines.push(`Cargo ${num(a.cargo_lbs)} lb`);
    lines.push(muted("Statistics Canada tables 23-10-0253 / 23-10-0254 (passengers and cargo)."));
    return lines.join("<br>");
  },
  fort(f, m) {
    const comp = m.data.military?.components?.find((c) => c.id === f.component);
    const name = comp?.name || FORT_KINDS[fortKind(f.component)]?.name || "Defence site";
    const tier = { major: "Major installation", base: "Base", site: "Site" }[f.tier] || "";
    const status = { act: "", semi: " · semi-active", care: " · caretaker status" }[f.status] ?? "";
    const lines = [
      `<b>${esc(f.name)}</b> ${muted(esc(f.state || ""))}`,
      `${esc(name)}${f.joint ? " · joint base" : ""} · ${esc(tier)}${esc(status)}`,
    ];
    if (f.area_km2 != null) lines.push(`Boundary ${int(f.area_km2)} km²`);
    lines.push(muted("Location from DND's CAF footprint page and Wikidata. No per-base headcount or boundary is published."));
    return lines.join("<br>");
  },
  range(r, m) {
    const comp = m.data.military?.components?.find((c) => c.id === r.component);
    return [
      `<b>${esc(r.name)}</b> ${muted(esc(r.state || ""))}`,
      `Restricted ground · ${esc(comp?.name || "")} · ${int(r.area_km2)} km²`,
      muted("Restricted defence ground, drawn on the hexes it covers."),
    ].join("<br>");
  },
  wonder(x, m) {
    const k = WONDER_KINDS[x.kind]?.name || "Wonder";
    const rule = m.data.wonders?.rules?.find((r) => r.id === x.rule);
    const mt = x.metrics || {};
    const lines = [`<b>${esc(x.name)}</b> ${muted(esc([x.state].filter(Boolean).join("")))}`];
    if (x.kind === "university") {
      lines.push(`${esc(k)} · #${esc(x.rank)} by Tri-Agency funding`);
      if (mt.triagency_cad != null) {
        const fy = mt.fiscal_years || {};
        const y = (k) => (fy[k] ? ` ${esc(fy[k])}` : "");
        lines.push(`<b>${usd(mt.triagency_cad)}</b> CAD Tri-Agency awards (NSERC${y("nserc")} ${usd(mt.nserc_cad)}, SSHRC own programmes${y("sshrc")} ${usd(mt.sshrc_cad)}, CIHR${y("cihr")} ${usd(mt.cihr_cad)}${mt.tips_cad != null ? `, tri-agency programmes administered by SSHRC (CRC, CFREF, Research Support Fund…)${y("tips")} ${usd(mt.tips_cad)}` : ""})`);
        lines.push(`<span class="sub">Mixed fiscal years: each agency's latest open award file.</span>`);
      }
      else if (mt.rd_usd != null) lines.push(`R&amp;D ${usd(mt.rd_usd)} (FY${esc(mt.year)})`);
      if (mt.note) lines.push(muted(esc(mt.note)));
    } else if (mt.inscribed != null) {
      lines.push(`${esc(k)} · UNESCO World Heritage Site, inscribed ${esc(mt.inscribed)}`);
    } else {
      const yrs = Array.isArray(mt.avg_years) && mt.avg_years.length ? `avg. FY${esc(mt.avg_years[0])}–${esc(mt.avg_years.at(-1))}` : esc(mt.year ?? "");
      lines.push(`${esc(k)} · ${x.curated ? "hand-picked (curated, not ranked by data)" : `#${esc(x.rank)} by attendance${mt.unit_type ? ` among ${esc(mt.unit_type === "National Park" ? "national parks" : "Parks Canada sites")}` : ""}`}`);
      if (mt.visits != null) lines.push(`<b>${num(mt.visits)}</b> visitors a year (${yrs})`);
      if (mt.area_km2 != null) lines.push(`${int(mt.area_km2)} km²`);
    }
    const rt = x.rule_text || rule?.text;
    if (rt) lines.push(muted(esc(rt.length > 260 ? rt.slice(0, 257) + "…" : rt)));
    return lines.join("<br>");
  },
  route(rt, m) {
    const r = rt.route;
    const t = m.data.trade || {};
    const a = rt.a?.short || rt.a?.name || r.a, b = rt.b?.short || rt.b?.name || r.b;
    const modes = Object.entries(r.modes || {}).filter(([, v]) => v >= 0.05).sort((p, q) => q[1] - p[1])
      .map(([k, v]) => `${esc(MODE_STYLE[k]?.label || k)} ${Math.round(v * 100)}%`).join(" · ");
    const com = t.commodities?.[r.top_commodity];
    const lines = [
      `<b>${esc(a)} ⇄ ${esc(b)}</b> ${muted(`trade route #${esc(r.rank)}`)}`,
      `<b>${usd(r.value_mcad * 1e6)}</b> CAD of freight a year, ${num(r.tons_k * 1e3)} tonnes (CFAF ${esc(t.year ?? "")} estimate)`,
    ];
    if (modes) lines.push(modes);
    if (com) lines.push(`Top commodity: ${esc(com)}`);
    lines.push(muted("Both directions summed; air, rail and for-hire truck only. Drawn as an arc between each zone's anchor city: CFAF records where freight starts and ends, not its route."));
    return lines.join("<br>");
  },
};
