"""Test the distinct scope of professional-engineering source references."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class EngineeringRolesSources(unittest.TestCase):
    def test_bindings_pending_and_other_construction_untouched(self):
        result = inventory()
        rows = [r for r in result["rows"]
                if r.get("source_doc") == "engineering-roles-legal-sources.md"]
        self.assertEqual(len(rows), 14)
        self.assertEqual(len({r["file"] for r in rows}), 3)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        ref = ROOT / "references/contract-types/11-construction"
        for name in ("construction.md", "subcontracting.md"):
            self.assertIn("construction-legal-sources.md", (ref / name).read_text())
            self.assertNotIn("engineering-roles-legal-sources.md", (ref / name).read_text())

    def test_scope_and_design_change(self):
        text = (ROOT / "references/engineering-roles-legal-sources.md").read_text()
        for marker in ("房屋建筑和市政基础设施", "2020-03-01", "部门规范性文件",
                       "不能把施工合同无效", "同一项目的代建", "共同签订总承包合同",
                       "经原单位书面同意", "原审批机关批准", "实际额外工作量增费"):
            self.assertIn(marker, text)

    def test_supervision_authority_and_liability(self):
        ref = ROOT / "references"
        page = (ref / "engineering-roles-legal-sources.md").read_text()
        for marker in ("不能一概禁止设计与监理兼任", "总监理工程师签字",
                       "不等于监理签字自动确定民事结算债务", "拒不整改或拒不停工",
                       "及时报有关主管部门", "不自动认定所有普通过失限额有效"):
            self.assertIn(marker, page)
        table = (ref / "contract-types/11-construction/supervision.md").read_text()
        self.assertIn("签字不自动等同民事结算确认", table)
        self.assertIn("不得以业主批准为前置", table)


if __name__ == "__main__":
    unittest.main()
