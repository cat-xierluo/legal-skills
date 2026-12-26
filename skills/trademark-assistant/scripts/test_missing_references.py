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

    def test_equal_total_with_recovery_and_new_gap(self):
        (self.doc.parent / "old.txt").write_text("stand-in", encoding="utf-8")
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
