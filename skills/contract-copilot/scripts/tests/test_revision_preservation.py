from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import sys
from xml.dom import minidom

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.docx.reviewer import ContractReviewer
from scripts.review.action_executor import apply_finding
from scripts.tests import test_runtime_regressions as runtime_tests


class RevisionPreservationTests(unittest.TestCase):
    def make_reviewer(self, root, body):
        runtime_tests.RuntimeRegressionTests()._write_minimal_unpacked_docx(root, include_comment_parts=True)
        (root / 'word/document.xml').write_text(
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<w:body><w:p>' + body + '</w:p></w:body></w:document>', encoding='utf-8')
        (root / 'word/_rels/document.xml.rels').write_text(
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rLink" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
            'Target="https://example.invalid/synthetic" TargetMode="External"/></Relationships>', encoding='utf-8')
        return ContractReviewer(root, author='Reviewer', initials='RV')

    def test_single_and_split_run_preserve_unrelated_structures(self):
        prefix = ('<w:bookmarkStart w:id="7" w:name="point"/><w:commentRangeStart w:id="2"/>'
                  '<w:r><w:rPr><w:i/></w:rPr><w:t>前文</w:t></w:r><w:commentRangeEnd w:id="2"/>'
                  '<w:r><w:commentReference w:id="2"/></w:r>')
        suffix = ('<w:hyperlink r:id="rLink" w:anchor="point"><w:r><w:rPr><w:color w:val="0000FF"/>'
                  '</w:rPr><w:t>链接</w:t></w:r></w:hyperlink><w:bookmarkEnd w:id="7"/>')
        for split in (False, True):
            with self.subTest(split=split), TemporaryDirectory() as tmp:
                root = Path(tmp) / 'doc'
                target = ('<w:r><w:rPr><w:b/></w:rPr><w:t>金</w:t></w:r>'
                          '<w:r><w:rPr><w:i/></w:rPr><w:t>额</w:t></w:r>') if split else (
                          '<w:r><w:rPr><w:b/></w:rPr><w:t>金额</w:t></w:r>')
                reviewer = self.make_reviewer(root, prefix + target + suffix)
                editor = reviewer.doc['word/document.xml']
                paragraph = editor.dom.getElementsByTagName('w:p')[0]
                original = {tag: [n.toxml() for n in paragraph.getElementsByTagName(tag)]
                            for tag in ('w:hyperlink', 'w:bookmarkStart', 'w:bookmarkEnd',
                                        'w:commentRangeStart', 'w:commentRangeEnd', 'w:commentReference')}
                rels = minidom.parse(str(root / 'word/_rels/document.xml.rels')).getElementsByTagName('Relationship')[0].toxml()
                reviewer.replace_text('金额', '价款')
                reviewer.save(validate=True)
                output = minidom.parse(str(root / 'word/document.xml'))
                for tag, expected in original.items():
                    self.assertEqual([n.toxml() for n in output.getElementsByTagName(tag)], expected)
                self.assertIn(rels, [n.toxml() for n in minidom.parse(str(root / 'word/_rels/document.xml.rels')).getElementsByTagName('Relationship')])
                self.assertEqual(output.getElementsByTagName('w:ins')[0].getElementsByTagName('w:t')[0].firstChild.data, '价款')
                self.assertEqual(''.join(n.firstChild.data for n in output.getElementsByTagName('w:delText')), '金额')
                self.assertTrue(output.getElementsByTagName('w:i'))
                self.assertTrue(output.getElementsByTagName('w:b'))

    def test_existing_revision_and_ambiguous_match_do_not_mutate(self):
        samples = [
            ('<w:r><w:t>金额</w:t></w:r><w:ins><w:r><w:t>增补</w:t></w:r></w:ins>', 'existing tracked'),
            ('<w:r><w:t>金额与金额</w:t></w:r>', 'Multiple'),
        ]
        for body, error in samples:
            with self.subTest(error=error), TemporaryDirectory() as tmp:
                reviewer = self.make_reviewer(Path(tmp) / 'doc', body)
                editor = reviewer.doc['word/document.xml']
                before = editor.dom.toxml()
                with self.assertRaisesRegex(ValueError, error):
                    reviewer.replace_text('金额', '价款')
                self.assertEqual(editor.dom.toxml(), before)

    def test_complex_target_becomes_comment_without_text_rewrite(self):
        with TemporaryDirectory() as tmp:
            reviewer = self.make_reviewer(Path(tmp) / 'doc',
                '<w:hyperlink r:id="rLink"><w:r><w:t>金额</w:t></w:r></w:hyperlink>')
            editor = reviewer.doc['word/document.xml']
            link = editor.dom.getElementsByTagName('w:hyperlink')[0].toxml()
            result = apply_finding(reviewer, {'id': 'T1', 'action': 'replace', 'target_text': '金额',
                                             'replacement_text': '价款', 'comment': '建议修改'})
            self.assertEqual(result['status'], 'failed')
            self.assertEqual(result['action'], 'comment')
            self.assertIn('未执行替换', result['message'])
            self.assertEqual(editor.dom.getElementsByTagName('w:hyperlink')[0].toxml(), link)
            self.assertFalse(editor.dom.getElementsByTagName('w:del'))
            self.assertEqual(len(reviewer.doc['word/comments.xml'].dom.getElementsByTagName('w:comment')), 1)

    def test_partial_target_keeps_unmodified_run_styles_and_text(self):
        with TemporaryDirectory() as tmp:
            reviewer = self.make_reviewer(Path(tmp) / 'doc',
                '<w:r><w:rPr><w:b/></w:rPr><w:t>前缀金额</w:t></w:r>'
                '<w:r><w:rPr><w:i/></w:rPr><w:t>付款尾部</w:t></w:r>')
            reviewer.replace_text('金额付款', '价款付款')
            dom = reviewer.doc['word/document.xml'].dom
            self.assertEqual(''.join(n.firstChild.data for n in dom.getElementsByTagName('w:delText')), '金额')
            italics = [n for n in dom.getElementsByTagName('w:r') if n.getElementsByTagName('w:i')]
            self.assertEqual(len(italics), 1)
            self.assertEqual(italics[0].getElementsByTagName('w:t')[0].firstChild.data, '付款尾部')

    def test_crossing_bookmark_requires_comment_not_rewrite(self):
        with TemporaryDirectory() as tmp:
            reviewer = self.make_reviewer(Path(tmp) / 'doc',
                '<w:r><w:t>金</w:t></w:r><w:bookmarkStart w:id="7" w:name="point"/>'
                '<w:r><w:t>额</w:t></w:r><w:bookmarkEnd w:id="7"/>')
            result = apply_finding(reviewer, {'id': 'T2', 'action': 'replace', 'target_text': '金额',
                                             'replacement_text': '价款', 'comment': '建议修改'})
            self.assertEqual(result['status'], 'failed')
            self.assertIn('已改批注', result['message'])
            dom = reviewer.doc['word/document.xml'].dom
            self.assertEqual(len(dom.getElementsByTagName('w:bookmarkStart')), 1)
            self.assertFalse(dom.getElementsByTagName('w:del'))

    def test_multiple_changes_accept_and_reject_reconstruct_text(self):
        cases = [
            (('合同金额', '及期限'), '合同金额及期限', '合同价款及周期'),
            (('付款', '期限'), '付款期限', '预付款期限届满'),
            (('合 同', '条款'), '合 同条款', '合同条款'),
        ]
        for runs, old, new in cases:
            with self.subTest(old=old, new=new), TemporaryDirectory() as tmp:
                body = ''.join('<w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">' +
                               value + '</w:t></w:r>' for value in runs)
                reviewer = self.make_reviewer(Path(tmp) / 'doc', body)
                reviewer.replace_text(old, new)
                dom = reviewer.doc['word/document.xml'].dom
                paragraph = dom.getElementsByTagName('w:p')[0]
                def text_for(node, accept):
                    if getattr(node, 'tagName', '') == ('w:del' if accept else 'w:ins'):
                        return ''
                    if getattr(node, 'tagName', '') in ('w:t', 'w:delText'):
                        return ''.join(c.data for c in node.childNodes if c.nodeType == c.TEXT_NODE)
                    return ''.join(text_for(c, accept) for c in node.childNodes if c.nodeType == c.ELEMENT_NODE)
                self.assertEqual(text_for(paragraph, False), old)
                self.assertEqual(text_for(paragraph, True), new)
