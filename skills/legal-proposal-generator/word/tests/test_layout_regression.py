"""用匿名内容检查生成的 Word 结构及附页选择。"""

import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
import zipfile


WORD = Path(__file__).resolve().parents[1]


class LayoutRegressionTest(unittest.TestCase):
    def setUp(self):
        self.env = os.environ.copy()
        if not self.env.get("NODE_PATH"):
            npm = subprocess.run(["npm", "root", "-g"], check=True, capture_output=True, text=True)
            self.env["NODE_PATH"] = npm.stdout.strip()

    def test_figure_uses_local_bytes_and_rejects_ambiguous_input(self):
        if subprocess.run(["node", "-e", "require('sharp')"], cwd=WORD,
                          env=self.env, capture_output=True).returncode:
            self.skipTest("正文图片需要 sharp")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'pack'
            root.mkdir()
            source = root / 'proposal.md'
            output = root / 'proposal.docx'
            header = "---\nlaw_firm: 示例律所\nclient: 示例客户\nlawyer: 示例律师\ndate: 2026年12月21日\n---\n# 核对方案\n"
            command = ["node", str(WORD / "render.js"), "--input", str(source), "--output", str(output)]
            figure = root / '范围 图.png'
            subprocess.run(["node", "-e", "require('sharp')({create:{width:160,height:65,"
                            "channels:3,background:'#F3F4F4'}}).png().toFile(process.argv[1])", str(figure)],
                           check=True, cwd=WORD, env=self.env, capture_output=True)
            source.write_text(header + '核对范围\n![待核区域](范围%20图.png)\n材料依据\n', encoding='utf-8')
            subprocess.run(command, check=True, env=self.env, capture_output=True)
            original = output.read_bytes()
            with zipfile.ZipFile(output) as package:
                document = package.read("word/document.xml").decode()
                self.assertLess(document.index("核对范围"), document.index('descr="待核区域"'))
                self.assertLess(document.index('descr="待核区域"'), document.index("材料依据"))
                self.assertNotIn(">待核区域<", document)
                self.assertEqual(sum(package.read(name) == figure.read_bytes() for name in package.namelist()
                                     if name.startswith('word/media/')), 1)
            (root.parent / 'outside.png').write_bytes(figure.read_bytes())
            (root / 'wrong.jpg').write_bytes(figure.read_bytes())
            for bad in ['![图](../outside.png)', '段落![图](范围%20图.png)', '![图](wrong.jpg)',
                        '![图](missing.png)', '![图](https://example.invalid/figure.png)']:
                with self.subTest(bad=bad):
                    source.write_text(header + bad, encoding='utf-8')
                    result = subprocess.run(command, env=self.env, capture_output=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(output.read_bytes(), original)

    def test_theme_reaches_cover_and_body(self):
        if subprocess.run(["node", "-e", "require('sharp')"], cwd=WORD,
                          env=self.env, capture_output=True).returncode:
            self.skipTest("自定义封面需要 sharp")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'theme.md'
            source.write_text("---\nlaw_firm: 示例律所\nclient: 示例客户\nlawyer: 示例律师\n"
                              "date: 2026年12月21日\ntheme: navy\n---\n# 交接方案\n## 交接范围\n"
                              "| 事项 | 进度 |\n|---|---|\n| 补件 | 待核 |\n", encoding='utf-8')
            for cover in 'CDEF':
                with self.subTest(cover=cover):
                    output = root / (cover + '.docx')
                    subprocess.run(["node", str(WORD / 'render.js'), "--input", str(source),
                                    "--output", str(output), "--cover", cover],
                                   check=True, env=self.env, capture_output=True)
                    with zipfile.ZipFile(output) as package:
                        xml = package.read('word/document.xml').decode()
                        self.assertNotIn('5A4E48', xml)
                        self.assertIn('29465B', xml.split('交接范围')[-1])
                        if cover != 'D':
                            self.assertIn('29465B', xml.split('交接范围')[0])

    def test_generated_docx_semantics(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "proposal.md"
            source.write_text("""---
law_firm: 示例律师事务所
client: 示例企业
lawyer: 测试律师
date: 2026年9月23日
---
# 示例法律服务方案
## 一、范围
- 圆点条目
- 第二条目
1. 编号条目
2. 第二编号条目
> 引文内容
""", encoding="utf-8")
            config = root / "team-config.md"
            config.write_text("""## 主办律师介绍
<table>
<!-- 测试律师 -->
<tr><td><strong>测试律师 / 律师</strong><br><strong>专业领域：</strong>示例领域</td></tr>
</table>

## 律所简介

示例律师事务所简介。

## 律所荣誉

- 示例荣誉
""", encoding="utf-8")
            output = root / "proposal.docx"
            subprocess.run(["node", str(WORD / "render.js"), "--input", str(source),
                            "--output", str(output), "--cover", "C", "--full",
                            "--team-config", str(config), "--lawyers", "测试律师"],
                           check=True, capture_output=True, text=True, env=self.env)
            with zipfile.ZipFile(output) as package:
                document = package.read("word/document.xml").decode("utf-8")
                numbering = package.read("word/numbering.xml").decode("utf-8")
                footers = [package.read(name).decode("utf-8") for name in package.namelist()
                           if re.fullmatch(r"word/footer\d+\.xml", name)]
            self.assertEqual(document.count("<w:sectPr"), 5)
            self.assertIn('w:numFmt w:val="bullet"', numbering)
            self.assertIn('w:numFmt w:val="decimal"', numbering)
            self.assertIn('w:fill="FAFAFA"', document)
            footer_xml = "\n".join(footers)
            self.assertIn("PAGE", footer_xml)
            self.assertIn("服务团队", footer_xml)
            self.assertIn("律所简介", footer_xml)
            self.assertIn("荣誉资质", footer_xml)
            self.assertNotIn("SECTIONPAGES", footer_xml)

    def test_selected_back_matter_skips_unused_assets(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = root / "team-config.md"
            config.write_text("""## 主办律师介绍
<table>
<!-- 测试律师甲 -->
<tr><td><strong>测试律师甲 / 律师</strong></td></tr>
<!-- 测试律师乙 -->
<tr><td><img src="missing-portrait.png"><strong>测试律师乙 / 律师</strong></td></tr>
</table>

## 相关法院判决书

![裁判样张](missing-judgment.png)

## 律所简介

示例律所简介。

## 律所荣誉

- 示例荣誉
""", encoding="utf-8")
            output = root / "proposal.docx"
            rendered = subprocess.run(["node", str(WORD / "render.js"), "--input", str(WORD / "examples/proposal.md"),
                                       "--output", str(output), "--full", "--team-config", str(config),
                                       "--lawyers", " 测试律师甲 , ,", "--back-matter", "honors,team,firm"],
                                      capture_output=True, text=True, env=self.env)
            self.assertEqual(rendered.returncode, 0, rendered.stderr)
            with zipfile.ZipFile(output) as package:
                document = package.read("word/document.xml").decode("utf-8")
            self.assertEqual(document.count("<w:sectPr"), 5)
            self.assertNotIn("典型案例与既往判决", document)
            self.assertNotIn("测试律师乙", document)
            self.assertLess(document.index("服务团队介绍"), document.index("律所简介"))
            self.assertLess(document.index("律所简介"), document.index("律所荣誉与资质"))

    def test_full_requires_nonblank_lawyer_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            for index, names in enumerate([",", " , , ", "   "]):
                with self.subTest(names=names):
                    output = Path(folder) / f"proposal-{index}.docx"
                    rendered = subprocess.run(["node", str(WORD / "render.js"), "--input", str(WORD / "examples/proposal.md"),
                                               "--output", str(output), "--full",
                                               "--team-config", str(WORD / "examples/team-config.md"),
                                               "--lawyers", names, "--back-matter", "team"],
                                              capture_output=True, text=True, env=self.env)
                    self.assertNotEqual(rendered.returncode, 0)
                    self.assertIn("明确选择承办律师", rendered.stderr)
                    self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
