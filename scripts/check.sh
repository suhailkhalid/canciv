#!/usr/bin/env bash
# canciv check: data contracts + Python tests + Node sim tests + engine regression scripts. Exit non-zero on failure.
set -euo pipefail
cd "$(dirname "$0")/.."
echo "== pipeline check"
out=$(uv run python -m pipeline check 2>&1 | tail -1); echo "$out"
grep -q " 0 fail" <<<"$out"
echo "== python tests"
uv run python -m unittest discover -s tests
echo "== node tests"
node --test tests/sim/*.test.mjs
echo "== regression scripts"
node scripts/regression/engine_probe.mjs >/dev/null && echo "engine_probe ok"
node scripts/regression/pending_bill_tests.mjs >/dev/null && echo "pending_bill_tests ok"
echo "CHECK PASS"
