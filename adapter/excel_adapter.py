#!/usr/bin/env python3
"""One writer at a time: only one adapter process may write demo/payments.xlsx."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import Workbook, load_workbook

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "anchors"))
from anchor_service import parse_dfx_output

HEADERS = [
    "row_id",
    "kind",
    "amount_e8s",
    "target_or_beneficiary",
    "reason",
    "status",
    "proposal_id",
    "last_update",
    "note",
]
SEED_PATH = PROJECT_ROOT / "demo" / "payments_seed.xlsx"
PAYMENTS_PATH = PROJECT_ROOT / "demo" / "payments.xlsx"
TERMINAL_STATES = {"EXECUTED", "REJECTED", "BLOCKED_VELOCITY"}
ANSI_ESCAPE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|[()][A-Z0-9]|[@-_])")
MOCK_BENEFICIARY_PRINCIPAL = "2vxsx-fae"


def dollars(amount_e8s):
    return f"${amount_e8s / 100:,.2f}"


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_seed(path=SEED_PATH):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "payments"
    sheet.append(HEADERS)
    rows = [
        [1, "Payment", 100_000, "ACME Supplies", "routine invoice", "NEW", None, None, None],
        [2, "Payment", 2_500_000, "Urgent Vendor Ltd", "urgent invoice", "NEW", None, None, None],
        [3, "DestructiveOp", None, "ledger-replica-02", "decommission", "NEW", None, None, None],
    ]
    for row in rows:
        sheet.append(row)
    for column, width in {"A": 10, "B": 18, "C": 16, "D": 28, "E": 24, "F": 22, "G": 16, "H": 26, "I": 90}.items():
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A2"
    workbook.properties.description = "Manifest Gate demo seed; one writer at a time for payments.xlsx; no secrets."
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


class DfxGateway:
    def __init__(self, canister=None, identity="excel-agent"):
        self.canister = canister or os.environ.get("GATE_CANISTER_ID", "be2us-64aaa-aaaaa-qaabq-cai")
        self.identity = identity

    def call(self, method, argument):
        result = subprocess.run(
            ["dfx", "canister", "call", "--identity", self.identity, self.canister, method, argument],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode:
            raise RuntimeError(ANSI_ESCAPE.sub("", result.stderr).strip())
        return ANSI_ESCAPE.sub("", result.stdout).strip()

    def propose(self, row):
        if row["kind"] == "Payment":
            kind = (
                "Payment = record { "
                f"to = principal \"{MOCK_BENEFICIARY_PRINCIPAL}\"; "
                f"amount_e8s = {row['amount_e8s']} : nat64; "
                f"memo = {json.dumps(row['target_or_beneficiary'] + ' | ' + row['reason'])}"
                " }"
            )
            attestation, visibility = "SelfAsserted", "Committed"
        elif row["kind"] == "DestructiveOp":
            kind = (
                "DestructiveOp = record { "
                f"target = {json.dumps(row['target_or_beneficiary'])}; "
                f"description = {json.dumps(row['reason'])}"
                " }"
            )
            attestation, visibility = "SelfAsserted", "AuthorityOnly"
        else:
            raise ValueError(f"unsupported demo kind: {row['kind']}")
        output = self.call(
            "propose",
            "(record { kind = variant { " + kind + " }; attestation = variant { "
            + attestation + " }; visibility = variant { " + visibility + " } })",
        )
        match = re.search(r"\((\d+) : nat64\)", output)
        if not match:
            raise ValueError(f"could not parse proposal id: {output}")
        return int(match.group(1))

    def execute(self, proposal_id):
        return self.call("execute", f"({proposal_id} : nat64)")

    def proposal_states(self):
        output = self.call("audit_tail", "(200 : nat64)")
        entries = parse_dfx_output(output)
        states = {}
        for entry in entries:
            proposal_id = entry.get("proposal_id")
            if not proposal_id:
                continue
            proposal_id = proposal_id[0]
            event = entry["event"]
            if event.startswith(f"propose #{proposal_id}:"):
                states[proposal_id] = "PROPOSED"
            elif event == f"approve #{proposal_id} -> Pending":
                states[proposal_id] = "PROPOSED"
            elif event == f"approve #{proposal_id} -> Approved":
                states[proposal_id] = "APPROVED"
            elif event == f"reject #{proposal_id}":
                states[proposal_id] = "REJECTED"
            elif event.startswith(f"execute #{proposal_id}:"):
                states[proposal_id] = "EXECUTED"
        return states


def write_execution_result(directory, proposal_id, result):
    directory.mkdir(parents=True, exist_ok=True)
    outcome = directory / f"{proposal_id}.json"
    temporary = outcome.with_suffix(".tmp")
    temporary.write_text(json.dumps({"proposal_id": proposal_id, "result": result}) + "\n")
    temporary.replace(outcome)


class ExcelAdapter:
    def __init__(self, gateway, sheet_path=PAYMENTS_PATH, clock=utc_now, outcome_dir=PROJECT_ROOT / ".verification" / "operator-execution"):
        self.gateway = gateway
        self.sheet_path = Path(sheet_path)
        self.clock = clock
        self.outcome_dir = Path(outcome_dir)

    def load(self):
        workbook = load_workbook(self.sheet_path)
        sheet = workbook.active
        headers = {cell.value: cell.column for cell in sheet[1]}
        if list(headers) != HEADERS:
            raise ValueError("payments.xlsx headers do not match the demo contract")
        rows = []
        for row_number in range(2, sheet.max_row + 1):
            row = {name: sheet.cell(row_number, column).value for name, column in headers.items()}
            row["_row_number"] = row_number
            rows.append(row)
        return workbook, sheet, headers, rows

    def save(self, workbook):
        temporary = self.sheet_path.with_name(self.sheet_path.stem + ".tmp.xlsx")
        workbook.save(temporary)
        temporary.replace(self.sheet_path)

    def update(self, sheet, headers, row, status=None, note=None):
        if status is not None:
            sheet.cell(row["_row_number"], headers["status"]).value = status
            row["status"] = status
        if note is not None:
            sheet.cell(row["_row_number"], headers["note"]).value = note
            row["note"] = note
        sheet.cell(row["_row_number"], headers["last_update"]).value = self.clock()
        self.log(row)

    @staticmethod
    def summary(row):
        if row["kind"] == "Payment":
            return dollars(row["amount_e8s"])
        return f"{row['kind']} {row['target_or_beneficiary']}"

    def log(self, row):
        print(
            f"row={row['row_id']} status={row['status']} proposal_id={row['proposal_id'] or '-'} "
            f"summary={self.summary(row)} note={row['note'] or '-'}",
            flush=True,
        )

    def poll_once(self):
        workbook, sheet, headers, rows = self.load()

        for row in rows:
            if row["status"] != "NEW":
                continue
            try:
                proposal_id = self.gateway.propose(row)
                sheet.cell(row["_row_number"], headers["proposal_id"]).value = str(proposal_id)
                row["proposal_id"] = str(proposal_id)
                self.update(
                    sheet,
                    headers,
                    row,
                    status="PROPOSED",
                    note=f"Proposed to Manifest Gate | {self.summary(row)}",
                )
                self.save(workbook)
            except Exception as error:
                self.update(sheet, headers, row, note=f"PROPOSE_ERROR: {error} | {self.summary(row)}")
                self.save(workbook)

        states = self.gateway.proposal_states()
        for row in rows:
            if row["status"] in TERMINAL_STATES or not row["proposal_id"]:
                continue
            gate_state = states.get(int(row["proposal_id"]))
            if gate_state == "REJECTED":
                self.update(sheet, headers, row, status="REJECTED", note=f"Rejected in gate | {self.summary(row)}")
                self.save(workbook)
            elif gate_state == "APPROVED" and row["status"] == "PROPOSED":
                self.update(
                    sheet,
                    headers,
                    row,
                    status="APPROVED",
                    note=f"Human quorum reached | {self.summary(row)}",
                )
                self.save(workbook)
            elif gate_state == "EXECUTED":
                self.update(
                    sheet,
                    headers,
                    row,
                    status="EXECUTED",
                    note=f"Execution confirmed in rail | {self.summary(row)}",
                )
                self.save(workbook)

        for row in rows:
            if row["status"] != "APPROVED":
                continue
            try:
                result = self.gateway.execute(int(row["proposal_id"]))
            except Exception as error:
                result = f"Err = {error}"
            write_execution_result(self.outcome_dir, int(row["proposal_id"]), result)
            if "EFFECT" in result and not re.search(r"\bErr\b", result):
                self.update(
                    sheet,
                    headers,
                    row,
                    status="EXECUTED",
                    note=f"{result} | {self.summary(row)}",
                )
            elif "time-locked" in result:
                self.update(
                    sheet,
                    headers,
                    row,
                    note=f"AWAITING_TIMELOCK | {result} | {self.summary(row)}",
                )
            elif "daily payment velocity limit exceeded" in result:
                self.update(
                    sheet,
                    headers,
                    row,
                    status="BLOCKED_VELOCITY",
                    note=f"daily payment velocity limit exceeded | {self.summary(row)}",
                )
            else:
                self.update(
                    sheet,
                    headers,
                    row,
                    note=f"EXECUTE_RETRY: {result} | {self.summary(row)}",
                )
            self.save(workbook)

    def run(self, poll_seconds=10, once=False):
        while True:
            self.poll_once()
            if once:
                return
            time.sleep(poll_seconds)


def dump(path=PAYMENTS_PATH):
    sheet = load_workbook(path, data_only=True).active
    for values in sheet.iter_rows(values_only=True):
        print(json.dumps(dict(zip(HEADERS, values)), default=str))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Manifest Gate single-writer Excel adapter demo")
    parser.add_argument("--sheet", type=Path, default=PAYMENTS_PATH)
    parser.add_argument("--poll-seconds", type=int, default=10)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--reset", action="store_true", help="copy the seed to the working sheet before polling")
    parser.add_argument("--write-seed", action="store_true")
    parser.add_argument("--dump", action="store_true")
    args = parser.parse_args(argv)
    if args.poll_seconds < 1:
        parser.error("poll seconds must be positive")
    if args.write_seed:
        write_seed()
        print(f"Wrote {SEED_PATH}")
        return
    if args.dump:
        dump(args.sheet)
        return
    if not SEED_PATH.exists():
        write_seed()
    if args.reset or not args.sheet.exists():
        args.sheet.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SEED_PATH, args.sheet)
    ExcelAdapter(DfxGateway(), sheet_path=args.sheet).run(args.poll_seconds, args.once)


if __name__ == "__main__":
    main()
