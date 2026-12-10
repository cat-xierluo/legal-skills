import contextlib
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import appendix_pages


def document(*page_texts):
    return SimpleNamespace(pages=[
        SimpleNamespace(extract_text=lambda value=text: value) for text in page_texts
    ])


class AppendixPagesTest(unittest.TestCase):
    def verify(self, original, combined, citation="附件1第1页"):
        with patch.object(appendix_pages, "PdfReader", side_effect=[
            document(citation, combined), document(original)
        ]), contextlib.redirect_stdout(io.StringIO()):
            appendix_pages.verify("bundle.pdf", 1, [(1, 1, 1)], ["source.pdf"])

    def test_header_may_precede_or_follow_unchanged_text(self):
        original = "附件1第1页\nnot guilty\n1 200"
        self.verify(original, "附件 1　 第 1 页\n" + original)
        self.verify(original, original + "\n附件1第1页")

    def test_original_header_text_does_not_count_as_added_header(self):
        original = "附件1第1页\n原文"
        with self.assertRaisesRegex(ValueError, "正文与对应文件不符"):
            self.verify(original, original)

    def test_rejects_removed_word_space_and_number_separator(self):
        for original, combined in [("not guilty", "notguilty"), ("1 200", "1200")]:
            with self.subTest(original=original), self.assertRaisesRegex(ValueError, "正文与对应文件不符"):
                self.verify(original, "附件1第1页\n" + combined)

    def test_unextractable_original_requires_visual_review(self):
        with self.assertRaisesRegex(ValueError, "须逐页目视核对.*附件1第1页"):
            self.verify("", "附件1第1页")

    def test_incorrect_report_reference_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "正文引用与计划不一致"):
            self.verify("正文", "附件1第1页\n正文", citation="附件1第2页")


if __name__ == "__main__":
    unittest.main()
