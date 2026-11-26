// Mayor "place a policy on the map" (web/js/sim/place.js): placement determinism, status quo zero, real-site scaling,
// lag, Why() attribution, generic towns (node --test tests/sim/).
import test from "node:test";
import assert from "node:assert/strict";
import { load } from "./_load.mjs";
import * as E from "../../web/js/sim/engine.js";
import * as PL from "../../web/js/sim/place.js";

const params = load("params"), baseline = load("baseline"), exposure = load("exposure"), policies = load("policies"), sites = load("oakville_sites");
const base = E.createContext(params, baseline, { exposure, policies });
const OAK = "3524001";
const mayor = (muni = OAK) => E.initState(base, { role: "mayor", muni, seed: 1 });

function place(st, list, ss = sites) {
  const pols = list.map((pl, i) => PL.toPolicy(base, st, ss, { id: `place-${i + 1}-${pl.card}-${pl.target}`, year: Math.max(st.year, st.start - 1), ...pl }));
  const ctx = PL.withPlaced(base, pols);
  for (const p of pols) assert.equal(E.applyPolicy(ctx, st, p.id).effect, p.levers_affected.length ? "levers" : "none");
  return { ctx, pols };
}

test("site data: real GO stations and MTSAs in map km near Oakville, cited, Appleby is Burlington's", () => {
  const O = baseline.municipalities[OAK];
  for (const s of Object.values(sites.stations)) assert.ok(Math.hypot(s.xy[0] - O.x, s.xy[1] - O.y) < 15, s.name);
  assert.ok(sites.sites.every((s) => s.url && s.ring.length >= 3));
  assert.equal(sites.sites.find((s) => s.id === "appleby").muni, "3524002");
  assert.equal(sites.wards.length, 7);
  assert.ok(Math.abs(sites.wards.reduce((a, w) => a + w.pop_share, 0) - 1) < 1e-3);
  assert.ok(Math.abs(sites.wards.reduce((a, w) => a + w.area_km2, 0) - sites.town.area_km2) < 2);
});

test("status quo: no placements → context unchanged and every Mayor indicator Δ = 0, MC bands identical", () => {
  assert.equal(PL.withPlaced(base, []), base);
  const a = mayor(), b = mayor();
  E.runTo(base, a, 2035);
  for (const i of params.indicators.mayor) assert.ok(Math.abs(E.mayorIndicator(base, a, i.id, 2035).delta) < 1e-9, i.id);
  const mA = E.monteCarlo(base, mayor(), { n: 30, toYear: 2031 }), mB = E.monteCarlo(PL.withPlaced(base, []), b, { n: 30, toYear: 2031 });
  assert.deepEqual(mA.bands, mB.bands);
});

test("determinism: same placements → bit-identical run, policy objects and building lots", () => {
  const run = () => { const st = mayor(); const { ctx, pols } = place(st, [{ card: "mtsa", target: "bronte" }, { card: "dc", target: "ward7", mult: 0.7 }]); E.runTo(ctx, st, 2035); return { h: E.hashState(st), pols, built: PL.builtByPlacement(ctx, st, pols) }; };
  const r1 = run(), r2 = run();
  assert.equal(r1.h, r2.h);
  assert.deepEqual(JSON.parse(JSON.stringify(r1.pols)), JSON.parse(JSON.stringify(r2.pols)));
  assert.deepEqual(r1.built, r2.built);
  const t = PL.targets(base, mayor(), sites, "mtsa").find((x) => x.id === "bronte");
  assert.deepEqual(PL.lots(r1.pols[0].place, t, 12), PL.lots(r2.pols[0].place, t, 12));
  assert.ok(PL.lots(r1.pols[0].place, t, 12).every(([x, y]) => PL.inRing(t.ring, x, y)));
});

