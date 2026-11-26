// P0 engine fixes (research/legislation/P0_engine_notes.md): Quebec carve-out, tornado defaults, sector exposure,
// no silent no-ops, mayor backlog→tax loop, immigration→unemployment and defence multiplier.
import test from "node:test";
import assert from "node:assert/strict";
import * as E from "../../web/js/sim/engine.js";
import { load } from "./_load.mjs";

const exposure = load("exposure");
const ctx = E.createContext(load("params"), load("baseline"), { exposure });
const run = (lv, to = 2031, role = "pm", muni = null) => { const s = E.initState(ctx, { role, muni }); for (const [k, v] of Object.entries(lv)) E.setLever(s, k, v); return E.runTo(ctx, s, to); };
const d = (s, id, g, y) => E.indicator(ctx, s, id, g, y).delta;

test("Quebec carve-out: federal L1 never moves Quebec; the QC plan lever lands only in Quebec", () => {
  const a = run({ L1: 360000 }), b = run({ QC: -20000 });
  assert.equal(d(a, "pop", "24", 2031), 0);
  assert.ok(d(a, "pop", "35", 2031) < 0);
  assert.ok(Math.abs(d(b, "pop", "24", 2031) - d(b, "pop", "01", 2031)) < 1e-6);
  assert.equal(d(b, "pop", "35", 2031), 0);
});

test("L2: Quebec gets only the consent-based part of its share", () => {
  const s = run({ L2: 470000 }), sh = ctx.shNPR["24"];
  const q = d(s, "pop", "24", 2031) / d(s, "pop", "01", 2031);
  assert.ok(q > 0 && q < sh * 0.9, `QC share ${q} vs proportional ${sh}`);
});

test("tornado defaults geo and year", () => {
  const s = run({ L1: 300000 }, 2030);
  assert.ok(E.tornado(ctx, s, "gap_pbo").length > 0);
});

test("T4: provinces get non-zero GDP/cap and unemployment under a tariff shock; ON autos+metals biggest", () => {
  const s = run({ US: "severe", L5: "escalate" }, 2028);
  for (const g of ["35", "24", "48"]) { assert.ok(d(s, "gdp_pc", g, 2028) < 0, g); assert.ok(d(s, "unemp", g, 2028) > 0, g); }
  const c = exposure.contrib, am = (p) => c[p].autos + c[p].metals;
  for (const p of E.PROVS) if (p !== "35") assert.ok(c["35"].autos >= c[p].autos, p);
  assert.ok(am("35") > am("48"));
  // GDP-weighted exposure mean is 1 (national shock preserved)
  const B = ctx.B; const m = E.PROVS.reduce((a, p) => a + B.gdp.share[p] * exposure.tariff_exposure[p], 0);
  assert.ok(Math.abs(m - 1) < 0.02, m);
});

test("no silent no-ops: option labels throw, unavailable Mayor levers return an error and record nothing", () => {
  assert.throws(() => run({ L6: "2% flat" }), /not an option id/);
  assert.throws(() => run({ ZZ: 1 }), /unknown lever/);
  const m = E.initState(ctx, { role: "mayor", muni: "2466023" });
  const r = E.setLever(m, "M2", 9.8);
  assert.equal(r.error, "unavailable");
  assert.equal(m.leverLog.length, 0);
});

test("Mayor fiscal loop: extra backlog raises the tax bill; why() cites coefficients", () => {
  const o = run({ M4: "on", M3: 20 }, 2031, "mayor", "3524001");
  assert.ok(E.mayorIndicator(ctx, o, "m_tax", 2031).delta > 0);
  const w = E.why(ctx, o, "m_tax", "3524001", 2031);
  assert.ok(w.some((l) => /assumed|sourced/.test(l.text)));
  assert.ok(/via/.test(E.why(ctx, o, "m_pledge", "3524001", 2031)[0].text));
});

test("structural zeros fixed: immigration moves unemployment; defence path moves GDP", () => {
  assert.ok(d(run({ L1: 465000, L2: 600000 }, 2030), "unemp", "01", 2030) > 0);
  assert.ok(d(run({ L1: 250000, L2: 200000 }, 2030), "unemp", "01", 2030) < 0);
  assert.ok(d(run({ L6: "flat2" }, 2030), "gdp_pc", "01", 2030) < 0);
});

test("current settings still reproduce the baseline everywhere (incl. new provincial gdp_pc/unemp)", () => {
  const s = run({}, 2035);
  for (const g of ["01", ...E.PROVS]) for (const id of ["pop", "gdp_pc", "unemp", "gdp"]) assert.equal(d(s, id, g, 2035), 0, `${id} ${g}`);
});
