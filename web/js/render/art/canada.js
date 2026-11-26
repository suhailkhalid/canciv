// Canadian regions for the tile art: a per-cell physiographic / ecological region worked out from the world data
// (lon/lat from the projection, province, elevation, relief, land cover, coast), plus the region-specific pieces of
// art that terrain.js and water.js draw with it: textures, tints, trees, ground stamps, snow lines, water basins,
// sea ice and a few named-feature anchors (Niagara Escarpment, Bay of Fundy, Iceberg Alley, the Alberta badland
// rivers) defined as lat/lon polylines or points. Nothing is painted per hex by hand.
//
//   regionOf(w, i)       → REGION code (cached per world; worlds without a projection may ship raw.artRegion[])
//   waterBasin(w, i)     → BASIN code for a water cell (raw.artBasin[] in synthetic worlds)
//   snowLine(w, i)       → emax (m) above which a hex is snowy, or null without geography
//   lonlat(w, i)         → [lon, lat] or null
//   project(w, lon, lat) → [x, y] world km, or null
//   drawRegionTints / drawFeatures (terrain.js), CAN_TEXTURES, CAN_SPRITES, region tree painters.
//
// Season: eastern deciduous hexes default to a warm autumn palette (maple reds, birch gold). setSeason("summer")
// switches them back to greens (terrain.js keys its plan cache and textures on the season).
import { ART } from "./flags.js";
import { hash01 } from "../../hex.js";
import { COVER } from "../../terrain.js";
import { FOREIGN } from "../../world.js";
import { rng, wrapDraw } from "./sprites.js";
import { decidTree, conifTree, softShadow, poly, hexClip, blobPath, blotches, speckle, hexRunsPath } from "./terrain.js";

const TAU = Math.PI * 2, RAD = Math.PI / 180;

export const REGION = Object.freeze({
  NONE: 0, ROCKIES: 1, COAST: 2, INTERIOR: 3, OKANAGAN: 4, PRAIRIE: 5, BADLANDS: 6, SHIELD_S: 7, BOREAL_SH: 8,
  BOREAL: 9, HUDSON: 10, TAIGA: 11, TUNDRA: 12, ARCTIC: 13, MIXEDWOOD: 14, NIAGARA: 15, ATLANTIC: 16, PEI: 17,
  HIGHLANDS: 18, NORTH: 19,
});
export const REGION_NAMES = ["—", "Rockies", "Coast Mountains", "Interior BC", "Okanagan", "Prairies", "Badlands",
  "Southern Shield", "Boreal Shield", "Boreal Plains", "Hudson Bay Lowlands", "Taiga", "Tundra", "Arctic islands",
  "Mixedwood plains", "Niagara fruit belt", "Atlantic", "Prince Edward Island", "Cape Breton Highlands", "Northern Cordillera"];
export const BASIN = Object.freeze({ NONE: 0, GREAT_LAKES: 1, HUDSON: 2, ARCTIC: 3, PACIFIC: 4, ATLANTIC: 5, LABRADOR: 6 });

let season = (() => {
  const dflt = ART.autumnDefault ? "autumn" : "summer";
  try { return { summer: "summer", autumn: "autumn" }[globalThis.localStorage?.getItem("canciv.season")] || dflt; } catch { return dflt; }
})();
export const getSeason = () => season;
/** "autumn" (default) or "summer": eastern deciduous palette. terrain.js re-plans on the next render. */
export function setSeason(s) {
  season = s === "summer" ? "summer" : "autumn";
  try { globalThis.localStorage?.setItem("canciv.season", season); } catch { /* private mode */ }
}

// --- geography ---------------------------------------------------------------------------------------------------

const albersCache = new WeakMap();
function albers(w) {
  let a = albersCache.get(w);
  if (a === undefined) {
    const p = w.raw?.projection;
    if (!p) a = null;
    else {
      const q = { ...(w.raw.albers || {}) };
      const RE = q.sphere_km ?? 6371.0088, p1 = (q.lat1 ?? 50) * RAD, p2 = (q.lat2 ?? 70) * RAD, p0 = (q.lat0 ?? 40) * RAD;
      const n = (Math.sin(p1) + Math.sin(p2)) / 2, c = Math.cos(p1) ** 2 + 2 * n * Math.sin(p1);
      a = { RE, n, c, rho0: (RE * Math.sqrt(c - 2 * n * Math.sin(p0))) / n, lon0: q.lon0 ?? -96, p };
    }
    albersCache.set(w, a);
  }
  return a;
}

export function lonlat(w, i) {
  const a = albers(w);
  if (!a) return null;
  const X = w.grid.cx(i) + a.p.min_x - a.p.margin, Y = a.p.max_y + a.p.margin - w.grid.cy(i);
  const dy = a.rho0 - Y, rho = Math.hypot(X, dy);
  const s = (a.c - ((rho * a.n) / a.RE) ** 2) / (2 * a.n);
  return [a.lon0 + Math.atan2(X, dy) / a.n / RAD, Math.asin(Math.max(-1, Math.min(1, s))) / RAD];
}

export function project(w, lon, lat) {
  const a = albers(w);
  if (!a) return null;
  const rho = (a.RE * Math.sqrt(a.c - 2 * a.n * Math.sin(lat * RAD))) / a.n, th = a.n * (lon - a.lon0) * RAD;
  return [rho * Math.sin(th) - a.p.min_x + a.p.margin, a.p.max_y + a.p.margin - (a.rho0 - rho * Math.cos(th))];
}

/** Piecewise-linear y(x) through [[x, y], ...] (sorted by x), clamped at the ends. */
function interp(pts, x) {
  if (x <= pts[0][0]) return pts[0][1];
  for (let k = 1; k < pts.length; k++) {
    if (x <= pts[k][0]) {
      const [x0, y0] = pts[k - 1], [x1, y1] = pts[k];
      return y0 + ((y1 - y0) * (x - x0)) / (x1 - x0);
    }
  }
  return pts[pts.length - 1][1];
}

// Lines (approximate, generalised from atlas maps) that bound the regions.
const DIVIDE = [[49, -114.1], [50, -115.0], [51, -116.3], [52, -117.6], [53, -119.0], [54, -120.3], [55, -121.6], [56, -123], [58, -125]]; // lat → lon
const COAST_EDGE = [[48, -121.0], [49.3, -121.3], [51, -122.6], [52.5, -125], [54, -126.8], [56, -129.5], [58, -131.5], [60, -135]]; // lat → lon
const PRAIRIE_N = [[-120, 54], [-114, 54], [-110, 53.6], [-105, 53.2], [-101, 52], [-98, 50.8], [-95, 49.3]]; // lon → lat
const SHIELD_W = [[48, -95.2], [50, -96.3], [54, -101.5], [56, -104], [59, -110], [62, -115], [65, -120], [68, -123]]; // lat → lon
const SHIELD_S = [[-84, 46.4], [-81.5, 45.9], [-80.6, 45.0], [-79.5, 44.7], [-78.5, 44.6], [-77, 44.5], [-76.2, 44.35], [-75.8, 45.0],
  [-75.5, 45.6], [-74.5, 45.8], [-73, 46.1], [-71.2, 46.9], [-70, 47.4], [-68.5, 48.6], [-67, 49.2], [-65, 50.1], [-60, 50.3], [-57, 51.4]]; // lon → lat
const TREELINE = [[-141, 69], [-134, 68.6], [-125, 67.3], [-115, 64.5], [-105, 62], [-97, 60], [-94, 58.8], [-88, 56.8],
  [-80, 57], [-75, 57.6], [-70, 58.3], [-65, 58], [-60, 56.8], [-55, 55]]; // lon → lat
// Named features (lon, lat).
export const FEATURES = {
  niagaraEscarpment: [[-79.05, 43.15], [-79.5, 43.19], [-79.88, 43.26], [-79.95, 43.42], [-80.05, 43.65], [-80.15, 43.95],
    [-80.2, 44.25], [-80.32, 44.5], [-80.75, 44.62], [-81.1, 44.86], [-81.32, 45.06], [-81.62, 45.25]],
  badlandRivers: [
    [[-113.4, 52.0], [-112.95, 51.62], [-112.7, 51.46], [-112.3, 51.15], [-111.9, 50.92], [-111.5, 50.77], [-110.6, 50.85], [-110.0, 50.95]],
    [[-112.0, 49.15], [-111.5, 49.1], [-110.6, 49.05]],
  ],
  fundy: [-64.7, 45.3], // head of the Bay of Fundy (Minas Basin / Chignecto)
};

const PROV = (w, i) => {
  const o = w.raw.owner[i];
  return o >= 0 ? w.raw.states?.[o]?.abbr || "" : "";
};

function distToPolylineDeg(lon, lat, line) {
  const kx = Math.cos(lat * RAD);
  let best = Infinity;
  for (let k = 1; k < line.length; k++) {
    const ax = line[k - 1][0] * kx, ay = line[k - 1][1], bx = line[k][0] * kx, by = line[k][1];
    const px = lon * kx, py = lat, dx = bx - ax, dy = by - ay;
    const t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)));
    best = Math.min(best, Math.hypot(px - ax - dx * t, py - ay - dy * t));
  }
  return best * 111; // km
}

