"""Source and scope checks for claim periods, notices and remedies."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class ClaimPeriodNoticeRemedySources(unittest.TestCase):
    def test_pending_with_existing_scope(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "claim-period-notice-remedy-legal-sources.md"]
        self.assertEqual(len(rows), 8)
        self.assertEqual(len({r["file"] for r in rows}), 5)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        for doc in ("general-contract-legal-sources.md", "guarantee-legal-sources.md", "technology-ip-legal-sources.md"):
            self.assertTrue(any(r.get("source_doc") == doc for r in result["rows"]))

    def test_claim_period_not_same_as_notice_or_security(self):
        ref = ROOT / "references"
        doc = (ref / "claim-period-notice-remedy-legal-sources.md").read_text()
        for marker in ("不能仅以约定X日不索赔", "预先放弃时效利益无效", "不等于一般投资损害赔偿亦无时效",
                       "普通催收及对债务人的诉讼时效中断不能替代保证期间法定行权",
                       "不能以仅签收当然恢复", "不能直接将承揽的任意解除规则套技术开发"):
            self.assertIn(marker, doc)
        self.assertNotIn("核心保证在法定最长时效内持续有效", (ref / "contract-types/12-corporate-investment/investment-agreement.md").read_text())

    def test_evidence_and_judicial_service_scope(self):
        doc = (ROOT / "references/claim-period-notice-remedy-legal-sources.md").read_text()
        for marker in ("电子签名法接收时间概念与民法典意思表示生效时间", "信件/数据电文到达或应当到达",
                       "不等同于合同各方私人发通知", "不以发送截屏替代到达证据"):
            self.assertIn(marker, doc)


if __name__ == "__main__":
    unittest.main()
