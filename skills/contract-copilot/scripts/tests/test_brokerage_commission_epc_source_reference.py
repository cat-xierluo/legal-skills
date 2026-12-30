"""Check role-specific legal-source records and contract risk boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class BrokerageCommissionEpcSources(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "brokerage-commission-epc-legal-sources.md"]
        self.assertEqual(len(rows), 3)
        self.assertEqual(len({r["file"] for r in rows}), 3)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P0" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        for name in ("distribution-agency-legal-sources.md", "housing-property-legal-sources.md", "engineering-roles-legal-sources.md"):
            self.assertTrue(any(r.get("source_doc") == name for r in result["rows"]))

    def test_brokerage_and_commission_roles(self):
        ref = ROOT / "references"
        doc = (ref / "brokerage-commission-epc-legal-sources.md").read_text()
        for marker in ("2026-09-30起", "不再是草案或未来规则", "不得超越委托、转委托或变相转委托", "不能凭备案", "不等于统一另发房地产经纪经营许可证", "不得违规介入销售合同签订、资金划转", "第927条处理委托事务取得财产转交委托人", "不推定一切普通行纪法定须设独立银行专户", "禁止挪用、占用、借用和担保", "不得代收代付住房租金、押金"):
            self.assertIn(marker, doc)
        for filename, risk, marker in (("brokerage.md", "中介业务资质或合规边界不清", "职业中介许可与信息服务备案分开"), ("commission-agency.md", "行纪人履约能力和资金隔离不足", "不推所有普通行纪一律法定设专户")):
            row = next(line for line in (ref / "contract-types/03-service" / filename).read_text().splitlines() if line.startswith("| " + risk + " |"))
            self.assertIn(marker, row)

    def test_epc_document_scope(self):
        ref = ROOT / "references"
        doc = (ref / "brokerage-commission-epc-legal-sources.md").read_text()
        for marker in ("适用房屋建筑和市政基础设施项目", "企业投资项目在核准或备案后发包", "政府投资原则初步设计审批完成后发包", "适用招标时", "建设单位提供的资料和条件", "真实、准确、齐全的原始资料", "按实际消耗工作量核增付费用"):
            self.assertIn(marker, doc)
        row = next(line for line in (ref / "contract-types/11-construction/epc-contract.md").read_text().splitlines() if line.startswith("| 发包人要求书不完整 |"))
        self.assertIn("发包人要求、建设单位提供资料及条件分别列明", row)