function classify(w, i, lon, lat) {
  const pv = PROV(w, i);
  if (!pv) return REGION.NONE;
  const cv = w.cover[i], rel = w.relief[i], elev = w.raw.elev[i];
  const tl = interp(TREELINE, lon);
  if ((pv === "NU" || pv === "NT") && (lat > 69.6 || (pv === "NU" && lon > -84 && lon < -61 && lat > 61.8))) return REGION.ARCTIC;
  if (pv === "BC" || pv === "AB" || pv === "YT") {
    if (pv !== "YT") {
      const div = interp(DIVIDE, lat);
      if (lat < 58.5 && rel >= 1 && lon > div - 1.3 && lon < div + 1.45) return REGION.ROCKIES;
    }
    if (pv === "BC" && lon < interp(COAST_EDGE, lat)) return REGION.COAST;
    if (pv === "YT" && lon < -137 && lat < 61.5) return REGION.COAST; // St. Elias icefields
    if (pv === "BC" && lat < 51.2 && lat > 49 && lon > -121.2 && lon < -118.6 && elev < 1500) return REGION.OKANAGAN; // + Thompson dry belt
    if (pv === "BC" && lon < interp(DIVIDE, lat) - 0.4 && lat < 57.5) return REGION.INTERIOR;
    if (pv === "YT" || (pv === "BC" && rel >= 2)) return lat > tl ? REGION.TUNDRA : REGION.NORTH;
  }
  if (pv === "AB" || pv === "SK" || pv === "MB" || (pv === "BC" && cv === COVER.CROP)) {
    const prairie = lat < interp(PRAIRIE_N, lon) || (cv === COVER.CROP && lat < 57);
    if (prairie && lon < interp(SHIELD_W, lat)) {
      if (lat < 52.2 && lon > -113.6 && lon < -109.8 && cv !== COVER.CROP) {
        for (const line of FEATURES.badlandRivers) if (distToPolylineDeg(lon, lat, line) < 32) return REGION.BADLANDS;
      }
      return REGION.PRAIRIE;
    }
  }
  if (pv === "PE") return REGION.PEI;
  if (pv === "NS") return lat > 46.35 && lon > -61.25 && (rel >= 1 || elev > 220) ? REGION.HIGHLANDS : REGION.ATLANTIC;
  if (pv === "NB") return REGION.ATLANTIC;
  if (pv === "NL" && lat < 51.8 && lon > -59.6) return REGION.ATLANTIC; // the island of Newfoundland
  if (pv === "QC" && lon > -67.8 && lat < 49.3 && lat < interp(SHIELD_S, lon) + 0.1) return REGION.ATLANTIC; // Gaspé
  if (pv === "ON" || pv === "QC") {
    if (lat < interp(SHIELD_S, lon)) {
      if (lat > 42.85 && lat < 43.35 && lon > -79.95 && lon < -78.95) return REGION.NIAGARA;
      return REGION.MIXEDWOOD;
    }
  }
  if ((pv === "ON" || pv === "MB" || pv === "QC") && elev < 200 && lat > 51.4 && lon > -95.5 && lon < -79 && lat < 58.2) return REGION.HUDSON;
  if (lat > tl) return REGION.TUNDRA;
  if (lat > tl - 3) return REGION.TAIGA;
  const shield = lon > interp(SHIELD_W, lat);
  if (shield) return (pv === "ON" && lat < 48.3) || (pv === "QC" && lat < 47.8) ? REGION.SHIELD_S : REGION.BOREAL_SH;
  return REGION.BOREAL;
}

// A typical lon/lat per region and basin, for synthetic worlds that tag cells with raw.artRegion / raw.artBasin.
const REGION_LL = [null, [-116, 51.4], [-125, 50.5], [-118, 50.5], [-119.5, 49.9], [-106, 51], [-112.6, 51.4], [-79.4, 45.2],
  [-85, 50], [-112, 56], [-85, 54], [-100, 60], [-95, 64], [-85, 76], [-77, 45], [-79.3, 43.1], [-65, 45.5], [-63.3, 46.3],
  [-60.7, 46.7], [-133, 62]];
const BASIN_LL = [null, [-82, 44], [-85, 59], [-95, 74], [-130, 50], [-62, 44], [-55, 58]];

const regionCache = new WeakMap();
function regionTable(w) {
  let t = regionCache.get(w);
  if (t) return t;
  const n = w.grid.size;
  t = { region: new Uint8Array(n), coast: new Uint8Array(n), basin: new Uint8Array(n), lat: new Float32Array(n), lon: new Float32Array(n) };
  const synth = w.raw.artRegion, synthB = w.raw.artBasin;
  for (let i = 0; i < n; i++) {
    const ll = lonlat(w, i);
    if (ll) { t.lon[i] = ll[0]; t.lat[i] = ll[1]; } else { t.lon[i] = NaN; t.lat[i] = NaN; }
    if (w.water[i]) {
      t.basin[i] = synthB ? synthB[i] || 0 : ll ? classifyBasin(w.water[i], ll[0], ll[1]) : 0;
      if (!ll && t.basin[i]) [t.lon[i], t.lat[i]] = BASIN_LL[t.basin[i]] || [NaN, NaN]; // synthetic (gallery)
      continue;
    }
    t.region[i] = !ART.regionTerrain ? 0 : synth ? synth[i] || 0 : ll ? classify(w, i, ll[0], ll[1]) : 0;
    if (!ll && t.region[i]) [t.lon[i], t.lat[i]] = REGION_LL[t.region[i]] || [NaN, NaN];
    let m = 0;
    for (let d = 0; d < 6; d++) {
      const j = w.grid.neighbour(i, d);
      if (j >= 0 && (w.water[j] === 1 || w.water[j] === 2)) m |= 1 << d;
    }
    t.coast[i] = m;
  }
  regionCache.set(w, t);
  return t;
}

export const regionOf = (w, i) => regionTable(w).region[i];
/** Bit d set when land cell i has a sea (not lake) neighbour in direction d. */
export const seaMask = (w, i) => regionTable(w).coast[i];
export const waterBasin = (w, i) => regionTable(w).basin[i];
export const latOf = (w, i) => regionTable(w).lat[i];
export const lonOf = (w, i) => regionTable(w).lon[i];

function classifyBasin(wt, lon, lat) {
  if (lat > 41.3 && lat < 49.1 && lon > -92.4 && lon < -75.9) return wt === 3 ? BASIN.GREAT_LAKES : BASIN.NONE;
  if (wt === 3) return BASIN.NONE;
  if (lon > -95.5 && lon < -64.5 && lat > 51 && lat < 64.6 && !(lon > -70 && lat < 58)) return BASIN.HUDSON;
  if (lat > 66 || (lat > 64.6 && lon < -60)) return BASIN.ARCTIC;
  if (lon < -122) return BASIN.PACIFIC;
  if (lat > 52.5 && lon > -64.5) return BASIN.LABRADOR;
  return BASIN.ATLANTIC;
}

/** Snow line (m, compared with the hex's highest sample): lower to the north and on the wet coast. */
export function snowLine(w, i) {
  const rg = regionOf(w, i), lat = latOf(w, i);
  if (!rg) return null;
  let s = 3050 - 95 * (lat - 45);
  if (rg === REGION.COAST) s -= 750;
  if (rg === REGION.ROCKIES) s -= 150;
  return Math.max(rg === REGION.ARCTIC ? 700 : 900, s);
}

// --- tree / stamp choices per region -----------------------------------------------------------------------------

const EAST_DECID = new Set([REGION.MIXEDWOOD, REGION.NIAGARA, REGION.SHIELD_S, REGION.ATLANTIC, REGION.HIGHLANDS, REGION.PEI]);
/** True for eastern hexes whose deciduous trees take the autumn palette. */
export const autumnal = (rg) => season === "autumn" && EAST_DECID.has(rg);

/**
 * Tree kinds for a cell: {clump(cover), conif, decid} names understood by the clump/tree painters (or null to
 * keep the default ones).
 */
export function treeKinds(w, i, cv, elev) {
  const rg = regionOf(w, i);
  const aut = autumnal(rg);
  switch (rg) {
    case REGION.COAST: return { clump: "rain", conif: "cedar", decid: "cedar" };
    case REGION.SHIELD_S: return { clump: cv === COVER.EVERGREEN ? "shield" : aut ? "autumn-shield" : "shield", conif: "jackpine", decid: aut ? "birch-a" : "birch" };
    case REGION.BOREAL_SH: return { clump: cv === COVER.DECIDUOUS ? "aspen" : "boreal", conif: "spruce", decid: "birch" };
    case REGION.BOREAL: case REGION.HUDSON: return { clump: cv === COVER.DECIDUOUS || cv === COVER.MIXED ? "aspen" : "boreal", conif: "spruce", decid: "aspen" };
    case REGION.TAIGA: case REGION.TUNDRA: case REGION.ARCTIC: return { clump: "taiga", conif: "spruce", decid: "spruce" };
    case REGION.PRAIRIE: case REGION.BADLANDS: return { clump: "aspen", conif: "spruce", decid: "aspen" };
    case REGION.MIXEDWOOD: case REGION.NIAGARA: case REGION.PEI:
      return { clump: cv === COVER.EVERGREEN ? null : aut ? (cv === COVER.MIXED ? "autumn-mixed" : "autumn") : null, conif: null, decid: aut ? "maple" : null };
    case REGION.ATLANTIC: case REGION.HIGHLANDS:
      return { clump: aut ? "acadian" : "acadian-s", conif: "spruce", decid: aut ? "maple" : null };
    case REGION.NORTH: return { clump: "boreal", conif: "spruce", decid: "aspen" };
    case REGION.ROCKIES: case REGION.INTERIOR: return { clump: elev > 2000 ? "conifsnow" : "conif", conif: null, decid: "aspen" };
    default: return null;
  }
}

/** Mountain style for a region (null = terrain.js's own choice). */
export function regionMtnStyle(w, i, snowy, heavy) {
  switch (regionOf(w, i)) {
    case REGION.ROCKIES: return heavy ? "rockies2" : snowy ? "rockies" : "rockies0";
    case REGION.COAST: return snowy ? "coastal" : "coastal0";
    case REGION.ARCTIC: return "arctic";
    case REGION.TUNDRA: case REGION.TAIGA: return snowy ? "arctic" : "tundra";
    case REGION.OKANAGAN: return "arid";
    case REGION.NORTH: case REGION.INTERIOR: return snowy ? "greensnow" : "green";
    default: return null;
  }
}

// --- textures (one world-anchored pattern tile each) -------------------------------------------------------------

