"""Synthetic Markdown only. No contract, external evidence or producer runs."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import instruction_stability_gate as gate


class RequirementWords(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "SKILL.md"

    def test_only_cross_word_signal_is_removed(self):
        self.source.write_text("字段对应当前版本。\n", encoding="utf-8")
        self.assertEqual(gate.discover_hard_requirement_sources(self.root), set())
        self.assertEqual(gate.unanchored_hard_requirements(self.source), [])
        self.assertEqual(gate.static_assessment(self.root)["requirement_signal_count"], 0)

    def test_real_obligations_still_require_unique_anchors(self):
        text = (
            "应当核对版本。\n针对应当核对的内容。\n字段对应当前版本，必须核对。\n"
            "<!-- skill-lint:constraint C1 -->\n\n字段对应当前版本，仍应当核对。\n"
            "不得省略。\n<!-- skill-lint:constraint C2 -->\n"
            "<!-- skill-lint:constraint C3 --> 输出应当核对。\n"
        )
        self.source.write_text(text, encoding="utf-8")
        self.assertEqual(gate.discover_hard_requirement_sources(self.root), {"SKILL.md"})
        self.assertEqual(gate.unanchored_hard_requirements(self.source), [1, 2, 3, 7, 9])

    def test_visual_evidence_and_missing_contract_are_independent(self):
        self.source.write_text("# Example\n", encoding="utf-8")
        reference = self.root / "references" / "scope.md"
        reference.parent.mkdir()
        for line, expected in [("字段对应当前版本。", False), ("应当核对版本。", True),
                               ("对应当前版本，仍应当核对。", True)]:
            with self.subTest(line=line):
                reference.write_text(line + "\n颜色说明。\n", encoding="utf-8")
                args = gate.build_parser().parse_args(["assess", "--candidate-root", str(self.root)])
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(args.handler(args), 2)
                report = json.loads(output.getvalue().splitlines()[0])
                self.assertEqual(report["status"], "NOT_VERIFIED")
                found = {item["id"]: item for item in report["findings"]}
                self.assertIn("ISG-001", found)
                self.assertEqual("ISG-002" in found, expected)
                if expected:
                    self.assertEqual(found["ISG-002"]["evidence"], [
                        {"path": "references/scope.md", "line": 2, "excerpt": "颜色说明。"}
                    ])


if __name__ == "__main__":
    unittest.main()
