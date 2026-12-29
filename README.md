# Manifest Gate

A phase-1 Internet Computer control plane for policy-gated actions: registered agents propose, human Admin/Approver principals approve or reject, and execution revalidates quorum, human minimum, time-locks, and payment velocity. Every successful mutation enters a SHA-256 hash-chained audit rail.

**Scope:** the canister and approval dashboard work locally; `execute_effect()` is a stub and performs no real external payment, publication, export, or deletion.

## Requirements

- Rust with the `wasm32-unknown-unknown` target
- dfx 0.15.1 (the version verified by this repository)
- Python 3 for anchoring and verification
- A modern browser with access to the esm.sh CDN

No environment variables or stored application credentials are required; see [.env.example](.env.example).

## Demo quickstart

Prepare the local gate and read-only outcome companion with one idempotent command:

```bash
bash scripts/demo-up.sh
```

For an already configured gate, include the Excel adapter and demo workbooks:

```bash
bash scripts/demo-up.sh --with-excel
```

Then open the printed dashboard and outcome URLs. At any point, inspect pending proposals, rail integrity, audit entries, workbook rows, and execution outcomes with:

```bash
bash scripts/demo-status.sh
```

See [DEMO_WORKFLOW.md](DEMO_WORKFLOW.md) for first-time identity setup, two-human approvals, Excel and live MCP scenes, prompt-injection resistance, timelocks, payment-velocity refusal, anchor corruption evidence, policy restoration, and cleanup. The scripts never reset the replica or workbooks and never perform Admin or approval actions automatically.

## Build and run locally

```bash
rustup target add wasm32-unknown-unknown
dfx start --clean --background
dfx deploy internet_identity
dfx deploy gate --argument "(principal \"$(dfx identity get-principal)\")"
dfx canister call gate ping
```

Open the dashboard at `http://$(dfx canister id gate).localhost:4943/`. The `internet_identity` canister provides local passkey login; its development CAPTCHA uses `a`.

Create a pending proposal for the dashboard:

```bash
dfx canister call gate propose '(record { kind = variant { PublishPackage = record { registry = "npm"; name = "manifest-demo"; version = "1.0.0"; artifact_hash = "abc123"; provenance = null } }; attestation = variant { Audited }; visibility = variant { Public } })'
```

The default publish policy needs two distinct registered Approver principals. An Admin registers a principal with `dfx canister call gate add_principal '(principal "<principal>", variant { Approver })'`. See [USER_GUIDE.md](USER_GUIDE.md) for complete workflows and operator commands.

Stop the local stack with `dfx stop`.

## Verify

```bash
CARGO_INCREMENTAL=0 cargo test --manifest-path src/gate/Cargo.toml
cargo fmt --manifest-path src/gate/Cargo.toml --check
python3 -m unittest discover -s anchors -v
dfx build
```

For the complete clean host/live invariant proof, stop the running replica and run `scripts/verify-phase1-invariants.sh`; this resets local state.

## Anchors

```bash
python3 anchors/anchor_service.py --storage anchor-data --once
python3 anchors/verify_anchors.py anchor-data
```

The service polls read-only `audit_tail`, anchors new entries hourly, and exports weekly. `--once` forces an immediate anchor/export. Local write-once files simulate immutable storage; client-specific S3 Object Lock configuration remains open.

## Execution outcome companion

The read-only companion shows on-chain proposal state together with off-chain operator outcomes, including errors that intentionally have no audit entry. Approvals remain in the existing canister dashboard.

```bash
GATE_CANISTER_ID=be2us-64aaa-aaaaa-qaabq-cai \
PYTHONDONTWRITEBYTECODE=1 \
python3 adapter/outcome_dashboard.py \
  --outcomes-dir /path/to/.verification/operator-execution
```

Open `http://127.0.0.1:8080`. The service binds only to localhost, accepts GET requests, and does not modify outcome files or call canister update methods. Use `--port` to select a different local port. The outcome directory defaults to `.verification/operator-execution`; set it explicitly when running from another workspace. The Excel adapter records success, timelock, and velocity execution results in this directory. Each proposal includes its latest on-chain event timestamp and, when available, the operator result file's recording timestamp.

## Documentation and deployment status

- [User guide](USER_GUIDE.md)
- [Product requirements](01_PRD.md)
- [Architecture](02_ARCHITECTURE.md)
- [Task evidence](04_TASKS.md)
- [Decision log](05_DECISIONS.md)

Deployment is currently local-only phase-1 infrastructure. Production signing, upgrade-safe stable memory, real execution adapters, and multi-substrate standby are intentionally parked; do not present this build as production-ready.
