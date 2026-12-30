"""Verify actual reference rows and separate statutory conditions, not legal decisions."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class SaleConsumerSourceReferenceTests(unittest.TestCase):
    def test_exact_rows_and_prior_parent_bindings(self):
        result = inventory()
        rows = {r["risk"]: r for r in result["rows"]
                if r.get("source_doc") == "sale-consumer-legal-sources.md"}
        self.assertEqual(len(rows), 9)
        self.assertEqual(sum(r["status"] == "已核原文" for r in rows.values()), 7)
        self.assertEqual(sum(r["status"] == "待核验" for r in rows.values()), 2)
        self.assertFalse(result["unmatched_bindings"])
        for name, scope in (
            ("质量标准和验收路径不清", "2020修正买卖解释第12条"),
            ("所有权和风险转移时点不清", "第603—611、641条"),
            ("物流风险和签收规则不清", "法释〔2022〕8号第1条"),
            ("消费者退货规则与商品类型不匹配", "国务院令778号第19条"),
            ("退款时限和责任划分不清", "退货暂行办法第10—18条"),
            ("消费质量救济与无理由退货混同", "消保法第23—25条"),
        ):
            self.assertIn(scope, rows[name]["verified_scope"])
        for name in ("订单成立时点不明确", "重条款显著提示不足", "付款条件和账期控制失衡"):
            r, = [r for r in result["rows"] if r["risk"] == name]
            self.assertIn(r["source_doc"], ("general-contract-legal-sources.md",
                                            "current-commercial-legal-sources.md"))

    def test_source_and_actual_rule_separation(self):
        ref = ROOT / "references"
        page = (ref / "sale-consumer-legal-sources.md").read_text()
        for marker in ("国务院令778号", "2024-07-01", "法释〔2022〕8号",
                       "2022-03-15", "法释〔2020〕17号", "不变期间，不是诉讼时效",
                       "有质量保证期则适用该保证期", "卖方知道或应当知道",
                       "反证可推翻", "不是所有虚拟商品", "不得默认同意",
                       "在线下载或消费者拆封", "法定例外不排除质量救济",
                       "七日从签收次日开始算", "七日内退款", "门槛15日当付款期限",
                       "非全部商品六个月质保"):
            self.assertIn(marker, page)
        order = (ref / "contract-types/07-internet/order-agreement.md").read_text()
        self.assertIn("消费者签收即认可商品质量的经营者格式条款无效", order)
        self.assertIn("从经营者收到退回商品之日起七日内退款", order)
        self.assertNotIn("平台/商家应于 X 日内按原支付路径退款", order)
