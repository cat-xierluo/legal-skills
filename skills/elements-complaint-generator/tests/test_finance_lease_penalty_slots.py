"""12 融资租赁第2题：共同截至日期、两个独立金额原答格真实 CLI 回归。"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from lxml import etree
from test_checkbox_run_preservation import SKILL, W, run_layout, table_shape, text

CASE = '12-lease-finance'
LABEL = '2. 违约金、滞纳金、损 害赔偿金'
OLD = '截至        年        月         日止，违约金             元，滞纳金            元，损害赔 偿金            元；自       之后的违约金、滞纳金、损害赔偿金，以             元为 基数按照                标准计算至全部款项实际付清之日'


def input_data(items):
    return {'诉讼请求': {'违约金滞纳金': items}}


def find_row(root):
    rows = [r for r in root.iter(W+'tr') if len(r.findall(W+'tc')) == 2
            and re.sub(r'\s+', '', text(r.findall(W+'tc')[0])) == re.sub(r'\s+', '', LABEL)]
    if len(rows) != 1:
        raise AssertionError('第2题原问题行未唯一保留')
    return rows[0]


def answer(root):
    return find_row(root).findall(W+'tc')[1].findall(W+'p')[0]


def raw_runs(p):
    return [tuple(t.text or '' for t in r.iter(W+'t')) for r in p.iter(W+'r')]


def raw_styles(p):
    return [None if r.find(W+'rPr') is None else etree.tostring(r.find(W+'rPr'))
            for r in p.iter(W+'r')]


class FinanceLeasePenaltySlots(unittest.TestCase):
    def test_same_day_preserves_original_label_runs_and_independent_amounts(self):
        with tempfile.TemporaryDirectory(prefix='ecg-finance-lease-shared-') as tmp:
            directory = Path(tmp)
            base = run_layout(CASE, {}, directory, 'base')
            root = run_layout(CASE, input_data({
                '违约金': {'截至日期': '2024-02-29', '金额': '100元'},
                '滞纳金': {'截至日期': '2024年 2月 29日', '金额': 0},
            }), directory, 'same')
            self.assertEqual(text(answer(base)), OLD)
            expected = OLD.replace('截至        年        月         日', '截至2024年2月29日').replace('违约金             元', '违约金 100 元', 1).replace('滞纳金            元', '滞纳金 0 元', 1)
            self.assertEqual(text(answer(root)), expected)
            self.assertEqual(raw_runs(answer(root)), [
                ('截至2024年2月29日止，违约金 100 ',),
                ('元，滞纳金 0 元，损害赔',), raw_runs(answer(base))[2]])
            self.assertEqual(raw_styles(answer(root)), raw_styles(answer(base)))
            self.assertEqual(table_shape(root), table_shape(base))
            self.assertEqual(etree.tostring(find_row(root).findall(W+'tc')[0]), etree.tostring(find_row(base).findall(W+'tc')[0]))
            for a,b in zip(list(root.iter(W+'tr')), list(base.iter(W+'tr'))):
                if a is not find_row(root):
                    self.assertEqual(etree.tostring(a), etree.tostring(b))
            self.assertEqual(etree.tostring(find_row(root).findall(W+'tc')[1].findall(W+'p')[1]), etree.tostring(find_row(base).findall(W+'tc')[1].findall(W+'p')[1]))

    def test_partial_values_preserve_unknown_amounts_and_unknown_dates(self):
        with tempfile.TemporaryDirectory(prefix='ecg-finance-lease-partial-') as tmp:
            directory = Path(tmp)
            base = run_layout(CASE, {}, directory, 'base')
            vectors = [
                ({'违约金': {'截至日期': '2026-01-02'}, '滞纳金': {'截至日期': None}}, OLD.replace('截至        年        月         日','截至2026年1月2日')),
                ({'滞纳金': {'截至日期': '2026-01-02', '金额': '暂计 200'}}, OLD.replace('截至        年        月         日','截至2026年1月2日').replace('滞纳金            元','滞纳金 暂计 200 元',1)),
                ({'违约金': {'金额':0}, '滞纳金':{'金额':100.5}}, OLD.replace('违约金             元','违约金 0 元',1).replace('滞纳金            元','滞纳金 100.5 元',1)),
                ({'违约金': {'截至日期':'2026-01-02'}, '滞纳金':{'截至日期':'2026年1月2日'}}, OLD.replace('截至        年        月         日','截至2026年1月2日')),
                ({'违约金': {'截至日期':None,'金额':''}, '滞纳金':{}}, OLD),
            ]
            for i,(items,expected) in enumerate(vectors):
                with self.subTest(i=i):
                    root = run_layout(CASE,input_data(items),directory,str(i))
                    self.assertEqual(text(answer(root)),expected)
                    self.assertEqual(raw_styles(answer(root)),raw_styles(answer(base)))
                    self.assertEqual(raw_runs(answer(root))[2],raw_runs(answer(base))[2])

    def test_conflicting_or_incomplete_shared_dates_and_invalid_inputs_refuse_existing_output(self):
        with tempfile.TemporaryDirectory(prefix='ecg-finance-lease-invalid-') as tmp:
            directory=Path(tmp)
            vectors=[
                {'违约金':{'截至日期':'2026-01-02','金额':100},'滞纳金':{'截至日期':'2026-02-03','金额':200}},
                {'违约金':{'截至日期':'2026-01-02','金额':100},'滞纳金':{'金额':0}},
                {'违约金':{'金额':0},'滞纳金':{'截至日期':'2026-01-02','金额':200}},
                {'违约金':{'截至日期':'2026-02-30'}},
                {'滞纳金':{'截至日期':0}},
                {'违约金':{'金额':False}},
                {'滞纳金':{'金额':float('nan')}},
                {'违约金':{'金额':float('inf')}},
                {'滞纳金':{'金额':float('-inf')}},
            ]
            for i,items in enumerate(vectors):
                with self.subTest(i=i):
                    self.assert_refused(directory,i,items)

    def assert_refused(self,directory,index,items,templates=None):
        inp=directory/f'{index}.json';dst=directory/f'{index}.docx'
        inp.write_text(json.dumps(input_data(items),ensure_ascii=False),encoding='utf-8')
        dst.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
        cmd=[sys.executable,str(SKILL/'scripts/fill_template.py'),'--case-type',CASE,
             '--elements',str(inp),'--output',str(dst),'--layout-check','docx']
        if templates is not None:cmd.extend(['--templates-dir',str(templates)])
        result=subprocess.run(cmd,capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(dst.read_bytes(),b'SYNTHETIC EXISTING OUTPUT')

    def test_changed_answer_anchor_refuses_existing_output(self):
        source=next((SKILL/'templates').glob('12*-民事起诉状'))
        with tempfile.TemporaryDirectory(prefix='ecg-finance-lease-drift-') as tmp:
            directory=Path(tmp); templates=directory/'templates';copied=templates/source.name
            shutil.copytree(source,copied)
            xml=copied/'word/document.xml';root=etree.parse(str(xml))
            p=answer(root)
            for node in p.iter(W+'t'):
                if '滞纳金            元' in (node.text or ''):
                    node.text=node.text.replace('滞纳金            元','滞纳金另列',1)
                    break
            else:self.fail('未找到原占位')
            root.write(str(xml),encoding='UTF-8',xml_declaration=True)
            self.assert_refused(directory,'drift',{'违约金':{'金额':100}},templates)


if __name__=='__main__':
    unittest.main()
