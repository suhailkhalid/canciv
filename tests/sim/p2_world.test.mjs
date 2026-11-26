// P2 world conditions (research/P2_spec.md §1 Bank of Canada rate, §4 oil price): externals, not levers.
import test from "node:test";
import assert from "node:assert/strict";
import * as E from "../../web/js/sim/engine.js";
import { load } from "./_load.mjs";

const exposure = load("exposure"), params = load("params"), baseline = load("baseline"), backtest = load("backtest");
const ctx = E.createContext(params, baseline, { exposure });
// Pre-P2 engine view: the same data without world conditions or their coefficients.
const old = JSON.parse(JSON.stringify(params)); delete old.levers.world; delete old.world_params; delete old.world_base;
old.indicators.pm = old.indicators.pm.filter((i) => !["mtg_rate", "dsr", "prov_rev"].includes(i.id));
const ctx0 = E.createContext(old, baseline, { exposure });
const run = (c, lv, to = 2035) => { const s = E.initState(c, {}); for (const [k, v] of Object.entries(lv)) E.setLever(s, k, v); return E.runTo(c, s, to); };
const d = (s, id, g, y) => E.indicator(ctx, s, id, g, y).delta;
const strip = (s) => JSON.stringify(Object.fromEntries(Object.entries(s.res).map(([y, r]) => [y, { geo: Object.fromEntries(Object.entries(r.geo).map(([p, v]) => { const { mtg_rate, dsr, prov_rev, ...rest } = v; return [p, rest]; })),
  nat: (({ mtg_rate, dsr, r_pol, int_gov, prov_rev, wti, ...rest }) => rest)(r.nat) }])));

test("status quo world conditions are bit-identical to the pre-P2 engine (deterministic and Monte Carlo)", () => {
  for (const lv of [{}, { L1: 465000, L2: 600000 }, { US: "severe", L6: "35by35" }, { L3: 1.0, L4: "off" }]) {
    assert.equal(strip(run(ctx, lv)), strip(run(ctx0, lv)), JSON.stringify(lv));
  }
  const ids = ["pop", "gap_pbo", "price", "gdp", "unemp", "deficit"];
  const a = E.monteCarlo(ctx, E.initState(ctx, {}), { n: 40, toYear: 2032, levers: { L1: 465000 }, ids });
  const b = E.monteCarlo(ctx0, E.initState(ctx0, {}), { n: 40, toYear: 2032, levers: { L1: 465000 }, ids });
  assert.equal(JSON.stringify(a.bands ?? a), JSON.stringify(b.bands ?? b));
  const s = run(ctx, {});
  for (const id of ["mtg_rate", "dsr", "prov_rev", "starts", "price"]) assert.equal(d(s, id, "01", 2030), 0, id);
});

test("world conditions are not PM levers, carry a controller, presets and cited trust status", () => {
  const W = params.levers.world;
  assert.deepEqual(W.map((w) => w.id), ["BOC", "WTI"]);
  for (const w of W) { assert.ok(w.world && w.controller && w.url && w.presets.length >= 3); assert.ok(!params.levers.pm.some((l) => l.id === w.id)); }
  assert.ok(W[0].presets.some(([v]) => v === 3.5) && W[0].presets.some(([v]) => v === 1.5));
  for (const p of params.world_params) { assert.ok(["SOURCED", "ASSUMED"].includes(p.status) && p.url && p.range[1] > p.range[0], p.id); assert.ok(p.value >= p.range[0] && p.value <= p.range[1], p.id); }
  // appended last → existing Monte-Carlo draw order unchanged
  const ids = E.allParams(params).map((p) => p.id);
  assert.deepEqual(ids.slice(-params.world_params.length), params.world_params.map((p) => p.id));
});

test("boc_hike100: starts fall 3–15% next year, prices ≤ 0, DSR +0.6–1.2 pp after roll-over, deficit worse", () => {
  const s = run(ctx, { BOC: 3.5 }, 2040);
  assert.equal(d(s, "starts", "01", 2026), 0); // 1-year lag
  const pc = E.indicator(ctx, s, "starts", "01", 2027).pct;
  assert.ok(pc <= -3 && pc >= -15, `starts ${pc}%`);
  for (const y of [2026, 2030, 2040]) assert.ok(d(s, "price", "01", y) <= 0);
  const dsr = d(s, "dsr", "01", 2040);
  assert.ok(dsr >= 0.6 && dsr <= 1.2, `dsr ${dsr}`);
  assert.ok(d(s, "deficit", "01", 2030) < 0);
  assert.equal(d(s, "prov_rev", "48", 2030), 0);
});

