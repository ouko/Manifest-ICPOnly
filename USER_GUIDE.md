# Manifest Gate — Phase 1 User Guide

## 1. What you are testing

Manifest Gate is a **policy gate for consequential actions**. A person or AI agent proposes an action; the action cannot execute until its approval quorum, human minimum, time-lock, and spending rules are satisfied. Every successful mutation creates an entry in a hash-chained audit rail.

The main properties to test are:

1. Agents can propose but cannot approve, reject, or administer the gate.
2. Approvals require the configured number of distinct principals.
3. The human minimum cannot be satisfied by Agent roles.
4. Execution checks policy again—approval alone is not enough.
5. Critical changes and destructive operations use the `critical` policy.
6. Payments cannot exceed the daily policy limit.
7. The audit rail detects altered history.
8. Off-chain anchors provide independently verifiable evidence.

**Phase 1 does not perform real payments, package publishes, exports, or deletions.** `execute_effect()` returns a descriptive `EFFECT …` string as a signing seam for a later phase.

## 2. Current local application

Dashboard:

**http://be2us-64aaa-aaaaa-qaabq-cai.localhost:4943/**

Local Internet Identity:

**http://bkyz2-fmaaa-aaaaa-qaaaq-cai.localhost:4943/**

Current state after the guided setup:

- Proposal `#0` (`npm/manifest-demo@1.0.0`) is approved.
- There are no pending proposals.
- `verify_chain()` returns `true`.
- Two dashboard identities are registered as Approvers:
  - `2iffq-wfzo2-ygakf-nj7ho-puiir-mwvpb-bhi77-plkjx-vihyb-tcft2-pae`
  - `esf2e-43zda-fuxid-prjbk-xorhi-jazlr-bg3yq-xcj4y-ljccv-x3ppw-bqe`

An **Internet Identity number** and a **principal** are different identifiers. II uses a number such as `10000` to select an account; the gate sees a principal derived for this application. A new II identity produces a different principal, which is exactly what the two-approver test needs.

If the local II development CAPTCHA appears, enter **`a`**.

### Verified prerequisites

The following prerequisites have been checked against the running local application:

- **Live gate:** `dfx canister id gate` returns `be2us-64aaa-aaaaa-qaabq-cai`; `chain_head` returns a non-empty hash and `verify_chain()` returns `true`.
- **Two Approver identities:** the two registered II principals listed above are available for the default two-approval payment policy.
- **Python and openpyxl:** Python `3.14.4` and openpyxl `3.1.5` are installed and import successfully. If openpyxl is absent on another machine, install it with `python3 -m pip install openpyxl`.
- **Admin identity:** the existing dfx `default` profile matches the principal that initialized the gate.

### Admin login and operator access

There is **no Admin password and no separate browser Admin login** in phase 1. Admin operations use your existing local dfx identity. The dashboard does not currently expose principal registration or policy editing controls.

Select and confirm the Admin profile:

```bash
dfx identity use default
dfx identity whoami
dfx identity get-principal
```

Expected identity name and Admin principal:

```text
default
gmt57-u5wfx-5oyzu-phkmo-d2s7y-egcwg-uijjk-u2bvu-66rwq-drram-tqe
```

The principal is a public identifier, not a password. The identity's private key is not included in this guide and must never be copied into source code, documents, or chat. Admin operations such as `add_principal` and `set_policy` should be run deliberately by the operator at the relevant workflow step; do not grant Admin authority to an Agent identity or coding agent.

## 3. Roles and policies

| Role | Can propose | Can approve/reject | Can register principals or change policy |
|---|---:|---:|---:|
| Admin | Yes | Yes | Yes |
| Approver | Yes | Yes | No |
| Agent | Yes | No | No |
| Auditor | Yes | No | No |
| Unregistered principal | No | No | No |

Default non-critical policies require **2 total approvals and 2 human approvals**. The `critical` policy requires **3 human approvals and a one-hour time-lock**.

Payment policies also carry a daily amount limit. Amounts use `e8s` units; the default cap is `1_000_000_000` e8s per day.

