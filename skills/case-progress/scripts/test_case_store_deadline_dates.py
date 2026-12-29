#!/usr/bin/env python3
"""Offline CLI regression: calendar dates and explicit unverified deadlines."""
import datetime
import json
import unittest

import yaml

import test_case_store_set_fields as fixtures


class DeadlineDatesTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.SetFieldsTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def run_cli(self, *args):
        return self.f.run_cli(*args)

    def add(self, end, *args):
        return self.run_cli("add-deadline", self.f.case_id, "合成上诉期限", "--end", end, *args)

    def show(self):
        result = self.run_cli("show", self.f.case_id)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)["法定期限"]

    def seed(self, date, **fields):
        data = self.f.data()
        data["法定期限"][0].update({"截止日期": date, **fields})
        self.f.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")

    def test_real_leap_day_and_alert(self):
        end = "2028-02-29"
        result = self.add(end, "--start", "2028-02-01")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.run_cli("validate", self.f.case_id).returncode, 0)
        row = self.show()[-1]
        self.assertEqual(row["截止日期"], end)
        self.assertIsInstance(row["剩余天数"], int)
        self.assertFalse(row["日期待核"])
        expected = "red" if row["剩余天数"] <= 7 else "orange" if row["剩余天数"] <= 30 else "normal"
        self.assertEqual(row["告警"], expected)

    def test_near_deadline_still_red(self):
        result = self.add((datetime.date.today() + datetime.timedelta(days=3)).isoformat())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.show()[-1]["告警"], "red")

    def test_invalid_and_month_only_new_end_refused_without_write(self):
        for end in ("2027-02-29", "2027-13-01", "2027-04-31", "2027-02", "0000-01-01", "2027-01-01\n"):
            with self.subTest(end=end):
                before = self.f.ledger.read_bytes()
                result = self.add(end)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("有效 YYYY-MM-DD", result.stderr)
                self.assertEqual(self.f.ledger.read_bytes(), before)

    def test_invalid_or_month_only_new_start_refused_without_write(self):
        for start in ("2027-02-29", "2027-13-01", "2027-02"):
            with self.subTest(start=start):
                before = self.f.ledger.read_bytes()
                result = self.add("2028-02-29", "--start", start)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("--start", result.stderr)
                self.assertEqual(self.f.ledger.read_bytes(), before)

    def test_bad_calendar_date_cannot_be_written_through_set_fields(self):
        for field in ("截止日期", "起算日期"):
            with self.subTest(field=field):
                rows = self.f.data()["法定期限"]
                rows[0][field] = "2027-02-29"
                before = self.f.ledger.read_bytes()
                result = self.f.set_fields({"法定期限": rows})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("日历日期非法", result.stderr)
                self.assertEqual(self.f.ledger.read_bytes(), before)

    def test_existing_invalid_date_reports_pending_and_validation_failure(self):
        self.seed("2027-02-29")
        before = self.f.ledger.read_bytes()
        result = self.run_cli("validate", self.f.case_id)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("日历日期非法", result.stdout)
        row = self.show()[0]
        self.assertTrue(row["日期待核"])
        self.assertIsNone(row["剩余天数"])
        self.assertIsNone(row["告警"])
        self.assertEqual(self.f.ledger.read_bytes(), before)

    def test_legacy_valid_month_is_retained_with_warning_not_normal(self):
        self.seed("2027-02")
        before = self.f.ledger.read_bytes()
        result = self.run_cli("validate", self.f.case_id)
        self.assertEqual(result.returncode, 0)
        self.assertIn("只有月份", result.stdout)
        row = self.show()[0]
        self.assertTrue(row["日期待核"])
        self.assertIsNone(row["告警"])
        listed = self.run_cli("list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        case = json.loads(listed.stdout)[0]
        self.assertEqual(case["待核期限"], 1)
        self.assertEqual(case["临期期限"], 0)
        self.assertEqual(self.f.ledger.read_bytes(), before)
        updated = self.f.set_fields({"上下文": {"备注": "月级日期保留待核"}})
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.assertIn("只有月份", updated.stdout)
        self.assertEqual(self.f.data()["法定期限"][0]["截止日期"], "2027-02")

    def test_cancelled_and_done_are_not_active_pending_deadlines(self):
        for field in ({"抵消标记": "后续通知"}, {"状态": "done"}):
            self.seed("2027-02", **field)
            row = self.show()[0]
            self.assertFalse(row["日期待核"])
            self.assertIsNone(row["告警"])
            self.assertEqual(json.loads(self.run_cli("list").stdout)[0]["待核期限"], 0)
            self.f.reset()


if __name__ == "__main__":
    unittest.main(verbosity=2)