/** Texture family for a land cell in a Canadian region, or null for terrain.js's own choice. */
export function regionTexture(w, i) {
  const rg = regionOf(w, i);
  if (!rg) return null;
  const cv = w.cover[i], rel = w.relief[i];
  if (cv === COVER.ICE) return null;
  const forest = cv === COVER.DECIDUOUS || cv === COVER.EVERGREEN || cv === COVER.MIXED;
  switch (rg) {
    case REGION.SHIELD_S: case REGION.BOREAL_SH:
      if (rel >= 2) return null;
      if (cv === COVER.WETLAND) return "muskeg";
      if (cv === COVER.BARREN || cv === COVER.NONE) return "granite";
      return forest ? (autumnal(rg) && cv !== COVER.EVERGREEN ? "shieldAutumn" : "shield") : null;
    case REGION.HUDSON: return "muskeg";
    case REGION.BOREAL: return cv === COVER.WETLAND ? "muskeg" : null;
    case REGION.TAIGA: return rel >= 2 ? null : cv === COVER.WETLAND ? "muskeg" : "taiga";
    case REGION.TUNDRA: return rel >= 2 ? null : "tundra";
    case REGION.ARCTIC: return rel >= 2 ? "polar" : "polar";
    case REGION.BADLANDS: return "badland";
    case REGION.OKANAGAN: return rel >= 2 ? null : "dryhill";
    case REGION.COAST: return forest ? "rainforest" : null;
    default:
      if (autumnal(rg) && (cv === COVER.DECIDUOUS || cv === COVER.MIXED) && rel < 2) return "autumn";
      return null;
  }
}

function dabs(g, S, r, n, r0, r1, colors) {
  for (let k = 0; k < n; k++) {
    const x = r() * S, y = r() * S, rr = r0 + r() * (r1 - r0), col = colors[k % colors.length];
    wrapDraw(S, (dx, dy) => {
      g.beginPath();
      g.arc(x + dx, y + dy, rr, 0, TAU);
      g.fillStyle = col;
      g.fill();
    });
  }
}

function pond(g, S, x, y, rx, ry, r, fill = "rgba(52,104,150,.85)") {
  wrapDraw(S, (dx, dy) => {
    blobPath(g, x + dx + 0.8, y + dy + 0.8, rx, ry, rng(Math.floor(x * 31 + y * 7)), 8, 0.5);
    g.fillStyle = "rgba(20,30,25,.35)";
    g.fill();
    blobPath(g, x + dx, y + dy, rx, ry, rng(Math.floor(x * 31 + y * 7)), 8, 0.5);
    g.fillStyle = fill;
    g.fill();
    g.strokeStyle = "rgba(200,230,240,.35)";
    g.lineWidth = 0.7;
    g.stroke();
  });
  void r;
}

export const CAN_TEXTURES = {
  shield(g, S) {
    const r = rng(701);
    blotches(g, S, r, 26, 8, 22, "rgba(200,230,120,.05)", "rgba(0,20,0,.08)");
    // granite whalebacks peeking through the canopy, then tiny lakes
    for (let k = 0; k < 16; k++) {
      const x = r() * S, y = r() * S, rx = 4 + r() * 7, ry = rx * (0.45 + r() * 0.2);
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        g.ellipse(x + dx, y + dy, rx, ry, -0.3, 0, TAU);
        g.fillStyle = "rgba(196,168,160,.42)";
        g.fill();
        g.beginPath();
        g.ellipse(x + dx - rx * 0.2, y + dy - ry * 0.25, rx * 0.6, ry * 0.5, -0.3, 0, TAU);
        g.fillStyle = "rgba(235,214,205,.3)";
        g.fill();
      });
    }
    for (let k = 0; k < 12; k++) pond(g, S, r() * S, r() * S, 3 + r() * 6, 2 + r() * 3, r);
    dabs(g, S, r, 150, 1.5, 3, ["rgba(8,30,18,.22)", "rgba(10,36,20,.18)", "rgba(150,190,110,.10)"]);
  },
  shieldAutumn(g, S) {
    CAN_TEXTURES.shield(g, S);
    const r = rng(709);
    dabs(g, S, r, 120, 2, 4, ["rgba(214,82,32,.30)", "rgba(232,150,40,.30)", "rgba(240,200,70,.26)", "rgba(180,40,30,.24)"]);
  },
  granite(g, S) {
    const r = rng(711);
    blotches(g, S, r, 30, 10, 26, "rgba(250,225,215,.10)", "rgba(80,60,60,.08)");
    speckle(g, S, r, 300, "rgba(70,55,55,.2)", "rgba(255,240,235,.2)");
    for (let k = 0; k < 14; k++) pond(g, S, r() * S, r() * S, 3 + r() * 7, 2 + r() * 4, r);
    dabs(g, S, r, 60, 1.2, 2.4, ["rgba(20,45,25,.35)"]);
  },
  muskeg(g, S) {
    const r = rng(721);
    blotches(g, S, r, 30, 8, 22, "rgba(190,170,110,.10)", "rgba(40,35,15,.10)");
    // string bog: curved peat ridges with pools between
    for (let k = 0; k < 26; k++) {
      const x = r() * S, y = r() * S, len = 10 + r() * 16;
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        g.moveTo(x + dx - len, y + dy);
        g.quadraticCurveTo(x + dx, y + dy - 4, x + dx + len, y + dy + 1);
        g.strokeStyle = "rgba(120,100,50,.28)";
        g.lineWidth = 1.6;
        g.stroke();
      });
    }
    for (let k = 0; k < 22; k++) pond(g, S, r() * S, r() * S, 1.5 + r() * 3.5, 1 + r() * 1.6, r, "rgba(60,90,100,.75)");
    // black spruce sticks
    for (let k = 0; k < 90; k++) {
      const x = r() * S, y = r() * S, h = 2.5 + r() * 2.5;
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        g.moveTo(x + dx, y + dy - h);
        g.lineTo(x + dx - 0.9, y + dy);
        g.lineTo(x + dx + 0.9, y + dy);
        g.closePath();
        g.fillStyle = "rgba(14,32,22,.5)";
        g.fill();
      });
    }
  },
  taiga(g, S) {
    const r = rng(731);
    blotches(g, S, r, 30, 8, 24, "rgba(230,230,190,.12)", "rgba(40,50,30,.07)");
    dabs(g, S, r, 120, 1.5, 3.5, ["rgba(225,230,200,.25)", "rgba(200,210,170,.2)"]); // lichen
    for (let k = 0; k < 6; k++) pond(g, S, r() * S, r() * S, 2 + r() * 4, 1.5 + r() * 2, r);
    for (let k = 0; k < 70; k++) {
      const x = r() * S, y = r() * S, h = 3 + r() * 3;
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        g.moveTo(x + dx, y + dy - h);
        g.lineTo(x + dx - 0.8, y + dy);
        g.lineTo(x + dx + 0.8, y + dy);
        g.closePath();
        g.fillStyle = "rgba(16,36,24,.55)";
        g.fill();
      });
    }
  },
  tundra(g, S) {
    const r = rng(741);
    blotches(g, S, r, 30, 8, 24, "rgba(235,220,170,.12)", "rgba(60,50,25,.08)");
    polygonNet(g, S, r, 11, "rgba(70,60,40,.22)", "rgba(240,235,210,.16)");
    for (let k = 0; k < 10; k++) pond(g, S, r() * S, r() * S, 1.5 + r() * 3, 1 + r() * 2, r, "rgba(70,120,150,.7)");
    speckle(g, S, r, 160, "rgba(60,50,30,.2)", "rgba(255,250,230,.18)");
  },
  polar(g, S) {
    const r = rng(751);
    blotches(g, S, r, 30, 8, 24, "rgba(255,255,255,.14)", "rgba(60,55,50,.08)");
    polygonNet(g, S, r, 13, "rgba(60,55,50,.25)", "rgba(255,255,255,.18)");
    blotches(g, S, r, 12, 6, 14, "rgba(250,252,255,.35)", "rgba(240,246,252,.25)"); // snow patches
    speckle(g, S, r, 220, "rgba(50,45,40,.22)", "rgba(255,255,255,.2)");
  },
  badland(g, S) {
    const r = rng(761);
    const bands = ["rgba(200,160,110,.22)", "rgba(150,140,130,.22)", "rgba(170,90,60,.2)", "rgba(230,210,170,.22)", "rgba(110,100,95,.2)"];
    for (let y = 0, k = 0; y < S; y += 3 + r() * 5, k++) {
      g.fillStyle = bands[k % bands.length];
      g.beginPath();
      g.moveTo(0, y);
      for (let x = 0; x <= S; x += 10) g.lineTo(x, y + Math.sin((x / S) * TAU * 2 + k) * 1.5);
      g.lineTo(S, y + 3);
      g.lineTo(0, y + 3);
      g.closePath();
      g.fill();
    }
    for (let k = 0; k < 40; k++) {
      let x = r() * S, y = r() * S;
      const pts = [[x, y]];
      for (let n = 0; n < 5; n++) pts.push([(x += (r() - 0.5) * 4), (y += 2 + r() * 3)]);
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        pts.forEach(([px, py], n) => (n ? g.lineTo(px + dx, py + dy) : g.moveTo(px + dx, py + dy)));
        g.strokeStyle = "rgba(70,45,30,.25)";
        g.lineWidth = 0.9;
        g.stroke();
      });
    }
  },
  dryhill(g, S) {
    const r = rng(771);
    blotches(g, S, r, 26, 10, 26, "rgba(240,215,150,.16)", "rgba(110,80,40,.08)");
    for (let k = 0; k < 200; k++) {
      const x = r() * S, y = r() * S, len = 2 + r() * 3;
      g.strokeStyle = k % 2 ? "rgba(230,200,130,.2)" : "rgba(120,95,50,.14)";
      g.lineWidth = 0.9;
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        g.moveTo(x + dx, y + dy);
        g.lineTo(x + dx + len * 0.6, y + dy - len);
        g.stroke();
      });
    }
    dabs(g, S, r, 45, 1.4, 2.6, ["rgba(40,60,30,.45)", "rgba(55,75,35,.4)"]); // ponderosa pines
  },
  rainforest(g, S) {
    const r = rng(781);
    blotches(g, S, r, 30, 8, 22, "rgba(150,200,170,.05)", "rgba(0,15,10,.12)");
    for (let k = 0; k < 170; k++) {
      const x = r() * S, y = r() * S, h = 4 + r() * 5;
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        g.moveTo(x + dx, y + dy - h);
        g.lineTo(x + dx - h * 0.28, y + dy);
        g.lineTo(x + dx + h * 0.28, y + dy);
        g.closePath();
        g.fillStyle = k % 3 ? "rgba(6,28,22,.3)" : "rgba(90,140,120,.14)";
        g.fill();
      });
    }
    blotches(g, S, r, 10, 18, 36, "rgba(220,235,240,.07)", "rgba(220,235,240,.05)"); // mist
  },
  autumn(g, S) {
    const r = rng(791);
    blotches(g, S, r, 26, 8, 22, "rgba(255,200,120,.06)", "rgba(40,10,0,.07)");
    for (let k = 0; k < 190; k++) {
      const x = r() * S, y = r() * S, rr = 2 + r() * 3.4;
      const col = ["rgba(200,70,36,.26)", "rgba(226,130,44,.26)", "rgba(236,190,70,.22)", "rgba(150,44,30,.22)", "rgba(30,60,26,.3)", "rgba(20,50,24,.3)"][k % 6];
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        g.arc(x + dx, y + dy, rr, 0, TAU);
        g.fillStyle = col;
        g.fill();
        g.beginPath();
        g.arc(x + dx - rr * 0.3, y + dy - rr * 0.35, rr * 0.5, 0, TAU);
        g.fillStyle = "rgba(255,225,150,.12)";
        g.fill();
      });
    }
  },
};

