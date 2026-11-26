// The map-art model: turns the optional map-layer files (infrastructure, military, wonders, trade) into what the layers
// draw, once per data arrival, and decides where each site stands inside its hex so sites never sit on a city tile
// or on each other.
//
//   createModel(w) → model; model.setData(name, data) (re-runs the placement); model.version (bumps on change)
//   model fields: net, ports, airports, installations, ranges (cell sets), parks (cell sets), wonders, routes, data
//   each site item: {kind, data, cell, x, y (km, where it is drawn), size(Rpx) → css px, minRpx, prio}
//   visibleSites(model, layerId, Rpx) → items drawn at this zoom (decluttered, cached per zoom bucket)
//   wonderMotif(wonder) → the sprite motif for a wonders.json row (WONDER_MOTIF_BY_ID, else a generic one by kind)
//
// Sites are drawn at their true projected point; a site inside a city tile stands on a ring around the tile on the
// side its true point lies from the city (see place()). item.cell stays the true hex and item.drawCell is the hex
// under the glyph. Tooltips always describe the true site.
import { prepareNetwork, prepareRoutes, portTier, airportTier } from "../../render/art/improvements.js";
import { prepareCellSet, fortKind, isAirfieldName } from "../../render/art/sites.js";

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

/**
 * What each wonder looks like, by wonders.json id: the motif names a sprite in render/art/sites.js WONDER_MOTIFS.
 * Picked by hand from what the site is (a canyon, a forest, a statue, …); ids not listed get a generic motif for
 * their kind (see sites.js drawWonder).
 */
export const WONDER_MOTIF_BY_ID = {
  // national parks and park units
  "nps-GRCA": "canyon", "nps-ZION": "canyon",
  "nps-ROMO": "peak", "nps-GLAC": "peak", "nps-GRTE": "peak", "nps-YOSE": "peak",
  "nps-GRSM": "forest", "nps-OLYM": "forest", "nps-ACAD": "forest", "nps-CUVA": "forest", "nps-INDU": "forest",
  "nps-JOTR": "desert",
  "nps-YELL": "geyser", "nps-HOSP": "geyser",
  "nps-JEFF": "arch", "nps-MALL": "obelisk",
  "nps-GOGA": "bridge", "nps-GATE": "coast", "nps-GUIS": "coast",
  "nps-LAKE": "dam",
  // landmarks
  "nps-STLI": "statue", "nhl-66000808": "mission", "nhl-84003872": "gantry", "nhl-66000899": "mound",
  "nhl-66000496": "adobe", "nhl-87002652": "ballpark", "nps-INDE": "brickhall", "nhl-66000826": "rotunda",
  "nps-MORU": "carved", "nhl-66000377": "quarter", "nps-WRBR": "flight", "nps-GOSP": "spike",
};
const UNI_MOTIFS = ["hall", "redhall", "spire"];

export function wonderMotif(x) {
  const m = WONDER_MOTIF_BY_ID[x?.id];
  if (m) return m;
  if (x?.kind === "university") return UNI_MOTIFS[hashStr(x.id) % 3];
  return null; // drawWonder falls back to a generic motif by kind and variant
}


// Zoom rules (hex radius in css px) and sizes (css px), per site kind. Exported for the gallery and the docs.
export const SITE_RULES = {
  port: {
    minRpx: (p) => (p.rank <= 12 ? 10 : p.rank <= 50 ? 22 : 40),
    size: (tier, Rpx) => clamp(Rpx * [1.0, 0.86, 0.72][tier], 13, [66, 58, 50][tier]),
  },
  airport: {
    minRpx: (tier) => [10, 15, 22, 36, 36][tier],
    size: (tier, Rpx) => clamp(Rpx * [1.0, 0.86, 0.72, 0.62, 0.62][tier], 12, [62, 54, 46, 40, 40][tier]),
  },
  fort: {
    minRpx: (f) => (f.tier === "major" ? 8 : f.tier === "base" ? 22 : 40),
    size: (tier, Rpx) => clamp(Rpx * (tier === "major" ? 1.0 : tier === "base" ? 0.8 : 0.62), 12, tier === "major" ? 66 : 52),
  },
  wonder: {
    minRpx: () => 2.4,
    size: (rank, Rpx) => clamp(Rpx * 1.3, rank <= 5 ? 15 : 13, 88),
  },
};

