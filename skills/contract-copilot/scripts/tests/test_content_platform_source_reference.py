"""Verify precise content and platform source scopes without promoting pending bindings."""
from pathlib import Path
import sys
import unittest
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class ContentPlatformSources(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "content-platform-legal-sources.md"]
        self.assertEqual(len(rows), 8)
        self.assertEqual(len({r["file"] for r in rows}), 3)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        for doc in ("technology-ip-legal-sources.md", "general-contract-legal-sources.md", "data-personal-information-legal-sources.md"):
            self.assertTrue(any(r.get("source_doc") == doc for r in result["rows"]))

    def test_notice_and_rights_scope(self):
        doc = (ROOT / "references/content-platform-legal-sources.md").read_text()
        for marker in ("无明确约定则归受托人", "不把版权许可当肖像许可", "非电商的一般网络侵权不能套十五日", "不能认作固定等待期"):
            self.assertIn(marker, doc)
        user = (ROOT / "references/contract-types/07-internet/user-agreement.md").read_text()
        self.assertNotIn("平台收到有效通知后可按规则处理", user)

    def test_2026_platform_rules(self):
        doc = (ROOT / "references/content-platform-legal-sources.md").read_text()
        for marker in ("2026-02-01施行", "不包括向特定主体单独协商", "至少提前十五日", "申诉人要求人工判定时应人工处理", "不一律以部门规章推断所有合同条款无效"):
            self.assertIn(marker, doc)
