// Great Lakes extension: lake tooltips on the Great Lakes' map hexes and the "Areas of Concern" map layer.
//
// Data: lakes.json (pipeline/build/lakes.py), loaded once after start-up. A missing file (null) leaves the tooltips
// as plain "Lake" and the layer empty. The Lakes & Bays advisor (advisors/views/lakes.js) reads the same file.
//   app.w.lakeTip(cell) → html lines for a Great Lakes hex (or null)   used by ui/tooltip.js
//   layer "aoc" (z 69) + map switch "Areas of Concern" (off by default)
import { esc } from "../../format.js";

export const AOC_STATUS = {
  listed: { label: "Listed (Area of Concern)", short: "Listed", color: "#d9534f" },
  in_recovery: { label: "Area in Recovery", short: "In recovery", color: "#e8a33a" },
  restored: { label: "Delisted (restored)", short: "Restored", color: "#4fae5a" },
};
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const monthLabel = (ym) => (ym ? `${MON[+ym.slice(5, 7) - 1]} ${ym.slice(0, 4)}` : "–");
const m2 = (v) => (v == null ? "–" : `${v.toFixed(2)} m`);
const signed = (v) => (v == null ? "–" : `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(2)} m`);
// Which AOCs sit on which level lake (connecting rivers are listed under the lake they drain into on the map tooltip).
const AOC_LAKE = { superior: ["Superior"], miHuron: ["Huron", "Michigan"], clair: [], erie: ["Erie"], ontario: ["Ontario"] };

export function lakeTipHtml(doc, lake) {
  const lt = lake.latest;
  const mon = MON[+lt.month.slice(5, 7) - 1];
  const lines = [
    `<b>${esc(lake.name)}</b> <span class="muted">· lake-wide level, ${esc(monthLabel(lt.month))} (provisional)</span>`,
    `Level <b>${m2(lt.level)}</b> <span class="muted">· ${signed(lt.vs_lt_mean_m)} vs ${mon} long-term mean ${m2(lt.lt_mean)}</span>`,
    `<span class="muted">${mon} records: ${m2(lt.month_record_low)} low – ${m2(lt.month_record_high)} high (IGLD 1985)</span>`,
  ];
  const ice = doc.ice;
  const y = ice.years.at(-1);
  const parts = (lake.ice_keys || []).map((k) => {
    const l = ice.lakes[k];
    const v = l?.pct.at(-1);
    return v == null ? null : `${lake.ice_keys.length > 1 ? esc(l.name.replace("Lake ", "")) + " " : ""}<b>${v.toFixed(1)}%</b> <span class="muted">(mean ${l.mean.toFixed(1)}%)</span>`;
  }).filter(Boolean);
  lines.push(parts.length ? `Max ice, winter ${y - 1}–${String(y).slice(2)}: ${parts.join(" · ")}` : `<span class="muted">No ice-cover series for this lake (GLERL covers the five main lakes)</span>`);
  const n = (doc.aoc?.items || []).filter((a) => (AOC_LAKE[lake.key] || []).includes(a.lake)).length;
  if (n) lines.push(`<span class="muted">${n} Canadian Area${n > 1 ? "s" : ""} of Concern on this lake</span>`);
  return lines;
}

export function aocTipHtml(a) {
  const st = AOC_STATUS[a.status_key];
  const buis = a.buis.map((b) => `<span style="color:${b.status === "Impaired" ? "#f0a29a" : b.status === "Restored" ? "#9fd8a0" : "#d8cfb8"}">${b.status === "Restored" ? "✓" : b.status === "Impaired" ? "✗" : "·"}</span> ${esc(b.use)}${b.status === "Restored" && b.year ? ` <span class="muted">${esc(String(b.year))}</span>` : b.status !== "Restored" && b.status !== "Impaired" ? ` <span class="muted">(${esc(b.status)})</span>` : ""}`);
  return [
    `<b>${esc(a.name)}</b> <span class="muted">· Great Lakes Area of Concern${a.binational ? " (binational)" : ""}</span>`,
    `<span style="color:${st.color}">●</span> ${esc(st.label)} · beneficial uses restored <b>${a.n_restored} of ${a.n_buis}</b>`,
    ...buis,
    `<span class="muted">Status as of 2025-03-31 (ECCC). Marker at a label point (${esc(a.anchor || "")}), not the AOC boundary.</span>`,
  ].join("<br>");
}

export function install(app) {
  let doc = null;
  const byCell = new Map();
  let ver = 0;
  const on = { aoc: false };
  app.w.lakeTip = (cell) => {
    const l = byCell.get(cell);
    return l ? lakeTipHtml(doc, l) : null;
  };

  const sizePx = (Rpx) => Math.max(7, Math.min(16, Rpx * 0.55));
  const layer = {
    id: "aoc", z: 69, minRpx: 0,
    visible: () => on.aoc && !!doc,
    sig: () => `a${ver}`,
    draw(ctx, vp, w, o) {
      const r = sizePx(o.Rpx) / 2 / vp.s;
      for (const a of doc.aoc.items) {
        if (a.x == null) continue;
        ctx.beginPath();
        ctx.arc(a.x, a.y, r, 0, Math.PI * 2);
        ctx.fillStyle = AOC_STATUS[a.status_key].color;
        ctx.fill();
        ctx.lineWidth = Math.max(1.2 / vp.s, r * 0.22);
        ctx.strokeStyle = "#1a1410";
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(a.x, a.y, r * 0.38, 0, Math.PI * 2);
        ctx.fillStyle = "#fff8e6";
        ctx.fill();
      }
    },
    hit(x, y, Rpx) {
      const r = (sizePx(Rpx) / 2 + 2) * (app.w.grid.R / Rpx);
      let best = null, bd = Infinity;
      for (const a of doc.aoc.items) {
        if (a.x == null) continue;
        const d = (a.x - x) ** 2 + (a.y - y) ** 2;
        if (d <= r * r && d < bd) { best = a; bd = d; }
      }
      return best;
    },
    tooltip: (a) => aocTipHtml(a),
  };
  app.registerStaticLayer(layer);
  app.ui.addMapToggle({
    id: "aoc", label: "Areas of Concern", icon: "r-hydro", default: false,
    title: "Great Lakes Areas of Concern (ECCC, status 2025): red listed, amber in recovery, green restored",
    get: () => on.aoc,
    set: (v) => { on.aoc = !!v; app.requestDraw(); },
  });
  app.loadData("lakes").then((d) => {
    if (!d) return;
    doc = d;
    for (const l of d.levels.lakes) for (const c of l.cells) byCell.set(c, l);
    ver++;
    app.requestDraw();
  }, (err) => console.warn("lakes.json failed to load", err));
  app.lakes = { get doc() { return doc; }, on };
}
