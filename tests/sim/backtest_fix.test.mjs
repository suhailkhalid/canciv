// Backtest fix contract (research/backtest_fix_contract.md §7) — structural acceptance tests.
// Threshold outcomes (deficit ≤ 0.9 pp, GDP ≤ 1.6 pp) are reported in research/sim_backtest.md, not asserted here:
// a FAIL there makes a module "illustrative"; it must not be "fixed" by tuning ASSUMED values (guard below).
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import * as S from "../../web/js/sim/engine.js";
import { load, ROOT } from "./_load.mjs";

const ctx = S.createContext(load("params"), load("baseline"), { exposure: load("exposure") });
const BT = load("backtest");
const r = S.backtest(ctx, BT);

test("§7.1 one-off register: sourced, FY 2016–2025, no null amounts", () => {
  const OO = load("fiscal_oneoffs").items;
  assert.ok(OO.length > 0);
  for (const o of OO) {
    assert.ok(o.source_url?.startsWith("http") && o.source_table && o.status === "SOURCED", JSON.stringify(o));
    assert.ok(o.fy >= 2016 && o.fy <= 2025, `fy ${o.fy}`);
    assert.ok(typeof o.amount_bn === "number" && Number.isFinite(o.amount_bn), `${o.fy} ${o.item}`);
    assert.ok(["exp", "rev"].includes(o.side));
  }
  assert.deepEqual(BT.oneoffs_fed, OO);
});

test("§7.2 no-tuning guard: ASSUMED values unchanged vs sim snapshot", () => {
  const snap = JSON.parse(fs.readFileSync(path.join(ROOT, "tests/sim/assumed_snapshot.json"), "utf8")).values;
  const P = load("params");
  const now = Object.fromEntries([...P.params, ...(P.mayor_params || [])].filter((p) => p.status === "ASSUMED").map((p) => [p.id, p.value]));
  for (const [id, v] of Object.entries(snap)) assert.deepEqual(now[id], v, `ASSUMED ${id} changed`);
});

test("§7.3 base hygiene: FY2021-22 uses the cleaned FY2020-21 base, balance within 3 pp", () => {
  const x = r.fiscal_pa.rows.find((q) => q.y === 2021);
  const a0 = BT.fiscal_pa.years["2020"];
  assert.ok(x.prog_model < a0.prog_ex_nal * 0.85, "FY2021 program expense still rolls the COVID base");
  assert.ok(x.err_ex <= 3, `FY2021-22 error ${x.err_ex.toFixed(2)} pp`);
});

test("§7.4 PDC channel reproduces FRT public debt charges within 1%", () => {
  const rows = r.fiscal_pa.rows.filter((q) => q.pdc_model != null);
  assert.ok(rows.length >= 8);
  assert.ok(r.fiscal_pa.pdc_identity_max_pct < 1);
});

test("§7.5/7.6 deficit primary (PA, ex-one-offs, excl. FY2020-21) and Finance benchmark are computed", () => {
  assert.ok(Number.isFinite(r.fiscal_pa.mae_ex_pp) && Number.isFinite(r.fiscal_pa.mae_raw_pp));
  assert.ok(!r.fiscal_pa.years.includes(2020) || r.fiscal_pa.rows.length > 1);
  assert.ok(Number.isFinite(r.fiscal_pa.bench.fin_cy_mae_pp) && Number.isFinite(r.fiscal_pa.bench.fin_1y_mae_pp));
  assert.ok(Number.isFinite(r.fiscal.bal_mae_pp), "GFS info row kept");
});

test("§7.7/7.8 GDP one-step growth vs PSF, and window sensitivity printed", () => {
  const g = r.gdp_step["01"];
  assert.ok(Number.isFinite(g.rmse_ex) && g.psf && Number.isFinite(g.psf.psf_rmse));
  assert.ok(!g.psf.years.includes(2020) && !g.psf.years.includes(2021));
  assert.equal(r.gdp_window.length, 3);
});

test("§7.9 hours×productivity and ToT rows present when data present; NOT RUN (never 0) when absent", () => {
  assert.ok(Number.isFinite(r.gdp_hours["01"].rmse_ex));
  assert.ok(Number.isFinite(r.gdp_tot["01"].corr));
  const r2 = S.backtest(ctx, { ...BT, hours: undefined, bcpi: undefined });
  assert.equal(r2.gdp_hours["01"].status, "NOT RUN");
  assert.equal(r2.gdp_tot.status, "NOT RUN");
});
