// P1 policy objects: schema, status-quo zero, determinism, passage sampling (node --test tests/sim/).
import test from "node:test";
import assert from "node:assert/strict";
import { load } from "./_load.mjs";
import * as E from "../../web/js/sim/engine.js";

const params = load("params"), baseline = load("baseline"), exposure = load("exposure"), policies = load("policies");
const ctx = E.createContext(params, baseline, { exposure, policies });
const ctx0 = E.createContext(params, baseline, { exposure });
const STAGES = policies.stages, INST = policies.instruments;
const pm = () => E.initState(ctx, { role: "pm", seed: 1 });

test("policies.json schema: required fields, stages, instruments, lag curves, ranges, sources", () => {
  const ids = new Set();
  for (const p of policies.policies) {
    assert.ok(!ids.has(p.id), `dup ${p.id}`); ids.add(p.id);
    for (const k of ["jurisdiction", "instrument", "title", "stage", "dates", "levers_affected", "magnitude", "lag_curve", "delivery_rate", "reversal_risk", "passage_prob_by_stage", "sources"]) assert.ok(k in p, `${p.id} missing ${k}`);
    assert.ok(STAGES.includes(p.stage), p.id); assert.ok(INST.includes(p.instrument), p.id);
    assert.equal(Math.max(...Object.values(p.lag_curve)), 1, `${p.id} lag reaches 1`);
    for (const f of ["delivery_rate", "reversal_risk"]) { const q = p[f]; assert.ok(["SOURCED", "ASSUMED"].includes(q.status)); assert.ok(q.range[0] <= q.value && q.value <= q.range[1], `${p.id} ${f}`); }
    assert.ok(p.sources.length && p.sources.every((s) => /^https?:/.test(s.url)), p.id);
    const pp = E.passProb(ctx, p); assert.ok(pp.p >= 0 && pp.p <= 1 && pp.range[0] <= pp.p + 1e-9 && pp.p <= pp.range[1] + 1e-9, `${p.id} pass ${JSON.stringify(pp)}`);
  }
  // every existing lever is backed by an object; T1–T9 all present
  const backed = new Set(policies.policies.flatMap((p) => p.backs || []));
  for (const l of ["L1", "L2", "L3", "L4", "L5", "L6", "L7", "L8", "QC", "M1", "csi"]) assert.ok(backed.has(l), `lever ${l} backed`);
  const tests = new Set(policies.policies.map((p) => p.test).filter(Boolean));
  for (let k = 1; k <= 9; k++) assert.ok(tests.has(`T${k}`), `T${k}`);
});

test("status quo: no policies → identical to the pre-P1 engine; backing objects are no-ops", () => {
  const a = E.monteCarlo(ctx, pm(), { n: 40, toYear: 2031, ids: ["pop", "deficit", "gap_pbo"] });
  const b = E.monteCarlo(ctx0, E.initState(ctx0, { role: "pm", seed: 1 }), { n: 40, toYear: 2031, ids: ["pop", "deficit", "gap_pbo"] });
  assert.deepEqual(a.bands, b.bands);
  for (const p of policies.policies.filter((x) => x.kind === "backing")) {
    const s = p.role === "mayor" ? E.initState(ctx, { role: "mayor", muni: p.muni }) : pm();
    assert.equal(E.applyPolicy(ctx, s, p.id).effect, "none");
    E.runTo(ctx, s, p.role === "mayor" ? 2035 : 2040);
    if (p.role === "pm") for (const id of ["pop", "deficit", "gdp_pc", "starts"]) assert.equal(E.indicator(ctx, s, id, "01", 2040).delta, 0, `${p.id} ${id}`);
    else for (const id of ["m_pledge", "m_dc", "m_tax"]) assert.ok(Math.abs(E.mayorIndicator(ctx, s, id, 2035).delta) < 1e-6, `${p.id} ${id}`);
  }
});

test("applyPolicy: effect from the in-force year, st.levers untouched, why/explain cite the policy", () => {
  const s = pm();
  assert.equal(E.applyPolicy(ctx, s, "fed-levels-next-hyp").effect, "levers");
  E.runTo(ctx, s, 2031);
  assert.equal(s.levers.L1, 380000); // overlay, not overwrite
  assert.equal(E.indicator(ctx, s, "pop", "01", 2027).delta, 0);
  assert.ok(E.indicator(ctx, s, "pop", "01", 2028).delta < -10000);
  const ex = E.explain(ctx, s, "pop", "01", 2031);
  assert.ok(ex.causes.some((c) => /Levels Plan/.test(c.text)), JSON.stringify(ex.causes));
  assert.ok(E.why(ctx, s, "pop", "01", 2031, { maxDepth: 5, maxLines: 40 }).some((l) => /Policy/.test(l.text)));
});

