import json
import tempfile
import unittest
from pathlib import Path

from anchor_service import AnchorService, parse_dfx_output
from rail import audit_entry_hash, merkle_root
from verify_anchors import verify


def make_entries(count):
    entries = []
    previous = "GENESIS"
    for seq in range(1, count + 1):
        event = f"mixed event {seq}"
        entry_hash = audit_entry_hash(previous, seq, seq * 1_000_000_000, "aaaaa-aa", event)
        entries.append({
            "seq": seq,
            "ts": seq * 1_000_000_000,
            "actor": "aaaaa-aa",
            "event": event,
            "proposal_id": [seq - 1] if seq % 2 == 0 else [],
            "attestation": [{"SelfAsserted": None}, {"Audited": None}, {"Mandated": None}][seq % 3],
            "visibility": {"Public": None},
            "prev_hash": previous,
            "hash": entry_hash,
            "substrate": "icp",
        })
        previous = entry_hash
    return entries


class AnchorTests(unittest.TestCase):
    def test_valid_101_entry_anchor_and_export(self):
        with tempfile.TemporaryDirectory() as directory:
            entries = make_entries(101)
            service = AnchorService(Path(directory), fetcher=lambda: entries, clock=lambda: 1_700_000_000)
            result = service.poll(force=True)

            self.assertEqual(result["entry_count"], 101)
            summary = verify(Path(directory) / "anchors.jsonl", result["export"])
            self.assertEqual(summary["entries"], 101)
            self.assertEqual(summary["anchors"], 1)
            self.assertEqual(result["anchors"][0]["prev_anchor"], "GENESIS")
            self.assertEqual(result["anchors"][0]["root"], merkle_root(entries))
            self.assertTrue(all(entry["substrate"] == "icp" for entry in entries))

    def test_incremental_poll_anchors_only_new_entries_and_links_anchors(self):
        with tempfile.TemporaryDirectory() as directory:
            entries = make_entries(3)
            service = AnchorService(Path(directory), fetcher=lambda: entries, clock=lambda: 100)
            first = service.poll(force=True)
            entries.extend(make_entries(5)[3:])
            second = service.poll(force=True)

            self.assertEqual(first["entry_count"], 3)
            self.assertEqual(second["entry_count"], 5)
            anchors = [json.loads(line) for line in (Path(directory) / "anchors.jsonl").read_text().splitlines()]
            self.assertEqual([(a["seq_from"], a["seq_to"]) for a in anchors], [(1, 3), (4, 5)])
            self.assertEqual(anchors[1]["prev_anchor"], anchors[0]["root"])
            self.assertEqual(verify(Path(directory) / "anchors.jsonl", second["export"])["entries"], 5)

    def test_event_corruption_fails_and_restoration_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            entries = make_entries(10)
            service = AnchorService(Path(directory), fetcher=lambda: entries, clock=lambda: 100)
            result = service.poll(force=True)
            original = result["export"].read_text()
            corrupted = json.loads(original.splitlines()[4])
            corrupted["event"] += " tampered"
            lines = original.splitlines()
            lines[4] = json.dumps(corrupted)
            result["export"].write_text("\n".join(lines) + "\n")

            with self.assertRaises(ValueError):
                verify(Path(directory) / "anchors.jsonl", result["export"])
            result["export"].write_text(original)
            self.assertEqual(verify(Path(directory) / "anchors.jsonl", result["export"])["entries"], 10)

    def test_prev_anchor_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            entries = make_entries(4)
            service = AnchorService(Path(directory), fetcher=lambda: entries, clock=lambda: 100)
            service.poll(force=True)
            entries.extend(make_entries(5)[4:])
            service.poll(force=True)
            anchor_path = Path(directory) / "anchors.jsonl"
            anchors = [json.loads(line) for line in anchor_path.read_text().splitlines()]
            anchors[1]["prev_anchor"] = "0" * 64
            anchor_path.write_text("\n".join(json.dumps(anchor) for anchor in anchors) + "\n")

            with self.assertRaises(ValueError):
                verify(anchor_path, service.latest_export())

    def test_cross_substrate_entry_uses_previous_anchor_root(self):
        with tempfile.TemporaryDirectory() as directory:
            entries = make_entries(2)
            service = AnchorService(Path(directory), fetcher=lambda: entries, clock=lambda: 100)
            first = service.poll(force=True)
            anchor_root = first["anchors"][0]["root"]
            continuation = make_entries(3)[2]
            continuation["substrate"] = "canton"
            continuation["prev_hash"] = anchor_root
            continuation["hash"] = audit_entry_hash(
                anchor_root, continuation["seq"], continuation["ts"], continuation["actor"], continuation["event"]
            )
            entries.append(continuation)
            second = service.poll(force=True)

            self.assertEqual(verify(Path(directory) / "anchors.jsonl", second["export"])["anchors"], 2)

    def test_dfx_audit_tail_parser(self):
        output = '''(
  vec {
    record {
      25_983 = 1_700_000_000_000_000_000 : nat64;
      5_741_471 = 1 : nat64;
      463_915_765 = principal "aaaaa-aa";
      1_158_164_430 = "abc";
      1_346_534_362 = "GENESIS";
      1_387_582_928 = variant { 4_136_918_129 };
      1_975_830_554 = "propose #0: \\"quoted\\"";
      2_744_746_248 = opt (0 : nat64);
      3_540_889_042 = variant { 2_609_378_505 };
      3_806_455_169 = "icp";
    };
  },
)'''
        entries = parse_dfx_output(output)
        self.assertEqual(entries[0]["seq"], 1)
        self.assertEqual(entries[0]["actor"], "aaaaa-aa")
        self.assertEqual(entries[0]["proposal_id"], [0])
        self.assertEqual(entries[0]["substrate"], "icp")
        self.assertEqual(entries[0]["visibility"], {"Public": None})
        self.assertEqual(entries[0]["event"], 'propose #0: "quoted"')


if __name__ == "__main__":
    unittest.main()
