# AGENTS.md — Rules for the coding agent (Kimi Code)

These rules are always in effect. If a later instruction conflicts with them, stop and ask.

## Scope discipline

1. Work only on the **current task** in `04_TASKS.md`. Do not refactor adjacent code, add unrequested features, or "improve" things outside the task.
2. Non-goals in `01_PRD.md` are hard boundaries. Do not implement phase 2–5 items (real chain-key signing, vetKeys, stable memory, multi-canister, export templates) unless a task explicitly says so.
3. If you believe a design decision is wrong, **do not code around it** — write a proposed entry in `05_DECISIONS.md` and flag it to the user.

## Code conventions

- Rust edition 2021; `ic-cdk = "0.17"`, `candid = "0.10"`, `serde`, `sha2 = "0.10"`. No new dependencies without asking (list them in the task notes first).
- No `unwrap()`/`expect()` in canister call paths that can be reached by external callers — return `Result<_, String>` with human-readable errors. `assert!` only for authorization guards with a clear message.
- Every public `#[update]` method must end with exactly one audit append on success. No silent mutations.
- Keep `execute_effect()` as the only signing seam. Stub returns a descriptive string; it must remain the single crypto call site.
- **Platform isolation (D11):** all `ic_cdk`/ICP imports live only in `src/gate/src/platform/`. Everything under `core/` is pure Rust and must pass `cargo test` on the host. If you need an ICP API inside `core/`, you're doing it wrong — move it behind a seam.
- **Rail format is frozen:** changes to the `AuditEntry` schema or hashing rules require a new entry in `05_DECISIONS.md` approved by the user first — the cross-substrate fallback depends on this format.
- Candid is the contract: after changing any public type or method, regenerate and update `gate.did` (`cargo test export_candid`).
- Comments: explain *why* (invariants, threat model), not *what*. Tag deferred work with `// PHASE-N:` comments, never `TODO` without a phase.

## Security rules (non-negotiable)

- Never store, log, or accept private keys, tokens, or secrets — the entire point of the system. If a task seems to require one, it is a design smell: stop and ask.
- Agents (role = Agent) must have no path to `approve`, `reject`, or policy changes. Write a test proving it.
- `execute()` must re-validate everything; never trust that a prior approval is still valid.
- Time-locks and velocity limits are enforced in canister code, never in the dashboard.
- **One active control plane per client.** Never create configuration, code paths, or deployments that run two live gate backends simultaneously — split-brain authority is the failure mode the product exists to prevent. Standby substrates stay dormant until a D11 tripwire or client mandate.

## Verification discipline

- Every task in `04_TASKS.md` has a verification command. Run it. Paste the essential output into the task entry when ticking it off.
- Build loop: `dfx build` (or `cargo check --target wasm32-unknown-unknown` during iteration) must pass before any task is marked done.
- If verification fails and you change code to make it pass, re-run from clean state. Do not tick `[x]` on a flaky pass.

## Housekeeping

- Update `04_TASKS.md` status and `SESSION_STATE.md` per `06_SESSION_PROTOCOL.md` — these writes are part of "done", not optional extras.
- Keep commit-sized changes small and named after the task (e.g., `task-03: policy engine + defaults`).

## Commands (local)

```bash
dfx start --clean --background
dfx deploy gate --argument "(principal \"$(dfx identity get-principal)\")"
dfx canister call gate <method> '(<args>)'
cargo test --manifest-path src/gate/Cargo.toml   # candid export + unit tests
```
