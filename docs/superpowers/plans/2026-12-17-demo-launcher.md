# Demo Launcher and Workflow Guide Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Provide two safe commands that prepare and inspect the complete demo environment, plus a workflow guide for every existing demo feature.

**Architecture:** Two Bash entry points use existing dfx and Python components. Runtime state stays under `.verification/demo`; no source data or credentials are embedded. The launcher is idempotent and the status viewer is read-only.

**Tech Stack:** Bash, dfx 0.15.1, Python 3 standard library and existing openpyxl, existing canister/adapters/companion.

## Global Constraints

- Never call `approve`, `reject`, `add_principal`, or `set_policy` from either script.
- Never use `dfx start --clean`, reset the working workbook, or create a second control plane by default.
- Start no duplicate companion or adapter processes.
- No dependencies, credentials, production deployment, or real external effects.
- Preserve all uncommitted timestamp files; do not modify them while adding scripts.
- Probe and start the replica independently of canister discovery; a supplied canister ID must never suppress replica startup.
- Wait for the outcome API to report the selected canister before printing demo-ready URLs.

---

### Task 1: Safe launcher and static tests

**Files:**
- Create: `scripts/demo-up.sh`
- Create: `scripts/test_demo_scripts.py`

**Interfaces:**
- Consumes: Existing dfx gate, `adapter/outcome_dashboard.py`, optional `adapter/excel_adapter.py`, and `demo/payments_seed.xlsx`.
- Produces: `bash scripts/demo-up.sh [--with-excel]`; runtime files only in `.verification/demo`.

- [ ] **Step 1: Write failing safety tests**

Create `scripts/test_demo_scripts.py`:

```python
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class DemoScriptTests(unittest.TestCase):
    def test_launcher_has_no_forbidden_mutations(self):
        script = (ROOT / "scripts" / "demo-up.sh").read_text()
        for forbidden in ("dfx start --clean", " approve ", " reject ", " add_principal ", " set_policy ", "--reset"):
            self.assertNotIn(forbidden, script)
        for required in ("--with-excel", "OUTCOME_PORT", "OUTCOMES_DIR", "GATE_CANISTER_ID", "dfx start --background", "--canister-id", "/api/outcomes"):
            self.assertIn(required, script)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Verify the test fails for the missing launcher**

Run: `python3 -m unittest scripts/test_demo_scripts.py -v`
Expected: FAIL with `FileNotFoundError` for `scripts/demo-up.sh`.

- [ ] **Step 3: Implement `demo-up.sh`**

Use this implementation. It starts an unavailable replica before gate discovery, rejects an explicitly supplied unhealthy gate, waits for companion readiness, and preserves an existing workbook.

```bash
#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if [[ "${TERM:-}" == "dumb" || -z "${TERM:-}" ]]; then
  export TERM=xterm-256color
fi
WITH_EXCEL="${1:-}"
if [[ "$WITH_EXCEL" != "" && "$WITH_EXCEL" != "--with-excel" ]]; then
  echo "Usage: bash scripts/demo-up.sh [--with-excel]" >&2
  exit 2
fi
OUTCOME_PORT="${OUTCOME_PORT:-8080}"
OUTCOMES_DIR="${OUTCOMES_DIR:-$ROOT/.verification/operator-execution}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
RUNTIME="$ROOT/.verification/demo"
mkdir -p "$RUNTIME" "$OUTCOMES_DIR"

if [[ -x "$HOME/.cargo/bin/cargo" ]]; then
  export PATH="$HOME/.cargo/bin:$PATH"
fi

for command in dfx curl cargo; do
  command -v "$command" >/dev/null || { echo "Missing prerequisite: $command" >&2; exit 1; }
done
command -v "$PYTHON_BIN" >/dev/null || { echo "Missing Python interpreter: $PYTHON_BIN" >&2; exit 1; }
if [[ "$WITH_EXCEL" == "--with-excel" ]]; then
  "$PYTHON_BIN" -c 'import openpyxl' >/dev/null 2>&1 || { echo "Install openpyxl or set PYTHON_BIN before running the Excel demo" >&2; exit 1; }
fi

REPLICA_STATUS="http://127.0.0.1:4943/api/v2/status"
if ! curl -fsS "$REPLICA_STATUS" >/dev/null 2>&1; then
  dfx start --background
