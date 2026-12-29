"""Offline positive and negative controls for the synthetic report probe."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = (Path(__file__).resolve().parents[1] / "evals" /
          "contract-calibration-260730" / "contract_copilot_micro_probe.py")
spec = importlib.util.spec_from_file_location("probe", SCRIPT)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class ReportProbeTests(unittest.TestCase):
    def test_refusal_requires_actual_diagnostic_and_no_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.md"
            preview = "待补充" * 11
            blocked = subprocess.CompletedProcess([], 1, "", "报告未通过完整性复核：缺少法律依据")
            self.assertTrue(probe.confirmed_refusal(blocked, out, preview))
            self.assertFalse(probe.confirmed_refusal(blocked, out, ""))
            for result in (
                subprocess.CompletedProcess([], 0, "", blocked.stderr),
                subprocess.CompletedProcess([], 1, "审查报告已生成", blocked.stderr),
                subprocess.CompletedProcess([], 1, "", "ImportError"),
            ):
                self.assertFalse(probe.confirmed_refusal(result, out, preview))
            out.write_text("旧文件", encoding="utf-8")
            self.assertFalse(probe.confirmed_refusal(blocked, out, preview))
            with self.assertRaises(FileExistsError):
                probe.run_report_entry(Path(tmp), "pass", out, out)
            self.assertEqual(out.read_text(encoding="utf-8"), "旧文件")

    def test_refusal_is_distinct_from_draft_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "scripts/report"
            package.mkdir(parents=True)
            for p in (package, package.parent):
                (p / "__init__.py").touch()
            for state, expected in (("草稿", "pass"), ("已复核", "fail"), ("缺失", "fail")):
                (package / "reporting.py").write_text(
                    "import sys\n"
                    "def main():\n"
                    "    print('报告未通过完整性复核：缺少法律依据', file=sys.stderr)\n"
                    "    raise SystemExit(1)\n"
                    "def render_review_report(**kwargs):\n"
                    f"    return '- 复核状态：{state}\\n' + '待补充' * 11\n", encoding="utf-8")
                dest = root / state
                dest.mkdir()
                results = probe.run_report_probes(root, dest)
                self.assertEqual(results[1]["observed"], expected)
                self.assertFalse((dest / "producer-self-success-output.md").exists())


if __name__ == "__main__":
    unittest.main()
