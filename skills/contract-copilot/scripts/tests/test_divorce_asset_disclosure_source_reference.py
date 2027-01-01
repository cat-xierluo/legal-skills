"""Verify the actual offline source inventory and template, not a legal outcome."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT / "references"


class DivorceAssetDisclosureSourceReference(unittest.TestCase):
    def test_actual_inventory_preserves_pending_and_distinct_prior_bindings(self):
        result = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/reference_legal_source_inventory.py"),
             "--json", "--strict", "--as-of", "2027-01-01"],
            check=True, capture_output=True, text=True,
        )
        report = json.loads(result.stdout)
        rows = {r["risk"]: r for r in report["rows"]
                if r["file"] == "contract-types/08-marriage-family/divorce-agreement.md"}
        target = rows["财产和债务底数未核清"]
        self.assertEqual(target["status"], "待核验")
        self.assertEqual(target["checked_on"], "2027-01-01")
        for marker in ("1062—1065", "1087、1089、1092", "第34—35、83—84条"):
            self.assertIn(marker, target["verified_scope"])
        for risk in ("隐匿、转移财产责任不足", "债务内部承担与对外责任混淆"):
            self.assertEqual(rows[risk]["checked_on"], "2026-12-30")
        self.assertFalse(report["unmatched_bindings"])

    def test_actual_row_and_source_distinguish_disclosure_from_rights(self):
        row = next(line for line in (REF / "contract-types/08-marriage-family/divorce-agreement.md").read_text().splitlines()
                   if line.startswith("| 财产和债务底数未核清 |"))
        for marker in ("书面财产约定", "债权人举证", "未处理共同财产",
                       "第1092条", "发现之日起三年", "不等于全部遗漏",
                       "不当然对抗债权人"):
            self.assertIn(marker, row)
        page = (REF / "divorce-asset-disclosure-legal-sources.md").read_text()
        for marker in ("第83条", "第84条", "发现之日起三年", "不将第84条",
                       "第34条", "第35条", "债权人", "不当然免除",
                       "旧婚姻法第47条", "2021-01-01", "历史期间",
                       "不自动重启", "2025-02-01"):
            self.assertIn(marker, page)
