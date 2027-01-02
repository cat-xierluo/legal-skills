"""Synthetic source inventory and template checks; not an employment outcome."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT / "references"


class TrainingServiceTermReference(unittest.TestCase):
    def test_exact_pending_binding(self):
        report = json.loads(subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/reference_legal_source_inventory.py"),
             "--strict", "--json", "--as-of", "2027-01-01"],
            check=True, capture_output=True, text=True,
        ).stdout)
        rows = {r["risk"]: r for r in report["rows"]
                if r["file"] == "contract-types/09-employment/training-service.md"}
        row = rows["服务期期限失衡"]
        self.assertEqual(row["status"], "待核验")
        self.assertEqual(row.get("checked_on"), "2027-01-01")
        for marker in ("第22、24—26", "第37—38", "第16—17、26", "第8、12、21"):
            self.assertIn(marker, row["verified_scope"])
        for risk in ("无专项培训仍约定服务期", "违约金高于实际投入"):
            self.assertEqual(rows[risk]["checked_on"], "2026-12-30")
        self.assertNotIn("checked_on", rows["起算点不明确"])
        self.assertFalse(report["unmatched_bindings"])

    def test_actual_row_and_source_keep_statutory_boundaries(self):
        row = next(l for l in (REF / "contract-types/09-employment/training-service.md").read_text().splitlines()
                   if l.startswith("| 服务期期限失衡 |"))
        for marker in ("无统一年限上限", "正常工资调整", "续延至服务期满", "另有约定",
                       "依法解除", "二倍工资", "竞业限制"):
            self.assertIn(marker, row)
        page = (REF / "training-service-term-legal-sources.md").read_text()
        for marker in ("第22条", "第24条", "第25条", "第26条", "第37条", "第38条",
                       "第17条", "第8条", "第12条", "第21条", "第45条", "第97条",
                       "2008-01-01", "2008-09-18", "2013-07-01", "2025-09-01",
                       "正常工资调整", "待核", "另有约定", "实际损失", "二倍工资"):
            self.assertIn(marker, page)
