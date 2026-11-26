// Shared sprite cache for the tile-art modules (render/art/*): small offscreen canvases painted once per
// (key, size bucket) and stamped with drawImage, so rich vector art costs one blit per use.
//
// Units. A sprite is painted in "art units" chosen by the caller (terrain.js uses 1 unit = the hex radius R).
// `upx` = device pixels per art unit at the current zoom; it is rounded to a quarter-octave bucket, so every zoom
// between two buckets shares the same canvases and a sprite is never scaled by more than ~9% when drawn.
//
//   bucketPx(upx, {min, max}) → number        the bucket for a device-px-per-unit value
//   deviceScale(ctx) → number                  device px per user unit of ctx's current transform
//   getSprite(key, upx, box, paint) → sprite   cached; box = {x0, y0, x1, y1} in art units around the anchor
//                                              (0, 0); paint(g, upx) draws in art units (the transform is set,
//                                              1 device px = 1 / upx units). Returns {canvas, x0, y0, w, h} (units).
//   drawSprite(ctx, spr, x, y, k)               draw with the anchor at (x, y) in ctx user units, k user units per
//                                              art unit (terrain.js: k = R km, times any size jitter)
//   makePattern(ctx, key, sizePx, dpr, paint) → CanvasPattern   a cached repeating tile of sizePx css px
//                                              (paint(g, size) in css px; wrap shapes yourself, see wrapDraw)
//   rng(seed) → () => [0, 1)                    small deterministic PRNG (mulberry32) for painting variants
//   spriteStats()                               {count, pixels, hits, misses, painted ms} for profiling
//   clearSprites()                              drop everything (e.g. after a palette change)
//
// Memory: every art cache in the app (this one, city.js tiles, banners.js plates, icons.js medallions, pattern
// tiles) registers with one shared pool (registerCache) and the pool evicts the least-recently-used entry across
// all of them once their canvases together hold more than POOL_BUDGET_PX device pixels. An evicted canvas is
// released at once (width = height = 0) instead of waiting for a garbage collection: canvas backing stores live
// outside the JS heap, so V8 sees a tiny heap and may not collect for minutes while hundreds of MB of dead
// canvases pile up (the renderer crash under long zoom/pan sessions). A sprite whose canvas was released while
// something still holds it (terrain.js stamp plans) is repainted on its next drawSprite.

