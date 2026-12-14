# PRD — Manifest Gate (Phase 1: Control Plane + Evidence Plane MVP)

## One-liner

A zero-standing-privilege policy gate + hash-chained audit rail, deployed as Rust canisters on the Internet Computer, operated as the delivery infrastructure for the Manifest Assurance service.

## Problem

Consequential enterprise actions (payments, publishes, exports, config changes, destructive ops, incident filings) are authorized by stealable secrets and executed at machine speed — increasingly by AI agents. 2026 evidence: 82% of attacks malware-free (credential-driven); 27-second fastest breakout; LiteLLM/ChainDrop token-theft supply-chain waves; JadePuffer unilateral AI destruction; RBI reporting ₹480bn fraud with loan fraud (an authorization-layer failure) as top class.

## Product (this phase)

A single Rust canister (`gate`) providing:

1. **Proposals** — any registered principal (human or agent) can `propose(Action)`. Agents can *only* propose.
2. **Quorum approval** — `approve`/`reject` restricted to Admin/Approver roles; agents can never approve.
3. **Policy engine** — per-action-kind policies: `required_approvals`, `min_human_approvals`, `timelock_ns`, `max_payment_e8s_per_day`.
4. **Execution** — `execute` re-validates everything at execution time (quorum, human minimum, time-lock, velocity). `execute_effect()` is a stub seam for later chain-key signing.
5. **Audit rail** — every mutation appends a hash-chained `AuditEntry` (SHA-256 over prev_hash + seq + ts + actor + event) carrying Manifest attestation (`SelfAsserted`/`Audited`/`Mandated`) and publication (`Public`/`Committed`/`AuthorityOnly`) tiers. Queries: `audit_tail`, `chain_head`, `verify_chain`.
6. **On-chain dashboard** — `http_request` serves a passkey-login HTML/JS dashboard (list pending, approve/reject, rail tail, chain status).

## Action kinds (schema)

`Payment`, `PublishPackage`, `DataExport`, `ConfigChange`, `DestructiveOp`, `IncidentReport`, `Custom`. `ConfigChange`/`DestructiveOp` share the `"critical"` policy tag.

## Acceptance criteria (Phase 1)

- [ ] `dfx deploy` succeeds locally; `init` sets deployer as Admin; default policies seeded (`critical` = 3-of-3 human + 1h timelock).
- [ ] An Agent principal can propose but cannot approve/reject/execute-unapproved (verified by calls).
- [ ] A proposal with fewer than `min_human_approvals` cannot execute even if total quorum met.
- [ ] `DestructiveOp` execute before timelock expiry returns error; after expiry succeeds.
- [ ] Payment velocity limit blocks same-day spend above policy cap.
- [ ] `verify_chain()` returns `true` after ≥10 mixed events; tampering with a stored entry (test hook) flips it to `false`.
- [ ] Dashboard loads at `http://<canister>.localhost:4943/`, II login works, approve/reject round-trip updates rail.
- [ ] `cargo test` (host, no ICP) exercises policy engine, quorum, and rail hashing — proving platform isolation.
- [ ] Anchor service produces an hourly root file and the verifier script recomputes it successfully from a rail export; export contains the `substrate` tag on every entry.

## Explicit non-goals (Phase 1)

- Real chain-key ECDSA signing of outcalls (stub only — phase 2)
- vetKeys-encrypted data vault (phase 3)
- Stable-memory migration (`ic-stable-structures`) and certified rail head (phase 4 hardening)
- Multi-canister split (rail as separate append-only canister)
- Regulator export formats (Art. 73/DORA templates — phase 5)
- **Canton warm-standby implementation** (phase 2b — build only on tripwire or client mandate; scope: `Payment`, `DestructiveOp`, `IncidentReport` only)
- **Kill-switch drill** (phase 2b — runbook + first execution after the standby exists)

## Portability requirements (dual-substrate posture — decision D11)

Platform dependency is a tracked product risk (DFINITY foundation health, ecosystem depth). Phase 1 must be built so the platform can be swapped without rebuilding the product:

1. **Platform isolation.** All ICP API calls live in a thin platform module; business logic (policy engine, quorum evaluation, rail hashing, state transitions) is pure Rust, testable on the host with `cargo test`, and contains zero ICP imports. Four adapter seams only: proposal store, quorum verification, signing (`execute_effect()`), evidence sink.
2. **Rail anchoring service (off-chain component).** Computes an hourly Merkle root over new rail entries and writes it to client-controlled immutable storage (default: S3 Object Lock), plus a weekly full export. A verifier script recomputes anchors from the export and must pass.
3. **Chain-continuity format.** Every rail entry carries a `substrate` tag; on any future platform activation, the first entry on the new substrate MUST carry `prev_hash` equal to the last cross-substrate anchor. The format is frozen in phase 1 so the fallback is never blocked by a schema change.
4. **Single active control plane.** Never run two live gate backends for one client (split-brain authority). The fallback is warm standby, activated only by tripwire or client mandate.

## Users

- **Client approvers** (humans, passkeys) — approve/reject; must never handle keys or commands.
- **Agents** (AI/CI principals) — propose only.
- **Assurance Desk** (Manifest operators) — monitor rail, tune policy via admin calls.
- **Auditors/regulators** — read-only verification (`verify_chain`, `chain_head`, `audit_tail`).
