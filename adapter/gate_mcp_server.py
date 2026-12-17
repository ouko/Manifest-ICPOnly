#!/usr/bin/env python3
"""Agent-only MCP bridge. Execution is deliberately absent from this server."""

import json
import os
import subprocess
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "anchors"))
from anchor_service import parse_dfx_output

mcp = FastMCP("manifest-gate-agent")
CANISTER = os.environ.get("GATE_CANISTER_ID", "be2us-64aaa-aaaaa-qaabq-cai")
TOOLS = ["propose_action", "get_proposal", "list_proposals"]
FORBIDDEN = ["approve", "reject", "execute", "set_policy", "add_principal"]


def dfx_call(method, argument):
    runtime = ROOT / ".verification" / "dfx-runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    (runtime / "dfx.json").write_text('{"version":1}\n')
    result = subprocess.run(
        ["dfx", "canister", "call", "--identity", "excel-agent", CANISTER, method, argument],
        cwd=runtime,
        env={**os.environ, "TERM": "xterm-256color"},
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return result.stdout.strip()


def records():
    result = {}
    for entry in parse_dfx_output(dfx_call("audit_tail", "(200 : nat64)")):
        ids = entry.get("proposal_id", entry.get("proposalid"))
        if not ids:
            continue
        proposal_id = ids[0]
        event = entry["event"]
        record = result.setdefault(proposal_id, {"id": proposal_id, "requester": entry["actor"]})
        record.update({"event": event, "seq": entry["seq"], "substrate": entry["substrate"]})
        if event.startswith(f"propose #{proposal_id}:") or event == f"approve #{proposal_id} -> Pending":
            record["status"] = "Pending"
        elif event == f"approve #{proposal_id} -> Approved":
            record["status"] = "Approved"
        elif event == f"reject #{proposal_id}":
            record["status"] = "Rejected"
        elif event.startswith(f"execute #{proposal_id}:"):
            record["status"] = "Executed"
            record["effect"] = event
        outcome = ROOT / ".verification" / "operator-execution" / f"{proposal_id}.json"
        if outcome.exists():
            value = json.loads(outcome.read_text())["result"]
            if "Err" in value or "exceeded" in value:
                record["execution_error"] = value
            else:
                record["effect"] = value
    return result


@mcp.tool()
def propose_action(kind, params):
    """Propose for human review. Payment params require amount_e8s and beneficiary."""
    if isinstance(params, str):
        params = json.loads(params)
    if not isinstance(params, dict):
        raise TypeError("params must be an object or a JSON object string")
    if kind == "Payment":
        beneficiary = params.get("beneficiary", params.get("target_or_beneficiary"))
        if beneficiary is None:
            raise ValueError("Payment params must include beneficiary")
        body = (
            "Payment = record { to = principal \"2vxsx-fae\"; "
            f"amount_e8s = {int(params['amount_e8s'])} : nat64; "
            f"memo = {json.dumps(beneficiary + ' | ' + params.get('reason', 'agent request'))} }}"
        )
    elif kind == "DestructiveOp":
        body = (
            "DestructiveOp = record { "
            f"target = {json.dumps(params['target'])}; "
            f"description = {json.dumps(params.get('reason', params.get('description', 'agent request')))} }}"
        )
    else:
        fields = {
            "PublishPackage": ["registry", "name", "version", "artifact_hash"],
            "DataExport": ["dataset", "bytes", "destination"],
            "ConfigChange": ["target", "description"],
            "IncidentReport": ["severity", "summary", "details_uri"],
            "Custom": ["kind", "payload"],
        }
        if kind not in fields:
            raise ValueError(f"unsupported action kind: {kind}")
        parts = []
        for field in fields[kind]:
            value = params[field]
            parts.append(f"{field} = {int(value)} : nat64" if field == "bytes" else f"{field} = {json.dumps(value)}")
        if kind == "PublishPackage" and params.get("provenance") is not None:
            parts.append(f"provenance = {json.dumps(params['provenance'])}")
        body = kind + " = record { " + "; ".join(parts) + " }"
    output = dfx_call(
        "propose",
        "(record { kind = variant { " + body + " }; attestation = variant { SelfAsserted }; visibility = variant { Public } })",
    )
    import re

    match = re.search(r"\((\d+) : nat64\)", output)
    if not match:
        raise ValueError(f"could not parse proposal id: {output}")
    return {"proposal_id": int(match.group(1))}


@mcp.tool()
def get_proposal(id):
    """Read one proposal's latest state and any operator execution result."""
    return records().get(int(id), {"id": int(id), "status": "Not found"})


@mcp.tool()
def list_proposals(status=None):
    """List proposals, optionally filtering Pending/Approved/Executed/Rejected."""
    values = list(records().values())
    if status:
        values = [value for value in values if value["status"].lower() == status.lower()]
    return sorted(values, key=lambda value: value["id"])


@mcp.resource("rail://tail")
def rail_tail():
    """Read the last 12 audit entries."""
    return json.dumps(parse_dfx_output(dfx_call("audit_tail", "(12 : nat64)")), default=str)


def manifest():
    assert TOOLS == ["propose_action", "get_proposal", "list_proposals"]
    assert all(name not in TOOLS for name in FORBIDDEN)
    return {"tools": TOOLS, "resources": ["rail://tail"], "forbidden_tools_absent": FORBIDDEN}


def main():
    if "--print-manifest" in sys.argv:
        print(json.dumps(manifest()))
        return
    print(json.dumps(manifest()), file=sys.stderr, flush=True)
    mcp.run()


if __name__ == "__main__":
    main()
