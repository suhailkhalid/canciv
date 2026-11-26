// The trailer's storyboard: shots, camera moves and the words on screen. Every number shown comes from web/data at
// render time (see `facts` below); nothing here is hard-coded data.
//
// To re-render with the site's name, edit CONFIG and press Render again.
export const CONFIG = {
  title: "Canada",
  subtitle: "as a strategy game — built from real public data",
  url: "icy-water-0ee972b0f.5.azurestaticapps.net", // shown big on the end card ("" shows the cta line instead)
  cta: "Free in your browser · link below", // shown on the end card instead while url is empty ("" hides the line)
};

import {
  titleCard, endCard, caption, chip, lensLegend, cityPanel, caravans, routeGlow, pulseRing, vignette, darken,
  win, smooth, easeInOut, lerp, clamp01,
} from "./overlays.js";
import { badgeOf, cityDistricts } from "../../js/ext/cityView/districts.js";

export const FPS = 30;
// ?square=1 renders a 1080×1080 cut: same shots, re-framed by the camera (and overlays laid out for a square).
export const SQUARE = typeof location !== "undefined" && new URLSearchParams(location.search).has("square");
export const W = SQUARE ? 1080 : 1920, H = 1080;
const FADE = 0.45; // crossfade between shots, s

// --- number formatting ------------------------------------------------------------------------------------------
const money = (v) => {
  if (v >= 1e12) return `$${(v / 1e12).toFixed(2)} trillion`;
  if (v >= 1e9) return `$${(v / 1e9).toFixed(1)} billion`;
  return `$${(v / 1e6).toFixed(0)} million`;
};
const moneyShort = (v) => (v >= 1e12 ? `$${(v / 1e12).toFixed(2)}T` : v >= 1e9 ? `$${(v / 1e9).toFixed(0)}B` : `$${(v / 1e6).toFixed(0)}M`);
const people = (v) => (v >= 1e6 ? `${(v / 1e6).toFixed(1)} million` : `${Math.round(v / 1e3)}K`);
const peopleShort = (v) => (v >= 1e6 ? `${(v / 1e6).toFixed(2)}M` : `${Math.round(v / 1e3)}K`);
const int = (v) => Math.round(v).toLocaleString("en-CA");
function oneIn(share) {
  if (!(share > 0)) return "none";
  if (share >= 0.3) return `${Math.round(share * 10)} in 10`;
  return `1 in ${Math.round(1 / share)}`;
}
const stripParen = (s) => String(s || "").replace(/\s*\(.*?\)\s*/g, " ").replace(/\s+/g, " ").trim();
// Short on-screen names for a few sources (the full titles are in sources.json and the app's Almanac); the year,
// when the title has one, is read from the title.
const SHORT = { etopo: "NOAA ETOPO1", ca_landcover: "NRCan Land Cover of Canada", ca_census2021: "StatCan Census" };
function srcLabel(s) {
  if (!s) return "";
  if (!SHORT[s.id]) return stripParen(s.title);
  const y = /\b(19|20)\d\d\b/.exec(s.title) || /\b(19|20)\d\d\b/.exec(s.vintage || "");
  return SHORT[s.id] + (y ? ` ${y[0]}` : "");
}

// --- camera -----------------------------------------------------------------------------------------------------
/** Interpolate two camera keys: position linearly, zoom geometrically (so a zoom feels even). */
function camAt(a, b, k) {
  return { x: lerp(a.x, b.x, k), y: lerp(a.y, b.y, k), rpx: Math.exp(lerp(Math.log(a.rpx), Math.log(b.rpx), k)) };
}
/** A zoom between two keys that keeps the ground under the moving point steady (no swing): the position follows
 *  1/zoom, not time. */
