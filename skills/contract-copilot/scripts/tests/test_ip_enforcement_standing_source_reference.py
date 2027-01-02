"""Check procedure-specific IP enforcement source records."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class IpEnforcementStanding(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "ip-enforcement-standing-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        self.assertTrue(any(r.get("source_doc") == "technology-ip-legal-sources.md" for r in result["rows"]))

    def test_patent_procedure(self):
        ref = ROOT / "references"
        doc = (ref / "ip-enforcement-standing-legal-sources.md").read_text()
        for marker in ("2025-02-01起施行", "任何一方未就该侵权纠纷向法院起诉", "排他实施被许可人以专利权人不提出请求为条件", "合同另约或权利人另行授权例外", "不把行政裁决等同于法院判赔", "不等同所有民事案件的诉讼主体规则"):
            self.assertIn(marker, doc)
        row = next(line for line in (ref / "contract-types/04-ip/patent.md").read_text().splitlines() if line.startswith("| 维权权能和协作机制不清 |"))
        self.assertIn("民事诉权、行政裁决请求资格及诉前行为保全分别核", row)

    def test_trademark_procedure_time(self):
        ref = ROOT / "references"
        doc = (ref / "ip-enforcement-standing-legal-sources.md").read_text()
        for marker in ("2019-11-01施行，历史版本按时间效力适用", "注册人不起诉时可自行起诉", "普通被许可人须注册人明确授权", "均自2027-01-01施行，本次核2026商标法第74、79、80条", "不表示2020司法解释全篇自动失效或当然适用"):
            self.assertIn(marker, doc)
        row = next(line for line in (ref / "contract-types/04-ip/trademark-license.md").read_text().splitlines() if line.startswith("| 侵权维权和协作机制不足 |"))
        self.assertIn("诉前行为保全另核，不套专利行政裁决规则", row)
