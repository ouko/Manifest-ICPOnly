#!/usr/bin/env python3
"""Read-only execution outcome companion for Manifest Gate."""

import json
import os
import re
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
            if proposal_id != int(path.stem):
                raise ValueError("proposal_id does not match filename")
            results[proposal_id] = str(value["result"])
        except (ValueError, KeyError, TypeError, OSError, json.JSONDecodeError) as error:
            warnings.append(f"Could not read {path.name}: {error}")
    return results, warnings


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

        def do_POST(self):
            self.send_error(405)

        def do_PUT(self):
            self.send_error(405)

        def do_DELETE(self):
            self.send_error(405)

        def do_PATCH(self):
            self.send_error(405)

        def log_message(self, format, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)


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