test("rate channel is monotonic across ±200 bp", () => {
  const xs = [0.5, 1.5, 2.5, 3.5, 4.5].map((r) => run(ctx, { BOC: r }, 2032));
  for (const [id, sgn] of [["starts", -1], ["price", -1], ["dsr", 1], ["mtg_rate", 1], ["debt", 1]]) {
    const v = xs.map((s) => d(s, id, "01", 2032));
    for (let k = 1; k < v.length; k++) assert.ok(sgn * (v[k] - v[k - 1]) > 0, `${id} ${v}`);
  }
});

test("backtest: 2022–23 hikes reproduce the StatCan DSR rise within ±1 pp", () => {
  const B = backtest.boc_dsr, th = ctx.theta0;
  let prev = {};
  for (const y of ["2022", "2023"]) {
    const R = E.rateChannel(th, B.policy_avg[y] - B.policy_avg["2021"], prev);
    prev = { fix: R.fix, gov: R.gov, dMtg: R.dMtg };
    const err = R.dsr - (B.dsr_avg[y] - B.dsr_avg["2021"]);
    assert.ok(Math.abs(err) <= 1, `${y}: model ${R.dsr.toFixed(2)} vs actual ${(B.dsr_avg[y] - B.dsr_avg["2021"]).toFixed(2)}`);
  }
});

test("oil +US$10: Alberta revenue +$6.8B ±0.1 every year; only AB/SK/NL move directly", () => {
  const s = run(ctx, { WTI: 10 }, 2035);
  for (let y = 2026; y <= 2035; y++) assert.ok(Math.abs(d(s, "prov_rev", "48", y) - 6.8) <= 0.1, `${y}`);
  assert.ok(Math.abs(d(s, "prov_rev", "47", 2030) - 0.16) < 1e-9 && Math.abs(d(s, "prov_rev", "10", 2030) - 0.33) < 1e-9);
  for (const p of ["48", "47", "10"]) assert.ok(d(s, "gdp", p, 2030) > 0, p);
  for (const p of E.PROVS.filter((p) => !["48", "47", "10"].includes(p))) { assert.equal(d(s, "gdp", p, 2030), 0, p); assert.equal(d(s, "prov_rev", p, 2030), 0, p); assert.equal(d(s, "pop", p, 2030), 0, p); }
  const m = run(ctx, { WTI: -10 }, 2030);
  assert.ok(d(m, "prov_rev", "48", 2030) < 0 && d(m, "gdp", "48", 2030) < 0);
});

test("Why? explains world channels as world conditions, not player levers", () => {
  const s = run(ctx, { BOC: 3.5 }, 2029);
  const ex = E.explain(ctx, s, "dsr", "01", 2029);
  assert.match(ex.headline, /world condition/); assert.match(ex.headline, /not a lever/);
  assert.ok(ex.depends.some((c) => c.id === "kappa_dsr"));
  const w = E.why(ctx, s, "starts", "01", 2028, { maxDepth: 6, maxLines: 40 }).map((l) => l.text).join("\n");
  assert.match(w, /mortgage rate/); assert.match(w, /World condition \(not a lever/);
  const o = run(ctx, { WTI: 10 }, 2028);
  const wo = E.why(ctx, o, "gdp", "48", 2028).map((l) => l.text).join("\n");
  assert.match(wo, /GDP from the oil price/); assert.match(wo, /Alberta real GDP elasticity/);
});

test("presets: boc_hike100 (branch cut100) and oil10 use world-condition ids", () => {
  const P = Object.fromEntries(params.presets.map((p) => [p.id, p]));
  assert.equal(P.boc_hike100.levers.BOC, 3.5); assert.equal(P.boc_hike100.branch.levers.BOC, 1.5);
  assert.equal(P.oil10.levers.WTI, 10);
  for (const p of [P.boc_hike100, P.oil10]) { const s = E.initState(ctx, {}); for (const [k, v] of Object.entries(p.levers)) assert.ok(E.setLever(s, k, v) > 0); }
});