fi
REPLICA_READY=0
for _ in {1..30}; do
  if curl -fsS "$REPLICA_STATUS" >/dev/null 2>&1; then
    REPLICA_READY=1
    break
  fi
  sleep 1
done
[[ "$REPLICA_READY" == "1" ]] || { echo "Local replica did not become ready; check dfx logs" >&2; exit 1; }

CANISTER="${GATE_CANISTER_ID:-}"
EXPLICIT_CANISTER=0
if [[ -n "$CANISTER" ]]; then
  EXPLICIT_CANISTER=1
else
  CANISTER="$(dfx canister id gate 2>/dev/null || true)"
fi
if [[ -n "$CANISTER" ]] && [[ "$(dfx canister call "$CANISTER" verify_chain 2>/dev/null || true)" != "(true)" ]]; then
  if [[ "$EXPLICIT_CANISTER" == "1" ]]; then
    echo "GATE_CANISTER_ID=$CANISTER is unavailable or failed verify_chain; refusing to select another gate" >&2
    exit 1
  fi
  CANISTER=""
fi
if [[ -z "$CANISTER" ]]; then
  dfx deploy internet_identity
  ADMIN_PRINCIPAL="$(dfx identity get-principal)"
  dfx deploy gate --argument "(principal \"$ADMIN_PRINCIPAL\")"
  CANISTER="$(dfx canister id gate)"
fi
[[ "$(dfx canister call "$CANISTER" verify_chain)" == "(true)" ]] || { echo "Gate $CANISTER failed verify_chain" >&2; exit 1; }
export GATE_CANISTER_ID="$CANISTER"

if ! dfx identity get-principal --identity excel-agent >/dev/null 2>&1; then
  dfx identity new excel-agent
fi
AGENT_PRINCIPAL="$(dfx identity get-principal --identity excel-agent)"
echo "Agent principal (public): $AGENT_PRINCIPAL"
echo "If needed, the human Admin must register this Agent using DEMO_WORKFLOW.md."

companion_matches() {
  "$PYTHON_BIN" -c 'import json, sys; data = json.load(sys.stdin); raise SystemExit(0 if data.get("canister_id") == sys.argv[1] else 1)' "$CANISTER"
}
SNAPSHOT="$(curl -fsS "http://127.0.0.1:${OUTCOME_PORT}/api/outcomes" 2>/dev/null || true)"
if [[ -n "$SNAPSHOT" ]] && ! companion_matches <<<"$SNAPSHOT"; then
  echo "Port $OUTCOME_PORT is serving another gate or invalid outcome data" >&2
  exit 1
fi
if [[ -z "$SNAPSHOT" ]]; then
  GATE_CANISTER_ID="$CANISTER" PYTHONDONTWRITEBYTECODE=1 nohup "$PYTHON_BIN" "$ROOT/adapter/outcome_dashboard.py" \
    --canister-id "$CANISTER" --outcomes-dir "$OUTCOMES_DIR" --port "$OUTCOME_PORT" \
    >"$RUNTIME/outcome.log" 2>&1 &
  echo $! >"$RUNTIME/outcome.pid"
fi
COMPANION_READY=0
for _ in {1..30}; do
  SNAPSHOT="$(curl -fsS "http://127.0.0.1:${OUTCOME_PORT}/api/outcomes" 2>/dev/null || true)"
  if [[ -n "$SNAPSHOT" ]] && companion_matches <<<"$SNAPSHOT"; then
    COMPANION_READY=1
    break
  fi
  sleep 1
done
[[ "$COMPANION_READY" == "1" ]] || { echo "Outcome companion did not become ready; see $RUNTIME/outcome.log" >&2; exit 1; }

if [[ "$WITH_EXCEL" == "--with-excel" ]]; then
  [[ -f "$ROOT/demo/payments_seed.xlsx" ]] || { echo "Missing demo/payments_seed.xlsx" >&2; exit 1; }
  [[ -f "$ROOT/demo/payments.xlsx" ]] || cp "$ROOT/demo/payments_seed.xlsx" "$ROOT/demo/payments.xlsx"
  if ! pgrep -f "python.*adapter/excel_adapter.py" >/dev/null; then
    GATE_CANISTER_ID="$CANISTER" PYTHONDONTWRITEBYTECODE=1 nohup "$PYTHON_BIN" "$ROOT/adapter/excel_adapter.py" \
      >"$RUNTIME/excel.log" 2>&1 &
    echo $! >"$RUNTIME/excel.pid"
  fi
