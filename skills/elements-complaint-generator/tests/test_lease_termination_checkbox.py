"""11 房屋租赁：原第4题解除合同的明确选项与日期独立，真实 CLI 回归。"""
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

TERMINATION='4. 请求解除合同'
INTEREST='2. 迟延支付租金的利息（违约金）'


def normalize(value):
    return re.sub(r'\s+', '', value)


def find_row(root,label):
    matches=[r for r in root.iter(W+'tr') if len(r.findall(W+'tc'))>=2
             and normalize(text(r.findall(W+'tc')[0]))==normalize(label)]
    if len(matches)!=1:
        raise AssertionError(f'原问题行未唯一保留：{label}')
    return matches[0]


def answer(root,label):
    return find_row(root,label).findall(W+'tc')[1].findall(W+'p')


def raw_styles(paragraph):
    return [None if r.find(W+'rPr') is None else etree.tostring(r.find(W+'rPr'))
            for r in paragraph.iter(W+'r')]


class LeaseTerminationCheckbox(unittest.TestCase):
    def test_explicit_true_false_unknown_date_only_and_zero_independent(self):
        with tempfile.TemporaryDirectory(prefix='ecg-lease-termination-') as tmp:
            directory=Path(tmp)
            base=run_layout('11-lease',{},directory,'base')
            vectors=(
                ({'勾选':True,'确认合同于':'2026-01-02'},True,'2026年1月2日'),
                ({'勾选':True,'确认合同于':'2024年 2月 29日'},True,'2024年2月29日'),
                ({'勾选':True},True,None),
                ({'勾选':False,'确认合同于':'2026-01-02'},False,None),
                ({'勾选':False},False,None),
                ({'勾选':'未知','确认合同于':'2026-01-02'},None,None),
                ({'确认合同于':'2026-01-02'},None,None),
                ({'勾选':0,'确认合同于':'2026-01-02'},None,None),
                ({'勾选':1,'确认合同于':'2026-01-02'},None,None),
            )
            for i,(value,state,filled_date) in enumerate(vectors):
                with self.subTest(value=value):
                    root=run_layout('11-lease',{'诉讼请求':{'解除合同':value}},directory,str(i))
                    before,after=answer(base,TERMINATION),answer(root,TERMINATION)
                    self.assertEqual(table_shape(root),table_shape(base))
                    expected=[text(p) for p in before]
                    if state is True:
                        expected[0]=expected[0].replace('是□','是☑',1)
                        if filled_date:
                            expected[0]=re.sub(r'确认合同于\s+年\s+月\s+日',
                                               f'确认合同于 {filled_date}',expected[0],count=1)
                    elif state is False:
                        expected[1]=expected[1].replace('否□','否☑',1)
                    self.assertEqual([text(p) for p in after],expected)
                    self.assertEqual([raw_styles(p) for p in after],[raw_styles(p) for p in before])
                    for b,a in zip(base.iter(W+'tr'),root.iter(W+'tr')):
                        cells=b.findall(W+'tc')
                        if len(cells)==2 and normalize(text(cells[0]))==normalize(TERMINATION):
                            self.assertEqual(etree.tostring(cells[0]),etree.tostring(a.findall(W+'tc')[0]))
                        else:
                            self.assertEqual(etree.tostring(a),etree.tostring(b))

    def test_explicit_interest_choice_and_negative_termination_do_not_conflict(self):
        with tempfile.TemporaryDirectory(prefix='ecg-lease-interest-independent-') as tmp:
            directory=Path(tmp)
            base=run_layout('11-lease',{'诉讼请求':{'请求至实际清偿之日':True}},directory,'base')
            root=run_layout('11-lease',{'诉讼请求':{'请求至实际清偿之日':True,'解除合同':{'勾选':False}}},
                            directory,'combined')
            self.assertEqual(etree.tostring(find_row(root,INTEREST)),etree.tostring(find_row(base,INTEREST)))
            self.assertEqual(text(answer(root,TERMINATION)[1]),'否☑')
            self.assertIn('是☑    否□',text(find_row(root,INTEREST)))

    def test_explicit_yes_invalid_date_refuses_and_preserves_old_target(self):
        with tempfile.TemporaryDirectory(prefix='ecg-lease-invalid-date-') as tmp:
            directory=Path(tmp)
            for i,value in enumerate(('2026-02-30',0,'日期待核')):
                with self.subTest(value=value):
                    inp=directory/f'{i}.json';dst=directory/f'{i}.docx'
                    inp.write_text(json.dumps({'诉讼请求':{'解除合同':{'勾选':True,'确认合同于':value}}},
                                              ensure_ascii=False),encoding='utf-8')
                    dst.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
                    result=subprocess.run([sys.executable,str(SKILL/'scripts/fill_template.py'),
                                           '--case-type','11-lease','--elements',str(inp),'--output',str(dst),
                                           '--layout-check','docx'],capture_output=True,text=True)
                    self.assertNotEqual(result.returncode,0)
                    self.assertIn('日期',result.stderr)
                    self.assertEqual(dst.read_bytes(),b'SYNTHETIC EXISTING OUTPUT')

    def test_changed_question_or_answer_refuses_and_preserves_old_target(self):
        with tempfile.TemporaryDirectory(prefix='ecg-lease-drift-') as tmp:
            directory=Path(tmp)
            source=next((SKILL/'templates').glob('11*-民事起诉状'))
            for mode,state in (('question',False),('answer',True)):
                with self.subTest(mode=mode):
                    templates=directory/mode;work=templates/source.name;shutil.copytree(source,work)
                    doc=work/'word/document.xml';dom=etree.parse(str(doc));row=find_row(dom,TERMINATION)
                    p=row.findall(W+'tc')[0].findall(W+'p')[-1] if mode=='question' else answer(dom,TERMINATION)[0]
                    node=list(p.iter(W+'t'))[-1];node.text=(node.text or '')+'待核'
                    dom.write(str(doc),encoding='UTF-8',xml_declaration=True)
                    inp=directory/f'{mode}.json';dst=directory/f'{mode}.docx'
                    inp.write_text(json.dumps({'诉讼请求':{'解除合同':{'勾选':state,'确认合同于':'2026-01-02'}}},
                                              ensure_ascii=False),encoding='utf-8')
                    dst.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
                    result=subprocess.run([sys.executable,str(SKILL/'scripts/fill_template.py'),
                                           '--case-type','11-lease','--elements',str(inp),'--output',str(dst),
                                           '--templates-dir',str(templates),'--layout-check','docx'],
                                          capture_output=True,text=True)
                    self.assertNotEqual(result.returncode,0)
                    self.assertIn('11 解除合同问题行应唯一' if mode=='question' else '11 解除合同回答结构不匹配',result.stderr)
                    self.assertEqual(dst.read_bytes(),b'SYNTHETIC EXISTING OUTPUT')


if __name__=='__main__':
    unittest.main()