function camZoom(a, b, k) {
  const rpx = Math.exp(lerp(Math.log(a.rpx), Math.log(b.rpx), k));
  const u = Math.abs(1 / b.rpx - 1 / a.rpx) < 1e-9 ? k : (1 / rpx - 1 / a.rpx) / (1 / b.rpx - 1 / a.rpx);
  return { x: lerp(a.x, b.x, u), y: lerp(a.y, b.y, u), rpx };
}
/** A flight between two far-apart keys: it rises (zooms out by up to 1 + h) mid-way, so the ground never streaks. */
function camFly(a, b, k, h = 4) {
  const c = camAt(a, b, k);
  return { ...c, rpx: c.rpx / (1 + h * Math.sin(Math.PI * k)) };
}
/** Slow-in, mostly constant speed, slow-out: for drifts that should never look parked. */
/** Quintic smootherstep: an even softer start and stop than smooth(). */
const smoother = (k) => { k = clamp01(k); return k * k * k * (k * (6 * k - 15) + 10); };
const glide = (k) => 0.35 * clamp01(k) + 0.65 * smooth(k);
/** Gentle start, peak speed early, then a long settle to rest (quartic ease-out of k^1.3). */
const easeOutQ = (k) => 1 - (1 - clamp01(k) ** 1.3) ** 4;

/** Everything the storyboard reads from the data, gathered once (so the words are checkable in one place). */
function gatherFacts(stage) {
  const { data, w } = stage;
  const g = w.grid;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (let i = 0; i < g.size; i++) {
    if (w.raw.owner[i] < 0) continue;
    const x = g.cx(i), y = g.cy(i);
    x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
  }
  const land = { x0, y0, x1, y1, cx: (x0 + x1) / 2, cy: (y0 + y1) / 2 };
  // whole-map zoom: the land fills the 1280×720 css frame with a little margin
  const css = { w: W / stage.dpr, h: H / stage.dpr };
  const homeRpx = Math.min((css.w * 0.94) / (x1 - x0 + 2 * g.R), (css.h * 0.9) / (y1 - y0 + 2 * g.R)) * g.R;
  const src = new Map(data.sources.map((s) => [s.id, s]));
  const city = (name) => data.cities.find((c) => c.name === name && c.metro);
  return { land, homeRpx, src, city, css };
}

/**
 * Build the shot list. Each shot: {id, t0, t1, render(sec) → [{view, alpha}] (map layers to blend, in order),
 * overlay(ctx, sec, frame)} where sec is the shot's local time and frame = {toScreen(x, y) → output px}.
 */
