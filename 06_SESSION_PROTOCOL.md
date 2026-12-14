# SESSION PROTOCOL — Compression Warning SOP

Kimi Code automatically compresses/summarizes conversation context at ~80% usage. When that happens, anything not written to a file is at risk of being lost or distorted. This protocol is how we never lose state.

## The contract

**Files are memory. Chat is scratch.** If it isn't in `04_TASKS.md`, `05_DECISIONS.md`, or `SESSION_STATE.md`, it did not happen.

## Compression Warning — trigger conditions (any of)

- You (the agent) notice a system message indicating context was summarized/compressed.
- The user types **"Compression Warning"**.
- You estimate you're past ~70% of usable context (long session, many files read, large outputs).

## When triggered — stop and snapshot (before any further coding)

Write/overwrite `SESSION_STATE.md` with exactly this structure:

```markdown
# SESSION STATE — <YYYY-MM-DD HH:mm>
## Goal (one line)
## Done (task IDs + one-line evidence)
## In flight (task ID + precisely where: file, function, what compiles, what doesn't)
## Next (the next 1–3 actions, in order)
## Blockers / open questions
## Key commands and paths used this session
## Uncommitted decisions to record in 05_DECISIONS.md
```

Then reply with: `STATE SAVED — safe to continue or start a new session.`

## Session start (new or continued)

1. Read `00_README.md` and all numbered docs, plus `SESSION_STATE.md` if present.
2. Produce the five-line summary (goal / done / next / current task / blockers).
3. If `SESSION_STATE.md` and `04_TASKS.md` disagree, **TASKS wins**; note the discrepancy and fix TASKS from verification, not memory.

## During normal work

- Update `04_TASKS.md` the moment a task verifies — never batch status updates to end of session.
- After every ~5 tasks or major milestone, refresh `SESSION_STATE.md` even without a warning.
- Keep answers short near the end of long sessions; prioritize state writes over prose.

## What never goes in files

Secrets, credentials, personal data beyond what's needed. (The system's whole premise: no secrets at rest.)
