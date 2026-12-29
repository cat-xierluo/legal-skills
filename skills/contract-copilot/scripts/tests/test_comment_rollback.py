"""批注写入的原子性：要么整条写进去，要么不留任何痕迹。

对应 review 的第二项必须修复问题（M05）：批注写入不是原子操作时，中途出错会留下没有批注内容的锚点，
而调用方无法区分“还没动文档的定位失败”和“写到一半失败”。
"""

from __future__ import annotations

import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

SKILL_ROOT = Path(__file__).resolve().parents[2]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts.docx.document import CommentWriteError, Document  # noqa: E402
from scripts.docx.utilities import NodeLookupError  # noqa: E402
from scripts.review.apply_review_plan import unpack_docx  # noqa: E402

PARAGRAPHS = ("测试设备采购合同", "第一条 标的：乙方向甲方提供设备一批。", "第二条 合同总价：人民币壹拾万元。",
              "第三条 乙方应在收到全部货款后发货。", "第四条 交货地址：乙方仓库。", "第五条 签署日期：________")


def simple_docx(path: Path) -> None:
    """一份最小的 Word 文件：只有正文和设置两个部件。"""
    body = "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in PARAGRAPHS)
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/settings.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>'
        ),
        "word/_rels/document.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" '
            'Target="settings.xml"/></Relationships>'
        ),
        "word/settings.xml": '<?xml version="1.0" encoding="UTF-8"?><w:settings xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"/>',
        "word/document.xml": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{body}</w:body></w:document>"
        ),
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)


class CommentRollbackTests(unittest.TestCase):
    def _document(self, root: Path) -> Document:
        simple_docx(root / "input.docx")
        unpack_docx(root / "input.docx", root / "unpacked")
        return Document(root / "unpacked", author="测试律师", initials="测")

    def test_lookup_errors_are_recognizable_and_leave_the_document_alone(self) -> None:
        with TemporaryDirectory() as tmp:
            document = self._document(Path(tmp))
            editor = document["word/document.xml"]
            self.assertTrue(issubclass(NodeLookupError, ValueError))
            with self.assertRaisesRegex(NodeLookupError, "Node not found"):
                editor.get_node(tag="w:p", contains="原文里没有的一句话")
            with self.assertRaisesRegex(NodeLookupError, "Multiple nodes found"):
                editor.get_node(tag="w:p", contains="条")
            self.assertEqual(0, editor.dom.toxml().count("commentRangeStart"))

    def test_comment_is_written_completely_or_not_at_all(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            document = self._document(root)
            editor = document["word/document.xml"]
            first = editor.get_node(tag="w:p", contains="第三条")
            self.assertEqual(0, document.add_comment(first, first, "第一条批注"))
            second = editor.get_node(tag="w:p", contains="第五条")

            def boom(*args, **kwargs):
                raise RuntimeError("模拟写入失败")

            document._add_to_comments_extended_xml = boom
            with self.assertRaisesRegex(CommentWriteError, "已撤回这一条批注的全部改动"):
                document.add_comment(second, second, "第二条批注")
            # 正文里的锚点、批注内容和编号都没有留下这一条的痕迹
            self.assertEqual(1, editor.dom.toxml().count("commentRangeStart"))
            self.assertEqual(1, editor.dom.toxml().count("commentRangeEnd"))
            self.assertEqual(1, editor.dom.toxml().count("commentReference"))
            comments_xml = document["word/comments.xml"].dom.toxml()
            self.assertEqual(1, comments_xml.count("<w:comment "))
            self.assertNotIn("第二条批注", comments_xml)
            self.assertNotIn("第二条批注", editor.dom.toxml())
            self.assertEqual(1, document.next_comment_id)
            self.assertEqual([0], list(document.existing_comments))

            document._add_to_comments_extended_xml = Document._add_to_comments_extended_xml.__get__(document)
            third = editor.get_node(tag="w:p", contains="第四条")
            self.assertEqual(1, document.add_comment(third, third, "第三条批注"))
            self.assertEqual(2, editor.dom.toxml().count("commentRangeStart"))
            self.assertEqual(2, document["word/comments.xml"].dom.toxml().count("<w:comment "))

    def test_first_comment_failing_removes_the_parts_it_created(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            document = self._document(root)
            editor = document["word/document.xml"]
            node = editor.get_node(tag="w:p", contains="第三条")

            def boom(*args, **kwargs):
                raise RuntimeError("模拟写入失败")

            document._add_to_comments_ids_xml = boom
            with self.assertRaises(CommentWriteError):
                document.add_comment(node, node, "批注")
            self.assertEqual(0, editor.dom.toxml().count("commentRangeStart"))
            self.assertFalse((root / "unpacked" / "word" / "comments.xml").exists())
            self.assertFalse((root / "unpacked" / "word" / "commentsExtended.xml").exists())
            self.assertEqual(0, document.next_comment_id)

    def test_failure_in_the_middle_keeps_earlier_comments_intact(self) -> None:
        # 第二条写到一半失败：第一条批注必须原样保留，第三条照常能写
        with TemporaryDirectory() as tmp:
            document = self._document(Path(tmp))
            editor = document["word/document.xml"]
            self.assertEqual(0, document.add_comment(editor.get_node(tag="w:p", contains="第三条"), editor.get_node(tag="w:p", contains="第三条"), "保留的批注"))
            original = document._add_to_comments_xml

            def flaky(*args, **kwargs):
                raise RuntimeError("模拟写入失败")

            document._add_to_comments_xml = flaky
            with self.assertRaises(CommentWriteError):
                document.add_comment(editor.get_node(tag="w:p", contains="第五条"), editor.get_node(tag="w:p", contains="第五条"), "失败的批注")
            self.assertEqual(1, editor.dom.toxml().count("commentRangeStart"))
            self.assertIn("保留的批注", document["word/comments.xml"].dom.toxml())

            document._add_to_comments_xml = original.__get__(document)
            self.assertEqual(1, document.add_comment(editor.get_node(tag="w:p", contains="第四条"), editor.get_node(tag="w:p", contains="第四条"), "后面的批注"))
            self.assertEqual(2, editor.dom.toxml().count("commentRangeStart"))
            self.assertEqual(2, document["word/comments.xml"].dom.toxml().count("<w:comment "))

    def test_failure_at_the_last_step_removes_every_created_part(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            document = self._document(root)
            editor = document["word/document.xml"]
            node = editor.get_node(tag="w:p", contains="第三条")

            def boom(*args, **kwargs):
                raise RuntimeError("模拟写入失败")

            document._add_to_comments_extensible_xml = boom
            with self.assertRaises(CommentWriteError):
                document.add_comment(node, node, "批注")
            self.assertEqual(0, editor.dom.toxml().count("commentRangeStart"))
            self.assertEqual(0, editor.dom.toxml().count("commentReference"))
            for name in ("comments.xml", "commentsExtended.xml", "commentsIds.xml", "commentsExtensible.xml"):
                self.assertFalse((root / "unpacked" / "word" / name).exists(), name)



if __name__ == "__main__":
    unittest.main()
