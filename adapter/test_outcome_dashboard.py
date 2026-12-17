import http.client
import json
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from outcome_dashboard import interpret_result, load_results, make_server, merge_proposals


class OutcomeTests(unittest.TestCase):
    def test_velocity_is_human_readable(self):
        status, message = interpret_result("Approved", 'variant { Err = "daily payment velocity limit exceeded" }')
        self.assertEqual(status, "BLOCKED_VELOCITY")
        self.assertEqual(message, "Approved, but execution blocked by the daily payment limit. No payment was executed.")

    def test_timelock_preserves_remaining_seconds(self):
        status, message = interpret_result("Approved", "time-locked: 9 seconds remaining")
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


class ApiTests(unittest.TestCase):
    def setUp(self):
        snapshot = lambda: {
            "canister_id": "test-gate",
            "chain_head": "abc123",
            "chain_valid": True,
            "warnings": [],
            "proposals": [{"id": 10, "message": "Approved, but execution blocked by the daily payment limit. No payment was executed."}],
        }
        self.server = make_server("127.0.0.1", 0, snapshot, Path("frontend/outcomes.html"))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(self, method, path):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.request(method, path)
        response = connection.getresponse()
        body = response.read()
        connection.close()
        return response.status, body

    def test_outcomes_endpoint(self):
        status, body = self.request("GET", "/api/outcomes")
        self.assertEqual(status, 200)
        self.assertIn("daily payment limit", json.loads(body)["proposals"][0]["message"])

    def test_post_is_rejected(self):
        self.assertEqual(self.request("POST", "/api/outcomes")[0], 405)

    def test_unknown_path_is_not_found(self):
        self.assertEqual(self.request("GET", "/missing")[0], 404)


class StaticPageTests(unittest.TestCase):
    def test_page_is_read_only(self):
        page_path = Path(__file__).resolve().parent.parent / "frontend" / "outcomes.html"
        html = page_path.read_text()
        for required in ("Execution outcomes", "/api/outcomes", "setInterval(loadOutcomes, 10000)"):
            self.assertIn(required, html)
        for forbidden in ("approve(", "reject(", "execute(", "set_policy", "add_principal", "innerHTML"):
            self.assertNotIn(forbidden, html)


if __name__ == "__main__":
    unittest.main()
