"""Opt-in 窄选项符号兼容：实测字体、保真范围与失败关闭。"""
from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from lxml import etree

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / 'scripts'))
import fill_template as ft
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
POLICY = json.loads((SKILL/'config/layout-policy.json').read_text(encoding='utf-8'))['defaults']


def text(root):
    return ''.join(t.text or '' for t in root.iter(W+'t'))


def geometry(root):
    return [(element.tag, sorted(element.attrib.items())) for element in root.iter() if element.tag in
            {W+x for x in ('gridCol', 'gridSpan', 'vMerge', 'tcW', 'ind', 'pgSz', 'pgMar')}]


def read_part(path):
    with zipfile.ZipFile(path) as z:
        return etree.fromstring(z.read('word/document.xml'))


def make_tree(path):
    (path/'word').mkdir()
    p = lambda value, right: f'<w:p><w:pPr><w:ind w:left="86" w:right="{right}"/></w:pPr><w:r><w:rPr><w:b/><w:spacing w:val="-3"/></w:rPr><w:t>{value}</w:t></w:r></w:p>'
    doc = f'<w:document xmlns:w="{W[1:-1]}"><w:body><w:tbl><w:tblGrid><w:gridCol w:w="3000"/><w:gridCol w:w="4074"/></w:tblGrid><w:tr><w:tc><w:tcPr><w:tcW w:w="7074" w:type="dxa"/><w:gridSpan w:val="2"/></w:tcPr>{p("是☑ 否□",6566)}{p("是□ 否□",6566)}{p("是☑ 否□",3000)}{p("是☑ 否□ 明细：",6566)}</w:tc></w:tr></w:tbl></w:body></w:document>'
    file = path/'word/document.xml'; file.write_text(doc, encoding='utf-8'); return file


