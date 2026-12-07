#!/usr/bin/env python3
import concurrent.futures
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

SCRIPT = Path(__file__).with_name("case_store.py")


class CompleteTaskTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.case_id = "261207-A"
        self.case = self.root / f"{self.case_id} 合成案"
        self.ledger = self.case / "00 - 📅 日程管理/case.yaml"
        self.ledger.parent.mkdir(parents=True)
        self.initial = {
            "meta": {"模板版本": "4.0", "业务领域": "诉讼", "案件短码": self.case_id},
            "案件基本信息": {"案件类型": "民事", "生命周期状态": "进行中", "程序阶段": "一审"},
            "当事人与代理": {}, "案件时间线": [], "费用信息": {}, "上下文": {}, "同步": {},
            "更新历史": [],
            "开庭与听证": [{"日期": "2026-12-20", "source": "user"}],
            "任务": [
                {
                    "id": "纸质送达-001", "名称": "核对传票送达时间", "状态": "todo",
                    "优先级": "high", "截止日期": "2026-12-19", "负责人": "杨律师",
                    "描述": "确认开庭时间", "关联文件": None, "source": "user",
                    "导入来源": {
                        "key": "a" * 64, "fingerprint": "b" * 64,
                        "path": "08 - 法院送达/传票.pdf", "sha256": "c" * 64, "page": 2,
                    },
                },
                {
                    "id": "task_002", "名称": "整理另一项材料", "状态": "in_progress",
                    "优先级": "medium", "截止日期": None, "负责人": None,
                    "描述": "", "关联文件": None, "source": "ai", "导入来源": None,
                },
            ],
        }
        self.reset()

    def reset(self):
        self.ledger.write_text(
            yaml.safe_dump(self.initial, allow_unicode=True, sort_keys=False), encoding="utf-8")
        text = self.ledger.read_text(encoding="utf-8").replace("'2026-12-20'", "2026-12-20")
        self.ledger.write_text(text, encoding="utf-8")

    def revision(self):
        return hashlib.sha256(self.ledger.read_bytes()).hexdigest()

    def request(self, task_id="纸质送达-001", expected=None, confirmed=True):
        return {
            "directory": self.case.name,
            "expectedRevision": self.revision() if expected is None else expected,
            "taskId": task_id,
            "confirmed": confirmed,
        }

    def call(self, request):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "complete-task", "--root", str(self.root)],
            input=json.dumps(request, ensure_ascii=False), text=True, capture_output=True, timeout=20)
        receipt = json.loads(result.stdout if result.returncode == 0 else result.stderr)
        self.assertEqual(result.stderr if result.returncode == 0 else result.stdout, "")
        self.assertNotIn("核对传票送达时间", result.stdout + result.stderr)
        self.assertNotIn(str(self.root), result.stdout + result.stderr)
        return receipt

    def unchanged(self, request, code):
        before = self.ledger.read_bytes()
        self.assertEqual(self.call(request), {"code": code})
        self.assertEqual(self.ledger.read_bytes(), before)

    def set_status(self, task_id, status):
        data = yaml.safe_load(self.ledger.read_text(encoding="utf-8"))
        next(item for item in data["任务"] if item["id"] == task_id)["状态"] = status
        self.ledger.write_text(
            yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")

    def set_lifecycle(self, status):
        data = yaml.safe_load(self.ledger.read_text(encoding="utf-8"))
        data["案件基本信息"]["生命周期状态"] = status
        self.ledger.write_text(
            yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")

    def test_user_confirmation_completes_todo_and_preserves_all_other_rows(self):
        view = self.ledger.with_name("案件视图.md")
        view.write_text("旧视图", encoding="utf-8")
        before = yaml.safe_load(self.ledger.read_text(encoding="utf-8"))
        result = self.call(self.request())
        self.assertEqual(result, {
            "status": "completed", "taskId": "纸质送达-001",
            "contentRevision": self.revision(),
        })
        after = yaml.safe_load(self.ledger.read_text(encoding="utf-8"))
        for section in set(before) - {"任务", "同步", "更新历史"}:
            self.assertEqual(after[section], before[section])
        self.assertEqual(len(after["任务"]), len(before["任务"]))
        saved = next(item for item in after["任务"] if item["id"] == "纸质送达-001")
        expected = copy.deepcopy(next(item for item in before["任务"] if item["id"] == "纸质送达-001"))
        expected["状态"] = "done"
        self.assertEqual(saved, expected)
        self.assertEqual(after["任务"][1], before["任务"][1])
        self.assertNotEqual(view.read_text(encoding="utf-8"), "旧视图")

    def test_done_no_op_requires_matching_revision_and_keeps_bytes(self):
        first = self.call(self.request())
        self.assertEqual(first["status"], "completed")
        before = self.ledger.read_bytes()
        stale = self.request(expected=hashlib.sha256(
            yaml.safe_dump(self.initial, allow_unicode=True, sort_keys=False).encode("utf-8")).hexdigest())
        self.unchanged(stale, "REVISION_CONFLICT")
        result = self.call(self.request())
        self.assertEqual(result, {
            "status": "existing", "taskId": "纸质送达-001",
            "contentRevision": self.revision(),
        })
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_known_but_not_operable_missing_duplicate_and_closed_states(self):
        self.assertEqual(self.call(self.request(task_id="task_002"))["status"], "completed")
        self.reset()
        self.set_status("纸质送达-001", "blocked")
        self.unchanged(self.request(), "TASK_NOT_WRITABLE")
        self.reset()
        self.unchanged(self.request(task_id="missing"), "TASK_NOT_FOUND")
        data = yaml.safe_load(self.ledger.read_text(encoding="utf-8"))
        duplicate = copy.deepcopy(data["任务"][0])
        data["任务"].append(duplicate)
        self.ledger.write_text(
            yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self.unchanged(self.request(), "TASK_NOT_WRITABLE")
        self.reset()
        self.set_status("纸质送达-001", "done")
        self.set_lifecycle("已结案")
        self.unchanged(self.request(), "CASE_CLOSED")

    def test_request_shape_is_exact(self):
        for request in (
            self.request(confirmed=False),
            {**self.request(), "extra": True},
            {**self.request(), "taskId": 1},
            {**self.request(), "taskId": ""},
        ):
            with self.subTest(request=request):
                self.unchanged(request, "INVALID_REQUEST")

    def test_concurrent_confirmation_has_one_write_and_stale_call_does_not_retry(self):
        expected = self.revision()
        request = self.request(expected=expected)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.call, [request, request]))
        self.assertEqual(sum(result.get("status") == "completed" for result in results), 1)
        self.assertEqual(sum(result.get("code") == "REVISION_CONFLICT" for result in results), 1)
        data = yaml.safe_load(self.ledger.read_text(encoding="utf-8"))
        self.assertEqual(next(item for item in data["任务"] if item["id"] == "纸质送达-001")["状态"], "done")
        recovery = self.request()
        self.assertEqual(recovery["expectedRevision"], self.revision())
        self.assertEqual(self.call(recovery), {
            "status": "existing", "taskId": "纸质送达-001",
            "contentRevision": self.revision(),
        })

    def test_unsafe_view_is_rejected_without_write(self):
        external = self.root / "external-view.md"
        external.write_text("sentinel", encoding="utf-8")
        view = self.ledger.with_name("案件视图.md")
        view.symlink_to(external)
        self.unchanged(self.request(), "UNSAFE_PATH")
        self.assertEqual(external.read_text(encoding="utf-8"), "sentinel")
        view.unlink()
        self.assertEqual(self.call(self.request())["status"], "completed")

    def test_old_schema_and_symlink_lock_are_rejected(self):
        data = yaml.safe_load(self.ledger.read_text(encoding="utf-8"))
        data["meta"]["模板版本"] = "3.0"
        self.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self.unchanged(self.request(), "LEDGER_INVALID")
        self.reset()
        external = self.root / "external-lock"
        external.write_text("sentinel", encoding="utf-8")
        lock = self.ledger.with_name("case.yaml.lock")
        lock.unlink()
        lock.symlink_to(external)
        self.unchanged(self.request(), "IMPORT_FAILED")
        self.assertEqual(external.read_text(encoding="utf-8"), "sentinel")

    def test_hardlinked_ledger_and_duplicate_case_directory_are_rejected(self):
        alias = self.root / "ledger-alias"
        os.link(self.ledger, alias)
        self.unchanged(self.request(), "UNSAFE_PATH")
        alias.unlink()
        duplicate = self.root / f"{self.case_id} 另一合成案"
        duplicate.mkdir()
        self.unchanged(self.request(), "CASE_MISMATCH")

    def test_readback_detects_damage_to_another_row(self):
        spec = importlib.util.spec_from_file_location("complete_case_store", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        original_commit = module.commit_write

        def write_then_change(path, data, actor, action, detail, **kwargs):
            original_commit(path, data, actor, action, detail, **kwargs)
            stored = yaml.safe_load(path.read_text(encoding="utf-8"))
            stored["任务"][1]["名称"] = "意外变更"
            path.write_text(yaml.safe_dump(stored, allow_unicode=True, sort_keys=False), encoding="utf-8")

        with patch.object(module, "commit_write", side_effect=write_then_change):
            with self.assertRaises(module.ImportErrorCode) as error:
                module.import_complete_task(str(self.root), self.request())
        self.assertEqual(error.exception.code, "WRITE_MISMATCH")


if __name__ == "__main__":
    unittest.main()