export const POOL_BUDGET_PX = (() => {
  // QA override: #…&artbudget=<Mpx>
  const m = /[#&]artbudget=(\d+)/.exec(globalThis.location?.hash || "");
  return m ? +m[1] * 1e6 : 64e6; // ~256 MB of RGBA for all art caches together
})();
const pools = new Set(); // {name, px(), oldest(), evictOldest(), clear()}
let clock = 0;
/** A monotonically increasing use stamp (Map order is per cache; the stamp orders entries across caches). */
export const useStamp = () => ++clock;

/** Register an art cache with the shared budget. c: {name, px() → device px held, oldest() → use stamp of the
 *  least-recently-used entry (Infinity when empty), evictOldest() → release it, clear() → release everything}. */
export function registerCache(c) {
  pools.add(c);
  return c;
}

/** Free a canvas's backing store now (the object may still be referenced; it draws nothing afterwards). */
export function releaseCanvas(cv) {
  if (!cv) return;
  try {
    cv.width = 0;
    cv.height = 0;
  } catch {
    /* a transferred / detached canvas */
  }
}

// Canvas recycling: an evicted art canvas goes to a small free list keyed by its exact size (sizes are bucketed,
// so they repeat) and the next canvas of that size reuses it after ctx.reset(). Creating and destroying ~300
// canvases a second at close zoom churned GPU shared images / IOSurfaces and renderer malloc faster than Chrome
// gave them back. The free list holds at most RECYCLE_PX device px; anything beyond is released at once.
const RECYCLE_PX = 8e6;
const freeList = new Map(); // "wxh" → [canvas]; Map order ≈ age
let freePx = 0;
const canReset = typeof CanvasRenderingContext2D !== "undefined" && typeof CanvasRenderingContext2D.prototype.reset === "function";
/** Hand an evicted canvas back for reuse (the caller must drop every reference to it). */
export function recycleCanvas(cv) {
  if (!cv) return;
  const px = cv.width * cv.height;
  if (!canReset || !px || px > RECYCLE_PX / 4) return releaseCanvas(cv);
  const k = cv.width + "x" + cv.height;
  let l = freeList.get(k);
  if (!l) freeList.set(k, (l = []));
  l.push(cv);
  freePx += px;
  while (freePx > RECYCLE_PX) {
    const f = freeList.entries().next().value;
    const old = f[1].shift();
    if (!f[1].length) freeList.delete(f[0]);
    freePx -= old.width * old.height;
    releaseCanvas(old);
  }
}
/** A canvas of w×h for art: recycled (reset, transparent) when one is free, else new. */
export function artCanvas(w, h) {
  const k = w + "x" + h;
  const l = freeList.get(k);
  if (l && l.length) {
    const cv = l.pop();
    if (!l.length) freeList.delete(k);
    freePx -= w * h;
    const g = cv.getContext("2d", ART_CTX);
    if (g) {
      g.reset();
      return cv;
    }
  }
  if (typeof document !== "undefined") {
    const cv = document.createElement("canvas");
    cv.width = w;
    cv.height = h;
    return cv;
  }
  return new OffscreenCanvas(w, h);
}
export const recycleStats = () => ({ freePx, sizes: freeList.size });

/** Evict least-recently-used entries across every registered cache until the pool fits the budget. */
export function trimPool(budget = POOL_BUDGET_PX) {
  let total = 0;
  for (const c of pools) total += c.px();
  let guard = 100000;
  while (total > budget && guard-- > 0) {
    let best = null, bestT = Infinity;
    for (const c of pools) {
      const t = c.oldest();
      if (t < bestT) { bestT = t; best = c; }
    }
    if (!best) break;
    const before = best.px();
    best.evictOldest();
    const after = best.px();
    if (after >= before) break; // nothing freed (should not happen)
    total -= before - after;
  }
  return total;
}

/** Drop and release every registered art cache (GPU context loss, palette change, error recovery). */
export function resetArtCaches() {
  for (const l of freeList.values()) for (const cv of l) releaseCanvas(cv);
  freeList.clear();
  freePx = 0;
  for (const c of pools) {
    try {
      c.clear();
    } catch {
      /* keep going */
    }
  }
}

export function poolStats() {
  const out = { budget: POOL_BUDGET_PX, total: 0 };
  for (const c of pools) {
    out[c.name] = c.px();
    out.total += out[c.name];
  }
  out.misses = stats.misses;
  out.revived = stats.revived;
  return out;
}

// Context options for every art-cache canvas (QA switch: #…&artctx=cpu → willReadFrequently, CPU raster).
export const ART_CTX = /[#&]artctx=cpu/.test(globalThis.location?.hash || "") ? { willReadFrequently: true } : undefined;

const cache = new Map(); // key → sprite; Map order = recency (re-inserted on use)
const stats = { count: 0, pixels: 0, hits: 0, misses: 0, painted: 0, revived: 0 };

function newCanvas(w, h) {
  if (typeof document !== "undefined") {
    const cv = document.createElement("canvas");
    cv.width = w;
    cv.height = h;
    return cv;
  }
  return new OffscreenCanvas(w, h);
}

/** Quarter-octave bucket of a device-px-per-unit value, clamped to [min, max]. */
export function bucketPx(upx, { min = 4, max = 256 } = {}) {
  const v = Math.min(max, Math.max(min, upx || min));
  return Math.pow(2, Math.round(Math.log2(v) * 4) / 4);
}

/** Device pixels per user unit of ctx's current transform (assumes no skew). */
export function deviceScale(ctx) {
  const t = ctx.getTransform();
  return Math.hypot(t.a, t.b) || 1;
}

function paintInto(spr) {
  const t0 = typeof performance !== "undefined" ? performance.now() : 0;
  const { box, upx } = spr;
  const pw = Math.max(1, Math.ceil((box.x1 - box.x0) * upx));
  const ph = Math.max(1, Math.ceil((box.y1 - box.y0) * upx));
  const cv = artCanvas(pw, ph);
  const g = cv.getContext("2d", ART_CTX);
  if (g) {
    g.setTransform(upx, 0, 0, upx, -box.x0 * upx, -box.y0 * upx);
    g.lineCap = "round";
    g.lineJoin = "round";
    spr.paint(g, upx);
  }
  spr.canvas = cv;
  spr.w = pw / upx;
  spr.h = ph / upx;
  spr.px = pw * ph;
  if (t0) stats.painted += performance.now() - t0;
}

function insert(k, spr) {
  spr.t = useStamp();
  cache.set(k, spr);
  stats.count++;
  stats.pixels += spr.px;
  trimPool();
}

export function getSprite(key, upx, box, paint) {
  const k = `${key}@${upx}`;
  let spr = cache.get(k);
  if (spr) {
    stats.hits++;
    cache.delete(k);
    cache.set(k, spr);
    spr.t = useStamp();
    return spr;
  }
  stats.misses++;
  spr = { k, canvas: null, x0: box.x0, y0: box.y0, w: 0, h: 0, px: 0, upx, box, paint, t: 0 };
  paintInto(spr);
  insert(k, spr);
  return spr;
}

function evictOne() {
  const first = cache.entries().next();
  if (first.done) return;
  const [k, spr] = first.value;
  cache.delete(k);
  stats.count--;
  stats.pixels -= spr.px;
  const cv = spr.canvas;
  spr.canvas = null; // stamp plans that still hold spr repaint it (drawSprite) instead of drawing a reused canvas
  recycleCanvas(cv);
}

registerCache({
  name: "sprites",
  px: () => stats.pixels,
  oldest: () => {
    const f = cache.values().next();
    return f.done ? Infinity : f.value.t;
  },
  evictOldest: evictOne,
  clear: () => {
    while (cache.size) evictOne();
  },
});

export function drawSprite(ctx, spr, x, y, k) {
  if (!spr.canvas || spr.canvas.width === 0) {
    // released by the pool (or a lost context) while a plan still held it: repaint and re-cache it
    const cur = cache.get(spr.k);
    if (cur && cur !== spr && cur.canvas && cur.canvas.width) {
      spr.canvas = cur.canvas;
      cur.t = useStamp();
    } else {
      if (cur === spr) {
        cache.delete(spr.k);
        stats.count--;
        stats.pixels -= spr.px;
      }
      stats.revived++;
      paintInto(spr);
      insert(spr.k, spr);
    }
    if (!spr.canvas || !spr.canvas.width) return;
  }
  ctx.drawImage(spr.canvas, x + spr.x0 * k, y + spr.y0 * k, spr.w * k, spr.h * k);
}

// Patterns: the tile canvas is cached by (key, size, dpr) in the shared pool, and each tile keeps the
// CanvasPatterns made from it, per context. A CanvasPattern holds its own snapshot of the tile's pixels, so the
// patterns must go with the tile: an evicted tile takes them along (a per-context map of patterns outlived the
// tiles and pinned up to 4 Mpx each).
const PATTERN_BUDGET_PX = 16e6;
const patternTiles = new Map(); // k → {cv, px, t, pats: Map<ctx, CanvasPattern>}
let patternPx = 0;
function evictTile() {
  const f = patternTiles.entries().next();
  if (f.done) return;
  const [k, tile] = f.value;
  patternTiles.delete(k);
  patternPx -= tile.px;
  tile.pats.clear();
  releaseCanvas(tile.cv); // patterns may still hold snapshots: never reuse a pattern tile
}
registerCache({
  name: "patterns",
  px: () => patternPx,
  oldest: () => {
    const f = patternTiles.values().next();
    return f.done ? Infinity : f.value.t;
  },
  evictOldest: evictTile,
  clear: () => {
    while (patternTiles.size) evictTile();
  },
});

export function makePattern(ctx, key, sizePx, dpr, paint) {
  const k = `${key}|${sizePx}|${dpr}`;
  let tile = patternTiles.get(k);
  if (tile) {
    patternTiles.delete(k);
    patternTiles.set(k, tile);
    tile.t = useStamp();
  } else {
    const n = Math.max(1, Math.round(sizePx * dpr));
    const cv = newCanvas(n, n);
    const g = cv.getContext("2d", ART_CTX);
    if (g) {
      g.setTransform(n / sizePx, 0, 0, n / sizePx, 0, 0);
      g.lineCap = "round";
      g.lineJoin = "round";
      paint(g, sizePx);
    }
    tile = { cv, px: n * n, t: useStamp(), pats: new Map() };
    patternTiles.set(k, tile);
    patternPx += tile.px;
    // pattern tiles have their own sub-budget: each createPattern also uploads its own GPU copy (skia/dawn caches),
    // so a pool full of 1-4 Mpx field tiles (mixed zooming) cost ~2x its pixels
    while (patternPx > PATTERN_BUDGET_PX && patternTiles.size > 1) evictTile();
    trimPool();
  }
  let p = tile.pats.get(ctx);
  if (!p) {
    p = ctx.createPattern(tile.cv, "repeat");
    if (tile.pats.size > 4) tile.pats.delete(tile.pats.keys().next().value);
    tile.pats.set(ctx, p);
  }
  return p;
}

/** Call draw(dx, dy) for the 3×3 copies of a tile of `size`, so shapes crossing an edge wrap seamlessly. */
export function wrapDraw(size, draw) {
  for (const dx of [-size, 0, size]) for (const dy of [-size, 0, size]) draw(dx, dy);
}

/** mulberry32: a small, fast, deterministic PRNG. */
export function rng(seed) {
  let a = (seed | 0) + 0x6d2b79f5;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export const spriteStats = () => ({ ...stats, painted: Math.round(stats.painted * 10) / 10 });

export function clearSprites() {
  resetArtCaches();
}
