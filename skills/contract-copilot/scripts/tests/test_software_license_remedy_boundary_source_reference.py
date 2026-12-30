"""Check software commercial use and statutory remedy boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class SoftwareLicenseRemedyBoundary(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "software-license-remedy-boundary-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        self.assertTrue(any(r.get("source_doc") == "technology-ip-legal-sources.md" for r in result["rows"]))

    def test_use_and_counting(self):
        doc = (ROOT / "references/software-license-remedy-boundary-legal-sources.md").read_text()
        for marker in ("未经许可或超过许可范围商业使用软件", "仅属服务计费或其他合同约定", "不应一概把计量或SLA争议认成著作权侵权", "纯在线服务访问不当然", "合法复制品持有人"):
            self.assertIn(marker, doc)

    def test_statutory_remedy(self):
        doc = (ROOT / "references/software-license-remedy-boundary-legal-sources.md").read_text()
        for marker in ("2026-05-01施行", "原法释〔2021〕4号同时废止", "施行后申请或决定再审的案件不适用新解释", "因故意或重大过失导致对方财产损失", "故意侵害知识产权且情节严重", "法定赔偿数额不得作为惩罚性赔偿基数", "不自动使用五倍", "与合同债权时效不同"):
            self.assertIn(marker, doc)
        row = next(x for x in (ROOT / "references/contract-types/04-ip/software-license.md").read_text().splitlines() if x.startswith("| 责任限制条款过宽 |"))
        self.assertIn("不能靠内部责任帽自动排除", row)
