// Municipalities: the 183 census subdivisions of municipalities.json (every CSD of 50,000+ people plus the 10 biggest
// of each province and territory) as small banners that appear as the map zooms in.
//
//   * Banners: drawn in screen space after the metro banners (an overlay at z 120), smaller and flatter than them.
//     A municipality shows once the zoom passes its population floor (big suburbs first), and only where its plate
//     clears every metro banner and every bigger municipality's plate (greedy, biggest first, with a few fallback
//     spots around its point), so the GTA stays readable. The municipality a metro is named after (the City of
//     Toronto CMA) is left to the metro banner until the map is zoomed in close. Each province's three biggest
//     municipalities show from a mid zoom whatever their size, so the territorial capitals (Iqaluit) appear.
//   * Click / search: a municipality opens in the City View (it is added to app.cityById, not to app.data.cities, so
//     metro lists, ranks and banners are unchanged); its header links to the parent CMA/CA.
//   * Map menu: a "Municipalities" toggle (hash layers=…).
import { popShort } from "../cityView/fmt.js";
import { cityStateIndex } from "../../world.js";
import { css } from "../../color.js";

const SANS = "-apple-system, system-ui, sans-serif";
const SERIF = '"Palatino Linotype", Palatino, "Book Antiqua", Georgia, serif';
const H = 15; // plate height (css px); metro plates are 18-22
const GAP = 3;
const CORE_RPX = 46; // a metro's namesake municipality appears from this hex radius (px) on
const MAX_PLATES = 60;

// Population floor by hex radius in px (metro banners use 2e6 … 0; municipalities start later).
function floor(Rpx) {
  return Rpx < 9 ? Infinity : Rpx < 14 ? 5e5 : Rpx < 20 ? 2e5 : Rpx < 30 ? 1e5 : Rpx < 45 ? 5e4 : Rpx < 70 ? 2e4 : 0;
}

const PROV = {
  NL: "Newfoundland and Labrador", PE: "Prince Edward Island", NS: "Nova Scotia", NB: "New Brunswick", QC: "Quebec",
  ON: "Ontario", MB: "Manitoba", SK: "Saskatchewan", AB: "Alberta", BC: "British Columbia", YT: "Yukon",
  NT: "Northwest Territories", NU: "Nunavut",
};

