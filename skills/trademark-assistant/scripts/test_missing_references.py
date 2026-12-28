"""Exercise only synthetic Markdown and text path stand-ins, without image files."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

CHECKER = Path(__file__).with_name("check_legal_basis_integrity.py").resolve()
GUIDE = "trademark-examination-and-adjudication-guidelines"
NICE = "nice-classification-v13-2026"
DOC = f"{GUIDE}/chapter-01.md"


class MissingReferenceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.checker = self.root / "scripts" / CHECKER.name
        self.checker.parent.mkdir()
        shutil.copyfile(CHECKER, self.checker)
        self.baseline = self.root / "references/known-missing-images.json"
        self.baseline.parent.mkdir()
        self.candidate = self.root / "candidate"
        self.ref = self.candidate / "references"
        for folder in (NICE, GUIDE, "laws-regulations"):
            (self.ref / folder).mkdir(parents=True)
        self.doc = self.ref / DOC
        (self.ref / GUIDE / f"{GUIDE}-index.md").write_text("index", encoding="utf-8")

        # Minimal structure for the checker's unrelated pre-existing checks.
        names = []
        for n in range(1, 46):
            names.append(f"class-{n:02d}.md")
            (self.ref / NICE / names[-1]).write_text(
                f"## 第{n}类\nNCL13-2026 修订摘要 非规范商品项 ；香水；\n"
                "本类尤其包括：防腐剂，香精油和抗氧化剂\n"
                "本类尤其不包括：应急和救援用运载工具 消防车\n### 示例\n消防车 120352\n",
                encoding="utf-8",
            )
        (self.ref / NICE / f"{NICE}-index.md").write_text("\n".join(names), encoding="utf-8")

    def check(self, targets, markdown, code=0):
        self.doc.write_text(markdown, encoding="utf-8")
        if targets is not None:
            self.baseline.write_text(json.dumps({DOC: targets}), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-IBS", self.checker, "--candidate-root", self.candidate],
            cwd=self.root, env={"HOME": str(self.root)}, capture_output=True,
            encoding="utf-8", timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout

    def test_known_paths_and_multiplicity(self):
        output = self.check({"a b.txt": 2},
                            '![a](./tmp/../a%20b.txt?x#y) ![b](<a b.txt> "title") '
                            '![](https://example.invalid/skip) ![](data:text/plain,skip)')
        self.assertIn("既有缺失引用: 2 处 / 1 份文件", output)
        self.assertIn("关注项: 0", output)
        self.assertNotIn("新增缺失引用", output)
        self.assertNotIn("已恢复引用", output)
        self.assertNotIn("基线引用减少", output)

    def test_parentheses_in_angle_target(self):
        other = "laws-regulations/other.md"
        (self.ref / other).write_text("![](d.txt)", encoding="utf-8")
        baseline = {DOC: {"c(1).txt": 1}, other: {"d.txt": 1}}
        self.baseline.write_text(json.dumps(baseline), encoding="utf-8")
        for present in (False, True):
            if present:
                (self.doc.parent / "c(1).txt").touch()
            for name in ("c%281%29.txt", "c(1).txt"):
                with self.subTest(present=present, name=name):
                    output = self.check(None, f"![r](<{name}>)")
                    self.assertNotIn("新增缺失引用", output)
                    self.assertNotIn("基线引用减少", output)
                    if present:
                        self.assertIn("既有缺失引用: 1 处 / 1 份文件", output)
                        self.assertIn(f"已恢复引用（路径可达）: 1 处 / 1 份文件\n  {DOC} → c(1).txt × 1", output)
                    else:
                        self.assertIn("既有缺失引用: 2 处 / 2 份文件", output)
                        self.assertNotIn("已恢复引用", output)

    def test_adjacent_targets_with_titles_and_spaces(self):
        output = self.check(
            {"plain.txt": 1, "a b(1).txt": 2},
            '![a](plain.txt "plain")![b](<./a b(1).txt?x=1#k> "title (1)")'
            "![c](<a%20b%281%29.txt> 'title (2)')![d](tail.txt)",
        )
        self.assertIn("既有缺失引用: 3 处 / 1 份文件", output)
        self.assertIn(f"新增缺失引用: 1 处 / 1 份文件\n  {DOC} → tail.txt × 1", output)
        self.assertNotIn("基线引用减少", output)

    def test_bang_bracket_in_filename_is_not_another_reference(self):
        name = "c![1].txt"
        (self.doc.parent / "d.txt").touch()
        labels = ("既有缺失引用", "新增缺失引用", "已恢复引用（路径可达）",
                  "基线引用减少或文档未扫描（不代表资产恢复）")
        # d 始终恢复一次。仅改变 c 的基线次数和是否可达。
        for previous, present, expected in (
            (0, False, (0, 1, 1, 0)),
            (1, False, (1, 0, 1, 0)),
            (2, False, (1, 0, 1, 1)),
            (1, True,  (0, 0, 2, 0)),
        ):
            baseline = {"d.txt": 1}
            if previous:
                baseline[name] = previous
            if present:
                (self.doc.parent / name).touch()
            for raw in (name, f"<{name}>", "c%21%5B1%5D.txt"):
                with self.subTest(previous=previous, present=present, raw=raw):
                    output = self.check(baseline, f'![]({raw} "甲\n乙")' + "![](d.txt)")
                    for label, count in zip(labels, expected):
                        if count:
                            self.assertIn(f"{label}: {count} 处 / 1 份文件", output)
                        else:
                            self.assertNotIn(label, output)
                    self.assertNotIn("无法确认", output)
                    self.assertIn(f"{DOC} → d.txt × 1", output)
                    if present or previous != 1:
                        self.assertIn(f"{DOC} → {name} × 1", output)
                    self.assertEqual("均可达" in output, present)

    def test_balanced_parentheses_and_brackets_in_bare_targets(self):
        names = ("c![1].txt", "c(1).txt", "c![(1)].txt", "c![1](a(b)).txt", "a b![1].txt")
        markdown = "".join(f"![]({name})" for name in names) + "![](tail.txt)"
        output = self.check({name: 1 for name in names}, markdown)
        self.assertIn(f"既有缺失引用: {len(names)} 处 / 1 份文件", output)
        self.assertIn(f"新增缺失引用: 1 处 / 1 份文件\n  {DOC} → tail.txt × 1", output)
        self.assertNotIn("无法确认", output)
        self.assertNotIn("基线引用减少", output)

    def test_unclosed_bare_target_before_adjacent_link(self):
        (self.doc.parent / "d.txt").touch()
        for suffix in ("", " 后文 )", " ![r](new.txt) )"):
            with self.subTest(suffix=suffix):
                output = self.check({"d.txt": 1}, "![](bad.txt" + "![](d.txt)" + suffix)
                self.assertIn(f"{DOC} 有 1 处 Markdown 引用无法确认", output)
                self.assertIn(f"已恢复引用（路径可达）: 1 处 / 1 份文件\n  {DOC} → d.txt × 1", output)
                if "new.txt" in suffix:
                    self.assertIn(f"新增缺失引用: 1 处 / 1 份文件\n  {DOC} → new.txt × 1", output)
                else:
                    self.assertNotIn("新增缺失引用", output)
                self.assertNotIn("基线引用减少", output)
                self.assertNotIn("均可达", output)
                self.assertNotIn("完整性检查通过", output)

    def test_title_folding_preserves_missing_and_recovered_counts(self):
        (self.doc.parent / "d.txt").touch()
        for present in (False, True):
            baseline = {"d.txt": 1}
            if present:
                (self.doc.parent / "c.txt").touch()
                baseline["c.txt"] = 1
            for title in ('"甲 乙"', '"甲\n乙"', "'甲 乙'", "'甲\n乙'", "(甲 乙)", "(甲\n乙)"):
                with self.subTest(present=present, title=title):
                    output = self.check(baseline, f"![r](<c.txt> {title})![](d.txt)")
                    self.assertNotIn("既有缺失引用", output)
                    self.assertNotIn("基线引用减少", output)
                    self.assertIn(f"{DOC} → d.txt × 1", output)
                    if present:
                        self.assertNotIn("新增缺失引用", output)
                        self.assertIn(f"已恢复引用（路径可达）: 2 处 / 1 份文件\n  {DOC} → c.txt × 1", output)
                        self.assertIn("均可达", output)
                        self.assertIn("关注项: 0", output)
                    else:
                        self.assertIn(f"新增缺失引用: 1 处 / 1 份文件\n  {DOC} → c.txt × 1", output)
                        self.assertIn("已恢复引用（路径可达）: 1 处 / 1 份文件", output)
                        self.assertIn("关注项: 1", output)
                        self.assertNotIn("均可达", output)
                        self.assertNotIn("完整性检查通过", output)

    def test_escaped_title_delimiters_and_following_link(self):
        output = self.check(
            {"c.txt": 1, "c(1).txt": 2},
            '![a](c.txt "甲\\"乙\n丙")'
            "![b](<c(1).txt> '甲\\'乙\n丙')"
            "![c](<c%281%29.txt> (甲\\(乙\\)\n丙))![](tail.txt)",
        )
        self.assertIn("既有缺失引用: 3 处 / 1 份文件", output)
        self.assertIn(f"新增缺失引用: 1 处 / 1 份文件\n  {DOC} → tail.txt × 1", output)
        self.assertNotIn("基线引用减少", output)
        self.assertIn("关注项: 1", output)

    def test_link_text_inside_title_is_not_a_target(self):
        output = self.check({"d.txt": 1}, '![](<c(1).txt> "甲\n![r](ghost.txt) 乙")![](d.txt)')
        self.assertIn("既有缺失引用: 1 处 / 1 份文件", output)
        self.assertIn(f"新增缺失引用: 1 处 / 1 份文件\n  {DOC} → c(1).txt × 1", output)
        self.assertNotIn("ghost.txt", output)
        self.assertNotIn("无法确认", output)

    def test_uncertain_title_cannot_hide_next_link_or_claim_success(self):
        (self.doc.parent / "d.txt").touch()
        for broken in (
            '![](<c.txt> "甲\n乙)',
            "![](c.txt '甲\\')",
            "![](<c(1).txt> (甲\\))",
            '![](<c.txt> "甲\n \t\n乙")',
            '![](<c.txt> "甲"',
            "![](c.txt ",
        ):
            with self.subTest(broken=broken):
                output = self.check({"d.txt": 1}, broken + '![](d.txt "后续")')
                self.assertIn(f"已恢复引用（路径可达）: 1 处 / 1 份文件\n  {DOC} → d.txt × 1", output)
                self.assertIn(f"{DOC} 有 1 处 Markdown 引用无法确认", output)
                self.assertIn("关注项: 1", output)
                self.assertNotIn("新增缺失引用", output)
                self.assertNotIn("基线引用减少", output)
                self.assertNotIn("均可达", output)
                self.assertNotIn("完整性检查通过", output)

    def test_unclosed_angle_target_does_not_hide_next_link(self):
        output = self.check({"ok(2).txt": 1}, "![](<bad(1).txt) ![](<ok(2).txt>)![](next.txt)")
        self.assertIn("既有缺失引用: 1 处 / 1 份文件", output)
        self.assertIn(f"新增缺失引用: 1 处 / 1 份文件\n  {DOC} → next.txt × 1", output)
        self.assertNotIn("基线引用减少", output)

    def test_parenthesized_target_is_relative_to_each_document(self):
        other = "laws-regulations/other.md"
        (self.ref / other).write_text("![](<c(1).txt>)", encoding="utf-8")
        (self.doc.parent / "c(1).txt").touch()
        output = self.check({"c(1).txt": 1}, "![](<c(1).txt>)")
        self.assertIn(f"已恢复引用（路径可达）: 1 处 / 1 份文件\n  {DOC} → c(1).txt × 1", output)
        self.assertIn(f"新增缺失引用: 1 处 / 1 份文件\n  {other} → c(1).txt × 1", output)
        self.assertNotIn("基线引用减少", output)

    def test_parent_paths_stay_inside_candidate(self):
        (self.ref / "in(1).txt").touch()
        (self.root / "out(2).txt").touch()
        output = self.check(
            {"../in(1).txt": 1, "../../../out(2).txt": 1},
            "![](<../in(1).txt>) ![](<../../%2e%2e/out(2).txt>)",
        )
        self.assertIn(f"已恢复引用（路径可达）: 1 处 / 1 份文件\n  {DOC} → ../in(1).txt × 1", output)
        self.assertIn("既有缺失引用: 1 处 / 1 份文件", output)
        self.assertNotIn("新增缺失引用", output)
        self.assertNotIn("基线引用减少", output)

    def test_equal_total_with_recovery_and_new_gap(self):
        (self.doc.parent / "old.txt").touch()
        output = self.check({"old.txt": 1}, "![](old.txt) ![](new.txt)")
        self.assertIn(f"新增缺失引用: 1 处 / 1 份文件\n  {DOC} → new.txt × 1", output)
        self.assertIn(f"已恢复引用（路径可达）: 1 处 / 1 份文件\n  {DOC} → old.txt × 1", output)
        self.assertIn("关注项: 1", output)
        self.assertNotIn("完整性检查通过", output)

    def test_extra_occurrence_of_same_target(self):
        output = self.check({"same.txt": 1}, "![](same.txt) ![](./same.txt)")
        self.assertIn("既有缺失引用: 1 处", output)
        self.assertIn(f"新增缺失引用: 1 处 / 1 份文件\n  {DOC} → same.txt × 1", output)

    def test_replaced_reference_is_not_recovered(self):
        output = self.check({"old.txt": 2}, "![](old.txt) ![](new.txt)")
        self.assertIn("基线引用减少", output)
        self.assertIn("old.txt × 1", output)
        self.assertIn("new.txt × 1", output)
        self.assertNotIn("已恢复引用", output)

    def test_same_target_in_another_document(self):
        other = "laws-regulations/other.md"
        (self.ref / other).write_text("![](same.txt)", encoding="utf-8")
        (self.ref / self.baseline.name).write_text(json.dumps({other: {"same.txt": 1}}), encoding="utf-8")
        output = self.check({"same.txt": 1}, "")
        self.assertIn(f"新增缺失引用: 1 处 / 1 份文件\n  {other} → same.txt × 1", output)
        self.assertIn(f"{DOC} → same.txt × 1", output)
        self.assertNotIn("已恢复引用", output)

    def test_missing_or_invalid_baseline(self):
        for targets in (None, {"same.txt": 0}, {"same.txt": True}):
            with self.subTest(targets=targets):
                output = self.check(targets, "![](same.txt)", code=1)
                self.assertIn("基线不可用", output)
                self.assertNotIn("既有缺失引用", output)


if __name__ == "__main__":
    unittest.main()
