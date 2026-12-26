"""Exercise the defect report examples without Git, commands or a downstream audit."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import build_staged_receipt as gate


class DefectReceipts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / "artifacts").mkdir()
        for name in ("unit", "before", "control"):
            (self.root / "artifacts" / (name + ".log")).write_text("sample", encoding="utf-8")
        self.output = self.root / "receipt.json"

    def example(self, kind):
        path = Path(__file__).resolve().parents[1] / "assets" / f"staged-receipt-{kind}.example.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def convert(self, report, expected):
        source = self.root / "report.json"
        source.write_text(json.dumps(report), encoding="utf-8")
        stdout, stderr = io.StringIO(), io.StringIO()
        args = ["--repo", str(self.root), "--input", str(source), "--output", self.output.name]
        with patch.object(gate, "_repo_root", return_value=self.root), \
                patch.object(gate, "_current_head", return_value=report["candidate"]["git_commit"]), \
                patch.object(gate.subprocess, "run", side_effect=AssertionError("unexpected command")), \
                redirect_stdout(stdout), redirect_stderr(stderr):
            code = gate.main(args)
        self.assertEqual(code, expected, stderr.getvalue())
        return json.loads((stderr if code else stdout).getvalue())

    def test_examples_preserve_observed_and_unverified_states(self):
        for kind, statuses in [("bugfix", ("reproduced", "proved")),
                               ("performance", ("not_verified", "not_proved"))]:
            with self.subTest(kind=kind):
                report = self.example(kind)
                self.assertTrue(self.convert(report, 0)["ok"])
                receipt = json.loads(self.output.read_text(encoding="utf-8"))
                self.assertEqual(receipt["verification"]["kind"], "staged")
                self.assertEqual(receipt["claim_type"], kind)
                for field, status in zip(("original_symptom", "negative_control"), statuses):
                    self.assertEqual(receipt[field], report[field])
                    self.assertEqual(receipt[field]["status"], status)

    def test_missing_evidence_names_and_explains_each_required_field(self):
        self.output.write_text("existing", encoding="utf-8")
        for kind, field in [("bugfix", "negative_control"), ("performance", "original_symptom")]:
            with self.subTest(kind=kind):
                report = self.example(kind)
                del report[field]
                error = self.convert(report, 65)["error"]
                for part in ("missing " + field, "status", "reproduced", "not_verified", "proved",
                             "not_proved", "evidence", "relative", "references/staged-receipt.md#输入契约"):
                    self.assertIn(part, error)
                self.assertEqual(self.output.read_text(encoding="utf-8"), "existing")

    def test_invalid_evidence_still_rejected(self):
        for invalid in ({"status": "proved"}, {"extra": True}, {"evidence": "absent.log"}):
            with self.subTest(invalid=invalid):
                report = self.example("performance")
                report["original_symptom"].update(invalid)
                self.convert(report, 65)
                self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
