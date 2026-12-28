"""离线验证可选索引，只使用临时文本和空占位文件。"""

import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import build_article_inventory as inventory


class InventoryTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.source = Path(workspace.name)
        self.output = self.source / "processed"

    def scan(self):
        stdout = io.StringIO()
        argv = ["inventory", str(self.source), "--output-dir", str(self.output)]
        with patch.object(sys, "argv", argv), redirect_stdout(stdout):
            inventory.main()
        rows = (self.output / "article_inventory.jsonl").read_text(encoding="utf-8")
        self.records = [json.loads(line) for line in rows.splitlines()]
        self.markdown = (self.output / "article_inventory.md").read_text(encoding="utf-8")
        return json.loads(stdout.getvalue())

    def test_mixed_sources_only_read_text_and_subtitles(self):
        (self.source / "a.md").write_text("# 讲稿\n正文", encoding="utf-8")
        (self.source / "b.VTT").write_text("WEBVTT\n字幕", encoding="utf-8")
        for name in ("c.docx", "d.pdf", "e.PPTX", "f.mhtml", "g.other"):
            (self.source / name).touch()
        with patch.object(inventory, "read_text", wraps=inventory.read_text) as read:
            summary = self.scan()
        self.assertEqual([call.args[0].name for call in read.call_args_list], ["a.md", "b.VTT"])
        self.assertEqual(summary["source_count"], 6)
        self.assertEqual(summary["preprocess_count"], 4)
        self.assertEqual(summary["unindexed_by_extension"], {".other": 1})
        self.assertEqual(self.records[0]["title"], "讲稿")
        self.assertEqual(self.records[1]["source_type"], "逐字稿")
        self.assertEqual([r["processing_status"] for r in self.records], [
            "可直接通读", "可直接通读", "需转换格式", "需提取文本或 OCR",
            "需转换格式", "需转换格式",
        ])
        self.assertEqual(self.records[4]["source_type"], "需预处理：演示课件")
        self.assertEqual(self.records[5]["source_type"], "需预处理：网页存档")
        for record in self.records[2:]:
            self.assertEqual((record["chars"], record["lines"]), (0, 0))
        with (self.output / "article_inventory.csv").open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        for field in ("id", "relative_path", "source_type", "processing_status"):
            self.assertEqual([r[field] for r in rows], [r[field] for r in self.records])
        self.assertIn("e.PPTX", self.markdown)
        self.assertIn("f.mhtml", self.markdown)

    def test_only_slides_and_archives_need_conversion(self):
        names = ("讲义.ppt", "放映.ppsx", "课程.odp", "页面.HTML", "存档.mht", "备份.webarchive")
        for name in names:
            (self.source / name).touch()
        with patch.object(inventory, "read_text", side_effect=AssertionError):
            summary = self.scan()
        self.assertEqual(summary["preprocess_count"], len(names))
        self.assertEqual(summary["unindexed_count"], 0)
        self.assertEqual({r["relative_path"] for r in self.records}, set(names))
        self.assertEqual({r["processing_status"] for r in self.records}, {"需转换格式"})

    def test_unsupported_files_are_counted_even_with_zero_records(self):
        for name in ("课件.lesson", "旧稿.LESSON", "讲义"):
            (self.source / name).touch()
        for directory in ("assets", "processed", "书稿策划输出"):
            folder = self.source / directory
            folder.mkdir()
            (folder / "ignored.lesson").touch()
            (folder / "ignored.txt").touch()
        summary = self.scan()
        self.assertEqual(self.records, [])
        self.assertEqual(summary["source_count"], 0)
        self.assertEqual(summary["unindexed_count"], 3)
        self.assertEqual(summary["unindexed_by_extension"], {".lesson": 2, "无扩展名": 1})
        self.assertIn("`.lesson` × 2", self.markdown)
        self.assertIn("转换为可读文本", self.markdown)
        self.assertEqual(self.scan(), summary)

    def test_repeated_scan_ignores_own_outputs_but_keeps_nearby_sources(self):
        self.output = self.source / "results"
        self.output.mkdir()
        (self.output / "notes.md").write_text("# 正文", encoding="utf-8")
        (self.output / "other.csv").write_text("素材", encoding="utf-8")
        (self.source / "article_inventory.md").write_text("# 用户文章", encoding="utf-8")
        first = self.scan()
        second = self.scan()
        self.assertEqual(first, second)
        self.assertEqual((second["source_count"], second["unindexed_count"]), (2, 1))
        self.assertEqual({r["relative_path"] for r in self.records}, {"results/notes.md", "article_inventory.md"})
        old = self.source / "old-results"
        old.mkdir()
        for name in ("article_inventory.csv", "article_inventory.jsonl", "article_inventory.md"):
            (old / name).write_bytes((self.output / name).read_bytes())
        self.assertEqual(self.scan(), second)

    def test_empty_historical_jsonl_with_companion_is_excluded(self):
        old = self.source / "old-results"
        old.mkdir()
        (old / "article_inventory.jsonl").touch()
        (old / "article_inventory.md").write_text("# 素材清单\n", encoding="utf-8")
        summary = self.scan()
        self.assertEqual((summary["source_count"], summary["unindexed_count"]), (0, 0))

    def test_empty_directory_has_no_unindexed_sources(self):
        summary = self.scan()
        self.assertEqual(summary["source_count"], 0)
        self.assertEqual(summary["unindexed_count"], 0)
        self.assertEqual(summary["unindexed_by_extension"], {})
        self.assertNotIn("转换为可读文本", self.markdown)


if __name__ == "__main__":
    unittest.main()
