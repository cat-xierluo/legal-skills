#!/usr/bin/env python3
import concurrent.futures
import copy
import hashlib
import importlib.util
from unittest.mock import patch
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

import yaml

SCRIPT = Path(__file__).with_name("case_store.py")


class ChangeHearingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.case_id = "261207-A"
        self.case = self.root / f"{self.case_id} 合成案"
        self.ledger = self.case / "00 - 📅 日程管理/case.yaml"
        self.ledger.parent.mkdir(parents=True)
        self.basis_file = self.case / "08 - 法院送达/传票.pdf"
        self.basis_file.parent.mkdir(parents=True)
        self.basis_bytes = b"%PDF-1.4 synthetic summons"
        self.basis_file.write_bytes(self.basis_bytes)
        self.basis_sha = hashlib.sha256(self.basis_bytes).hexdigest()
        self.initial = {
            "meta": {"模板版本": "4.0", "业务领域": "诉讼", "案件短码": self.case_id},
            "案件基本信息": {"案件类型": "民事", "生命周期状态": "进行中", "程序阶段": "一审"},
            "当事人与代理": {}, "案件时间线": [], "费用信息": {}, "上下文": {}, "同步": {},
            "法定期限": [], "更新历史": [],
            "开庭与听证": [
                {"日期": "2026-12-20", "类型": "开庭", "事项": "合成已开庭", "次序": 1, "状态": "done", "source": "user"},
                {"日期": "2026-12-22", "类型": "开庭", "时间": "09:00", "地点": "合成法院", "法庭": "第三法庭",
                 "事项": "合成第一次开庭", "次序": 1, "来源文件": "08 - 法院送达/传票.pdf", "状态": "todo", "source": "user"},
                {"日期": "2026-12-22", "类型": "开庭", "时间": "14:00", "地点": "合成法院", "法庭": "第五法庭",
                 "事项": "合成第二次开庭", "次序": 2, "来源文件": "08 - 法院送达/传票.pdf", "状态": "todo", "source": "user"},
                {"日期": "2026-12-23", "类型": "开庭", "时间": "09:00", "地点": "合成法院", "法庭": "第二法庭",
                 "事项": "合成另一场开庭", "次序": 2, "状态": "todo", "source": "user"},
            ],
            "任务": [
                {"id": "task_001", "名称": "核对第二次开庭传票", "状态": "todo", "优先级": "high",
                 "截止日期": "2026-12-21", "负责人": "杨律师", "描述": "", "关联文件": None, "source": "user", "导入来源": None},
            ],
        }
        self.reset()

    def reset(self):
        self.ledger.write_text(
            yaml.safe_dump(self.initial, allow_unicode=True, sort_keys=False), encoding="utf-8")
        text = re.sub(r"'(\d{4}-\d{2}-\d{2})'", r"\1", self.ledger.read_text(encoding="utf-8"))
        self.ledger.write_text(text, encoding="utf-8")

    def revision(self):
        return hashlib.sha256(self.ledger.read_bytes()).hexdigest()

    def data(self):
        return yaml.safe_load(self.ledger.read_text(encoding="utf-8"))

    def request(self, action="reschedule", locator="2026-12-22|开庭|2", hearing=None, basis="default",
                expected=None, key="d" * 64, confirmed=True):
        if hearing is None:
            hearing = {"日期": "2026-12-29", "时间": "15:00"} if action != "cancel" else {}
        if basis == "default":
            basis = {"relativePath": "08 - 法院送达/传票.pdf", "sha256": self.basis_sha, "page": 1}
        return {"directory": self.case.name, "expectedRevision": self.revision() if expected is None else expected,
                "changeKey": key, "action": action, "locator": locator, "hearing": hearing, "basis": basis,
                "confirmed": confirmed}

    def call(self, request):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "change-hearing", "--root", str(self.root)],
            input=json.dumps(request, ensure_ascii=False), text=True, capture_output=True, timeout=20)
        receipt = json.loads(result.stdout if result.returncode == 0 else result.stderr)
        self.assertEqual(result.stderr if result.returncode == 0 else result.stdout, "")
        self.assertNotIn("合成第二次开庭", result.stdout + result.stderr)
        self.assertNotIn(str(self.root), result.stdout + result.stderr)
        return receipt

    def rejected(self, request, code):
        before = self.ledger.read_bytes()
        self.assertEqual(self.call(request), {"code": code})
        self.assertEqual(self.ledger.read_bytes(), before)

    def row(self, locator):
        return next(item for item in self.data()["开庭与听证"]
                    if f"{item['日期']}|{item['类型']}|{item['次序']}" == locator)

    def test_reschedule_records_previous_fields_and_keeps_everything_else(self):
        before = self.data()
        expected = self.revision()
        result = self.call(self.request())
        self.assertEqual(result, {"status": "changed", "action": "reschedule",
                                  "locator": "2026-12-29|开庭|2", "contentRevision": self.revision(), "viewsSynced": True})
        after = self.data()
        for section in set(before) - {"开庭与听证", "同步", "更新历史"}:
            self.assertEqual(after[section], before[section])
        self.assertEqual(len(after["开庭与听证"]), 4)
        moved = self.row("2026-12-29|开庭|2")
        self.assertEqual((moved["日期"], moved["时间"], moved["次序"], moved["状态"]), ("2026-12-29", "15:00", 2, "todo"))
        self.assertEqual((moved["地点"], moved["法庭"], moved["事项"], moved["来源文件"]),
                         ("合成法院", "第五法庭", "合成第二次开庭", "08 - 法院送达/传票.pdf"))
        history = moved["变更历史"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["previousLocator"], "2026-12-22|开庭|2")
        self.assertEqual(history[0]["previous"]["日期"], "2026-12-22")
        self.assertEqual(history[0]["previous"]["时间"], "14:00")
        self.assertEqual(history[0]["previous"]["事项"], "合成第二次开庭")
        self.assertEqual(history[0]["previousRevision"], expected)
        self.assertEqual(history[0]["basis"]["sha256"], self.basis_sha)
        self.assertEqual(history[0]["action"], "reschedule")
        self.assertEqual(history[0]["confirmedBy"], "user")
        self.assertEqual(history[0]["nextLocator"], result["locator"])
        self.assertEqual(after["更新历史"][-1]["动作"], "确认变更庭期")
        untouched = self.row("2026-12-22|开庭|1")
        self.assertNotIn("变更历史", untouched)

    def test_same_request_is_idempotent_and_changed_content_with_same_key_conflicts(self):
        first = self.call(self.request())
        before = self.ledger.read_bytes()
        again = self.call(self.request(expected=first["contentRevision"]))
        self.assertEqual(again, {"status": "existing", "action": "reschedule", "locator": "2026-12-29|开庭|2",
                                 "contentRevision": first["contentRevision"], "viewsSynced": True})
        self.assertEqual(self.ledger.read_bytes(), before)
        conflict = self.call({**self.request(expected=first["contentRevision"]), "hearing": {"日期": "2026-12-30"}})
        self.assertEqual(conflict, {"code": "IMPORT_CONFLICT"})
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_stale_revision_and_closed_case_leave_the_ledger_untouched(self):
        self.rejected(self.request(expected="0" * 64), "REVISION_CONFLICT")
        data = self.data()
        data["案件基本信息"]["生命周期状态"] = "已结案"
        self.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self.rejected(self.request(), "CASE_CLOSED")

    def test_reschedule_refuses_missing_ambiguous_done_and_type_changed_rows(self):
        self.rejected(self.request(locator="2027-01-01|开庭|1"), "HEARING_NOT_FOUND")
        self.rejected(self.request(locator="2026-12-20|开庭|1"), "HEARING_NOT_WRITABLE")
        self.rejected(self.request(hearing={"类型": "听证", "日期": "2026-12-29"}), "HEARING_TYPE_LOCKED")
        self.rejected(self.request(hearing={"日期": "2026-12-23"}), "HEARING_AMBIGUOUS")

    def test_add_appends_the_next_sequence_and_duplicate_candidates_are_rejected(self):
        before = self.data()
        hearing = {"日期": "2026-12-30", "时间": "09:30", "类型": "开庭", "事项": "合成第三次开庭",
                   "地点": "合成法院", "法庭": "第一法庭", "来源文件": "08 - 法院送达/传票.pdf"}
        result = self.call(self.request(action="add", locator=None, hearing=hearing))
        self.assertEqual(result, {"status": "changed", "action": "add", "locator": "2026-12-30|开庭|3",
                                  "contentRevision": self.revision(), "viewsSynced": True})
        after = self.data()
        self.assertEqual(len(after["开庭与听证"]), 5)
        added = self.row("2026-12-30|开庭|3")
        self.assertEqual((added["次序"], added["状态"], added["source"]), (3, "todo", "user"))
        self.assertEqual(added["变更历史"][0]["previousLocator"], None)
        self.assertEqual(added["变更历史"][0]["previous"], None)
        for section in ("任务", "法定期限", "案件时间线"):
            self.assertEqual(after[section], before[section])
        self.rejected(self.request(action="add", locator=None, hearing=hearing, key="e" * 64,
                                   expected=result["contentRevision"]), "DUPLICATE_CANDIDATE")
        self.rejected(self.request(action="add", locator=None, hearing={**hearing, "日期": "2026-13-01"},
                                   expected=result["contentRevision"]), "INVALID_REQUEST")

    def test_cancel_marks_only_this_hearing_and_leaves_tasks_alone(self):
        before = self.data()
        result = self.call(self.request(action="cancel", hearing={}))
        self.assertEqual(result, {"status": "changed", "action": "cancel", "locator": "2026-12-22|开庭|2",
                                  "contentRevision": self.revision(), "viewsSynced": True})
        after = self.data()
        self.assertEqual(self.row("2026-12-22|开庭|2")["状态"], "cancelled")
        self.assertEqual(after["任务"], before["任务"])
        self.assertEqual(self.row("2026-12-22|开庭|1")["状态"], "todo")
        self.assertEqual(self.row("2026-12-22|开庭|2")["变更历史"][0]["previous"]["时间"], "14:00")
        self.rejected(self.request(action="cancel", hearing={}, key="f" * 64,
                                   expected=result["contentRevision"]), "HEARING_NOT_WRITABLE")
        self.rejected(self.request(action="cancel", locator="2026-12-20|开庭|1", hearing={}, key="9" * 64), "HEARING_NOT_WRITABLE")

    def test_basis_must_be_the_same_file_and_inside_the_case(self):
        self.rejected(self.request(basis={"relativePath": "08 - 法院送达/传票.pdf", "sha256": "a" * 64}), "SOURCE_CHANGED")
        self.rejected(self.request(basis={"relativePath": "../outside.pdf", "sha256": self.basis_sha}), "INVALID_REQUEST")
        self.rejected(self.request(basis={"relativePath": "00 - 📅 日程管理/case.yaml",
                                          "sha256": hashlib.sha256(self.ledger.read_bytes()).hexdigest()}), "UNSAFE_PATH")
        result = self.call(self.request(basis=None))
        self.assertEqual(result["status"], "changed")
        self.assertIsNone(self.row("2026-12-29|开庭|2")["变更历史"][0]["basis"])
        self.assertIsNone(self.row("2026-12-29|开庭|2")["来源文件"])

    def test_confirmation_and_request_shape_are_required(self):
        self.rejected(self.request(confirmed=False), "INVALID_REQUEST")
        self.rejected({**self.request(), "extra": 1}, "INVALID_REQUEST")
        self.rejected(self.request(hearing={"日期": "2026-12-29", "次序": 3}), "INVALID_REQUEST")
        self.rejected(self.request(hearing={"日期": "2026-12-29", "时间": "25:00"}), "INVALID_REQUEST")
        self.rejected(self.request(hearing={"日期": "2026-12-29", "时间": "12:60"}), "INVALID_REQUEST")
        self.rejected(self.request(locator="2026-12-22|执行|2"), "INVALID_REQUEST")
        self.rejected(self.request(key="short"), "INVALID_REQUEST")

    def test_recovery_after_source_removed_and_manual_reschedule_clears_old_source(self):
        request = self.request()
        result = self.call(request)
        before = self.ledger.read_bytes()
        self.basis_file.unlink()
        self.assertEqual(self.call(request), {**result, "status": "existing"})
        self.assertEqual(self.ledger.read_bytes(), before)
        self.rejected(self.request(locator=result["locator"], hearing={"日期": "2026-12-30"},
                                   basis=None, key="a" * 64, confirmed=False), "INVALID_REQUEST")

    def test_new_hearing_accepts_legacy_missing_section(self):
        data = self.data()
        del data["开庭与听证"]
        self.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        receipt = self.call(self.request(action="add", locator=None,
            hearing={"日期": "2026-12-30", "类型": "听证", "事项": "合成听证"}, basis=None))
        self.assertEqual(receipt["locator"], "2026-12-30|听证|1")

    def test_unbound_source_and_blank_required_fields_are_rejected(self):
        self.rejected(self.request(hearing={"日期": None, "时间": "15:00"}), "INVALID_REQUEST")
        self.rejected(self.request(hearing={"日期": "2026-12-29", "类型": None}), "INVALID_REQUEST")
        self.rejected(self.request(hearing={"日期": "2026-12-29", "来源文件": "../other.pdf"}), "INVALID_REQUEST")
        self.rejected(self.request(hearing={"日期": "2026-12-29", "来源文件": "other.pdf"}), "INVALID_REQUEST")
        self.rejected(self.request(action="add", locator="2026-12-22|开庭|2",
            hearing={"日期":"2026-12-30","类型":"开庭","事项":"合成庭期"}), "INVALID_REQUEST")
        self.rejected(self.request(hearing={"日期": "2026-12-22", "时间": "14:00"}), "INVALID_REQUEST")

    def test_cancelled_view_remains_visible_as_cancelled(self):
        view = self.ledger.with_name("案件视图.md")
        view.write_text("旧视图", encoding="utf-8")
        self.assertEqual(self.call(self.request(action="cancel", hearing={}))["status"], "changed")
        self.assertIn("已取消", view.read_text(encoding="utf-8"))

    def test_legacy_missing_status_can_be_confirmed(self):
        data = self.data()
        del data["开庭与听证"][2]["状态"]
        self.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        receipt = self.call(self.request())
        row = self.row(receipt["locator"])
        self.assertEqual(row["状态"], "todo")
        self.assertIsNone(row["变更历史"][0]["previous"]["状态"])

    def test_second_identical_reschedule_after_returning_is_allowed(self):
        first = self.call(self.request(basis=None))
        second = self.call(self.request(locator=first["locator"], hearing={"日期": "2026-12-22", "时间": "14:00"},
                                       basis=None, key="a" * 64))
        third = self.call(self.request(locator=second["locator"], basis=None, key="b" * 64))
        self.assertEqual(third["status"], "changed")
        self.assertEqual(len(self.row(third["locator"])["变更历史"]), 3)

    def test_derivative_refresh_failure_is_reported_and_recoverable(self):
        spec = importlib.util.spec_from_file_location("case_store", SCRIPT)
        store = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(store)
        view = self.ledger.with_name("案件视图.md")
        view.write_text("旧视图", encoding="utf-8")
        req = self.request(action="cancel", hearing={})
        with patch.object(store, "render_md", side_effect=OSError("synthetic failure")):
            receipt = store.import_change_hearing(self.root, req)
        self.assertEqual(receipt["status"], "changed")
        self.assertFalse(receipt["viewsSynced"])
        saved = self.ledger.read_bytes()
        again = self.call(req)
        self.assertEqual(again["status"], "existing")
        self.assertTrue(again["viewsSynced"])
        self.assertEqual(saved, self.ledger.read_bytes())
        self.assertIn("已取消", view.read_text(encoding="utf-8"))

    def test_time_only_updates_both_views_and_unsafe_view_does_not_prevent_receipt(self):
        md = self.ledger.with_name("案件视图.md")
        html = self.ledger.with_name("案件视图.html")
        md.write_text("old", encoding="utf-8")
        html.write_text("old", encoding="utf-8")
        req = self.request(hearing={"时间": "15:17"})
        receipt = self.call(req)
        self.assertTrue(receipt["viewsSynced"])
        self.assertIn("15:17", md.read_text(encoding="utf-8"))
        self.assertIn("15:17", html.read_text(encoding="utf-8"))
        saved = self.ledger.read_bytes()
        md.unlink()
        outside = self.root / "outside.txt"
        outside.write_text("protected", encoding="utf-8")
        md.symlink_to(outside)
        again = self.call(req)
        self.assertEqual(again, {**receipt, "status": "existing", "viewsSynced": False})
        self.assertEqual(outside.read_text(encoding="utf-8"), "protected")
        self.assertEqual(self.ledger.read_bytes(), saved)

    def test_concurrent_changes_with_one_revision_admit_exactly_one(self):
        requests = [self.request(hearing={"日期": "2026-12-29"}, key="1" * 64),
                    self.request(hearing={"日期": "2026-12-30"}, key="2" * 64)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.call, requests))
        changed = [item for item in results if item.get("status") == "changed"]
        self.assertEqual(len(changed), 1, results)
        self.assertEqual([item for item in results if item != changed[0]], [{"code": "REVISION_CONFLICT"}])
        self.assertEqual(changed[0]["contentRevision"], self.revision())
        self.assertEqual(len(self.data()["开庭与听证"]), 4)


if __name__ == "__main__":
    unittest.main()
