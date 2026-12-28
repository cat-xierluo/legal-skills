"""Exercise the staged change classifier without invoking Git."""

import unittest
from unittest.mock import patch

import categorize_changes


class ChangeTypeTests(unittest.TestCase):
    def classify(self, changes, path="module.py"):
        diff = f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n{changes}\n"
        with patch.object(categorize_changes.subprocess, "run") as run:
            run.return_value.stdout = diff
            return categorize_changes.detect_code_change_type(path)

    def test_function_names_are_not_fix_keywords(self):
        for name in ("fixture_user", "prefix", "debug_mode", "dispatch"):
            with self.subTest(name=name):
                self.assertEqual(self.classify(f"-value = None\n+def {name}():"), "feat")

    def test_ignore_path_and_unchanged_context(self):
        self.assertEqual(self.classify(" # fix later\n+def parse():", "fix.py"), "feat")

    def test_explicit_fix_keeps_priority(self):
        for hint in ("bugfix", "FIX", "hotfix", "修复越界"):
            with self.subTest(hint=hint):
                changes = f"-return items[index]\n+return items[index - 1]  # {hint}"
                self.assertEqual(self.classify(changes), "fix")
        self.assertEqual(self.classify("+# fix boundary\n+def guard():"), "fix")

    def test_balanced_edit_has_no_keyword(self):
        self.assertEqual(self.classify("-prefix = old\n+prefix = address"), "style")


if __name__ == "__main__":
    unittest.main()
