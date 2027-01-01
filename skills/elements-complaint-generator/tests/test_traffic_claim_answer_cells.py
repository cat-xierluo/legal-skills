"""21 交通事故：真实 CLI 金额/日期仅填写原回答格，保留问题编号和段落。"""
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

MONEY = (
    ('营养费', '3. 营养费', '100'),
    ('住院伙食补助费', '4. 住院伙食补助费', '200'),
    ('交通费', '6. 交通费', '300'),
    ('残疾赔偿金', '7. 残疾赔偿金（含被扶养人生活费）', '400'),
    ('精神损害抚慰金', '10. 精神损害抚慰金', '500'),
)
MEDICAL = '1. 医疗费'
LOST = '5. 误工费'


def normalize(value):
    return re.sub(r'\s+', '', value)


def find_row(root, label):
    matches = [row for row in root.iter(W+'tr') if len(row.findall(W+'tc')) == 2
               and normalize(text(row.findall(W+'tc')[0])) == normalize(label)]
    if len(matches) != 1:
        raise AssertionError(f'原问题行未唯一保留：{label}')
    return matches[0]


def answer(root, label):
    return list(find_row(root, label).findall(W+'tc')[1].findall(W+'p'))


def raw_styles(paragraph):
    return [None if r.find(W+'rPr') is None else etree.tostring(r.find(W+'rPr'))
            for r in paragraph.iter(W+'r')]


