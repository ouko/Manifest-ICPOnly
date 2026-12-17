# Execution Outcome Companion Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a read-only off-chain API and companion dashboard that explains execution outcomes without changing canister or audit behavior.

**Architecture:** A Python-standard-library HTTP service reads proposal state through dfx queries and operator results from numeric JSON files, then serves one JSON endpoint and one static HTML page. On-chain status and off-chain outcome remain separate fields. The existing canister dashboard remains the approval interface.

**Tech Stack:** Python 3 standard library (`unittest`, `http.server`, `subprocess`, `json`), dfx 0.15.1, static HTML/CSS/JavaScript.

## Global Constraints

- Do not change canister Rust code, `gate.did`, `core/`, `platform/`, or existing `frontend/dashboard.html`.
- Do not add dependencies or modify dependency manifests.
- Bind only to `127.0.0.1`; accept only GET; return 404 for unknown paths and 405 for non-GET methods.
- Never write operator outcomes or invoke canister update methods.
- Use `GATE_CANISTER_ID`, defaulting to `be2us-64aaa-aaaaa-qaabq-cai`, and provide `TERM=xterm-256color` to dfx.
- Raw Candid must not appear in the primary UI.
- Run implementation steps in `/Users/lukeouko/manifest-gate-t17` unless a fresh-clone step specifies another directory.
- Commit and push commands are for explicitly authorized execution only.

---

### Task 1: Outcome normalization and proposal merging

**Files:**
- Create: `adapter/outcome_dashboard.py`
- Create: `adapter/test_outcome_dashboard.py`

**Interfaces:**
- Consumes: Parsed audit-entry dictionaries from `anchors/anchor_service.py::parse_dfx_output` and operator files containing `{"proposal_id": int, "result": str}`.
- Produces: `interpret_result(onchain_status: str, result: str | None) -> tuple[str, str]`; `merge_proposals(entries: list[dict], results: dict[int, str]) -> list[dict]`; `load_results(directory: Path) -> tuple[dict[int, str], list[str]]`.

- [ ] **Step 1: Write failing normalization tests**

```python
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from outcome_dashboard import interpret_result, merge_proposals

class OutcomeTests(unittest.TestCase):
    def test_velocity_is_human_readable(self):
        status, message = interpret_result("Approved", 'variant { Err = "daily payment velocity limit exceeded" }')
        self.assertEqual(status, "BLOCKED_VELOCITY")
        self.assertEqual(message, "Approved, but execution blocked by the daily payment limit. No payment was executed.")

    def test_timelock_preserves_remaining_seconds(self):
        status, message = interpret_result("Approved", 'time-locked: 9 seconds remaining')
        self.assertEqual(status, "AWAITING_TIMELOCK")
        self.assertIn("9 seconds", message)

    def test_merged_payment_keeps_state_separate(self):
        entries = [
            {"proposal_id": [10], "event": 'propose #10: Payment { amount_e8s: 2500000, memo: "Urgent Vendor Ltd | urgent invoice" }', "seq": 47},
            {"proposal_id": [10], "event": "approve #10 -> Approved", "seq": 49},
        ]
        rows = merge_proposals(entries, {10: "daily payment velocity limit exceeded"})
        self.assertEqual(rows[0]["onchain_status"], "Approved")
        self.assertEqual(rows[0]["outcome_status"], "BLOCKED_VELOCITY")
        self.assertEqual(rows[0]["summary"], "$25,000.00 to Urgent Vendor Ltd")

if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run the tests and confirm the module is missing**

Run: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest adapter/test_outcome_dashboard.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'outcome_dashboard'` because the test adds `adapter/` to `sys.path` and the module does not yet exist.

- [ ] **Step 3: Implement normalization and merging**

Add these exact public functions to `adapter/outcome_dashboard.py`:

```python
import json
import re
from pathlib import Path

def dollars(amount):
    return f"${amount / 100:,.2f}"

def interpret_result(onchain_status, result=None):
    if onchain_status == "Executed":
        return "EXECUTED", "Executed successfully."
    if onchain_status == "Rejected":
        return "REJECTED", "Rejected by a human reviewer. No action was executed."
    if result:
        if "daily payment velocity limit exceeded" in result:
            return "BLOCKED_VELOCITY", "Approved, but execution blocked by the daily payment limit. No payment was executed."
        if "time-locked" in result:
            match = re.search(r"time-locked: (\d+) seconds remaining", result)
            suffix = f" About {match.group(1)} seconds remain." if match else ""
            return "AWAITING_TIMELOCK", "Approved and waiting for the timelock." + suffix
        if "quorum no longer satisfied" in result:
            return "BLOCKED_QUORUM", "Approved, but execution was refused because quorum is no longer satisfied."
        if "Err" in result or "exceeded" in result or "error" in result.lower():
            return "EXECUTION_FAILED", "Execution failed. Review the operator result for details."
    if onchain_status == "Approved":
        return "AWAITING_OPERATOR", "Approved and awaiting operator execution."
    return "PENDING", "Waiting for the required human approvals."

def summarize(event):
    payment = re.search(r"Payment .*?amount_e8s: (\d+).*?memo: \"([^\"]+)\"", event)
    if payment:
        return f"{dollars(int(payment.group(1)))} to {payment.group(2).split(' | ')[0]}"
    destructive = re.search(r"DestructiveOp .*?target: \"([^\"]+)\"", event)
    if destructive:
        return f"Destructive operation on {destructive.group(1)}"
    return event

def merge_proposals(entries, results):
    records = {}
    for entry in entries:
        ids = entry.get("proposal_id", entry.get("proposalid"))
        if not ids:
            continue
        proposal_id = int(ids[0])
        event = entry["event"]
        record = records.setdefault(proposal_id, {"id": proposal_id, "summary": summarize(event), "onchain_status": "Pending"})
        if event.startswith(f"propose #{proposal_id}:") or event == f"approve #{proposal_id} -> Pending":
            record["onchain_status"] = "Pending"
        elif event == f"approve #{proposal_id} -> Approved":
            record["onchain_status"] = "Approved"
        elif event == f"reject #{proposal_id}":
            record["onchain_status"] = "Rejected"
        elif event.startswith(f"execute #{proposal_id}:"):
            record["onchain_status"] = "Executed"
        kind_match = re.match(r"propose #\d+: (\w+)", event)
        if kind_match:
            record["kind"] = kind_match.group(1)
        else:
            record["kind"] = record.get("kind", "Action")
        record["seq"] = entry["seq"]
    rows = []
    for proposal_id in sorted(records, reverse=True):
        record = records[proposal_id]
        result = results.get(proposal_id)
        status, message = interpret_result(record["onchain_status"], result)
        rows.append({**record, "outcome_status": status, "message": message, "raw_result": result})
    return rows[:20]

def load_results(directory):
    results, warnings = {}, []
    if not directory.exists():
        return results, [f"Operator outcome directory is not present: {directory}"]
    for path in directory.iterdir():
        if not re.fullmatch(r"\d+\.json", path.name):
            warnings.append(f"Ignored non-proposal filename: {path.name}")
            continue
        try:
            value = json.loads(path.read_text())
            proposal_id = int(value["proposal_id"])
            assert proposal_id == int(path.stem)
            results[proposal_id] = str(value["result"])
        except (ValueError, KeyError, TypeError, AssertionError, OSError, json.JSONDecodeError) as error:
            warnings.append(f"Could not read {path.name}: {error}")
    return results, warnings
```

- [ ] **Step 4: Run normalization tests**

Run: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest adapter/test_outcome_dashboard.py -v`
Expected: PASS for velocity, timelock, and merged payment tests.

- [ ] **Step 5: Add malformed-input and source-immutability tests**

Append this test using `tempfile.TemporaryDirectory` and `load_results`:

```python
def test_invalid_results_warn_without_modifying_sources(self):
    import tempfile
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        valid = directory / "10.json"
        invalid = directory / "bad.json"
        ignored = directory / "notes.txt"
        valid.write_text('{"proposal_id": 10, "result": "daily payment velocity limit exceeded"}')
        invalid.write_text("not-json")
        ignored.write_text("leave me")
        before = {path.name: path.read_bytes() for path in directory.iterdir()}
        results, warnings = load_results(directory)
        self.assertEqual(results, {10: "daily payment velocity limit exceeded"})
        self.assertEqual(len(warnings), 2)
        self.assertEqual({path.name: path.read_bytes() for path in directory.iterdir()}, before)
