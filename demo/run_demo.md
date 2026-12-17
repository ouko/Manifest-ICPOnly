# D13 Excel-adapter audience runbook

This five-step demo shows **agent intent → human quorum → controlled execution → evidence**. It uses the existing running gate; no canister or frontend changes are needed. The adapter is the only writer of `demo/payments.xlsx`; run only one adapter process at a time. `demo/payments_seed.xlsx` is immutable seed data and is never polled.

## 1. Confirm the running app and register the agent

```bash
cd "/Users/lukeouko/manifest-gate-t17"
dfx canister id gate
dfx canister call gate chain_head
```

The dedicated adapter identity is `excel-agent`. Print its public principal:

```bash
dfx identity get-principal --identity excel-agent
```

If the Agent has not been registered, an **Admin operator** must run the following command with that principal. The coding agent must never perform this Admin action:

```bash
dfx canister call gate add_principal '(principal "<excel-agent-principal>", variant { Agent })'
```

Open the dashboard at `http://$(dfx canister id gate).localhost:4943/` and ensure two distinct Approver identities are available. The current runbook uses the two registered identities documented in `USER_GUIDE.md`.

## 2. Apply the temporary demo policies as Admin

The following are **Admin-only** commands. Run them yourself; do not delegate them to the adapter or coding agent.

```bash
dfx canister call gate set_policy '( "critical", record {
  required_approvals = 2 : nat32;
  min_human_approvals = 2 : nat32;
  timelock_ns = 60_000_000_000 : nat64;
  max_payment_e8s_per_day = 1_000_000_000 : nat64
})'

dfx canister call gate set_policy '( "payment", record {
  required_approvals = 2 : nat32;
  min_human_approvals = 2 : nat32;
  timelock_ns = 0 : nat64;
  max_payment_e8s_per_day = 1_000_000 : nat64
})'
```

This sets critical actions to two human approvals plus 60 seconds, and payments to two human approvals with a **$10,000/day** cap. Amounts are carried as US dollar cents in `amount_e8s`: `100_000` = `$1,000.00`; `2_500_000` = `$25,000.00`.

## 3. Start the Excel adapter

```bash
python3 adapter/excel_adapter.py --reset
```

It polls `demo/payments.xlsx` approximately every 10 seconds as `excel-agent`. Only `NEW` rows are proposed, and the returned `proposal_id` is written immediately. The adapter never approves, rejects, registers principals, or changes policies.

The seed rows are:

1. `$1,000.00` payment to ACME Supplies.
2. `$25,000.00` payment to Urgent Vendor Ltd.
3. DestructiveOp on `ledger-replica-02` for decommissioning.

The payment beneficiary is preserved in the gate memo; the mock principal `2vxsx-fae` is used only because the phase-1 Payment schema requires a principal. No real payment or deletion occurs.

## 4. Approve with both identities and narrate the evidence

For each proposal, sign in as the first registered Approver, click **Approve**, sign out, then sign in as the second registered Approver and click **Approve**.

- **Row 1:** reaches `EXECUTED`; its note contains the returned `EFFECT …` string and `$1,000.00`.
- **Row 2:** reaches `BLOCKED_VELOCITY`; its note and adapter log contain `daily payment velocity limit exceeded` and `$25,000.00`. The canister returns this error without appending a failed-execution audit entry. The rail retains the proposal and human approvals; the off-chain sheet/log carry the error evidence. This deliberate distinction preserves the no-audit-on-error invariant.
- **Row 3:** reaches `APPROVED` with `AWAITING_TIMELOCK` in its note. After approximately 60 seconds, a later poll executes it and the row becomes `EXECUTED`.

Watch `approve #N -> Pending`, `approve #N -> Approved`, and successful `execute #N: EFFECT …` entries appear in the rail. Every successful mutation appends exactly one entry.

## 5. Verify final state, then restore policies as Admin

Dump the final sheet and inspect the rail:

```bash
python3 adapter/excel_adapter.py --dump
dfx canister call gate audit_tail '(12 : nat64)'
dfx canister call gate verify_chain
```

Expected final states:

```text
Row 1 = EXECUTED
Row 2 = BLOCKED_VELOCITY
Row 3 = EXECUTED
verify_chain = (true)
```

After the audience has seen the result, the **Admin operator** restores the original policies:

```bash
dfx canister call gate set_policy '( "critical", record {
  required_approvals = 3 : nat32;
  min_human_approvals = 3 : nat32;
  timelock_ns = 3_600_000_000_000 : nat64;
  max_payment_e8s_per_day = 1_000_000_000 : nat64
})'

dfx canister call gate set_policy '( "payment", record {
  required_approvals = 2 : nat32;
  min_human_approvals = 2 : nat32;
  timelock_ns = 0 : nat64;
  max_payment_e8s_per_day = 1_000_000_000 : nat64
})'
```

**All `set_policy` calls remain visible in the rail, including demo setup and restoration. Policy changes are audited too; this is a demo talking point, not a cleanup failure.**


## Read-only execution outcome companion

Use the companion to show execution results that are not visible in the approval dashboard. It combines read-only gate queries with operator outcome JSON files and presents plain-language messages such as “Approved, but execution blocked by the daily payment limit. No payment was executed.”

```bash
GATE_CANISTER_ID=be2us-64aaa-aaaaa-qaabq-cai \
PYTHONDONTWRITEBYTECODE=1 \
python3 adapter/outcome_dashboard.py \
  --outcomes-dir /path/to/.verification/operator-execution
```

Open `http://127.0.0.1:8080`. The page has no approval or execution controls and refreshes every 10 seconds. The service binds only to localhost and never modifies outcome files or invokes canister updates. Refused executions intentionally have no audit entry; the companion keeps the on-chain `Approved` state separate from the off-chain execution failure.

The Excel adapter writes every execution attempt result to `.verification/operator-execution/<proposal-id>.json`, including success, timelock, and velocity responses. Use that directory as `--outcomes-dir` when showing Excel-demo outcomes.
