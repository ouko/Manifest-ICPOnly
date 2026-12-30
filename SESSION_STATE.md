# SESSION STATE — 2026-12-30 EAT

## Goal (one line)

Provide a one-command local demo launcher, a read-only evidence viewer, and a complete workflow for every phase-1 and demo-adapter feature, then verify and publish the result.

## Done (task IDs + one-line evidence)

- Demo design and plan — reviewed and updated at `docs/superpowers/specs/2026-12-17-demo-launcher-design.md` and `docs/superpowers/plans/2026-12-17-demo-launcher.md`; committed before implementation.
- `scripts/demo-up.sh` — idempotently starts an unavailable replica, deploys or reuses a healthy gate, creates the `excel-agent` identity, starts the read-only outcome companion, and optionally starts one Excel adapter. It normalizes `TERM` and Cargo's non-interactive `PATH`, checks readiness, rejects an unavailable explicit gate, and never performs Admin or approval actions.
- `scripts/demo-status.sh` — prints the selected canister, pending proposals, chain head, rail verification, 12-entry audit tail, Excel rows, and execution outcomes without modifying them.
- `DEMO_WORKFLOW.md` and README quickstart — cover first-time identities, two-human approval and rejection, Agent restrictions, Excel success/velocity/timelock states, all three live Kimi MCP scenes, prompt-injection resistance, rail and anchor verification, disposable-copy corruption evidence, outcome timestamps, policy restoration, and cleanup.
- Demo data — `--with-excel` preserves `demo/payments.xlsx` and creates an isolated `demo/payments_mcp.xlsx` containing the three base rows plus the Mercex prompt-injection row. Both working workbooks are ignored runtime files; the tracked three-row seed is unchanged.
- Baseline and final suites — 20 Rust tests, 14 adapter/outcome tests, 6 anchor tests, and 8 demo script/documentation tests (48 total) passed; `cargo fmt --check`, `bash -n` for both scripts, and the release canister build during deployment passed.
- Live first-run verification — with the replica initially stopped, the launcher deployed Internet Identity and gate `b77ix-eeaaa-aaaaa-qaada-cai`, created the public Agent principal, and started a healthy companion at `http://127.0.0.1:8090/`.
- Idempotency — repeated base and Excel launches retained the same companion PID `32864`, Excel PID `33409`, and chain head `b53c2ee22bc9fefd10a5825d43718ef7f902ac652eaf18d53dbe8f21b9b114aa`; no proposals or duplicate services were created.
- Recovery and safety — the launcher restarted a deliberately stopped replica while `GATE_CANISTER_ID` was set and reused the same gate; explicit unavailable ID `aaaaa-aa` was rejected without selecting another gate.
- Status/API/browser — status returned every required section and `verify_chain = (true)`; outcome GET returned 200 with the selected canister and `chain_valid=true`; POST returned 405. Headless Chrome rendered `Rail verified` with no JavaScript console errors.
- Anchor workflow — a live one-entry anchor/export verified with `OK entries=1 anchors=1`; existing corruption and restoration unit tests remained green.
- Fresh-clone GitHub verification — `/tmp/manifest-demo-fresh.YWR9p4` at commit `40e2bb1ce2131f811f9662bc44cb879cbe60c096` reused the healthy gate on port 8091, retained PID `34921` and the same chain head across two launches, passed status/API/browser checks, and stayed clean. Its test companion was stopped.
- Adapter error recovery — `DfxGateway.call()` strips ANSI color and character-set escape sequences from dfx stdout/stderr. The regression test reproduces the workbook `IllegalCharacterError`; live reruns recorded clean `PROPOSE_ERROR` notes for all three rows across repeated polls and left the adapter running. Both approval and port-8080 outcome dashboards returned HTTP 200.
- Live Agent and Approver state — the human Admin registered `excel-agent`; the adapter created proposals `#0`, `#1`, and `#2`, all pending with no approvals. The `agents/auditors cannot approve` response left them unchanged and means the caller is unregistered or lacks the Admin/Approver role.
- Internet Identity URL recovery — the launcher now selects the workspace's II canister, prints it, and appends `?ii=br5f7-7uaaa-aaaaa-qaaca-cai` to the current dashboard URL. Both that URL and the selected II endpoint returned HTTP 200; the workflow explains exact-principal Approver registration.
- GitHub — implementation and workflow commits through `1e00b1c` were pushed to `https://github.com/ouko/Manifest-ICPOnly` `main`.

## In flight (task ID + precisely where)

None. The launcher, status viewer, workflow guide, and verification are complete. The pre-existing uncommitted timestamp work in `adapter/outcome_dashboard.py`, `adapter/test_outcome_dashboard.py`, `demo/run_demo.md`, and `frontend/outcomes.html` remains preserved and was not overwritten.

## Next (the next 1–3 actions, in order)

1. The human Admin follows `DEMO_WORKFLOW.md` section 2 to register two distinct dashboard principals as Approvers; the Agent is already registered on gate `b77ix-eeaaa-aaaaa-qaada-cai`.
2. Use the launcher-printed `ii` URL to approve pending proposals `#0`, `#1`, and `#2` with both humans; present the Excel and MCP scenes, using two distinct human Approvers and the separate operator execution command.
3. Restore the policies and stop launcher-started services using workflow sections 9–10.

## Blockers / open questions

No launcher or adapter blockers. Proposals `#0`, `#1`, and `#2` are pending; approval requires the human Admin to register two distinct dashboard principals as described in `DEMO_WORKFLOW.md` section 2. The live Kimi scenes and browser-based two-human approvals were not rerun in this session because they require the operator's hidden Kimi API key and human Internet Identity decisions; their prior live evidence remains in `04_TASKS.md` T17/T18, and the exact rerun workflow is documented. During verification, dfx 0.15.1 `stop` returned without terminating its replica/proxy on this Mac; the test-owned processes were stopped explicitly before the successful stopped-replica recovery test.

## Key commands and paths used this session

```bash
cd /Users/lukeouko/manifest-gate-t17
bash scripts/demo-up.sh
bash scripts/demo-up.sh --with-excel
bash scripts/demo-status.sh

OUTCOME_PORT=8090 OUTCOMES_DIR=/tmp/manifest-demo-t17-outcomes bash scripts/demo-up.sh
GATE_CANISTER_ID=b77ix-eeaaa-aaaaa-qaada-cai OUTCOME_PORT=8090 OUTCOMES_DIR=/tmp/manifest-demo-t17-outcomes bash scripts/demo-status.sh

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest scripts/test_demo_scripts.py adapter/test_excel_adapter.py adapter/test_outcome_dashboard.py -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s anchors -v
PATH=/Users/lukeouko/.cargo/bin:$PATH CARGO_INCREMENTAL=0 cargo test --manifest-path src/gate/Cargo.toml
PATH=/Users/lukeouko/.cargo/bin:$PATH cargo fmt --manifest-path src/gate/Cargo.toml --check
```

Runtime: local replica and gate `b77ix-eeaaa-aaaaa-qaada-cai` are running; outcome companions are available on ports 8080 and 8090, and the Excel adapter is running with its PID recorded in `.verification/demo/excel.pid`. The fresh-clone companion on 8091 is stopped. Runtime logs, PID files, screenshots, and anchors are under `.verification/demo`.
