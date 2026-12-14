# 07 — Kimi Code Execution Guide: /goal mode vs. feature-by-feature

How to drive the Manifest Gate build with Kimi Code. Read `00_README.md` first; this file is the "how to instruct" layer on top of `01_PRD.md` / `02_ARCHITECTURE.md` / `04_TASKS.md`.

---

## Part 1 — Choosing the mechanism

### Rule of thumb

| Use **/goal mode** when… | Use **feature-by-feature** when… |
| --- | --- |
| The end state is crisply verifiable but the path is open (UX, debugging, test-hardening, refactors) | The path itself must be controlled (security invariants, exact API/candid contract, money/quorum logic) |
| Many valid implementations exist and you don't care which | One wrong implementation is a vulnerability |
| The task benefits from autonomous loop: run → observe → fix → re-run | The task has hard sequential dependencies on earlier features |
| Failure is cheap and visible (a screen looks wrong, a test fails) | Failure is silent (a missing re-validation, an off-by-one in quorum) |

### Applied to this build

| Feature | Mode | Why |
| --- | --- | --- |
| F01 Repo scaffold + deploy | Feature | Deterministic; five files, one command |
| F02 Data model + candid | Feature | The contract everything else obeys; must match `gate.did` exactly |
| F03 init + default policies | Feature | Seeds the security defaults; wrong defaults = silent weakness |
| F04 propose | Feature | Entry point for all actions; role rules are invariants |
| F05 approve / reject + quorum | Feature | **The core security property.** Never goal-mode this. |
| F06 execute + time-lock + velocity | Feature | Re-validation at execution time is the anti-race property |
| F07 Audit rail + verify_chain | **/goal** (with a strict spec) | End state is objectively verifiable (chain recomputes, tamper flips to false); multiple valid implementations are acceptable |
| F08 Dashboard + II login | **/goal** | Pure UX/integration; the autonomous run-see-fix loop shines; failure is visible, never silent |
| F09 Hardening pass + test suite | **/goal** | "Make these properties provably true" is exactly what goal mode is for |
| F10 candid final sync | Feature | Mechanical diff check |
| F11 Platform isolation refactor (D11) | Feature | Structural boundary — `core/` vs `platform/` must be exact; sloppy seams defeat the whole purpose |
| F12 Rail anchor service + verifier | **/goal** | Objective end state (roots recompute, corruption detected); off-chain glue, multiple valid implementations |
| F13 Canton warm-standby spike (trigger-gated) | Feature | New language (Daml); precision required; human-reviewed contractor work, agent assists with tests |

---

## Part 2 — Feature-by-feature instructions (paste-ready)

General prefix for **every** feature prompt (paste this header, then the feature block):

```javascript
Read 02_ARCHITECTURE.md and 03_AGENTS.md before coding. Work only on the feature
below. When done, run the verification, paste the essential output, and tick the
matching task in 04_TASKS.md with a one-line evidence note. Do not start the next
feature. If anything conflicts with 05_DECISIONS.md, stop and tell me instead of
coding around it.
```

### F01 — Repo scaffold + deploy (covers T01)

```javascript
Feature: create the repo skeleton and prove it deploys.
- dfx.json (canister "gate", type rust, candid src/gate/gate.did)
- workspace Cargo.toml (resolver 2, release profile lto+opt-level z)
- src/gate/Cargo.toml (crate-type cdylib; ic-cdk 0.17, candid 0.10, serde, sha2 0.10)
- src/gate/src/lib.rs with a single query `fn ping() -> String` returning "gate alive"
- minimal gate.did matching ping
Verify: `dfx start --clean --background && dfx deploy gate && dfx canister call gate ping`
→ returns ("gate alive"). Tick T01.
```

### F02 — Data model + candid contract (covers T02)