test("T1 own instrument: program units add starts; in-baseline spending shows under-delivery, not a new deficit", () => {
  const s = pm(); E.applyPolicy(ctx, s, "fed-b2026-homelessness"); E.runTo(ctx, s, 2031);
  assert.ok(E.indicator(ctx, s, "starts", "01", 2028).delta > 0);
  assert.ok(E.indicator(ctx, s, "gap_pbo", "01", 2031).delta < 0);
  assert.ok(s.res[2028].nat.exp_prog < 0); // 75% delivery of a $2.8B/yr line already in the baseline
  assert.equal(s.levers.L3, params.levers.pm.find((l) => l.id === "L3").current);
});

test("T6/T3/T9 events and unavailable levers: effect none, no numeric change", () => {
  const m = E.initState(ctx, { role: "mayor", muni: "2466023" });
  const r = E.applyPolicy(ctx, m, "mtl-budget-2027");
  assert.equal(r.effect, "none"); assert.equal(r.error, "unavailable");
  E.runTo(ctx, m, 2030); assert.equal(E.mayorIndicator(ctx, m, "m_tax", 2030).delta, 0);
  assert.equal(E.applyPolicy(ctx, pm(), "fed-c2").effect, "none");
  assert.equal(E.applyPolicy(ctx, pm(), "on-oakville-toc").error, "wrong_role");
});

test("T8 Bill 17 is a timing change: reserve dips, starts rise a little, no DC rate change", () => {
  const s = E.initState(ctx, { role: "mayor", muni: "3524001" });
  E.applyPolicy(ctx, s, "on-bill17-dc-deferral"); E.runTo(ctx, s, 2031);
  assert.equal(s.levers.M1, 1.0);
  assert.ok(E.mayorIndicator(ctx, s, "m_dc", 2027).delta < 0);
  const st = E.mayorIndicator(ctx, s, "m_starts", 2031).delta; assert.ok(st > 0 && st < 200, String(st));
});

test("determinism: same seed → identical policy bands and outcome", () => {
  const o1 = E.policyOutcome(ctx, pm(), "fed-cusma-breakdown", { n: 60, toYear: 2028, ids: ["gdp_pc"] });
  const o2 = E.policyOutcome(ctx, pm(), "fed-cusma-breakdown", { n: 60, toYear: 2028, ids: ["gdp_pc"] });
  assert.deepEqual(o1.unconditional.bands, o2.unconditional.bands);
  assert.deepEqual(o1.p_in_force_by, o2.p_in_force_by);
  const s1 = pm(), s2 = pm(); E.applyPolicy(ctx, s1, "fed-b2026-homelessness"); E.applyPolicy(ctx, s2, "fed-b2026-homelessness");
  E.runTo(ctx, s1, 2035); E.runTo(ctx, s2, 2035); assert.equal(E.hashState(s1), E.hashState(s2));
});

test("passage sampling: pass share ≈ stage odds; conditional forces passage; bands widen vs θ-only", () => {
  const p = ctx.polById["fed-cusma-breakdown"], rng = E.createRng(5);
  let k = 0; const N = 4000; for (let i = 0; i < N; i++) if (E.drawPolicy(ctx, p, rng).passed) k++;
  const pp = E.passProb(ctx, p), mean = (pp.p + pp.range[0] + pp.range[1]) / 3; // triangular mean of the drawn odds
  assert.ok(Math.abs(k / N - mean) < 0.03, `${k / N} vs ${mean}`);
  for (let i = 0; i < 200; i++) assert.ok(E.drawPolicy(ctx, p, rng, { conditional: true }).passed);
  // C-2 uses the sourced 'stalled at 2nd reading > 1 yr' rate (3/39)
  assert.ok(Math.abs(E.passProb(ctx, ctx.polById["fed-c2"]).p - 3 / 39) < 1e-3);
  const o = E.policyOutcome(ctx, pm(), "fed-levels-next-hyp", { n: 120, toYear: 2031, ids: ["pop"] });
  const w = (mc) => { const b = mc.bands.pop["01"].find((r) => r.y === 2031); return b.p90 - b.p10; };
  assert.ok(w(o.unconditional) > 3 * w(o.fixed), `${w(o.unconditional)} vs ${w(o.fixed)}`);
});
