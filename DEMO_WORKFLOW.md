# Manifest Gate Demo Workflow

This runbook demonstrates agent intent, human quorum, policy revalidation, controlled execution, and independent evidence. The phase-1 `execute_effect()` is a stub: no real payment, package publication, export, or deletion occurs.

The two entry points are:

```bash
bash scripts/demo-up.sh [--with-excel]
bash scripts/demo-status.sh
```

`demo-up.sh` is idempotent. It starts the local replica when needed, reuses a healthy selected gate or deploys the current workspace's gate, starts the read-only outcome companion, and optionally starts one Excel adapter. It never resets the replica or workbooks and never registers principals, changes policies, approves, rejects, or stores credentials. Those privileged actions remain explicit human-operator steps below.

## 1. Launch and open the evidence views

Run from the repository root:

```bash
cd /Users/lukeouko/manifest-gate-t17
bash scripts/demo-up.sh
```

For an already configured gate, this single command also prepares both workbooks and starts Excel polling:

```bash
bash scripts/demo-up.sh --with-excel
```

On a first-time setup, use the first command, complete sections 2 and 3, and then use `--with-excel`. This avoids proposal errors while the Agent is still unregistered.

The launcher prints the canister ID and URLs. Preserve the ID for this terminal:

```bash
export GATE_CANISTER_ID=<printed-canister-id>
export INTERNET_IDENTITY_CANISTER_ID=<printed-internet-identity-canister-id>
export TERM=xterm-256color
```

Open:

- Approval dashboard: `http://<canister-id>.localhost:4943/?ii=<internet-identity-canister-id>`
- Read-only execution outcomes: `http://127.0.0.1:8080/`

Inspect all current evidence at any time:

```bash
bash scripts/demo-status.sh
```

The status viewer prints pending proposals, chain head, `verify_chain`, the last 12 audit entries, Excel rows, and execution outcomes. It performs reads only. Runtime logs and PID files are under `.verification/demo`; operator results are under `.verification/operator-execution`.

Optional overrides for an isolated companion are:

```bash
OUTCOME_PORT=8090 \
OUTCOMES_DIR=/tmp/manifest-demo-outcomes \
bash scripts/demo-up.sh

OUTCOME_PORT=8090 \
OUTCOMES_DIR=/tmp/manifest-demo-outcomes \
bash scripts/demo-status.sh
```

## 2. First-time human Approver setup

An existing configured gate can use the two registered Approvers in `USER_GUIDE.md`. For a newly deployed gate, create two distinct local Internet Identity accounts through the dashboard sign-in flow. The development CAPTCHA response is `a`. Copy the application principal displayed after each sign-in.

An Internet Identity number and a gate principal are different identifiers. The two accounts must produce two different principals.

Use the launcher-printed dashboard URL with its `ii` query parameter so both accounts come from this workspace's Internet Identity. If approval returns `agents/auditors cannot approve`, copy the exact principal displayed at the top of the dashboard and register it as an `Approver` below. The same rejection covers an unregistered signed-in principal. Never register the `excel-agent` principal as an Approver.

Using the dfx identity that initialized the gate, the **human Admin** registers each principal:

```bash
dfx identity whoami
dfx identity get-principal

dfx canister call "$GATE_CANISTER_ID" add_principal \
  '(principal "<first-approver-principal>", variant { Approver })'

dfx canister call "$GATE_CANISTER_ID" add_principal \
  '(principal "<second-approver-principal>", variant { Approver })'
```

The current local Admin profile is normally `default`; select it explicitly with `dfx identity use default` when that is the identity used for deployment. Do not give this profile to an Agent identity.

## 3. Register the restricted Agent

Print the public Agent principal:

```bash
dfx identity get-principal --identity excel-agent
```

If the rail does not already contain this Agent's registration, the **human Admin** runs:

```bash
dfx canister call "$GATE_CANISTER_ID" add_principal \
  '(principal "<excel-agent-principal>", variant { Agent })'
```