class TrafficClaimAnswerCells(unittest.TestCase):
    def test_all_seven_claims_stay_in_original_answer_cells(self):
        with tempfile.TemporaryDirectory(prefix='ecg-21-answer-cell-') as tmp:
            directory = Path(tmp)
            baseline = run_layout('21-traffic', {}, directory, 'base')
            data = {key: value for key, _, value in MONEY}
            data.update({'医疗费':{'起':'2026-01-01','止':'2026-01-03','医院':'合成医院','金额':'600'},
                         '误工费':{'起':'2026-01-01','止':'2026-01-07','金额':'700'},
                         '医疗票据':True,'交通凭证':False})
            root = run_layout('21-traffic', {'诉讼请求':data}, directory, 'all')
            self.assertEqual(table_shape(root), table_shape(baseline))
            for key,label,value in MONEY:
                before, after = answer(baseline,label), answer(root,label)
                self.assertEqual(len(before),len(after))
                expected = re.sub(re.escape(key)+r'\s+元', f'{key} {value} 元', text(before[0]), count=1)
                self.assertEqual(text(after[0]),expected)
                self.assertEqual(raw_styles(after[0]),raw_styles(before[0]))
                if key == '交通费':
                    self.assertEqual(text(after[1]),text(before[1]).replace('无□','无☑'))
                    self.assertEqual(raw_styles(after[1]),raw_styles(before[1]))
                else:
                    self.assertEqual([runs(p) for p in after[1:]],[runs(p) for p in before[1:]])
            medical = answer(root,MEDICAL)
            self.assertEqual([text(p) for p in medical],[
                '2026年1月1日至2026年1月3日期间在合成医院住院（门',
                '诊）治疗，累计发生医疗费 600 元',
                '医疗费发票、医疗费清单、病历资料：有☑    无□',
            ])
            self.assertEqual([raw_styles(p) for p in medical],
                             [raw_styles(p) for p in answer(baseline,MEDICAL)])
            self.assertEqual(text(answer(root, LOST)[0]),'2026年1月1日至2026年1月7日误工费 700 元')
            self.assertEqual(raw_styles(answer(root,LOST)[0]),raw_styles(answer(baseline,LOST)[0]))
            changed={normalize(label) for _,label,_ in MONEY}|{normalize(MEDICAL),normalize(LOST)}
            for b,a in zip(baseline.iter(W+'tr'),root.iter(W+'tr')):
                bc=b.findall(W+'tc');ac=a.findall(W+'tc')
                if len(bc)==2 and normalize(text(bc[0])) in changed:
                    self.assertEqual(text(ac[0]),text(bc[0]))
                    self.assertEqual(etree.tostring(ac[0]),etree.tostring(bc[0]))
                else:
                    self.assertEqual(text(a),text(b))

    def test_partial_amount_and_dates_preserve_unprovided_template_placeholders(self):
        with tempfile.TemporaryDirectory(prefix='ecg-21-partial-') as tmp:
            directory=Path(tmp)
            base=run_layout('21-traffic',{},directory,'base')
            req={'医疗费':{'金额':0},'误工费':{'止':'2026-01-07'},'残疾赔偿金':0}
            root=run_layout('21-traffic',{'诉讼请求':req},directory,'partial')
            med=answer(root, MEDICAL)
            self.assertEqual(text(med[0]),text(answer(base,MEDICAL)[0]))
            self.assertEqual(text(med[1]),'诊）治疗，累计发生医疗费 0 元')
            self.assertEqual(text(med[2]),text(answer(base,MEDICAL)[2]))
            old_lost=text(answer(base,LOST)[0])
            expected=re.sub(r'至\s+年\s+月\s+日', '至2026年1月7日',old_lost,count=1)
            self.assertEqual(text(answer(root,LOST)[0]),expected)
            disabled=text(answer(root,MONEY[3][1])[0])
            self.assertEqual(disabled,'残疾赔偿金 0 元；被扶养人生活费                  元')
            self.assertEqual(table_shape(root),table_shape(base))

    def test_legacy_hospital_stem_keeps_original_hospital_suffix(self):
        with tempfile.TemporaryDirectory(prefix='ecg-21-hospital-stem-') as tmp:
            directory=Path(tmp)
            root=run_layout('21-traffic', {'诉讼请求':{'医疗费':{'医院':'合成第一'}}}, directory,'name')
            self.assertEqual(text(answer(root,MEDICAL)[0]),
                             '年        月          日至        年         月         日期间在合成第一医院住院（门')
            # Hospital name only must not write an amount or alter the second paragraph.
            self.assertEqual(text(answer(root,MEDICAL)[1]),'诊）治疗，累计发生医疗费                元')


    def test_missing_question_or_changed_answer_preserves_existing_target(self):
        with tempfile.TemporaryDirectory(prefix='ecg-21-anchor-drift-') as tmp:
            directory=Path(tmp)
            source=next((SKILL/'templates').glob('21*-民事起诉状'))
            for mode in ('question','answer'):
                with self.subTest(mode=mode):
                    templates=directory/mode
                    work=templates/source.name
                    shutil.copytree(source,work)
                    doc=work/'word/document.xml'
                    dom=etree.parse(str(doc))
                    row=find_row(dom,MONEY[0][1])
                    cell=row.findall(W+'tc')[0 if mode=='question' else 1]
                    p=cell.find(W+'p')
                    node=list(p.iter(W+'t'))[-1]
                    node.text=(node.text or '')+'待核'
                    dom.write(str(doc),encoding='UTF-8',xml_declaration=True)
                    inp=directory/f'{mode}.json';dst=directory/f'{mode}.docx'
                    inp.write_text(json.dumps({'诉讼请求':{'营养费':'100'}},ensure_ascii=False),encoding='utf-8')
                    dst.write_bytes(b'SYNTHETIC EXISTING OUTPUT')
                    result=subprocess.run([sys.executable,str(SKILL/'scripts/fill_template.py'),
                                           '--case-type','21-traffic','--elements',str(inp),'--output',str(dst),
                                           '--templates-dir',str(templates),'--layout-check','docx'],
                                          capture_output=True,text=True)
                    self.assertNotEqual(result.returncode,0)
                    self.assertIn('21 问题行应唯一' if mode=='question' else '21 回答占位结构不匹配',
                                  result.stderr)
                    self.assertEqual(dst.read_bytes(),b'SYNTHETIC EXISTING OUTPUT')


if __name__ == '__main__':
    unittest.main()
