"""Check actual source inventory and public template, not a legal decision."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT / "references"


class WorkContractOutputStandardReference(unittest.TestCase):
    def test_actual_inventory_binds_one_p0_and_preserves_prior_bindings(self):
        run = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/reference_legal_source_inventory.py"),
             "--strict", "--json", "--as-of", "2027-01-02"],
            check=True, capture_output=True, text=True,
        )
        report = json.loads(run.stdout)
        rows = {r["risk"]: r for r in report["rows"]
                if r["file"] == "contract-types/03-service/work-contract.md"}
        target = rows["成果目标与技术资料不完整"]
        self.assertEqual(target["status"], "待核验")
        self.assertEqual(target.get("checked_on"), "2027-01-01")
        for marker in ("510—511", "771、780", "83号令第7—8、12、14—16", "第2、26"):
            self.assertIn(marker, target["verified_scope"])
        for risk in ("承揽人资质或生产条件不足", "材料提供责任不清", "返工和修理责任边界不清"):
            self.assertEqual(rows[risk]["checked_on"], "2026-12-30")
        self.assertFalse(report["unmatched_bindings"])

    def test_row_and_source_distinguish_quality_and_document_roles(self):
        line = next(l for l in (REF / "contract-types/03-service/work-contract.md").read_text().splitlines()
                    if l.startswith("| 成果目标与技术资料不完整 |"))
        for marker in ("第510条", "强制性国家标准", "推荐性国家标准", "行业标准",
                       "必要的技术资料", "委托方", "提供前", "自我声明公开"):
            self.assertIn(marker, line)
        page = (REF / "work-contract-output-standard-legal-sources.md").read_text()
        for marker in ("第511条", "第771条", "第780条", "第15条", "委托方",
                       "提供产品或服务前", "第14条", "不得低于", "第36条",
                       "2018-01-01", "2021-01-01", "2024-01-01",
                       "旧第62条", "旧13号令", "用于销售", "出口",
                       "不当然", "历史"):
            self.assertIn(marker, page)
