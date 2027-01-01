"""06 买卖合同：原第4/5问题行独立的多选及单选框真实 CLI 回归。"""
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

DEFECT = '4. 是否对标的物的瑕疵承担责任'
REMEDY = '5. 要求继续履行或者解除合同'
DEFECT_OPTIONS = ('修理','重作','更换','退货','减少价款或者报酬')
REMEDY_OPTIONS = ('继续履行','判令解除合同','确认买卖合同已于')


def normalized(value):
    return re.sub(r'\s+', '', value)


def find_row(root, label):
    matches = [row for row in root.iter(W+'tr') if len(row.findall(W+'tc')) == 2
               and normalized(text(row.findall(W+'tc')[0])) == normalized(label)]
    if len(matches) != 1:
        raise AssertionError(f'原问题行未唯一保留：{label}')
    return matches[0]


def answer(root, label):
    return list(find_row(root,label).findall(W+'tc')[1].findall(W+'p'))


def unchanged_runs(p, q):
    return [(s.replace('☑','□'), attrs) for s,attrs in runs(p)] == runs(q)


class SaleRemedyCheckboxes(unittest.TestCase):
    def test_three_documented_remedies_and_independent_defect_choices(self):
        with tempfile.TemporaryDirectory(prefix='ecg-06-remedies-') as tmp:
            directory=Path(tmp)
            base=run_layout('06-sale',{},directory,'base')
            for i, option in enumerate(REMEDY_OPTIONS):
                with self.subTest(option=option):
                    root=run_layout('06-sale',{'诉讼请求':{'履行或解除':option}},directory,str(i))
                    before,after=answer(base,REMEDY),answer(root,REMEDY)
                    self.assertEqual(len(after),3)
                    expected=[text(p) for p in before]
                    if i==2:
                        expected[i]=expected[i].replace('日解除□','日解除☑')
                    else:
                        expected[i]=expected[i].replace(option+'□',option+'☑')
                    self.assertEqual([text(p) for p in after],expected)
                    self.assertTrue(all(unchanged_runs(p,q) for p,q in zip(after,before)))
                    self.assertEqual([runs(p) for p in answer(root,DEFECT)],[runs(p) for p in answer(base,DEFECT)])
                    self.assertEqual(table_shape(root),table_shape(base))

    def test_valid_defect_subchoices_select_parent_and_keep_other_rows_original(self):
        with tempfile.TemporaryDirectory(prefix='ecg-06-defect-') as tmp:
            directory=Path(tmp)
            base=run_layout('06-sale',{},directory,'base')
            vectors=(['退货','更换'],list(DEFECT_OPTIONS),['修理','修理'],[])
            for i, choices in enumerate(vectors):
                with self.subTest(choices=choices):
                    data={'瑕疵责任方式':choices}
                    if i==0:
                        data['履行或解除']='确认买卖合同已于'
                    root=run_layout('06-sale',{'诉讼请求':data},directory,str(i))
                    before,after=answer(base,DEFECT),answer(root,DEFECT)
                    expected=[text(p) for p in before]
                    if choices:
                        expected[0]=expected[0].replace('是□','是☑',1)
                        for choice in set(choices):
                            expected[0]=expected[0].replace(choice+'□',choice+'☑')
                    self.assertEqual([text(p) for p in after],expected)
                    self.assertTrue(all(unchanged_runs(p,q) for p,q in zip(after,before)))
                    self.assertEqual(table_shape(root),table_shape(base))
                    for b,a in zip(base.iter(W+'tr'),root.iter(W+'tr')):
                        bc=b.findall(W+'tc')
                        if len(bc)!=2 or normalized(text(bc[0])) not in (normalized(DEFECT),normalized(REMEDY)):
                            self.assertEqual(text(a),text(b))
                    if i==0:
                        self.assertTrue(text(answer(root,REMEDY)[2]).endswith('日解除☑'))
                    else:
                        self.assertEqual([runs(p) for p in answer(root,REMEDY)],[runs(p) for p in answer(base,REMEDY)])

    def test_unrecognized_explicit_options_do_not_publish_a_blank_or_partial_claim(self):
        with tempfile.TemporaryDirectory(prefix='ecg-06-invalid-') as tmp:
            directory=Path(tmp)
            for i, request in enumerate(({'履行或解除':'其他未知'},
                                         {'瑕疵责任方式':['退货','其他未知']})):
                with self.subTest(request=request):
                    inp=directory/f'{i}.json';dst=directory/f'{i}.docx'
                    inp.write_text(json.dumps({'诉讼请求':request},ensure_ascii=False),encoding='utf-8')
                    dst.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
                    result=subprocess.run([sys.executable,str(SKILL/'scripts/fill_template.py'),
                                           '--case-type','06-sale','--elements',str(inp),'--output',str(dst),
                                           '--layout-check','docx'],capture_output=True,text=True)
                    self.assertNotEqual(result.returncode,0)
                    self.assertIn('06 不支持',result.stderr)
                    self.assertEqual(dst.read_bytes(),b'SYNTHETIC EXISTING OUTPUT')

    def test_changed_original_question_or_answer_refuses_existing_target_overwrite(self):
        with tempfile.TemporaryDirectory(prefix='ecg-06-drift-') as tmp:
            directory=Path(tmp)
            source=next((SKILL/'templates').glob('06*-民事起诉状'))
            for mode,label,request in (
                ('question',DEFECT,{'瑕疵责任方式':['修理']}),
                ('answer',REMEDY,{'履行或解除':'确认买卖合同已于'}),
            ):
                with self.subTest(mode=mode):
                    templates=directory/mode
                    work=templates/source.name
                    shutil.copytree(source,work)
                    doc=work/'word/document.xml';dom=etree.parse(str(doc))
                    cells=find_row(dom,label).findall(W+'tc')
                    p=cells[0].findall(W+'p')[-1] if mode=='question' else cells[1].findall(W+'p')[-1]
                    node=list(p.iter(W+'t'))[-1]
                    node.text=(node.text or '')+'待核'
                    dom.write(str(doc),encoding='UTF-8',xml_declaration=True)
                    inp=directory/f'{mode}.json';dst=directory/f'{mode}.docx'
                    inp.write_text(json.dumps({'诉讼请求':request},ensure_ascii=False),encoding='utf-8')
                    dst.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
                    result=subprocess.run([sys.executable,str(SKILL/'scripts/fill_template.py'),
                                           '--case-type','06-sale','--elements',str(inp),'--output',str(dst),
                                           '--templates-dir',str(templates),'--layout-check','docx'],
                                          capture_output=True,text=True)
                    self.assertNotEqual(result.returncode,0)
                    self.assertIn('06 问题行应唯一' if mode=='question' else '06 回答选项结构不匹配',result.stderr)
                    self.assertEqual(dst.read_bytes(),b'SYNTHETIC EXISTING OUTPUT')


if __name__=='__main__':
    unittest.main()
