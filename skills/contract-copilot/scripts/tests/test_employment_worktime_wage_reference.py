"""Synthetic source inventory checks for the two related employment risks."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT / "references"


class EmploymentWorktimeWageReference(unittest.TestCase):
    def test_exact_pending_bindings(self):
        report = json.loads(subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/reference_legal_source_inventory.py"),
             "--strict", "--json", "--as-of", "2027-01-02"],
            check=True, capture_output=True, text=True,
        ).stdout)
        rows = {r["risk"]: r for r in report["rows"]
                if r["file"] == "contract-types/09-employment/employment-contract.md"}
        for risk, markers in {
            "工资结构和支付规则不清": ("489号", "21号", "2025〕2号", "第42、44条"),
            "工时制度和休假安排模糊": ("第36—45条", "503号", "795号", "514号", "1号令", "2025〕2号"),
        }.items():
            row = rows[risk]
            self.assertEqual(row["status"], "待核验")
            self.assertEqual(row.get("checked_on"), "2027-01-02")
            for marker in markers:
                self.assertIn(marker, row["verified_scope"])
        self.assertEqual(rows["经济补偿和交接安排不足"]["checked_on"], "2027-01-01")
        self.assertNotIn("checked_on", rows["工作岗位和地点授权过宽"])
        self.assertFalse(report["unmatched_bindings"])

    def test_actual_rows_preserve_separate_wage_worktime_and_leave_rules(self):
        lines = (REF / "contract-types/09-employment/employment-contract.md").read_text().splitlines()
        wage = next(l for l in lines if l.startswith("| 工资结构和支付规则不清 |"))
        time = next(l for l in lines if l.startswith("| 工时制度和休假安排模糊 |"))
        for marker in ("21.75", "20.67", "至少每月", "最低工资", "150%", "200%", "300%", "补休"):
            self.assertIn(marker, wage)
        for marker in ("40小时", "依法审批", "36小时", "13天", "5/10/15天", "300%", "正常工资"):
            self.assertIn(marker, time)
        page = (REF / "employment-worktime-wage-legal-sources.md").read_text()
        for marker in ("1995-05-01", "1997-05-01", "1995-01-01", "2004-03-01",
                       "2008-01-01", "2008-09-18", "2025-01-01", "2025-01-02",
                       "20.83", "20.67", "21.75", "第42条", "第44条",
                       "书面提出", "剔除加班工资", "不足1整天", "365",
                       "当地", "待核", "补休", "行政"):
            self.assertIn(marker, page)
