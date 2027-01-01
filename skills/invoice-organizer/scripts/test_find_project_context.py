"""只读项目归属预览回归；所有项目和票据均由测试临时构造。"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_extract_invoice as fixture


class AssignmentPreviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.projects = [self.root / "matter-a", self.root / "matter-b"]
        for project, identity in zip(self.projects, ("A", "B")):
            project.mkdir()
            (project / "项目信息.md").write_text(
                f"项目编号: SYNTHETIC-{identity}\n客户: FICTIONAL BUYER\n"
                "2026-06-16 同城开庭（完全虚构）\n", encoding="utf-8"
            )
        self.inbox = self.root / "intake"
        self.inbox.mkdir()
        self.receipt = self.inbox / "receipt.pdf"
        fixture.ActualPdfIntakeTest.pdf(self.receipt, "FICTIONAL BUYER HOTEL 12.34 2026-06-16")
        self.before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def tearDown(self):
        self.assertEqual(self.before, {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def invoke(self, *args):
        script = Path(__file__).with_name("find_project_context.py").resolve()
        return subprocess.run([sys.executable, str(script), *map(str, args)], cwd=self.root,
                              text=True, capture_output=True, check=False)

    def preview(self, *extra):
        return self.invoke(self.receipt, "--assignment-preview", "--candidate-root", self.projects[0],
                           "--candidate-root", self.projects[1], *extra)

    def test_same_buyer_and_date_two_candidates_stay_pending(self):
        result = self.preview()
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("项目归属待确认", result.stdout)
        self.assertIn("matter-a", result.stdout)
        self.assertIn("matter-b", result.stdout)
        self.assertNotIn("SYNTHETIC-A", result.stdout)
        self.assertNotIn("SYNTHETIC-B", result.stdout)
        self.assertNotRegex(result.stdout, r"(?m)^项目根:")

    def test_selected_exact_candidate_reads_only_that_context(self):
        result = self.preview("--selected-root", self.projects[1])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("项目根: " + str(self.projects[1]), result.stdout)
        self.assertIn("SYNTHETIC-B", result.stdout)
        self.assertNotIn("SYNTHETIC-A", result.stdout)
        self.assertIn("只读预览", result.stdout)

    def test_single_buyer_candidate_without_independent_selection_stays_pending(self):
        result = self.invoke(self.receipt, "--assignment-preview", "--candidate-root", self.projects[0])
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("项目归属待确认", result.stdout)
        self.assertNotIn("SYNTHETIC-A", result.stdout)

    def test_no_candidates_stays_pending_not_missing_input(self):
        result = self.invoke(self.receipt, "--assignment-preview")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("项目归属待确认", result.stdout)

    def test_missing_explicit_pdf_is_input_error_not_assignment_pending(self):
        result = self.invoke(self.inbox / "missing.pdf", "--assignment-preview", "--candidate-root", self.projects[0])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("输入", result.stderr)
        self.assertNotIn("项目归属待确认", result.stdout)

    def test_selected_root_outside_candidates_is_rejected(self):
        result = self.invoke(self.receipt, "--assignment-preview", "--candidate-root", self.projects[0],
                             "--selected-root", self.projects[1])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertNotIn("SYNTHETIC-B", result.stdout)
        self.assertIn("不在候选", result.stderr)

    def test_two_explicit_selections_are_rejected(self):
        result = self.preview("--selected-root", self.projects[0], "--selected-root", self.projects[1])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("只能指定一个", result.stderr)
        self.assertNotIn("SYNTHETIC-", result.stdout)

    def test_resolved_duplicate_candidate_is_not_a_selection(self):
        result = self.invoke(self.receipt, "--assignment-preview", "--candidate-root", self.projects[0],
                             "--candidate-root", "matter-a")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("项目归属待确认", result.stdout)
        self.assertEqual(result.stdout.count("候选项目根:"), 1)

    def test_candidate_error_does_not_drop_other_unresolved_candidate(self):
        result = self.preview("--candidate-root", "missing-matter", "--selected-root", self.projects[0])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("候选项目根不可用", result.stderr)
        self.assertNotIn("SYNTHETIC-", result.stdout)

    def test_candidate_arguments_do_not_fall_back_to_legacy_lookup(self):
        result = self.invoke(self.projects[0], "--candidate-root", self.projects[0])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertNotIn("SYNTHETIC-", result.stdout)

    def test_directory_is_not_single_invoice_in_assignment_mode(self):
        result = self.invoke(self.inbox, "--assignment-preview", "--candidate-root", self.projects[0])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("现有 PDF", result.stderr)

    def test_selected_marker_read_error_is_not_success(self):
        before = self.projects[0] / "待办事项.md"
        before.write_bytes(b"\xff")
        self.before[before.relative_to(self.root)] = before.read_bytes()
        result = self.preview("--selected-root", self.projects[0])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("读取失败", result.stdout)
        self.assertNotIn("SYNTHETIC-B", result.stdout)

    def test_marker_cannot_name_ancestor(self):
        result = self.preview("--markers", "../项目信息.md")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("直接文件名", result.stderr)

    def test_candidate_root_does_not_inherit_ancestor_marker(self):
        subdir = self.projects[0] / "subdir"
        subdir.mkdir()
        result = self.invoke(self.receipt, "--assignment-preview", "--candidate-root", subdir,
                             "--selected-root", subdir)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertNotIn("SYNTHETIC-A", result.stdout)

    def test_corrupt_or_empty_pdf_is_input_error_not_assignment_pending(self):
        for stem, payload in (("corrupt", b"not a pdf"), ("empty", b"")):
            with self.subTest(stem=stem):
                bad = self.inbox / f"{stem}.pdf"
                bad.write_bytes(payload)
                self.before[bad.relative_to(self.root)] = payload
                result = self.invoke(bad, "--assignment-preview",
                                     "--candidate-root", self.projects[0])
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("PDF 不可用", result.stderr)
                self.assertNotIn("项目归属待确认", result.stdout)
                self.assertNotIn("SYNTHETIC-", result.stdout)

    def test_legacy_marker_cannot_escape_project_root(self):
        outside = self.root / "outside.md"
        outside.write_text("OUTSIDE-SECRET\n", encoding="utf-8")
        self.before[outside.relative_to(self.root)] = outside.read_bytes()
        for marker in ("../outside.md", str(outside)):
            with self.subTest(marker=marker):
                result = self.invoke(self.projects[0], "--markers", marker)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("直接文件名", result.stderr)
                self.assertNotIn("OUTSIDE-SECRET", result.stdout)

    def test_legacy_symlink_marker_is_followed_and_read(self):
        # 符号链接是用户组织文件的方式：标志指向项目目录外也正常跟随读取。
        outside = self.root / "outside.md"
        outside.write_text("LINKED-CONTEXT\n", encoding="utf-8")
        self.before[outside.relative_to(self.root)] = outside.read_bytes()
        link = self.projects[0] / "README.md"
        link.symlink_to(outside)
        self.before[link.relative_to(self.root)] = link.read_bytes()
        result = self.invoke(self.projects[0])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("LINKED-CONTEXT", result.stdout)
        self.assertIn("SYNTHETIC-A", result.stdout)

    def test_broken_symlink_marker_is_read_error_not_success(self):
        link = self.projects[0] / "README.md"
        link.symlink_to(self.root / "missing-target.md")
        result = self.invoke(self.projects[0])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("读取失败", result.stdout)

    def test_assignment_preview_follows_symlink_marker_and_root(self):
        outside = self.root / "outside.md"
        outside.write_text("LINKED-CONTEXT\n", encoding="utf-8")
        self.before[outside.relative_to(self.root)] = outside.read_bytes()
        link = self.projects[0] / "README.md"
        link.symlink_to(outside)
        self.before[link.relative_to(self.root)] = link.read_bytes()
        root_link = self.root / "matter-a-link"
        root_link.symlink_to(self.projects[0], target_is_directory=True)
        result = self.invoke(self.receipt, "--assignment-preview",
                             "--candidate-root", root_link,
                             "--selected-root", self.projects[0])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SYNTHETIC-A", result.stdout)
        self.assertIn("LINKED-CONTEXT", result.stdout)
        self.assertNotIn("SYNTHETIC-B", result.stdout)

    def test_legacy_marker_read_error_is_not_success(self):
        broken = self.projects[0] / "待办事项.md"
        broken.write_bytes(b"\xff")
        self.before[broken.relative_to(self.root)] = broken.read_bytes()
        result = self.invoke(self.projects[0])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("读取失败", result.stdout)

    def test_legacy_ancestor_lookup_remains_context_hint_only(self):
        result = self.invoke(self.projects[0])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SYNTHETIC-A", result.stdout)
        self.assertIn("不能单独证明发票归属", result.stdout)

    @unittest.skipUnless(shutil.which("pdftotext"), "实际 PDF 回归需要 pdftotext")
    def test_extractable_invoice_and_missing_pdf_are_separate_from_assignment(self):
        script = Path(__file__).with_name("extract_invoice.py").resolve()
        extract = subprocess.run([sys.executable, str(script), str(self.receipt), str(self.inbox / "missing.pdf")],
                                 cwd=self.root, text=True, capture_output=True, check=False)
        self.assertEqual(extract.returncode, 1, extract.stderr)
        self.assertIn("FICTIONAL BUYER HOTEL 12.34 2026-06-16", extract.stdout)
        self.assertIn("missing.pdf", extract.stderr)
        self.assertEqual(self.preview().returncode, 2)
        self.assertEqual(self.preview("--selected-root", self.projects[0]).returncode, 0)
        # Project selection cannot erase the independently observed partial extraction.
        self.assertEqual(extract.returncode, 1)


if __name__ == "__main__":
    unittest.main()