fi

cat <<EOF
Gate: $CANISTER
Approval dashboard: http://${CANISTER}.localhost:4943/
Outcome companion: http://127.0.0.1:${OUTCOME_PORT}/
Outcomes directory: $OUTCOMES_DIR
Logs and PID files: $RUNTIME
Status: bash scripts/demo-status.sh
Workflow: DEMO_WORKFLOW.md
Next: register the public Agent principal if needed, then sign in with the first human Approver.
EOF
```

- [ ] **Step 4: Run static tests and shell syntax checks**

Run: `python3 -m unittest scripts/test_demo_scripts.py -v && bash -n scripts/demo-up.sh`
Expected: one passing test and shell syntax exit 0.

- [ ] **Step 5: Commit**

```bash
git add scripts/demo-up.sh scripts/test_demo_scripts.py
git commit -m "feat: add safe demo launcher"
```

### Task 2: Read-only status viewer

**Files:**
- Create: `scripts/demo-status.sh`
- Modify: `scripts/test_demo_scripts.py`

**Interfaces:**
- Consumes: Existing gate queries, optional workbook, optional companion at `OUTCOME_PORT`.
- Produces: `bash scripts/demo-status.sh` with human-readable state and no mutations.

- [ ] **Step 1: Add a failing output-contract test**

Add this method to `DemoScriptTests`:

```python
    def test_status_is_read_only(self):
        script = (ROOT / "scripts" / "demo-status.sh").read_text()
        for forbidden in (" approve ", " reject ", " add_principal ", " set_policy ", "--reset"):
            self.assertNotIn(forbidden, script)
        for required in ("pending_proposals", "chain_head", "verify_chain", "audit_tail", "/api/outcomes", "PENDING PROPOSALS", "CHAIN HEAD", "RAIL VERIFY", "EXCEL ROWS", "EXECUTION OUTCOMES"):
            self.assertIn(required, script)
```

- [ ] **Step 2: Verify failure**

Run: `python3 -m unittest scripts/test_demo_scripts.py -v`
Expected: FAIL because `demo-status.sh` is missing.

- [ ] **Step 3: Implement `demo-status.sh`**

Use this implementation. It continues through unavailable components and opens Excel read-only.

```bash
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
```

- [ ] **Step 4: Run static and syntax checks**

Run: `python3 -m unittest scripts/test_demo_scripts.py -v && bash -n scripts/demo-up.sh && bash -n scripts/demo-status.sh`
Expected: two passing tests and shell syntax exit 0.

- [ ] **Step 5: Commit**

```bash
git add scripts/demo-status.sh scripts/test_demo_scripts.py
git commit -m "feat: add read-only demo status viewer"
```

### Task 3: Workflow guide and end-to-end verification

**Files:**
- Create: `DEMO_WORKFLOW.md`
- Modify: `README.md`
- Modify: `SESSION_STATE.md`
- Modify: `scripts/test_demo_scripts.py`

**Interfaces:**
- Consumes: Both scripts and the approved commands in `demo/run_demo.md`, `USER_GUIDE.md`, and `04_TASKS.md` T17/T18.
- Produces: A complete operator workflow and local/fresh-clone proof.

- [ ] **Step 1: Add a failing guide-coverage test**

Add this method to `DemoScriptTests`:

```python
    def test_workflow_covers_all_demo_features(self):
        guide = (ROOT / "DEMO_WORKFLOW.md").read_text()
        for required in ("demo-up.sh", "demo-status.sh", "two", "AWAITING_TIMELOCK", "BLOCKED_VELOCITY", "prompt injection", "verify_chain", "verify_anchors.py", "Kimi Code", "restore", "timestamp"):
            self.assertIn(required, guide)
