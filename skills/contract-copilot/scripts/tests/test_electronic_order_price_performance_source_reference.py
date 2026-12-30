"""Check order performance, pricing and cancellation source boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class ElectronicOrderPricePerformance(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "electronic-order-price-performance-legal-sources.md"]
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        for name in ("general-contract-legal-sources.md", "sale-consumer-legal-sources.md", "content-platform-legal-sources.md"):
            self.assertTrue(any(r.get("source_doc") == name for r in result["rows"]))

    def test_order_performance(self):
        ref = ROOT / "references"
        doc = (ref / "electronic-order-price-performance-legal-sources.md").read_text()
        for marker in ("库存不足、价格异常、风险控制系统提示本身均不当然产生解除权", "系统关闭订单不等于依法解除", "退款不当然消灭全部法定救济", "不把所有纯平台一概认定为销售者"):
            self.assertIn(marker, doc)
        row = next(line for line in (ref / "contract-types/07-internet/order-agreement.md").read_text().splitlines() if line.startswith("| 商家拒单或取消权过宽 |"))
        self.assertIn("不保留任意取消权", row)

    def test_price_promise_and_mistake(self):
        ref = ROOT / "references"
        doc = (ref / "electronic-order-price-performance-legal-sources.md").read_text()
        for marker in ("2026-04-10施行，有效期5年", "自建网站经营者及其他参与平台经济经营者的价格行为依第27条办理", "真实折减基准", "人民法院或者仲裁机构处理", "起90日内行使，自行为发生起5年", "不可当作民事重大误解或取消订单的授权"):
            self.assertIn(marker, doc)
        rows = (ref / "contract-types/07-internet/order-agreement.md").read_text().splitlines()
        self.assertIn("不以订单条款笼统排除依法应履行的承诺", next(x for x in rows if x.startswith("| 订单协议与商品页、促销规则脱节 |")))
        self.assertIn("行政价格欺诈排除情形不当然免除合同责任", next(x for x in rows if x.startswith("| 价格错误和促销口径处理缺失 |")))
