// P0 params ↔ engine integration (research/legislation/P0_params_contract.md): L8.shift, Quebec series + qc_fed_only_share,
// Oakville starts_baseline + statutory DC, legal metadata on levers.
import test from "node:test";
import assert from "node:assert/strict";
import * as E from "../../web/js/sim/engine.js";
import { load } from "./_load.mjs";

const params = load("params"), baseline = load("baseline");
const ctx = E.createContext(params, baseline, { exposure: load("exposure") });
const run = (lv, to = 2031, role = "pm", muni = null) => { const s = E.initState(ctx, { role, muni }); for (const [k, v] of Object.entries(lv)) E.setLever(s, k, v); return E.runTo(ctx, s, to); };
const d = (s, id, g = "01", y = 2030) => E.indicator(ctx, s, id, g, y).delta;

test("L8: engine reads params L8.shift; the 2027 default is the baseline (no spurious consolidation)", () => {
  const L8 = params.levers.pm.find((l) => l.id === "L8");
  assert.equal(L8.current, "2027"); assert.equal(L8.shift["2027"], 0);
  assert.deepEqual({ ...ctx.shiftL8 }, L8.shift);
  const s = run({ L8: "2027" }, 2030);
  for (const id of ["deficit", "debt", "gdp_pc", "unemp"]) assert.equal(d(s, id), 0, id);
  assert.ok(d(run({ L8: "2028" }, 2030), "deficit") < 0, "2028-29 = one year less restraint → bigger deficit vs baseline (deficit Δ<0 means worse balance)");
});

test("Quebec: qc_pr/qc_temp series (sim_params.py format) are read; one TR param qc_fed_only_share", () => {
  assert.equal(ctx.qcPlanSrc, "param");
  assert.equal(ctx.qcPlan(2026), params.series.qc_pr.years["2026"].value);
  assert.equal(ctx.qcPlan(2033), params.series.qc_pr.after_2029.value);
  assert.equal(typeof ctx.qcTemp, "function");
  const ids = E.allParams(params).map((p) => p.id);
  assert.ok(ids.includes("qc_fed_only_share") && !ids.includes("qc_tr_consent"));
  assert.equal(E.allParams(params).find((p) => p.id === "qc_fed_only_share").status, "ASSUMED");
  // L2 change reaches Quebec scaled by qc_fed_only_share
  const s = run({ L2: 470000 }), all = d(s, "pop", "01", 2031), qc = d(s, "pop", "24", 2031);
  const shQC = ctx.shNPR["24"], f = ctx.theta0.qc_fed_only_share;
  assert.ok(Math.abs(qc / all - shQC * f) < 0.02, `${qc / all} vs ${shQC * f}`);
});

test("Oakville: starts_baseline 2,104 is the trend; M1 cites the statutory DC; reserve uses realised m_dc_per_unit", () => {
  const o = E.initState(ctx, { role: "mayor", muni: "3524001" });
  assert.equal(o.mayor.starts0, baseline.oakville.starts_baseline);
  E.runTo(ctx, o, 2026);
  assert.equal(E.mayorIndicator(ctx, o, "m_starts", 2026).base, 2104);
  const m = run({ M1: 0.8 }, 2031, "mayor", "3524001");
  const ev = m.log.filter((e) => e.var === "m_starts").at(-1);
  assert.ok(ev.coef.includes("m_dc_statutory_per_start") && ev.coef.includes("eps_dc"));
  const dc = m.log.filter((e) => e.var === "m_dc").at(-1);
  assert.ok(dc.coef.includes("m_dc_per_unit"));
  assert.ok(m.res[2031].m.m_starts > 0 && m.res[2031].m.m_dc < 0);
});

test("legal metadata: every federal + Oakville DC/tax lever and the QC lever carry instrument/stage/dates/source", () => {
  for (const l of [...ctx.pmLevers, ...params.levers.mayor.filter((x) => x.legal)]) {
    if (!l.legal) { assert.ok(!/^L\d$/.test(l.id), l.id); continue; }
    for (const k of ["instrument", "stage", "dates", "source"]) assert.ok(l.legal[k], `${l.id}.${k}`);
  }
  assert.ok(ctx.pmLevers.find((l) => l.id === "QC").legal);
  assert.ok(params.levers.pm.find((l) => l.id === "L3").alt_values.length >= 2);
  assert.ok(params.levers.pm.find((l) => l.id === "L5").exposure.length >= 3);
});

test("status quo is still zero everywhere after integration (MC draws of bch_base do not leak into the L3 delta)", () => {
  const r = E.branchPreview(ctx, E.initState(ctx), { L1: 380000 }, { n: 32, ids: ["gap_pbo", "deficit"] });
  assert.equal(r.current.bands.gap_pbo["01"].at(-1).p50, 0);
  assert.equal(r.current.bands.deficit["01"].at(-1).p90, 0);
});