| Action kind | Policy tag | Default behavior |
|---|---|---|
| Payment | `payment` | 2 human approvals + daily velocity limit |
| PublishPackage | `publish` | 2 human approvals |
| DataExport | `export` | 2 human approvals |
| ConfigChange | `critical` | 3 human approvals + 1 hour |
| DestructiveOp | `critical` | 3 human approvals + 1 hour |
| IncidentReport | `incident` | 2 human approvals |
| Custom | `custom` | 2 human approvals |

## 4. Dashboard tour

### Public/read-only state

Before login, the dashboard still shows:

- **Chain head** — the latest audit hash.
- **Rail integrity** — `Verified` when the complete hash chain recomputes correctly.
- **Pending proposals** — proposals awaiting a decision.
- **Audit rail** — the most recent 12 entries, newest first.

### Sign in

1. Click **Sign in with Internet Identity**.
2. Create or choose a local II identity.
3. Complete the passkey and development CAPTCHA flow.
4. After the popup closes, the dashboard displays the principal for that session.
5. Only an Admin can register that principal as an Approver.

Signing in alone never approves a proposal.

### Pending proposal cards

Each card shows:

- Proposal ID and action kind.
- Action-specific details.
- Requester principal.
- Number of approvals already recorded.

Available controls:

- **Approve** — records the current principal's approval.
- **Reject** — rejects a still-pending proposal.
- **Approved by you** — prevents the same principal from approving twice.
- **Refresh** — re-reads proposals, rail, head, and integrity status.
- **Sign out** — ends the current dashboard session without altering the rail.

For the default two-approver policy:

1. The first approval produces `approve #N -> Pending`.
2. The proposal remains visible with one approval.
3. Sign out and sign in with the second registered identity.
4. The second approval produces `approve #N -> Approved`.
5. The proposal disappears from the pending list and remains visible in the rail.

A proposal cannot be approved after it has been rejected, executed, or already approved.

## 5. Guided hands-on workflows

Run commands from the project directory:

```bash
cd "/Users/lukeouko/Desktop/Kimi_Agent_Secure AI Architecture with ICP/manifest-kimi-code"
export TERM=xterm-256color
```

### A. Create and approve a package publication

Create a proposal:

```bash
dfx canister call gate propose '(record {
  kind = variant { PublishPackage = record {
    registry = "npm";
    name = "my-test-package";
    version = "1.0.0";
    artifact_hash = "abc123";
    provenance = null
  } };
  attestation = variant { Audited };
  visibility = variant { Public }
})'
```

The returned number is the proposal ID. Refresh the dashboard and approve it with both registered identities.

Expected result:

- First approval: proposal remains pending.
- Second approval: proposal becomes approved and leaves the pending queue.
- Both decisions appear in the audit rail.

### B. Reject a proposal

Create another proposal using the command above, then click **Reject** instead of Approve.

Expected result:

- The proposal disappears from pending.
- The rail contains `reject #N`.
- No execution is possible after rejection.

### C. Execute an approved action

Execution is currently a command-line operation, not a dashboard button:

```bash
dfx canister call gate execute '(N : nat64)'
```

Replace `N` with the approved proposal ID. A valid result looks like:

```text
Ok = "EFFECT [PublishPackage …] attestation=Audited visibility=Public"
```

The rail then contains `execute #N: EFFECT …`. This proves the execution transition and its evidence; it does not publish a real package in phase 1.

Execution re-checks current roles, quorum, human minimum, time-lock, and payment velocity. If any check now fails, execution returns an error and appends no audit entry.

### D. Test a critical action

`ConfigChange` and `DestructiveOp` both use the `critical` policy. The current two dashboard Approvers are not enough: a third human principal must be registered first.

Example destructive proposal:

```bash
dfx canister call gate propose '(record {
  kind = variant { DestructiveOp = record {
    target = "test-database";
    description = "Demonstrate the critical policy"
  } };
  attestation = variant { Mandated };
  visibility = variant { AuthorityOnly }
})'
```