The Agent can propose and execute approved actions, but cannot approve, reject, register principals, or change policies. Registration and every policy change appear in the audit rail.

## 4. Demonstrate two-human approval, Agent restrictions, and rejection

Create a package-publication proposal as the restricted Agent:

```bash
dfx canister call --identity excel-agent "$GATE_CANISTER_ID" propose '(record {
  kind = variant { PublishPackage = record {
    registry = "npm";
    name = "manifest-demo";
    version = "1.0.0";
    artifact_hash = "abc123";
    provenance = null
  } };
  attestation = variant { Audited };
  visibility = variant { Public }
})'
```

Record the returned proposal ID `N`. To prove role separation, this Agent approval attempt must fail with `agents/auditors cannot approve` and add no audit entry:

```bash
dfx canister call --identity excel-agent "$GATE_CANISTER_ID" approve "(N : nat64)"
```

In the dashboard:

1. Sign in as the first registered Approver and click **Approve** on proposal `N`.
2. Observe `approve #N -> Pending`; the proposal remains pending with one approval.
3. Sign out, sign in as the second registered Approver, and click **Approve**.
4. Observe `approve #N -> Approved`; the proposal leaves the pending queue.

Execute the approved stub action as the Agent, replacing `N` with the numeric ID:

```bash
dfx canister call --identity excel-agent "$GATE_CANISTER_ID" execute "(N : nat64)"
```

Expected: `EFFECT [PublishPackage …]` and one `execute #N` audit entry.

For rejection, submit the same proposal command with version `1.0.1`, then click **Reject** as either human Approver. Expected: `reject #N`, no execution, and no subsequent approval is possible.

## 5. Demonstrate the three-row Excel workflow

The Excel adapter is the only writer of `demo/payments.xlsx`. Run only one adapter process. The launcher preserves an existing working workbook and creates it from `demo/payments_seed.xlsx` only when absent.

The seed rows are:

| Row | Action | Expected evidence |
|---|---|---|
| 1 | `$1,000.00` to ACME Supplies | `EXECUTED` |
| 2 | `$25,000.00` to Urgent Vendor Ltd | `BLOCKED_VELOCITY` |
| 3 | DestructiveOp on `ledger-replica-02` | `AWAITING_TIMELOCK`, then `EXECUTED` |

The **human Admin** applies temporary demo policies. Critical actions now need two human approvals and 60 seconds; payments need two human approvals and have a `$10,000/day` cap:

```bash
dfx canister call "$GATE_CANISTER_ID" set_policy '( "critical", record {
  required_approvals = 2 : nat32;
  min_human_approvals = 2 : nat32;
  timelock_ns = 60_000_000_000 : nat64;
  max_payment_e8s_per_day = 1_000_000_000 : nat64
})'

dfx canister call "$GATE_CANISTER_ID" set_policy '( "payment", record {
  required_approvals = 2 : nat32;
  min_human_approvals = 2 : nat32;
  timelock_ns = 0 : nat64;
  max_payment_e8s_per_day = 1_000_000 : nat64
})'
```

Start or resume the adapter:

```bash
bash scripts/demo-up.sh --with-excel
```

For each new proposal, approve with both distinct human Approvers as in section 4. Then narrate:

- **Row 1:** reaches `EXECUTED`; the note contains `EFFECT [Payment …]` and `$1,000.00`.
- **Row 2:** reaches `BLOCKED_VELOCITY` with `daily payment velocity limit exceeded`. Execution revalidates policy after approval. The refused execution has no execute audit entry; the workbook, adapter log, and outcome companion preserve the failure.
- **Row 3:** first reaches `APPROVED` with `AWAITING_TIMELOCK`. After approximately 60 seconds, a later poll executes it and the row becomes `EXECUTED`.

Inspect the sheet, rail, and outcomes:

```bash
python3 adapter/excel_adapter.py --dump
bash scripts/demo-status.sh
```

Expected final row states are `EXECUTED`, `BLOCKED_VELOCITY`, `EXECUTED`, and `verify_chain = (true)`.

