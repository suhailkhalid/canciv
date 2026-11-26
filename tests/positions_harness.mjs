// Node harness for tests/test_positions.py: runs the real map-layer placement (web/js/ext/layers/model.js) on
// web/data and prints the drawn point of every site as JSON. Usage: node tests/positions_harness.mjs
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (n) => JSON.parse(fs.readFileSync(path.join(ROOT, "web/data", n + ".json"), "utf8"));
globalThis.Path2D ??= class { moveTo() {} lineTo() {} closePath() {} rect() {} arc() {} addPath() {} bezierCurveTo() {} quadraticCurveTo() {} };
const { makeGrid } = await import(path.join(ROOT, "web/js/hex.js"));
const { createModel } = await import(path.join(ROOT, "web/js/ext/layers/model.js"));
const world = read("world"), cities = read("cities");
const grid = makeGrid(world.grid);
const cityByCell = new Map();
for (const c of cities) if (c.cell != null && !cityByCell.has(c.cell)) cityByCell.set(c.cell, c);
const byCell = new Map();
for (const it of read("resources").items) { if (!byCell.has(it.cell)) byCell.set(it.cell, []); byCell.get(it.cell).push(it); }
const water = world.water;
const w = { raw: world, grid, cityByCell, water, resources: { byCell }, cities };
const m = createModel(w);
for (const n of ["military", "wonders"]) m.setData(n, read(n));
// infrastructure: only the hubs matter here; the road/rail network art needs the full app world
const inf = read("infrastructure");
try { m.setData("infrastructure", inf); } catch {
  m.setData("infrastructure", { ...inf, roads: [], rail: [] });
}
const out = [...m.wonders, ...m.installations, ...m.ports, ...m.airports].map((it) => ({
  kind: it.kind, id: it.data.id, name: it.data.name, x: it.data.x, y: it.data.y, cell: it.cell, dx: it.x, dy: it.y, inCity: !!it.inCity,
}));
console.log(JSON.stringify({ R: grid.R, sites: out }));
