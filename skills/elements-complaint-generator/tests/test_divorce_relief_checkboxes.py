"""05 离婚：原第7题三项救济总框/分项与金额的真实 CLI 回归。"""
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

LABEL='7. 离婚损害赔偿／离婚经济补偿／离婚经济帮助'
NAMES=('离婚损害赔偿','离婚经济补偿','离婚经济帮助')


def normalize(value):
    return re.sub(r'\s+', '',value)


def find_row(root,label=LABEL):
    rows=[r for r in root.iter(W+'tr') if len(r.findall(W+'tc'))==2
          and normalize(text(r.findall(W+'tc')[0]))==normalize(label)]
    if len(rows)!=1:
        raise AssertionError(f'原问题行未唯一保留：{label}')
    return rows[0]


def answer(root):
    return find_row(root).findall(W+'tc')[1].findall(W+'p')


def raw_styles(paragraph):
    return [None if r.find(W+'rPr') is None else etree.tostring(r.find(W+'rPr'))
            for r in paragraph.iter(W+'r')]


class DivorceReliefCheckboxes(unittest.TestCase):
    def test_explicit_independent_claims_zero_legacy_and_aggregate_none(self):
        with tempfile.TemporaryDirectory(prefix='ecg-divorce-relief-') as tmp:
            directory=Path(tmp)
            base=run_layout('05-divorce',{},directory,'base')
            vectors=(
                ((True,True,True),('100','200','300')),
                ((True,False,None),(0,'200','300')),
                ((False,'未知',1),('100','200','300')),
                ((False,False,False),(None,None,None)),
                ((False,False,None),(None,None,None)),
                ((True,0,False),(None,'200','300')),
                ((NAMES[0],NAMES[1],NAMES[2]),('100',100.5,'暂计 300')),
            )
            for i,(states,amounts) in enumerate(vectors):
                with self.subTest(states=states,amounts=amounts):
                    request={name:{'勾选':state,'金额':amount} for name,state,amount in zip(NAMES,states,amounts)}
                    root=run_layout('05-divorce',{'诉讼请求':request},directory,str(i))
                    before,after=answer(base),answer(root)
                    self.assertEqual(len(after),4)
                    expected=[text(p) for p in before]
                    if all(v is False for v in states):expected[0]='无此问题☑'
                    for j,(name,state,amount) in enumerate(zip(NAMES,states,amounts),1):
                        if state is True or (isinstance(state,str) and state==name):
                            expected[j]=expected[j].replace(name+'□',name+'☑')
                            if amount is not None:
                                expected[j]+=str(amount)
                    self.assertEqual([text(p) for p in after],expected)
                    self.assertEqual([raw_styles(p) for p in before],[raw_styles(p) for p in after])
                    self.assertEqual(table_shape(root),table_shape(base))
                    for b,a in zip(base.iter(W+'tr'),root.iter(W+'tr')):
                        cells=b.findall(W+'tc')
                        if len(cells)==2 and normalize(text(cells[0]))==normalize(LABEL):
                            self.assertEqual(etree.tostring(cells[0]),etree.tostring(a.findall(W+'tc')[0]))
                        else:
                            self.assertEqual(etree.tostring(b),etree.tostring(a))

    def test_missing_boolean_with_amount_keeps_blank_and_other_amount_labels_are_not_touched(self):
        with tempfile.TemporaryDirectory(prefix='ecg-divorce-relief-isolation-') as tmp:
            directory=Path(tmp)
            related={'诉讼请求':{'子女抚养费':{'金额及明细':'合成说明金额：待核'}}}
            base=run_layout('05-divorce',related,directory,'base')
            request={'子女抚养费':{'金额及明细':'合成说明金额：待核'},
                     NAMES[0]:{'金额':'100'},
                     NAMES[1]:{'勾选':True,'金额':'200'}}
            root=run_layout('05-divorce',{'诉讼请求':request},directory,'mixed')
            self.assertEqual([text(p) for p in answer(root)],[
                '无此问题□','离婚损害赔偿□ 金额：','离婚经济补偿☑ 金额：200','离婚经济帮助□ 金额：',
            ])
            self.assertEqual(etree.tostring(find_row(root,'5. 子女抚养费')),
                             etree.tostring(find_row(base,'5. 子女抚养费')))

    def test_invalid_amount_for_selected_remedy_refuses_existing_target_overwrite(self):
        with tempfile.TemporaryDirectory(prefix='ecg-divorce-relief-invalid-') as tmp:
            directory=Path(tmp)
            for i,amount in enumerate((True,float('nan'),float('inf'),float('-inf'))):
                with self.subTest(amount=amount):
                    inp=directory/f'{i}.json';dst=directory/f'{i}.docx'
                    inp.write_text(json.dumps({'诉讼请求':{NAMES[0]:{'勾选':True,'金额':amount}}},
                                              ensure_ascii=False),encoding='utf-8')
                    dst.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
                    r=subprocess.run([sys.executable,str(SKILL/'scripts/fill_template.py'),
                                      '--case-type','05-divorce','--elements',str(inp),'--output',str(dst),
                                      '--layout-check','docx'],capture_output=True,text=True)
                    self.assertNotEqual(r.returncode,0)
                    self.assertIn('05 救济金额',r.stderr)
                    self.assertEqual(dst.read_bytes(),b'SYNTHETIC EXISTING OUTPUT')

    def test_changed_question_or_answer_refuses_existing_target_overwrite(self):
        with tempfile.TemporaryDirectory(prefix='ecg-divorce-relief-drift-') as tmp:
            directory=Path(tmp)
            source=next((SKILL/'templates').glob('05*-民事起诉状'))
            for mode in ('question','answer'):
                with self.subTest(mode=mode):
                    templates=directory/mode;work=templates/source.name;shutil.copytree(source,work)
                    path=work/'word/document.xml';dom=etree.parse(str(path));row=find_row(dom)
                    p=row.findall(W+'tc')[0].findall(W+'p')[-1] if mode=='question' else answer(dom)[1]
                    node=list(p.iter(W+'t'))[-1];node.text=(node.text or '')+'待核'
                    dom.write(str(path),encoding='UTF-8',xml_declaration=True)
                    inp=directory/f'{mode}.json';dst=directory/f'{mode}.docx'
                    inp.write_text(json.dumps({'诉讼请求':{NAMES[0]:{'勾选':True,'金额':'100'}}},
                                              ensure_ascii=False),encoding='utf-8')
                    dst.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
                    r=subprocess.run([sys.executable,str(SKILL/'scripts/fill_template.py'),
                                      '--case-type','05-divorce','--elements',str(inp),'--output',str(dst),
                                      '--templates-dir',str(templates),'--layout-check','docx'],capture_output=True,text=True)
                    self.assertNotEqual(r.returncode,0)
                    self.assertIn('05 救济问题行应唯一' if mode=='question' else '05 救济回答结构不匹配',r.stderr)
                    self.assertEqual(dst.read_bytes(),b'SYNTHETIC EXISTING OUTPUT')


if __name__=='__main__':
    unittest.main()
