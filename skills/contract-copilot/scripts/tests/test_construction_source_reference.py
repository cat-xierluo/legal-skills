"""Static scope and historical source binding regressions, not adjudication."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class ConstructionSourceReferenceTests(unittest.TestCase):
    def test_construction_rows_and_prior_payment_bindings(self):
        result = inventory()
        rows = {r["risk"]: r for r in result["rows"]
                if r.get("source_doc") == "construction-legal-sources.md"}
        self.assertEqual(len(rows), 15)
        self.assertEqual(sum(r["status"] == "已核原文" for r in rows.values()), 10)
        self.assertEqual(sum(r["status"] == "待核验" for r in rows.values()), 5)
        self.assertFalse(result["unmatched_bindings"])
        for name, scope in (
            ("招投标或合同效力基础存在瑕疵", "第1—2、23条"),
            ("工程价款优先受偿主体、范围和期间未核", "第17—21、23条"),
            ("解除或无效未完工的质保金起算未核", "第14、23条"),
            ("违法转包分包折价补偿请求对象未核", "第3—4、6—8、23条"),
            ("农民工工资和实名制管理不到位", "国务院令724号"),
        ):
            self.assertIn(scope, rows[name]["verified_scope"])
        for name in ("进度款、质保金和结算款节点模糊", "进度款、结算款和质保金口径不清"):
            r, = [r for r in result["rows"] if r["risk"] == name]
            self.assertEqual(r["source_doc"], "current-commercial-legal-sources.md")
            self.assertEqual(r["status"], "待核验")

    def test_formal_source_and_conflicting_historical_rules(self):
        source = (ROOT / "references/construction-legal-sources.md").read_text()
        for marker in (
            "法释〔2026〕12号", "2026-06-30", "新受理的一审",
            "施行前已受理案件", "旧司法解释与新解释冲突",
            "非合同相对人的发包人不当然承担", "代位权条件",
            "不能与违法分包一概合并", "最长自提交竣工结算文件之日起一年",
            "不得将这个规则误作所有工程自动一年付款期", "最长18个月，自应付款日起算",
            "不是从竣工日统一计算", "退场后才解除则从解除时起算",
            "不得把实际施工人项目工程款、折价补偿和工人工资混作一项",
        ):
            self.assertIn(marker, source)
