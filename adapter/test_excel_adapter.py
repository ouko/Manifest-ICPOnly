import json
import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))
from excel_adapter import ExcelAdapter, write_seed


class FakeGateway:
    def __init__(self, proposal_id, result):
        self.proposal_id = proposal_id
        self.result = result

    def propose(self, row):
        return self.proposal_id

    def proposal_states(self):
        return {self.proposal_id: "APPROVED"}

    def execute(self, proposal_id):
        self.assert_id(proposal_id)
        return self.result

    def assert_id(self, proposal_id):
        if proposal_id != self.proposal_id:
            raise AssertionError((proposal_id, self.proposal_id))


class ExcelOutcomeTests(unittest.TestCase):
    def verify_result(self, row_id, proposal_id, result, expected_status):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            seed_path = root / "seed.xlsx"
            sheet_path = root / "payments.xlsx"
            write_seed(seed_path)
            workbook = load_workbook(seed_path)
            sheet = workbook.active
            for row_number in range(sheet.max_row, 1, -1):
                if sheet.cell(row_number, 1).value != row_id:
                    sheet.delete_rows(row_number)
            workbook.save(sheet_path)
            gateway = FakeGateway(proposal_id, result)
            adapter = ExcelAdapter(gateway, sheet_path=sheet_path, outcome_dir=root / "outcomes")
            adapter.poll_once()
            outcome_path = root / "outcomes" / f"{proposal_id}.json"
            self.assertTrue(outcome_path.exists(), "execution result was not recorded")
            recorded = json.loads(outcome_path.read_text())
            self.assertEqual(recorded, {"proposal_id": proposal_id, "result": result})
            updated = load_workbook(sheet_path, data_only=True).active
            self.assertEqual(updated.cell(2, 6).value, expected_status)
            return updated.cell(2, 9).value

    def test_success_result_is_recorded(self):
        note = self.verify_result(1, 11, '(variant { 17_724 = "EFFECT [Payment]" })', "EXECUTED")
        self.assertIn("EFFECT", note)

    def test_timelock_result_is_recorded(self):
        note = self.verify_result(3, 14, '(variant { 3_456_837 = "time-locked: 9 seconds remaining" })', "APPROVED")
        self.assertIn("AWAITING_TIMELOCK", note)

    def test_velocity_result_is_recorded(self):
        note = self.verify_result(2, 12, '(variant { 3_456_837 = "daily payment velocity limit exceeded" })', "BLOCKED_VELOCITY")
        self.assertIn("daily payment velocity limit exceeded", note)


if __name__ == "__main__":
    unittest.main()
