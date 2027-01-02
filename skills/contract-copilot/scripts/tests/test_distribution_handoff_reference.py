"""Synthetic inventory and template checks, not a legal outcome."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT / "references"


class DistributionHandoffReference(unittest.TestCase):
    def test_exact_pending_binding(self):
        run = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/reference_legal_source_inventory.py"),
             "--strict", "--json", "--as-of", "2027-01-02"],
            check=True, capture_output=True, text=True,
        )
        report = json.loads(run.stdout)
        rows = {r["risk"]: r for r in report["rows"]
                if r["file"] == "contract-types/01-sale/distribution-sale.md"}
        row = rows["客户资料和售后责任交接不足"]
        self.assertEqual(row["status"], "待核验")
        self.assertEqual(row.get("checked_on"), "2027-01-01")
        for marker in ("551、555、558", "24、26、29、40", "20—23", "47、55—56", "790号第12"):
            self.assertIn(marker, row["verified_scope"])
        self.assertEqual(rows["合同性质混同（经销/代理/特许经营）"]["checked_on"], "2026-12-30")
        self.assertNotIn("checked_on", rows["合同终止后的库存和促销物料处理缺失"])
        self.assertFalse(report["unmatched_bindings"])

    def test_actual_template_and_source_limits(self):
        row = next(l for l in (REF / "contract-types/01-sale/distribution-sale.md").read_text().splitlines()
                   if l.startswith("| 客户资料和售后责任交接不足 |"))
        for marker in ("消费者", "债权人同意", "受托", "独立处理者", "单独同意", "最小必要", "返还或删除"):
            self.assertIn(marker, row)
        page = (REF / "distribution-handoff-legal-sources.md").read_text()
        for marker in ("第551条", "第555条", "第558条", "第40条", "第21条", "第23条",
                       "第13条", "第47条", "第55—56条", "至少三年", "处理记录",
                       "2014-03-15", "2021-01-01", "2021-11-01", "2024-07-01",
                       "2025-01-01", "旧合同法", "营销", "待核"):
            self.assertIn(marker, page)