After three distinct human approvals, immediate execution must fail with a `time-locked` error. Execution becomes valid only after `execute_after`.

### E. Test payment velocity

Create a payment proposal:

```bash
dfx canister call gate propose '(record {
  kind = variant { Payment = record {
    to = principal "2vxsx-fae";
    amount_e8s = 1000 : nat64;
    memo = "Policy test"
  } };
  attestation = variant { Audited };
  visibility = variant { Committed }
})'
```

After approval, `execute` applies the current day's payment accumulator. If a payment would exceed `max_payment_e8s_per_day`, it returns `daily payment velocity limit exceeded` and does not alter the rail or spending accumulator. The accumulator resets when the UTC day bucket changes.

### F. Test Agent restrictions

An Admin can register an Agent:

```bash
dfx canister call gate add_principal '(principal "<agent-principal>", variant { Agent })'
```

That Agent can submit proposals but receives errors for approval, rejection, principal registration, and policy changes. A principal already registered as Agent cannot be promoted to Approver through `add_principal`.

## 6. Audit and query commands

Pending proposals:

```bash
dfx canister call gate pending_proposals
```

Latest 12 audit entries:

```bash
dfx canister call gate audit_tail '(12 : nat64)'
```

Current chain head:

```bash
dfx canister call gate chain_head
```

Verify the complete chain from `GENESIS`:

```bash
dfx canister call gate verify_chain
```

`true` means sequence numbers, previous hashes, and each SHA-256 entry hash match. Any tested alteration makes verification return `false`.

## 7. Off-chain anchors and exports

The anchor service is read-only against the gate. It stores no credentials or private keys.

Run continuously:

```bash
python3 anchors/anchor_service.py --storage anchor-data
```

It polls `audit_tail`, anchors new entries hourly, and writes a full JSON-lines export weekly. Local storage uses an append-only anchor log and write-once segment/export files to simulate immutable object storage. The client-specific S3 Object Lock target remains an open deployment choice.

For an immediate anchor and export:

```bash
python3 anchors/anchor_service.py --storage anchor-data --once
```

Verify the latest export:

```bash
python3 anchors/verify_anchors.py anchor-data
```

Expected success:

```text
OK entries=… anchors=… root=…
```

The verifier checks entry hashes, Merkle roots, anchor linkage, sequence coverage, substrate tags, and cross-substrate continuity. Corruption produces a non-zero exit status.

## 8. Run the verification suites

Rust policy, role, execution, rail, Candid, and HTTP tests:

```bash
export PATH="$HOME/.cargo/bin:$PATH"
CARGO_INCREMENTAL=0 cargo test --manifest-path src/gate/Cargo.toml
```

Anchor tests:

```bash
python3 -m unittest discover -s anchors -v
```

Complete clean host/live invariant proof:

```bash
scripts/verify-phase1-invariants.sh
```

The last command starts a **clean** local replica, so use it only when you are ready to reset the current demo state. Stop any already-running local replica first.

## 9. Troubleshooting

- **`agents/auditors cannot approve`** — the caller is not currently an Admin or Approver. The message also covers unregistered principals. Register the displayed II principal as an Approver.
- **`already approved`** — the same principal cannot approve a proposal twice. Use the second identity.
- **`proposal not pending`** — it was approved, rejected, or executed already.
- **`quorum no longer satisfied`** — roles or policy changed after approval; execution revalidates the current state.
- **`time-locked: … seconds remaining`** — the critical action's one-hour delay has not elapsed.
- **`daily payment velocity limit exceeded`** — the payment would exceed the current daily cap.
- **No pending proposals** — create a proposal with a `dfx canister call gate propose …` command above.
- **Dashboard shows stale state** — click **Refresh**.

## 10. Deliberately not included in phase 1

- Real chain-key ECDSA signing or external effects.
- vetKeys-encrypted vaults.
- Stable-memory migration and certified rail heads.
- Multiple gate canisters or simultaneous active control planes.
- Regulator-specific export templates.
- Canton warm standby and kill-switch drills.

These are parked later-phase items, not missing dashboard controls.
