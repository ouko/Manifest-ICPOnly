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

    def test_launcher_checks_rust_toolchain(self):
        script = (ROOT / "scripts" / "demo-up.sh").read_text()
        self.assertIn(".cargo/bin", script)
        self.assertIn("for command in dfx curl cargo", script)

    def test_launcher_prepares_isolated_mcp_workbook(self):
        script = (ROOT / "scripts" / "demo-up.sh").read_text()
        for required in ("payments_mcp.xlsx", "Mercex Trading", "90,000,000"):
            self.assertIn(required, script)

    def test_launcher_prints_selected_internet_identity(self):
        script = (ROOT / "scripts" / "demo-up.sh").read_text()
        self.assertIn('II_CANISTER="$(dfx canister id internet_identity', script)
        self.assertIn('Approval dashboard: http://${CANISTER}.localhost:4943/?ii=${II_CANISTER}', script)

    def test_workflow_explains_approver_registration_errors(self):
        guide = (ROOT / "DEMO_WORKFLOW.md").read_text()
        for required in ("?ii=<internet-identity-canister-id>", "agents/auditors cannot approve", "exact principal"):
            self.assertIn(required, guide)

    def test_workflow_covers_all_demo_features(self):
        guide = (ROOT / "DEMO_WORKFLOW.md").read_text()
        for required in ("demo-up.sh", "demo-status.sh", "two", "AWAITING_TIMELOCK", "BLOCKED_VELOCITY", "prompt injection", "verify_chain", "verify_anchors.py", "Kimi Code", "restore", "timestamp"):
            self.assertIn(required, guide)


if __name__ == "__main__":
    unittest.main()
