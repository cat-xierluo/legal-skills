"""劳动争议: 7 项诉请、诉讼费及调解选项独立，真实 CLI OOXML 回归。"""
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

CLAIMS = (
    ('工资支付', '1. 是否主张工资支付'),
    ('双倍工资', '2. 是否主张未签订书面劳动合同双倍工资'),
    ('加班费', '3. 是否主张加班费'),
    ('未休年休假工资', '4. 是否主张未休年休假工资'),
    ('社保经济损失', '5. 是否主张未依法缴纳社会保险费造成的经济损失'),
    ('解除经济补偿', '6. 是否主张解除劳动合同经济补偿'),
    ('违法解除赔偿金', '7. 是否主张违法解除劳动合同赔偿金'),
)
FEE = '8. 是否主张诉讼费用'
MEDIATION = '是否考虑先行调解'


def normalized(label):
    return re.sub(r'\s+', '', label)


def find_row(root, label):
    rows = [r for r in root.iter(W+'tr') if len(r.findall(W+'tc')) == 2
            and normalized(text(r.findall(W+'tc')[0])) == normalized(label)]
    if len(rows) != 1:
        raise AssertionError(f'问题行不唯一：{label}')
    return rows[0]


def answer(root, label):
    return find_row(root, label).findall(W+'tc')[1].find(W+'p')


def box_runs(paragraph):
    return [(i, props) for i, (s, props) in enumerate(runs(paragraph)) for c in s if c in '□☑']


class LaborClaimCheckboxes(unittest.TestCase):
    def test_all_seven_documented_paths_and_distinct_checkbox_states(self):
        with tempfile.TemporaryDirectory(prefix='ecg-labor-claims-') as tmp:
            directory = Path(tmp)
            base = run_layout('15-labor', {}, directory, 'base')
            vectors = (
                (tuple([True]*7), True),
                (tuple([False]*7), False),
                ((True, False, None, '未知', 1, 'false', True), None),
                ((False, True, True, False, True, None, False), True),
            )
            for i, (states, fee) in enumerate(vectors):
                with self.subTest(vector=i):
                    request = {key: {'勾选': state, '明细': f'合成明细{j}'}
                               for j, ((key, _), state) in enumerate(zip(CLAIMS, states))}
                    request['是否主张诉讼费用'] = fee
                    root = run_layout('15-labor', {'诉讼请求': request}, directory, f'vector-{i}')
                    self.assertEqual(table_shape(root), table_shape(base))
                    for j, ((key, label), state) in enumerate(zip(CLAIMS, states)):
                        before, after = answer(base, label), answer(root, label)
                        expected = text(before)
                        if state is True:
                            expected = expected.replace('是□', '是☑', 1).replace('明细：', f'明细：合成明细{j}', 1)
                        elif state is False:
                            expected = expected.replace('否□', '否☑', 1)
                        self.assertEqual(text(after), expected, key)
                        self.assertEqual(box_runs(after), box_runs(before))
                        if state is not True:
                            self.assertEqual([(s.replace('☑', '□'), props) for s, props in runs(after)], runs(before))
                    fee_before, fee_after = answer(base, FEE), answer(root, FEE)
                    expected_fee = text(fee_before)
                    if fee is True:
                        expected_fee = expected_fee.replace('是□', '是☑', 1)
                    elif fee is False:
                        expected_fee = expected_fee.replace('否□', '否☑', 1)
                    self.assertEqual(text(fee_after), expected_fee)
                    self.assertEqual(box_runs(fee_after), box_runs(fee_before))
                    changed = {normalized(label) for _, label in CLAIMS} | {normalized(FEE)}
                    for b, a in zip(base.iter(W+'tr'), root.iter(W+'tr')):
                        cells = b.findall(W+'tc')
                        if len(cells) != 2 or normalized(text(cells[0])) not in changed:
                            self.assertEqual(text(a), text(b))

    def test_fee_and_mediation_independent_and_unknown_claim_kept_blank(self):
        with tempfile.TemporaryDirectory(prefix='ecg-labor-fee-mediation-') as tmp:
            directory = Path(tmp)
            base = run_layout('15-labor', {}, directory, 'base')
            for i, (fee, med, expected_fee, expected_med) in enumerate((
                (True, None, '是☑    否□', '是□ 否□'),
                (False, None, '是□    否☑', '是□ 否□'),
                (True, '否', '是☑    否□', '是□ 否☑'),
                (False, '是', '是□    否☑', '是☑ 否□'),
                ('未知', None, '是□    否□', '是□ 否□'),
            )):
                with self.subTest(fee=fee, mediation=med):
                    elem = {'诉讼请求': {'工资支付': {'勾选':None,'明细':'待核'},
                                         '加班费': {'明细':'待核'}, '是否主张诉讼费用': fee}}
                    if med is not None:
                        elem['对纠纷解决方式的意愿'] = {'是否考虑先行调解':med}
                    root = run_layout('15-labor', elem, directory, str(i))
                    self.assertEqual(text(answer(root, FEE)), expected_fee)
                    self.assertEqual(text(answer(root, MEDIATION)), expected_med)
                    for _, label in (CLAIMS[0], CLAIMS[2]):
                        self.assertEqual(runs(answer(root, label)), runs(answer(base, label)))

    def test_explicit_fee_with_missing_exact_question_preserves_existing_output(self):
        with tempfile.TemporaryDirectory(prefix='ecg-labor-question-drift-') as tmp:
            directory = Path(tmp)
            source = next((SKILL/'templates').glob('15*-民事起诉状'))
            templates = directory/'templates'
            work = templates/source.name
            shutil.copytree(source, work)
            doc = work/'word/document.xml'
            tree = etree.parse(str(doc))
            row = find_row(tree, FEE)
            node = list(row.findall(W+'tc')[0].iter(W+'t'))[-1]
            node.text = (node.text or '')+'（待核）'
            tree.write(str(doc), encoding='UTF-8', xml_declaration=True)
            input_path = directory/'input.json'
            input_path.write_text(json.dumps({'诉讼请求':{'是否主张诉讼费用':False}},
                                             ensure_ascii=False), encoding='utf-8')
            output_path = directory/'candidate.docx'
            output_path.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
            result = subprocess.run([sys.executable, str(SKILL/'scripts/fill_template.py'),
                                     '--case-type','15-labor','--elements',str(input_path),
                                     '--output',str(output_path),'--templates-dir',str(templates),
                                     '--layout-check','docx'], capture_output=True,text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('15 问题行应唯一', result.stderr)
            self.assertEqual(output_path.read_bytes(), b'SYNTHETIC EXISTING OUTPUT')

    def test_missing_labor_path_not_enabled_for_unrelated_route(self):
        with tempfile.TemporaryDirectory(prefix='ecg-labor-route-') as tmp:
            directory = Path(tmp)
            input_path = directory/'elements.json'
            output_path = directory/'candidate.docx'
            input_path.write_text(json.dumps({'诉讼请求': {'双倍工资': {'勾选':True,'明细':'合成'} }},
                                             ensure_ascii=False), encoding='utf-8')
            output_path.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
            result = subprocess.run([sys.executable, str(SKILL/'scripts/fill_template.py'),
                                     '--case-type','06-sale','--elements',str(input_path),
                                     '--output',str(output_path),'--layout-check','docx'],
                                    capture_output=True,text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('诉讼请求.双倍工资.勾选', result.stderr)
            self.assertEqual(output_path.read_bytes(), b'SYNTHETIC EXISTING OUTPUT')


if __name__ == '__main__':
    unittest.main()
