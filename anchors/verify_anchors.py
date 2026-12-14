#!/usr/bin/env python3
import argparse
import json
import sys
from pathlib import Path

from rail import audit_entry_hash, merkle_root


def read_json_lines(path):
    with path.open(encoding="utf-8") as source:
        return [json.loads(line) for line in source if line.strip()]


def verify(anchor_path, export_path):
    anchor_path = Path(anchor_path)
    export_path = Path(export_path)
    entries = read_json_lines(export_path)
    anchors = read_json_lines(anchor_path)
    if not entries:
        raise ValueError("export is empty")
    if not anchors:
        raise ValueError("anchor log is empty")

    expected_hash = "GENESIS"
    substrate = None
    for index, entry in enumerate(entries, 1):
        if entry.get("seq") != index:
            raise ValueError(f"entry sequence mismatch at {index}")
        if not isinstance(entry.get("substrate"), str) or not entry["substrate"]:
            raise ValueError(f"entry {index} is missing substrate")
        if substrate is not None and entry["substrate"] != substrate:
            matching_anchors = [a for a in anchors if a["seq_to"] == index - 1]
            if not matching_anchors:
                raise ValueError(f"cross-substrate anchor missing before entry {index}")
            expected_hash = matching_anchors[-1]["root"]
        substrate = entry["substrate"]
        if entry.get("prev_hash") != expected_hash:
            raise ValueError(f"entry {index} prev_hash mismatch")
        computed = audit_entry_hash(
            entry["prev_hash"], entry["seq"], entry["ts"], entry["actor"], entry["event"]
        )
        if entry.get("hash") != computed:
            raise ValueError(f"entry {index} hash mismatch")
        expected_hash = computed

    expected_anchor = "GENESIS"
    next_seq = 1
    for index, anchor in enumerate(anchors, 1):
        if anchor.get("prev_anchor") != expected_anchor:
            raise ValueError(f"anchor {index} prev_anchor mismatch")
        if anchor.get("seq_from") != next_seq:
            raise ValueError(f"anchor {index} sequence start mismatch")
        seq_to = anchor.get("seq_to")
        if not isinstance(seq_to, int) or seq_to < next_seq:
            raise ValueError(f"anchor {index} invalid sequence end")
        segment = entries[next_seq - 1 : seq_to]
        if len(segment) != seq_to - next_seq + 1:
            raise ValueError(f"anchor {index} segment is absent from export")
        if any(entry["substrate"] != anchor.get("substrate") for entry in segment):
            raise ValueError(f"anchor {index} substrate mismatch")
        computed = merkle_root(segment)
        if anchor.get("root") != computed:
            raise ValueError(f"anchor {index} Merkle root mismatch")
        if not isinstance(anchor.get("ts"), int):
            raise ValueError(f"anchor {index} timestamp mismatch")
        expected_anchor = computed
        next_seq = seq_to + 1

    if next_seq != len(entries) + 1:
        raise ValueError("anchor log does not cover the full export")
    return {"entries": len(entries), "anchors": len(anchors), "root": expected_anchor}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Verify Manifest Gate rail anchors and export integrity")
    parser.add_argument("storage", type=Path, help="anchor storage directory")
    parser.add_argument("--export", type=Path, help="specific rail JSON-lines export")
    args = parser.parse_args(argv)
    anchor_path = args.storage / "anchors.jsonl"
    export_path = args.export
    if export_path is None:
        exports = sorted(args.storage.glob("rail-*.jsonl"))
        if not exports:
            print("FAIL: no rail export found", file=sys.stderr)
            return 1
        export_path = exports[-1]
    try:
        result = verify(anchor_path, export_path)
    except (ValueError, OSError, json.JSONDecodeError, KeyError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(f"OK entries={result['entries']} anchors={result['anchors']} root={result['root']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
