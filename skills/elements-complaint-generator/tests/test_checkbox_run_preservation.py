"""真实 CLI 输出保持官方 OOXML 选项框的 run 样式、未选项及表格结构。"""
import copy
import json
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile
from lxml import etree

SKILL = Path(__file__).resolve().parent.parent
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
sys.path.insert(0, str(SKILL / 'scripts'))
from fill_template import Para, replace_option_check


def run_layout(case, elements, directory, stem):
    src = directory / (stem + '.json')
    dst = directory / (stem + '.docx')
    src.write_text(json.dumps(elements, ensure_ascii=False), encoding='utf-8')
    result = subprocess.run([sys.executable, str(SKILL / 'scripts/fill_template.py'),
                             '--case-type', case, '--elements', str(src), '--output', str(dst),
                             '--layout-check', 'docx'], capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(result.stdout + result.stderr)
    with zipfile.ZipFile(dst) as archive:
        return etree.fromstring(archive.read('word/document.xml'))


def text(p):
    return ''.join(t.text or '' for t in p.iter(W+'t'))


def options(root, prefix):
    return next(p for p in root.iter(W+'p') if text(p).startswith(prefix))


def runs(p):
    # 字形所在 run 的字符位置、字间距/字体 hint；原生字体兼容后处理可替代字体名称。
    def signature(t):
        rpr = t.getparent().find(W+'rPr')
        return tuple((etree.QName(c).localname, tuple(sorted((etree.QName(k).localname, v) for k, v in c.attrib.items()
                     if etree.QName(k).localname not in ('ascii', 'hAnsi', 'eastAsia', 'cs')))) for c in rpr) if rpr is not None else ()
    return [(t.text, signature(t)) for t in p.iter(W+'t') if t.text]


def table_shape(root):
    return [[(tuple(c.get(W+'w') for c in table.findall(W+'tblGrid/'+W+'gridCol'))),
             [[tuple((str(cell.find(W+'tcPr/'+W+kind).get(W+'val', '')) if cell.find(W+'tcPr/'+W+kind) is not None else None)
                     for kind in ('gridSpan', 'vMerge')) for cell in row.findall(W+'tc')] for row in table.findall(W+'tr')]]
            for table in root.iter(W+'tbl')]


class CheckboxFormatting(unittest.TestCase):
    def test_cli_boolean_and_enum_options_preserve_template_runs_and_grid(self):
        with tempfile.TemporaryDirectory(prefix='ecg-checkbox-') as tmp:
            directory = Path(tmp)
            for case, number in [('06-sale', '06'), ('22-copyright', '22')]:
                with self.subTest(case=case):
                    source = etree.parse(str(next((SKILL/'templates').glob(number+'*-民事起诉状/word/document.xml'))))
                    base = options(source, '是□ 否□')
                    orig = runs(base)
                    self.assertGreater(len(orig), 1)
                    baseline = run_layout(case, {}, directory, number+'-empty')
                    for value in (True, False, '未知', None):
                        root = run_layout(case, {'诉讼请求': {'是否主张诉讼费用': value}}, directory, number+str(value))
                        selected = options(root, '是☑ 否□' if value is True else '是□ 否□')
                        expected = [(s.replace('□', '☑', 1) if value is True and i == next(j for j,(t,_) in enumerate(orig) if '□' in t) else s, props) for i,(s,props) in enumerate(orig)]
                        self.assertEqual(runs(selected), expected)
                        self.assertEqual(table_shape(root), table_shape(baseline))
                    # 22 has a dedicated square run with a font hint; explicitly select the
                    # second option via existing generic enum contract (not bool semantics).
                    if number == '22':
                        root = run_layout(case, {'勾选': {'是□ 否□':'否'}}, directory, '22-negative')
                        selected = options(root, '是□ 否☑')
                        expected = [(s.replace('□', '☑') if '否□' in s else s, props) for s,props in orig]
                        self.assertEqual(runs(selected), expected)
                        self.assertEqual(table_shape(root), table_shape(baseline))

    def test_lending_explicit_false_selects_no_and_preserves_spacing(self):
        def fee_option(root):
            for row in root.iter(W+'tr'):
                cells = row.findall(W+'tc')
                if cells and text(cells[0]).strip() == '6. 是否主张诉讼费用':
                    return next(p for p in cells[1].iter(W+'p') if '□' in text(p))
            self.fail('缺少模板费用选项行')
        source = etree.parse(str(next((SKILL/'templates').glob('09*-民事起诉状/word/document.xml'))))
        original = runs(fee_option(source))
        with tempfile.TemporaryDirectory(prefix='ecg-lending-option-') as tmp:
            directory = Path(tmp)
            base = run_layout('09-private-lending', {}, directory, 'empty')
            for value, token in [(True, '是□'), (False, '否□')]:
                root = run_layout('09-private-lending', {'诉讼请求': {'是否主张诉讼费用': value}}, directory, str(value))
                expected = [(s.replace(token, token.replace('□','☑')), props) for s,props in original]
                self.assertEqual(runs(fee_option(root)), expected)
                self.assertEqual(table_shape(root), table_shape(base))

    def test_construction_same_anchor_independent_boolean_values(self):
        with tempfile.TemporaryDirectory(prefix="ecg-13-anchors-") as tmp:
            directory = Path(tmp)
            baseline = run_layout("13-construction", {}, directory, "baseline")
            original = [p for p in baseline.iter(W+"p") if "实际清偿之日止：是□" in text(p)]
            self.assertEqual(len(original), 2)
            for i, (a, b) in enumerate(((True, True), (True, False), (False, True), (False, False), (None, "未知"))):
                root = run_layout("13-construction", {"诉讼请求": {"请求至实际清偿之日": a, "超付利息至清偿": b}}, directory, str(i))
                actual = [p for p in root.iter(W+"p") if "实际清偿之日止：是" in text(p)]
                self.assertEqual(len(actual), 2)
                for p, before, value in zip(actual, original, (a, b)):
                    expected = [(t.replace("□", "☑", 1) if value is True and "是□" in t else t, attrs) for t, attrs in runs(before)]
                    self.assertEqual(runs(p), expected)
                self.assertEqual(table_shape(root), table_shape(baseline))

    def test_construction_two_paragraph_choices_stay_in_own_rows(self):
        def rows(root):
            return [tuple(text(c) for c in row.findall(W+'tc'))
                    for row in root.iter(W+'tr')]
        with tempfile.TemporaryDirectory(prefix="ecg-13-pairs-") as tmp:
            directory = Path(tmp)
            baseline = run_layout("13-construction", {}, directory, "base")
            before = rows(baseline)
            idx_a = next(i for i, r in enumerate(before) if r and "3. 是否主张建设工程价" in r[0])
            idx_b = next(i for i, r in enumerate(before) if r and "4. 是否请求与原告没有" in r[0])
            for i, (a, b) in enumerate((
                (True, True), (False, False), (True, False), (False, True),
                (None, "未知"), ("否", None), (1, 0), ({}, {"内容":"合成待核"}),
            )):
                with self.subTest(a=a, b=b):
                    fields = {k: (v if isinstance(v, dict) else {"勾选": v})
                              for k, v in (("担保权利", a), ("连带责任", b))}
                    root = run_layout("13-construction", {"诉讼请求": fields}, directory, str(i))
                    expected = list(before)
                    for idx, value in ((idx_a, a), (idx_b, b)):
                        if isinstance(value, bool):
                            label, answer = expected[idx]
                            token = "是□" if value else "否□"
                            expected[idx] = (label, answer.replace(token, token[0] + "☑", 1))
                    self.assertEqual(rows(root), expected)
                    self.assertEqual(table_shape(root), table_shape(baseline))

    def test_construction_pair_detail_and_non_boolean_warning(self):
        def answer(root):
            row = next(r for r in root.iter(W+'tr') if r.findall(W+'tc')
                       and "3. 是否主张建设工程价" in text(r.findall(W+'tc')[0]))
            return text(row.findall(W+'tc')[1])
        with tempfile.TemporaryDirectory(prefix="ecg-13-detail-") as tmp:
            directory = Path(tmp)
            root = run_layout("13-construction", {"诉讼请求": {
                "担保权利": {"勾选": True, "内容": "合成优先受偿明细"}}}, directory, "true")
            self.assertIn("是☑", answer(root))
            self.assertIn("内容：合成优先受偿明细", answer(root))
            root = run_layout("13-construction", {"诉讼请求": {
                "担保权利": {"勾选": False, "内容": "合成优先受偿明细"}}}, directory, "false")
            self.assertIn("否☑", answer(root))
            self.assertNotIn("合成优先受偿明细", answer(root))
            # 非布尔值：双框留空，且 stderr 必须给出待核警告，不得静默。
            src = directory / "warn.json"
            dst = directory / "warn.docx"
            src.write_text(json.dumps({"诉讼请求": {"担保权利": {"勾选": "SYNTHETIC_PRIVATE_LIKE_VALUE"}}},
                                      ensure_ascii=False), encoding="utf-8")
            result = subprocess.run([sys.executable, str(SKILL / 'scripts/fill_template.py'),
                                     '--case-type', '13-construction', '--elements', str(src),
                                     '--output', str(dst), '--layout-check', 'docx'],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("警告", result.stderr)
            self.assertIn("诉讼请求.担保权利.勾选", result.stderr)
            self.assertIn("待核", result.stderr)
            self.assertNotIn("SYNTHETIC_PRIVATE_LIKE_VALUE", result.stderr)
            with zipfile.ZipFile(dst) as archive:
                root = etree.fromstring(archive.read('word/document.xml'))
            self.assertIn("是□", answer(root))
            self.assertIn("否□", answer(root))

    def test_construction_pair_duplicate_question_row_rejected(self):
        source = next((SKILL/'templates').glob('13*-民事起诉状'))
        with tempfile.TemporaryDirectory(prefix="ecg-13-duplicate-") as tmp:
            directory = Path(tmp)
            templates = directory / "templates"
            copied = templates / source.name
            shutil.copytree(source, copied)
            xml = copied / "word/document.xml"
            tree = etree.parse(str(xml))
            row = next(r for r in tree.iter(W+'tr') if r.findall(W+'tc')
                       and "4. 是否请求与原告没有" in text(r.findall(W+'tc')[0]))
            row.addnext(copy.deepcopy(row))
            tree.write(str(xml), encoding="UTF-8", xml_declaration=True)
            elements = directory / "input.json"
            elements.write_text(json.dumps({"诉讼请求":{"连带责任":{"勾选":False}}}, ensure_ascii=False), encoding="utf-8")
            output = directory / "existing.docx"
            output.write_bytes(b"existing synthetic sentinel")
            result = subprocess.run([sys.executable, str(SKILL/'scripts/fill_template.py'),
                                     '--case-type','13-construction','--elements',str(elements),
                                     '--output',str(output),'--templates-dir',str(templates),
                                     '--layout-check','docx'], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("诉讼请求.连带责任", result.stderr)
            self.assertEqual(output.read_bytes(), b"existing synthetic sentinel")

    def test_construction_pair_bad_anchor_preserves_existing_output(self):
        source = next((SKILL/'templates').glob('13*-民事起诉状'))
        with tempfile.TemporaryDirectory(prefix="ecg-13-anchor-") as tmp:
            directory = Path(tmp)
            templates = directory / "templates"
            copied = templates / source.name
            shutil.copytree(source, copied)
            xml = copied / "word/document.xml"
            tree = etree.parse(str(xml))
            row = next(r for r in tree.iter(W+'tr') if r.findall(W+'tc')
                       and "4. 是否请求与原告没有" in text(r.findall(W+'tc')[0]))
            node = next(t for t in row.findall(W+'tc')[0].iter(W+'t') if t.text)
            node.text = "合成异常锚点" + node.text
            tree.write(str(xml), encoding="UTF-8", xml_declaration=True)
            elements = directory / "input.json"
            elements.write_text(json.dumps({"诉讼请求":{"连带责任":{"勾选":False}}}, ensure_ascii=False), encoding="utf-8")
            output = directory / "existing.docx"
            output.write_bytes(b"existing synthetic sentinel")
            result = subprocess.run([sys.executable, str(SKILL/'scripts/fill_template.py'),
                                     '--case-type','13-construction','--elements',str(elements),
                                     '--output',str(output),'--templates-dir',str(templates),
                                     '--layout-check','docx'], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("诉讼请求.连带责任", result.stderr)
            self.assertEqual(output.read_bytes(), b"existing synthetic sentinel")

    def test_cross_run_option_only_changes_square_not_other_options(self):
        p = etree.fromstring(f'<w:p xmlns:w="{W[1:-1]}"><w:r><w:rPr><w:b/></w:rPr><w:t>不了解□ 了</w:t></w:r><w:r><w:t>解</w:t></w:r><w:r><w:rPr><w:rFonts w:hint="eastAsia"/></w:rPr><w:t>□ 其他□</w:t></w:r></w:p>')
        before = runs(p)
        self.assertTrue(replace_option_check(Para(p), '了解'))
        self.assertEqual(runs(p), [before[0], before[1], ('☑ 其他□', before[2][1])])


if __name__ == '__main__':
    unittest.main()