export function createModel(w) {
  const m = {
    w, version: 0, data: {},
    net: null, ports: [], airports: [], installations: [], ranges: [], parks: [], wonders: [], routes: [],
    rangeById: new Map(),
    _vis: new Map(),
  };
  m.setData = (name, data) => {
    m.data[name] = data || null;
    if (name === "infrastructure") {
      m.net = data ? prepareNetwork(w, data) : null;
      m.ports = (data?.ports || []).filter(okCell(w)).map((p) => ({
        kind: "port", data: p, cell: p.cell, tier: portTier(p), prio: 300 + (p.rank || 999),
        minRpx: SITE_RULES.port.minRpx(p), pref: waterAngle(w, p),
      }));
      m.airports = (data?.airports || []).filter(okCell(w)).map((a, k) => {
        const tier = airportTier(a);
        return { kind: "airport", data: a, cell: a.cell, tier, prio: 400 + tier * 1000 + k, minRpx: SITE_RULES.airport.minRpx(tier), pref: towards(w, a, 30) };
      });
    } else if (name === "military") {
      m.installations = (data?.installations || []).filter(okCell(w)).map((f, k) => ({
        kind: "fort", data: f, cell: f.cell, tier: f.tier, fort: fortKind(f.component), prio: 200 + k,
        minRpx: SITE_RULES.fort.minRpx(f), pref: 150, muted: f.status && f.status !== "act", coastal: nearWater(w, f.cell), airfield: isAirfieldName(f.name),
      }));
      m.ranges = (data?.ranges || []).filter((r) => Array.isArray(r.cells) && r.cells.length).map((r) => ({ range: r, ...prepareCellSet(w, r.cells) }));
      m.rangeById = new Map(m.ranges.map((r) => [r.range.id, r]));
    } else if (name === "wonders") {
      m.wonders = (data?.wonders || []).filter(okCell(w)).map((x, k) => ({
        kind: "wonder", data: x, cell: x.cell, wkind: x.kind, prio: (x.rank || 99) * 4 + k * 0.01, minRpx: SITE_RULES.wonder.minRpx(),
        pref: 90, variant: hashStr(x.id) % 3, motif: wonderMotif(x),
      }));
      m.parks = (data?.wonders || []).filter((x) => x.kind === "natural" && Array.isArray(x.cells) && x.cells.length > 1)
        .map((x) => ({ wonder: x, ...prepareCellSet(w, x.cells) }));
    } else if (name === "trade") {
      m.routes = data ? prepareRoutes(w, data) : [];
    }
    place(m);
    m._vis.clear();
    m.version++;
  };
  return m;
}

const okCell = (w) => (x) => x && Number.isInteger(x.cell) && x.cell >= 0 && x.cell < w.grid.size;

function hashStr(s) {
  let h = 2166136261;
  for (const ch of String(s)) h = Math.imul(h ^ ch.charCodeAt(0), 16777619);
  return h >>> 0;
}

// Preferred direction (deg, y down) toward the site's true position, or `def` when it sits at the centre.
function towards(w, it, def) {
  const { grid } = w;
  if (!Number.isFinite(it.x) || !Number.isFinite(it.y)) return def;
  const dx = it.x - grid.cx(it.cell), dy = it.y - grid.cy(it.cell);
  if (Math.hypot(dx, dy) < 0.2 * grid.R) return def;
  return (Math.atan2(dy, dx) * 180) / Math.PI;
}

// A port leans toward open water: its true point if it is off the centre, else the first water neighbour.
function waterAngle(w, p) {
  const a = towards(w, p, null);
  if (a != null) return a;
  for (let d = 0; d < 6; d++) {
    const j = w.grid.neighbour(p.cell, d);
    if (j >= 0 && w.water?.[j]) return d * 60;
  }
  return 90;
}

function nearWater(w, cell) {
  if (w.water?.[cell]) return true;
  for (let d = 0; d < 6; d++) {
    const j = w.grid.neighbour(cell, d);
    if (j >= 0 && w.water?.[j]) return true;
  }
  return false;
}

/**
 * Where each site is drawn (map km). Geography first:
 *  - a site whose true hex is not a city tile stands at its TRUE projected point (data.x/y);
 *  - a site in a city tile (the city sprite fills the hex centre) stands on a ring around the tile, on the side its
 *    true point lies from the city's true point (UWaterloo NW of Kitchener, UofT S of Toronto's point, YVR SW of
 *    Vancouver), so bearings to the city banner stay right;
 *  - sites closer than a glyph are pushed apart a little along the line between them (and off hex-centre resource
 *    icons), never by whole hexes. item.cell = true hex, item.drawCell = hex under the drawn point.
 */
