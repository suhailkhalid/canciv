// node --test tests/sim/   (engine invariants: spec §F.3 identity, §I.2 determinism / why / branch preview)
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../../web/js/sim/engine.js";
import { load } from "./_load.mjs";

const params = load("params"), baseline = load("baseline");
const ctx = S.createContext(params, baseline);
const PM_IDS = params.indicators.pm.map((i) => i.id);

test("every coefficient is cited and flagged SOURCED/ASSUMED with a range", () => {
  for (const p of [...params.params, ...params.mayor_params]) {
    assert.ok(["SOURCED", "ASSUMED"].includes(p.status), p.id);
    assert.ok(p.url && p.url.length > 5, `${p.id} has no citation`);
    assert.ok(p.range[0] <= p.value && p.value <= p.range[1], `${p.id} central value outside its range`);
  }
  for (const l of [...params.levers.pm, ...params.levers.mayor]) assert.ok(l.status && l.url, l.id);
  assert.equal(params.levers.pm.length, 8, "spec §D: 8 federal levers");
});

test("engine reproduces the official baseline at current settings (Δ = 0, sim = baseline)", () => {
  const st = S.runTo(ctx, S.initState(ctx), 2040);
  for (const y of baseline.years.filter((y) => y >= 2026)) for (const id of PM_IDS) for (const g of ["01", ...S.PROVS]) {
    const v = S.indicator(ctx, st, id, g, y);
    assert.equal(v.delta, 0, `${id} ${g} ${y}`);
    if (v.base != null) assert.equal(v.sim, v.base);
  }
  assert.equal(S.indicator(ctx, st, "pop", "01", 2040).sim, baseline.pop.scenarios.M1["01"][15]);
  assert.equal(st.log.length, 0, "no deltas, no events");
  const m = S.runTo(ctx, S.initState(ctx, { role: "mayor", muni: "3524001" }), 2035);
  for (const i of params.indicators.mayor) assert.ok(Math.abs(S.mayorIndicator(ctx, m, i.id, 2035).delta) < 1e-6, i.id);
});

function session(seed) {
  const rng = S.createRng(seed);
  const st = S.initState(ctx, { seed });
  for (let y = 2026; y <= 2040; y++) {
    if (rng() < 0.4) S.setLever(st, "L1", 250000 + Math.round(rng() * 50) * 5000);
    if (rng() < 0.3) S.setLever(st, "L3", Math.round(rng() * 40) / 4);
    if (rng() < 0.2) S.setLever(st, "US", ["status_quo", "deescalate", "severe"][Math.floor(rng() * 3)]);
    if (rng() < 0.2) S.setLever(st, "L6", ["flat2", "35by35", "current"][Math.floor(rng() * 3)]);
    S.stepYear(ctx, st);
  }
  return st;
}

test("determinism: 100 random sessions replay byte-identically", () => {
  for (let k = 1; k <= 100; k++) {
    const a = session(k), b = session(k);
    assert.equal(JSON.stringify(a), JSON.stringify(b));
    const r = S.replay(ctx, S.freshLike(ctx, a), a, 2040);
    assert.equal(JSON.stringify(r.res), JSON.stringify(a.res), `replay ${k}`);
  }
  const m1 = S.monteCarlo(ctx, S.initState(ctx), { n: 50, seed: 3, levers: { L1: 450000 }, ids: ["pop", "deficit"] });
  const m2 = S.monteCarlo(ctx, S.initState(ctx), { n: 50, seed: 3, levers: { L1: 450000 }, ids: ["pop", "deficit"] });
  assert.deepEqual(m1, m2);
});

test("a fork diverges only after its fork point", () => {
  const a = S.initState(ctx); S.setLever(a, "L1", 450000); S.runTo(ctx, a, 2030);
  const b = S.cloneState(a);
  S.setLever(b, "L2", 600000);
  S.runTo(ctx, a, 2035); S.runTo(ctx, b, 2035);
  for (let y = 2026; y <= 2030; y++) assert.equal(JSON.stringify(a.res[y]), JSON.stringify(b.res[y]));
  assert.notDeepEqual(a.res[2031].nat, b.res[2031].nat);
});

