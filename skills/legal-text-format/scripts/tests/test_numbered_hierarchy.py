"""真实 CLI：确认案例标题与案例内部编号/数值行保持原有 Markdown 层级。"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(os.environ.get("LEGAL_FORMAT_SCRIPT",
                            Path(__file__).resolve().parents[1] / "format_legal_cases.py"))


def render(body):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        original = root / "in.md"
        original.write_text(body, encoding="utf-8")
        result = subprocess.run([sys.executable, str(SCRIPT), str(original),
                                 str(root / "out.md"), "虚构法院",
                                 "https://example.test/source", "虚构编号层级"],
                                check=True, capture_output=True)
        assert result.returncode == 0
        assert original.read_text(encoding="utf-8") == body
        return (root / "out.md").read_text(encoding="utf-8")


def level_two(out):
    return [line for line in out.splitlines() if line.startswith("## ")]


class NumberedHierarchyTests(unittest.TestCase):
    def test_internal_numbered_items_and_numeric_values_remain_body(self):
        lines = [
            "1. 当事人提交了原始凭证。",
            "   2. 此为上项的子项。",
            "3.5%为合成示例，不是标题。",
            "2026.12.31为虚构日期。",
            "裁判结果",
            "一、第一项测试结论。",
            "二、第二项测试结论。",
        ]
        body = ("案例一\n虚构合同案\n基本案情\n" + "\n".join(lines)
                + "\n典型意义\n保留完整层级。\n\n2、虚构第二案\n\n基本案情\n事实乙。")
        out = render(body)
        self.assertEqual(level_two(out), ["## 案例一 虚构合同案", "## 2、虚构第二案"])
        for line in lines:
            if line != "裁判结果":
                self.assertIn(line, out.splitlines())
        self.assertIn("### 裁判结果", out)

    def test_clear_numbered_titles_with_opening_section_are_kept(self):
        for title, opening in (
            ("1. 虚构合同案", "基本案情"),
            ("2、虚构纠纷", "案情摘要"),
            ("一、虚构甲案——合成副题", "【案例索引】"),
            ("３、虚构乙案", "**基本案情**"),
        ):
            with self.subTest(title=title):
                out = render(title + "\n\n" + opening + "\n虚构测试。")
                self.assertEqual(level_two(out), ["## " + title.replace("３", "3")])

    def test_internal_items_before_later_sections_and_ambiguous_eof(self):
        for line in ("1. 该证据涉及本案", "一、合成案", "2、所述事项"):
            with self.subTest(line=line):
                out = render("案例1\n虚构合同案\n基本案情\n" + line
                             + "\n裁判结果\n后文。")
                self.assertEqual(level_two(out), ["## 案例1 虚构合同案"])
                self.assertIn(line, out.splitlines())
        for tail in ("1. 虚构案", "2、未知项"):
            out = render(tail)
            self.assertEqual(level_two(out), [])
            self.assertIn(tail, out)

    def test_indented_candidate_not_promoted_even_before_opening_section(self):
        for line in ("    1. 虚构案", "\t一、虚构案", "\u30001. 虚构案"):
            out = render(line + "\n基本案情\n正文。")
            self.assertEqual(level_two(out), [])
            self.assertIn(line, out.splitlines())

    def test_prose_references_before_opening_sections_remain_numbered_items(self):
        for line, opening in (("1. 以下事实涉及本案", "基本案情"),
                              ("2. 案例分析如下", "案号"),
                              ("一、证据证明该案", "案情摘要")):
            with self.subTest(line=line):
                out = render("案例一\n虚构合同案\n基本案情\n" + line
                             + "\n" + opening + "\n虚构事实。")
                self.assertEqual(level_two(out), ["## 案例一 虚构合同案"])
                self.assertIn(line, out.splitlines())

    def test_quoted_and_fenced_numbering_unchanged(self):
        source = "> 1. 虚构案\n> 基本案情\n\n```text\n1. 虚构案\n基本案情\n```"
        out = render(source)
        self.assertEqual(level_two(out), [])
        self.assertIn(source, out)


if __name__ == "__main__":
    unittest.main()
