"""Synthetic Markdown only. No contract, external evidence or producer runs."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import instruction_stability_gate as gate


class RequirementWords(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "SKILL.md"

    def test_only_cross_word_signal_is_removed(self):
        self.source.write_text("字段对应当前版本。\n", encoding="utf-8")
        self.assertEqual(gate.discover_hard_requirement_sources(self.root), set())
        self.assertEqual(gate.unanchored_hard_requirements(self.source), [])
        self.assertEqual(gate.static_assessment(self.root)["requirement_signal_count"], 0)

    def test_should_boundaries_and_missing_anchors(self):
        # 句子、从 1 起计的“应当”起点、上一行是否有唯一锚点。
        cases = [
            ("本说明应当对应当前版本", (4,), False),
            ("本说明对应当前版本", (), False),
            ("本说明应当对应当前版本", (4,), True),
            ("本稿的校对应当后置", (6,), False),
            ("本稿的校对应当前置", (6,), False),
            ("本稿的校对，应当前置", (7,), False),
            ("本说明对应当前版本，发布前应当核对", (14,), False),
            ("本稿的校对应当前置", (6,), True),
            ("校对应当前置", (3,), False),
            ("核对应当前置。", (3,), False),
            ("本次校对应当前置到排版前。", (5,), False),
            ("差异比对应当前置至导入前。", (5,), False),
            ("字段对应当前版本，校对应当前置，发布前应当核对。", (12, 20), False),
            ("字段对应当前版本。", (), False),
            ("本校对应当前版本。", (), False),
            ("本校对应当前置顶公告。", (), False),
            ("复核对应当前置换方案。", (), False),
            ("状态表中，复审对应当前置 1 的行。", (), False),
            ("状态表中，复核对应当前置 1 的行。", (), False),
            ("状态表中，复核对应当前置 1 的行。", (), True),
            ("状态表中，复核对应当前置1 的行。", (), False),
            ("状态表中，复核对应当前置“待核”标记的行。", (), False),
            ("状态表中，复核对应当前置 1 次的行。", (), False),
            ("状态表中，复核对应当前置 1 个小时的行。", (), False),
            ("状态表中，复核对应当前置 1 的行，归档时应当留底。", (22,), False),
            ("校对应当前置 1 天。", (3,), False),
            ("校对应当前置 1 个小时。", (3,), False),
            ("校对应当前置半个小时。", (3,), False),
            ("每轮核对应当前置一步。", (5,), False),
            ("本稿的校对应当前置 2 个工作日。", (6,), False),
            ("本稿的校对应当前置 ` 1 ` 天，归档应当留底。", (6, 21), False),
            ("版本比对应当前置 `` 1.5 `` 小时。", (5,), False),
            ("比对应当前置两天，归档时应当留底。", (3, 13), False),
        ]
        for text, starts, anchored in cases:
            with self.subTest(text=text, anchored=anchored):
                marker = "<!-- skill-lint:constraint NOTE-1 -->" if anchored else ""
                self.source.write_text(
                    f"---\nname: draft-note\ndescription: 检查说明。\n---\n{marker}\n{text}\n",
                    encoding="utf-8",
                )
                signals = gate.REQUIREMENT_WORDS.findall(text)
                hard = gate.HARD_REQUIREMENT_WORDS.finditer(text)
                self.assertEqual(signals, ["应当"] * len(starts))
                self.assertEqual(
                    [(m.group(), m.start() + 1, m.end()) for m in hard],
                    [("应当", i, i + 1) for i in starts],
                )
                self.assertEqual(
                    gate.discover_hard_requirement_sources(self.root),
                    {"SKILL.md"} if starts else set(),
                )
                self.assertEqual(
                    gate.unanchored_hard_requirements(self.source),
                    [6] if starts and not anchored else [],
                )

    def test_advance_followed_by_actions_preserves_discovery_and_lines(self):
        text = ("# 草稿\n字段对应当前版本。\n"
                "校对应当前置后再发布。\n"
                "发布前的校对应当前置两天并留档。\n"
                "核对应当前置 `2` 天后再归档。\n"
                "状态表中，复核对应当前置 1 次的行。\n")
        self.source.write_text(text, encoding="utf-8")
        for words in (gate.REQUIREMENT_WORDS, gate.HARD_REQUIREMENT_WORDS):
            self.assertEqual(words.findall(text), ["应当"] * 3)
        self.assertEqual(gate.discover_hard_requirement_sources(self.root), {"SKILL.md"})
        self.assertEqual(gate.unanchored_hard_requirements(self.source), [3, 4, 5])

    def test_process_end_in_multiline_source(self):
        text = (
            "校对应当前置  \t\n"
            "比对应当前置 <!-- skill-lint:constraint C1 -->\n"
            "状态表中，复核对应当前置 1 的行。\n"
            "<!-- skill-lint:constraint C2 -->\n"
            "核对应当前置 <!-- skill-lint:constraint C3 -->\n"
        )
        self.source.write_text(text, encoding="utf-8")
        for words in (gate.REQUIREMENT_WORDS, gate.HARD_REQUIREMENT_WORDS):
            self.assertEqual(words.findall(text), ["应当"] * 3)
        self.assertEqual(gate.unanchored_hard_requirements(self.source), [1, 5])

    def test_inline_advance_amounts_need_external_units_and_an_end(self):
        for ticks in ("", "`", "``"):
            for process, number, unit in (
                ("校对", "1", "天"), ("核对", "2", "个工作日"),
                ("比对", "1.5", "小时"), ("比对", "两", "步"),
            ):
                with self.subTest(ticks=ticks, process=process, number=number):
                    text = f"本稿的{process}应当前置 {ticks}{number}{ticks} {unit}。"
                    self.source.write_text(text, encoding="utf-8")
                    body = gate.requirement_source_text(text)
                    for words in (gate.REQUIREMENT_WORDS, gate.HARD_REQUIREMENT_WORDS):
                        for content in (text, body):
                            self.assertEqual([m.span() for m in words.finditer(content)], [(5, 7)])
                    self.assertEqual(gate.discover_hard_requirement_sources(self.root), {"SKILL.md"})
                    self.assertEqual(gate.unanchored_hard_requirements(self.source), [1])

        for tail in (
            "`1`。", "``1``。", "`1 天`。", "`1` `天`。", "`1` 天的记录。",
            "`1`\n天。", "`1\n` 天。", "`1`` 天。", "```1``` 天。",
            "`1必须` 天。", "`1` `应当` 天。", "`1`2 天。", "`1` 条。",
            "` 1 `。", "`` 1 天 ``。", "` 1必须 ` 天。",
        ):
            with self.subTest(tail=tail):
                text = "复核对应当前置 " + tail
                self.source.write_text(text, encoding="utf-8")
                self.assertEqual(gate.REQUIREMENT_WORDS.findall(text), [])
                body = gate.requirement_source_text(text)
                self.assertEqual(gate.HARD_REQUIREMENT_WORDS.findall(body), [])
                self.assertEqual(gate.discover_hard_requirement_sources(self.root), set())
                self.assertEqual(gate.unanchored_hard_requirements(self.source), [])

    def test_inline_amounts_preserve_real_tasks_and_anchors(self):
        marker = "<!-- skill-lint:constraint NOTE-1 -->"
        state = "复核对应当前置 `1`。"
        task = "本稿的校对应当前置 `1` 天。"
        for text, words, missing, anchored in (
            (state + "\n" + task, ["应当"], [7], False),
            (state + "\n" + task + marker, ["应当"], [], True),
            (task + "\n归档应当留底。", ["应当", "应当"], [6, 7], False),
            (task + "归档必须留底。", ["应当", "必须"], [6], False),
            (f"`必须` {task} `{marker}`", ["应当"], [6], False),
            (f"``{task} {marker}``", [], [], False),
            (f"`校对应当前置 1 天。{marker}`", [], [], False),
            (f"````必须 {marker}```` 归档应当留底。`1`", ["应当"], [6], False),
            (f"````\n```\n应当 {marker}\n```\n````", [], [], False),
            ("`1`应当核对，``2``必须留底。", ["应当", "必须"], [6], False),
        ):
            with self.subTest(text=text):
                self.source.write_text("\n" * 5 + text + "\n", encoding="utf-8")
                self.assertEqual(gate.REQUIREMENT_WORDS.findall(text), words)
                body = gate.requirement_source_text(text)
                self.assertEqual(gate.HARD_REQUIREMENT_WORDS.findall(body), words)
                self.assertEqual(
                    gate.discover_constraint_markers(self.root),
                    {"NOTE-1": ["SKILL.md"]} if anchored else {},
                )
                self.assertEqual(
                    gate.discover_hard_requirement_sources(self.root),
                    {"SKILL.md"} if words else set(),
                )
                self.assertEqual(gate.unanchored_hard_requirements(self.source), missing)

    def test_inline_values_do_not_end_process_requirements(self):
        stem = "按状态位区分，初审对应当前置 0，复核对应当前置 "
        value = stem + "`1`"
        for text, missing in [
            (stem + "1。", []),
            (value + "。", []),
            (value, []),
            (value + " 的行。", []),
            (value + "，归档应当留底。", [6]),
            (stem + "1。\n归档应当留底。", [7]),
            (value + "。\n归档应当留底。", [7]),
        ]:
            with self.subTest(text=text):
                self.source.write_text("\n" * 5 + text + "\n", encoding="utf-8")
                starts = [text.index("归档") + 2] if "归档" in text else []
                for content in (text, gate.requirement_source_text(text)):
                    for words in (gate.REQUIREMENT_WORDS, gate.HARD_REQUIREMENT_WORDS):
                        self.assertEqual([m.start() for m in words.finditer(content)], starts)
                self.assertEqual(
                    gate.discover_hard_requirement_sources(self.root),
                    {"SKILL.md"} if starts else set(),
                )
                self.assertEqual(gate.unanchored_hard_requirements(self.source), missing)

    def test_ignored_code_cannot_join_fragments(self):
        for text in (
            "应`示例`当", "必`值`须", "mu`x`st", "复核`值`对应当前置。",
            "Hard\n`示例`\nFail", "必```示例```须", "应```\n示例\n```当",
            "`应当` 和 `必须`", "`<!-- skill-lint:constraint C1 -->`",
            "<!-- skill-lint:con`示例`straint C1 -->",
        ):
            with self.subTest(text=text):
                self.source.write_text(text, encoding="utf-8")
                content = gate.requirement_source_text(text)
                self.assertEqual(gate.REQUIREMENT_WORDS.findall(content), [])
                self.assertEqual(gate.HARD_REQUIREMENT_WORDS.findall(content), [])
                self.assertEqual(gate.CONSTRAINT_MARKER.findall(content), [])
                self.assertEqual(gate.discover_hard_requirement_sources(self.root), set())
                self.assertEqual(gate.unanchored_hard_requirements(self.source), [])

    def test_ignored_code_preserves_line_numbers_and_anchor_context(self):
        marker = "<!-- skill-lint:constraint C1 -->"
        for text, missing in [
            (f"{marker}\n`必须` \t `应当`\n归档应当留底。", []),
            (f"{marker}\n复核对应当前置 `1`。\n归档应当留底。", [3]),
            (f"`{marker}`\n归档应当留底。", [2]),
            ("<!-- skill-lint:con`示例`straint C1 -->\n归档应当留底。", [2]),
            (f"归档应当留底。`{marker}`", [1]),
            (f"`必须` 归档应当留底。{marker}", []),
            (f"{marker}\n`必须`\n归档应当留底。{marker}", [3]),
            ("```\n必须\n```\n归档应当留底。", [4]),
        ]:
            with self.subTest(text=text):
                self.source.write_text(text, encoding="utf-8")
                content = gate.requirement_source_text(text)
                self.assertEqual(gate.HARD_REQUIREMENT_WORDS.findall(content), ["应当"])
                self.assertEqual(gate.discover_hard_requirement_sources(self.root), {"SKILL.md"})
                self.assertEqual(gate.unanchored_hard_requirements(self.source), missing)

    def test_real_obligations_still_require_unique_anchors(self):
        text = (
            "应当核对版本。\n针对应当核对的内容。\n字段对应当前版本，必须核对。\n"
            "<!-- skill-lint:constraint C1 -->\n\n字段对应当前版本，仍应当核对。\n"
            "不得省略。\n<!-- skill-lint:constraint C2 -->\n"
            "<!-- skill-lint:constraint C3 --> 输出应当核对。\n"
        )
        self.source.write_text(text, encoding="utf-8")
        self.assertEqual(gate.discover_hard_requirement_sources(self.root), {"SKILL.md"})
        self.assertEqual(gate.unanchored_hard_requirements(self.source), [1, 2, 3, 7, 9])

    def test_visual_evidence_and_missing_contract_are_independent(self):
        self.source.write_text("# Example\n", encoding="utf-8")
        reference = self.root / "references" / "scope.md"
        reference.parent.mkdir()
        for line, expected in [("字段对应当前版本。", False), ("应当核对版本。", True),
                               ("对应当前版本，仍应当核对。", True)]:
            with self.subTest(line=line):
                reference.write_text(line + "\n颜色说明。\n", encoding="utf-8")
                args = gate.build_parser().parse_args(["assess", "--candidate-root", str(self.root)])
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(args.handler(args), 2)
                report = json.loads(output.getvalue().splitlines()[0])
                self.assertEqual(report["status"], "NOT_VERIFIED")
                found = {item["id"]: item for item in report["findings"]}
                self.assertIn("ISG-001", found)
                self.assertEqual("ISG-002" in found, expected)
                if expected:
                    self.assertEqual(found["ISG-002"]["evidence"], [
                        {"path": "references/scope.md", "line": 2, "excerpt": "颜色说明。"}
                    ])


if __name__ == "__main__":
    unittest.main()
