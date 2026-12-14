# Kimi Code Vibe-Coding Pack — Manifest Assurance Platform

Read this file first at the start of **every** Kimi Code session. It is the map; the other files are the territory.

## File inventory

| File | Purpose | When the agent reads it |
|---|---|---|
| `01_PRD.md` | What we're building and why; scope and non-goals | Session start |
| `02_ARCHITECTURE.md` | How it's built: components, data model, invariants | Session start |
| `03_AGENTS.md` | Rules the coding agent must follow (conventions, boundaries, commands) | Always in effect |
| `04_TASKS.md` | The build checklist with status — **the progress source of truth** | Session start + updated continuously |
| `05_DECISIONS.md` | ADR log — decisions already made; do not relitigate | When about to change a design choice |
| `06_SESSION_PROTOCOL.md` | Compression Warning protocol for long sessions | At ~70% context, and at session start |
| `07_KIMI_CODE_EXECUTION_GUIDE.md` | Feature-by-feature vs. /goal mode playbook with paste-ready instructions | When starting any feature |
| `SESSION_STATE.md` | Live snapshot of where we are (created/updated per protocol) | Session start (if exists) |

## Golden rules

1. **The documents are the memory, not the chat.** Kimi Code compresses context automatically (~80%). Anything that matters must be written into these files *before* it is needed.
2. **`04_TASKS.md` is the single source of truth for progress.** Mark items `[x]` the moment they are verifiably done — never from memory, only after running the verification step attached to the task.
3. **One task at a time.** Complete, verify, tick off, then move on. Do not batch across tasks.
4. **If a design change is needed, stop and write it into `05_DECISIONS.md` first**, with the reason. Code never diverges from decisions silently.
5. **When the Compression Warning fires (see `06_SESSION_PROTOCOL.md`), stop coding mid-thought and snapshot.** A clean handoff beats a finished function that gets lost.

## Session start ritual (paste into Kimi Code)

```
Read 00_README.md, 01_PRD.md, 02_ARCHITECTURE.md, 03_AGENTS.md, 04_TASKS.md,
05_DECISIONS.md, and SESSION_STATE.md if it exists. Summarize in five lines:
the goal, what's done, what's next, which task you're starting, and any
blockers noted. Then begin that task only.
```

## Project reference

- Working name: **Manifest Gate** (control plane + evidence plane canisters)
- Stack: Rust canisters on the Internet Computer (`dfx`, `ic-cdk` 0.17, candid, sha2), on-chain HTML/JS dashboard
- Reference source: the scaffold in `Manifest Gate — Code Scaffold.md` (repo root of the full corpus)
