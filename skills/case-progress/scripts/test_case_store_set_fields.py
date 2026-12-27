#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""set-fields 通用写入回归：人工登记行（source=user）与锁定阶段不得被整表替换绕过。

合成案件、合成台账，不读取真实案件或配置；临时目录用 tempfile 独占创建并自行清理。
"""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

SCRIPT = Path(__file__).with_name("case_store.py")


class SetFieldsTests(unittest.TestCase):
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
            "案件基本信息": {"案件类型": "民事", "生命周期状态": "进行中", "程序阶段": "一审",
                             "程序阶段锁定": False, "法院案号": "（2026）合成001号", "承办法院": "合成法院"},
            "当事人与代理": {},
            "任务": [
                {"id": "task_001", "名称": "人工登记待办", "状态": "todo", "优先级": "high",
                 "截止日期": "2026-12-21", "负责人": "杨律师", "描述": "", "source": "user"},
                {"id": "task_002", "名称": "AI 登记待办", "状态": "todo", "优先级": "medium",
                 "截止日期": None, "负责人": None, "描述": "", "source": "ai"},
            ],
            "案件时间线": [
                {"日期": "2026-11-20", "事件类型": "法院立案", "事项": "人工登记立案", "重要程度": 3,
                 "来源文件": None, "状态": "done", "source": "user"},
                {"日期": "2026-11-25", "事件类型": "送达", "事项": "AI 登记送达", "重要程度": 1,
                 "来源文件": None, "状态": "todo", "source": "ai"},
            ],
            "法定期限": [
                {"类型": "举证", "名称": "举证期限", "天数": 15, "起算日期": None, "截止日期": "2026-12-21",
                 "状态": "todo", "法律依据": None, "来源文件": None, "抵消标记": None, "source": "ai"},
            ],
            "开庭与听证": [
                {"日期": "2026-12-22", "类型": "开庭", "时间": "09:00", "地点": "合成法院", "法庭": "第一法庭",
                 "事项": "人工登记庭期", "次序": 1, "来源文件": None, "状态": "todo", "source": "user"},
            ],
            "证据索引": [
                {"名称": "人工证据", "类型": "书证", "来源": None, "证明目的": "合成用途", "状态": "todo",
                 "目录位置": None, "取证方式": None, "source": "user"},
            ],
            "审级记录": [
                {"审级": "一审", "法院案号": "（2026）合成001号", "承办法官": None, "法院联系方式": None,
                 "立案日期": "2026-11-20", "结案日期": None, "结案方式": None, "source": "user"},
            ],
            "费用信息": {},
            "上下文": {},
            "同步": {},
            "更新历史": [],
        }
        self.reset()

    def reset(self):
        self.ledger.write_text(
            yaml.safe_dump(self.initial, allow_unicode=True, sort_keys=False), encoding="utf-8")
        text = re.sub(r"'(\d{4}-\d{2}-\d{2})'", r"\1", self.ledger.read_text(encoding="utf-8"))
        self.ledger.write_text(text, encoding="utf-8")

    def data(self):
        return yaml.safe_load(self.ledger.read_text(encoding="utf-8"))

    def set_fields(self, patch, actor="ai"):
        payload = json.dumps(patch, ensure_ascii=False, default=str)
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--root", str(self.root), "set-fields",
             self.case_id, payload, "--actor", actor],
            capture_output=True, text=True, timeout=30)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--root", str(self.root), *args],
            capture_output=True, text=True, timeout=30)

    def assert_refused(self, patch, needle="source=user", *, actor="ai"):
        before = self.ledger.read_bytes()
        result = self.set_fields(patch, actor=actor)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(needle, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.ledger.read_bytes(), before)
        return result

    # ---- 更新历史只能由引擎追加 ----
    def seed_manual_history(self):
        self.initial["更新历史"] = [
            {"日期": "2001-01-01", "操作者": "case_store(user)", "动作": "字段补充", "细节": "旧人工操作"},
        ]
        self.reset()
        return self.data()["更新历史"]

    def test_clear_history_with_note_refused(self):
        self.seed_manual_history()
        self.assert_refused({"上下文": {"备注": "已核对更新历史"}, "更新历史": []}, "更新历史")

    def test_history_cannot_be_supplied_by_either_actor(self):
        original = self.seed_manual_history()
        forged = {**original[0], "细节": "伪造的人工操作"}
        for actor in ("ai", "user"):
            for value in ([], [forged], original + [forged], original, None, {}):
                with self.subTest(actor=actor, value=value):
                    self.assert_refused({"更新历史": value}, "更新历史", actor=actor)

    def test_file_patch_cannot_forge_first_history_entry(self):
        forged = {"日期": "2001-01-01", "操作者": "case_store(user)", "动作": "字段补充", "细节": "伪造首条"}
        patch = self.root / "patch.json"
        patch.write_text(json.dumps({"更新历史": [forged]}), encoding="utf-8")
        before = self.ledger.read_bytes()
        result = self.run_cli("set-fields", self.case_id, f"@{patch}")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("更新历史", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_note_preserves_history_and_appends_once(self):
        original = self.seed_manual_history()
        note = {"备注": "已核对更新历史"}
        result = self.set_fields({"上下文": note})
        self.assertEqual(result.returncode, 0, result.stderr)
        data = self.data()
        self.assertEqual(data["上下文"], note)
        history = data["更新历史"]
        self.assertEqual(history[:-1], original)
        self.assertEqual(history[-1]["操作者"], "case_store")
        self.assertEqual(history[-1]["动作"], "字段补充")

    # ---- 复现件：通用写入绕过人工保护 ----
    def test_clear_manual_hearings_refused(self):
        result = self.assert_refused({"开庭与听证": []})
        self.assertIn("开庭与听证", result.stderr)
        self.assertEqual(len(self.data()["开庭与听证"]), 1)

    def test_clear_manual_tasks_refused(self):
        self.assert_refused({"任务": []})
        self.assertEqual(len(self.data()["任务"]), 2)

    def test_drop_only_manual_task_refused(self):
        tasks = [t for t in self.data()["任务"] if t.get("id") != "task_001"]
        self.assert_refused({"任务": tasks})
        self.assertEqual(len(self.data()["任务"]), 2)

    def test_modify_manual_row_refused(self):
        data = self.data()
        data["任务"][0]["名称"] = "被改写的名称"
        self.assert_refused({"任务": data["任务"]})
        self.assertEqual(self.data()["任务"][0]["名称"], "人工登记待办")

    def test_modify_manual_hearing_refused(self):
        data = self.data()
        data["开庭与听证"][0]["日期"] = "2026-12-29"
        self.assert_refused({"开庭与听证": data["开庭与听证"]})
        self.assertEqual(str(self.data()["开庭与听证"][0]["日期"]), "2026-12-22")

    def test_duplicate_manual_rows_must_be_kept_one_by_one(self):
        row = {"日期": "2026-10-10", "事件类型": "送达", "事项": "人工重复登记", "重要程度": 1,
               "来源文件": None, "状态": "todo", "source": "user"}
        data = self.data()
        data["案件时间线"].append(dict(row))
        self.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self.assert_refused({"案件时间线": [row]})
        self.assertEqual(len(self.data()["案件时间线"]), 3)

    def test_type_difference_counts_as_modification(self):
        data = self.data()
        data["案件时间线"][0]["重要程度"] = "3"
        self.assert_refused({"案件时间线": data["案件时间线"]})
        self.assertEqual(self.data()["案件时间线"][0]["重要程度"], 3)

    def test_manual_rows_in_other_sections_refused(self):
        for section in ("案件时间线", "证据索引", "审级记录"):
            with self.subTest(section=section):
                self.assert_refused({section: []})
                self.assertTrue(self.data()[section])

    def test_locked_stage_refused(self):
        data = self.data()
        data["案件基本信息"]["程序阶段锁定"] = True
        self.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self.assert_refused({"案件基本信息": {"程序阶段": "二审"}}, needle="程序阶段已锁定")
        self.assert_refused({"案件基本信息": {"程序阶段锁定": False}}, needle="解锁程序阶段")
        self.assertEqual(self.data()["案件基本信息"]["程序阶段"], "一审")

    def test_closed_case_and_auto_close_refused(self):
        self.assert_refused({"案件基本信息": {"生命周期状态": "已结案"}}, needle="结案")
        data = self.data()
        data["案件基本信息"]["生命周期状态"] = "已结案"
        self.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self.assert_refused({"案件基本信息": {"生命周期状态": "进行中"}}, needle="已结案")

    def test_combined_patch_refused_without_partial_write(self):
        self.assert_refused({"案件基本信息": {"承办法院": "另一合成法院"}, "任务": []})
        self.assertEqual(self.data()["案件基本信息"]["承办法院"], "合成法院")
        self.assertEqual(self.data()["更新历史"], [])

    def test_invalid_basic_info_shape_refused(self):
        for patch in ({"案件基本信息": None}, {"案件基本信息": ["合成法院"]}):
            with self.subTest(patch=patch):
                before = self.ledger.read_bytes()
                result = self.set_fields(patch)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.ledger.read_bytes(), before)

    def test_non_mapping_row_refused_without_traceback(self):
        for patch in ({"任务": ["非映射行"]}, {"法定期限": ["非映射行"]}):
            with self.subTest(patch=patch):
                before = self.ledger.read_bytes()
                result = self.set_fields(patch)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.ledger.read_bytes(), before)

    # ---- 正例：合法通用写入与专用操作不受影响 ----
    def test_plain_write_allowed(self):
        result = self.set_fields({"案件基本信息": {"承办法院": "另一合成法院"},
                                  "上下文": {"进度": "00 - 📅 日程管理/case.yaml"}})
        self.assertEqual(result.returncode, 0, result.stderr)
        data = self.data()
        self.assertEqual(data["案件基本信息"]["承办法院"], "另一合成法院")
        self.assertEqual(data["上下文"]["进度"], "00 - 📅 日程管理/case.yaml")
        self.assertEqual(len(data["更新历史"]), 1)
        self.assertEqual(data["任务"][0]["名称"], "人工登记待办")

    def test_note_mentioning_locked_fields_is_not_blocked(self):
        data = self.data()
        data["案件基本信息"]["程序阶段锁定"] = True
        self.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        result = self.set_fields({"上下文": {"备注": "程序阶段锁定与生命周期状态均已核实"}})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.data()["上下文"]["备注"], "程序阶段锁定与生命周期状态均已核实")
        self.assertTrue(self.data()["案件基本信息"]["程序阶段锁定"])

    def test_closed_case_allows_unrelated_write(self):
        data = self.data()
        data["案件基本信息"]["生命周期状态"] = "已结案"
        self.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        result = self.set_fields({"上下文": {"备注": "结案归档说明"}})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.data()["案件基本信息"]["生命周期状态"], "已结案")

    def test_append_ai_task_keeping_manual_row(self):
        data = self.data()
        data["任务"].append({"id": "task_003", "名称": "新增 AI 待办", "状态": "todo", "优先级": "medium",
                             "截止日期": None, "负责人": None, "描述": "", "source": "ai"})
        result = self.set_fields({"任务": data["任务"]})
        self.assertEqual(result.returncode, 0, result.stderr)
        tasks = self.data()["任务"]
        self.assertEqual([t["id"] for t in tasks], ["task_001", "task_002", "task_003"])
        self.assertEqual(tasks[0]["名称"], "人工登记待办")
        self.assertEqual(tasks[0]["截止日期"], "2026-12-21")

    def test_ai_only_section_replace_still_allowed(self):
        rows = [{"类型": "举证", "名称": "换一换的举证期限", "天数": 30, "起算日期": None,
                 "截止日期": "2026-12-31", "状态": "todo", "法律依据": None, "来源文件": None,
                 "抵消标记": None, "source": "ai"}]
        result = self.set_fields({"法定期限": rows})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.data()["法定期限"][0]["名称"], "换一换的举证期限")

    def test_actor_user_may_manage_manual_row(self):
        data = self.data()
        data["任务"][0]["负责人"] = "杨律师（改派）"
        result = self.set_fields({"任务": data["任务"]}, actor="user")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.data()["任务"][0]["负责人"], "杨律师（改派）")

    def test_dedicated_commands_still_work(self):
        result = self.run_cli("add-task", self.case_id, "专用命令新增待办")
        self.assertEqual(result.returncode, 0, result.stderr)
        tasks = self.data()["任务"]
        self.assertEqual(len(tasks), 3)
        self.assertEqual(tasks[-1]["source"], "ai")
        result = self.run_cli("set-status", self.case_id, "task_002", "done")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.data()["任务"][1]["状态"], "done")
        result = self.run_cli("set-status", self.case_id, "task_001", "done")
        self.assertNotEqual(result.returncode, 0)
        result = self.run_cli("set-stage", self.case_id, "二审", "--actor", "user")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.data()["案件基本信息"]["程序阶段"], "二审")


if __name__ == "__main__":
    unittest.main(verbosity=2)