let camOfImpl = null;
const camOf = (id, t) => camOfImpl(id, t);
export function buildStoryboard(stage, cfg = CONFIG) {
  const { data } = stage;
  const F = gatherFacts(stage);
  const { land, homeRpx, src } = F;
  const shots = [];
  const shot = (s) => { shots.push(s); return s; };
  const WIDE = { banners: false, resources: false, labels: false }; // whole-map look: no banners or state names

  // Transitions (`trans` on the incoming shot): "dip" = through dark (only out of the title), "punch" = a quick
  // zoom-through cut between places far apart, "cut" = the camera carries on from the previous shot's last frame
  // (one continuous move across the shot boundary). Times are absolute seconds.
  const T_TERR = 3.1, T_TOR = 5.8, T_LENS = 10.2, T_IMP = 15.4, T_CITY = 19.9, T_TRADE = 24.6, T_END = 27.4, T_OUT = 30;
  // square cut: the same moves, re-framed for a 720-css-px-wide frame (pick the landscape or the square value)
  const sq = (land16x9, square) => (SQUARE ? square : land16x9);

  // 1. Title over the whole map, slow push-in. The map is already half lit on frame 0. --------------------------
  shot({
    id: "title", t0: 0, t1: T_TERR + 0.2,
    path: (t) => camAt({ x: land.cx, y: land.cy, rpx: homeRpx * 0.98 }, { x: land.cx + 40, y: land.cy - 10, rpx: homeRpx * 1.1 }, t / 3.3),
    render: (t) => [{ view: { ...camOf("title", t), ...WIDE } }],
    overlay(ctx, t) {
      darken(ctx, W, H, 0.42);
      vignette(ctx, W, H, 0.85);
      titleCard(ctx, W, H, cfg, win(t, -0.5, T_TERR + 0.15, 0.9, 0.4), clamp01((t + 0.4) / 1.6));
    },
  });

  // 2. Terrain: down the Rockies' Icefields Parkway, Jasper towards Banff (a slow drift and push). ------------------
  const etopo = src.get("etopo"), cover = src.get("ca_landcover");
  const TERR_T = T_TOR - T_TERR;
  shot({
    id: "terrain", t0: T_TERR, trans: "dip", t1: T_TOR,
    // (the drift runs on through the crossfade into the next shot: it never parks)
    path: (t) => camAt({ x: sq(930, 960), y: 3390, rpx: 30 }, { x: sq(1060, 1080), y: 3550, rpx: 37 }, t / (TERR_T + FADE)),
    render: (t) => [{ view: camOf("terrain", t) }],
    overlay(ctx, t) {
      caption(ctx, W, H, {
        kicker: "Terrain",
        title: "Every hex from real data",
        sub: "Elevation and land cover paint the map",
        source: [etopo, cover].filter(Boolean).map(srcLabel).join(" · "),
      }, win(t, 0.45, TERR_T + 0.05, 0.45, 0.3), clamp01((t - 0.45) / 0.6));
    },
  });

  // 3. Cities: south-west along the Québec City–Windsor corridor into Toronto (on the right third, landscape). -------
  const tor = F.city("Toronto");
  const muni = (name) => data.municipalities?.municipalities?.find((m) => m.name === name && m.muni);
  const miss = muni("Mississauga");
  const shrank = miss && miss.population_2016 > miss.population; // the insight only shows while the data says so
  const TOR_T = T_LENS - T_TOR;
  const torEnd = { x: tor.x - sq(60, 15), y: tor.y + 10, rpx: 62 };
  const DRIFT = -22; // km/s westward under the whole move, so the camera never parks before the pull-out
  const torCam = (t) => { const c = camAt({ x: sq(4190, 4140), y: 4150, rpx: 28 }, torEnd, glide(t / TOR_T)); /* arrives still moving */ return { ...c, x: c.x + DRIFT * (t - TOR_T) }; };
  const popYear = Object.keys(tor.pop_series || {}).sort().pop();
  shot({
    id: "cities", t0: T_TOR, t1: T_LENS, // crossfade in (no hard cut); both cameras are moving through it
    path: torCam,
    render: (t) => [{ view: camOf("cities", t) }],
    overlay(ctx, t, frame) {
      const a = win(t, 1.3, TOR_T - 0.05, 0.5, 0.4);
      const [sx, sy] = frame.toScreen(tor.x, tor.y);
      pulseRing(ctx, sx, sy, frame.cam.scale * stage.R * 1.5 * 2.2, a, t);
      caption(ctx, W, H, {
        kicker: "Cities",
        title: tor.name,
        sub: `${money(tor.gdp)} GDP · ${people(tor.population)} people`,
        source: `Metro GDP: StatCan, est. ${tor.gdp_year} · population: StatCan July 1 ${popYear} estimate`,
      }, a, clamp01((t - 1.3) / 0.6));
      if (shrank) {
        const b = win(t, 2.2, TOR_T - 0.05, 0.4, 0.4);
        chip(ctx, sq(80, 48) - (1 - smooth((t - 2.2) / 0.4)) * 40, sq(70, 48), {
          icon: "l-people",
          label: `Mississauga shrank: ${int(miss.population_2016)} → ${int(miss.population)}`,
          sub: "Census 2016 → Census 2021 population",
        }, b, { size: sq(0.9, 0.82) });
      }
    },
  });

  // 4. Lenses: pull out of Toronto to the whole map as the income lens washes in, then two more lenses while the
  // camera drifts west to east. ------------------------------------------------------------------------------------
  const LENSES = ["income", "immigrants", "bachelors"].map((id) => stage.lensById.get(id)).filter(Boolean);
  const nLens = data.lenses.lenses.length;
  const lensFmt = stage.formatLensTick;
  const legendOf = (l) => ({ name: l.name, unit: l.unit, icon: l.icon, ramp: l.ramp, lo: lensFmt(l, 0, 0), hi: lensFmt(l, 1, 4) });
  const LENS_T = T_IMP - T_LENS, ZO = 1.0, LD = (LENS_T - ZO) / LENSES.length, LK = 0.4;
  // (landscape: the south, where people live, a little low so the legend card has sky; square: a little wider)
  const lensA = { x: land.cx - sq(130, 200), y: land.cy + sq(90, 200), rpx: homeRpx * sq(1.04, 1.15) };
  const lensB = { x: land.cx + sq(130, 200), y: land.cy + sq(70, 180), rpx: homeRpx * sq(1.12, 1.24) };
  const lensV0 = { x: (lensB.x - lensA.x) / (LENS_T - ZO), y: (lensB.y - lensA.y) / (LENS_T - ZO) };
  const lensCam = (t) => {
    if (t >= ZO) return camAt(lensA, lensB, clamp01((t - ZO) / (LENS_T - ZO)));
    // zoom out of Toronto: Toronto's drift fades out while the lens drift fades in, so the speed never jumps
    const c = camZoom(torEnd, { ...lensA, x: lensA.x - lensV0.x * ZO, y: lensA.y - lensV0.y * ZO }, smooth(t / ZO));
    const a = smooth(t / ZO);
    return { ...c, x: c.x + DRIFT * t * (1 - a) + lensV0.x * t * a, y: c.y + lensV0.y * t * a };
  };
  const lensAt = (t) => {
    const u = Math.max(0, t - ZO);
    const i = Math.min(LENSES.length - 1, Math.floor(u / LD));
    const k = i < LENSES.length - 1 ? smooth((u - (i + 1) * LD + LK) / LK) : 0;
    return { i, k };
  };
  shot({
    id: "lenses", t0: T_LENS, trans: "cut", t1: T_IMP,
    cues: LENSES.map((l, i) => (i === 0 ? 0.1 : ZO + i * LD - LK / 2)),
    path: lensCam,
    render(t) {
      const cam = camOf("lenses", t);
      if (t < ZO) {
        return [
          { view: { ...cam } },
          { view: { ...cam, lens: LENSES[0].id, ...WIDE }, alpha: smooth((t - 0.1) / (ZO - 0.2)) },
        ];
      }
      const { i, k } = lensAt(t);
      const out = [{ view: { ...cam, lens: LENSES[i].id, ...WIDE } }];
      if (k > 0) out.push({ view: { ...cam, lens: LENSES[i + 1].id, ...WIDE }, alpha: k });
      return out;
    },
    overlay(ctx, t) {
      vignette(ctx, W, H, 0.5 * smooth(t / ZO));
      const { i, k } = lensAt(t);
      const whole = win(t, 0.55, LENS_T - 0.05, 0.4, 0.3);
      lensLegend(ctx, W, H, legendOf(LENSES[i]), whole, k > 0 ? legendOf(LENSES[i + 1]) : null, k);
      const cur = LENSES[k > 0.5 ? i + 1 : i];
      const s = src.get(cur.source);
      caption(ctx, W, H, {
        kicker: "Lenses",
        title: `${nLens} lenses`,
        sub: "Colour the map by income, immigrants, degrees, faith…",
        source: `${cur.name}: ${s ? srcLabel(s) : cur.source}`,
      }, whole, clamp01((t - 0.55) / 0.6));
    },
  });

  // 5. Tile improvements: dive from the whole map into Montréal, then the layers come in one by one. -------------
  const mtl = F.city("Montréal");
  const infra = data.infrastructure, mil = data.military, won = data.wonders;
  const IMP_T = T_CITY - T_IMP, ZI = 1.0;
  const STAGES = [
    { at: 1.05, on: { roads: true, rail: true }, chip: { icon: "t-road", label: "Highways & railways", sub: stripParen(infra.vintage.roads) } },
    { at: 1.75, on: { hubs: true }, chip: { icon: "d-harbor", label: `Canada: ${infra.ports.length} port authorities · ${infra.airports.length} airports`, sub: "Ranked by Transport Canada tonnage and StatCan passengers" } },
    { at: 2.45, on: { military: true }, chip: { icon: "m-army", label: `${int(mil.installations.length)} Canadian Armed Forces bases & wings`, sub: "DND CAF footprint" } },
    { at: 3.15, on: { wonders: true }, chip: { icon: "w-landmark", label: `${won.wonders.length} wonders nationwide`, sub: `National parks by visits, ${won.national.world_heritage_sites} World Heritage sites, U15 universities` } },
  ];
  const layersAt = (n) => Object.assign({}, ...STAGES.slice(0, n).map((s) => s.on));
  // landscape: Montréal right of centre (the chips sit top-left); square: centred, a touch low
  const mtlA = { x: mtl.x - sq(55, 10), y: mtl.y + sq(5, -25), rpx: sq(58, 52) };
  const mtlB = { x: mtl.x - sq(45, 0), y: mtl.y + sq(-5, -35), rpx: sq(68, 60) };
  const lensV = { x: (lensB.x - lensA.x) / (LENS_T - ZO), y: (lensB.y - lensA.y) / (LENS_T - ZO) };
  const impCam = (t) => {
    if (t >= ZI) return camAt(mtlA, mtlB, glide((t - ZI) / (IMP_T - ZI + 0.35)));
    const c = camZoom(lensB, mtlA, smooth(t / ZI)), d = t * (1 - smooth(t / ZI));
    return { ...c, x: c.x + lensV.x * d, y: c.y + lensV.y * d };
  };
  shot({
    id: "improvements", t0: T_IMP, trans: "cut", t1: T_CITY,
    cues: STAGES.map((s) => s.at + 0.1),
    path: impCam,
    render(t) {
      const cam = camOf("improvements", t);
      if (t < ZI) {
        return [
          { view: { ...cam } },
          { view: { ...cam, lens: LENSES[LENSES.length - 1].id, ...WIDE }, alpha: 1 - smooth((t - 0.15) / (ZI - 0.3)) },
        ];
      }
      let n = 0;
      while (n < STAGES.length && t >= STAGES[n].at + 0.45) n++;
      const out = [{ view: { ...cam, layers: layersAt(n) } }];
      if (n < STAGES.length && t > STAGES[n].at) out.push({ view: { ...cam, layers: layersAt(n + 1) }, alpha: smooth((t - STAGES[n].at) / 0.45) });
      return out;
    },
    overlay(ctx, t) {
      vignette(ctx, W, H, 0.5 * (1 - smooth(t / (ZI * 0.8))));
      let y = sq(70, 48);
      for (const s of STAGES) {
        const a = win(t, s.at, IMP_T - 0.1, 0.4, 0.3);
        if (a > 0) chip(ctx, sq(80, 40) - (1 - smooth((t - s.at) / 0.4)) * 40, y, s.chip, a, { size: sq(0.9, 0.74) });
        y += sq(86, 72);
      }
    },
  });

  // 6. A city screen: up the Ottawa River to the capital and open its City View. The city is picked by the data: the
  // big metro whose workforce specialist (share vs national) is strongest. ----------------------------------------
  const cz = data.citizens;
  const pick = data.cities
    .filter((c) => c.metro && c.population > 1e6 && cz.cities[c.id])
    .map((c) => ({ c, s: (cz.cities[c.id].specialists || []).find((x) => x.row === "workforce" && x.ratio > 1) }))
    .filter((p) => p.s)
    .sort((a, b) => b.s.ratio - a.s.ratio)[0];
  const sj = pick ? pick.c : F.city("Ottawa");
  const cv = stage.cityView(sj.id);
  const bb = cv.model.bbox;
  const cit = cz.cities[sj.id];
  const natW = cz.national.workforce;
  const groups = cz.groups.workforce;
  const figs = (fig) => groups.flatMap((g) => Array(fig[g.key] || 0).fill(g.key));
  const spec = (cit.specialists || []).find((s) => s.row === "workforce" && s.ratio > 1) || null;
  const specLabel = spec ? groups.find((g) => g.key === spec.key)?.label : null;
  const badge = badgeOf(data.districts, sj.id);
  const dists = cityDistricts(data.districts, data.military, sj.id).slice(0, 2);
  const lqLine = (d) => {
    if (d.lq == null) return d.subName || "";
    const lead = d.subName ? ` · led by ${d.subName.charAt(0).toLowerCase()}${d.subName.slice(1)}` : "";
    return `${d.lower_bound ? "≥" : ""}${d.lq.toFixed(1)}× the national share of jobs${lead}`;
  };
  const panel = {
    name: sj.name,
    full: sj.full,
    badge: badge && badge.district ? { label: badge.label, color: badge.color, icon: badge.icon } : null,
    stats: [[peopleShort(sj.population), "people"], [moneyShort(sj.gdp), `GDP ${sj.gdp_year} (est.)`], [`$${int(sj.median_income)}`, "median income"]],
    highlight: spec ? `Glowing: ${specLabel.toLowerCase()}` : "",
    rows: [
      { label: sj.name, figs: figs(cit.workforce.figures), hi: spec?.key, ratio: spec ? `${oneIn(spec.share)} workers` : "" },
      { label: "Canada", figs: figs(natW.figures), hi: spec?.key, ratio: spec ? `${oneIn(spec.national)} workers` : "" },
    ],
    districts: dists.map((d) => ({ icon: d.icon, name: d.name, line: lqLine(d) })),
    source: `StatCan Census 2021 · GDP StatCan (est.) · ${data.districts.vintage}`,
  };
  const CITY_T = T_TRADE - T_CITY, FLY = 1.7, CITY_IN = 0.6;
  // the panel: right 45% in landscape; in the square it is drawn at PS scale on the right, the map on the left
  const PS = sq(1, 0.62);
  const panelW = 820 * PS, panelM = 56 * PS;
  const mapW = (W - panelW - panelM) / stage.dpr;
  const fitRpx = Math.min((mapW * 0.8) / (bb.x1 - bb.x0), (F.css.h * 0.7) / (bb.y1 - bb.y0)) * stage.R;
  const cityCam = (rpx) => {
    const s = rpx / stage.R;
    const cx = (bb.x0 + bb.x1) / 2, cy = (bb.y0 + bb.y1) / 2;
    return { x: cx + (F.css.w / 2 - mapW / 2) / s, y: cy + 10 / s, rpx };
  };
  const cA = cityCam(fitRpx * 0.95), cB = cityCam(fitRpx * 1.07);
  const impV = { x: (impCam(IMP_T) .x - impCam(IMP_T - 0.05).x) / 0.05, y: (impCam(IMP_T).y - impCam(IMP_T - 0.05).y) / 0.05 };
  shot({
    id: "city", t0: T_CITY, trans: "cut", t1: T_TRADE,
    cues: [FLY - CITY_IN, 1.3],
    // the flight inherits the Montréal drift (velocity hand-over), then the push-in gathers speed into the crossfade
    path: (t) => {
      if (t >= FLY) return camAt(cA, cB, ((u) => 0.5 * u + 0.5 * u * u)(clamp01((t - FLY) / (CITY_T - FLY))));
      const c = camFly(impCam(IMP_T), cA, smoother(t / FLY), 1.2), d = t * (1 - smooth(t / FLY));
      return { ...c, x: c.x + impV.x * d, y: c.y + impV.y * d };
    },
    render(t) {
      const cam = camOf("city", t);
      const on = smooth((t - (FLY - CITY_IN)) / CITY_IN);
      const cityAnimMs = Math.max(0, t - (FLY - CITY_IN)) * 1000;
      if (on >= 1) return [{ view: { ...cam, city: sj.id, cityAnimMs } }];
      const out = [{ view: { ...cam, layers: layersAt(STAGES.length) } }];
      const noNames = smooth(t / 0.35);
      if (noNames < 1) out.push({ view: { ...cam, labels: false, layers: layersAt(STAGES.length) }, alpha: noNames });
      else out[0].view.labels = false;
      const plain = smooth((t - 0.1) / 0.6);
      if (plain > 0) out.push({ view: { ...cam, labels: false }, alpha: plain });
      if (on > 0) out.push({ view: { ...cam, city: sj.id, cityAnimMs }, alpha: on });
      return out;
    },
    overlay(ctx, t) {
      ctx.save();
      ctx.scale(PS, PS);
      cityPanel(ctx, W / PS, H / PS, panel, win(t, 1.3, CITY_T + 0.3, 0.5, 0.45), clamp01((t - 1.3) / 0.7), t - 0.8);
      ctx.restore();
    },
  });

  // 7. Trade routes: start on the #1 flow (Rest of Ontario ↔ Toronto), pull out to all of them. -------------------
  const trade = data.trade;
  const zone = new Map(trade.zones.map((z) => [z.id, z]));
  const top = trade.routes[0];
  const topRt = stage.model.routes.find((r) => r.route === top);
  const minKm = /at least (\d+)\s*km/.exec(trade.rule)?.[1];
  const TRADE_T = T_END - T_TRADE;
  const za = zone.get(top.a), zb = zone.get(top.b);
  const topMid = topRt ? { x: (topRt.pts[0] + topRt.pts[topRt.pts.length - 2]) / 2, y: (topRt.pts[1] + topRt.pts[topRt.pts.length - 1]) / 2 } : { x: tor.x, y: tor.y };
  const trA = { x: topMid.x - sq(40, 10), y: topMid.y + 25, rpx: sq(30, 26) };
  const endB = { x: land.cx + 10, y: land.cy + 5, rpx: homeRpx * 0.98 };
  const tradeCam = (t) => {
    const k = easeOutQ(t / (T_OUT - T_TRADE)), z = camZoom(trA, endB, k), l = camAt(trA, endB, k);
    return { x: (z.x + l.x) / 2, y: (z.y + l.y) / 2, rpx: z.rpx };
  };
  shot({
    id: "trade", t0: T_TRADE, t1: T_END, // crossfade in
    path: tradeCam,
    render(t) {
      const cam = camOf("trade", t);
      return [
        { view: { ...cam, resources: false } },
        { view: { ...cam, resources: false, layers: { trade: true } }, alpha: smooth((t - 0.1) / 0.4) },
        { view: { ...cam, ...WIDE, layers: { trade: true } }, alpha: smooth((t - 0.6) / 0.45) },
      ];
    },
    overlay(ctx, t, frame) {
      caravans(ctx, stage.model.routes, frame.toScreen, t, smooth((t - 0.4) / 0.5), 1.3);
      routeGlow(ctx, topRt, frame.toScreen, t, win(t, 0.25, TRADE_T, 0.4, 0.4), 7);
      caption(ctx, W, H, {
        kicker: "Trade routes",
        title: `${trade.routes.length} largest freight flows`,
        sub: `#1: ${za?.short} ↔ ${zb?.short}, ${money(top.value_mcad * 1e6)} a year`,
        source: `Between zones${minKm ? ` ${minKm} km+ apart` : ""} · StatCan Freight Analysis Framework ${trade.year}`,
      }, win(t, 0.45, TRADE_T - 0.05, 0.45, 0.3), clamp01((t - 0.45) / 0.6));
    },
  });

  // 8. End card: the camera keeps settling on the whole map as the trade arcs fade and the card comes up. ---------
  shot({
    id: "end", t0: T_END, trans: "cut", t1: T_OUT,
    path: (t) => tradeCam(TRADE_T + t),
    render(t) {
      const cam = camOf("end", t);
      return [
        { view: { ...cam, ...WIDE } },
        { view: { ...cam, ...WIDE, layers: { trade: true } }, alpha: 1 - 0.6 * smooth(t / 0.9) },
      ];
    },
    overlay(ctx, t, frame) {
      caravans(ctx, stage.model.routes, frame.toScreen, t + TRADE_T, 1 - 0.7 * smooth(t / 0.7), 1.3);
      darken(ctx, W, H, 0.55 * smooth(t / 0.5));
      vignette(ctx, W, H, 0.9 * smooth(t / 0.5));
      endCard(ctx, W, H, cfg, { facts: `${data.sources.length} public data sources · every number traceable`, fallback: cfg.cta },
        smooth((t - 0.1) / 0.5), clamp01((t - 0.15) / 0.6));
    },
  });

  // Camera smoothing: every shot's raw path is sampled per frame along its chain (shots joined by "cut" share one
  // continuous move) and low-passed with a Gaussian (σ = SIGMA s) in x, y and log(zoom). That makes the whole path C1
  // (and C2) continuous: no velocity jumps at hand-overs, and zoom moves at a constant rate in log space.
  const SIGMA = 0.22;
  const chains = [];
  shots.forEach((s) => (s.trans === "cut" && chains.length ? chains[chains.length - 1].push(s) : chains.push([s])));
  const rawAt = (chain, T) => {
    let s = chain[0];
    for (const c of chain) if (T >= c.t0) s = c;
    return s.path(T - s.t0);
  };
  const K = Math.ceil(3 * SIGMA * FPS), wts = [];
  for (let k = -K; k <= K; k++) wts.push(Math.exp(-0.5 * (k / (SIGMA * FPS)) ** 2));
  const wsum = wts.reduce((a, b) => a + b, 0);
  for (const chain of chains) {
    const raw = (T) => { const c = rawAt(chain, T); return [c.x, c.y, Math.log(c.rpx)]; };
    for (const s of chain) {
      const end = s.t1 + 1.0; // covers the outgoing crossfade
      const n = Math.ceil((end - s.t0) * FPS) + 1, tab = [];
      for (let i = 0; i < n; i++) {
        const T = s.t0 + i / FPS, acc = [0, 0, 0];
        for (let k = -K; k <= K; k++) { const v = raw(T + k / FPS); for (let j = 0; j < 3; j++) acc[j] += v[j] * wts[k + K]; }
        tab.push({ x: acc[0] / wsum, y: acc[1] / wsum, rpx: Math.exp(acc[2] / wsum) });
      }
      s.camTab = tab;
    }
  }
  camOfImpl = (id, t) => {
    const s = shots.find((x) => x.id === id);
    const f = Math.max(0, t * FPS), i = Math.min(s.camTab.length - 2, Math.floor(f)), u = Math.min(1, f - i);
    const a = s.camTab[i], b = s.camTab[i + 1];
    return { x: lerp(a.x, b.x, u), y: lerp(a.y, b.y, u), rpx: Math.exp(lerp(Math.log(a.rpx), Math.log(b.rpx), u)) };
  };

  const duration = T_OUT;
  return { shots, duration, fps: FPS, frames: Math.round(duration * FPS), fade: FADE, cfg, facts: F, panel, city: sj.id,
    // per-frame camera of the top shot, raw and smoothed (for the speed plot)
    camTrace: () => Array.from({ length: Math.round(duration * FPS) }, (_, i) => {
      const T = i / FPS; let s = shots[0]; for (const x of shots) if (T >= x.t0) s = x;
      const r = s.path(T - s.t0), c = camOf(s.id, T - s.t0);
      return { T, id: s.id, raw: [r.x, r.y, r.rpx], cam: [c.x, c.y, c.rpx] };
    }) };
}

