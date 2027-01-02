"""14 物业服务：两金额/日期原占位与清偿日、诉讼费独立勾选，真实 CLI 回归。"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from lxml import etree
from test_checkbox_run_preservation import SKILL,W,run_layout,runs,table_shape,text

FEE='1. 物业费'
PENALTY='2. 违约金'
COURT_FEE='3. 是否主张诉讼费用'


def normalize(value):
    return re.sub(r'\s+', '',value)


def find_row(root,label):
    matches=[r for r in root.iter(W+'tr') if len(r.findall(W+'tc'))==2
             and normalize(text(r.findall(W+'tc')[0]))==normalize(label)]
    if len(matches)!=1:
        raise AssertionError(f'原问题行未唯一保留：{label}')
    return matches[0]


def answer(root,label):
    return find_row(root,label).findall(W+'tc')[1].findall(W+'p')


def raw_runs(paragraph):
    return [tuple(t.text or '' for t in r.iter(W+'t')) for r in paragraph.iter(W+'r')]


def raw_styles(paragraph):
    return [None if r.find(W+'rPr') is None else etree.tostring(r.find(W+'rPr'))
            for r in paragraph.iter(W+'r')]


class PropertyClaimSlots(unittest.TestCase):
    def test_complete_values_preserve_original_date_label_runs_and_independent_boxes(self):
        with tempfile.TemporaryDirectory(prefix='ecg-property-full-') as tmp:
            directory=Path(tmp)
            base=run_layout('14-property',{},directory,'base')
            for i,(clear,fee) in enumerate(((False,True),(True,False),(0,'未知'),('未知',1))):
                with self.subTest(clear=clear,fee=fee):
                    request={'尚欠物业费':{'截至日期':'2026-01-02','金额':'100'},
                             '违约金':{'截至日期':'2024年 2月 29日','金额':0},
                             '请求至实际清偿之日':clear,'是否主张诉讼费用':fee}
                    root=run_layout('14-property',{'诉讼请求':request},directory,str(i))
                    self.assertEqual(table_shape(root),table_shape(base))
                    fee_amount=answer(root,FEE)[0];penalty=answer(root,PENALTY)[0]
                    self.assertEqual(text(fee_amount),'截至2026年1月2日止，尚欠物业费 100 元')
                    self.assertEqual(text(penalty),'截至2024年2月29日止，欠逾期物业费的违约金 0 元')
                    self.assertEqual(raw_styles(fee_amount),raw_styles(answer(base,FEE)[0]))
                    self.assertEqual(raw_styles(penalty),raw_styles(answer(base,PENALTY)[0]))
                    # “年 / 月 / 日止，尚欠物业费 / 元”依然在各自的原 run。
                    self.assertEqual(raw_runs(fee_amount),[('截至2026年',),('1',),('月',),('2',),('日止，尚欠物业费 100 ',),('元',)])
                    self.assertEqual(raw_runs(penalty),[('截至2024年',),('2',),('月29日止，欠逾期物业费的违约金 0 元',)])
                    for label,idx,state in ((PENALTY,1,clear),(COURT_FEE,0,fee)):
                        before,after=answer(base,label)[idx],answer(root,label)[idx]
                        expected=text(before)
                        if state is True:expected=expected.replace('是□','是☑',1)
                        elif state is False:expected=expected.replace('否□','否☑',1)
                        self.assertEqual(text(after),expected)
                        self.assertEqual([(s.replace('☑','□'),a) for s,a in runs(after)],runs(before))
                    for b,a in zip(base.iter(W+'tr'),root.iter(W+'tr')):
                        c=b.findall(W+'tc')
                        if len(c)==2 and normalize(text(c[0])) in {normalize(FEE),normalize(PENALTY),normalize(COURT_FEE)}:
                            self.assertEqual(etree.tostring(c[0]),etree.tostring(a.findall(W+'tc')[0]))
                        else:
                            self.assertEqual(etree.tostring(b),etree.tostring(a))

    def test_partial_values_leave_unprovided_date_and_amount_original_blanks(self):
        with tempfile.TemporaryDirectory(prefix='ecg-property-partial-') as tmp:
            directory=Path(tmp)
            base=run_layout('14-property',{},directory,'base')
            request={'尚欠物业费':{'截至日期':'2026-01-02'},'违约金':{'金额':'200元'}}
            root=run_layout('14-property',{'诉讼请求':request},directory,'partial')
            fee_amount,penalty=answer(root,FEE)[0],answer(root,PENALTY)[0]
            self.assertEqual(text(fee_amount),'截至2026年1月2日止，尚欠物业费                 元')
            self.assertEqual(text(penalty),'截至        年        月         日止，欠逾期物业费的违约金 200 元')
            # 未填写金额的两个原 run 保持字面空白；第二题未填写日期的原 run 也保持。
            self.assertEqual(raw_runs(fee_amount)[-2:],raw_runs(answer(base,FEE)[0])[-2:])
            self.assertEqual(raw_runs(penalty)[:2],raw_runs(answer(base,PENALTY)[0])[:2])
            self.assertEqual(runs(answer(root,PENALTY)[1]),runs(answer(base,PENALTY)[1]))
            self.assertEqual(runs(answer(root,COURT_FEE)[0]),runs(answer(base,COURT_FEE)[0]))
            # 有限小数与已有金额文本仍按原合同填入，不扩大数值校验至文本语法。
            numeric=run_layout('14-property',{'诉讼请求':{'尚欠物业费':{'金额':100.5},
                                                          '违约金':{'金额':'暂计 200'}}},
                               directory,'finite-and-text')
            self.assertEqual(text(answer(numeric,FEE)[0]),'截至        年        月         日止，尚欠物业费 100.5 元')
            self.assertEqual(text(answer(numeric,PENALTY)[0]),'截至        年        月         日止，欠逾期物业费的违约金 暂计 200 元')

    def test_invalid_explicit_date_or_amount_refuses_existing_target_overwrite(self):
        with tempfile.TemporaryDirectory(prefix='ecg-property-invalid-') as tmp:
            directory=Path(tmp)
            for i,request in enumerate(({'尚欠物业费':{'截至日期':'2026-02-30'}},
                                        {'违约金':{'截至日期':0}},
                                        {'尚欠物业费':{'金额':False}},
                                        {'尚欠物业费':{'金额':float('nan')}},
                                        {'违约金':{'金额':float('inf')}},
                                        {'违约金':{'金额':float('-inf')}})):
                with self.subTest(request=request):
                    inp=directory/f'{i}.json';dst=directory/f'{i}.docx'
                    inp.write_text(json.dumps({'诉讼请求':request},ensure_ascii=False),encoding='utf-8')
                    dst.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
                    r=subprocess.run([sys.executable,str(SKILL/'scripts/fill_template.py'),
                                      '--case-type','14-property','--elements',str(inp),'--output',str(dst),
                                      '--layout-check','docx'],capture_output=True,text=True)
                    self.assertNotEqual(r.returncode,0)
                    self.assertEqual(dst.read_bytes(),b'SYNTHETIC EXISTING OUTPUT')

    def test_changed_original_question_or_checkbox_refuses_existing_target_overwrite(self):
        with tempfile.TemporaryDirectory(prefix='ecg-property-drift-') as tmp:
            directory=Path(tmp)
            source=next((SKILL/'templates').glob('14*-民事起诉状'))
            for mode,label,request in (('question',FEE,{'尚欠物业费':{'金额':'100'}}),
                                        ('answer',COURT_FEE,{'是否主张诉讼费用':False})):
                with self.subTest(mode=mode):
                    templates=directory/mode;work=templates/source.name;shutil.copytree(source,work)
                    path=work/'word/document.xml';dom=etree.parse(str(path));row=find_row(dom,label)
                    p=row.findall(W+'tc')[0 if mode=='question' else 1].findall(W+'p')[-1]
                    t=list(p.iter(W+'t'))[-1];t.text=(t.text or '')+'待核'
                    dom.write(str(path),encoding='UTF-8',xml_declaration=True)
                    inp=directory/f'{mode}.json';dst=directory/f'{mode}.docx'
                    inp.write_text(json.dumps({'诉讼请求':request},ensure_ascii=False),encoding='utf-8')
                    dst.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
                    r=subprocess.run([sys.executable,str(SKILL/'scripts/fill_template.py'),
                                      '--case-type','14-property','--elements',str(inp),'--output',str(dst),
                                      '--templates-dir',str(templates),'--layout-check','docx'],capture_output=True,text=True)
                    self.assertNotEqual(r.returncode,0)
                    self.assertIn('14 问题行应唯一' if mode=='question' else '14 回答占位结构不匹配',r.stderr)
                    self.assertEqual(dst.read_bytes(),b'SYNTHETIC EXISTING OUTPUT')


if __name__=='__main__':
    unittest.main()