/** Frost-polygon net: a jittered grid of cells with dark troughs and pale rims. */
function polygonNet(g, S, r, step, dark, light) {
  const n = Math.round(S / step), st = S / n;
  const P = [];
  for (let y = 0; y <= n; y++) for (let x = 0; x <= n; x++) {
    const ex = x === n ? P[y * (n + 1)] : null, ey = y === n ? P[x] : null;
    P.push(ex ? [ex[0] + S, ex[1]] : ey ? [ey[0], ey[1] + S] : [(x + (y % 2) * 0.5 + (r() - 0.5) * 0.5) * st, (y + (r() - 0.5) * 0.5) * st]);
  }
  for (const [col, off] of [[light, 0.7], [dark, 0]]) {
    g.beginPath();
    for (let y = 0; y <= n; y++) for (let x = 0; x <= n; x++) {
      const p = P[y * (n + 1) + x];
      if (x < n) { const q = P[y * (n + 1) + x + 1]; g.moveTo(p[0] + off, p[1] + off); g.lineTo(q[0] + off, q[1] + off); }
      if (y < n) { const q = P[(y + 1) * (n + 1) + x]; g.moveTo(p[0] + off, p[1] + off); g.lineTo(q[0] + off, q[1] + off); }
    }
    g.strokeStyle = col;
    g.lineWidth = 0.9;
    g.stroke();
  }
}

// --- tints (one translucent fill per colour over the region's hexes) --------------------------------------------

function tintFor(w, i, isField) {
  const rg = regionOf(w, i);
  if (!rg) return null;
  const cv = w.cover[i];
  switch (rg) {
    case REGION.PRAIRIE: return isField ? "rgba(255,214,120,.10)" : "rgba(236,196,104,.20)";
    case REGION.BADLANDS: return "rgba(220,170,110,.22)";
    case REGION.PEI: return isField ? null : "rgba(176,62,34,.26)";
    case REGION.OKANAGAN: return "rgba(214,178,112,.22)";
    case REGION.COAST: return cv === COVER.EVERGREEN || cv === COVER.MIXED ? "rgba(8,46,40,.26)" : null;
    case REGION.HUDSON: return "rgba(110,98,56,.22)";
    case REGION.TAIGA: return "rgba(200,200,160,.12)";
    case REGION.TUNDRA: return cv === COVER.ICE ? null : "rgba(176,160,104,.22)";
    case REGION.ARCTIC: return cv === COVER.ICE ? null : cv === COVER.GRASS || cv === COVER.PASTURE || cv === COVER.SCRUB ? "rgba(184,176,150,.5)" : "rgba(196,200,204,.28)";
    case REGION.ROCKIES: return w.relief[i] >= 2 ? "rgba(170,175,185,.16)" : null;
    case REGION.SHIELD_S: case REGION.BOREAL_SH: case REGION.BOREAL:
      if (rg !== REGION.BOREAL && cv === COVER.BARREN) return "rgba(190,150,145,.22)";
      if (autumnal(rg) && cv === COVER.DECIDUOUS) return "rgba(200,96,40,.14)";
      if (autumnal(rg) && cv === COVER.MIXED) return "rgba(196,104,44,.08)";
      return cv === COVER.EVERGREEN ? "rgba(4,24,16,.16)" : null;
    default:
      if (autumnal(rg) && cv === COVER.DECIDUOUS) return "rgba(200,96,40,.16)";
      if (autumnal(rg) && cv === COVER.MIXED) return "rgba(196,104,44,.09)";
      return null;
  }
}

export function drawRegionTints(ctx, cells, w, isFieldCell) {
  const groups = new Map();
  for (const i of cells) {
    if (w.water[i] || w.raw.owner[i] === FOREIGN) continue;
    const t = tintFor(w, i, isFieldCell(i));
    if (!t) continue;
    let l = groups.get(t);
    if (!l) groups.set(t, (l = []));
    l.push(i);
  }
  for (const [col, list] of groups) {
    ctx.fillStyle = col;
    ctx.fill(hexRunsPath(w.grid, list));
  }
}

/** Field patchwork palette for a cell: "prairie", "pei" or "" (terrain.js default). */
export function fieldPalette(w, i) {
  const rg = regionOf(w, i);
  return rg === REGION.PRAIRIE || rg === REGION.BADLANDS ? "prairie" : rg === REGION.PEI ? "pei" : "";
}

// --- named features ----------------------------------------------------------------------------------------------

const featureCache = new WeakMap();
/** The Niagara Escarpment: a limestone cliff line along its polyline (lod ≥ mid), drawn by water.js drawRivers
 *  (above the tile improvements, under the rivers). World transform. */
export function drawFeatures(ctx, w, { s, lod }) {
  if (lod === "far") return;
  let f = featureCache.get(w);
  if (f === undefined) {
    const pts = FEATURES.niagaraEscarpment.map(([lo, la]) => project(w, lo, la));
    f = pts[0] ? { esc: pts } : null;
    featureCache.set(w, f);
  }
  if (!f) return;
  const R = w.grid.R, P = f.esc, px = 1 / s;
  const path = (dx, dy) => {
    const p = new Path2D();
    // Chaikin-ish smoothing through midpoints.
    p.moveTo(P[0][0] + dx, P[0][1] + dy);
    for (let k = 1; k < P.length - 1; k++) p.quadraticCurveTo(P[k][0] + dx, P[k][1] + dy, (P[k][0] + P[k + 1][0]) / 2 + dx, (P[k][1] + P[k + 1][1]) / 2 + dy);
    p.lineTo(P[P.length - 1][0] + dx, P[P.length - 1][1] + dy);
    return p;
  };
  ctx.save();
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  const wd = Math.max(R * 0.12, px * 4);
  // A pale limestone cliff band (not a dark line, so it never reads as a railway): soft shadow on the downhill
  // (east) side, the sunlit face, short scree teeth below it, and a crest of round tree crowns on top.
  ctx.strokeStyle = "rgba(60,44,24,.28)";
  ctx.lineWidth = wd * 3.2;
  ctx.stroke(path(wd * 0.9, wd * 0.9));
  ctx.strokeStyle = "#a8946c";
  ctx.lineWidth = wd * 2;
  ctx.stroke(path(0, 0));
  ctx.strokeStyle = "#d9c9a0";
  ctx.lineWidth = wd * 1.1;
  ctx.stroke(path(-wd * 0.3, -wd * 0.3));
  ctx.setLineDash([wd * 0.16, wd * 0.34]);
  ctx.strokeStyle = "rgba(96,74,46,.75)";
  ctx.lineWidth = wd * 0.7;
  ctx.stroke(path(wd * 0.75, wd * 0.75));
  ctx.setLineDash([]);
  if (lod !== "mid") {
    ctx.setLineDash([0.001, wd * 0.75]);
    ctx.lineCap = "round";
    ctx.strokeStyle = "#2f5a2a";
    ctx.lineWidth = wd * 0.75;
    ctx.stroke(path(-wd * 0.85, -wd * 0.85));
    ctx.strokeStyle = "#5f8f42";
    ctx.lineWidth = wd * 0.4;
    ctx.stroke(path(-wd * 0.95, -wd * 0.98));
    ctx.setLineDash([]);
  }
  ctx.restore();
}

// --- trees -------------------------------------------------------------------------------------------------------