class CheckboxSymbolCompatibility(unittest.TestCase):
    def test_narrow_selected_only_and_non_symbol_properties_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = make_tree(Path(tmp)); before = etree.parse(str(file));
            with patch.object(ft, '_find_checkbox_symbol_font', return_value='Verified Symbol'):
                stats = ft.apply_checkbox_symbol_compatibility(Path(tmp), POLICY)
            self.assertEqual((stats['ok'], stats['targets'], stats['symbols']), (True, 1, 2))
            after = etree.parse(str(file))
            self.assertEqual(text(before), text(after)); self.assertEqual(geometry(before), geometry(after))
            ps = list(after.iter(W+'p')); old_ps = list(before.iter(W+'p'))
            for p, old in zip(ps[1:], old_ps[1:]):
                self.assertEqual(etree.tostring(p), etree.tostring(old))
            for run in ps[0].findall(W+'r'):
                self.assertIsNotNone(run.find(W+'rPr/'+W+'b'))
                self.assertEqual(run.find(W+'rPr/'+W+'spacing').get(W+'val'), '-3')
                fonts = run.find(W+'rPr/'+W+'rFonts')
                if text(run) in ('☑','□'):
                    self.assertEqual({fonts.get(W+slot) for slot in ft.FONT_SLOTS}, {'Verified Symbol'})
                else: self.assertIsNone(fonts)

    def test_unknown_font_fails_closed_without_rewriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = make_tree(Path(tmp)); before = file.read_bytes()
            with patch.object(ft, '_find_checkbox_symbol_font', return_value=None):
                stats = ft.apply_checkbox_symbol_compatibility(Path(tmp), POLICY)
            self.assertFalse(stats['ok']); self.assertEqual(file.read_bytes(), before)

    def test_font_match_rejects_color_alias_and_missing_glyph(self):
        responses = [
            subprocess.CompletedProcess([], 0, 'Other Family|False|25a1 2611', ''),
            subprocess.CompletedProcess([], 0, 'Color|True|25a1 2611', ''),
            subprocess.CompletedProcess([], 0, 'Only One|False|25a1', ''),
            subprocess.CompletedProcess([], 0, 'Verified|False|25a0-25a2 2610-2612', ''),
        ]
        with patch.object(ft.shutil, 'which', return_value='fc-match'), patch('subprocess.run', side_effect=responses):
            self.assertEqual(ft._find_checkbox_symbol_font(['Alias','Color','Only One','Verified']), 'Verified')

    def test_actual_fontconfig_unknown_family_fails_closed(self):
        if not ft.shutil.which("fc-match"):
            self.skipTest("未安装 fontconfig，无法实测字体匹配")
        policy = json.loads(json.dumps(POLICY))
        policy["checkbox_symbol_compatibility"]["candidates"] = ["ECG-No-Such-Font-9F28D6B1"]
        with tempfile.TemporaryDirectory() as tmp:
            file = make_tree(Path(tmp))
            before = file.read_bytes()
            stats = ft.apply_checkbox_symbol_compatibility(Path(tmp), policy)
            self.assertFalse(stats["ok"])
            self.assertEqual(file.read_bytes(), before)

    def test_cli_optin_missing_font_keeps_existing_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            input_file = directory/'input.json'; output = directory/'previous.docx'
            input_file.write_text(json.dumps({'诉讼请求': {'是否主张诉讼费用': True}},ensure_ascii=False),encoding='utf-8')
            output.write_bytes(b'previous-synthetic-evidence')
            argv = ['fill_template.py','--case-type','06-sale','--elements',str(input_file),'--output',str(output),'--layout-check','docx','--checkbox-symbol-compatibility']
            with patch.object(ft, '_find_checkbox_symbol_font', return_value=None), patch.object(sys, 'argv', argv):
                self.assertEqual(ft.main(), 6)
            self.assertEqual(output.read_bytes(), b'previous-synthetic-evidence')

    def test_batch_optin_propagates_to_child_cli(self):
        font = ft._find_checkbox_symbol_font(POLICY['checkbox_symbol_compatibility']['candidates'])
        if not font:
            self.skipTest('无本机可验符号字体')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); inputs = root/'in'; inputs.mkdir(); outputs = root/'out'
            (inputs/'synthetic-elements.json').write_text(json.dumps({'case_type':'06-sale','elements':{'诉讼请求':{'是否主张诉讼费用':True}}}, ensure_ascii=False),encoding='utf-8')
            result = subprocess.run([sys.executable,str(SKILL/'scripts/fill_template.py'),'--batch',str(inputs),'--output',str(outputs),'--layout-check','docx','--checkbox-symbol-compatibility'],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            doc = read_part(next(outputs.glob('*.docx')))
            selected = next(p for p in doc.iter(W+'p') if text(p)=='是☑ 否□')
            checked = next(run for run in selected.findall(W+'r') if text(run)=='☑')
            self.assertEqual(checked.find(W+'rPr/'+W+'rFonts').get(W+'ascii'),font)

    def test_adjacent_long_field_keeps_exact_text_and_geometry(self):
        if not ft._find_checkbox_symbol_font(POLICY['checkbox_symbol_compatibility']['candidates']):
            self.skipTest('无本机可验符号字体')
        long_text = '合成版式检查甲乙丙丁戊己庚辛壬癸。' * 35
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); src = root/'input.json'
            src.write_text(json.dumps({'诉讼请求':{'是否主张诉讼费用':False,'其他请求':long_text}},ensure_ascii=False),encoding='utf-8')
            docs = []
            for stem, flags in [('before',[]),('after',['--checkbox-symbol-compatibility'])]:
                output=root/(stem+'.docx')
                result=subprocess.run([sys.executable,str(SKILL/'scripts/fill_template.py'),'--case-type','09-private-lending','--elements',str(src),'--output',str(output),'--layout-check','docx',*flags],capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                doc=read_part(output);self.assertIn(long_text,text(doc));docs.append(doc)
            self.assertEqual(text(docs[0]),text(docs[1]));self.assertEqual(geometry(docs[0]),geometry(docs[1]))

    def test_cli_optin_real_templates_and_default_unchanged(self):
        font = ft._find_checkbox_symbol_font(POLICY['checkbox_symbol_compatibility']['candidates'])
        if not font: self.skipTest('无本机可验符号字体；失败关闭已另外测试')
        cases = [('06-sale', True, None, 1), ('09-private-lending', False, None, 1), ('22-copyright', True, '否', 2)]
        with tempfile.TemporaryDirectory() as tmp:
            dr = Path(tmp)
            for case, value, mediation, expected in cases:
                with self.subTest(case=case):
                    data = {'诉讼请求': {'是否主张诉讼费用': value}}
                    if mediation: data['对纠纷解决方式的意愿'] = {'是否考虑先行调解': mediation}
                    input_file = dr / (case+'.json'); input_file.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
                    before = dr / (case+'-before.docx'); after = dr / (case+'-after.docx')
                    for output, flags in [(before, []),(after,['--checkbox-symbol-compatibility'])]:
                        result = subprocess.run([sys.executable,str(SKILL/'scripts/fill_template.py'),'--case-type',case,'--elements',str(input_file),'--output',str(output),'--layout-check','docx',*flags],capture_output=True,text=True)
                        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                        self.assertIn('DOCX_VERIFIED',result.stdout)
                        self.assertEqual('可选窄选项符号兼容' in result.stdout, bool(flags))
                    b,a = read_part(before),read_part(after)
                    self.assertEqual(text(b),text(a)); self.assertEqual(geometry(b),geometry(a))
                    changed=[]
                    self.assertEqual(len(list(b.iter(W+'p'))),len(list(a.iter(W+'p'))))
                    for original, new in zip(b.iter(W+'p'),a.iter(W+'p')):
                        if etree.tostring(original)!=etree.tostring(new):
                            self.assertRegex(text(new),r'^是[□☑]\s+否[□☑]$')
                            self.assertEqual(text(new).count('☑'),1)
                            symbols = [run for run in new.findall(W+'r') if text(run) in ('□','☑')]
                            self.assertEqual(len(symbols),2)
                            for run in symbols:
                                self.assertEqual({run.find(W+'rPr/'+W+'rFonts').get(W+slot) for slot in ft.FONT_SLOTS},{font})
                            changed.append(new)
                    self.assertEqual(len(changed),expected)


if __name__ == '__main__': unittest.main()
