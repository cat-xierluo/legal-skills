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
                self.assertIn("HTML substitute", src.read_text())
                self.assertIn(self.html.as_uri(), src.read_text())
                dest.write_text("PDF substitute")
                if self.after_pdf:
                    return subprocess.CompletedProcess(command, self.after_pdf(dest))
            else:
                dest.write_text("<html><head></head><body>HTML substitute</body></html>")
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

    def check_late_collision(self, *, force, pdf_failed=False):
        old = {self.html: b"H0", self.meta: b"M0"} if force else {}
        for path, data in old.items():
            path.write_bytes(data)
        manual = "人工补件\r\n".encode()
        draft = self.root / "draft"
        draft.write_bytes(manual)
        inodes = {path: path.stat().st_ino for path in old}
        inodes[self.pdf] = draft.stat().st_ino

        def collide(path):
            os.replace(draft, self.pdf)
            return 1 if pdf_failed else 0

        self.after_pdf = collide
        self.assertEqual(self.build(force=force), 1)
        self.assertEqual(self.pdf.read_bytes(), manual)
        self.assertEqual({path: path.stat().st_ino for path in inodes}, inodes)
        for path, data in old.items():
            self.assertEqual(path.read_bytes(), data)
        stages = list(self.out.glob(".report-build-*"))
        self.assertEqual(len(stages), 1)
        stage = stages[0]
        self.assertEqual(set(self.out.iterdir()), {*inodes, stage})
        self.assertIn(str(stage), self.error)
        self.assertIn("勿直接覆盖", self.error)
        self.assertEqual({p.name: p.read_bytes() for p in (stage / "previous").iterdir()},
                         {p.name: data for p, data in old.items()})
        self.assertEqual((stage / self.html.name).read_bytes(), b"<html><head></head><body>HTML substitute</body></html>")
        self.assertEqual((stage / self.pdf.name).read_bytes(), b"PDF substitute")
        if pdf_failed:
            self.assertFalse((stage / self.meta.name).exists())
        else:
            meta = json.loads((stage / self.meta.name).read_text())
            self.assertEqual(meta["status"], "PUBLIC_REVIEW")
            for label, target in (("html", self.html), ("pdf", self.pdf)):
                digest = hashlib.sha256((stage / target.name).read_bytes()).hexdigest()
                self.assertEqual(meta["artifacts"][label]["sha256"], digest)

    def test_late_collision(self):
        self.check_late_collision(force=False)

    def test_force_missing_output_collision(self):
        self.check_late_collision(force=True)

    def test_missing_output_filled_during_failed_build(self):
        self.check_late_collision(force=True, pdf_failed=True)

    def test_preexisting_single_output_requires_force(self):
        self.pdf.write_bytes(b"PA\r\n")
        self.assertEqual(self.build(), 2)
        self.assertFalse(self.script_steps)
        self.assertEqual(self.pdf.read_bytes(), b"PA\r\n")
        self.assertEqual(list(self.out.iterdir()), [self.pdf])
        self.assertNotIn("保留现场", self.error)

    def test_failed_supplement_without_collision_cleans_stage(self):
        self.html.write_bytes(b"H0")
        self.meta.write_bytes(b"M0")
        self.after_pdf = lambda path: 1
        self.assertEqual(self.build(force=True), 1)
        self.assertEqual(set(self.out.iterdir()), {self.html, self.meta})
        self.assertEqual(self.html.read_bytes(), b"H0")
        self.assertEqual(self.meta.read_bytes(), b"M0")
        self.assertNotIn("保留现场", self.error)

    def test_rollback(self):
        for path in (self.html, self.meta):
            path.write_text("old")
        link = os.link

        def fail_meta(src, dest, **kwargs):
            if dest == self.meta and src.parent.name == "ready":
                raise OSError("injected")
            link(src, dest, **kwargs)
        with patch.object(os, "link", side_effect=fail_meta):
            self.assertEqual(self.build(force=True), 1)
        self.assertEqual(self.html.read_text(), "old")
        self.assertEqual(self.meta.read_text(), "old")
        self.assertFalse(self.pdf.exists())
        self.assertFalse(list(self.out.glob(".report-build-*")))

    def test_rollback_failure_retains_backup(self):
        for path in (self.html, self.meta):
            path.write_text("old")
        link = os.link

        def fail_restore(src, dest, **kwargs):
            if (dest == self.meta and src.parent.name == "ready") or (
                dest == self.html and src.parent.name == "taken"
            ):
                raise OSError("injected")
            link(src, dest, **kwargs)
        with patch.object(os, "link", side_effect=fail_restore):
            self.assertEqual(self.build(force=True), 1)
        stage, = self.out.glob(".report-build-*")
        self.assertIn("回滚未完成", self.error)
        self.assertIn(str(stage), self.error)
        self.assertEqual((stage / "previous" / self.html.name).read_text(), "old")
        self.assertEqual((stage / self.html.name).read_text(), "<html><head></head><body>HTML substitute</body></html>")
        self.assertEqual(self.html.read_text(), "<html><head></head><body>HTML substitute</body></html>")
        self.assertEqual(self.meta.read_text(), "old")

    def old_set(self):
        paths = self.html, self.pdf, self.meta
        for path, text in zip(paths, ("H0", "P0", "M0")):
            path.write_text(text)
        return {path: path.stat().st_ino for path in paths}

    def save_as(self, text="人工另存"):
        draft = self.root / "draft"
        draft.write_text(text)
        os.replace(draft, self.html)
        self.assertEqual(self.html.read_text(), text)

    def check_conflict(self, text="人工另存"):
        self.assertEqual(self.html.read_text(), text)
        self.assertEqual(self.pdf.read_text(), "P0")
        self.assertEqual(self.meta.read_text(), "M0")
        stage, = self.out.glob(".report-build-*")
        self.assertIn(str(stage), self.error)
        self.assertIn("勿直接覆盖", self.error)
        self.assertEqual((stage / "previous" / self.html.name).read_text(), "H0")
        self.assertEqual((stage / self.html.name).read_text(), "<html><head></head><body>HTML substitute</body></html>")
        return stage

    def test_second_install_failure_restores_original_files(self):
        original = self.old_set()
        link = os.link

        def fail_second(src, dest, **kwargs):
            if dest == self.pdf and src.parent.name == "ready":
                raise OSError("第二件交付失败")
            link(src, dest, **kwargs)

        with patch.object(os, "link", side_effect=fail_second):
            self.assertEqual(self.build(force=True), 1)
        self.assertIn("第二件交付失败", self.error)
        self.assertNotIn("回滚未完成", self.error)
        self.assertEqual([p.read_text() for p in original], ["H0", "P0", "M0"])
        self.assertEqual({p: p.stat().st_ino for p in original}, original)
        self.assertFalse(list(self.out.glob(".report-build-*")))

    def save_before_link(self, phase):
        self.old_set()
        link = os.link

        def interleave(src, dest, **kwargs):
            if dest == self.pdf and src.parent.name == "ready":
                raise OSError("第二件交付失败")
            if dest == self.html and src.parent.name == phase:
                self.save_as()
            link(src, dest, **kwargs)

        with patch.object(os, "link", side_effect=interleave):
            self.assertEqual(self.build(force=True), 1)
        self.check_conflict()

    def test_save_as_before_install(self):
        self.save_before_link("ready")

    def test_save_as_before_restore(self):
        self.save_before_link("taken")

    def test_save_as_during_failed_build_retains_snapshot(self):
        self.old_set()

        def fail_after_save(path):
            self.save_as()
            return 1

        self.after_pdf = fail_after_save
        self.assertEqual(self.build(force=True), 1)
        self.check_conflict()

    def test_save_as_at_first_link(self):
        link = os.link

        def interleave(src, dest, **kwargs):
            if dest == self.html:
                self.save_as()
            link(src, dest, **kwargs)

        with patch.object(os, "link", side_effect=interleave):
            self.assertEqual(self.build(), 1)
        self.assertEqual(self.html.read_text(), "人工另存")
        stage, = self.out.glob(".report-build-*")
        self.assertIn(str(stage), self.error)
        self.assertEqual((stage / self.html.name).read_text(), "<html><head></head><body>HTML substitute</body></html>")

    def test_no_hard_links_leaves_originals_in_place(self):
        original = self.old_set()
        with patch.object(os, "link", side_effect=OSError("不支持硬链接")):
            self.assertEqual(self.build(force=True), 1)
        self.assertIn("不支持硬链接", self.error)
        self.assertEqual({p: p.stat().st_ino for p in original}, original)
        self.assertFalse(list(self.out.glob(".report-build-*")))

    def test_old_file_moved_just_before_take(self):
        self.old_set()
        rename = os.rename

        def interleave(src, dest):
            if src == self.html:
                rename(src, self.root / "moved")
            rename(src, dest)

        with patch.object(os, "rename", side_effect=interleave):
            self.assertEqual(self.build(force=True), 1)
        self.assertFalse(self.html.exists())
        self.assertEqual((self.root / "moved").read_text(), "H0")
        stage, = self.out.glob(".report-build-*")
        self.assertIn(str(stage), self.error)
        self.assertEqual((stage / "previous" / self.html.name).read_text(), "H0")

    def test_save_as_during_take_and_again_before_return(self):
        self.old_set()
        rename = os.rename

        def interleave(src, dest):
            if src == self.html:
                self.save_as("第一份另存")
            rename(src, dest)
            if src == self.html:
                self.save_as("第二份另存")

        with patch.object(os, "rename", side_effect=interleave):
            self.assertEqual(self.build(force=True), 1)
        stage = self.check_conflict("第二份另存")
        self.assertEqual((stage / "taken" / self.html.name).read_text(), "第一份另存")

    def test_save_as_during_first_publish_rollback(self):
        link, rename = os.link, os.rename

        def fail_second(src, dest, **kwargs):
            if dest == self.pdf:
                raise OSError("第二件交付失败")
            link(src, dest, **kwargs)

        def interleave(src, dest):
            if src == self.html:
                self.save_as()
            rename(src, dest)

        with patch.object(os, "link", side_effect=fail_second), \
             patch.object(os, "rename", side_effect=interleave):
            self.assertEqual(self.build(), 1)
        self.assertEqual(self.html.read_text(), "人工另存")
        stage, = self.out.glob(".report-build-*")
        self.assertIn(str(stage), self.error)
        self.assertEqual((stage / self.html.name).read_text(), "<html><head></head><body>HTML substitute</body></html>")

    def test_edit_after_install_prevents_success(self):
        self.old_set()
        link = os.link

        def interleave(src, dest, **kwargs):
            link(src, dest, **kwargs)
            if dest == self.meta:
                info = self.html.stat()
                self.html.write_text("EDIT substitute")
                os.utime(self.html, ns=(info.st_atime_ns, info.st_mtime_ns))

        with patch.object(os, "link", side_effect=interleave):
            self.assertEqual(self.build(force=True), 1)
        self.check_conflict("EDIT substitute")

    def test_open_file_edited_during_restore(self):
        self.old_set()
        link = os.link
        stream = None

        def interleave(src, dest, **kwargs):
            nonlocal stream
            if dest == self.pdf and src.parent.name == "ready":
                stream = self.html.open("r+")
                self.addCleanup(stream.close)
                raise OSError("第二件交付失败")
            link(src, dest, **kwargs)
            if dest == self.html and src.parent.name == "taken":
                stream.write("人工续写")
                stream.truncate()
                stream.close()

        with patch.object(os, "link", side_effect=interleave):
            self.assertEqual(self.build(force=True), 1)
        stage = self.check_conflict("H0")
        self.assertEqual((stage / "withdrawn" / self.html.name).read_text(), "人工续写")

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
