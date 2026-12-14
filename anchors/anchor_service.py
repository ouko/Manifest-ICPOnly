#!/usr/bin/env python3
import argparse
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from rail import canonical_entry, merkle_root

FIELD_NAMES = (
    "seq ts actor event proposal_id attestation visibility prev_hash hash substrate".split()
    + "SelfAsserted Audited Mandated Public Committed AuthorityOnly".split()
)


def candid_hash(name):
    value = 0
    for character in name:
        value = (value * 223 + ord(character)) % 2**32
    return value


HASH_NAMES = {str(candid_hash(name)): name for name in FIELD_NAMES}


class CandidParser:
    token_pattern = re.compile(
        r'\s*(?:(?P<string>"(?:\\.|[^"\\])*")|(?P<number>\d[\d_]*)|'
        r'(?P<ident>[A-Za-z_][A-Za-z0-9_]*)|(?P<symbol>[{}();:=,]))'
    )

    def __init__(self, text):
        self.tokens = []
        position = 0
        while position < len(text):
            match = self.token_pattern.match(text, position)
            if not match:
                if text[position:].strip():
                    raise ValueError(f"unexpected Candid output at offset {position}")
                break
            group = match.lastgroup
            if group is None:
                raise ValueError("Candid tokenizer produced no named group")
            self.tokens.append(match.group(group))
            position = match.end()
        self.position = 0

    def peek(self):
        return self.tokens[self.position] if self.position < len(self.tokens) else None

    def next(self):
        token = self.peek()
        if token is None:
            raise ValueError("unexpected end of Candid output")
        self.position += 1
        return token

    def accept(self, token):
        if self.peek() == token:
            self.position += 1
            return True
        return False

    def expect(self, token):
        if not self.accept(token):
            raise ValueError(f"expected {token}, got {self.peek()}")

    def parse(self):
        value = self.value()
        if self.peek() is not None:
            raise ValueError(f"unexpected trailing Candid token {self.peek()}")
        return value

    def value(self):
        token = self.next()
        if token == "vec":
            value = self.sequence("vec")
        elif token == "record":
            value = self.record()
        elif token == "variant":
            self.expect("{")
            name = self.next()
            value = {self.named(name): None}
            self.expect("}")
        elif token == "opt":
            self.expect("(")
            value = [self.value()]
            self.expect(")")
        elif token == "principal":
            value = json.loads(self.next())
        elif token == "null":
            value = None
        elif token == "(":
            value = self.value()
            self.accept(",")
            self.expect(")")
        elif token.startswith('"'):
            value = json.loads(token)
        elif token[0].isdigit():
            value = int(token.replace("_", ""))
        else:
            raise ValueError(f"unsupported Candid token {token}")
        if self.accept(":"):
            self.next()
        return value

    def sequence(self, kind):
        self.expect("{")
        values = []
        while not self.accept("}"):
            values.append(self.value())
            self.accept(";") or self.accept(",")
        return values

    def record(self):
        self.expect("{")
        result = {}
        while not self.accept("}"):
            key = self.named(self.next())
            self.expect("=")
            result[key] = self.value()
            self.accept(";") or self.accept(",")
        return result

    @staticmethod
    def named(token):
        normalized = token.replace("_", "")
        return HASH_NAMES.get(normalized, normalized)


def parse_dfx_output(output):
    return CandidParser(output).parse()


def fetch_audit_tail(canister, network, tail_limit, dfx="dfx"):
    command = [
        dfx,
        "canister",
        "call",
        canister,
        "audit_tail",
        f"({tail_limit} : nat64)",
        "--output",
        "pp",
        "--query",
        "--network",
        network,
    ]
    environment = os.environ.copy()
    environment.setdefault("TERM", "xterm-256color")
    result = subprocess.run(command, capture_output=True, text=True, env=environment, check=False)
    if result.returncode:
        raise RuntimeError(f"dfx audit_tail failed: {result.stderr.strip()}")
    return parse_dfx_output(result.stdout)