const CITY_R = 0.64, CITY_MIN = 0.52, CITY_MAX = 0.86, SEP = 0.4, RES_SEP = 0.3;
function place(m) {
  const { grid } = m.w;
  const R = grid.R;
  const all = [...m.wonders, ...m.installations, ...m.ports, ...m.airports].sort((a, b) => a.prio - b.prio);
  const res = m.w.resources?.byCell;
  for (const it of all) {
    const c = it.cell, cx = grid.cx(c), cy = grid.cy(c);
    const tx = Number.isFinite(it.data.x) ? it.data.x : cx, ty = Number.isFinite(it.data.y) ? it.data.y : cy;
    it.tx = tx; it.ty = ty; it.cx = cx; it.cy = cy;
    const city = m.w.cityByCell.get(c);
    it.inCity = !!city;
    if (city) {
      const own = Number.isFinite(city.x) && grid.cellAt(city.x, city.y) === c;
      let vx = tx - (own ? city.x : cx), vy = ty - (own ? city.y : cy);
      if (Math.hypot(vx, vy) < 0.3) { vx = tx - cx; vy = ty - cy; }
      if (Math.hypot(vx, vy) < 0.3) { vx = 0; vy = 1; } // no direction: below the tile (banners stand above)
      const d = Math.hypot(vx, vy);
      it.x = cx + (vx / d) * CITY_R * R;
      it.y = cy + (vy / d) * CITY_R * R;
    } else {
      it.x = tx;
      it.y = ty;
    }
  }
  // de-overlap: small symmetric pushes, city-ring sites stay on their ring band
  const fixed = [];
  if (res) for (const it of all) if (!it.inCity && res.get(it.cell)?.length) fixed.push([it.cx, it.cy]);
  for (let iter = 0; iter < 24; iter++) {
    let moved = false;
    for (let i = 0; i < all.length; i++) {
      const p = all[i];
      for (let j = i + 1; j < all.length; j++) {
        const q = all[j];
        let dx = q.x - p.x, dy = q.y - p.y;
        if (Math.abs(dx) > SEP * R || Math.abs(dy) > SEP * R) continue;
        let d = Math.hypot(dx, dy);
        if (d >= SEP * R) continue;
        if (d < 1e-6) { const a = (j * 2.39996) % (2 * Math.PI); dx = Math.cos(a); dy = Math.sin(a); d = 1; }
        const push = (SEP * R - d) / 2;
        p.x -= (dx / d) * push; p.y -= (dy / d) * push;
        q.x += (dx / d) * push; q.y += (dy / d) * push;
        moved = true;
      }
      for (const [fx, fy] of fixed) {
        const dx = p.x - fx, dy = p.y - fy, d = Math.hypot(dx, dy);
        if (p.inCity || d >= RES_SEP * R) continue;
        const ux = d > 1e-6 ? dx / d : 0, uy = d > 1e-6 ? dy / d : 1;
        p.x = fx + ux * RES_SEP * R; p.y = fy + uy * RES_SEP * R;
        moved = true;
      }
      if (p.inCity) {
        const dx = p.x - p.cx, dy = p.y - p.cy, d = Math.hypot(dx, dy) || 1;
        const r = Math.max(CITY_MIN * R, Math.min(CITY_MAX * R, d));
        p.x = p.cx + (dx / d) * r; p.y = p.cy + (dy / d) * r;
      }
    }
    if (!moved) break;
  }
  const load = new Map();
  for (const it of all) {
    it.drawCell = grid.cellAt(it.x, it.y);
    if (it.drawCell < 0) it.drawCell = it.cell;
    it.nudged = false; // drawn at (or within a glyph of) its true point / true side of its city
    it.slot = -1;
    load.set(it.drawCell, (load.get(it.drawCell) || 0) + 1);
  }
  for (const it of all) {
    const n = load.get(it.drawCell);
    it.k = Math.min(it.inCity ? 0.72 : 1, n >= 3 ? 0.6 : n === 2 ? 0.74 : 1);
  }
}

/** Glyph size (css px) of a site at a zoom. */
export function siteSize(it, Rpx) {
  const k = Rpx >= 16 ? it.k ?? 1 : 1; // zoomed out only one site per hex shows anyway
  if (it.kind === "port") return k * SITE_RULES.port.size(it.tier, Rpx);
  if (it.kind === "airport") return k * SITE_RULES.airport.size(it.tier, Rpx);
  if (it.kind === "fort") return k * SITE_RULES.fort.size(it.tier, Rpx);
  return k * SITE_RULES.wonder.size(it.data.rank || 99, Rpx);
}

/**
 * The items of a layer drawn at this zoom: passing their zoom rule, then decluttered greedily by priority (a site is
 * skipped when it would cover more than ~40% of one already kept). Depends only on the zoom (not the viewport), so
 * hit tests agree with what was drawn; cached per 0.25 px bucket.
 */
export function visibleSites(m, layerId, items, Rpx) {
  const b = Math.round(Rpx * 4) / 4;
  const key = `${layerId}|${b}`;
  let out = m._vis.get(key);
  if (out) return out;
  const s = b / m.w.grid.R; // css px per km
  const cand = items.filter((it) => b >= it.minRpx).sort((p, q) => p.prio - q.prio);
  out = [];
  const kept = [];
  for (const it of cand) {
    const r = siteSize(it, b) / 2;
    const x = it.x * s, y = it.y * s;
    let ok = true;
    for (const [kx, ky, kr] of kept) {
      if ((kx - x) ** 2 + (ky - y) ** 2 < ((kr + r) * 0.62) ** 2) { ok = false; break; }
    }
    if (!ok) continue;
    kept.push([x, y, r]);
    out.push(it);
  }
  if (m._vis.size > 400) m._vis.clear();
  m._vis.set(key, out);
  return out;
}

/** The topmost item of `list` under (x, y) km at this zoom, or null. */
export function hitSites(list, x, y, Rpx, grid) {
  const s = Rpx / grid.R;
  for (let k = list.length - 1; k >= 0; k--) {
    const it = list[k];
    const r = (siteSize(it, Rpx) / 2) * 0.85 / s;
    if ((it.x - x) ** 2 + (it.y - y) ** 2 <= r * r) return it;
  }
  return null;
}
