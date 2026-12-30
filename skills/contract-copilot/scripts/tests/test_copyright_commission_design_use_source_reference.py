"""Check commissioned work, copyright transfer and project use boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class CopyrightCommissionDesignUse(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "copyright-commission-design-use-legal-sources.md"]
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        self.assertTrue(any(r.get("source_doc") == "technology-ip-legal-sources.md" for r in result["rows"]))
        self.assertTrue(any(r.get("source_doc") == "engineering-roles-legal-sources.md" for r in result["rows"]))

    def test_commission_and_evidence(self):
        doc = (ROOT / "references/copyright-commission-design-use-legal-sources.md").read_text()
        for marker in ("2026-09-01施行", "相应委托使用为第12条", "2026修正解释第15条仅针对权属归受托方", "特定目的范围内免费使用", "一方已履行主要义务且对方接受", "不能只凭作品交付或支付创作费", "登记材料不当然确权或自动转让"):
            self.assertIn(marker, doc)

    def test_engineering_authorisation(self):
        doc = (ROOT / "references/copyright-commission-design-use-legal-sources.md").read_text()
        for marker in ("主要利用单位物质技术条件创作并由单位承担责任", "不能混同职工与单位的内部关系", "不因此授权复用于无关地块", "经原单位书面同意", "重大内容修改须经原审批机关批准", "版权许可、原单位书面同意和行政批准不互相替代"):
            self.assertIn(marker, doc)
        row = next(x for x in (ROOT / "references/contract-types/11-construction/survey-design.md").read_text().splitlines() if x.startswith("| 设计文件著作权和项目使用权不清 |"))
        self.assertIn("版权许可不替代", row)
