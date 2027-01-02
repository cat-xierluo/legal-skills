"""Actual template/source inventory tests; not an individual lease outcome."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT / "references"


class PropertyLeaseRentAdjustmentReference(unittest.TestCase):
    def test_exact_partial_binding_and_neighbors(self):
        report = json.loads(subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/reference_legal_source_inventory.py"),
             "--strict", "--json", "--as-of", "2027-01-02"],
            check=True, capture_output=True, text=True,
        ).stdout)
        rows = {r["risk"]: r for r in report["rows"]
                if r["file"] == "contract-types/02-lease/property-lease.md"}
        row = rows["租金调整和免租安排不清"]
        self.assertEqual(row["status"], "待核验")
        self.assertEqual(row.get("checked_on"), "2027-01-02")
        self.assertEqual(row["source_doc"], "property-lease-rent-adjustment-legal-sources.md")
        self.assertEqual(row["time_status"], "历史适用待核")
        for marker in ("第510—511", "第533", "第543—544", "707", "721", "第32条", "第69条", "812号"):
            self.assertIn(marker, row["verified_scope"])
        self.assertEqual(rows["解约和腾退机制缺失"]["checked_on"], "2027-01-01")
        self.assertEqual(rows["押金退还条件过于模糊"]["checked_on"], "2026-12-30")
        self.assertNotIn("checked_on", rows["主合同与交付清单、物业规则脱节"])
        self.assertFalse(report["unmatched_bindings"])

    def test_actual_row_and_source_separate_rent_terms_and_legal_relief(self):
        row = next(l for l in (REF / "contract-types/02-lease/property-lease.md").read_text().splitlines()
                   if l.startswith("| 租金调整和免租安排不清 |"))
        for marker in ("免租", "起止", "口头", "协商", "订立合同时", "每届满一年", "商业风险",
                       "合理期限", "减免", "违约金", "不自动"):
            self.assertIn(marker, row)
        source = (REF / "property-lease-rent-adjustment-legal-sources.md").read_text()
        for marker in ("第707条", "无法确定租赁期限", "第215条", "第721条", "第226条", "第510条", "第511条",
                       "订立合同时履行地", "价款不明", "第543条", "第544条", "第533条", "第32条",
                       "事先约定排除", "不得解除", "第575条", "第585条", "第29条",
                       "2021-01-01", "2023-12-05", "2025-09-15", "第三编第四章和第五章", "第69条", "待核"):
            self.assertIn(marker, source)


if __name__ == "__main__":
    unittest.main()