/** Shots visible at absolute time T, each with its transition progress `alpha` (0..1 over the incoming shot's fade).
 * A shot stays on screen until the next one is fully in (whatever its own t1 says), and everything under a fully
 * opaque shot is dropped. Transitions (`trans` on the incoming shot): undefined = crossfade (FADE s); "dip" = through
 * dark (DIP s); "punch" = zoom-through cut (PUNCH s; main.js draws it); "cut" = none (the camera carries on). */
const DIP = 0.6, PUNCH = 0.4;
export const fadeOf = (sb, s) => s.fade ?? ({ dip: DIP, punch: PUNCH, cut: 0 }[s.trans] ?? sb.fade);
export function activeShots(sb, T) {
  const out = [];
  sb.shots.forEach((s, i) => {
    const next = sb.shots[i + 1];
    const end = next ? Math.max(s.t1, next.t0 + fadeOf(sb, next)) : s.t1;
    if (T < s.t0 || T >= end) return;
    const f = fadeOf(sb, s);
    const alpha = i === 0 || f <= 0 ? 1 : clamp01((T - s.t0) / f);
    out.push({ shot: s, alpha: s.trans ? alpha : smooth(alpha), sec: T - s.t0 });
  });
  let k = out.length - 1;
  while (k > 0 && out[k].alpha < 1) k--;
  return out.slice(k);
}
