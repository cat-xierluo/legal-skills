"""17/18/20 保险诉请总额：真实 CLI 仅写原第1问题的回答占位。"""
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

CASES = {'17-property-loss':'理赔款','18-liability':'理赔款','20-personal':'保险金'}
CAVEAT = '元（人民币，下同；如外币需特别注明）'


def normalize(value):
    return re.sub(r'\s+', '', value)


def find_row(root, label):
    matches=[r for r in root.iter(W+'tr') if len(r.findall(W+'tc'))==2
             and normalize(text(r.findall(W+'tc')[0]))==normalize(label)]
    if len(matches)!=1:
        raise AssertionError(f'原问题行未唯一保留：{label}')
    return matches[0]


def answer_paragraph(root, name):
    cells=find_row(root,f'1. {name}').findall(W+'tc')
    options=[p for p in cells[1].findall(W+'p') if text(p).startswith(f'支付{name}') and text(p).endswith(CAVEAT)]
    if len(options)!=1:
        raise AssertionError(f'原回答占位未唯一保留：{name}')
    return options[0]


def raw_styles(paragraph):
    return [None if r.find(W+'rPr') is None else etree.tostring(r.find(W+'rPr'))
            for r in paragraph.iter(W+'r')]


class InsuranceClaimAnswerCells(unittest.TestCase):
    def test_total_only_changes_original_amount_blank_in_three_templates(self):
        with tempfile.TemporaryDirectory(prefix='ecg-insurance-total-') as tmp:
            directory=Path(tmp)
            for case,name in CASES.items():
                base=run_layout(case,{},directory,case+'-base')
                for i,(value,expected_amount) in enumerate((('100','100'),(0,'0'),('200元','200'))):
                    with self.subTest(case=case,value=value):
                        root=run_layout(case,{'诉讼请求':{'保险金':value}},directory,f'{case}-{i}')
                        self.assertEqual(table_shape(root),table_shape(base))
                        before=answer_paragraph(base,name);after=answer_paragraph(root,name)
                        self.assertEqual(text(after),f'支付{name} {expected_amount} {CAVEAT}')
                        self.assertEqual(raw_styles(after),raw_styles(before))
                        target_label=f'1. {name}'
                        b_target=find_row(base,target_label)
                        a_target=find_row(root,target_label)
                        self.assertEqual(etree.tostring(b_target.findall(W+'tc')[0]),
                                         etree.tostring(a_target.findall(W+'tc')[0]))
                        # 原第1题其余段落、细明列表、嵌套表与其他题（含保险金额等事实）均完全相同。
                        b_paras=list(b_target.findall(W+'tc')[1].iter(W+'p'))
                        a_paras=list(a_target.findall(W+'tc')[1].iter(W+'p'))
                        self.assertEqual(len(b_paras),len(a_paras))
                        for b,a in zip(b_paras,a_paras):
                            if b is not before:
                                self.assertEqual(etree.tostring(b),etree.tostring(a))
                        b_rows=list(base.iter(W+'tr'));a_rows=list(root.iter(W+'tr'))
                        self.assertEqual(len(b_rows),len(a_rows))
                        for b,a in zip(b_rows,a_rows):
                            if b is not b_target:
                                self.assertEqual(etree.tostring(b),etree.tostring(a))

    def test_changed_question_or_answer_refuses_old_target_overwrite(self):
        with tempfile.TemporaryDirectory(prefix='ecg-insurance-anchor-') as tmp:
            directory=Path(tmp)
            for case,name in CASES.items():
                source=next((SKILL/'templates').glob(case[:2]+'*-民事起诉状'))
                for mode in ('question','answer'):
                    with self.subTest(case=case,mode=mode):
                        templates=directory/f'{case}-{mode}'
                        work=templates/source.name
                        shutil.copytree(source,work)
                        doc=work/'word/document.xml';dom=etree.parse(str(doc))
                        row=find_row(dom,f'1. {name}')
                        if mode=='question':
                            p=row.findall(W+'tc')[0].findall(W+'p')[-1]
                        else:
                            p=answer_paragraph(dom,name)
                        node=list(p.iter(W+'t'))[-1]
                        node.text=(node.text or '')+'待核'
                        dom.write(str(doc),encoding='UTF-8',xml_declaration=True)
                        inp=directory/f'{case}-{mode}.json';dst=directory/f'{case}-{mode}.docx'
                        inp.write_text(json.dumps({'诉讼请求':{'保险金':'100'}},ensure_ascii=False),encoding='utf-8')
                        dst.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
                        result=subprocess.run([sys.executable,str(SKILL/'scripts/fill_template.py'),
                                               '--case-type',case,'--elements',str(inp),'--output',str(dst),
                                               '--templates-dir',str(templates),'--layout-check','docx'],
                                              capture_output=True,text=True)
                        self.assertNotEqual(result.returncode,0)
                        self.assertIn('保险诉请问题行应唯一' if mode=='question' else '保险诉请金额占位结构不匹配',result.stderr)
                        self.assertEqual(dst.read_bytes(),b'SYNTHETIC EXISTING OUTPUT')


if __name__=='__main__':
    unittest.main()
