# Execution Outcome Companion Dashboard — Design

## Goal

Show clear execution outcomes, including execution failures that the canister deliberately does not append to the audit rail, through a read-only off-chain API and companion dashboard. Preserve the existing canister, Candid interface, approval dashboard, and audit invariants.

## Scope

Add:

- `adapter/outcome_dashboard.py`: a Python-standard-library HTTP service bound to `127.0.0.1`.
- `frontend/outcomes.html`: a static dark-themed companion page served by that service.
- Focused standard-library unit tests for outcome interpretation and API behavior.
- README and demo-runbook startup instructions.

Do not change:

- Canister Rust code, `gate.did`, `core/`, `platform/`, or the existing `frontend/dashboard.html`.
- Proposal, approval, rejection, execution, policy, or audit behavior.
- Operator outcome files or any other application state.
- Dependency manifests. The service and page require only Python 3, `dfx`, and a modern browser.

## Architecture

The existing canister dashboard remains the approval interface. The new companion runs separately at `http://127.0.0.1:8080` by default and provides no mutation controls.

`outcome_dashboard.py` serves:

- `GET /`: the static `frontend/outcomes.html` page.
- `GET /api/outcomes`: recent proposal/outcome data, chain-head preview, and rail-verification status.

All other paths return 404. All non-GET methods return 405. The server never writes to the outcome directory or invokes a canister update method.

## Data sources

### On-chain, read-only

The service invokes `dfx canister call <canister-id> audit_tail '(200 : nat64)'`, `chain_head`, and `verify_chain` as read-only queries. `GATE_CANISTER_ID` selects the gate and defaults to `be2us-64aaa-aaaaa-qaabq-cai`. `TERM=xterm-256color` is supplied to avoid the known dfx color panic. The service does not create a dfx runtime configuration.

The existing `anchors/anchor_service.py::parse_dfx_output` parser converts audit entries into proposal state transitions. The latest 20 proposal records are returned newest first.

### Off-chain, read-only

`--outcomes-dir` defaults to `.verification/operator-execution`. Only filenames matching `<decimal-proposal-id>.json` are read. Each file contains `proposal_id` and `result`, as produced by `agent_loop.py --operator-execute`.

An outcome is attached only when its numeric proposal ID matches a proposal found in the rail. Missing, empty, or malformed outcome files produce a visible warning in the API rather than a server crash or fabricated outcome.

## API response

```json
{
  "canister_id": "be2us-64aaa-aaaaa-qaabq-cai",
  "chain_head": "d5010c0dca479c9e37960d016f4184e364849b0de98f53c95534aaa7e3a94e4a",
  "chain_valid": true,
  "warnings": [],
  "proposals": [
    {
      "id": 10,
      "kind": "Payment",
      "summary": "$25,000.00 to Urgent Vendor Ltd",
      "onchain_status": "Approved",
      "outcome_status": "BLOCKED_VELOCITY",
      "message": "Approved, but execution blocked by the daily payment limit. No payment was executed."
    }
  ]
}
```

Payment summaries use the proposal memo and cents-to-dollar formatting. Destructive operations include their target. Other action kinds fall back to the readable proposal event rather than an empty description.

## Outcome interpretation

- Rail `Executed`: `EXECUTED`, “Executed successfully.”
- Rail `Rejected`: `REJECTED`, “Rejected by a human reviewer. No action was executed.”
- Operator result containing `daily payment velocity limit exceeded`: `BLOCKED_VELOCITY`, “Approved, but execution blocked by the daily payment limit. No payment was executed.”
- Operator result containing `time-locked`: `AWAITING_TIMELOCK`, including the remaining seconds when available.
- Operator result containing `quorum no longer satisfied`: `BLOCKED_QUORUM`, explaining that execution was refused because quorum is no longer satisfied.
- Any other operator error: `EXECUTION_FAILED`, with a concise readable message and the raw result retained only as an API diagnostic field.
- Rail `Approved` without an operator result: `AWAITING_OPERATOR`, “Approved and awaiting operator execution.”
- Otherwise: `PENDING`, “Waiting for the required human approvals.”

The on-chain status and off-chain outcome status remain separate fields so the UI never implies that a refused execution changed the canister state.

## Dashboard behavior

The page refreshes every 10 seconds and on demand. It displays:

- Chain validity and shortened chain head.
- Proposal kind, summary, on-chain state, and clear outcome message.
- Warning text for stale, malformed, or unreadable off-chain results.
- An explicit empty state when no proposals or operator outcomes exist.

It contains no login, approval, rejection, execution, policy, or principal-management controls. Raw Candid is not shown in the primary UI.

## Failure handling

- Missing outcome directory: return proposals with an informational warning, not an HTTP error.
- dfx unavailable, replica unreachable, or malformed canister output: return HTTP 503 with a readable JSON error; the page displays the error without inventing proposal states.
- Invalid proposal filenames: ignore them and add a warning.
- Non-GET requests: 405. Unknown paths: 404.
- Server binds only to `127.0.0.1`; no remote listener, credentials, cookies, tokens, or persistent server-side writes.

## Verification

### Unit and API tests

Use `unittest` and temporary directories to prove:

- Velocity, timelock, quorum, success, pending, and rejected interpretation.
- Dollar formatting and action summaries.
- Invalid filenames and malformed JSON cannot change state or crash the service.
- API returns the expected merged proposal/outcome messages.
- Non-GET requests are rejected and unknown paths return 404.
- No outcome source file is modified.

### Live usability

Run the service against the current gate with the real T18 operator-outcome directory. Confirm that proposal #10 displays the daily-limit message and proposal #8 displays successful execution. Check the page in a browser with no console errors and confirm `verify_chain()` remains true.

### Fresh-clone usability

Clone the pushed repository into a new temporary directory. Using only the documented commands and Python 3 with `PYTHONDONTWRITEBYTECODE=1`:

1. Start the companion with a temporary sample outcome directory and the live gate ID.
2. Verify the JSON response and HTML over HTTP.
3. Open the page in a browser and confirm the same messages render without console errors.
4. Confirm no files in the fresh clone or outcome directory are modified.

## Documentation

README and `demo/run_demo.md` will explain the separate companion URL, read-only behavior, `--outcomes-dir` option, and the fact that refused executions do not create audit entries by design.