```

Run: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest adapter/test_outcome_dashboard.py -v`
Expected: all tests PASS.

- [ ] **Step 6: Commit when authorized**

```bash
git add adapter/outcome_dashboard.py adapter/test_outcome_dashboard.py
git commit -m "feat: normalize operator execution outcomes"
```

### Task 2: Read-only canister snapshot and HTTP API

**Files:**
- Modify: `adapter/outcome_dashboard.py`
- Modify: `adapter/test_outcome_dashboard.py`

**Interfaces:**
- Consumes: Task 1 `merge_proposals` and `load_results`.
- Produces: `dfx_call(canister_id: str, method: str) -> str`; `build_snapshot(canister_id: str, outcomes_dir: Path) -> dict`; `make_server(host: str, port: int, snapshot: callable, page_path: Path) -> ThreadingHTTPServer`.

- [ ] **Step 1: Write failing API tests**

Create tests using an ephemeral server:

```python
server = make_server("127.0.0.1", 0, lambda: {
    "canister_id": "test-gate",
    "chain_head": "abc123",
    "chain_valid": True,
    "warnings": [],
    "proposals": [{"id": 10, "message": "Approved, but execution blocked by the daily payment limit. No payment was executed."}],
}, Path("frontend/outcomes.html"))
```

Start it in a daemon thread, then use `http.client.HTTPConnection` to assert:

- `GET /api/outcomes` returns 200 and the expected JSON message.
- `POST /api/outcomes` returns 405.
- `GET /missing` returns 404.

- [ ] **Step 2: Run API tests and confirm failure**

Run: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest adapter/test_outcome_dashboard.py -v`
Expected: FAIL with `NameError: make_server is not defined`.

- [ ] **Step 3: Implement dfx queries and HTTP handling**

Add:

```python
import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "anchors"))
from anchor_service import parse_dfx_output

def dfx_call(canister_id, method):
    argument = "(200 : nat64)" if method == "audit_tail" else "()"
    result = subprocess.run(
        ["dfx", "canister", "call", canister_id, method, argument],
        cwd=ROOT,
        env={**os.environ, "TERM": "xterm-256color"},
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"dfx {method} failed")
    return result.stdout

def build_snapshot(canister_id, outcomes_dir):
    entries = parse_dfx_output(dfx_call(canister_id, "audit_tail"))
    results, warnings = load_results(outcomes_dir)
    return {
        "canister_id": canister_id,
        "chain_head": dfx_call(canister_id, "chain_head").strip().removeprefix('("').removesuffix('")'),
        "chain_valid": dfx_call(canister_id, "verify_chain").strip() == "(true)",
        "warnings": warnings,
        "proposals": merge_proposals(entries, results),
    }

