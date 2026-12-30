"""Check legal-source scope and conservative binding on synthetic data."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class EmploymentFormsSources(unittest.TestCase):
    def test_pending_and_prior_scope(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "employment-forms-legal-sources.md"]
        self.assertEqual(len(rows), 19)
        self.assertEqual(len({r["file"] for r in rows}), 3)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])

    def test_education_and_actual_employment(self):
        ref = ROOT / "references"
        doc = (ref / "employment-forms-legal-sources.md").read_text()
        self.assertIn("并非所有普通高校学生实习", doc)
        self.assertIn("2021-12-31", doc)
        self.assertIn("相对独立参与实际工作", doc)
        self.assertIn("原则上周期不超过1个月", doc)
        self.assertIn("未满16周岁岗位实习", doc)
        table = (ref / "contract-types/09-employment/internship.md").read_text()
        self.assertNotIn("不视为建立劳动关系", table)
        self.assertNotIn("不视为劳动报酬", table)

    def test_part_time_and_personal_tort(self):
        ref = ROOT / "references"
        doc = (ref / "employment-forms-legal-sources.md").read_text()
        for marker in ("同一用人单位一般平均每日不超过4小时", "每周累计不超过24小时", "最长15日", "各单位分别缴纳工伤保险", "限于个人之间形成劳务关系", "故意或重大过失", "接受方补偿后可向第三人追偿"):
            self.assertIn(marker, doc)
        table = (ref / "contract-types/09-employment/personal-service.md").read_text()
        self.assertNotIn("去工资化", table)
        self.assertNotIn("去从属化", table)
        self.assertIn("第三人造成", table)


if __name__ == "__main__":
    unittest.main()