test("scaling by real capacity: Midtown (19,660 planned homes) > Bronte GO (~4,200); band brackets the centre", () => {
  const st = mayor();
  const mid = PL.effect(base, st, sites, { card: "mtsa", target: "midtown", year: 2025 }), bro = PL.effect(base, st, sites, { card: "mtsa", target: "bronte", year: 2025 });
  assert.ok(mid.extra > 3 * bro.extra, `${mid.extra} vs ${bro.extra}`);
  for (const e of [mid, bro]) assert.ok(e.lo < e.extra && e.extra < e.hi);
  const app = PL.effect(base, st, sites, { card: "mtsa", target: "appleby", year: 2025 });
  assert.ok(app.blocked && app.extra === 0, "Appleby GO is in Burlington");
  const big = PL.effect(base, st, sites, { card: "plex", target: "ward4", year: 2025 }), small = PL.effect(base, st, sites, { card: "plex", target: "ward3", year: 2025 });
  assert.ok(big.extra > small.extra, "more residents → more eligible lots");
});

test("lag: no effect in the placement year, first starts after in force, full by the ramp; Why cites the by-law", () => {
  const st = mayor();
  const { ctx, pols } = place(st, [{ card: "mtsa", target: "midtown" }]);
  const e = pols[0].effect;
  assert.equal(e.inForce, 2026);
  E.runTo(ctx, st, 2035);
  const d = (y) => E.mayorIndicator(ctx, st, "m_starts", y).delta;
  assert.equal(d(2026), 0);
  assert.ok(d(2027) > 0 && d(2027) < d(2029));
  assert.ok(Math.abs(d(2030) - e.extra) < 1e-6 * Math.max(1, e.extra), `${d(2030)} vs ${e.extra}`);
  const ex = E.explain(ctx, st, "m_starts", OAK, 2030);
  assert.ok(ex.causes.some((c) => c.lever === pols[0].id && /Your by-law: MTSA upzoning — Midtown/.test(c.text)), JSON.stringify(ex.causes));
  assert.ok(E.why(ctx, st, "m_starts", OAK, 2030).some((l) => /Your by-law/.test(l.text)));
  const built = PL.builtByPlacement(ctx, st, pols)[pols[0].id];
  let sum = 0; for (let y = 2026; y <= 2035; y++) sum += d(y);
  assert.ok(Math.abs(built - sum) < 1e-6 * Math.max(1, sum), "buildings track simulated starts");
});

test("DC zone: discount moves starts up and the DC reserve via M1, scaled by the ward's share", () => {
  const st = mayor();
  const { ctx, pols } = place(st, [{ card: "dc", target: "ward4", mult: 0.6 }]);
  assert.ok(Math.abs(pols[0].levers_affected[0].delta - (0.6 - 1) * sites.wards.find((w) => w.id === "ward4").pop_share) < 1e-12);
  E.runTo(ctx, st, 2030);
  assert.ok(E.mayorIndicator(ctx, st, "m_starts", 2030).delta > 0);
  assert.ok(E.mayorIndicator(ctx, st, "m_dc", 2030).delta < 0);
});

test("undo before commit leaves the run untouched; TOC at Oakville GO is not double-counted with the Province's card", () => {
  const st = mayor(), h0 = E.hashState(st);
  const { pols } = place(st, [{ card: "plex", target: "ward2" }]);
  E.removePolicy(st, pols[0].id);
  assert.equal(E.hashState(st), h0);
  const s2 = mayor(); E.applyPolicy(base, s2, "on-oakville-toc");
  assert.ok(PL.effect(base, s2, sites, { card: "toc", target: "oakville_go", year: 2025 }).blocked);
  assert.ok(!PL.effect(base, mayor(), sites, { card: "toc", target: "oakville_go", year: 2025 }).blocked);
});

test("generic towns: whole-town target where data exists; TOC needs station data; non-DC provinces block DC", () => {
  const ott = Object.entries(baseline.municipalities).find(([id, m]) => m.prov === "35" && id !== OAK && m.pop_2021 > 100000)[0];
  const st = mayor(ott);
  assert.deepEqual(PL.targets(base, st, null, "mtsa").map((t) => t.id), ["town"]);
  assert.ok(PL.cardBlocked(st, null, PL.card("toc")));
  const { ctx } = place(st, [{ card: "mtsa", target: "town" }], null);
  E.runTo(ctx, st, 2032);
  assert.ok(E.mayorIndicator(ctx, st, "m_starts", 2032).delta > 0);
  const qc = Object.entries(baseline.municipalities).find(([, m]) => m.prov === "24")[0];
  assert.ok(PL.cardBlocked(mayor(qc), null, PL.card("dc")));
});
