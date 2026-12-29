"""Offline regression: legal legacy month-only deadlines stay pending, not hidden."""
import copy
import datetime as dt
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import yaml

import dashboard_server as server

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "case-progress" / "scripts"))
import test_case_store_set_fields as fixtures


class PendingDeadlineDateTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SetFieldsTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        f = self.fixture
        base_row = f.initial["法定期限"][0]
        base_row["截止日期"] = "2028-02"
        f.initial["法定期限"].extend([
            {**base_row, "名称": "合成已完成", "状态": "done"},
            {**base_row, "名称": "合成已抵消", "抵消标记": "合成抵消说明"},
        ])
        f.reset()
        self.before = f.ledger.read_bytes()
        good = copy.deepcopy(f.initial)
        good["meta"]["案件短码"] = "261208"
        good["法定期限"] = [{**base_row, "截止日期": "2028-02-29"}]
        self.other = f.root / "261208 合成案" / f.ledger.parent.name / f.ledger.name
        self.other.parent.mkdir(parents=True)
        self.other.write_text(yaml.safe_dump(good, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self.other_before = self.other.read_bytes()
        date_class = dt.date

        class Clock(date_class):
            @classmethod
            def today(cls):
                return date_class(2028, 2, 22)

        for context in [
            patch.multiple(server, ROOT=f.root, _CASE_CACHE=None, _CACHE_TS=0, _CACHE_DAY=None),
            patch.object(server.datetime, "date", Clock),
            patch.object(server, "fetch_apple_events", return_value=([], None, False)),
        ]:
            context.start()
            self.addCleanup(context.stop)

    def request(self, endpoint):
        handler = server.Handler.__new__(server.Handler)
        handler.path = endpoint
        handler._send = Mock()
        handler.do_GET()
        handler._send.assert_called_once()
        return handler._send.call_args.args

    def test_case_store_allows_legacy_month_without_rewriting(self):
        f = self.fixture
        result = f.run_cli("validate", f.case_id)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("只有月份", result.stdout)
        self.assertEqual(f.ledger.read_bytes(), self.before)

    def test_five_views_keep_normal_case_and_separate_pending_month(self):
        f = self.fixture
        endpoints = (f"/api/v1/case/{f.case_id}", "/api/v1/focus", "/api/v1/overview",
                     "/api/v1/cases", "/api/v1/calendar")
        replies = {}
        for endpoint in endpoints:
            status, body = self.request(endpoint)
            with self.subTest(endpoint=endpoint):
                self.assertEqual(status, 200, body)
            if status == 200:
                replies[endpoint] = body
        if len(replies) != len(endpoints):
            return
        case = replies[endpoints[0]]
        self.assertEqual(len(case["deadlines"]), 3)
        active, done, offset = case["deadlines"]
        self.assertEqual((active["end_date"], active["days_left"], active["level"]),
                         ("2028-02", None, "pending"))
        self.assertTrue(active["date_pending"])
        for inactive in (done, offset):
            self.assertEqual(inactive["end_date"], "2028-02")
            self.assertIsNone(inactive["days_left"])
            self.assertEqual(inactive["level"], "none")
            self.assertFalse(inactive["date_pending"])

        focus = replies["/api/v1/focus"]
        self.assertEqual(focus["pending_deadline_count"], 1)
        self.assertEqual([d["case_id"] for d in focus["pending_deadlines"]], [f.case_id])
        self.assertEqual([(d["case_id"], d["days_left"]) for d in focus["red_deadlines"]],
                         [("261208", 7)])

        overview = replies["/api/v1/overview"]
        self.assertEqual(overview["totals"]["cases"], 2)
        self.assertEqual(overview["totals"]["pending_deadlines"], 1)
        self.assertEqual([d["case_id"] for d in overview["pending_deadlines"]], [f.case_id])
        self.assertEqual([(d["case_id"], d["days_left"]) for d in overview["deadlines"]],
                         [("261208", 7)])

        cases = {c["id"]: c for c in replies["/api/v1/cases"]}
        self.assertEqual(set(cases), {f.case_id, "261208"})
        self.assertIsNone(cases[f.case_id]["nearest_deadline"])
        self.assertEqual(cases[f.case_id]["pending_deadline_count"], 1)
        self.assertEqual(cases[f.case_id]["pending_deadlines"][0]["end_date"], "2028-02")
        self.assertEqual(cases["261208"]["pending_deadline_count"], 0)
        self.assertEqual(cases["261208"]["nearest_deadline"]["days_left"], 7)

        calendar = replies["/api/v1/calendar"]
        self.assertEqual(calendar["pending_deadline_count"], 1)
        self.assertNotIn("2028-02", calendar["days"])
        self.assertNotIn("2028-02-01", calendar["days"])
        self.assertTrue(any(ev["case_id"] == "261208" and ev["days_left"] == 7
                            for ev in calendar["days"]["2028-02-29"]))
        self.assertFalse(any(ev["kind"] == "deadline" and ev["case_id"] == f.case_id
                             for events in calendar["days"].values() for ev in events))
        self.assertEqual(f.ledger.read_bytes(), self.before)
        self.assertEqual(self.other.read_bytes(), self.other_before)

    def test_invalid_month_or_day_still_rejects_global_views(self):
        f = self.fixture
        for bad in ("2028-13", "2028-00", "2027-02-29"):
            with self.subTest(bad=bad):
                f.initial["法定期限"][0]["截止日期"] = bad
                f.reset()
                server.invalidate_case_cache()
                before = f.ledger.read_bytes()
                for endpoint in (f"/api/v1/case/{f.case_id}", "/api/v1/focus", "/api/v1/overview",
                                 "/api/v1/cases", "/api/v1/calendar"):
                    status, body = self.request(endpoint)
                    self.assertEqual(status, 422, body)
                self.assertEqual(f.ledger.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
