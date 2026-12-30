#!/usr/bin/env python3
"""Synthetic CLI regression for source confinement and archive completeness."""
from __future__ import annotations

import io
import json
import subprocess
import sys
import tarfile
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).with_name("scan_materials.py")


class IntakeArchiveIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / "materials"
        self.source.mkdir()

    def scan(self, source=None, *args):
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), str(source or self.source), *args],
            capture_output=True, text=True, timeout=25,
        )

    def manifest(self):
        paths = list(self.root.glob(".legal-material-organizer/*/archive/*/materials_manifest.json"))
        self.assertEqual(len(paths), 1)
        return json.loads(paths[0].read_text(encoding="utf-8"))

    def write_archive(self, path, entries):
        if path.suffix == ".zip":
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(path, "w") as archive:
                    for name, content in entries:
                        archive.writestr(name, content)
        else:
            with tarfile.open(path, "w") as archive:
                for name, content in entries:
                    entry = tarfile.TarInfo(name)
                    entry.size = len(content)
                    archive.addfile(entry, io.BytesIO(content))

    def test_default_hidden_runtime_does_not_hide_extracted_files(self):
        self.write_archive(self.source / "pack.zip", [("nested/visible.txt", b"visible"),
                                                       ("nested/.hidden.txt", b"hidden")])
        result = self.scan()
        self.assertEqual(result.returncode, 0, result.stderr)
        paths = {item["display_path"] for item in self.manifest()["materials"]}
        self.assertEqual(paths, {"pack.zip", "pack.zip!/nested/visible.txt"})

    def test_include_hidden_remains_explicitly_optional(self):
        self.write_archive(self.source / "pack.zip", [("visible.txt", b"visible"),
                                                       (".hidden.txt", b"hidden")])
        result = self.scan(self.source, "--include-hidden")
        self.assertEqual(result.returncode, 0, result.stderr)
        paths = {item["display_path"] for item in self.manifest()["materials"]}
        self.assertEqual(paths, {"pack.zip", "pack.zip!/visible.txt", "pack.zip!/.hidden.txt"})

    def test_source_directory_symlinks_are_not_followed(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "secret.txt").write_bytes(b"synthetic outside")
        for link, target in (("file-link.txt", outside / "secret.txt"), ("directory-link", outside)):
            with self.subTest(link=link):
                path = self.source / link
                path.symlink_to(target)
                result = self.scan()
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("符号链接", result.stderr)
                self.assertFalse(list(self.root.glob(".legal-material-organizer/*/archive/*/materials_manifest.json")))
                path.unlink()

    def test_root_symlink_requires_explicit_target(self):
        outside = self.root / "outside.txt"
        outside.write_bytes(b"synthetic outside")
        link = self.source / "link.txt"
        link.symlink_to(outside)
        result = self.scan(link)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("符号链接", result.stderr)
        self.assertFalse(list(self.source.glob(".legal-material-organizer/*/archive/*/materials_manifest.json")))

    def test_archive_duplicate_and_alias_names_are_not_overwritten(self):
        for suffix in (".zip", ".tar"):
            for names in (("copy.txt", "copy.txt"),
                          ("dir/copy.txt", "dir/./copy.txt"),
                          ("Name.txt", "name.txt"),
                          ("caf\u00e9.txt", "cafe\u0301.txt"),
                          ("file", "file/child.txt"),
                          ("Folder/a.txt", "folder/b.txt")):
                with self.subTest(suffix=suffix, names=names):
                    pack = self.source / ("pack" + suffix)
                    self.write_archive(pack, [(names[0], b"first"), (names[1], b"second")])
                    before = pack.read_bytes()
                    archive = self.root / "archive"
                    work = self.root / "work"
                    result = self.scan(self.source, "--archive-dir", str(archive), "--work-dir", str(work))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    data = json.loads(sorted(archive.glob("*/materials_manifest.json"))[-1].read_text(encoding="utf-8"))
                    rows = [m for m in data["materials"] if m.get("lifecycle_status") != "missing"]
                    self.assertEqual(len(rows), 1)
                    self.assertTrue(rows[0]["needs_human_review"])
                    self.assertNotEqual(rows[0]["status"], "已拆包")
                    self.assertTrue(any(r["status"] == "failed" and r["run_type"] == "extract" for r in data["processing_runs"]))
                    self.assertFalse(any(p.is_file() for p in (work / "extracted_containers").rglob("*")))
                    self.assertEqual(pack.read_bytes(), before)
                    pack.unlink()


if __name__ == "__main__":
    unittest.main()
