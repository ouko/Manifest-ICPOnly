#!/usr/bin/env bash
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if [[ "${TERM:-}" == "dumb" || -z "${TERM:-}" ]]; then
  export TERM=xterm-256color
fi
export PYTHONDONTWRITEBYTECODE=1
PYTHON_BIN="${PYTHON_BIN:-python3}"
CANISTER="${GATE_CANISTER_ID:-$(dfx canister id gate 2>/dev/null || true)}"
PORT="${OUTCOME_PORT:-8080}"

echo "=== CANISTER ==="
if [[ -n "$CANISTER" ]]; then
  echo "$CANISTER"
  echo "=== PENDING PROPOSALS ==="
  dfx canister call "$CANISTER" pending_proposals || echo "Pending proposals unavailable"
  echo "=== CHAIN HEAD ==="
  dfx canister call "$CANISTER" chain_head || echo "Chain head unavailable"
  echo "=== RAIL VERIFY ==="
  dfx canister call "$CANISTER" verify_chain || echo "Rail verification unavailable"
  echo "=== AUDIT TAIL (12) ==="
  dfx canister call "$CANISTER" audit_tail '(12 : nat64)' || echo "Audit tail unavailable"
else
  echo "No canister selected; set GATE_CANISTER_ID"
fi

if [[ -f "$ROOT/demo/payments.xlsx" ]]; then
  echo "=== EXCEL ROWS ==="
  "$PYTHON_BIN" -c 'from openpyxl import load_workbook; s=load_workbook("demo/payments.xlsx", read_only=True, data_only=True).active; [print(r) for r in s.iter_rows(min_row=2, values_only=True)]' || echo "Excel rows unavailable"
else
  echo "=== EXCEL ROWS ==="
  echo "No working workbook; run bash scripts/demo-up.sh --with-excel"
fi

echo "=== EXECUTION OUTCOMES ==="
curl -fsS "http://127.0.0.1:${PORT}/api/outcomes" | "$PYTHON_BIN" -m json.tool || echo "Execution outcomes unavailable at http://127.0.0.1:${PORT}/api/outcomes"