```javascript
Feature: implement the full candid data model exactly as specified in
02_ARCHITECTURE.md §"Data model": Role, AttestationTier, PublicationTier,
ActionKind (all 7 variants with the exact field names/types), Action, Policy,
Proposal, AuditEntry, Status. Add `#[cfg(test)] export_candid` using
candid::export_service! writing gate.did.
Include the Policy::Default (required_approvals 2, min_human_approvals 2,
timelock 0, max_payment_e8s_per_day 1_000_000_000) and the kind_tag() mapping
(ConfigChange and DestructiveOp both map to "critical").
Verify: `cargo test` passes and produced gate.did contains all 7 ActionKind
variants. Tick T02.
```

### F03 — init + seeded defaults (covers T03)

```javascript
Feature: implement #[init] fn init(admin: Principal):
- roles[admin] = Admin
- policies["critical"] = Policy { required_approvals: 3, min_human_approvals: 3,
  timelock_ns: 3_600_000_000_000, ..Default::default() }
- policies["publish"] = Policy::default()
- append genesis audit entry "gate_initialized" (attestation Mandated,
  visibility Public, prev_hash "GENESIS")
Implement the shared log_event() helper now: hash = sha256 over
prev_hash‖0x00‖seq‖ts‖actor‖event with 0x00 separators after every field,
hex-encoded. State lives in thread_local RefCell<State> per 02_ARCHITECTURE.md.
Verify: deploy with --argument "(principal \"$(dfx identity get-principal)\")";
`chain_head` != "EMPTY"; `audit_tail (1)` shows gate_initialized. Tick T03.
```

### F04 — propose (covers T04, T05)

```javascript
Feature: implement add_principal (Admin-only), set_policy (Admin-only), and
propose(action) -> nat64:
- propose requires caller to be registered (any role)
- id = next_id++; execute_after = time() + policy_for(kind).timelock_ns
- status Pending; approvals empty
- exactly one audit append per successful call (event strings:
  "propose #<id>: <describe(kind)>", "register_principal <p> as <role>",
  "set_policy <tag> -> quorum <r> (human <h>) timelock <t>ns")
Verify with dfx calls: (1) unregistered principal propose → trap "unregistered
principal"; (2) registered Agent propose → returns id; (3) non-admin
add_principal → trap. Paste outputs. Tick T04, T05.
```

### F05 — approve / reject + quorum (covers T06, T07)

```javascript
Feature: implement approve(id) and reject(id). Hard rules (invariants 1, 2, 4
in 02_ARCHITECTURE.md):
- caller must be Admin or Approver — agents and auditors get
  "agents/auditors cannot approve" / "cannot reject"
- proposal must be Pending; no double approval by the same principal
- after pushing an approval, evaluate satisfied(): total approvals >=
  required_approvals AND count of approvers whose role != Agent >=
  min_human_approvals; if satisfied → status Approved
- exactly one audit append per call ("approve #id -> <status>", "reject #id")
Also add a unit test proving an Agent principal can NEVER be registered as
Approver via add_principal and can never call approve successfully.
Verify: scripted dfx calls covering happy path + all four rejections.
Paste outputs. Tick T06, T07.
```

### F06 — execute + time-lock + velocity (covers T08)

```javascript
Feature: implement execute(id) -> Result<String, String>:
- proposal must be Approved
- RE-VALIDATE at execution time: satisfied() still true (roles may have changed)
- time-lock: time() >= execute_after else error with seconds remaining
- Payment velocity: day = time()/86_400_000_000_000; reset accumulator on day
  change; spend_today + amount > max_payment_e8s_per_day → error
  "daily payment velocity limit exceeded"