def make_server(host, port, snapshot, page_path):
    class Handler(BaseHTTPRequestHandler):
        def send_bytes(self, status, body, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/":
                self.send_bytes(200, page_path.read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/outcomes":
                try:
                    body = json.dumps(snapshot()).encode()
                    self.send_bytes(200, body, "application/json; charset=utf-8")
                except Exception as error:
                    body = json.dumps({"error": f"Could not read gate state: {error}"}).encode()
                    self.send_bytes(503, body, "application/json; charset=utf-8")
            else:
                self.send_error(404)

        def do_POST(self): self.send_error(405)
        def do_PUT(self): self.send_error(405)
        def do_DELETE(self): self.send_error(405)
        def do_PATCH(self): self.send_error(405)

    return ThreadingHTTPServer((host, port), Handler)
```

Add the complete CLI entry point:

```python
def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Read-only Manifest Gate outcome companion")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--outcomes-dir", type=Path, default=ROOT / ".verification" / "operator-execution")
    parser.add_argument("--canister-id", default=os.environ.get("GATE_CANISTER_ID", "be2us-64aaa-aaaaa-qaabq-cai"))
    args = parser.parse_args(argv)
    if args.host != "127.0.0.1":
        parser.error("only 127.0.0.1 is supported")
    snapshot = lambda: build_snapshot(args.canister_id, args.outcomes_dir)
    server = make_server(args.host, args.port, snapshot, ROOT / "frontend" / "outcomes.html")
    host, port = server.server_address
    print(f"SERVING http://{host}:{port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run API tests**

Run: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest adapter/test_outcome_dashboard.py -v`
Expected: all normalization and API tests PASS.

- [ ] **Step 5: Commit when authorized**

```bash
git add adapter/outcome_dashboard.py adapter/test_outcome_dashboard.py
git commit -m "feat: add read-only execution outcome API"
```

### Task 3: Static outcome dashboard

**Files:**
- Create: `frontend/outcomes.html`
- Modify: `adapter/test_outcome_dashboard.py`

**Interfaces:**
- Consumes: `GET /api/outcomes` response from Task 2.
- Produces: A read-only page at `GET /` that refreshes every 10 seconds.

- [ ] **Step 1: Write failing static-content tests**

Assert that `frontend/outcomes.html` contains:

```text
Execution outcomes
/api/outcomes
setInterval(loadOutcomes, 10000)
```

Assert that it does not contain `approve(`, `reject(`, `execute(`, `set_policy`, or `add_principal`.

- [ ] **Step 2: Run static tests and confirm failure**

Run: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest adapter/test_outcome_dashboard.py -v`
Expected: FAIL with `FileNotFoundError: frontend/outcomes.html`.

- [ ] **Step 3: Create the static page**

Create this complete page. All API data is rendered with `textContent`; there are no mutation controls:

```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Manifest Gate — Execution outcomes</title>
  <style>
    :root { color-scheme: dark; --page:#102321; --raised:#17302d; --border:#34514c; --text:#edf7f2; --muted:#abc5bd; --accent:#70e4b2; --danger:#ff9c96; }
    * { box-sizing: border-box; }
    body { margin:0; background:var(--page); color:var(--text); font:16px/1.6 "Avenir Next","Segoe UI",sans-serif; }
    header, main { max-width:1100px; margin:auto; padding:24px; }
    header { display:flex; justify-content:space-between; gap:16px; align-items:center; border-bottom:1px solid var(--border); }
    h1 { margin:0; font-size:24px; }
    h2 { font-size:18px; overflow-wrap:anywhere; }
    button { min-height:44px; padding:8px 16px; border:1px solid var(--border); border-radius:6px; background:var(--raised); color:var(--text); font:inherit; cursor:pointer; }
    #chain { color:var(--accent); }
    #error { color:var(--danger); white-space:pre-wrap; }
    #warnings { color:var(--muted); white-space:pre-wrap; }
    .proposal { margin:16px 0; padding:20px; border:1px solid var(--border); border-radius:8px; background:var(--raised); }
    .proposal p { margin:8px 0; }
    .outcome { font-weight:650; overflow-wrap:anywhere; }
    .blocked_velocity,.blocked_quorum,.execution_failed { color:var(--danger); }
    .executed { color:var(--accent); }
    .muted { color:var(--muted); }
    @media (max-width:600px) { header { align-items:flex-start; flex-direction:column; } header,main { padding:16px; } }
  </style>
</head>
<body>
  <header>
    <div><h1>Execution outcomes</h1><div class="muted">Read-only operator results · Manifest Gate</div></div>
    <button id="refresh" type="button">Refresh</button>
  </header>
  <main>
    <p id="chain" role="status">Checking rail…</p>
    <p id="error" role="alert"></p>
    <p id="warnings"></p>
    <section id="proposals" aria-label="Proposal execution outcomes"></section>
    <p id="empty" class="muted" hidden>No proposals or operator outcomes are available.</p>
  </main>
  <script>
    function renderProposal(proposal) {
      const card = document.createElement("article");
      card.className = "proposal";
      const title = document.createElement("h2");
      title.textContent = `#${proposal.id} · ${proposal.summary}`;
      const state = document.createElement("p");
      state.textContent = `On-chain state: ${proposal.onchain_status}`;
      const outcome = document.createElement("p");
      outcome.className = `outcome ${proposal.outcome_status.toLowerCase()}`;
      outcome.textContent = proposal.message;
      card.append(title, state, outcome);
      return card;
    }

    async function loadOutcomes() {
      const error = document.getElementById("error");
      error.textContent = "";
      try {
        const response = await fetch("/api/outcomes", { cache: "no-store" });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Could not load outcomes");
        document.getElementById("chain").textContent = data.chain_valid ? `Rail verified · ${data.chain_head.slice(0, 12)}…` : "Rail verification failed";
        const list = document.getElementById("proposals");
        list.replaceChildren(...data.proposals.map(renderProposal));
        document.getElementById("empty").hidden = data.proposals.length !== 0;
        document.getElementById("warnings").textContent = data.warnings.join("\n");
      } catch (problem) {
        error.textContent = problem.message;
      }
    }

    document.getElementById("refresh").addEventListener("click", loadOutcomes);
    loadOutcomes();
    setInterval(loadOutcomes, 10000);
  </script>
</body>
</html>
```

- [ ] **Step 4: Run static and full unit tests**

Run: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest adapter/test_outcome_dashboard.py -v`
Expected: all tests PASS.

- [ ] **Step 5: Commit when authorized**

```bash
git add frontend/outcomes.html adapter/test_outcome_dashboard.py
git commit -m "feat: add execution outcome dashboard"
```

### Task 4: Documentation, live verification, and fresh-clone usability

**Files:**
- Modify: `README.md`
- Modify: `demo/run_demo.md`
- Modify: `SESSION_STATE.md`

**Interfaces:**
- Consumes: Completed service and page from Tasks 1–3.
- Produces: Documented startup command and reproducible live/fresh-clone evidence.

- [ ] **Step 1: Document the companion**

Add to README and the demo runbook:

```bash
GATE_CANISTER_ID=be2us-64aaa-aaaaa-qaabq-cai \
PYTHONDONTWRITEBYTECODE=1 \
python3 adapter/outcome_dashboard.py \
  --outcomes-dir /path/to/.verification/operator-execution
```

Document `http://127.0.0.1:8080`, the read-only constraint, the separate approval dashboard URL, and that refused executions intentionally produce no audit entry.

- [ ] **Step 2: Run the full unit suite**

Run: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest adapter/test_outcome_dashboard.py -v`
Expected: all tests PASS.

- [ ] **Step 3: Verify live operator outcomes**

Start the service with:

```bash
GATE_CANISTER_ID=be2us-64aaa-aaaaa-qaabq-cai \
PYTHONDONTWRITEBYTECODE=1 \
python3 adapter/outcome_dashboard.py \
  --outcomes-dir /Users/lukeouko/manifest-gate-runtime/.verification/operator-execution
```

Verify with `curl` that `/api/outcomes` returns proposal #10 with `BLOCKED_VELOCITY` and the exact daily-limit message, and proposal #8 with `EXECUTED`. Verify `/` returns 200 HTML. Open the page in a browser, check for no console errors, and confirm the messages render. Run `dfx canister call be2us-64aaa-aaaaa-qaabq-cai verify_chain` and require `(true)`.

- [ ] **Step 4: Commit and push when authorized**

```bash
git add README.md demo/run_demo.md SESSION_STATE.md
git commit -m "docs: add outcome companion usage"
git push origin main
```

- [ ] **Step 5: Perform the fresh-clone test**

Clone the pushed repository into a new temporary directory. Create a separate temporary outcome directory containing:

```json
{"proposal_id": 10, "result": "(variant { 3_456_837 = \"daily payment velocity limit exceeded\" })"}
```

Name the file `10.json`. Start the companion from the fresh clone using the documented command and `PYTHONDONTWRITEBYTECODE=1`. Verify:

- `/api/outcomes` returns the daily-limit message for #10 and `EXECUTED` for #8 from the live rail.
- `/` returns the static page and the browser renders both messages without console errors.
- `git status --short` in the fresh clone remains empty.
- Source and outcome-file hashes are unchanged after the run.

- [ ] **Step 6: Record evidence**

Update `SESSION_STATE.md` with API/UI test counts, live #8/#10 outcomes, fresh-clone HTTP/browser results, unchanged-file checks, and final `verify_chain() = true`. Record any limitation explicitly rather than claiming an unrun browser check.
