"""24 专利经济损失原答格：惩罚性赔偿两框及跨段公式变量，合成 CLI DOCX。"""
import copy
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from lxml import etree
from test_checkbox_run_preservation import SKILL, W, run_layout, runs, table_shape, text
from e2e_review_contract import patent_punitive_answer_ok, patent_economic_answer_ok

CASE = '24-patent'
LABEL = '2. 赔偿经济损失'
FIRST = '是否包含惩罚性赔偿：包含□    计算方法：基数    元  ×（1+ 惩罚性赔'
SECOND = '偿倍数） 不包含□'


def normalize(value):
    return re.sub(r'\s+', '', value)


def row(root):
    matches = [r for r in root.iter(W+'tr') if len(r.findall(W+'tc')) == 2
               and normalize(text(r.findall(W+'tc')[0])) == normalize(LABEL)]
    if len(matches) != 1:
        raise AssertionError('原经济损失题行不唯一')
    return matches[0]


def answer(root):
    return row(root).findall(W+'tc')[1].findall(W+'p')


def raw_runs(p):
    return [tuple(t.text or '' for t in r.iter(W+'t')) for r in p.iter(W+'r')]


def data(value, legacy=None, economic=None):
    result = {} if value is None else {'诉讼请求': {'惩罚性赔偿': value}}
    if economic is not None:
        result.setdefault('诉讼请求', {})['经济损失'] = economic
    if legacy is not None:
        result['勾选'] = legacy
    return result


