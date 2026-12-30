"""Check exact pending records and scope-specific legal risk wording."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class FoodStorageHourlyWageSources(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "food-storage-hourly-wage-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P0" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        for name in ("transport-storage-legal-sources.md", "employment-forms-legal-sources.md"):
            self.assertTrue(any(r.get("source_doc") == name for r in result["rows"]))

    def test_food_storage_roles(self):
        ref = ROOT / "references"
        doc = (ref / "food-storage-hourly-wage-legal-sources.md").read_text()
        for marker in ("2025-12-01起", "2019-12-01施行", "审核受托方保障能力与监督履行义务", "结束后2年", "自取得营业执照之日起30个工作日", "不能将专门运输准运证套在全部食品仓储上"):
            self.assertIn(marker, doc)
        row = next(line for line in (ref / "contract-types/03-service/storage-custody.md").read_text().splitlines() if line.startswith("| 标的物合法性不明 |"))
        self.assertIn("特殊温湿度食品贮存的非食品生产经营者另核备案，不套普通仓储", row)

    def test_wage_scope(self):
        ref = ROOT / "references"
        doc = (ref / "food-storage-hourly-wage-legal-sources.md").read_text()
        for marker in ("小时标准对应非全日制", "同省不同区域可有不同标准", "工资期间生效的正式地方小时标准", "排除延时工资、特殊工况津贴以及法定福利待遇", "不直接以月标准折算", "不可扩张成任意扣薪"):
            self.assertIn(marker, doc)
        row = next(line for line in (ref / "contract-types/09-employment/part-time-employment.md").read_text().splitlines() if line.startswith("| 低于最低小时工资或拖延支付 |"))
        self.assertIn("工资期间有效的小时标准，不以月标准换算", row)
