"""Synthetic partial law-source binding; not an employment outcome."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT / "references"


class EmploymentRuleContractReference(unittest.TestCase):
    def test_exact_pending_binding_and_existing_neighbors(self):
        report = json.loads(subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/reference_legal_source_inventory.py"),
             "--strict", "--json", "--as-of", "2027-01-02"],
            check=True, capture_output=True, text=True,
        ).stdout)
        rows = {r["risk"]: r for r in report["rows"]
                if r["file"] == "contract-types/09-employment/employment-contract.md"}
        row = rows["合同条款与规章制度脱节"]
        self.assertEqual(row["status"], "待核验")
        self.assertEqual(row.get("checked_on"), "2027-01-02")
        self.assertEqual(row["source_doc"], "employment-rule-contract-legal-sources.md")
        self.assertEqual(row["time_status"], "历史适用待核")
        for marker in ("第4、17", "第35", "第54—55", "第43、50", "第21条"):
            self.assertIn(marker, row["verified_scope"])
        for risk in ("工资结构和支付规则不清", "工时制度和休假安排模糊"):
            self.assertEqual(rows[risk]["checked_on"], "2027-01-02")
            self.assertEqual(rows[risk]["source_doc"], "employment-worktime-wage-legal-sources.md")
        self.assertEqual(rows["经济补偿和交接安排不足"]["checked_on"], "2027-01-01")
        self.assertNotIn("checked_on", rows["工作岗位和地点授权过宽"])
        self.assertFalse(report["unmatched_bindings"])

    def test_actual_row_keeps_conditional_priority_and_change_boundaries(self):
        row = next(l for l in (REF / "contract-types/09-employment/employment-contract.md").read_text().splitlines()
                   if l.startswith("| 合同条款与规章制度脱节 |"))
        for marker in ("讨论", "平等协商", "公示", "劳动者请求", "集体合同", "协商一致",
                       "书面", "超过一个月", "不自动", "审批"):
            self.assertIn(marker, row)
        page = (REF / "employment-rule-contract-legal-sources.md").read_text()
        for marker in ("第4条", "第35条", "第43条", "第50条", "第54条", "第55条", "第80条",
                       "公示或告知", "劳动者请求", "协商一致", "超过一个月", "公序良俗",
                       "2001-04-30", "2006-10-01", "2008-01-01", "2013-02-01", "2013-07-01",
                       "2021-01-01", "2025-09-01", "第18条", "第15条", "第21条", "待核"):
            self.assertIn(marker, page)
