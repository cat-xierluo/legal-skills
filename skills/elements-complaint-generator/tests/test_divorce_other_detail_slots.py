"""05 第2/3题其他说明与债务内容按五个原子项定位，真实 CLI DOCX 回归。"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from lxml import etree
from test_checkbox_run_preservation import SKILL,W,run_layout,runs,table_shape,text

PROPERTY='2. 夫妻共同财产'
DEBT='3. 夫妻共同债务'


def find_row(root,label):
    rows=[r for r in root.iter(W+'tr') if len(r.findall(W+'tc'))==2
          and text(r.findall(W+'tc')[0]).strip()==label]
    if len(rows)!=1:
        raise AssertionError(f'原问题行未唯一保留：{label}')
    return rows[0]


def answer(root,label):
    return find_row(root,label).findall(W+'tc')[1].findall(W+'p')


def raw_styles(paragraph):
    return [None if r.find(W+'rPr') is None else etree.tostring(r.find(W+'rPr'))
            for r in paragraph.iter(W+'r')]


class DivorceOtherDetailSlots(unittest.TestCase):
    def test_house_other_only_does_not_fill_next_car_slot(self):
        with tempfile.TemporaryDirectory(prefix='ecg-divorce-house-other-') as tmp:
            directory=Path(tmp)
            base=run_layout('05-divorce',{},directory,'base')
            root=run_layout('05-divorce',{'诉讼请求':{'夫妻共同财产':{
                              '房屋':{'归属':'其他','其他说明':'合成房屋说明'}}}},directory,'house')
            before,after=answer(base,PROPERTY),answer(root,PROPERTY)
            expected=[text(p) for p in before];expected[1]=expected[1].replace('其他□(      )','其他☑(合成房屋说明)')
            self.assertEqual([text(p) for p in after],expected)
            self.assertEqual([raw_styles(p) for p in after],[raw_styles(p) for p in before])
            self.assertEqual(etree.tostring(find_row(root,DEBT)),etree.tostring(find_row(base,DEBT)))

    def test_five_independent_other_slots_preserve_callbacks_and_debt_content(self):
        with tempfile.TemporaryDirectory(prefix='ecg-divorce-five-other-') as tmp:
            directory=Path(tmp)
            base=run_layout('05-divorce',{},directory,'base')
            data={'夫妻共同财产':{'房屋':{'归属':'其他','其他说明':'合成房屋'},
                                    '汽车':{'归属':'其他','其他说明':'合成汽车'},
                                    '存款':{'归属':'其他','其他说明':'合成存款'}},
                  '夫妻共同债务':{'债务1':{'承担主体':'其他','内容':'合成债务一含其他□(标注)','其他说明':'合成债务一说明'},
                                    '债务2':{'承担主体':'其他','内容':'合成债务二','其他说明':'合成债务二说明'}}}
            root=run_layout('05-divorce',{'诉讼请求':data},directory,'all')
            self.assertEqual(table_shape(root),table_shape(base))
            expected=[text(p) for p in answer(base,PROPERTY)]
            for i,key in enumerate(('房屋','汽车','存款'),1):
                expected[i]=expected[i].replace('其他□(      )',f'其他☑(合成{key})')
            self.assertEqual([text(p) for p in answer(root,PROPERTY)],expected)
            expected=[text(p) for p in answer(base,DEBT)]
            for i,key in enumerate(('债务1','债务2'),1):
                value=data['夫妻共同债务'][key]
                expected[i]=expected[i].replace('              ',value['内容'],1).replace('其他□(      )',f'其他☑({value["其他说明"]})')
            self.assertEqual([text(p) for p in answer(root,DEBT)],expected)
            for label in (PROPERTY,DEBT):
                self.assertEqual([raw_styles(p) for p in answer(root,label)],[raw_styles(p) for p in answer(base,label)])
                self.assertEqual(etree.tostring(find_row(root,label).findall(W+'tc')[0]),
                                 etree.tostring(find_row(base,label).findall(W+'tc')[0]))
            for b,a in zip(base.iter(W+'tr'),root.iter(W+'tr')):
                c=b.findall(W+'tc')
                if len(c)!=2 or text(c[0]).strip() not in (PROPERTY,DEBT):
                    self.assertEqual(etree.tostring(b),etree.tostring(a))

    def test_non_other_unknown_and_missing_choices_do_not_infer_or_leak_notes(self):
        with tempfile.TemporaryDirectory(prefix='ecg-divorce-other-unknown-') as tmp:
            directory=Path(tmp)
            base=run_layout('05-divorce',{},directory,'base')
            data={'夫妻共同财产':{'房屋':{'归属':'原告','其他说明':'不应填房屋'},
                                    '汽车':{'归属':'未知','其他说明':'不应填汽车'},
                                    '存款':{'其他说明':'不应填存款'}},
                  '夫妻共同债务':{'债务1':{'承担主体':'被告','内容':'合成债务一','其他说明':'不应填债务一'},
                                    '债务2':{'承担主体':0,'内容':'合成债务二','其他说明':'不应填债务二'}}}
            root=run_layout('05-divorce',{'诉讼请求':data},directory,'mixed')
            p=[text(x) for x in answer(base,PROPERTY)];p[1]=p[1].replace('原告□','原告☑',1)
            d=[text(x) for x in answer(base,DEBT)];d[1]=d[1].replace('被告□','被告☑',1).replace('              ','合成债务一',1);d[2]=d[2].replace('              ','合成债务二',1)
            self.assertEqual([text(x) for x in answer(root,PROPERTY)],p)
            self.assertEqual([text(x) for x in answer(root,DEBT)],d)

    def test_invalid_selected_note_or_changed_anchor_refuses_existing_target_overwrite(self):
        with tempfile.TemporaryDirectory(prefix='ecg-divorce-other-refusal-') as tmp:
            directory=Path(tmp)
            source=next((SKILL/'templates').glob('05*-民事起诉状'))
            scenarios=(
                ('note',{'夫妻共同财产':{'房屋':{'归属':'其他','其他说明':True}}}),
                ('question',{'夫妻共同财产':{'房屋':{'归属':'其他','其他说明':'合成'}}}),
                ('answer',{'夫妻共同债务':{'债务1':{'承担主体':'其他','其他说明':'合成'}}}),
            )
            for mode,request in scenarios:
                with self.subTest(mode=mode):
                    templates=directory/mode;work=templates/source.name;shutil.copytree(source,work)
                    if mode!='note':
                        doc=work/'word/document.xml';dom=etree.parse(str(doc))
                        p=find_row(dom,PROPERTY).findall(W+'tc')[0].findall(W+'p')[-1] if mode=='question' else answer(dom,DEBT)[1]
                        t=list(p.iter(W+'t'))[-1];t.text=(t.text or '')+'待核'
                        dom.write(str(doc),encoding='UTF-8',xml_declaration=True)
                    inp=directory/f'{mode}.json';dst=directory/f'{mode}.docx'
                    inp.write_text(json.dumps({'诉讼请求':request},ensure_ascii=False),encoding='utf-8')
                    dst.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
                    r=subprocess.run([sys.executable,str(SKILL/'scripts/fill_template.py'),
                                      '--case-type','05-divorce','--elements',str(inp),'--output',str(dst),
                                      '--templates-dir',str(templates),'--layout-check','docx'],capture_output=True,text=True)
                    self.assertNotEqual(r.returncode,0)
                    self.assertIn('05 财产债务说明' if mode=='note' else '05 财产债务问题行应唯一' if mode=='question' else '05 财产债务回答结构不匹配',r.stderr)
                    self.assertEqual(dst.read_bytes(),b'SYNTHETIC EXISTING OUTPUT')


if __name__=='__main__':
    unittest.main()
