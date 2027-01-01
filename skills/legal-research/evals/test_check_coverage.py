import csv
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_coverage import COLUMNS, audit


class CoverageReviewTest(unittest.TestCase):
    def check_rows(self, *changes, expected=()):
        record = dict(zip(COLUMNS, [
            "R1", "规则的时间效力，供庭审", "示例规范原文第六段", "已校准",
            "履行日版本", "已核过渡安排", "充分", "两版对本项要求一致", "",
        ]))
        table = io.StringIO()
        writer = csv.DictWriter(table, fieldnames=COLUMNS)
        writer.writeheader()
        for update in changes:
            writer.writerow({**record, **update})
        table.seek(0)
        return audit(table, expected)

    def test_one_task_multiple_sources_and_open_gap(self):
        self.assertEqual(self.check_rows(
            {}, {"来源定位": "另一版本第七段"},
            {"编号": "R2", "核验状态": "已检索未命中", "来源定位": "相邻法院，按履行顺序检索",
             "充分性": "不足", "缺口与下一步": "未取得原判，补查审理法院"},
            expected=["R1", "R2"],
        ), [])

    def test_omission_and_inconsistent_rows(self):
        issues = self.check_rows({}, {"充分性": "不足", "缺口与下一步": "补查原文"}, expected=["R1", "R2"])
        self.assertTrue(any("R2" in issue for issue in issues))
        self.assertTrue(any("不一致" in issue for issue in issues))

    def test_no_finding_or_summary_cannot_carry_a_conclusion(self):
        for status in ("未检索", "已检索未命中", "已检索待校验"):
            with self.subTest(status=status):
                self.assertTrue(self.check_rows({"核验状态": status}))

    def test_one_question_has_one_summary_across_sources(self):
        issues = self.check_rows({}, {
            "来源定位": "另一版本第七段", "可用结论及理由": "两版对本项要求相反",
            "缺口与下一步": "须补查过渡条款",
        })
        self.assertEqual(len(issues), 2)
        self.assertTrue(any("可用结论及理由" in issue for issue in issues))
        self.assertTrue(any("缺口与下一步" in issue for issue in issues))

    def test_missing_checks(self):
        for field in ("来源定位", "适用时点", "反向检验", "可用结论及理由"):
            with self.subTest(field=field):
                self.assertTrue(self.check_rows({field: ""}))
        self.assertTrue(self.check_rows({"充分性": "部分充分"}))
        self.assertFalse(self.check_rows({"充分性": "部分充分", "缺口与下一步": "仅核旧版，补核新版"}))

    def test_pending_source_requires_a_locator_even_with_verified_source(self):
        summary = {"充分性": "部分充分", "可用结论及理由": "仅核旧版",
                   "缺口与下一步": "补核新版"}
        issues = self.check_rows(summary, {
            **summary, "核验状态": "已检索待校验", "来源定位": "  ", "适用时点": "",
        }, expected=["R1"])
        self.assertTrue(any("未校验" in issue and "来源定位" in issue for issue in issues))

    def test_pending_source_requires_locator_even_when_rating_is_sufficient(self):
        issues = self.check_rows({}, {
            "核验状态": "已检索待校验", "来源定位": "  ", "适用时点": "",
        }, expected=["R1"])
        self.assertTrue(any("尚未校验" in issue and "来源定位" in issue for issue in issues))

    def test_pending_only_requires_locator_but_not_known_effective_date(self):
        pending = {"核验状态": "已检索待校验", "适用时点": "",
                   "充分性": "不足", "可用结论及理由": "",
                   "缺口与下一步": "只有摘要，回查原文"}
        self.assertEqual(self.check_rows({**pending, "来源定位": "合成查询Q1第3条摘要"}), [])
        self.assertTrue(self.check_rows({**pending, "来源定位": ""}))
        # No search has been performed; no source locator is invented.
        self.assertEqual(self.check_rows({**pending, "核验状态": "未检索", "来源定位": ""}), [])

    def test_empty_or_ambiguous_input(self):
        self.assertTrue(self.check_rows())
        with self.assertRaises(ValueError):
            audit(io.StringIO("编号,编号\nR1,R2\n"))


if __name__ == "__main__":
    unittest.main()
