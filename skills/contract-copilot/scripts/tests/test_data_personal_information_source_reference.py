"""Verify exact public data-law reference bindings, not legal adjudication."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class DataPersonalInformationSourceTests(unittest.TestCase):
    def test_exact_bindings_and_scope(self):
        result = inventory()
        rows = {r["risk"]: r for r in result["rows"]
                if r.get("source_doc") == "data-personal-information-legal-sources.md"}
        self.assertEqual(len(rows), 20)
        self.assertEqual(sum(r["status"] == "已核原文" for r in rows.values()), 9)
        self.assertEqual(sum(r["status"] == "待核验" for r in rows.values()), 11)
        self.assertFalse(result["unmatched_bindings"])
        for name, scope in (
            ("收集范围与处理目的过于概括", "个人信息保护法第5—6、13—18条"),
            ("共享、委托处理和跨境传输混写", "网络数据安全管理条例第12条"),
            ("数据出境法定条件与豁免未核", "两部门令20号第5—8条"),
            ("保存期限和删除规则缺失", "网络数据安全管理条例第24条"),
            ("未成年人信息处理规则缺失", "未成年人网络保护条例第31—38条"),
            ("网络安全运维事件报告与协助缺失", "国家网络安全事件报告管理办法第4—5条"),
        ):
            self.assertIn(scope, rows[name]["verified_scope"])
        self.assertEqual(rows["数据出境法定条件与豁免未核"]["status"], "待核验")

    def test_distinct_roles_and_legal_conditions(self):
        ref = ROOT / "references"
        page = (ref / "data-personal-information-legal-sources.md").read_text()
        for marker in (
            "2026-01-01", "2025-01-01", "国务院令790号", "市场监管总局令20号",
            "第13条不只有同意", "告知独立于同意", "未满14岁信息属于敏感信息",
            "其他未成年人不当然", "个人可向任一方行使权利",
            "未经处理者同意不得转委托", "返还或删除个人信息、不得保留",
            "三年的是处理记录", "只保留存储与必要安全措施",
            "每年1月底前", "不把统一的24小时",
            "自当年1月1日起累计", "三种机制", "禁止数量拆分规避监管",
            "生效后10个工作日内", "继续使用须提前6个月申请",
            "三机制豁免直接等同于免告知", "不全盘废止旧文件",
        ):
            self.assertIn(marker, page)
        policy = (ref / "contract-types/07-internet/privacy-policy.md").read_text()
        self.assertIn("依法需同意时取单独同意", policy)
        self.assertIn("不把普通DPA或豁免当所有义务免除", policy)
        service = (ref / "contract-types/04-ip/software-license.md").read_text()
        self.assertIn("不得擅自保留使用受托个人信息", service)