export async function install(app) {
  let list = [];
  let on = true;
  let hits = [];
  const widthCache = new Map();

  app.ui.addMapToggle({
    id: "munis", label: "Municipalities", icon: "pop", default: true,
    title: "Municipal banners (census subdivisions of 50,000+ and each province's 10 biggest) as you zoom in",
    get: () => on,
    set: (v) => { on = !!v; app.requestDraw(); },
  });

  function measure(ctx, m) {
    const k = m.id;
    if (widthCache.has(k)) return widthCache.get(k);
    ctx.font = `600 10.5px ${SERIF}`;
    const wn = ctx.measureText(m.name).width;
    ctx.font = `700 8.5px ${SANS}`;
    const wp = ctx.measureText(popShort(m.population)).width;
    const v = { wn, wp, w: Math.ceil(wn + wp + 22) };
    widthCache.set(k, v);
    return v;
  }

  const overlaps = (a, b) => a.x < b.x + b.w + GAP && b.x < a.x + a.w + GAP && a.y < b.y + b.h + GAP && b.y < a.y + a.h + GAP;

  function draw(ctx, cam) {
    hits = [];
    if (!on || !list.length) return;
    const R = app.w.grid.R;
    const Rpx = R * cam.scale;
    const minPop = floor(Rpx);
    const sel = app.state.selectedCity;
    if (minPop === Infinity && !sel?.muni) return;
    const taken = (app.bannerHits?.() || []).map((h) => ({ x: h.x, y: h.y, w: h.w, h: h.h }));
    const W = cam.w, Hh = cam.h;
    let n = 0;
    // Selected first, then by population (the list is sorted by population).
    const order = sel?.muni ? [sel, ...list.filter((m) => m !== sel)] : list;
    for (const m of order) {
      const forced = m === sel;
      if (!forced) {
        // A province's three biggest municipalities show from a mid zoom whatever their size (Iqaluit, Whitehorse).
        const small = m.population < minPop && !(m._provRank < 3 && Rpx >= 20);
        if (n >= MAX_PLATES || small) continue;
        if (m.core && Rpx < CORE_RPX) continue;
      }
      const [sx, sy] = cam.toScreen(m.x, m.y);
      if (sx < -80 || sy < -40 || sx > W + 80 || sy > Hh + 40) continue;
      const { wn, wp, w } = measure(ctx, m);
      // Candidate spots: above the point, below it, then to the right and the left.
      const spots = [
        { x: sx - w / 2, y: sy - H - 5, px: sx, py: sy, tail: "down" },
        { x: sx - w / 2, y: sy + 5, px: sx, py: sy, tail: "up" },
        { x: sx + 6, y: sy - H / 2, px: sx, py: sy, tail: "left" },
        { x: sx - w - 6, y: sy - H / 2, px: sx, py: sy, tail: "right" },
      ];
      let spot = null;
      for (const s of spots) {
        const box = { x: s.x, y: s.y, w, h: H };
        if (forced || !taken.some((t) => overlaps(box, t))) { spot = s; break; }
      }
      if (!spot) continue;
      const box = { x: Math.round(spot.x), y: Math.round(spot.y), w, h: H };
      taken.push(box);
      hits.push({ ...box, city: m });
      n++;
      paint(ctx, m, box, spot, wn, wp, forced);
    }
  }

  function paint(ctx, m, b, spot, wn, wp, selected) {
    const si = cityStateIndex(app.w, m);
    const col = app.w.stateColor[si] || [190, 170, 120];
    ctx.save();
    // the point
    ctx.fillStyle = "rgba(10,12,16,.85)";
    ctx.beginPath();
    ctx.arc(spot.px, spot.py, 3.2, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = css(col);
    ctx.beginPath();
    ctx.arc(spot.px, spot.py, 2, 0, Math.PI * 2);
    ctx.fill();
    // plate
    ctx.shadowColor = "rgba(0,0,0,.45)";
    ctx.shadowBlur = 3;
    ctx.fillStyle = selected ? "rgba(52,40,18,.95)" : "rgba(18,22,30,.88)";
    ctx.strokeStyle = selected ? "#f1d58c" : "rgba(201,164,92,.75)";
    ctx.lineWidth = selected ? 1.5 : 1;
    const r = 3;
    ctx.beginPath();
    ctx.roundRect(b.x + 0.5, b.y + 0.5, b.w - 1, b.h - 1, r);
    ctx.fill();
    ctx.shadowBlur = 0;
    ctx.stroke();
    // province stripe
    ctx.fillStyle = css(col);
    ctx.fillRect(b.x + 1.5, b.y + 2, 3, b.h - 4);
    ctx.textBaseline = "middle";
    ctx.fillStyle = "#f3e6c4";
    ctx.font = `600 10.5px ${SERIF}`;
    ctx.fillText(m.name, b.x + 8, b.y + b.h / 2 + 0.5);
    ctx.fillStyle = "rgba(220,210,190,.75)";
    ctx.font = `700 8.5px ${SANS}`;
    ctx.fillText(popShort(m.population), b.x + 8 + wn + 5, b.y + b.h / 2 + 0.5);
    // a short leader from the plate to the point when the plate sits beside it
    ctx.strokeStyle = "rgba(201,164,92,.6)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    if (spot.tail === "down") { ctx.moveTo(spot.px, b.y + b.h); ctx.lineTo(spot.px, spot.py - 3); }
    else if (spot.tail === "up") { ctx.moveTo(spot.px, b.y); ctx.lineTo(spot.px, spot.py + 3); }
    ctx.stroke();
    void wp;
    ctx.restore();
  }

  app.registerOverlay({ id: "municipalities", z: 120, space: "screen", draw });
  app.hitExtraCity = (mx, my) => {
    if (!on) return null;
    for (let k = hits.length - 1; k >= 0; k--) {
      const h = hits[k];
      if (mx >= h.x && mx <= h.x + h.w && my >= h.y && my <= h.y + h.h) return h.city;
    }
    return null;
  };

  function ingest(doc) {
    if (!doc?.municipalities || list.length) return;
    list = doc.municipalities.slice().sort((a, b) => b.population - a.population);
    const rank = new Map();
    for (const ids of Object.values(doc.top_by_province || {})) ids.forEach((id, k) => rank.set(id, k));
    for (const m of list) {
      m.muni = true;
      m._provRank = rank.get(m.id) ?? 99;
      m._citizensRows = doc.citizens_rows || null;
      if (!app.cityById.has(m.id)) app.cityById.set(m.id, m);
    }
    app.search?.add?.(list.map((m) => ({
      city: m,
      sub: `Municipality · ${PROV[m.state] || m.state}${m.cma_name ? ` · in ${m.cma_name} ${m.cma_kind || "CMA"}` : ""}`,
    })));
    app.requestDraw();
    // A link to a municipality (#city=<CSDUID>) that arrived before the data: apply it now.
    const want = app.hash.value?.("city") ?? new URLSearchParams(location.hash.slice(1)).get("city");
    if (want && /^\d{7}$/.test(want) && app.state.selectedCity?.id !== want) app.url?.applyCurrent?.(false);
    // An open province panel lists municipalities: re-open it so its rows link to them.
    if (app.state.selectedState != null && app.panels.element && !app.panels.element.hidden) {
      app.selectState(app.state.selectedState, { fly: false });
    }
    app.emit("municipalities", list);
  }
  app.on("data", (e) => { if (e?.name === "municipalities") ingest(e.data); });
  app.municipalities = { get list() { return list; }, hits: () => hits };
  const doc = await app.loadData("municipalities").catch(() => null);
  ingest(doc);
}
