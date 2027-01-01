"""Check housing project policy transitions and existing-home fund oversight."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class HousingSalesSystemFundSupervision(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "housing-sales-system-fund-supervision-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])

    def test_new_sales_system(self):
        ref = ROOT / "references"
        doc = (ref / "housing-sales-system-fund-supervision-legal-sources.md").read_text()
        for marker in ("2026-08-28发布之日起施行", "施行日之前已取得建设工程规划许可证", "预售条件、预售资金监管等按原有政策执行", "单体建筑须完成主体结构封顶", "优先选择现房销售", "不是全国一律禁止预售", "取得建筑工程施工许可证后", "未规定统一“少量”数值", "不授权将预售购房款变作定金"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/01-sale/commercial-housing.md").read_text().splitlines() if x.startswith("| 2026商品住房销售制度分流及现售定金监管未核 |"))
        self.assertIn("不以定金或备案代替法定预售许可", row)

    def test_existing_home_funds(self):
        ref = ROOT / "references"
        doc = (ref / "housing-sales-system-fund-supervision-legal-sources.md").read_text()
        for marker in ("存量房购房款原则上纳入资金监管账户", "经纪服务费用纳入监管是鼓励性安排", "客户交易结算资金专用存款账户", "交易资金支付方与经纪机构依法签章", "至少保存经纪服务合同5年", "私人存量买卖不直接套商品住房新预售或现售定金制", "不能以一般经纪专户取代"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/01-sale/secondhand-housing.md").read_text().splitlines() if x.startswith("| 资金监管和单据留痕不足 |"))
        self.assertIn("不将一般条件付款约定替代监管", row)