const SPRUCE = [
  { deep: "#07160f", dark: "#0e2419", mid: "#1a3a29", light: "#2f5a40", hi: "#5a8466" },
  { deep: "#081a14", dark: "#112a20", mid: "#1d4232", light: "#356349", hi: "#628c70" },
];
const CEDAR = [
  { deep: "#051612", dark: "#0b261e", mid: "#164234", light: "#2a6150", hi: "#5d927c" },
  { deep: "#071a12", dark: "#0f2d1d", mid: "#1d4a2f", light: "#356b45", hi: "#6a9a6e" },
];
const AUTUMN = [
  { deep: "#3a100a", dark: "#6a1e14", mid: "#a8341e", light: "#d0562e", hi: "#eea078" }, // red maple
  { deep: "#45220c", dark: "#783c14", mid: "#bc6422", light: "#e08c34", hi: "#f6c47e" }, // sugar maple orange
  { deep: "#4a3608", dark: "#7c5c12", mid: "#c49a22", light: "#e9c440", hi: "#fbe58a" }, // birch / aspen gold
  { deep: "#3c1208", dark: "#6c2410", mid: "#a8401c", light: "#d0642c", hi: "#f0a868" }, // oak russet
  { deep: "#203a17", dark: "#2f5220", mid: "#4f7d2e", light: "#80ab49", hi: "#bcd77d" }, // a few still green
];
const ASPEN = [
  { deep: "#2c3410", dark: "#46521a", mid: "#7c8a2c", light: "#b4b84a", hi: "#e2de8a" },
  { deep: "#24361a", dark: "#3a5626", mid: "#628a3a", light: "#93b658", hi: "#c6dc8e" },
];
const BIRCH_S = { deep: "#2a3a14", dark: "#41591e", mid: "#6b8f34", light: "#9cbc56", hi: "#d0e28c" };

/** Black/white spruce: a narrow spire of short drooping tiers and a club top. */
export function spruceTree(g, x, y, h, pal, px, shadow = true, snow = false) {
  if (shadow) softShadow(g, x + h * 0.2, y, h * 0.2, h * 0.07, 0.32);
  g.fillStyle = "#2e2216";
  g.fillRect(x - h * 0.015, y - h * 0.1, h * 0.03, h * 0.1);
  const n = 6, wd = h * 0.13;
  const pts = [[x, y - h]];
  for (let k = 0; k <= n; k++) {
    const t = k / n, yy = y - h * (0.92 - t * 0.84), ww = wd * (0.25 + t * 0.75);
    pts.push([x + ww, yy + h * 0.03]);
    if (k < n) pts.push([x + ww * 0.35, yy + h * 0.06]);
  }
  const L = pts.slice(1).map(([px2, py2]) => [2 * x - px2, py2]).reverse();
  const outline = [...pts, ...L];
  poly(g, outline);
  g.strokeStyle = pal.deep;
  g.lineWidth = px * 1.4;
  g.stroke();
  const gr = g.createLinearGradient(x - wd, 0, x + wd, 0);
  gr.addColorStop(0, pal.light);
  gr.addColorStop(0.45, pal.mid);
  gr.addColorStop(0.55, pal.dark);
  gr.addColorStop(1, pal.deep);
  g.fillStyle = gr;
  g.fill();
  g.fillStyle = pal.dark;
  g.beginPath();
  g.arc(x, y - h * 0.93, h * 0.035, 0, TAU); // club top
  g.fill();
  if (snow) {
    g.fillStyle = "rgba(245,249,253,.9)";
    for (let k = 1; k < n; k += 2) {
      const t = k / n, yy = y - h * (0.92 - t * 0.84), ww = wd * (0.25 + t * 0.75);
      g.fillRect(x - ww * 0.8, yy, ww * 0.9, h * 0.025);
    }
  }
}

/** Western red cedar / Douglas fir: tall, broad-based, drooping fronds, blue-green and dark. */
export function cedarTree(g, x, y, h, pal, px, shadow = true) {
  if (shadow) softShadow(g, x + h * 0.24, y, h * 0.3, h * 0.08, 0.38);
  g.fillStyle = "#4a2a18";
  g.fillRect(x - h * 0.03, y - h * 0.14, h * 0.06, h * 0.14);
  const wd = h * 0.24;
  const shape = () => {
    g.beginPath();
    g.moveTo(x, y - h);
    g.quadraticCurveTo(x - wd * 0.25, y - h * 0.62, x - wd, y - h * 0.1);
    g.quadraticCurveTo(x - wd * 0.4, y - h * 0.04, x, y - h * 0.08);
    g.quadraticCurveTo(x + wd * 0.4, y - h * 0.04, x + wd, y - h * 0.1);
    g.quadraticCurveTo(x + wd * 0.25, y - h * 0.62, x, y - h);
    g.closePath();
  };
  shape();
  g.strokeStyle = pal.deep;
  g.lineWidth = px * 1.5;
  g.stroke();
  const gr = g.createLinearGradient(x - wd, 0, x + wd, 0);
  gr.addColorStop(0, pal.light);
  gr.addColorStop(0.42, pal.mid);
  gr.addColorStop(0.58, pal.dark);
  gr.addColorStop(1, pal.deep);
  g.fillStyle = gr;
  g.fill();
  if (h / px > 14) {
    // drooping frond lines
    g.save();
    shape();
    g.clip();
    g.strokeStyle = pal.deep;
    g.globalAlpha = 0.5;
    g.lineWidth = px;
    for (let k = 1; k < 7; k++) {
      const yy = y - h * (0.88 - k * 0.12), ww = wd * (0.15 + k * 0.13);
      g.beginPath();
      g.moveTo(x - ww, yy + h * 0.04);
      g.quadraticCurveTo(x, yy - h * 0.03, x + ww, yy + h * 0.04);
      g.stroke();
    }
    g.restore();
  }
}

/** Jack pine: a bare, slightly leaning trunk with two or three flat, windswept crown blobs. */
export function jackPine(g, x, y, h, pal, px, r, shadow = true) {
  if (shadow) softShadow(g, x + h * 0.22, y, h * 0.24, h * 0.07, 0.3);
  const lean = (r() - 0.5) * h * 0.12;
  g.strokeStyle = "#4a3420";
  g.lineWidth = Math.max(px * 1.2, h * 0.04);
  g.beginPath();
  g.moveTo(x, y);
  g.quadraticCurveTo(x + lean * 0.3, y - h * 0.5, x + lean, y - h * 0.82);
  g.stroke();
  const blobs = [[lean * 0.8 - h * 0.08, -h * 0.72, h * 0.15], [lean + h * 0.06, -h * 0.86, h * 0.13], [lean * 0.5 + h * 0.1, -h * 0.6, h * 0.1]];
  for (const [bx, by, br] of blobs) {
    g.beginPath();
    g.ellipse(x + bx, y + by, br, br * 0.5, 0, 0, TAU);
    g.fillStyle = pal.deep;
    g.fill();
    g.beginPath();
    g.ellipse(x + bx - br * 0.15, y + by - br * 0.12, br * 0.85, br * 0.38, 0, 0, TAU);
    g.fillStyle = pal.mid;
    g.fill();
    g.beginPath();
    g.ellipse(x + bx - br * 0.35, y + by - br * 0.2, br * 0.4, br * 0.18, 0, 0, TAU);
    g.fillStyle = pal.light;
    g.fill();
  }
}

/** Paper birch: a white trunk with black marks and a light crown (gold in autumn). */
export function birchTree(g, x, y, h, pal, px, shadow = true) {
  if (shadow) softShadow(g, x + h * 0.2, y, h * 0.22, h * 0.07, 0.28);
  const tw = Math.max(px * 1.4, h * 0.05);
  g.fillStyle = "#f2efe6";
  g.fillRect(x - tw / 2, y - h * 0.6, tw, h * 0.6);
  g.fillStyle = "#b8b2a4";
  g.fillRect(x + tw * 0.1, y - h * 0.6, tw * 0.4, h * 0.6);
  if (h / px > 12) {
    g.fillStyle = "#1e1a16";
    for (let k = 0; k < 4; k++) g.fillRect(x - tw / 2, y - h * (0.12 + k * 0.13), tw * (0.5 + (k % 2) * 0.4), Math.max(px, h * 0.012));
  }
  // an airy crown of a few overlapping lobes (not a lollipop)
  const cx = x, cy = y - h * 0.7, rr = h * 0.13;
  const lobes = [[-0.9, 0.5, 0.85], [0.9, 0.4, 0.8], [0, -0.6, 0.95], [-0.4, -0.1, 0.9], [0.5, -0.2, 0.85], [0, 0.6, 0.8]];
  g.fillStyle = pal.deep;
  g.globalAlpha = 0.6;
  for (const [dx, dy, f] of lobes) { g.beginPath(); g.arc(cx + dx * rr + px, cy + dy * rr + px, f * rr, 0, TAU); g.fill(); }
  g.globalAlpha = 1;
  for (const [dx, dy, f] of lobes) {
    const lx = cx + dx * rr, ly = cy + dy * rr, lr = f * rr;
    const gr = g.createRadialGradient(lx - lr * 0.4, ly - lr * 0.4, lr * 0.1, lx, ly, lr);
    gr.addColorStop(0, dx + dy < 0 ? pal.hi : pal.light);
    gr.addColorStop(0.6, pal.mid);
    gr.addColorStop(1, pal.dark);
    g.fillStyle = gr;
    g.beginPath();
    g.arc(lx, ly, lr, 0, TAU);
    g.fill();
  }
}

const pick = (r, a) => a[Math.floor(r() * a.length) % a.length];

/** One region tree (kind: spruce, cedar, jackpine, birch, birch-a, maple, aspen). */
export function paintRegionTree(g, px, v, kind) {
  const r = rng(v * 131 + kind.length * 17);
  switch (kind) {
    case "spruce": return spruceTree(g, 0, 0, 0.5, SPRUCE[v % 2], px);
    case "cedar": return cedarTree(g, 0, 0, 0.62, CEDAR[v % 2], px);
    case "jackpine": return jackPine(g, 0, 0, 0.5, CEDAR[1], px, r);
    case "birch": return birchTree(g, 0, 0, 0.46, BIRCH_S, px);
    case "birch-a": return birchTree(g, 0, 0, 0.46, AUTUMN[2], px);
    case "maple": return decidTree(g, 0, 0, 0.44, AUTUMN[v % 4], px);
    case "aspen": return decidTree(g, 0, 0, 0.42, ASPEN[v % 2], px);
    default: return false;
  }
}
export const REGION_TREES = new Set(["spruce", "cedar", "jackpine", "birch", "birch-a", "maple", "aspen"]);

