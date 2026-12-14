# DECISIONS — Architecture Decision Record

Decisions are final unless a new entry explicitly supersedes them. Format: `Dnn · date · decision · rationale · status`.

## Product / strategy (from the venture corpus — context, not coding tasks)

- D01 · 2026-12-11 · **Sell services, not software.** SLA outcomes (Provable Control, Regulator-Ready Evidence, Recovery Assurance); Manifest operates; client keeps approval keys. · VC services-as-software shift; recurring revenue; services margins with canister economics. · active
- D02 · 2026-12-14 · **One pipeline, two read models — never two apps.** Security = write side, accountability standard = read side of the same event stream. · Evidence must be a byproduct of enforcement; a separate accountability app would be just another self-reported log. · active
- D03 · 2026-12-11 · **Beachhead: mid-tier EU/US banks, payment processors, core-banking vendors.** Tier-1 is phase-4 inbound only. · Procurement reality (DORA third-party risk), user's financial-space credibility. · active
- D04 · 2026-12-14 · **Credit/loan operations is the preferred pilot workflow.** · RBI 2025-26: loan fraud top class (~₹4.75 crore avg/case) — an authorization-layer failure the gate structurally prevents. · active

## Technical

- D05 · 2026-12-11 · **Internet Computer (ICP) as the platform.** Canisters (no servers), chain-key threshold signatures (no stored keys), Internet Identity passkeys, governance-upgradeable crypto. · Earlier infrastructure decision; native fit to zero-standing-privilege model. · active
- D06 · 2026-12-11 · **Rust canister (not Motoko).** · Team/ecosystem depth, Wasm control, candid stability. · active
- D07 · 2026-12-11 · **Single canister for gate + rail in MVP; split rail into dedicated append-only canister later.** · Delivery speed; split is a scale/isolation upgrade, not a design change. · active
- D08 · 2026-12-11 · **Crypto-agility: all signing behind `execute_effect()`; SHA-256 for the rail.** · ICP's current schemes are not post-quantum; single swap point for threshold-PQC later; hashes already quantum-tolerant. · active
- D09 · 2026-12-14 · **Break-glass is a designed feature, not an exception.** Emergency execution with Mandated attestation + full-quorum notify + mandatory post-hoc review. · Without a legitimate fast path, users build illegitimate ones (shadow routes). · active
- D10 · 2026-12-14 · **Agents can never hold the Approver role, enforced in code and tests.** · `min_human_approvals` is meaningless if agents can self-approve. · active
- D11 · 2026-12-14 · **Dual-substrate posture: ICP primary, Canton warm standby, cross-anchored rail.** Platform risk (DFINITY foundation health, ecosystem depth) is managed architecturally: (a) all business logic pure Rust with ICP APIs confined to a `platform/` module behind four seams (proposal store, quorum verification, signing, evidence sink); (b) hourly Merkle-root anchors of rail segments to client-owned immutable storage + weekly export, verifier script included; (c) Canton standby scoped to `Payment`/`DestructiveOp`/`IncidentReport` only, trigger-gated, quarterly parity; (d) chain continuity — first fallback entry carries last anchor as `prev_hash`; (e) annual kill-switch drill as sales/insurance artifact; (f) never dual-run control planes (split-brain). · DFINITY senior turnover/headcount decline and near-ATL token price observed 2026-12 raised platform risk from theoretical to monitorable; the design must survive platform failure, not just promise to. · active
- D12 · 2026-12-14 · **Tripwires activating the Canton build (T25):** further DFINITY executive/security-leadership departures; core commit velocity collapse or stalled security releases for a quarter; declining subnet/node-provider counts or an NNS governance incident affecting application subnets; institutional pilots failing to convert by mid-2027; any event compromising threshold-signature integrity assumptions; OR any client mandate. · Pre-agreed triggers remove emotion from the decision. · active

## Open questions (resolve before the noted task)

- Q1 · Execution adapter authentication model for phase 2 (how external systems verify the canister's threshold signature) — resolve before T20.
- Q2 · Break-glass implementation shape: separate method vs. policy flag — resolve before T08 hardening pass (T12).
- Q3 · Whether `http_request` dashboard stays canister-served or moves to an asset canister at scale — defer to phase 2.
- Q4 · Anchor storage target per client (default S3 Object Lock) and cadence (default hourly) — T15 implements a local directory with append-only anchors and write-once segment/export files as the no-secret default; hourly anchoring and weekly export cadence are implemented. The client-specific S3 Object Lock target remains open.