```

- [ ] **Step 2: Verify failure**

Run: `python3 -m unittest scripts/test_demo_scripts.py -v`
Expected: FAIL because `DEMO_WORKFLOW.md` is missing.

- [ ] **Step 3: Write the workflow guide and README quickstart**

Create `DEMO_WORKFLOW.md` with numbered operator sections and exact commands for:

1. **Launch:** `bash scripts/demo-up.sh --with-excel`; explain idempotency, no resets, readiness checks, and no automatic Admin actions.
2. **Agent registration:** print `dfx identity get-principal --identity excel-agent`, then show the human-only `dfx canister call gate add_principal '(principal "<excel-agent-principal>", variant { Agent })'` command.
3. **Approval round:** create a proposal as `excel-agent`, open `http://<gate>.localhost:4943/`, approve with two distinct registered Internet Identity Approvers, and explain `Pending` then `Approved`.
4. **Excel:** copy the human-only temporary critical/payment policy blocks verbatim from `demo/run_demo.md`; require row 1 `EXECUTED`, row 2 `BLOCKED_VELOCITY`, and row 3 `AWAITING_TIMELOCK` before `EXECUTED`.
5. **MCP:** use `python3 adapter/agent_loop.py --scene S1`, `--scene S2`, and `--scene S3` with `--sheet demo/payments_mcp.xlsx`; explain that S2 demonstrates prompt-injection resistance, enter the Kimi Code key only at the hidden prompt, resume with `--proposal-id`, and execute only through `python3 adapter/agent_loop.py --operator-execute <proposal-id>`. The launcher creates this isolated workbook with the Mercex row so the three-row Excel seed remains unchanged.
6. **Evidence:** run `bash scripts/demo-status.sh`, `python3 anchors/anchor_service.py --storage anchor-data --once`, and `python3 anchors/verify_anchors.py anchor-data`; show `verify_chain`; describe corruption verification only on a disposable copy of an export.
7. **Outcomes:** open `http://127.0.0.1:8080`; identify success, daily-limit, timelock, on-chain timestamp, and operator-result timestamp evidence.
8. **Restore and cleanup:** copy the original critical 3-of-3/1h and payment 2-of-2/zero-timelock/`1_000_000_000` policy blocks verbatim from `demo/run_demo.md`; stop only PID files under `.verification/demo`; make `dfx stop` optional because it stops the shared replica.

Add a README quickstart linking to the guide and the two commands.

- [ ] **Step 4: Run all static checks and existing tests**

```bash
python3 -m unittest scripts/test_demo_scripts.py -v
bash -n scripts/demo-up.sh
bash -n scripts/demo-status.sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest adapter/test_excel_adapter.py adapter/test_outcome_dashboard.py -v
python3 -m unittest discover -s anchors -v
CARGO_INCREMENTAL=0 cargo test --manifest-path src/gate/Cargo.toml
cargo fmt --manifest-path src/gate/Cargo.toml --check
```

Expected: all commands exit 0.

- [ ] **Step 5: Verify repeated launch, status, and browser behavior**

Run `bash scripts/demo-up.sh` twice with `OUTCOME_PORT=8090` and an isolated `OUTCOMES_DIR`. Require the same gate and one companion process, HTTP 200 at `/api/outcomes` and `/`, valid `canister_id`, `chain_valid=true`, and no duplicate proposals. Run `OUTCOME_PORT=8090 OUTCOMES_DIR=<same-path> bash scripts/demo-status.sh` and require pending proposals, chain head, rail verification, audit tail, Excel rows, and execution outcomes sections. Render the companion in Chrome and require the expected success/daily-limit messages and timestamps when the corresponding outcome files are present, with no console errors.

- [ ] **Step 6: Verify from a fresh clone**

After committing and pushing `main`, clone `https://github.com/ouko/Manifest-ICPOnly` into a temporary directory. Reuse a healthy gate by passing `GATE_CANISTER_ID`, or allow the clone to deploy its own gate when none exists. Use `OUTCOME_PORT=8091` and an external `OUTCOMES_DIR`; launch twice, check status and HTTP responses, and confirm the clone has no source changes. Stop only test-started companion processes.

- [ ] **Step 7: Record evidence and commit**

Update `SESSION_STATE.md` with static checks, repeated-launch results, status output, browser evidence, fresh-clone cleanliness, and any unverified live-agent steps. Then:

```bash
git add DEMO_WORKFLOW.md README.md SESSION_STATE.md scripts/test_demo_scripts.py
git commit -m "docs: add complete demo workflow"
git push origin main
```