// Clump recipes: [tree type, weight] and size.
const CLUMP = {
  rain: { n: [6, 8], mix: [["cedar", 1]], h: [0.56, 0.2], spread: 1.1 },
  boreal: { n: [6, 9], mix: [["spruce", 5], ["birch", 1]], h: [0.42, 0.12], spread: 1 },
  shield: { n: [5, 7], mix: [["jackpine", 2], ["spruce", 2], ["birch", 1.2]], h: [0.42, 0.12], spread: 1 },
  "autumn-shield": { n: [5, 7], mix: [["maple", 1.4], ["birch-a", 1], ["jackpine", 1.6], ["spruce", 1.6]], h: [0.4, 0.1], spread: 1 },
  autumn: { n: [5, 7], mix: [["maple", 3], ["conif", 1]], h: [0.38, 0.1], spread: 1 },
  "autumn-mixed": { n: [5, 7], mix: [["maple", 2], ["conif", 2], ["birch-a", 0.8]], h: [0.4, 0.1], spread: 1 },
  acadian: { n: [5, 7], mix: [["spruce", 4], ["maple", 1.2], ["birch-a", 0.8]], h: [0.42, 0.1], spread: 1 },
  "acadian-s": { n: [5, 7], mix: [["spruce", 3], ["birch", 1.5]], h: [0.42, 0.1], spread: 1 },
  aspen: { n: [5, 7], mix: [["aspen", 4], ["spruce", 1]], h: [0.38, 0.1], spread: 1 },
  taiga: { n: [3, 4], mix: [["spruce", 1]], h: [0.36, 0.14], spread: 1.5 },
};
export const REGION_CLUMPS = new Set(Object.keys(CLUMP));

export function paintRegionClump(g, px, v, kind, CONIF) {
  const C = CLUMP[kind];
  const r = rng(v * 7919 + kind.length * 131 + 11);
  const n = C.n[0] + Math.floor(r() * (C.n[1] - C.n[0] + 1));
  const tot = C.mix.reduce((a, m) => a + m[1], 0);
  const trees = [];
  for (let k = 0; k < n; k++) {
    const ang = (k / n) * TAU + r() * 0.6, rad = k === 0 ? 0 : 0.6 + r() * 0.4;
    let u = r() * tot, type = C.mix[0][0];
    for (const [t, wgt] of C.mix) if ((u -= wgt) <= 0) { type = t; break; }
    trees.push({ x: Math.cos(ang) * 0.32 * rad * C.spread, y: Math.sin(ang) * 0.11 * rad * C.spread, type, h: C.h[0] + r() * C.h[1], v: Math.floor(r() * 8) });
  }
  trees.sort((p, q) => p.y - q.y);
  if (kind !== "taiga") softShadow(g, 0.14, 0.03, 0.46, 0.14, 0.3);
  for (const t of trees) softShadow(g, t.x + t.h * 0.22, t.y, t.h * 0.3, t.h * 0.09, 0.22);
  for (const t of trees) {
    switch (t.type) {
      case "spruce": spruceTree(g, t.x, t.y, t.h * 1.12, SPRUCE[t.v % 2], px, false); break;
      case "cedar": cedarTree(g, t.x, t.y, t.h * 1.15, CEDAR[t.v % 2], px, false); break;
      case "jackpine": jackPine(g, t.x, t.y, t.h * 1.05, CEDAR[1], px, r, false); break;
      case "birch": birchTree(g, t.x, t.y, t.h, BIRCH_S, px, false); break;
      case "birch-a": birchTree(g, t.x, t.y, t.h, AUTUMN[2], px, false); break;
      case "maple": decidTree(g, t.x, t.y, t.h, AUTUMN[t.v % 5 === 4 ? 4 : t.v % 4], px, false); break;
      case "aspen": decidTree(g, t.x, t.y, t.h * 0.95, ASPEN[t.v % 2], px, false); break;
      default: conifTree(g, t.x, t.y, t.h * 1.1, CONIF[t.v % CONIF.length], px, false); break;
    }
  }
}

// --- region sprites ----------------------------------------------------------------------------------------------

const HEX_BOX = { x0: -0.92, y0: -1.02, x1: 0.92, y1: 1.02 };
export const CAN_SPRITES = {
  lakelets: { box: HEX_BOX, paint: paintLakelets },
  outcrop: { box: { x0: -0.4, y0: -0.22, x1: 0.46, y1: 0.12 }, paint: paintOutcrop },
  bog: { box: HEX_BOX, paint: paintBog },
  lichen: { box: HEX_BOX, paint: paintLichen },
  polygons: { box: HEX_BOX, paint: paintPolygons },
  tarn: { box: { x0: -0.5, y0: -0.24, x1: 0.5, y1: 0.24 }, paint: paintTarn },
  vineyard: { box: { x0: -0.5, y0: -0.3, x1: 0.5, y1: 0.3 }, paint: paintVineyard },
  orchard: { box: { x0: -0.5, y0: -0.34, x1: 0.5, y1: 0.3 }, paint: paintOrchard },
  hoodoo: { box: { x0: -0.38, y0: -0.42, x1: 0.42, y1: 0.1 }, paint: paintHoodoo },
  mist: { box: { x0: -0.9, y0: -0.3, x1: 0.9, y1: 0.2 }, paint: paintMist },
  cliffs: { box: { x0: -0.34, y0: -0.2, x1: 0.38, y1: 0.12 }, paint: paintCliffs },
};

function paintLakelets(g, upx, v) {
  const r = rng(v * 613 + 5), px = 1 / upx;
  hexClip(g, 0.86);
  const n = 3 + Math.floor(r() * 4);
  for (let k = 0; k < n; k++) {
    const x = (r() - 0.5) * 1.2, y = (r() - 0.5) * 1.3, rx = 0.08 + r() * 0.16, ry = rx * (0.4 + r() * 0.35);
    const rr = rng(v * 7 + k);
    blobPath(g, x + px * 1.5, y + px * 1.5, rx * 1.18, ry * 1.25, rr, 9, 0.55);
    g.fillStyle = "rgba(186,160,150,.75)"; // granite shore
    g.fill();
    const r2 = rng(v * 7 + k + 100);
    blobPath(g, x, y, rx, ry, r2, 9, 0.55);
    const gr = g.createLinearGradient(x, y - ry, x, y + ry);
    gr.addColorStop(0, "#2a5f8c");
    gr.addColorStop(1, "#3f86b4");
    g.fillStyle = gr;
    g.fill();
    g.strokeStyle = "rgba(14,30,40,.6)";
    g.lineWidth = Math.max(px, 0.008);
    g.stroke();
    if (upx > 30) {
      g.strokeStyle = "rgba(230,245,255,.5)";
      g.beginPath();
      g.moveTo(x - rx * 0.4, y - ry * 0.1);
      g.lineTo(x + rx * 0.2, y - ry * 0.1);
      g.stroke();
    }
  }
}

function paintOutcrop(g, upx, v) {
  const r = rng(v * 709 + 3), px = 1 / upx;
  softShadow(g, 0.06, 0.02, 0.4, 0.1, 0.3);
  const n = 2 + Math.floor(r() * 3);
  for (let k = 0; k < n; k++) {
    const x = (k / Math.max(1, n - 1) - 0.5) * 0.5 + (r() - 0.5) * 0.08, w = 0.12 + r() * 0.1, h = 0.06 + r() * 0.07;
    g.beginPath();
    g.moveTo(x - w, 0.02);
    g.bezierCurveTo(x - w * 0.8, -h * 1.1, x + w * 0.5, -h * 1.3, x + w, 0.02);
    g.closePath();
    const gr = g.createLinearGradient(x - w, -h, x + w * 0.6, 0.02);
    gr.addColorStop(0, "#e4cdc4");
    gr.addColorStop(0.5, "#b99d98");
    gr.addColorStop(1, "#6e5e60");
    g.fillStyle = gr;
    g.fill();
    g.strokeStyle = "rgba(40,30,32,.7)";
    g.lineWidth = Math.max(px, 0.006);
    g.stroke();
    if (upx > 28) {
      g.fillStyle = "rgba(160,170,90,.55)"; // lichen
      for (let q = 0; q < 3; q++) {
        g.beginPath();
        g.arc(x + (r() - 0.5) * w, -h * (0.2 + r() * 0.4), Math.max(px, 0.012), 0, TAU);
        g.fill();
      }
      g.strokeStyle = "rgba(60,45,45,.5)";
      g.beginPath();
      g.moveTo(x - w * 0.2, -h * 0.9);
      g.lineTo(x + w * 0.05, -h * 0.3);
      g.stroke();
    }
  }
}

function paintBog(g, upx, v) {
  const r = rng(v * 811 + 9), px = 1 / upx;
  hexClip(g, 0.9);
  for (let k = 0; k < 7; k++) {
    blobPath(g, (r() - 0.5) * 1.3, (r() - 0.5) * 1.4, 0.18 + r() * 0.2, 0.08 + r() * 0.08, r, 9, 0.5);
    g.fillStyle = k % 2 ? "rgba(150,120,60,.35)" : "rgba(110,120,60,.3)";
    g.fill();
  }
  for (let k = 0; k < 9; k++) {
    const x = (r() - 0.5) * 1.3, y = (r() - 0.5) * 1.4;
    blobPath(g, x, y, 0.05 + r() * 0.08, 0.025 + r() * 0.03, r, 8, 0.4);
    g.fillStyle = "#3a6a7a";
    g.fill();
    g.strokeStyle = "rgba(220,240,240,.4)";
    g.lineWidth = Math.max(px, 0.006);
    g.stroke();
  }
  for (let k = 0; k < 14; k++) spruceTree(g, (r() - 0.5) * 1.3, (r() - 0.5) * 1.3, 0.12 + r() * 0.08, SPRUCE[k % 2], px, false);
}