test("Why?: 100% of sentences cite ≥1 event id, for every indicator with a Δ", () => {
  for (const k of [1, 2, 3, 4, 5]) {
    const st = session(k);
    for (const id of PM_IDS) for (const g of ["01", "35", "59"]) {
      const lines = S.why(ctx, st, id, g, 2040);
      const target = st.log.find((e) => e.var === id && e.geo === g && e.t === 2040);
      if (!target) continue;
      assert.ok(lines.length > 0);
      for (const l of lines) assert.ok(l.ids.length >= 1 && l.ids.every((i) => st.log.some((e) => e.id === i)), l.text);
    }
  }
});

test("branch preview: 64 draws × 5 yrs, current vs proposed, < 5 s", () => {
  const t0 = performance.now();
  const r = S.branchPreview(ctx, S.initState(ctx), { L1: 465000, L2: 600000 }, { n: 64, ids: PM_IDS });
  const ms = performance.now() - t0;
  assert.ok(ms < 5000, `${ms} ms`);
  assert.equal(r.current.n, 64);
  const last = r.proposed.bands.gap_pbo["01"].at(-1);
  assert.ok(last.p10 <= last.p50 && last.p50 <= last.p90 && last.p50 > 0);
  assert.equal(r.current.bands.gap_pbo["01"].at(-1).p50, 0, "status quo has zero Δ");
});

test("Monte Carlo 200 draws gives ordered 10/50/90 bands over the full path", () => {
  const st = S.initState(ctx); S.setLever(st, "US", "severe"); S.runTo(ctx, st, 2035);
  const b = S.pathBands(ctx, st, { n: 200, ids: ["gdp", "deficit", "unemp"] });
  for (const id of ["gdp", "deficit", "unemp"]) for (const y of b.years) { const r = b.bands[id]["01"][y]; assert.ok(r.p10 <= r.p50 && r.p50 <= r.p90, id + y); }
  assert.ok(b.bands.gdp["01"][2035].p50 < 0);
});

test("generic Mayor works for all municipalities; levers without data are unavailable", () => {
  for (const id of Object.keys(baseline.municipalities)) {
    const st = S.initState(ctx, { role: "mayor", muni: id });
    S.setLever(st, "M3", 30); S.runTo(ctx, st, 2035);
    const v = S.mayorIndicator(ctx, st, "m_pop", 2035);
    assert.ok(Number.isFinite(v.sim) && v.sim > 0, id);
  }
  assert.deepEqual(S.mayorAvailability(ctx, "3524001"), { fiscal: true, dc: true, mtsa: true });
  const laval = Object.entries(baseline.municipalities).find(([, m]) => m.name === "Laval")[0];
  assert.deepEqual(S.mayorAvailability(ctx, laval), { fiscal: false, dc: false, mtsa: false });
});

test("context is frozen (sim never mutates its read-only inputs)", () => {
  assert.ok(Object.isFrozen(ctx.B) && Object.isFrozen(ctx.B.pop.scenarios.M1["01"]));
  assert.throws(() => { "use strict"; ctx.B.years.push(1); });
});

test("Why? plain answer: one-sentence headline, ≤3 causes, human labels (no raw coefficient ids)", () => {
  const st = S.initState(ctx, { role: "pm" });
  S.setLever(st, "L1", 465000);
  S.runTo(ctx, st, 2030);
  const ids = [...ctx.params.params, ...ctx.params.mayor_params].map((p) => p.id);
  for (const id of ["gap_pbo", "pop", "gdp", "deficit", "rent"]) {
    const ex = S.explain(ctx, st, id, "01", 2030);
    assert.ok(ex.headline.endsWith("."), ex.headline);
    assert.match(ex.headline, /PR admissions was raised to 465K\/yr|PR admissions were raised to 465K\/yr/);
    assert.ok(ex.causes.length >= 1 && ex.causes.length <= 3);
    for (const t of [ex.headline, ...ex.causes.map((c) => c.text)]) for (const k of ids) assert.ok(!new RegExp(`\\b${k}\\b`).test(t), `${k} in "${t}"`);
  }
  const ex = S.explain(ctx, st, "gap_pbo", "01", 2030);
  assert.match(ex.headline, /households nationally .* in ON and/);
  const m = S.initState(ctx, { role: "mayor", muni: "3524001" });
  S.setLever(m, "M3", 50); S.runTo(ctx, m, 2031);
  assert.match(S.explain(ctx, m, "m_pledge", "3524001", 2031).headline, /approvals throughput was raised/);
});
