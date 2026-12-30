"""Check source binding and scope using synthetic documentation data."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class EquipmentDevelopmentInternalContractingSources(unittest.TestCase):
    def test_pending_and_prior_scope(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "equipment-development-internal-contracting-legal-sources.md"]
        self.assertEqual(len(rows), 26)
        self.assertEqual(len({r["file"] for r in rows}), 4)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        self.assertTrue(any(r.get("source_doc") == "construction-legal-sources.md" for r in result["rows"]))

    def test_equipment_safety_and_finance(self):
        doc = (ROOT / "references/equipment-development-internal-contracting-legal-sources.md").read_text()
        for marker in ("普通租赁出租人按约交付", "第750条承租人占有期负维修义务",
                       "至少6个月受指导实习", "连续作业不得超过4小时", "间隔休息不少于1小时",
                       "并废止建质〔2008〕75号", "验收合格起30日内", "2026-06-01"):
            self.assertIn(marker, doc)

    def test_development_and_wages(self):
        ref = ROOT / "references"
        doc = (ref / "equipment-development-internal-contracting-legal-sources.md").read_text()
        for marker in ("不得由施工单位垫资建设", "超过已批准可研投资估算10%", "仅分固定数量房屋为房屋买卖",
                       "仅收固定货币为借款", "仅以租赁或他种形式使用房屋为房屋租赁",
                       "预售款充抵投资参与利润分配请求不支持", "绝非允许无证开发",
                       "不得将实际劳动工资、农民工工资或保障义务绑定项目回款"):
            self.assertIn(marker, doc)
        table = (ref / "contract-types/11-construction/internal-contracting.md").read_text()
        self.assertIn("不以项目回款或审计为支付前提", table)


if __name__ == "__main__":
    unittest.main()
