#!/usr/bin/env python3
"""Offline regression: case-store cannot write dates rejected by dashboard."""
import yaml
import unittest

import test_case_store_set_fields as fixtures


class DashboardDateContractTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.SetFieldsTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def test_add_task_rejects_invalid_calendar_dates(self):
        for date in ("2027-02-29", "2027-13-01", "2027-04-31",
                     "2027-02", "2027-01-01\n", ""):
            with self.subTest(date=date):
                before = self.f.ledger.read_bytes()
                result = self.f.run_cli("add-task", self.f.case_id, "合成待办", "--deadline", date)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("--deadline", result.stderr)
                self.assertEqual(self.f.ledger.read_bytes(), before)

    def test_add_task_allows_leap_day_and_omitted_deadline(self):
        for args, expected in ((("--deadline", "2028-02-29"), "2028-02-29"), ((), None)):
            with self.subTest(args=args):
                result = self.f.run_cli("add-task", self.f.case_id, "合成待办", *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.f.data()["任务"][-1]["截止日期"], expected)

    def test_set_fields_rejects_dates_dashboard_cannot_render(self):
        for section, field, index, values in (
            ("任务", "截止日期", 1, ("2027-02-29", "2027-13")),
            ("案件时间线", "日期", 1, ("2027-02-29", "2027-13")),
            ("开庭与听证", "日期", 0, ("2027-02-29", "2027-02", "2028-02-29\n")),
        ):
            for value in values:
                with self.subTest(section=section, value=value):
                    rows = self.f.data()[section]
                    rows[index][field] = value
                    before = self.f.ledger.read_bytes()
                    result = self.f.set_fields({section: rows}, actor="user")
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    self.assertIn("日期", result.stderr)
                    self.assertEqual(self.f.ledger.read_bytes(), before)

    def test_valid_months_remain_allowed_for_task_and_timeline(self):
        for section, field, index in (("任务", "截止日期", 1), ("案件时间线", "日期", 1)):
            with self.subTest(section=section):
                rows = self.f.data()[section]
                rows[index][field] = "2028-02"
                result = self.f.set_fields({section: rows}, actor="user")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.f.data()[section][index][field], "2028-02")

    def test_validate_detects_existing_bad_date_without_writing(self):
        self.f.initial["任务"][1]["截止日期"] = "2027-02-29"
        self.f.ledger.write_text(yaml.safe_dump(self.f.initial, allow_unicode=True, sort_keys=False), encoding="utf-8")
        before = self.f.ledger.read_bytes()
        result = self.f.run_cli("validate", self.f.case_id)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("日期", result.stdout)
        self.assertEqual(self.f.ledger.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