class PatentPunitiveSlots(unittest.TestCase):
    def test_true_false_unknown_keep_both_original_boxes_and_formula_runs(self):
        with tempfile.TemporaryDirectory(prefix='ecg-patent-options-') as tmp:
            d = Path(tmp)
            base = run_layout(CASE, {}, d, 'base')
            source_paragraphs = answer(base)
            self.assertEqual([text(p) for p in source_paragraphs[1:3]], [FIRST, SECOND])
            for i, (value, legacy, expected_first, expected_second) in enumerate([
                ({'勾选': True, '基数': '123元', '倍数': '2'}, {'包含': '包含'},
                 FIRST.replace('包含□', '包含☑').replace('基数    元', '基数 123 元').replace('×（1+ 惩罚性赔', '×（1+ 2'),
                 SECOND.replace('偿倍数', '')),
                ({'勾选': False}, None, FIRST, SECOND.replace('不包含□', '不包含☑')),
                ({'勾选': '未知'}, None, FIRST, SECOND),
                ({'勾选': 1}, None, FIRST, SECOND),
                ({}, None, FIRST, SECOND),
                (None, {'包含': '包含'}, FIRST.replace('包含□', '包含☑'), SECOND),
                (None, {'不包含': '不包含'}, FIRST, SECOND.replace('不包含□', '不包含☑')),
                ({'勾选': True, '基数': 0}, None,
                 FIRST.replace('包含□', '包含☑').replace('基数    元', '基数 0 元'), SECOND),
                ({'倍数': '1.5'}, None, FIRST.replace('×（1+ 惩罚性赔', '×（1+ 1.5'), SECOND.replace('偿倍数', '')),
            ]):
                with self.subTest(i=i):
                    root = run_layout(CASE, data(value, legacy), d, str(i))
                    actual = answer(root)
                    self.assertEqual([text(p) for p in actual[1:3]], [expected_first, expected_second])
                    self.assertEqual(table_shape(root), table_shape(base))
                    self.assertEqual(len(actual), len(source_paragraphs))
                    for a, b in zip(actual[1:3], source_paragraphs[1:3]):
                        self.assertEqual([props for _, props in runs(a)], [props for _, props in runs(b)])
                        self.assertEqual(len(raw_runs(a)), len(raw_runs(b)))
                    if i == 0:
                        self.assertEqual(raw_runs(actual[1]), [('是否包含惩罚性赔偿：包含☑    计算方法：基数 123 元 ',), (' ×（1+ 2',)])
                        self.assertEqual(raw_runs(actual[2]), [('）',), (' ',), ('不包含□',)])
                    for idx in (0, 3):
                        self.assertEqual(etree.tostring(actual[idx]), etree.tostring(source_paragraphs[idx]))
                    for before, after in zip(base.iter(W+'tr'), root.iter(W+'tr')):
                        if before == row(base):
                            self.assertEqual(etree.tostring(before.findall(W+'tc')[0]), etree.tostring(after.findall(W+'tc')[0]))
                        else:
                            self.assertEqual(etree.tostring(before), etree.tostring(after))

    def assert_refused(self, d, stem, value, legacy=None, templates=None, economic=None):
        src = d/(stem+'.json'); dst = d/(stem+'.docx')
        src.write_text(json.dumps(data(value, legacy, economic), ensure_ascii=False), encoding='utf-8')
        dst.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
        cmd = [sys.executable, str(SKILL/'scripts/fill_template.py'), '--case-type', CASE,
               '--elements', str(src), '--output', str(dst), '--layout-check', 'docx']
        if templates is not None:
            cmd.extend(['--templates-dir', str(templates)])
        result = subprocess.run(cmd, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(dst.read_bytes(), b'SYNTHETIC EXISTING OUTPUT')

    def test_conflicting_nonfinite_or_unplaceable_input_keeps_existing_output(self):
        with tempfile.TemporaryDirectory(prefix='ecg-patent-refuse-') as tmp:
            d = Path(tmp)
            vectors = [
                ({'勾选': False, '基数': 0}, None),
                ({'勾选': False, '倍数': 2}, None),
                ({'勾选': True}, {'不包含': '不包含'}),
                ({'勾选': '未知'}, {'包含': '包含'}),
                (None, {'包含': ['包含', '不包含']}),
                ({'勾选': True, '倍数': '未知'}, None),
                ({'勾选': True, '倍数': float('inf')}, None),
                ({'勾选': True, '基数': float('nan')}, None),
                ({'勾选': True, '倍数': False}, None),
            ]
            for i, (value, legacy) in enumerate(vectors):
                with self.subTest(i=i):
                    self.assert_refused(d, str(i), value, legacy)
            source = next((SKILL/'templates').glob('24*-民事起诉状'))
            templates = d/'templates'; copied = templates/source.name
            shutil.copytree(source, copied)
            xml = copied/'word/document.xml'; root = etree.parse(str(xml))
            p = answer(root)[2]
            next(t for t in p.iter(W+'t') if '偿倍数' in t.text).text = '变量移位）'
            root.write(str(xml), encoding='UTF-8', xml_declaration=True)
            self.assert_refused(d, 'drift', {'勾选': True, '倍数': 2}, templates=templates)
            # Same visible paragraph, changed run boundary: refuse rather
            # than move the original label/space into a different styled run.
            shutil.rmtree(copied)
            shutil.copytree(source, copied)
            root = etree.parse(str(xml))
            p = answer(root)[1]
            a, b = list(p.iter(W+'t'))
            a.text = a.text + b.text[0]
            b.text = b.text[1:]
            self.assertEqual(text(p), FIRST)
            root.write(str(xml), encoding='UTF-8', xml_declaration=True)
            self.assert_refused(d, 'run-drift', {'勾选': True, '基数': 2}, templates=templates)
            shutil.rmtree(copied)
            shutil.copytree(source, copied)
            root = etree.parse(str(xml))
            p = answer(root)[0]
            node = next(t for t in p.iter(W+'t') if '经济损失' in (t.text or ''))
            node.text = node.text.replace('经济损失        元', '经济损失另列')
            root.write(str(xml), encoding='UTF-8', xml_declaration=True)
            self.assert_refused(d, 'economic-drift', None, templates=templates, economic=321)
            for i, (amount, choices) in enumerate([
                (float('nan'), None), (float('inf'), None), (False, None),
                (321, {'经济损失': '无'}),
                (0, {'经济损失': ['有', '无']}),
            ]):
                self.assert_refused(d, 'economic-'+str(i), None, choices, economic=amount)

    def test_economic_amount_writes_original_cell_without_rebinding_other_choices(self):
        with tempfile.TemporaryDirectory(prefix='ecg-patent-economic-') as tmp:
            d = Path(tmp)
            base = run_layout(CASE, {}, d, 'base')
            before = answer(base)
            vectors = [
                ('321元', None, '有☑    经济损失 321 元', '无□'),
                (0, None, '有□    经济损失 0 元', '无□'),
                ('0.00元', {'经济损失': '无'}, '有□    经济损失 0.00 元', '无☑'),
                (None, {'经济损失': '有'}, '有☑    经济损失        元', '无□'),
                (321, {'经济损失': '有'}, '有☑    经济损失 321 元', '无□'),
            ]
            for i, (amount, legacy, expected_p, expected_q) in enumerate(vectors):
                with self.subTest(i=i):
                    root = run_layout(CASE, data(None, legacy, amount), d, str(i))
                    actual = answer(root)
                    self.assertEqual(text(actual[0]), expected_p)
                    self.assertEqual(text(actual[3]), expected_q)
                    self.assertEqual(table_shape(root), table_shape(base))
                    self.assertEqual(raw_runs(actual[0]), [(expected_p,)])
                    self.assertEqual(raw_runs(actual[3]), [(expected_q,)])
                    for index in (1, 2):
                        self.assertEqual(etree.tostring(actual[index]), etree.tostring(before[index]))
                    # A top-level scoped “有” must not leak into another row
                    # mentioning economic losses after this original box is checked.
                    for b, a in zip(base.iter(W+'tr'), root.iter(W+'tr')):
                        if b == row(base):
                            self.assertEqual(etree.tostring(b.findall(W+'tc')[0]),
                                             etree.tostring(a.findall(W+'tc')[0]))
                        else:
                            self.assertEqual(etree.tostring(b), etree.tostring(a))

    def test_e2e_sample_amount_and_original_boxes_exact_wrong_slot_or_duplicate_rejected(self):
        with tempfile.TemporaryDirectory(prefix='ecg-patent-e2e-') as tmp:
            d = Path(tmp)
            # Minimal synthetic sample values matching the already-committed E2E
            # contract; never use identifying party fields for this regression.
            root = run_layout(CASE, data({'勾选': True, '基数': '100000', '倍数': '1'}, economic='300000'), d, 'sample')
            self.assertTrue(patent_punitive_answer_ok(root))
            self.assertTrue(patent_economic_answer_ok(root))
            for mode in ('wrong-row', 'wrong-digits', 'wrong-economic-digits', 'double-check', 'duplicate'):
                broken = copy.deepcopy(root)
                target = row(broken)
                if mode == 'duplicate':
                    target.addnext(copy.deepcopy(target))
                elif mode == 'wrong-row':
                    for node in target.findall(W+'tc')[0].iter(W+'t'):
                        node.text = '其他题'
                elif mode == 'wrong-digits':
                    for node in answer(broken)[1].iter(W+'t'):
                        if '100000' in (node.text or ''):
                            node.text = node.text.replace('100000', '1000000')
                            break
                elif mode == 'wrong-economic-digits':
                    for node in answer(broken)[0].iter(W+'t'):
                        if '300000' in (node.text or ''):
                            node.text = node.text.replace('300000', '3000000')
                            break
                else:
                    for node in answer(broken)[2].iter(W+'t'):
                        if '不包含□' in (node.text or ''):
                            node.text = node.text.replace('不包含□', '不包含☑')
                            break
                self.assertEqual(patent_punitive_answer_ok(broken), mode == 'wrong-economic-digits', mode)
                self.assertEqual(patent_economic_answer_ok(broken), mode in ('wrong-digits', 'double-check'), mode)


if __name__ == '__main__':
    unittest.main()