class AnchorService:
    anchor_interval = 3600
    export_interval = 604800

    def __init__(self, storage, fetcher, clock=time.time, poll_seconds=60):
        self.storage = Path(storage)
        self.fetcher = fetcher
        self.clock = clock
        self.poll_seconds = poll_seconds
        self.storage.mkdir(parents=True, exist_ok=True)
        self.spool_path = self.storage / "entries.jsonl"
        self.anchor_path = self.storage / "anchors.jsonl"
        self.state_path = self.storage / "state.json"
        self.state = self.load_state()

    def load_state(self):
        if not self.state_path.exists():
            return {
                "last_seq": 0,
                "anchored_seq": 0,
                "last_root": "GENESIS",
                "last_anchor_at": 0,
                "last_export_at": 0,
                "latest_export": None,
            }
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def save_state(self):
        temporary = self.state_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.state, sort_keys=True) + "\n", encoding="utf-8")
        temporary.replace(self.state_path)

    def spool_entries(self):
        if not self.spool_path.exists():
            return []
        return [json.loads(line) for line in self.spool_path.read_text(encoding="utf-8").splitlines() if line]

    def latest_export(self):
        if not self.state["latest_export"]:
            raise ValueError("no export has been written")
        return Path(self.state["latest_export"])

    def poll(self, force=False):
        fetched = self.fetcher()
        fetched.sort(key=lambda entry: entry["seq"])
        last_seq = self.state["last_seq"]
        if fetched and fetched[0]["seq"] > last_seq + 1:
            raise ValueError("audit_tail window missed entries; increase tail limit")
        new_entries = [entry for entry in fetched if entry["seq"] > last_seq]
        for index, entry in enumerate(new_entries, last_seq + 1):
            if entry["seq"] != index:
                raise ValueError("non-contiguous audit sequence")
            if not isinstance(entry.get("substrate"), str) or not entry["substrate"]:
                raise ValueError(f"entry {index} is missing substrate")
        if new_entries:
            with self.spool_path.open("a", encoding="utf-8") as spool:
                for entry in new_entries:
                    spool.write(canonical_entry(entry).decode("utf-8") + "\n")
            self.state["last_seq"] = new_entries[-1]["seq"]
            self.save_state()

        now = int(self.clock())
        appended = []
        if self.state["anchored_seq"] < self.state["last_seq"] and (
            force or now >= self.state["last_anchor_at"] + self.anchor_interval
        ):
            pending = [entry for entry in self.spool_entries() if entry["seq"] > self.state["anchored_seq"]]
            segments = []
            for entry in pending:
                if segments and segments[-1][-1]["substrate"] == entry["substrate"]:
                    segments[-1].append(entry)
                else:
                    segments.append([entry])
            for segment in segments:
                root = merkle_root(segment)
                record = {
                    "seq_from": segment[0]["seq"],
                    "seq_to": segment[-1]["seq"],
                    "root": root,
                    "prev_anchor": self.state["last_root"],
                    "ts": now,
                    "substrate": segment[0]["substrate"],
                }
                segment_path = self.storage / f"segment-{record['seq_from']}-{record['seq_to']}.jsonl"
                with segment_path.open("x", encoding="utf-8") as segment_file:
                    for entry in segment:
                        segment_file.write(canonical_entry(entry).decode("utf-8") + "\n")
                with self.anchor_path.open("a", encoding="utf-8") as anchor_log:
                    anchor_log.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
                self.state["anchored_seq"] = record["seq_to"]
                self.state["last_root"] = root
                self.state["last_anchor_at"] = now
                appended.append(record)
            self.save_state()

        if force or now >= self.state["last_export_at"] + self.export_interval:
            if self.state["last_seq"] and (new_entries or not self.state["latest_export"]):
                stamp = datetime.fromtimestamp(now, timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                export_path = self.storage / f"rail-{stamp}-{self.state['last_seq']}.jsonl"
                with export_path.open("x", encoding="utf-8") as export:
                    for entry in self.spool_entries():
                        export.write(canonical_entry(entry).decode("utf-8") + "\n")
                self.state["latest_export"] = str(export_path)
                self.state["last_export_at"] = now
                self.save_state()

        return {
            "entry_count": self.state["last_seq"],
            "anchors": appended,
            "export": self.latest_export(),
        }

    def serve(self):
        while True:
            result = self.poll()
            print(json.dumps({"entry_count": result["entry_count"], "new_anchors": len(result["anchors"])}), flush=True)
            time.sleep(self.poll_seconds)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Poll and anchor the Manifest Gate audit rail")
    parser.add_argument("--storage", type=Path, default=Path("anchor-data"))
    parser.add_argument("--canister", default="gate")
    parser.add_argument("--network", default="local")
    parser.add_argument("--dfx", default="dfx")
    parser.add_argument("--tail-limit", type=int, default=1000)
    parser.add_argument("--poll-seconds", type=int, default=60)
    parser.add_argument("--once", action="store_true", help="poll, anchor, and export once")
    args = parser.parse_args(argv)
    if args.tail_limit < 1 or args.poll_seconds < 1:
        parser.error("tail limit and poll seconds must be positive")
    service = AnchorService(
        args.storage,
        fetcher=lambda: fetch_audit_tail(args.canister, args.network, args.tail_limit, args.dfx),
        poll_seconds=args.poll_seconds,
    )
    if args.once:
        result = service.poll(force=True)
        print(json.dumps({
            "entry_count": result["entry_count"],
            "anchors": result["anchors"],
            "export": str(result["export"]),
        }))
    else:
        service.serve()


if __name__ == "__main__":
    main()
