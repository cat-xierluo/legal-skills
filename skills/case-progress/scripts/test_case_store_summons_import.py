#!/usr/bin/env python3
import concurrent.futures
import copy
import datetime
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


class SummonsImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.case_id = "261203-A"
        self.case = self.root / f"{self.case_id} 合成案"
        self.ledger = self.case / "00 - 📅 日程管理/case.yaml"
        self.ledger.parent.mkdir(parents=True)
        self.source = self.case / "08 - 法院送达/传票.pdf"
        self.source.parent.mkdir()
        self.source.write_bytes(b"%PDF synthetic hearing material")
        self.initial = {
            "meta": {"模板版本": "4.0", "业务领域": "诉讼", "案件短码": self.case_id},
            "案件基本信息": {"案件类型": "民事", "生命周期状态": "进行中", "程序阶段": "一审"},
            "当事人与代理": {}, "任务": [], "案件时间线": [],
            "费用信息": {}, "上下文": {}, "同步": {}, "更新历史": [],
            "开庭与听证": [{"日期": "2026-12-20", "source": "user"}],
        }
        self.write(self.initial)
        text = self.ledger.read_text(encoding="utf-8").replace("'2026-12-20'", "2026-12-20")
        self.ledger.write_text(text, encoding="utf-8")
        self.request = {
            "directory": self.case.name,
            "expectedRevision": self.revision(), "importKey": "a" * 64,
            "source": {"relativePath": "08 - 法院送达/传票.pdf", "sha256": self.digest(self.source), "page": 1},
            "task": {"title": "准备开庭材料", "owner": None, "deadline": "2026-12-19"}, "confirmed": True,
        }

    def write(self, data):
        self.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")

    @staticmethod
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def revision(self):
        return self.digest(self.ledger)

    def call(self, request=None):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "import-material-task", "--root", str(self.root)],
                                input=json.dumps(request if request is not None else self.request, ensure_ascii=False),
                                text=True, capture_output=True, timeout=20)
        receipt = json.loads(result.stdout if result.returncode == 0 else result.stderr)
        self.assertEqual(result.stderr if result.returncode == 0 else result.stdout, "")
        self.assertNotIn("准备开庭材料", result.stdout + result.stderr)
        self.assertNotIn(str(self.root), result.stdout + result.stderr)
        return receipt

    def unchanged(self, request, code):
        before = self.ledger.read_bytes()
        self.assertEqual(self.call(request), {"code": code})
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_canonical_ledger_and_refreshed_views_are_not_import_sources(self):
        view = self.ledger.with_name("案件视图.md")
        view.write_text("合成旧视图", encoding="utf-8")
        for source in (self.ledger, view):
            with self.subTest(source=source.name):
                request = copy.deepcopy(self.request)
                request["source"] = {"relativePath": source.relative_to(self.case).as_posix(),
                                     "sha256": self.digest(source)}
                self.unchanged(request, "UNSAFE_PATH")
        self.assertEqual(view.read_text(encoding="utf-8"), "合成旧视图")

    def test_new_replay_after_restart_preserves_user_edits(self):
        first = self.call()
        self.assertEqual(first["status"], "created")
        self.assertEqual(first["taskId"], "task_001")
        self.assertEqual(first["contentRevision"], self.revision())
        data = yaml.safe_load(self.ledger.read_text())
        self.assertEqual(data["开庭与听证"][0]["日期"].isoformat(), "2026-12-20")
        self.assertEqual(data["任务"][0]["关联文件"], "08 - 法院送达/传票.pdf")
        self.assertEqual((self.case / data["任务"][0]["关联文件"]).read_bytes(), self.source.read_bytes())
        self.assertEqual(data["任务"][0]["source"], "user")
        data["任务"][0]["名称"] = "律师修改后的标题"
        data["任务"][0]["状态"] = "done"
        self.write(data)
        second = self.call()
        self.assertEqual(second["status"], "existing")
        self.assertEqual(second["taskId"], first["taskId"])
        self.assertEqual(second["contentRevision"], self.revision())
        self.assertEqual(yaml.safe_load(self.ledger.read_text())["任务"][0]["名称"], "律师修改后的标题")

    def test_conflicting_key_stale_revision_and_changed_source(self):
        self.call()
        changed = copy.deepcopy(self.request)
        changed["task"]["title"] = "另一项"
        self.unchanged(changed, "IMPORT_CONFLICT")
        changed = copy.deepcopy(self.request)
        changed["importKey"] = "b" * 64
        self.unchanged(changed, "REVISION_CONFLICT")
        self.source.write_bytes(b"changed source")
        self.unchanged(self.request, "SOURCE_CHANGED")

    def test_concurrent_same_key_is_once_and_different_keys_are_cas_guarded(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.call(), range(4)))
        self.assertEqual(sorted(result["status"] for result in results),
                         ["created"] + ["existing"] * 3)
        self.assertEqual(len(yaml.safe_load(self.ledger.read_text())["任务"]), 1)
        stale = copy.deepcopy(self.request)
        stale["importKey"] = "c" * 64
        self.unchanged(stale, "REVISION_CONFLICT")
        stale["expectedRevision"] = self.revision()
        self.unchanged(stale, "DUPLICATE_CANDIDATE")

    def test_legacy_shortcode_and_same_shortcode_duplicate_directory(self):
        old_id = self.case_id
        self.case_id = "261203"
        new_case = self.root / f"{self.case_id} 合成案"
        self.case.rename(new_case)
        self.case = new_case
        self.ledger = self.case / "00 - 📅 日程管理/case.yaml"
        self.source = self.case / "08 - 法院送达/传票.pdf"
        data = yaml.safe_load(self.ledger.read_text())
        self.assertEqual(data["meta"]["案件短码"], old_id)
        data["meta"]["案件短码"] = self.case_id
        self.write(data)
        self.request["directory"] = self.case.name
        self.request["expectedRevision"] = self.revision()
        duplicate = self.root / "261203 同短码"
        duplicate.mkdir()
        self.unchanged(self.request, "CASE_MISMATCH")
        duplicate.rmdir()
        self.assertEqual(self.call()["status"], "created")

    def test_confirmation_dates_closed_version_and_scope(self):
        request = copy.deepcopy(self.request)
        request["confirmed"] = False
        self.unchanged(request, "INVALID_REQUEST")
        request = copy.deepcopy(self.request)
        request["task"]["deadline"] = "2026-02-30"
        self.unchanged(request, "INVALID_REQUEST")
        request = copy.deepcopy(self.request)
        request["source"]["relativePath"] = "../escape"
        self.unchanged(request, "INVALID_REQUEST")
        request = copy.deepcopy(self.request)
        request["extra"] = True
        self.unchanged(request, "INVALID_REQUEST")
        data = yaml.safe_load(self.ledger.read_text())
        data["案件基本信息"]["生命周期状态"] = "已结案"
        self.write(data)
        self.unchanged(self.request, "CASE_CLOSED")
        data["案件基本信息"]["生命周期状态"] = "进行中"
        data["meta"]["模板版本"] = "3.0"
        self.write(data)
        self.unchanged(self.request, "LEDGER_INVALID")

    def test_symlink_source_and_multiple_ledgers_are_rejected(self):
        link = self.case / "链接"
        link.symlink_to(self.source.parent, target_is_directory=True)
        request = copy.deepcopy(self.request)
        request["source"]["relativePath"] = "链接/传票.pdf"
        self.unchanged(request, "UNSAFE_PATH")
        other = self.case / "01 - 📅 日程管理/case.yaml"
        other.parent.mkdir()
        other.write_bytes(self.ledger.read_bytes())
        self.unchanged(self.request, "LEDGER_INVALID")

    def test_symlink_ledger_and_lock_are_rejected(self):
        original = self.ledger.read_bytes()
        self.ledger.unlink()
        replacement = self.root / "external.yaml"
        replacement.write_bytes(original)
        self.ledger.symlink_to(replacement)
        self.assertEqual(self.call(), {"code": "UNSAFE_PATH"})
        self.ledger.unlink()
        self.ledger.write_bytes(original)
        lock = self.ledger.with_name("case.yaml.lock")
        lock.symlink_to(replacement)
        self.unchanged(self.request, "IMPORT_FAILED")
        self.assertEqual(replacement.read_bytes(), original)

    def test_concurrent_different_keys_never_create_twice(self):
        requests = [copy.deepcopy(self.request) for _ in range(2)]
        requests[1]["importKey"] = "d" * 64
        requests[1]["task"]["title"] = "另一项"
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.call, requests))
        self.assertEqual(sum(item.get("status") == "created" for item in results), 1)
        self.assertEqual(sum(item.get("code") == "REVISION_CONFLICT" for item in results), 1)
        self.assertEqual(len(yaml.safe_load(self.ledger.read_text())["任务"]), 1)

    def test_show_supports_unquoted_yaml_date(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--root", str(self.root),
                                 "show", self.case_id], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["开庭与听证"][0]["日期"], "2026-12-20")

    def test_write_readback_mismatch_is_not_reported_as_success(self):
        spec = importlib.util.spec_from_file_location("summons_case_store", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        original_commit = module.commit_write

        def write_then_change(path, data, actor, action, detail, **kwargs):
            original_commit(path, data, actor, action, detail, **kwargs)
            stored = yaml.safe_load(path.read_text(encoding="utf-8"))
            stored["任务"][0]["id"] = "task_999"
            path.write_text(yaml.safe_dump(stored, allow_unicode=True, sort_keys=False), encoding="utf-8")

        with patch.object(module, "commit_write", side_effect=write_then_change):
            with self.assertRaises(module.ImportErrorCode) as error:
                module.import_summons_task(str(self.root), self.request)
        self.assertEqual(error.exception.code, "WRITE_MISMATCH")

    def test_write_readback_checks_confirmed_fields(self):
        spec = importlib.util.spec_from_file_location("summons_case_store_fields", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        original_commit = module.commit_write
        changes = (
            ("名称", "另一个标题"), ("负责人", "另一个负责人"), ("截止日期", "2027-01-01"),
            ("状态", "done"), ("source", "ai"), ("关联文件", "错误.pdf"),
            ("导入来源.path", "错误.pdf"), ("导入来源.sha256", "b" * 64),
            ("导入来源.page", 2), ("导入来源.fingerprint", "b" * 64),
        )
        for field, replacement in changes:
            with self.subTest(field=field):
                self.write(copy.deepcopy(self.initial))
                self.request["expectedRevision"] = self.revision()
                self.request["task"]["owner"] = "合成负责人"

                def write_then_change(path, data, actor, action, detail, **kwargs):
                    original_commit(path, data, actor, action, detail, **kwargs)
                    stored = yaml.safe_load(path.read_text(encoding="utf-8"))
                    row = stored["任务"][0]
                    if field.startswith("导入来源."):
                        row["导入来源"][field.split(".", 1)[1]] = replacement
                    else:
                        row[field] = replacement
                    path.write_text(yaml.safe_dump(stored, allow_unicode=True, sort_keys=False), encoding="utf-8")

                with patch.object(module, "commit_write", side_effect=write_then_change):
                    with self.assertRaises(module.ImportErrorCode) as error:
                        module.import_summons_task(str(self.root), self.request)
                self.assertEqual(error.exception.code, "WRITE_MISMATCH")

    def test_hardlinked_ledger_is_rejected_without_write(self):
        alias = self.root / "ledger-alias"
        os.link(self.ledger, alias)
        before = alias.read_bytes()
        self.unchanged(self.request, "UNSAFE_PATH")
        self.assertEqual(alias.read_bytes(), before)

    def test_write_readback_accepts_yaml_date_with_same_iso_value(self):
        spec = importlib.util.spec_from_file_location("summons_case_store_date", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        original_commit = module.commit_write

        def write_with_date(path, data, actor, action, detail, **kwargs):
            original_commit(path, data, actor, action, detail, **kwargs)
            stored = yaml.safe_load(path.read_text(encoding="utf-8"))
            stored["任务"][0]["截止日期"] = datetime.date(2026, 12, 19)
            path.write_text(yaml.safe_dump(stored, allow_unicode=True, sort_keys=False), encoding="utf-8")

        with patch.object(module, "commit_write", side_effect=write_with_date):
            receipt = module.import_summons_task(str(self.root), self.request)
        self.assertEqual(receipt["status"], "created")
        self.assertEqual(receipt["contentRevision"], self.revision())

    def test_unsafe_existing_views_are_rejected_without_write(self):
        for name in ("案件视图.md", "案件视图.html"):
            with self.subTest(name=name, kind="symlink"):
                external = self.root / ("external-" + name)
                external.write_text("sentinel")
                view = self.ledger.parent / name
                view.symlink_to(external)
                self.unchanged(self.request, "UNSAFE_PATH")
                self.assertEqual(external.read_text(), "sentinel")
                view.unlink()
            with self.subTest(name=name, kind="hardlink"):
                view.write_text("sentinel")
                alias = self.root / ("alias-" + name)
                os.link(view, alias)
                self.unchanged(self.request, "UNSAFE_PATH")
                self.assertEqual(alias.read_text(), "sentinel")
                view.unlink()
                alias.unlink()

    def test_safe_existing_views_are_refreshed(self):
        for name in ("案件视图.md", "案件视图.html"):
            (self.ledger.parent / name).write_text("old sentinel")
        self.assertEqual(self.call()["status"], "created")
        for name in ("案件视图.md", "案件视图.html"):
            self.assertNotEqual((self.ledger.parent / name).read_text(), "old sentinel")


if __name__ == "__main__":
    unittest.main()
