# Demo Launcher and Workflow Guide — Design

## Goal

Provide two commands that prepare the complete local demo environment and expose all evidence needed for a demonstration, together with one workflow guide covering every phase-1 and demo-adapter feature.

## Deliverables

- `scripts/demo-up.sh`: idempotent environment setup and service launch.
- `scripts/demo-status.sh`: read-only status and evidence viewer.
- `DEMO_WORKFLOW.md`: operator workflow for setup, all demonstrations, restoration, and cleanup.
- `scripts/test_demo_scripts.py`: standard-library static and behavior checks.

## Launcher behavior

`demo-up.sh` will:

1. Check dfx, Rust/Cargo, Python 3, curl, and a writable `.verification/demo` runtime directory. Check openpyxl when the Excel adapter or workbook status output is requested, and normalize the non-interactive `TERM` value before invoking dfx.
2. Reuse `GATE_CANISTER_ID` when supplied or the current workspace's gate ID otherwise. It will reuse a healthy existing gate and never create a second control plane by default.
3. Probe the local replica independently of canister discovery and start dfx without `--clean` whenever the replica is unavailable, including when `GATE_CANISTER_ID` is already set. After startup, reuse the selected gate only if its read-only health checks succeed. If no usable gate is selected, deploy the current workspace's Internet Identity and gate using an explicitly selected Admin identity; if an explicitly supplied gate remains unavailable, stop with a clear error instead of silently selecting another control plane. Deployment is limited to the current workspace.
4. Create the `excel-agent` dfx identity when absent and print its public principal. The script will print, but never execute, any required Admin registration or policy command.
5. Start the read-only outcome companion when it is not already healthy, using `OUTCOME_PORT` (default 8080) and `OUTCOMES_DIR` (default `.verification/operator-execution`). Pass the selected canister ID explicitly, wait for the API to return a healthy snapshot for that same gate, and fail with the log path if readiness times out. Logs and PID files belong under `.verification/demo`.
6. When `--with-excel` is supplied, start one adapter only if no adapter is running. Never use `--reset` and never overwrite an existing working workbook. Create the working copy from the seed only when no working copy exists. Also create `demo/payments_mcp.xlsx` when absent: an isolated MCP workbook containing the three base rows and the Mercex prompt-injection row, so all agent scenes work without adding a fourth row to the Excel demo.
7. Print the approval dashboard, companion URL, canister ID, relevant paths, and the next operator step.

The script will not call `approve`, `reject`, `add_principal`, or `set_policy`; will not run `dfx start --clean`; will not start duplicate services; and will not store credentials.

## Status viewer behavior

`demo-status.sh` will print:

- Canister ID, pending proposals, chain head, and `verify_chain()` result.
- The last 12 audit entries.
- Excel row states and proposal IDs when `demo/payments.xlsx` exists.
- Companion JSON outcomes, including on-chain and result-file timestamps when available.
- Clear errors when a component is unavailable rather than inventing state.

It performs only reads. It will not modify the workbook, outcome files, or canister.

## Workflow guide

`DEMO_WORKFLOW.md` will provide exact steps for:

1. Launcher setup, dashboard sign-in, and two-human approval.
2. Excel success, daily-velocity blocking, and timelock observation with Admin policy setup and restoration.
3. MCP full cycle, injection rejection, and velocity refusal using a Kimi Code key entered only through the agent's hidden prompt.
4. Hash-chain verification and anchor corruption detection.
5. Read-only execution outcomes and timestamps using `demo-status.sh`.
6. Original-policy restoration and cleanup of started processes.

The guide will distinguish human-only Admin and approval steps from commands safe for automation. It will use existing identities and policy values, no credentials in files, and no real external effects.

## Verification

- `bash -n` for both scripts and standard-library static checks for forbidden mutations.
- Repeated launcher runs must not create duplicate services or proposals.
- A stopped replica must be started even when a canister ID is supplied; stale or explicitly supplied unavailable IDs must produce a clear error.
- Service startup must wait for a healthy companion response for the selected canister.
- Fresh-clone launch against the existing gate with an isolated outcome directory and port.
- Status output must include rail verification and clear execution outcomes.
- Browser check of the companion started by the launcher.
- Existing canister and working-demo evidence must remain unchanged except for explicitly requested runtime files.

## Non-goals

- No automatic approvals, policy changes, principal administration, canister reset, production deployment, or real external payment/publication/deletion.
- No new dependencies or dependency-manifest changes.
- No modification of uncommitted timestamp work outside the new scripts and guide.