function paintLichen(g, upx, v) {
  const r = rng(v * 829 + 1), px = 1 / upx;
  hexClip(g, 0.9);
  for (let k = 0; k < 16; k++) {
    blobPath(g, (r() - 0.5) * 1.4, (r() - 0.5) * 1.5, 0.08 + r() * 0.12, 0.04 + r() * 0.06, r, 8, 0.5);
    g.fillStyle = k % 3 ? "rgba(226,228,196,.45)" : "rgba(190,200,150,.4)";
    g.fill();
  }
  for (let k = 0; k < 8; k++) {
    g.beginPath();
    g.arc((r() - 0.5) * 1.3, (r() - 0.5) * 1.4, Math.max(px * 1.2, 0.02 + r() * 0.02), 0, TAU);
    g.fillStyle = "#8a8680";
    g.fill();
  }
}

function paintPolygons(g, upx, v, kind) {
  const r = rng(v * 853 + kind.length), px = 1 / upx;
  hexClip(g, 0.92);
  const step = 0.2, dark = kind === "arctic" ? "rgba(70,66,62,.45)" : "rgba(80,66,40,.42)";
  const P = [];
  const n = 12;
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) P.push([(x - n / 2 + (y % 2) * 0.5 + (r() - 0.5) * 0.45) * step, (y - n / 2 + (r() - 0.5) * 0.45) * step * 0.9]);
  for (const [col, off] of [["rgba(255,250,235,.35)", px * 1.2], [dark, 0]]) {
    g.beginPath();
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      const p = P[y * n + x];
      if (x < n - 1) { const q = P[y * n + x + 1]; g.moveTo(p[0], p[1] + off); g.lineTo(q[0], q[1] + off); }
      if (y < n - 1) { const q = P[(y + 1) * n + x + ((y % 2) ? 1 : 0) - 0]; if (q) { g.moveTo(p[0], p[1] + off); g.lineTo(q[0], q[1] + off); } }
    }
    g.strokeStyle = col;
    g.lineWidth = Math.max(px, 0.012);
    g.stroke();
  }
  for (let k = 0; k < 5; k++) {
    const p = P[Math.floor(r() * P.length)];
    blobPath(g, p[0], p[1], 0.04 + r() * 0.04, 0.02 + r() * 0.02, r, 7, 0.4);
    g.fillStyle = kind === "arctic" ? "rgba(225,236,245,.8)" : "rgba(70,120,150,.7)";
    g.fill();
  }
}

function paintTarn(g, upx, v) {
  const r = rng(v * 877 + 2), px = 1 / upx;
  const rx = 0.32 + r() * 0.1, ry = 0.12 + r() * 0.04;
  // scree / meadow rim, then the milky turquoise lake (rock flour), a pale shore and a snow-peak reflection
  blobPath(g, 0.02, 0.01, rx * 1.25, ry * 1.45, rng(v + 1), 10, 0.3);
  g.fillStyle = "rgba(120,140,90,.85)";
  g.fill();
  blobPath(g, 0, 0, rx, ry, rng(v + 2), 10, 0.3);
  const gr = g.createLinearGradient(0, -ry, 0, ry);
  gr.addColorStop(0, "#2fb7b8");
  gr.addColorStop(0.6, "#4fcdc6");
  gr.addColorStop(1, "#86e0d6");
  g.fillStyle = gr;
  g.fill();
  g.strokeStyle = "rgba(240,255,250,.75)";
  g.lineWidth = Math.max(px * 1.2, 0.01);
  g.stroke();
  if (upx > 24) {
    g.fillStyle = "rgba(255,255,255,.55)";
    poly(g, [[-rx * 0.3, -ry * 0.55], [-rx * 0.1, ry * 0.3], [rx * 0.1, -ry * 0.55]]);
    g.fill();
  }
}

function paintVineyard(g, upx, v) {
  const r = rng(v * 887 + 4), px = 1 / upx;
  const blocks = 2 + Math.floor(r() * 2);
  for (let b = 0; b < blocks; b++) {
    const bx = (b - (blocks - 1) / 2) * 0.32 + (r() - 0.5) * 0.06, by = (r() - 0.5) * 0.18, w = 0.14 + r() * 0.05, h = 0.1 + r() * 0.05;
    g.save();
    g.translate(bx, by);
    g.transform(1, 0, -0.35 + r() * 0.2, 1, 0, 0);
    g.fillStyle = "#c9a874";
    g.fillRect(-w, -h, 2 * w, 2 * h);
    g.strokeStyle = r() < 0.6 ? "#4d6e26" : "#6a7f2a";
    g.lineWidth = Math.max(px * 1.2, 0.018);
    g.beginPath();
    for (let x = -w + 0.02; x < w; x += Math.max(px * 3, 0.035)) { g.moveTo(x, -h + 0.01); g.lineTo(x, h - 0.01); }
    g.stroke();
    g.strokeStyle = "rgba(60,40,20,.5)";
    g.lineWidth = Math.max(px, 0.006);
    g.strokeRect(-w, -h, 2 * w, 2 * h);
    g.restore();
  }
}

function paintOrchard(g, upx, v) {
  const r = rng(v * 907 + 6), px = 1 / upx;
  g.fillStyle = "rgba(150,170,80,.85)";
  poly(g, [[-0.46, -0.1], [0.1, -0.3], [0.46, 0.06], [-0.1, 0.27]]);
  g.fill();
  const rr = Math.max(px * 1.4, 0.032);
  for (let a = 0; a < 7; a++) for (let b = 0; b < 5; b++) {
    const u = (a / 6 - 0.5) * 0.8, t = (b / 4 - 0.5) * 0.4;
    const x = u + t * 0.9 - 0.02, y = t + u * 0.38 - 0.02;
    g.beginPath();
    g.arc(x + rr * 0.4, y + rr * 0.4, rr, 0, TAU);
    g.fillStyle = "rgba(30,40,10,.5)";
    g.fill();
    g.beginPath();
    g.arc(x, y, rr, 0, TAU);
    g.fillStyle = r() < 0.2 ? "#c0602c" : "#46782a";
    g.fill();
    if (upx > 40) {
      g.fillStyle = "#d33a22";
      g.fillRect(x - rr * 0.3, y - rr * 0.2, px * 1.2, px * 1.2);
    }
  }
}

function paintHoodoo(g, upx, v) {
  const r = rng(v * 919 + 8), px = 1 / upx;
  const BANDS = ["#d9bf94", "#a8a29a", "#c58a62", "#e2d2b0", "#8f8a84"];
  if (v % 3 === 0) {
    // an eroded badland butte: a rounded, banded hump cut by gullies
    const w = 0.26 + r() * 0.06, h = 0.2 + r() * 0.06;
    softShadow(g, 0.06, 0.01, w * 1.1, 0.07, 0.3);
    const shape = () => {
      g.beginPath();
      g.moveTo(-w, 0.01);
      g.bezierCurveTo(-w * 0.7, -h * 0.9, -w * 0.25, -h * 1.05, 0, -h);
      g.bezierCurveTo(w * 0.35, -h * 1.0, w * 0.8, -h * 0.7, w, 0.01);
      g.closePath();
    };
    shape();
    g.save();
    g.clip();
    for (let k = 0, y = -h * 1.05; y < 0.02; y += h * 0.16, k++) {
      g.fillStyle = BANDS[k % BANDS.length];
      g.fillRect(-w - 0.02, y, 2 * w + 0.04, h * 0.17);
    }
    const sh = g.createLinearGradient(-w, 0, w, 0);
    sh.addColorStop(0, "rgba(255,245,225,.25)");
    sh.addColorStop(0.5, "rgba(0,0,0,0)");
    sh.addColorStop(1, "rgba(50,30,20,.35)");
    g.fillStyle = sh;
    g.fillRect(-w, -h * 1.1, 2 * w, h * 1.2);
    g.strokeStyle = "rgba(70,45,30,.55)";
    g.lineWidth = Math.max(px, 0.008);
    for (let k = 0; k < 6; k++) {
      const x0 = (k / 5 - 0.5) * w * 1.5;
      g.beginPath();
      g.moveTo(x0, -h * (0.8 - Math.abs(x0) * 1.2));
      g.lineTo(x0 + (r() - 0.5) * 0.04, 0.01);
      g.stroke();
    }
    g.restore();
    shape();
    g.strokeStyle = "rgba(60,38,24,.75)";
    g.lineWidth = Math.max(px, 0.008);
    g.stroke();
    return;
  }
  // hoodoos: soft, banded sandstone columns, broad at the foot, each under a hard dark capstone
  const n = 1 + Math.floor(r() * 3);
  const cols = [];
  for (let k = 0; k < n; k++) cols.push({ x: (k - (n - 1) / 2) * 0.16 + (r() - 0.5) * 0.05, h: 0.18 + r() * 0.14, w: 0.05 + r() * 0.025, y: (r() - 0.5) * 0.05 });
  cols.sort((p, q) => p.y - q.y);
  softShadow(g, 0.06, 0.01, 0.32, 0.07, 0.3);
  for (const { x, h, w, y } of cols) {
    const neck = w * 0.45;
    const body = () => {
      g.beginPath();
      g.moveTo(x - w * 1.9, y);
      g.bezierCurveTo(x - w, y - h * 0.15, x - neck * 1.4, y - h * 0.45, x - neck, y - h * 0.86);
      g.lineTo(x + neck, y - h * 0.86);
      g.bezierCurveTo(x + neck * 1.4, y - h * 0.45, x + w, y - h * 0.15, x + w * 1.9, y);
      g.closePath();
    };
    body();
    g.save();
    g.clip();
    for (let k = 0, yy = y - h; yy < y + 0.01; yy += h * 0.14, k++) {
      g.fillStyle = BANDS[(k + v) % BANDS.length];
      g.fillRect(x - w * 2, yy, w * 4, h * 0.15);
    }
    const sh = g.createLinearGradient(x - w, 0, x + w, 0);
    sh.addColorStop(0, "rgba(255,245,225,.3)");
    sh.addColorStop(0.5, "rgba(0,0,0,0)");
    sh.addColorStop(1, "rgba(60,30,15,.4)");
    g.fillStyle = sh;
    g.fillRect(x - w * 2, y - h, w * 4, h + 0.01);
    g.restore();
    body();
    g.strokeStyle = "rgba(60,36,20,.7)";
    g.lineWidth = Math.max(px, 0.006);
    g.stroke();
    // capstone
    g.beginPath();
    g.ellipse(x, y - h * 0.9, neck * 2.6, neck * 0.9, 0, 0, TAU);
    g.fillStyle = "#4e4540";
    g.fill();
    g.beginPath();
    g.ellipse(x - neck * 0.5, y - h * 0.93, neck * 1.5, neck * 0.45, 0, 0, TAU);
    g.fillStyle = "#8a7f74";
    g.fill();
  }
}

