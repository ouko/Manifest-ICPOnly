# ARCHITECTURE — Manifest Gate (coding-facing)

## Component map (what exists vs. what we build)

```
CLIENT SYSTEMS          MANIFEST-OPERATED                    THIRD PARTIES
─────────────          ──────────────────────                ─────────────
core banking · CI/CD    [1] EDGE ADAPTERS  ─propose──▶  [2] GATE CANISTER  ──▶ effects
databases · SaaS        (phase 2, stub)    ◀─effect────  (Rust, ic-cdk)         (phase 2)
                                                             │
CLIENT APPROVERS ──approve/reject──▶                        ▼ every event
(passkeys, dashboard)                                [3] AUDIT RAIL (same canister, MVP)
                                                     hash-chained, attested ──▶ verify_chain()
                                                     ──feed──▶ [4] ASSURANCE DESK (external, off-chain)
```

Phase 1 builds **[2] + [3]** in one canister, plus the on-chain dashboard. [1] and real signed effects are phase 2.

## Repo layout (target)

```
manifest-gate/
├── dfx.json
├── Cargo.toml                 # workspace
├── src/
│   └── gate/
│       ├── Cargo.toml         # ic-cdk 0.17, candid 0.10, serde, sha2
│       ├── gate.did
│       └── src/lib.rs
└── frontend/dashboard.html    # same HTML served by http_request
```

## Data model (candid — mirror of gate.did)

- `Role = Admin | Approver | Agent | Auditor`
- `AttestationTier = SelfAsserted | Audited | Mandated`
- `PublicationTier = Public | Committed | AuthorityOnly`
- `ActionKind = Payment{to,amount_e8s,memo} | PublishPackage{registry,name,version,artifact_hash,provenance?} | DataExport{dataset,bytes,destination} | ConfigChange{target,description} | DestructiveOp{target,description} | IncidentReport{severity,summary,details_uri} | Custom{kind,payload}`
- `Action = { kind, attestation, visibility }`
- `Policy = { required_approvals: u32, min_human_approvals: u32, timelock_ns: u64, max_payment_e8s_per_day: u64 }`
- `Proposal = { id, action, requester, approvals: Vec<Principal>, status: Pending|Approved|Executed|Rejected, created_at, execute_after }`
- `AuditEntry = { seq, ts, actor, event, proposal_id?, attestation, visibility, prev_hash, hash }`

Policy tags: `payment | publish | export | critical | incident | custom` (ConfigChange+DestructiveOp → `critical`).

## State

`thread_local! RefCell<State>` — State: `roles: HashMap<Principal,Role>`, `policies: HashMap<String,Policy>`, `proposals: HashMap<u64,Proposal>`, `audit: Vec<AuditEntry>`, `next_id: u64`, `spend_day: u64`, `spend_today_e8s: u64`.

> Phase-4 note: migrate to `ic-stable-structures`; the current heap model loses state on upgrade. Do not "fix" this in phase 1.

## Invariants (tests must enforce)

1. Agents can only `propose` (never approve/reject; never registered as Approver).
2. `execute` re-validates quorum, human minimum, time-lock, velocity — at execution time, not approval time.
3. Every state mutation appends exactly one `AuditEntry`; `hash = sha256(prev_hash ‖ 0x00 ‖ seq ‖ ts ‖ actor ‖ event)` with field separators.
4. `min_human_approvals` counts only approvers whose role ≠ Agent.
5. `DestructiveOp`/`ConfigChange` always use the `critical` policy (default 3-of-3 human, 1h timelock).
6. `verify_chain()` recomputes the full chain from `GENESIS` and returns false on any mismatch.
7. Crypto-agility: signing happens only inside `execute_effect()`. No crypto primitives elsewhere.

## Key flows

**propose** → check registered → assign id → `execute_after = now + policy.timelock_ns` → store → audit(`propose #id`) → return id.
**approve** → caller must be Admin/Approver → no double-approval → push → if policy satisfied → status=Approved → audit.
**execute** → status must be Approved → re-check policy satisfaction → timelock elapsed → payment velocity check (day bucket reset at `time()/86_400e9`) → `execute_effect()` (stub returns description) → status=Executed → audit.
**init(admin)** → roles[admin]=Admin; seed `critical` policy (3/3, 1h); audit `gate_initialized`.

## Dashboard

Single-page HTML served from `http_request`. Uses `@dfinity/agent` + `@dfinity/auth-client` via esm CDN; Internet Identity for login; calls `pending_proposals`, `approve`, `reject`, `audit_tail`, `chain_head`, `verify_chain`. Canister id parsed from hostname (`<id>.localhost:4943` / `.icp0.io`).

## Crypto-agility seam (quantum plan)

All signing behind `execute_effect()` → phase 2 chain-key ECDSA → future threshold-PQC swap. Rail hashing is SHA-256 (quantum-tolerant). Never introduce a second crypto call site.

## Substrate portability (D11) — implementation rules

**Platform isolation.** Code layout:

```
src/gate/src/
├── lib.rs            # canister entry points only (thin)
├── core/             # PURE Rust — zero ICP imports
│   ├── model.rs      # Role, tiers, ActionKind, Action, Policy, Proposal, AuditEntry
│   ├── policy.rs     # policy lookup, satisfied(), velocity accumulator logic
│   ├── rail.rs       # hash chain: append, verify, merkle root over a segment
│   └── transitions.rs# propose/approve/reject/execute state machines
└── platform/
    └── icp.rs        # the ONLY module importing ic_cdk: time, caller, storage,
                      # signing (execute_effect), http serving
```

`core/` must compile and pass `cargo test` on the host with no ICP dependencies — this is the proof of isolation and the acceptance-criteria hook. Four adapter seams: **proposal store, quorum verification, signing (`execute_effect()`), evidence sink.**

**Anchor service (off-chain, phase 1).** Polls `audit_tail`, batches new entries hourly, computes `merkle_root(segment)`, appends a line to the anchor log in client-owned immutable storage (S3 Object Lock default):

```json
{"seq_from": 812, "seq_to": 871, "root": "ab91…", "prev_anchor": "4cf2…", "ts": 1734307200, "substrate": "icp"}
```

Weekly: full rail export (JSON lines, every entry with `substrate` tag). Ships with `verify_anchors.py` that recomputes roots from the export and checks anchor-chain linkage.

**Chain continuity across substrates.** `AuditEntry` gains `substrate: text` (default `"icp"`). On fallback activation, the first entry on the new substrate MUST set `prev_hash` to the last cross-substrate anchor root and its own `substrate` accordingly. `verify_chain()` semantics: verify within-substrate hashing plus cross-substrate anchor linkage. This rule is frozen in phase 1 so a fallback is never blocked by schema change.

**Canton warm standby (phase 2b, trigger-gated).** Scope: `Payment`, `DestructiveOp`, `IncidentReport` only. Kept compiling with quarterly parity runs of the same invariant test suite. **Never dual-run:** one active control plane per client; standby activates only on tripwire (see D11 tripwires) or client mandate.

**Kill-switch drill (phase 2b).** Runbook: freeze ICP backend → activate standby with continuity entry → run scripted propose/approve/execute for the three scoped action kinds → verify chain continuity end-to-end → produce drill report (this document is a sales/insurance artifact).
