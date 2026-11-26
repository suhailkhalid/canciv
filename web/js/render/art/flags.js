// Art feature flags: one table for the Canadian art pass, read at each call site (map.js, water.js, canada.js).
// Defaults below; override per browser for review with localStorage "canciv.art" = JSON, e.g.
//   localStorage.setItem("canciv.art", '{"staples":true}')   (or the URL hash key  artflags=staples,-iceWash)
// Flags are read once at load (the static layer and sprite caches are keyed without them).
export const ART_DEFAULTS = Object.freeze({
  landmarksOverlay: false, // landmark stickers over the tiles (landmarks.js) — read as pasted-on
  staples: false, // regional staple stamps (staples.js) — read as pasted-on
  escarpmentLine: false, // Niagara Escarpment polyline (canada.js drawFeatures) — read as a railway to nowhere
  autumnDefault: false, // autumn maple palette as the default season (else summer) — reads as speckle noise
  iceWash: true, // water basins tint, sea ice, icebergs, Fundy flats (water.js drawBasins)
  regionTerrain: true, // per-region textures / trees / mountain styles (canada.js regionOf)
});

function overrides() {
  const out = {};
  try {
    const s = globalThis.localStorage?.getItem("canciv.art");
    if (s) Object.assign(out, JSON.parse(s));
  } catch { /* private mode / bad JSON */ }
  try {
    const h = globalThis.location?.hash || "";
    const m = /(?:^#|&)artflags=([^&]*)/.exec(h);
    if (m) for (const t of decodeURIComponent(m[1]).split(",")) if (t) out[t.replace(/^-/, "")] = !t.startsWith("-");
  } catch { /* no location */ }
  return out;
}

export const ART = Object.freeze({ ...ART_DEFAULTS, ...Object.fromEntries(Object.entries(overrides()).filter(([k]) => k in ART_DEFAULTS).map(([k, v]) => [k, !!v])) });