- call execute_effect(&action) (stub: returns "EFFECT [<describe>] attestation=…
  visibility=…"), then status = Executed, audit "execute #id: <effect>"
execute_effect is THE crypto seam (D08): add a comment that phase 2 replaces it
with chain-key signing and phase 6 with threshold-PQC — no crypto anywhere else.
Verify: DestructiveOp before timelock → error containing "time-locked";
valid Payment → Ok("EFFECT …"); second large Payment same day → velocity error.
Paste outputs. Tick T08.
```

### F07 — see /goal block below (covers T09)

### F08 — see /goal block below (covers T10, T11)

### F09 — see /goal block below (covers T12, T13 hardening half)

### F10 — candid final sync (covers T13)

```javascript
Feature: regenerate gate.did via cargo test and diff against the checked-in
gate.did. They must be identical. If not, update the checked-in file and
re-verify `dfx build`. Tick T13.
```

### F11 — Platform isolation refactor (covers T14, T16)

```javascript
Feature: refactor into the D11 layout (02_ARCHITECTURE.md §"Substrate
portability"):
- core/model.rs, core/policy.rs, core/rail.rs, core/transitions.rs — pure Rust,
  ZERO ic_cdk imports
- platform/icp.rs — every ic_cdk usage (time, caller, storage, execute_effect,
  http serving); lib.rs becomes thin entry points delegating to core via the
  four seams: proposal store, quorum verification, signing, evidence sink
- add AuditEntry.substrate (text, default "icp") to core/model.rs and gate.did;
  write the chain-continuity rule into 02_ARCHITECTURE.md (first entry on a new
  substrate takes prev_hash = last cross-substrate anchor root)
Verify: `cargo test` passes on host and `grep -r "ic_cdk" src/gate/src/core/`
returns NOTHING; `dfx build` clean; `dfx deploy` + smoke propose/approve/execute
still pass. Tick T14, T16.
```

### F13 — Canton warm-standby spike (covers T25 — TRIGGER-GATED)

```javascript
DO NOT START unless a D12 tripwire has fired or a client mandates it; confirm
with the user first. This spike may be executed with a Daml contractor — the
agent's job is the invariant test suite and continuity checks.
Feature: minimal Canton/Daml implementation of propose/approve/execute for
Payment, DestructiveOp, IncidentReport ONLY, against the frozen schema in
core/model.rs. First entry on activation must carry prev_hash = last anchor
root (continuity rule). Reuse the phase-1 invariant test suite as the parity
harness; all invariants in 02_ARCHITECTURE.md must pass against the standby.
Verify: parity suite passes; continuity entry validates against the exported
ICP rail via verify_anchors.py. Tick T25. Then schedule T26 (kill-switch drill).
```

---

## Part 3 — /goal mode instructions (paste-ready)

Goal-mode prompts must include: the goal, the constraints, the non-goals, the definition of done, and the verification loop. Paste the header line first:

```javascript
/goal Read 01_PRD.md, 02_ARCHITECTURE.md, 03_AGENTS.md first. Constraints:
follow 03_AGENTS.md strictly (no secrets, no new deps without asking, agents
never approve). Non-goals: everything in the PRD non-goals list. Work
autonomously until the definition of done is verified, then tick the tasks in
04_TASKS.md with evidence and stop.
```

### F07 — Audit rail (T09)

```javascript
/goal Implement and prove the hash-chained audit rail.
Goal: every successful update call appends exactly one AuditEntry;
hash = sha256(prev_hash‖0x00‖seq‖ts‖actor‖event) with 0x00 field separators,
hex-encoded; genesis prev_hash = "GENESIS". Queries: audit_tail(n) (chronological
tail), chain_head() (last hash or "EMPTY"), verify_chain() (recompute from
GENESIS, false on any mismatch).
Definition of done: seed 10+ mixed events via dfx calls; verify_chain() returns
(true); then add a temporary test-only method that mutates one stored entry's
event text, call verify_chain() → must return (false); remove the test method
and re-verify (true). Paste all three results. Tick T09.
```

### F08 — Dashboard (T10, T11)

```javascript
/goal Deliver a working on-chain approval dashboard.
Goal: http_request serves a single-page HTML/JS app from the gate canister at
http://<canister-id>.localhost:4943/ with: Internet Identity login (esm CDN
@dfinity/auth-client@2 + @dfinity/agent@2), principal display, pending proposals
list with approve/reject buttons, audit rail tail (last 12), chain head preview,
and verify_chain status indicator. Canister id parsed from hostname. Dark theme,
clean readable layout. Iterate autonomously: render, screenshot or curl, fix,
repeat.
Definition of done: curl returns 200 HTML; browser round-trip — login, see a
pending proposal, approve it, watch it disappear from pending and appear in the
rail — all without console errors. Keep the identical HTML in
frontend/dashboard.html. Tick T10, T11.
```

### F09 — Hardening pass (T12)

```javascript
/goal Make the phase-1 invariants provably true.
Goal: build a test/verification suite proving every invariant in
02_ARCHITECTURE.md §"Invariants": (1) agents only propose; (2) execute
re-validates quorum/human-minimum/timelock/velocity at execution time;
(3) exactly one audit append per successful update, none on trap; (4) human
minimum counts only non-Agent roles; (5) critical tag applies to
ConfigChange+DestructiveOp; (6) verify_chain detects tampering; (7) all signing
behind execute_effect — grep proves no other crypto call site.
Definition of done: each invariant has at least one executable check (dfx call
script or cargo test); all pass from a clean `dfx start --clean`; results pasted
into 04_TASKS.md; then update SESSION_STATE.md per 06_SESSION_PROTOCOL.md.
Tick T12.
```

### F12 — Rail anchor service + verifier (T15)

```javascript
/goal Deliver a working rail anchoring service with a verifier that catches
corruption.
Goal: an off-chain service (any reasonable stack — suggest Python) that polls
the gate canister's audit_tail, batches new entries hourly, computes a Merkle
root per segment, and appends anchor records to an append-only anchor log
(JSON lines, fields per 02_ARCHITECTURE.md §"Substrate portability"), plus a
weekly full rail export where every entry carries its substrate tag. Ship
verify_anchors.py: recomputes every segment root from the export, checks
prev_anchor linkage, exits 0 on success / non-zero on any mismatch.
Constraints: read-only against the canister; no secrets stored anywhere;
storage target defaults to a local directory simulating S3 Object Lock (note
Q4 in 05_DECISIONS.md for the client-specific target).
Definition of done: seed 100+ mixed events; run anchor + export; verifier
exits 0. Then corrupt one entry in the export; verifier MUST exit non-zero.
Restore, re-verify 0, paste both results. Tick T15.
```

---

## Part 4 — Operating rhythm

1. **One feature per session where possible.** F01–F06 are short; F07–F09 each deserve their own session.
2. **Order is fixed — run the ladder top to bottom:**

| Step | Do | Mode | One-line reason it's here |
| --- | --- | --- | --- |
| 1 | F01 — repo scaffold | Feature | Nothing exists yet |
| 2 | F02 — data model + candid | Feature | The contract everything else obeys |
| 3 | F03 — init + seeded defaults | Feature | Seeds the security defaults |
| 4 | F04 — propose | Feature | Entry point for all actions |
| 5 | F05 — approve/reject + quorum | Feature | **The core security property** |
| 6 | F06 — execute + time-lock + velocity | Feature | Completes the security core |
| 7 | F11 — platform isolation refactor | Feature | Reshapes the code you just wrote — must land **now**, before anything new is built on top of it |
| 8 | F07 — audit rail + verify_chain | **/goal** | Provable end state; rail already has entries from F03–F06 to chew on |
| 9 | F08 — dashboard | **/goal** | Needs proposals (F04) and the rail (F07) to display anything |
| 10 | F12 — anchor service + verifier | **/goal** | Needs the rail (F07) and the substrate tags (F11) |
| 11 | F10 — candid final sync | Feature | Mechanical diff check, run once everything that touches `gate.did` is done |
| 12 | F09 — hardening pass | **/goal** | **Always last** — it re-proves every invariant against the finished, refactored code |

**Three rules to remember:** (a) steps 1–6 are untouchable order — never reorder, skip, or goal-mode them; a silent mistake there is a vulnerability. (b) F11 deliberately jumps the queue at step 7 — it's a refactor of the exact code from steps 1–6; doing it later means re-doing F07–F12 on rearranged code. (c) F09 is the exam, so it goes last.

**F13 (Canton) is not on the ladder.** It stays parked until a D12 tripwire fires or a client mandates it — confirm with the user before starting, always.
3. **After each feature:** the agent ticks tasks with evidence; you skim the evidence, not the code — that's what the verification commands are for.
4. **Compression discipline:** after F06 and after F09, instruct: *"Compression Warning — snapshot SESSION_STATE.md now"* even if no warning fired.
5. **If the agent proposes a design change:** it goes in `05_DECISIONS.md` as a proposed entry and waits for your approval — never straight into code (D-series discipline).