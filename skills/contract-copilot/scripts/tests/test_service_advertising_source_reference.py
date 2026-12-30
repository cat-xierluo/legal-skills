"""Check public service and advertising source scope, with no client data."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class ServiceAdvertisingSources(unittest.TestCase):
    def test_scope_pending_and_prior_bindings(self):
        result = inventory()
        rows = [r for r in result["rows"]
                if r.get("source_doc") == "service-advertising-legal-sources.md"]
        self.assertEqual(len(rows), 19)
        self.assertEqual(len({r["file"] for r in rows}), 3)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        ref = ROOT / "references/contract-types/03-service"
        general = (ref / "general-service.md").read_text()
        work = (ref / "work-contract.md").read_text()
        self.assertEqual(general.count("general-contract-legal-sources.md"), 2)
        self.assertEqual(general.count("data-personal-information-legal-sources.md"), 1)
        self.assertEqual(general.count("current-commercial-legal-sources.md"), 1)
        self.assertEqual(work.count("current-commercial-legal-sources.md"), 1)

    def test_entrustment_work_distinct(self):
        text = (ROOT / "references/service-advertising-legal-sources.md").read_text()
        for marker in ("不是委托第923条的仅选任指示责任",
                       "未同意或追认", "无偿委托赔不当解除时点的直接损失",
                       "有偿委托赔直接损失和合同履行可得利益",
                       "独立区分第928条相应报酬与第933条解除损失",
                       "不能代入委托双方任意解除", "不等同数据转委托许可"):
            self.assertIn(marker, text)

    def test_advertising_and_livestream_scope(self):
        text = (ROOT / "references/service-advertising-legal-sources.md").read_text()
        for marker in ("2023-05-01", "2026-02-01", "生命健康",
                       "其他品类须核明知/应知", "发布终了起至少3年",
                       "服务终了起至少3年", "交易完成起至少3年",
                       "直播结束至少3年", "非当然所有直播都是商业广告",
                       "持续提示", "不得通过虚假交易评价"):
            self.assertIn(marker, text)
        table = (ROOT / "references/contract-types/03-service/advertising-service.md").read_text()
        self.assertIn("直播电商实际角色核验与法定义务未核", table)
        self.assertIn("互联网广告可识别与用户选择保护未核", table)


if __name__ == "__main__":
    unittest.main()
