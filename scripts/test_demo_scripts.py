import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class DemoScriptTests(unittest.TestCase):
    def test_launcher_has_no_forbidden_mutations(self):
        script = (ROOT / "scripts" / "demo-up.sh").read_text()
        for forbidden in ("dfx start --clean", " approve ", " reject ", " add_principal ", " set_policy ", "--reset"):
            self.assertNotIn(forbidden, script)
        for required in ("--with-excel", "OUTCOME_PORT", "OUTCOMES_DIR", "GATE_CANISTER_ID", "dfx start --background", "--canister-id", "/api/outcomes"):
            self.assertIn(required, script)

    def test_status_prints_execution_header(self):
        script = (ROOT / "scripts" / "demo-status.sh").read_text()
        self.assertIn('echo "=== EXECUTION OUTCOMES ==="', script)

    def test_status_is_read_only(self):
        script = (ROOT / "scripts" / "demo-status.sh").read_text()
        for forbidden in (" approve ", " reject ", " add_principal ", " set_policy ", "--reset"):
            self.assertNotIn(forbidden, script)
        for required in ("pending_proposals", "chain_head", "verify_chain", "audit_tail", "/api/outcomes", "PENDING PROPOSALS", "CHAIN HEAD", "RAIL VERIFY", "EXCEL ROWS", "EXECUTION OUTCOMES"):
            self.assertIn(required, script)


if __name__ == "__main__":
    unittest.main()
