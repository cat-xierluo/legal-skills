"""纯文本合成稿与临时词表的离线 CLI 回归。"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().with_name("analyze_stats.py")
TEXT = "发言人1 00:00\n也就是说，先读。\n发言人1 00:30\n然后再看。\n发言人1 01:00\n就是这样。\n"
TABLE = "markers:\n  - {word: 先读, category: 示例}\n  - {word: 就是, category: 示例}\n"


class MarkerTests(unittest.TestCase):
    def analyze(self, *options, text=TEXT, table=None, error=False):
        with tempfile.TemporaryDirectory(dir=SCRIPT.parent) as tmp:
            root = Path(tmp)
            source = root / "talk.txt"
            source.write_text(text, encoding="utf-8")
            if table is not None:
                (root / "words.yaml").write_text(table, encoding="utf-8")
                options = ("--markers", "words.yaml", *options)
            result = subprocess.run(
                [sys.executable, "-B", "-S", str(SCRIPT), str(source), *options],
                cwd=root, text=True, capture_output=True, timeout=10,
            )
        self.assertEqual(result.returncode, 2 if error else 0, result.stderr)
        if error:
            self.assertFalse(result.stdout)
            return result.stderr
        return json.loads(result.stdout), result.stderr

    def test_longest_match_counted_once(self):
        report, _ = self.analyze()
        words = {row["word"]: row for row in report["marker_words"]}
        self.assertEqual(set(words), {"也就是说", "然后", "就是"})
        for word, dist in (("也就是说", [1, 0, 0]), ("然后", [0, 1, 0]), ("就是", [0, 0, 1])):
            self.assertEqual(words[word]["count"], 1)
            self.assertEqual(words[word]["thirds"], dist)

    def test_default_and_explicit_append(self):
        default, _ = self.analyze(table=TABLE)
        explicit, _ = self.analyze("--markers-mode", "append", table=TABLE)
        self.assertEqual(default["marker_words"], explicit["marker_words"])
        self.assertEqual({row["word"] for row in default["marker_words"]},
                         {"也就是说", "就是", "然后", "先读"})

    def test_replace_omits_builtin_but_keeps_independent_counts(self):
        report, _ = self.analyze("--markers-mode", "replace", "--count", "然后,就是", table=TABLE)
        words = {row["word"]: row["count"] for row in report["marker_words"]}
        self.assertEqual(words, {"先读": 1, "就是": 2})
        self.assertEqual(dict(report["starter_top"])["然后"], 1)
        self.assertEqual([row["thirds"] for row in report["ad_hoc_counts"]], [[0, 1, 0], [1, 0, 1]])

    def test_empty_replacement(self):
        report, _ = self.analyze("--markers-mode", "replace", table="markers: []\n")
        self.assertEqual(report["marker_words"], [])

    def test_missing_table_falls_back(self):
        report, warning = self.analyze("--markers", "absent.yaml")
        self.assertIn("默认表", warning)
        self.assertIn("然后", {row["word"] for row in report["marker_words"]})

    def test_replace_requires_recognizable_markers(self):
        warning = self.analyze("--markers-mode", "replace", table="sentence_starters: [好]\n", error=True)
        self.assertIn("markers:", warning)

    def test_replace_cannot_silently_restore_defaults(self):
        for options in ((), ("--markers", "absent.yaml")):
            with self.subTest(options=options):
                warning = self.analyze("--markers-mode", "replace", *options, error=True)
                self.assertIn("--markers", warning)

    def test_custom_long_word_and_confirmation_totals(self):
        table = "markers:\n  - {word: 就是}\n  - {word: 就是这样}\n  - {word: 就是这样}\n"
        report, _ = self.analyze("--markers-mode", "replace", text=TEXT + "对吧。\n", table=table)
        self.assertEqual({row["word"]: row["thirds"] for row in report["marker_words"]},
                         {"就是": [1, 0, 0], "就是这样": [0, 0, 1]})
        self.assertEqual(report["confirm_markers_total"], 0)

    def test_main_speaker_only_in_middle(self):
        text = "发言人2 00:00\n就是。\n发言人1 00:30\n然后。\n发言人2 01:00\n然后。\n"
        report, _ = self.analyze("--speaker", "1", text=text)
        self.assertEqual([row["thirds"] for row in report["marker_words"]], [[0, 1, 0]])

    def test_no_time_keeps_totals_only(self):
        report, _ = self.analyze("--count", "就是", text="发言人1\n也就是说。就是。\n")
        self.assertEqual([row["count"] for row in report["marker_words"]], [1, 1])
        self.assertEqual(report["ad_hoc_counts"][0]["count"], 2)
        for row in report["marker_words"] + report["ad_hoc_counts"]:
            self.assertIsNone(row["thirds"])


if __name__ == "__main__":
    unittest.main()
