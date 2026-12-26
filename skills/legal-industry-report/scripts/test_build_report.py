"""隔离报告交付测试，所有子进程均为文字替身，不渲染或生成真实文档。"""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_report as cli


class BuildTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.out = self.root / "out dir"
        self.out.mkdir()
        self.html = self.out / "demo.html"
        self.pdf = self.out / "demo.pdf"
        self.meta = self.out / "demo.meta.json"
        self.script_steps = []
        self.after_pdf = None

    def child(self, command, check):
        step = Path(command[1]).name
        self.script_steps.append(step)
        if step in ("render.py", "pdf.py"):
            dest = Path(command[command.index("--output") + 1])
            self.assertTrue(dest.is_relative_to(self.out))
            if step == "pdf.py":
                src = Path(command[command.index("--input") + 1])
                self.assertEqual(src.parent, dest.parent)
                self.assertEqual(src.read_text(), "HTML substitute")
                dest.write_text("PDF substitute")
                if self.after_pdf:
                    return subprocess.CompletedProcess(command, self.after_pdf(dest))
            else:
                dest.write_text("HTML substitute")
        else:
            self.assertIn(step, ("validate_report.py", "validate_channels.py"))
        return subprocess.CompletedProcess(command, 0)

    def build(self, force=False, kind="report"):
        source = self.root / "demo.md"
        source.write_text("synthetic")
        profile = self.root / "profile.md"
        profile.write_text(f"- report_kind: {kind}\n- lead_lawyer: demo\n- law_firm: demo\n")
        args = ["build", "--input", str(source), "--profile", str(profile),
                "--kind", kind, "--output-dir", str(self.out)]
        if kind == "brief":
            args += ["--cadence", "daily", "--period-start", "2026-01-01", "--period-end", "2026-01-01"]
            for field in ("whitelist", "audience-profile", "moments-copy", "wechat-draft"):
                item = self.root / field
                item.write_text("synthetic")
                args.extend(["--" + field, str(item)])
        if force:
            args.append("--force")
        with patch.object(cli, "SKILL_DIR", self.root), patch.object(sys, "argv", args), \
             patch.object(cli.subprocess, "run", side_effect=self.child), \
             patch.object(sys, "stdout", new_callable=io.StringIO), \
             patch.object(sys, "stderr", new_callable=io.StringIO) as err:
            result = cli.main()
            self.error = err.getvalue()
            return result

    def verify(self, status="PUBLIC_REVIEW"):
        meta = json.loads(self.meta.read_text())
        self.assertEqual(meta["status"], status)
        for label, target in (("html", self.html), ("pdf", self.pdf)):
            entry = meta["artifacts"][label]
            self.assertEqual(entry["path"], str(target))
            self.assertEqual(entry["sha256"], hashlib.sha256(target.read_text().encode()).hexdigest())
        self.assertFalse(list(self.out.glob(".report-build-*")))

    def test_post_save_failure_retry(self):
        self.after_pdf = lambda path: 1
        self.assertEqual(self.build(), 1)
        self.assertEqual(self.script_steps, ["validate_report.py", "render.py", "pdf.py"])
        self.assertEqual(list(self.out.iterdir()), [])
        self.after_pdf = None
        self.assertEqual(self.build(), 0)
        self.verify()

    def test_empty_result(self):
        self.after_pdf = lambda path: path.write_text("")
        self.assertEqual(self.build(), 1)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_changed_source(self):
        def change_source(path):
            (self.root / "demo.md").write_text("another version")
            return 0
        self.after_pdf = change_source
        self.assertEqual(self.build(), 1)
        self.assertIn("输入发生变化", self.error)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_old_set(self):
        for path in (self.html, self.pdf, self.meta):
            path.write_text("old")
        self.assertEqual(self.build(), 2)
        self.assertFalse(self.script_steps)
        self.after_pdf = lambda path: 1
        self.assertEqual(self.build(force=True), 1)
        self.assertTrue(all(p.read_text() == "old" for p in (self.html, self.pdf, self.meta)))
        self.after_pdf = None
        self.assertEqual(self.build(force=True), 0)
        self.verify()

    def test_late_collision(self):
        def collide(path):
            self.pdf.write_text("another job")
            return 0
        self.after_pdf = collide
        self.assertEqual(self.build(), 1)
        self.assertEqual(list(self.out.iterdir()), [self.pdf])
        self.assertEqual(self.pdf.read_text(), "another job")

    def test_rollback(self):
        for path in (self.html, self.meta):
            path.write_text("old")
        replace = os.replace

        def fail_meta(src, dest):
            if dest == self.meta:
                raise OSError("injected")
            replace(src, dest)
        with patch.object(os, "replace", side_effect=fail_meta):
            self.assertEqual(self.build(force=True), 1)
        self.assertEqual(self.html.read_text(), "old")
        self.assertEqual(self.meta.read_text(), "old")
        self.assertFalse(self.pdf.exists())
        self.assertFalse(list(self.out.glob(".report-build-*")))

    def test_rollback_failure_retains_backup(self):
        for path in (self.html, self.meta):
            path.write_text("old")
        replace = os.replace

        def fail_restore(src, dest):
            if dest == self.meta or src.parent.name == "previous":
                raise OSError("injected")
            replace(src, dest)
        with patch.object(os, "replace", side_effect=fail_restore):
            self.assertEqual(self.build(force=True), 1)
        stage, = self.out.glob(".report-build-*")
        self.assertIn(str(stage), self.error)
        self.assertEqual((stage / "previous" / self.html.name).read_text(), "old")

    def test_brief_requires_checklist(self):
        self.assertEqual(self.build(kind="brief"), 1)
        self.assertEqual(list(self.out.iterdir()), [])
        (self.root / "templates").mkdir()
        (self.root / "templates/checklist-template.md").write_text("{cadence}")
        self.assertEqual(self.build(kind="brief"), 0)
        self.verify("DRAFT")
        self.assertEqual((self.out / "demo.checklist.md").read_text(), "daily")


if __name__ == "__main__":
    unittest.main()