function paintMist(g, upx, v) {
  const r = rng(v * 929 + 1);
  for (let k = 0; k < 3; k++) {
    const x = (r() - 0.5) * 0.6, y = -0.05 - k * 0.07, rx = 0.45 + r() * 0.3, ry = 0.05 + r() * 0.03;
    g.save();
    g.translate(x, y);
    g.scale(1, ry / rx);
    const gr = g.createRadialGradient(0, 0, 0, 0, 0, rx);
    gr.addColorStop(0, "rgba(236,242,246,.55)");
    gr.addColorStop(1, "rgba(236,242,246,0)");
    g.fillStyle = gr;
    g.beginPath();
    g.arc(0, 0, rx, 0, TAU);
    g.fill();
    g.restore();
  }
}

/** A rocky sea shore: a short cliff and boulders; arg "red" for PEI's red sandstone. */
function paintCliffs(g, upx, v, kind) {
  const r = rng(v * 937 + kind.length), px = 1 / upx;
  const red = kind === "red";
  const lit = red ? "#d0714a" : "#a8a49c", sh = red ? "#8c3a22" : "#5a5852", dk = red ? "#4a1c10" : "#2c2a28";
  g.beginPath();
  g.moveTo(-0.3, 0.04);
  for (let k = 0; k <= 6; k++) g.lineTo(-0.3 + k * 0.1, -0.08 - r() * 0.06);
  g.lineTo(0.32, 0.06);
  g.closePath();
  const gr = g.createLinearGradient(0, -0.14, 0, 0.06);
  gr.addColorStop(0, lit);
  gr.addColorStop(1, sh);
  g.fillStyle = gr;
  g.fill();
  g.strokeStyle = dk;
  g.lineWidth = Math.max(px, 0.008);
  g.stroke();
  for (let k = 0; k < 4; k++) {
    const x = (r() - 0.5) * 0.6, y = 0.04 + r() * 0.04, rr = 0.025 + r() * 0.025;
    g.beginPath();
    g.ellipse(x, y, rr * 1.3, rr, 0, 0, TAU);
    g.fillStyle = sh;
    g.fill();
    g.beginPath();
    g.ellipse(x - rr * 0.3, y - rr * 0.3, rr * 0.6, rr * 0.4, 0, 0, TAU);
    g.fillStyle = lit;
    g.fill();
  }
  if (!red && upx > 26) {
    g.fillStyle = "rgba(60,90,50,.8)"; // turf on top
    g.fillRect(-0.3, -0.16, 0.6, Math.max(px * 1.5, 0.02));
  }
}

// --- water: basins, sea ice, icebergs, tidal flats -----------------------------------------------------------------

export const BASIN_TINT = {
  [BASIN.GREAT_LAKES]: "rgba(12,58,140,.45)",
  [BASIN.HUDSON]: "rgba(150,170,180,.30)",
  [BASIN.ARCTIC]: "rgba(175,195,210,.30)",
  [BASIN.PACIFIC]: "rgba(0,96,104,.24)",
  [BASIN.ATLANTIC]: "rgba(56,72,92,.30)",
  [BASIN.LABRADOR]: "rgba(90,110,130,.28)",
};

/** Sea-ice cover (0..1) for a water cell: pack ice in the Arctic, seasonal floes on Hudson Bay and off Labrador. */
export function iceCover(w, i) {
  const b = waterBasin(w, i);
  const lat = latOf(w, i);
  if (b === BASIN.ARCTIC) return Math.min(0.9, 0.45 + (lat - 66) * 0.05);
  if (b === BASIN.HUDSON) return 0.32 + Math.max(0, lat - 58) * 0.03;
  if (b === BASIN.LABRADOR) return Math.max(0, (lat - 53) * 0.05);
  return 0;
}

/** Iceberg Alley: off Labrador and eastern Newfoundland. */
export function icebergCell(w, i) {
  const b = waterBasin(w, i);
  if (b !== BASIN.ATLANTIC && b !== BASIN.LABRADOR) return false;
  const lat = latOf(w, i), lon = lonOf(w, i);
  return lat > 46.4 && lat < 61 && lon > -61 && lon < -47 && hash01(i, 977) < 0.16;
}

/** Tidal flats: coastal water at the head of the Bay of Fundy. */
export function fundyCell(w, i) {
  const lat = latOf(w, i), lon = lonOf(w, i);
  if (!(lat > 0)) return false;
  const [flon, flat] = FEATURES.fundy;
  return Math.hypot((lon - flon) * Math.cos(flat * RAD), lat - flat) * 111 < 140;
}

export function paintFloes(g, upx, v, dens) {
  const r = rng(v * 947 + 3), px = 1 / upx;
  const d = +dens || 0.5;
  const n = Math.round(4 + d * 9);
  for (let k = 0; k < n; k++) {
    // inside the hex (no clipping, so no floe is cut by a straight hex edge)
    const s = (0.08 + r() * r() * 0.3) * (0.7 + d * 0.5), a0 = r() * TAU, rad = Math.sqrt(r()) * (0.82 - s);
    const x = Math.cos(a0) * rad, y = Math.sin(a0) * rad;
    const m = 6 + Math.floor(r() * 3), pts = [];
    for (let q = 0; q < m; q++) {
      const a = (q / m) * TAU + r() * 0.5, f = 0.6 + r() * 0.5;
      pts.push([x + Math.cos(a) * s * f, y + Math.sin(a) * s * f * 0.7]);
    }
    poly(g, pts.map(([a, b]) => [a + px * 1.5, b + px * 2]));
    g.fillStyle = "rgba(40,70,100,.35)";
    g.fill();
    poly(g, pts);
    const gr = g.createLinearGradient(x - s, y - s, x + s, y + s);
    gr.addColorStop(0, "#fbfdff");
    gr.addColorStop(1, r() < 0.4 ? "#cfe2ee" : "#e6f0f6");
    g.fillStyle = gr;
    g.fill();
    g.strokeStyle = "rgba(110,160,195,.85)";
    g.lineWidth = Math.max(px, 0.01);
    g.stroke();
    if (upx > 30) {
      // pressure ridge
      g.beginPath();
      g.moveTo(pts[0][0], pts[0][1]);
      g.lineTo((pts[2][0] + x) / 2, (pts[2][1] + y) / 2);
      g.strokeStyle = "rgba(150,185,210,.7)";
      g.stroke();
    }
    // brash ice around the plate
    for (let q = 0; q < 3; q++) {
      g.beginPath();
      g.arc(x + (r() - 0.5) * s * 2.6, y + (r() - 0.5) * s * 1.8, Math.max(px, s * (0.06 + r() * 0.08)), 0, TAU);
      g.fillStyle = "rgba(240,248,252,.85)";
      g.fill();
    }
  }
}

export function paintIceberg(g, upx, v) {
  const r = rng(v * 953 + 7), px = 1 / upx;
  const w = 0.12 + r() * 0.06, h = 0.12 + r() * 0.08;
  g.beginPath();
  g.ellipse(0, 0.01, w * 1.6, w * 0.45, 0, 0, TAU);
  g.fillStyle = "rgba(120,220,230,.35)"; // underwater glow
  g.fill();
  const pts = [[-w, 0.01], [-w * 0.7, -h * 0.5], [-w * 0.3, -h * 0.6], [-w * 0.05, -h], [w * 0.3, -h * 0.75], [w * 0.55, -h * 0.4], [w, 0.01]];
  poly(g, pts);
  g.fillStyle = "#f6fbfd";
  g.fill();
  g.strokeStyle = "rgba(40,80,110,.8)";
  g.lineWidth = Math.max(px, 0.008);
  g.stroke();
  poly(g, [[-w * 0.05, -h], [w * 0.3, -h * 0.75], [w * 0.55, -h * 0.4], [w, 0.01], [w * 0.05, 0.01]]);
  g.fillStyle = "#a9cbe0";
  g.fill();
}

export function paintMudflats(g, upx, v, mask) {
  const r = rng(v * 967 + 3), px = 1 / upx;
  hexClip(g, 1.0);
  const m = +mask || 0;
  for (let d = 0; d < 6; d++) {
    if (!(m & (1 << d))) continue;
    const a = d * (Math.PI / 3), ex = Math.cos(a) * 0.8, ey = Math.sin(a) * 0.8;
    g.save();
    g.translate(ex, ey);
    g.rotate(a + Math.PI / 2);
    const gr = g.createLinearGradient(0, 0, 0, 0.55);
    gr.addColorStop(0, "rgba(156,92,62,.95)");
    gr.addColorStop(0.6, "rgba(140,90,66,.6)");
    gr.addColorStop(1, "rgba(140,90,66,0)");
    g.fillStyle = gr;
    g.beginPath();
    g.ellipse(0, 0, 0.7, 0.55, 0, 0, TAU);
    g.fill();
    // tidal creeks
    g.strokeStyle = "rgba(80,110,130,.6)";
    g.lineWidth = Math.max(px, 0.012);
    for (let k = 0; k < 3; k++) {
      let x = (r() - 0.5) * 0.7, y = 0.02;
      g.beginPath();
      g.moveTo(x, y);
      for (let q = 0; q < 4; q++) g.lineTo((x += (r() - 0.5) * 0.12), (y += 0.08 + r() * 0.04));
      g.stroke();
    }
    g.restore();
  }
}