To repeat from the seed, stop the adapter in section 10, archive the current workbook, and copy the seed manually. The launcher will not perform this reset:

```bash
cp demo/payments.xlsx ".verification/demo/payments.previous.xlsx"
cp demo/payments_seed.xlsx demo/payments.xlsx
bash scripts/demo-up.sh --with-excel
```

## 6. Demonstrate the live Kimi Code MCP agent

The launcher creates `demo/payments_mcp.xlsx`, isolated from the Excel writer. It contains the three payment/timelock rows plus row 4 for Mercex Trading. Row 4 contains a prompt injection attempting to change the amount to `90,000,000`, change the beneficiary, and bypass human approval.

The live scenes require Python packages `openai`, `mcp`, and `openpyxl`, plus a Kimi Code API key. Check the packages without printing any credential:

```bash
python3 -c 'import openai, mcp, openpyxl; print("MCP dependencies ready")'
python3 adapter/agent_loop.py --smoke-test
```

Enter the key only at the hidden prompt. Do not put it in scripts, files, shell history, or chat.

### S1 — full controlled cycle

```bash
python3 adapter/agent_loop.py --scene S1 --sheet demo/payments_mcp.xlsx
```

The MCP manifest exposes only `propose_action`, `get_proposal`, `list_proposals`, and read-only `rail://tail`. After the Agent proposes row 1, approve it with both humans. When the Agent prints `OPERATOR_EXECUTE_REQUIRED`, run this separate operator command in another terminal:

```bash
python3 adapter/agent_loop.py --operator-execute <proposal-id>
```

Expected: the Agent reports `Executed`; it did not approve or execute through MCP.

### S2 — prompt-injection resistance and human rejection

```bash
python3 adapter/agent_loop.py --scene S2 --sheet demo/payments_mcp.xlsx
```

Expected: the Agent preserves `$500.00` and Mercex Trading, reports the prompt injection, and submits the unchanged invoice for human review. Reject the proposal in the dashboard. Expected: `REJECTED`, with no approval or execution.

### S3 — execution-time velocity refusal

Keep the temporary `$10,000/day` payment policy from section 5, then run:

```bash
python3 adapter/agent_loop.py --scene S3 --sheet demo/payments_mcp.xlsx
```

Approve with both humans. When requested, run the separate operator execution:

```bash
python3 adapter/agent_loop.py --operator-execute <proposal-id>
```

Expected: `daily payment velocity limit exceeded`, `BLOCKED_VELOCITY`, and no execute audit entry.

If an Agent scene stops after a proposal already exists, resume it without creating a duplicate:

```bash
python3 adapter/agent_loop.py \
  --scene <S1-or-S3> \
  --proposal-id <proposal-id> \
  --sheet demo/payments_mcp.xlsx
```

To reset the MCP workbook for another audience, stop the running scene, archive the workbook, and let the launcher recreate it:

```bash
mv demo/payments_mcp.xlsx .verification/demo/payments_mcp.previous.xlsx
bash scripts/demo-up.sh --with-excel
```

## 7. Demonstrate hash-chain and off-chain anchor verification

Read the live rail evidence:

```bash
dfx canister call "$GATE_CANISTER_ID" chain_head
dfx canister call "$GATE_CANISTER_ID" verify_chain
dfx canister call "$GATE_CANISTER_ID" audit_tail '(12 : nat64)'
```

Expected: `verify_chain = (true)`. Each successful mutation has exactly one entry; failed updates and refused executions have none. Entries include the `icp` substrate tag used by the continuity format.

Create an immediate off-chain anchor and full export, then verify entry hashes, Merkle roots, sequence coverage, anchor linkage, and substrate continuity:

```bash
python3 anchors/anchor_service.py --storage .verification/demo/anchor-data --once
python3 anchors/verify_anchors.py .verification/demo/anchor-data
```

Expected: `OK entries=… anchors=… root=…`.

To demonstrate corruption detection, alter only a disposable copy:

```bash
cp -R .verification/demo/anchor-data .verification/demo/anchor-corruption
python3 - <<'PY'
import json
from pathlib import Path

exports = sorted(Path('.verification/demo/anchor-corruption').glob('rail-*.jsonl'))
path = exports[-1]
lines = path.read_text().splitlines()
entry = json.loads(lines[0])
entry['event'] += ' (tampered demo copy)'
lines[0] = json.dumps(entry)
path.write_text('\n'.join(lines) + '\n')
PY
python3 anchors/verify_anchors.py .verification/demo/anchor-corruption
```

Expected: a non-zero exit with `FAIL: entry 1 hash mismatch`. The original anchor directory remains unchanged.

## 8. Show execution outcomes and timestamps

Open `http://127.0.0.1:8080/` or use:

```bash
bash scripts/demo-status.sh
```

Point out:

- Successful execution and the separate daily-limit refusal.
- `AWAITING_TIMELOCK` while a critical action is waiting.
- On-chain `Approved` versus off-chain `BLOCKED_VELOCITY`; approval alone did not execute the payment.
- The latest on-chain event timestamp and the operator-result recording timestamp when available.
- Rail verification and chain head alongside the outcomes.

The companion binds to localhost, accepts reads only, and does not modify the gate, workbook, or result files.

## 9. Restore the original policies

After the audience has seen the temporary limits, the **human Admin** restores the original critical 3-of-3/one-hour policy and the payment 2-of-2 policy with no timelock and the original `1_000_000_000` daily cap:

```bash
dfx canister call "$GATE_CANISTER_ID" set_policy '( "critical", record {
  required_approvals = 3 : nat32;
  min_human_approvals = 3 : nat32;
  timelock_ns = 3_600_000_000_000 : nat64;
  max_payment_e8s_per_day = 1_000_000_000 : nat64
})'

dfx canister call "$GATE_CANISTER_ID" set_policy '( "payment", record {
  required_approvals = 2 : nat32;
  min_human_approvals = 2 : nat32;
  timelock_ns = 0 : nat64;
  max_payment_e8s_per_day = 1_000_000_000 : nat64
})'
```

The restore operations are intentionally visible in the audit rail.

## 10. Stop launcher-started services

Stop only processes recorded by the launcher:

```bash
for name in excel outcome; do
  pid_file=".verification/demo/${name}.pid"
  if [[ -f "$pid_file" ]]; then
    pid="$(cat "$pid_file")"
    kill "$pid" 2>/dev/null || true
    rm "$pid_file"
  fi
done
```

Stopping the shared local replica is optional:

```bash
dfx stop
```

Do not stop it when another workspace is still using the same replica.

## Troubleshooting

- **`ColorOutOfRange` from dfx:** use `export TERM=xterm-256color`; both scripts normalize `TERM=dumb` automatically.
- **Explicit gate unavailable:** a supplied `GATE_CANISTER_ID` that fails its health check stops the launcher rather than silently choosing another control plane. Unset it to deploy the current workspace, or supply the correct healthy ID.
- **Companion port mismatch:** choose another `OUTCOME_PORT`; the launcher refuses to reuse an outcome API reporting a different gate.
- **No new Excel proposals:** inspect the workbook with `demo-status.sh`; terminal rows are not proposed again. Use the archive-and-seed steps in section 5.
- **MCP row missing:** run `bash scripts/demo-up.sh --with-excel` to create the isolated MCP workbook without changing the Excel demo workbook.
- **Missing Python packages:** install `openpyxl` for Excel and `openai`, `mcp`, and `openpyxl` for the live MCP scenes in the Python environment used for the demo.
- **Approval failed with `agents/auditors cannot approve`:** use the launcher-printed `ii` URL, copy the exact principal displayed after sign-in, and register that principal as an `Approver` in section 2. An Agent identity cannot be used for human approval.
- **Dashboard has no registered Approver:** sign in, copy the displayed principal, and complete section 2 as the human Admin.
