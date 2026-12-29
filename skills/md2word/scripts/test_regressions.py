#!/usr/bin/env python3
"""md2word 已知出版逃逸的回归测试。"""

from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import redirect_stdout
import io
import sys
import unittest
import zipfile
import xml.etree.ElementTree as ET

from docx import Document
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.oxml.ns import qn
from PIL import Image


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from formatter import convert_quotes_to_chinese, parse_text_formatting  # noqa: E402
from footnote_handler import (  # noqa: E402
    FootnoteManager,
    _footnote_text_to_runs_xml,
    _inject_footnotes_into_docx,
)
from table_handler import _calc_column_widths, contains_markdown_formatting  # noqa: E402

import md2word  # noqa: E402


def _is_border_rule_paragraph(paragraph):
    """识别以段落底边框渲染的分割线（1.3.8 起 horizontal_rule 默认 style=border）。"""
    pPr = paragraph._p.pPr
    if pPr is None:
        return False
    pBdr = pPr.find(qn("w:pBdr"))
    if pBdr is None:
        return False
    bottom = pBdr.find(qn("w:bottom"))
    return bottom is not None and bottom.get(qn("w:val")) == "single"


class Md2WordRegressionTest(unittest.TestCase):
    def test_styled_list_notes_and_missing_reference_are_not_lost(self):
        for mode in ("footnote", "endnote"):
            with self.subTest(mode=mode), TemporaryDirectory() as temp:
                markdown = Path(temp) / "input.md"
                output = Path(temp) / "output.docx"
                markdown.write_text("- **加粗前[^a]加粗后** 空缺[^missing]。\n\n[^a]: 注释内容\n",
                                    encoding="utf-8")
                config = md2word.get_preset("book-publish")
                md2word.set_config(config)
                with redirect_stdout(io.StringIO()):
                    md2word.create_word_document(str(markdown), str(output), config=config, notes_mode=mode)
                paragraph = next(p for p in Document(output).paragraphs if "加粗前" in p.text)
                self.assertNotIn("**", paragraph.text)
                self.assertIn("[^missing]", paragraph.text)
                self.assertNotIn("[^a]", paragraph.text)
                self.assertEqual([r.text for r in paragraph.runs if r.bold], ["加粗前", "加粗后"])
                if mode == "footnote":
                    self.assertEqual(len(list(paragraph._p.iter(qn("w:footnoteReference")))), 1)
                else:
                    self.assertEqual(sum(bool(r.font.superscript) for r in paragraph.runs), 1)

    def test_list_inline_code_note_marker_is_literal(self):
        for mode in ('footnote', 'endnote'):
            with self.subTest(mode=mode), TemporaryDirectory() as temp:
                markdown = Path(temp) / 'input.md'
                output = Path(temp) / 'output.docx'
                markdown.write_text('- 代码 `[^a]` 与引用[^a]。\n\n[^a]: 合成定义\n', encoding='utf-8')
                config = md2word.get_preset('book-publish')
                md2word.set_config(config)
                with redirect_stdout(io.StringIO()):
                    md2word.create_word_document(str(markdown), str(output), config=config, notes_mode=mode)
                paragraph = next(p for p in Document(output).paragraphs if '代码' in p.text)
                self.assertEqual(paragraph.text.count('[^a]'), 1)
                code = next(r for r in paragraph.runs if r.text == '[^a]')
                self.assertEqual(code.font.name, config.get('inline_code.font', 'Consolas'))
                if mode == 'footnote':
                    self.assertEqual(len(list(paragraph._p.iter(qn('w:footnoteReference')))), 1)
                else:
                    self.assertEqual(sum(bool(r.font.superscript) for r in paragraph.runs), 1)

    def test_list_and_nested_paragraph_notes_in_both_modes(self):
        source = (
            '正文[^shared]。\n\n'
            '- **无序**[^bullet]。\n'
            '  - 嵌套无序[^nested]。\n'
            '    嵌套正文[^continuation]。\n'
            '1. 有序[^ordered]。\n'
            '- [ ] 未完成[^task]。\n'
            '- [x] 已完成[^shared]。\n\n'
            '[^shared]: 共享定义\n'
            '[^bullet]: 无序定义\n'
            '[^nested]: 嵌套定义\n'
            '[^continuation]: 嵌套正文定义\n'
            '[^ordered]: 有序定义\n'
            '[^task]: 任务定义\n'
        )
        expected_texts = [
            '共享定义', '无序定义', '嵌套定义', '嵌套正文定义',
            '有序定义', '任务定义', '共享定义',
        ]
        for mode in ('footnote', 'endnote'):
            with self.subTest(mode=mode), TemporaryDirectory() as temp:
                markdown = Path(temp) / 'input.md'
                output = Path(temp) / 'output.docx'
                markdown.write_text(source, encoding='utf-8')
                config = md2word.get_preset('book-publish')
                md2word.set_config(config)
                with redirect_stdout(io.StringIO()):
                    md2word.create_word_document(
                        str(markdown), str(output), config=config, notes_mode=mode
                    )
                with zipfile.ZipFile(output) as archive:
                    document = ET.fromstring(archive.read('word/document.xml'))
                    text = ''.join(node.text or '' for node in document.iter(qn('w:t')))
                    self.assertNotIn('[^', text)
                    paragraphs = list(document.iter(qn('w:p')))
                    content_paragraphs = []
                    for label in ('正文', '无序', '嵌套无序', '嵌套正文', '有序', '未完成', '已完成'):
                        matches = [p for p in paragraphs if
                                   ''.join(t.text or '' for t in p.iter(qn('w:t'))).startswith(
                                       {'无序': '• 无序', '嵌套无序': '• 嵌套无序',
                                        '有序': '1. 有序', '未完成': '☐ 未完成',
                                        '已完成': '☑ 已完成'}.get(label, label))]
                        self.assertEqual(len(matches), 1, label)
                        content_paragraphs.append(matches[0])
                    bold = next(run for run in content_paragraphs[1].findall(qn('w:r'))
                                if ''.join(t.text or '' for t in run.iter(qn('w:t'))) == '无序')
                    self.assertIsNotNone(bold.find(f"{qn('w:rPr')}/{qn('w:b')}"))
                    if mode == 'footnote':
                        references = [n.get(qn('w:id')) for n in document.iter(qn('w:footnoteReference'))]
                        notes = ET.fromstring(archive.read('word/footnotes.xml'))
                        definitions = {
                            n.get(qn('w:id')): ''.join(t.text or '' for t in n.iter(qn('w:t'))).strip()
                            for n in notes.iter(qn('w:footnote'))
                            if int(n.get(qn('w:id'))) > 0
                        }
                        self.assertEqual(len(references), 7)
                        self.assertEqual(len(set(references)), 7)
                        self.assertEqual(set(references), set(definitions))
                        self.assertEqual([definitions[ref] for ref in references], expected_texts)
                        self.assertEqual(
                            [[n.get(qn('w:id')) for n in p.iter(qn('w:footnoteReference'))]
                             for p in content_paragraphs], [[ref] for ref in references]
                        )
                    else:
                        self.assertNotIn('word/footnotes.xml', archive.namelist())
                        superscripts = [
                            ''.join(t.text or '' for t in run.iter(qn('w:t')))
                            for paragraph in paragraphs for run in paragraph.findall(qn('w:r'))
                            if run.find(f"{qn('w:rPr')}/{qn('w:vertAlign')}") is not None
                            and run.find(f"{qn('w:rPr')}/{qn('w:vertAlign')}").get(qn('w:val')) == 'superscript'
                        ]
                        self.assertEqual(superscripts, ['1', '2', '3', '4', '5', '6', '1'])
                        paragraph_texts = [
                            ''.join(t.text or '' for t in p.iter(qn('w:t'))) for p in paragraphs
                        ]
                        for number, definition in enumerate(expected_texts[:-1], 1):
                            self.assertEqual(paragraph_texts.count(f'[{number}] {definition}'), 1)

    def test_plain_identifiers_keep_intraword_underscores_without_emphasis(self):
        config = md2word.get_preset("book-publish")
        md2word.set_config(config)
        paragraph = Document().add_paragraph()
        identifiers = [
            "payment_instance_id",
            "dispute_amount_band",
            "manual_review_required",
            "audit_log_summary",
            "API_SERVER_KEY",
            "main_chart_type",
            "matter_id",
            "foo__bar__baz",
            "rule_2026_version",
            "合规_风险_等级",
        ]
        parse_text_formatting(
            paragraph,
            "、".join(identifiers)
            + "；_正常斜体_、__正常粗体__、___正常粗斜体___。",
        )

        for identifier in identifiers:
            self.assertIn(identifier, paragraph.text)
            identifier_runs = [run for run in paragraph.runs if identifier in run.text]
            self.assertEqual(
                len(identifier_runs),
                1,
                f"技术标识 {identifier} 应作为一个普通文本 run 原样保留",
            )
            self.assertFalse(bool(identifier_runs[0].italic))
            self.assertFalse(bool(identifier_runs[0].bold))
            self.assertIsNone(identifier_runs[0]._r.rPr.find(qn("w:i")))

        formatted_runs = {
            run.text: run
            for run in paragraph.runs
            if run.text in {"正常斜体", "正常粗体", "正常粗斜体"}
        }
        self.assertEqual(set(formatted_runs), {"正常斜体", "正常粗体", "正常粗斜体"})
        self.assertTrue(formatted_runs["正常斜体"].italic)
        self.assertFalse(bool(formatted_runs["正常斜体"].bold))
        self.assertTrue(formatted_runs["正常粗体"].bold)
        self.assertFalse(bool(formatted_runs["正常粗体"].italic))
        self.assertTrue(formatted_runs["正常粗斜体"].bold)
        self.assertTrue(formatted_runs["正常粗斜体"].italic)

    def test_markdown_table_keeps_intraword_underscores_without_emphasis(self):
        identifiers = [
            "payment_instance_id",
            "dispute_amount_band",
            "manual_review_required",
            "audit_log_summary",
            "API_SERVER_KEY",
            "main_chart_type",
            "matter_id",
            "foo__bar__baz",
            "rule_2026_version",
            "合规_风险_等级",
        ]
        for identifier in identifiers:
            self.assertFalse(
                contains_markdown_formatting(identifier),
                f"技术标识 {identifier} 不应触发表格 Markdown 格式分派",
            )
        for formatted in ("_正常斜体_", "__正常粗体__", "___正常粗斜体___"):
            self.assertTrue(contains_markdown_formatting(formatted))

        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            markdown = temp_dir / "intraword-underscore-table.md"
            output = temp_dir / "intraword-underscore-table.docx"
            markdown.write_text(
                "# 表格下划线回归\n\n"
                "| 字段 | 格式样例 |\n"
                "| --- | --- |\n"
                + "".join(
                    f"| {identifier} | _正常斜体_ / __正常粗体__ / ___正常粗斜体___ |\n"
                    for identifier in identifiers
                ),
                encoding="utf-8",
            )
            config = md2word.get_preset("book-publish")
            md2word.set_config(config)
            md2word.create_word_document(str(markdown), str(output), config=config)

            table = Document(output).tables[0]
            self.assertEqual(
                [row.cells[0].text for row in table.rows[1:]],
                identifiers,
            )
            for row in table.rows[1:]:
                identifier = row.cells[0].text
                identifier_runs = [
                    run
                    for paragraph in row.cells[0].paragraphs
                    for run in paragraph.runs
                    if identifier in run.text
                ]
                self.assertEqual(len(identifier_runs), 1)
                self.assertFalse(bool(identifier_runs[0].italic))
                self.assertFalse(bool(identifier_runs[0].bold))
                self.assertIsNone(identifier_runs[0]._r.rPr.find(qn("w:i")))

                formatted_runs = {
                    run.text: run
                    for paragraph in row.cells[1].paragraphs
                    for run in paragraph.runs
                    if run.text in {"正常斜体", "正常粗体", "正常粗斜体"}
                }
                self.assertEqual(
                    set(formatted_runs), {"正常斜体", "正常粗体", "正常粗斜体"}
                )
                self.assertTrue(formatted_runs["正常斜体"].italic)
                self.assertTrue(formatted_runs["正常粗体"].bold)
                self.assertTrue(formatted_runs["正常粗斜体"].bold)
                self.assertTrue(formatted_runs["正常粗斜体"].italic)

    def test_code_block_keeps_internal_rhythm_and_adds_configured_outer_spacing(self):
        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            markdown = temp_dir / "code-spacing.md"
            output = temp_dir / "code-spacing.docx"
            markdown.write_text(
                "```text\n"
                "first_line\n"
                "middle_line\n"
                "last_line\n"
                "```\n",
                encoding="utf-8",
            )
            config = md2word.get_preset("book-publish")
            md2word.set_config(config)
            md2word.create_word_document(str(markdown), str(output), config=config)

            document = Document(output)
            self.assertEqual(len(document.tables), 0)
            paragraphs = {
                paragraph.text: paragraph
                for paragraph in document.paragraphs
                if paragraph.text in {"first_line", "middle_line", "last_line"}
            }
            self.assertEqual(set(paragraphs), {"first_line", "middle_line", "last_line"})
            first, middle, last = (paragraphs[name] for name in ("first_line", "middle_line", "last_line"))
            self.assertEqual(first.paragraph_format.space_before.pt, 6)
            self.assertEqual(first.paragraph_format.space_after.pt, 0)
            self.assertEqual(middle.paragraph_format.space_before.pt, 0)
            self.assertEqual(middle.paragraph_format.space_after.pt, 0)
            self.assertEqual(last.paragraph_format.space_before.pt, 0)
            self.assertEqual(last.paragraph_format.space_after.pt, 6)
            self.assertEqual(first.paragraph_format.line_spacing, 1.2)
            self.assertEqual(first.runs[0].font.size.pt, 9)
            code_fonts = first.runs[0]._element.rPr.rFonts
            self.assertEqual(code_fonts.get(qn("w:ascii")), "Courier New")
            shading = first._p.pPr.find(qn("w:shd"))
            self.assertEqual(shading.get(qn("w:fill")), "F5F5F5")

    def test_six_long_header_columns_fit_usable_page_width(self):
        config = md2word.get_preset("book-publish")
        min_needed_cm = [2.76, 2.76, 2.76, 2.76, 3.40, 3.40]
        cell_lengths = {
            0: [12, 18, 20],
            1: [12, 16, 22],
            2: [12, 20, 24],
            3: [12, 18, 26],
            4: [16, 24, 30],
            5: [16, 22, 28],
        }

        widths = _calc_column_widths(
            cell_lengths,
            6,
            config,
            min_needed_cm=min_needed_cm,
        )
        usable_cm = (
            config.get("page.width")
            - config.get("page.margin_left")
            - config.get("page.margin_right")
        )

        self.assertLessEqual(sum(widths), usable_cm + 1e-9)
        self.assertAlmostEqual(sum(widths), usable_cm, places=6)
        self.assertTrue(all(width >= 1.2 for width in widths))

    def test_markdown_table_ooxml_widths_share_one_fixed_budget(self):
        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            markdown = temp_dir / "wide-table.md"
            output = temp_dir / "wide-table.docx"
            markdown.write_text(
                "# 宽表回归\n\n"
                "| 适用业务类型 | 输入材料要求 | 事实提取方法 | 法律检索策略 | 风险分级与处置 | 输出成果与复核 |\n"
                "| --- | --- | --- | --- | --- | --- |\n"
                "| 合同审查 | 合同及附件 | 逐项抽取事实 | 法规案例并行 | 高中低三级风险 | 修订稿与审查意见 |\n",
                encoding="utf-8",
            )
            config = md2word.get_preset("book-publish")
            md2word.set_config(config)

            md2word.create_word_document(str(markdown), str(output), config=config)

            document = Document(output)
            table = document.tables[0]
            tbl_width = int(table._tbl.tblPr.find(qn("w:tblW")).get(qn("w:w")))
            grid_widths = [
                int(grid_col.get(qn("w:w")))
                for grid_col in table._tbl.tblGrid.findall(qn("w:gridCol"))
            ]
            usable_twips = int(
                (
                    config.get("page.width")
                    - config.get("page.margin_left")
                    - config.get("page.margin_right")
                )
                * 1440
                / 2.54
            )

            self.assertEqual(table._tbl.tblPr.find(qn("w:tblLayout")).get(qn("w:type")), "fixed")
            self.assertLessEqual(sum(grid_widths), usable_twips)
            self.assertEqual(tbl_width, sum(grid_widths))
            for row in table.rows:
                cell_widths = [
                    int(cell._tc.tcPr.find(qn("w:tcW")).get(qn("w:w")))
                    for cell in row.cells
                ]
                self.assertEqual(cell_widths, grid_widths)

    def test_plain_markdown_table_caption_is_centered_without_indent(self):
        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            markdown = temp_dir / "table-caption.md"
            output = temp_dir / "table-caption.docx"
            markdown.write_text(
                "# 表题回归\n\n"
                "**表 10-5：鉴定式案例分析步骤**\n\n"
                "| 步骤 | 说明 |\n| --- | --- |\n| 一 | 识别请求权基础 |\n\n"
                '<div align="center">**表10-6：显式居中兼容**</div>\n\n'
                '<div align="center">普通居中文字</div>\n',
                encoding="utf-8",
            )
            config = md2word.get_preset("book-publish")
            md2word.set_config(config)

            md2word.create_word_document(str(markdown), str(output), config=config)

            document = Document(output)
            caption = next(
                paragraph
                for paragraph in document.paragraphs
                if paragraph.text.startswith("表 10-5：")
            )
            self.assertEqual(caption.alignment, WD_PARAGRAPH_ALIGNMENT.CENTER)
            self.assertEqual(caption.paragraph_format.first_line_indent.pt, 0)
            self.assertEqual(caption.paragraph_format.left_indent.pt, 0)
            self.assertTrue(any(run.bold for run in caption.runs))
            self.assertEqual(caption.runs[0].font.size.pt, 12)

            explicit_caption = next(
                paragraph
                for paragraph in document.paragraphs
                if paragraph.text.startswith("表10-6：")
            )
            self.assertEqual(
                explicit_caption.alignment, WD_PARAGRAPH_ALIGNMENT.CENTER
            )
            self.assertEqual(
                explicit_caption.paragraph_format.first_line_indent.pt, 0
            )
            self.assertEqual(explicit_caption.paragraph_format.left_indent.pt, 0)
            self.assertTrue(any(run.bold for run in explicit_caption.runs))
            self.assertEqual(explicit_caption.runs[0].font.size.pt, 12)

            generic_centered = next(
                paragraph
                for paragraph in document.paragraphs
                if paragraph.text == "普通居中文字"
            )
            self.assertEqual(
                generic_centered.alignment, WD_PARAGRAPH_ALIGNMENT.CENTER
            )
            self.assertEqual(
                generic_centered.paragraph_format.first_line_indent.pt, 24
            )

    def test_quote_and_code_presets_share_background_color(self):
        for preset_name in ("book-publish", "legal", "report"):
            preset = md2word.get_preset(preset_name)
            self.assertEqual(
                preset.get("quote.background_color"),
                preset.get("code_block.content.background_color"),
                f"{preset_name} 的引用框与代码框必须使用完全相同的背景色 token",
            )
            self.assertEqual(preset.get("quote.background_color"), "#F5F5F5")

    def test_report_quote_and_code_share_paragraph_shading(self):
        from docx.blkcntnr import BlockItemContainer
        from docx.oxml import OxmlElement

        self.addCleanup(md2word.set_config, md2word.get_config())
        md2word.set_config(md2word.get_preset("report"))
        body = BlockItemContainer(OxmlElement("w:body"), None)
        md2word.add_quote(body, "引用正文")
        md2word.add_code_block(body, ["code_one", "code_two"], "")
        self.assertEqual([p.text for p in body.paragraphs], ["引用正文", "code_one", "code_two"])
        for paragraph in body.paragraphs:
            with self.subTest(text=paragraph.text):
                shading = paragraph._p.find(f"{qn('w:pPr')}/{qn('w:shd')}")
                self.assertIsNotNone(shading, f"{paragraph.text} 缺少段落底纹")
                self.assertEqual(shading.get(qn("w:fill")), "F5F5F5")

    def test_quote_callouts_share_one_full_width_paragraph_style_without_tables(self):
        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            markdown = HERE / "fixtures" / "quote-callout.md"
            output = temp_dir / "quote-callout.docx"
            config = md2word.get_preset("book-publish")
            md2word.set_config(config)

            md2word.create_word_document(str(markdown), str(output), config=config)

            with zipfile.ZipFile(output) as archive:
                document_root = ET.fromstring(archive.read("word/document.xml"))
                document_xml = archive.read("word/document.xml").decode("utf-8")
                footnotes_root = ET.fromstring(archive.read("word/footnotes.xml"))

            self.assertNotIn("[^guide]", document_xml)
            references = list(document_root.iter(qn("w:footnoteReference")))
            self.assertEqual(len(references), 1)
            positive_footnote_texts = [
                "".join(node.text or "" for node in footnote.iter(qn("w:t"))).strip()
                for footnote in footnotes_root.iter(qn("w:footnote"))
                if int(footnote.get(qn("w:id"))) > 0
            ]
            self.assertEqual(positive_footnote_texts, ["导读脚注定义。"])

            document = Document(output)
            self.assertEqual(len(document.tables), 0, "引用块不得再产生 Word 表格或网格线")
            self.assertEqual(len(list(document_root.iter(qn("w:tbl")))), 0)
            exact_six_point_blank_paragraphs = []
            for paragraph in document.paragraphs:
                spacing = paragraph._p.find(f"{qn('w:pPr')}/{qn('w:spacing')}")
                if (
                    not paragraph.text
                    and spacing is not None
                    and spacing.get(qn("w:line")) == "120"
                    and spacing.get(qn("w:lineRule")) == "exact"
                ):
                    exact_six_point_blank_paragraphs.append(paragraph)
            self.assertEqual(
                len(exact_six_point_blank_paragraphs),
                2,
                "案例的两处内部空行各生成一个 exact 6pt 灰底 spacer；连续空行折叠",
            )
            guide = next(
                paragraph
                for paragraph in document.paragraphs
                if paragraph.text.startswith("本章导读")
            )
            case_paragraphs = [
                paragraph
                for paragraph in document.paragraphs
                if paragraph.text.startswith(("案例：", "第一段说明", "第二段说明"))
            ]
            self.assertEqual(len(case_paragraphs), 3)

            quote_paragraphs = []
            for paragraph in document.paragraphs:
                p_pr = paragraph._p.pPr
                if p_pr is None:
                    continue
                shading = p_pr.find(qn("w:shd"))
                borders = p_pr.find(qn("w:pBdr"))
                if (
                    shading is not None
                    and shading.get(qn("w:fill")) == "F5F5F5"
                    and borders is not None
                    and all(
                        border.get(qn("w:color")) == "F5F5F5"
                        for border in borders
                    )
                ):
                    quote_paragraphs.append(paragraph)
            self.assertEqual(len(quote_paragraphs), 6)
            case_group = quote_paragraphs[1:]
            self.assertEqual(
                [paragraph.text for paragraph in case_group],
                [
                    "案例：统一引用框",
                    "",
                    "第一段说明案例背景，并保留关键判断。",
                    "",
                    "第二段说明处理结果。",
                ],
            )
            for current, following in zip(case_group, case_group[1:]):
                self.assertIs(
                    current._p.getnext(),
                    following._p,
                    "案例从首段到末段必须由连续的 shaded paragraphs 构成",
                )
            self.assertEqual(
                [paragraph._p for paragraph in case_group if not paragraph.text],
                [paragraph._p for paragraph in exact_six_point_blank_paragraphs],
            )

            style_snapshots = []
            quote_groups = [[guide], case_group]
            for group in quote_groups:
                for index, paragraph in enumerate(group):
                    p_pr = paragraph._p.pPr
                    p_pr_tags = [child.tag.rsplit("}", 1)[-1] for child in p_pr]
                    self.assertLess(p_pr_tags.index("pBdr"), p_pr_tags.index("shd"))
                    self.assertLess(p_pr_tags.index("shd"), p_pr_tags.index("spacing"))
                    self.assertLess(p_pr_tags.index("spacing"), p_pr_tags.index("ind"))
                    shading = p_pr.find(qn("w:shd"))
                    self.assertEqual(shading.get(qn("w:fill")), "F5F5F5")
                    borders = p_pr.find(qn("w:pBdr"))
                    self.assertIsNotNone(borders)
                    border_snapshot = {
                        child.tag.rsplit("}", 1)[-1]: (
                            child.get(qn("w:val")),
                            child.get(qn("w:sz")),
                            child.get(qn("w:space")),
                            child.get(qn("w:color")),
                        )
                        for child in borders
                    }
                    expected_edges = {
                        "left": ("single", "2", "6", "F5F5F5"),
                        "right": ("single", "2", "6", "F5F5F5"),
                    }
                    if index == 0:
                        expected_edges["top"] = ("single", "2", "5", "F5F5F5")
                    if index == len(group) - 1:
                        expected_edges["bottom"] = ("single", "2", "5", "F5F5F5")
                    self.assertEqual(
                        border_snapshot,
                        expected_edges,
                        "首段独占 top、末段独占 bottom，中段不得重复累计垂直 padding",
                    )
                    indent = p_pr.find(qn("w:ind"))
                    self.assertIsNone(indent.get(qn("w:left")))
                    self.assertIsNone(indent.get(qn("w:right")))
                    self.assertEqual(paragraph.paragraph_format.first_line_indent.pt, 0)
                    spacing = p_pr.find(qn("w:spacing"))
                    if paragraph.text:
                        self.assertEqual(spacing.get(qn("w:line")), "360")
                        self.assertEqual(spacing.get(qn("w:lineRule")), "auto")
                        self.assertEqual(paragraph.paragraph_format.line_spacing, 1.5)
                        self.assertEqual(paragraph.alignment, WD_PARAGRAPH_ALIGNMENT.JUSTIFY)
                    else:
                        self.assertEqual(spacing.get(qn("w:before")), "0")
                        self.assertEqual(spacing.get(qn("w:after")), "0")
                        self.assertEqual(spacing.get(qn("w:line")), "120")
                        self.assertEqual(spacing.get(qn("w:lineRule")), "exact")
                        self.assertNotIn("top", border_snapshot)
                        self.assertNotIn("bottom", border_snapshot)
                    for run in paragraph.runs:
                        if run.text:
                            self.assertEqual(run.font.size.pt, 12)
                    style_snapshots.append(shading.get(qn("w:fill")))

            self.assertEqual(set(style_snapshots), {"F5F5F5"})
            self.assertTrue(any(run.text == "本章导读" and run.bold for run in guide.runs))
            self.assertTrue(any(run.text == "案例：统一引用框" and run.bold for run in case_paragraphs[0].runs))
            self.assertTrue(any(run.text == "关键判断" and run.bold for run in case_paragraphs[1].runs))
            self.assertEqual(len(case_paragraphs), 3)
            self.assertEqual(guide.paragraph_format.space_before.pt, 6)
            self.assertEqual(guide.paragraph_format.space_after.pt, 6)
            self.assertEqual(case_group[0].paragraph_format.space_before.pt, 6)
            self.assertEqual(case_group[-1].paragraph_format.space_after.pt, 6)
            for paragraph in case_group[1:-1]:
                self.assertEqual(paragraph.paragraph_format.space_before.pt, 0)
                self.assertEqual(paragraph.paragraph_format.space_after.pt, 0)
            self.assertEqual(case_group[0].paragraph_format.space_after.pt, 0)
            self.assertEqual(case_group[-1].paragraph_format.space_before.pt, 0)

            ordinary = next(
                paragraph for paragraph in document.paragraphs
                if paragraph.text == "案例后的普通正文。"
            )
            self.assertEqual(ordinary.paragraph_format.first_line_indent.pt, 24)
            self.assertEqual(ordinary.paragraph_format.line_spacing, 1.5)
            self.assertEqual(ordinary.runs[0].font.size.pt, 12)

    def test_quote_list_keeps_marker_and_footnote_inside_callout(self):
        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            markdown = temp_dir / "quote-footnote-list.md"
            output = temp_dir / "quote-footnote-list.docx"
            markdown.write_text(
                "# 引用块脚注与列表回归\n\n"
                "> **本章导读**：三个开源项目。[^chapter-skills]\n"
                "> - 重点条目\n\n"
                "[^chapter-skills]: 项目甲、项目乙与项目丙。\n",
                encoding="utf-8",
            )
            config = md2word.get_preset("book-publish")
            md2word.set_config(config)

            md2word.create_word_document(str(markdown), str(output), config=config)

            with zipfile.ZipFile(output) as archive:
                document_xml = archive.read("word/document.xml").decode("utf-8")
                footnotes_root = ET.fromstring(archive.read("word/footnotes.xml"))
            self.assertNotIn("[^chapter-skills]", document_xml)
            positive_footnote_texts = [
                "".join(node.text or "" for node in footnote.iter(qn("w:t"))).strip()
                for footnote in footnotes_root.iter(qn("w:footnote"))
                if int(footnote.get(qn("w:id"))) > 0
            ]
            self.assertEqual(positive_footnote_texts, ["项目甲、项目乙与项目丙。"])

            document = Document(output)
            self.assertEqual(len(document.tables), 0)
            paragraphs = [
                paragraph
                for paragraph in document.paragraphs
                if paragraph.text.startswith(("本章导读", "    •"))
            ]
            self.assertEqual(len(paragraphs), 2)
            self.assertTrue(
                any(run.text == "本章导读" and run.bold for run in paragraphs[0].runs)
            )
            self.assertIn("•", paragraphs[1].text)
            self.assertEqual(paragraphs[1].paragraph_format.first_line_indent.pt, 0)

    def test_legacy_quote_cell_margin_maps_to_paragraph_padding(self):
        self.assertEqual(
            md2word._quote_padding_pt(
                {"cell_margin": {"top": 80, "bottom": 120, "left": 140, "right": 160}}
            ),
            {"top": 4.0, "bottom": 6.0, "left": 7.0, "right": 8.0},
        )
        self.assertEqual(
            md2word._quote_padding_pt(
                {
                    "padding": {"top": 3, "bottom": 4, "left": 5, "right": 6},
                    "cell_margin": {"top": 200, "bottom": 200, "left": 200, "right": 200},
                }
            ),
            {"top": 3.0, "bottom": 4.0, "left": 5.0, "right": 6.0},
            "新 padding 必须优先于 v1.3.0 cell_margin 兼容映射",
        )

    def test_data_tables_own_exact_space_after_and_leave_following_content_unchanged(self):
        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            markdown = temp_dir / "table-space-after.md"
            output = temp_dir / "table-space-after.docx"
            image_path = temp_dir / "pixel.png"
            Image.new("RGB", (2, 2), "white").save(image_path)
            markdown.write_text(
                "# 表后留白回归\n\n"
                "| 项目 | 内容 |\n| --- | --- |\n| A | Markdown 表 |\n\n"
                "Markdown 表后的正文。\n\n"
                "<table><tr><th>项目</th><th>内容</th></tr>"
                "<tr><td>B</td><td>HTML 表</td></tr></table>\n\n"
                "HTML 表后的正文。\n\n"
                "![示例图](pixel.png)\n\n"
                "**图 1-1：图注链路保持原样**\n\n"
                "图后的正文。\n",
                encoding="utf-8",
            )
            config = md2word.get_preset("book-publish")
            md2word.set_config(config)
            md2word.create_word_document(str(markdown), str(output), config=config)

            document = Document(output)
            self.assertEqual(len(document.tables), 2)
            body_children = list(document._element.body)
            table_indexes = [
                index for index, child in enumerate(body_children) if child.tag == qn("w:tbl")
            ]
            self.assertEqual(len(table_indexes), 2)
            for table_index in table_indexes:
                spacer = body_children[table_index + 1]
                self.assertEqual(spacer.tag, qn("w:p"))
                self.assertEqual("".join(node.text or "" for node in spacer.iter(qn("w:t"))), "")
                spacing = spacer.find(f"{qn('w:pPr')}/{qn('w:spacing')}")
                self.assertEqual(spacing.get(qn("w:before")), "0")
                self.assertEqual(spacing.get(qn("w:after")), "0")
                self.assertEqual(spacing.get(qn("w:line")), "120")
                self.assertEqual(spacing.get(qn("w:lineRule")), "exact")

                following = body_children[table_index + 2]
                following_text = "".join(
                    node.text or "" for node in following.iter(qn("w:t"))
                )
                self.assertIn("表后的正文", following_text)
                following_spacing = following.find(f"{qn('w:pPr')}/{qn('w:spacing')}")
                self.assertEqual(following_spacing.get(qn("w:before")), "0")
                self.assertEqual(following_spacing.get(qn("w:after")), "0")
                self.assertEqual(following_spacing.get(qn("w:line")), "360")
                self.assertEqual(following_spacing.get(qn("w:lineRule")), "auto")

            caption = next(
                paragraph
                for paragraph in document.paragraphs
                if paragraph.text.startswith("图 1-1：")
            )
            self.assertEqual(caption.paragraph_format.space_before.pt, 3)
            self.assertEqual(caption.paragraph_format.space_after.pt, 8)
            self.assertEqual(caption.paragraph_format.line_spacing, 1.2)
            caption_index = body_children.index(caption._p)
            previous = body_children[caption_index - 1]
            self.assertTrue(
                any(node.tag == qn("w:drawing") for node in previous.iter()),
                "图片与图注之间不得插入数据表专用 exact spacer",
            )

    def test_cjk_ascii_quotes_convert_but_english_apostrophes_survive(self):
        converted = convert_quotes_to_chinese("标注'需律师现场确认'，don't、O'Brien 与 API's 保留。")
        self.assertIn("‘需律师现场确认’", converted)
        self.assertIn("don't", converted)
        self.assertIn("O'Brien", converted)
        self.assertIn("API's", converted)

    def test_footnote_inline_markers_become_word_properties(self):
        xml = _footnote_text_to_runs_xml("*模型概览* 与 **重点**，命令 `book-gate verify`")
        self.assertNotIn("*模型概览*", xml)
        self.assertNotIn("**重点**", xml)
        self.assertNotIn("`book-gate verify`", xml)
        self.assertIn("<w:i/>", xml)
        self.assertIn("<w:b/>", xml)
        self.assertIn('w:ascii="Consolas"', xml)

    def test_injected_footnotes_xml_has_no_literal_markdown(self):
        with TemporaryDirectory() as temp:
            docx_path = Path(temp) / "footnotes.docx"
            Document().save(docx_path)
            _inject_footnotes_into_docx(
                str(docx_path),
                [(1, "*模型概览*"), (2, "**需律师确认**"), (3, "`Skill`")],
            )
            with zipfile.ZipFile(docx_path) as archive:
                xml = archive.read("word/footnotes.xml").decode("utf-8")
            self.assertNotIn("*模型概览*", xml)
            self.assertNotIn("**需律师确认**", xml)
            self.assertNotIn("`Skill`", xml)
            self.assertIn("<w:i/>", xml)
            self.assertIn("<w:b/>", xml)

    def test_endnotes_path_also_removes_markdown_markers(self):
        document = Document()
        manager = FootnoteManager(mode="endnote")
        manager.refs = [(1, "*模型概览* 与 **重点**，命令 `Skill`")]
        manager.append_endnotes_section(document)
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)
        self.assertIn("模型概览 与 重点，命令 Skill", text)
        self.assertNotIn("*", text)
        self.assertNotIn("`", text)

    def test_inline_code_markers_are_not_reinterpreted_as_emphasis(self):
        config = md2word.get_preset("book-publish")
        md2word.set_config(config)
        paragraph = Document().add_paragraph()
        parse_text_formatting(
            paragraph,
            "关键词检索（如 `law_keyword`）、语义 / 向量检索（如 `case_vector`）、"
            "精确详情（如 `law_detail`、`case_detail`），运算标识 `op*one` 与 `op*two`，"
            "另有 _下划线斜体_ 和 *星号斜体*。",
        )

        self.assertNotIn("`", paragraph.text)
        self.assertIn("law_keyword", paragraph.text)
        self.assertIn("case_vector", paragraph.text)
        self.assertIn("law_detail", paragraph.text)
        self.assertIn("case_detail", paragraph.text)

        code_names = {
            "law_keyword",
            "case_vector",
            "law_detail",
            "case_detail",
            "op*one",
            "op*two",
        }
        code_runs = [run for run in paragraph.runs if run.text in code_names]
        self.assertEqual({run.text for run in code_runs}, code_names)
        for run in code_runs:
            self.assertFalse(bool(run.italic))
            self.assertEqual(run.font.name, "Courier New")

        italic_runs = {
            run.text: run for run in paragraph.runs if run.text in {"下划线斜体", "星号斜体"}
        }
        self.assertEqual(set(italic_runs), {"下划线斜体", "星号斜体"})
        self.assertTrue(all(run.italic for run in italic_runs.values()))

    def test_repeated_footnote_label_creates_distinct_word_footnotes(self):
        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            markdown = temp_dir / "repeated-footnote.md"
            output = temp_dir / "repeated-footnote.docx"
            markdown.write_text(
                "# 重复脚注\n\n第一次[^same]，第二次[^same]。\n\n[^same]: 相同脚注文本\n",
                encoding="utf-8",
            )
            config = md2word.get_preset("book-publish")
            md2word.set_config(config)

            md2word.create_word_document(str(markdown), str(output), config=config)

            with zipfile.ZipFile(output) as archive:
                document_root = ET.fromstring(archive.read("word/document.xml"))
                footnotes_root = ET.fromstring(archive.read("word/footnotes.xml"))
            reference_ids = [
                node.get(qn("w:id"))
                for node in document_root.iter(qn("w:footnoteReference"))
            ]
            footnotes = [
                node
                for node in footnotes_root.iter(qn("w:footnote"))
                if int(node.get(qn("w:id"))) > 0
            ]
            footnote_texts = [
                "".join(node.text or "" for node in footnote.iter(qn("w:t"))).strip()
                for footnote in footnotes
            ]
            self.assertEqual(len(reference_ids), 2)
            self.assertEqual(len(set(reference_ids)), 2, "每次原生脚注引用必须使用独立 w:id")
            self.assertEqual(len(footnotes), 2)
            self.assertEqual(footnote_texts, ["相同脚注文本", "相同脚注文本"])

    def test_adjacent_footnote_references_get_one_superscript_nbsp_separator(self):
        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            markdown = temp_dir / "adjacent-footnotes.md"
            output = temp_dir / "adjacent-footnotes.docx"
            markdown.write_text(
                "# 相邻脚注\n\n"
                "相邻[^a][^b]；空格[^a] [^b]；逗号[^a]，[^b]；顿号[^a]、[^b]。\n\n"
                "[^a]: 脚注甲\n[^b]: 脚注乙\n",
                encoding="utf-8",
            )
            config = md2word.get_preset("book-publish")
            md2word.set_config(config)

            md2word.create_word_document(str(markdown), str(output), config=config)

            with zipfile.ZipFile(output) as archive:
                document_root = ET.fromstring(archive.read("word/document.xml"))
            nbsp_runs = []
            reference_paragraph_tokens = None
            for paragraph in document_root.iter(qn("w:p")):
                tokens = []
                reference_count = 0
                for run in paragraph.findall(qn("w:r")):
                    reference = run.find(qn("w:footnoteReference"))
                    if reference is not None:
                        tokens.append(("reference", reference.get(qn("w:id")), run))
                        reference_count += 1
                        continue
                    text = "".join(node.text or "" for node in run.iter(qn("w:t")))
                    if text:
                        tokens.append(("text", text, run))
                    if text == "\u00a0":
                        nbsp_runs.append(run)
                if reference_count == 8:
                    reference_paragraph_tokens = tokens

            self.assertEqual(len(nbsp_runs), 1, "只有源码直接相邻的脚注引用需要 NBSP")
            self.assertIsNotNone(reference_paragraph_tokens)
            nbsp_index = next(
                index
                for index, token in enumerate(reference_paragraph_tokens)
                if token[0] == "text" and token[1] == "\u00a0"
            )
            self.assertEqual(reference_paragraph_tokens[nbsp_index - 1][0], "reference")
            self.assertEqual(reference_paragraph_tokens[nbsp_index + 1][0], "reference")
            run_properties = nbsp_runs[0].find(qn("w:rPr"))
            self.assertEqual(
                run_properties.find(qn("w:vertAlign")).get(qn("w:val")), "superscript"
            )
            self.assertEqual(run_properties.find(qn("w:sz")).get(qn("w:val")), "18")

    def test_positive_footnote_paragraphs_have_compact_explicit_spacing(self):
        with TemporaryDirectory() as temp:
            docx_path = Path(temp) / "footnote-spacing.docx"
            Document().save(docx_path)
            _inject_footnotes_into_docx(
                str(docx_path), [(1, "第一条脚注"), (2, "第二条脚注")]
            )

            with zipfile.ZipFile(docx_path) as archive:
                footnotes_root = ET.fromstring(archive.read("word/footnotes.xml"))
            positive_footnotes = [
                node
                for node in footnotes_root.iter(qn("w:footnote"))
                if int(node.get(qn("w:id"))) > 0
            ]
            self.assertEqual(len(positive_footnotes), 2)
            for footnote in positive_footnotes:
                paragraph = footnote.find(qn("w:p"))
                spacing = paragraph.find(f"{qn('w:pPr')}/{qn('w:spacing')}")
                self.assertIsNotNone(spacing)
                self.assertEqual(spacing.get(qn("w:before")), "0")
                self.assertEqual(spacing.get(qn("w:after")), "0")
                self.assertEqual(spacing.get(qn("w:line")), "240")
                self.assertEqual(spacing.get(qn("w:lineRule")), "auto")

    def test_repeated_endnote_label_reuses_one_number_and_definition(self):
        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            markdown = temp_dir / "repeated-endnote.md"
            output = temp_dir / "repeated-endnote.docx"
            markdown.write_text(
                "# 重复尾注\n\n第一次[^same]，第二次[^same]。\n\n[^same]: 相同尾注文本\n",
                encoding="utf-8",
            )
            config = md2word.get_preset("book-publish")
            md2word.set_config(config)

            md2word.create_word_document(
                str(markdown), str(output), config=config, notes_mode="endnote"
            )

            document = Document(output)
            paragraph_texts = [paragraph.text for paragraph in document.paragraphs]
            self.assertIn("第一次1，第二次1。", paragraph_texts)
            self.assertEqual(paragraph_texts.count("[1] 相同尾注文本"), 1)

    def test_external_image_download_function_exists(self):
        # 外链图片下载保持默认启用（原行为），download_external_image 可被直接调用
        self.assertTrue(callable(md2word.download_external_image))
        self.assertFalse(hasattr(md2word, "ALLOW_REMOTE_IMAGES"), "外链图片下载开关已移除，保持默认下载")

    def test_book_mode_keeps_in_chapter_hr_and_only_breaks_between_chapters(self):
        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            chapter_one = temp_dir / "ch01.md"
            chapter_two = temp_dir / "ch02.md"
            output = temp_dir / "book.docx"
            chapter_one.write_text(
                "# 第一章\n\n正文一[^note]\n\n---\n\n章内分隔线后的正文。\n\n[^note]: 第一章脚注\n",
                encoding="utf-8",
            )
            chapter_two.write_text(
                "# 第二章\n\n正文二[^note]\n\n[^note]: 第二章脚注\n",
                encoding="utf-8",
            )
            config = md2word.get_preset("book-publish")
            md2word.set_config(config)

            md2word.create_book([str(chapter_one), str(chapter_two)], str(output), config)

            document = Document(output)
            self.assertEqual(len(document.sections), 2, "两章合并应恰好产生两个 section")
            self.assertEqual(
                sum(_is_border_rule_paragraph(paragraph) for paragraph in document.paragraphs),
                1,
                "第一章内的 Markdown 水平线应保留（段落底边框渲染）",
            )
            for section in document.sections:
                footnote_properties = section._sectPr.find(qn("w:footnotePr"))
                self.assertIsNotNone(footnote_properties)
                restart = footnote_properties.find(qn("w:numRestart"))
                self.assertEqual(restart.get(qn("w:val")), "eachSec")
            self.assertIn("法律 AI Skill 实战", document.sections[0].header.paragraphs[0].text)
            self.assertTrue(document.sections[1].header.is_linked_to_previous)
            with zipfile.ZipFile(output) as archive:
                document_xml = archive.read("word/document.xml").decode("utf-8")
                settings_xml = archive.read("word/settings.xml").decode("utf-8")
            self.assertIn('TOC \\o "1-3" \\h \\z \\u', document_xml)
            self.assertIn("<w:updateFields", settings_xml)

    def test_book_mode_resolves_each_chapters_local_image_paths_before_merge(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            chapter_a_dir = root / "chapters" / "a"
            chapter_b_dir = root / "chapters" / "b"
            figures_dir = root / "figures"
            assets_dir = chapter_b_dir / "assets"
            for directory in (chapter_a_dir, chapter_b_dir, figures_dir, assets_dir):
                directory.mkdir(parents=True, exist_ok=True)

            image_paths = {
                "shared": figures_dir / "shared image.png",
                "same_dir": chapter_a_dir / "local.png",
                "subdir": assets_dir / "子 图.png",
                "html": chapter_b_dir / "html local.png",
            }
            for index, image_path in enumerate(image_paths.values(), start=1):
                Image.new("RGB", (12, 12), (index * 40, 80, 120)).save(image_path)

            chapter_one = chapter_a_dir / "ch01.md"
            chapter_two = chapter_b_dir / "ch02.md"
            chapter_one.write_text(
                "# 第一章\n\n"
                "![共享一](<../../figures/shared image.png> \"共享标题\")\n\n"
                "![同目录](local.png)\n",
                encoding="utf-8",
            )
            chapter_two.write_text(
                "# 第二章\n\n"
                "![共享二](../../figures/shared%20image.png '共享标题二')\n\n"
                "![子目录](<assets/子 图.png>)\n\n"
                "<table>\n"
                "<tr><td><img src=\"html local.png\" width=\"10\"></td></tr>\n"
                "</table>\n",
                encoding="utf-8",
            )

            untouched = (
                "![远程](https://example.com/a%20b.png)\n"
                "![数据](data:image/png;base64,AAAA)\n"
                "![锚点](#figure-one)\n"
                f"![绝对]({image_paths['same_dir']})\n"
                '<img src="https://example.com/remote.png">\n'
                '```markdown\n![代码](local.png)\n<img src="local.png">\n```\n'
            )
            self.assertEqual(
                md2word._rewrite_book_local_image_paths(untouched, chapter_one),
                untouched,
                "远程、data、锚点、绝对路径和围栏代码不得被 --book 重写",
            )

            rewritten_one = md2word._rewrite_book_local_image_paths(
                chapter_one.read_text(encoding="utf-8"), chapter_one
            )
            rewritten_two = md2word._rewrite_book_local_image_paths(
                chapter_two.read_text(encoding="utf-8"), chapter_two
            )
            self.assertIn("shared%20image.png \"共享标题\"", rewritten_one)
            self.assertIn("local.png)", rewritten_one)
            self.assertIn("shared%20image.png '共享标题二'", rewritten_two)
            self.assertIn("%E5%AD%90%20%E5%9B%BE.png", rewritten_two)
            self.assertIn("file://", rewritten_two)
            self.assertIn("html%20local.png", rewritten_two)

            config = md2word.get_preset("book-publish")
            md2word.set_config(config)
            book_output = root / "book.docx"
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                md2word.create_book(
                    [str(chapter_one), str(chapter_two)], str(book_output), config
                )
            conversion_output = stdout.getvalue()
            for warning in (
                "本地图片不存在",
                "图片未能加载",
                "表格图片路径不存在",
            ):
                self.assertNotIn(warning, conversion_output)

            with zipfile.ZipFile(book_output) as archive:
                document_root = ET.fromstring(archive.read("word/document.xml"))
            self.assertEqual(
                len(list(document_root.iter(qn("w:drawing")))),
                5,
                "两个章节的 Markdown/HTML 本地图片都应嵌入整书 DOCX",
            )
            all_text = "".join(
                node.text or "" for node in document_root.iter(qn("w:t"))
            )
            self.assertNotIn("[图片:", all_text)
            self.assertNotIn("图片未能加载", all_text)
            self.assertFalse(Path(f"{book_output}.merged.md").exists())

            single_output = root / "single.docx"
            single_markdown = chapter_a_dir / "single.md"
            single_markdown.write_text(
                "# 单章\n\n![同目录](local.png)\n", encoding="utf-8"
            )
            with redirect_stdout(io.StringIO()):
                md2word.create_word_document(
                    str(single_markdown), str(single_output), config=config
                )
            with zipfile.ZipFile(single_output) as archive:
                single_root = ET.fromstring(archive.read("word/document.xml"))
            self.assertEqual(len(list(single_root.iter(qn("w:drawing")))), 1)
            self.assertEqual(
                single_markdown.read_text(encoding="utf-8"),
                "# 单章\n\n![同目录](local.png)\n",
                "单章转换仍直接按源文件目录解析，不改写输入",
            )

    def test_single_document_first_hr_is_rendered_without_page_break(self):
        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            markdown = temp_dir / "single.md"
            output = temp_dir / "single.docx"
            markdown.write_text(
                "# 单章\n\n首段。\n\n---\n\n第二段。\n\n***\n\n第三段。\n\n___\n\n末段。\n",
                encoding="utf-8",
            )
            config = md2word.get_preset("book-publish")
            md2word.set_config(config)

            md2word.create_word_document(str(markdown), str(output), config=config)

            document = Document(output)
            self.assertEqual(len(document.sections), 1)
            self.assertEqual(
                sum(_is_border_rule_paragraph(paragraph) for paragraph in document.paragraphs),
                3,
                "---、***、___ 都应按 Markdown 语义渲染为水平线（段落底边框）",
            )
            with zipfile.ZipFile(output) as archive:
                document_xml = archive.read("word/document.xml").decode("utf-8")
            self.assertNotIn('<w:br w:type="page"', document_xml)

    def test_hr_defaults_to_border_paragraph_and_fits_text_width(self):
        """水平线默认用段落底边框渲染：无字符残留、自适应栏宽、不会折成两行。"""
        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            markdown = temp_dir / "hr.md"
            output = temp_dir / "hr.docx"
            markdown.write_text(
                "# 标题\n\n第一段。\n\n---\n\n第二段。\n",
                encoding="utf-8",
            )
            for preset_name in ("legal", "report", "book-publish"):
                config = md2word.get_preset(preset_name)
                md2word.set_config(config)
                output = temp_dir / f"hr-{preset_name}.docx"
                md2word.create_word_document(str(markdown), str(output), config=config)

                document = Document(output)
                border_rules = [
                    paragraph
                    for paragraph in document.paragraphs
                    if _is_border_rule_paragraph(paragraph)
                ]
                self.assertEqual(
                    len(border_rules), 1, f"{preset_name}: 应恰好渲染一条底边框水平线"
                )
                rule = border_rules[0]
                self.assertEqual(
                    rule.text, "", f"{preset_name}: border 模式不应残留重复字符"
                )
                bottom = rule._p.pPr.find(qn("w:pBdr")).find(qn("w:bottom"))
                self.assertEqual(bottom.get(qn("w:val")), "single")
                self.assertEqual(bottom.get(qn("w:sz")), "6")
                self.assertEqual(bottom.get(qn("w:color")), "808080")
                # 字符宽度上限校验：即使回退到全角宽度，边框线也不占字符宽度
                from docx.shared import Length

                section = document.sections[0]
                text_width_pt = Length(
                    int(section.page_width - section.left_margin - section.right_margin)
                ).pt
                self.assertGreater(text_width_pt, 0)
                self.assertEqual(
                    sum("─" in paragraph.text for paragraph in document.paragraphs),
                    0,
                    f"{preset_name}: border 模式不应输出 U+2500 字符串",
                )

    def test_hr_character_style_still_supported(self):
        """显式 style=character 时保留旧版重复字符渲染，供旧配置回退。"""
        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            markdown = temp_dir / "hr-char.md"
            output = temp_dir / "hr-char.docx"
            markdown.write_text("# 标题\n\n第一段。\n\n---\n\n第二段。\n", encoding="utf-8")
            config = md2word.get_preset("legal")
            data = config.to_dict()
            hr_overrides = dict(data.get("horizontal_rule") or {})
            hr_overrides["style"] = "character"
            hr_overrides["repeat_count"] = 10
            data["horizontal_rule"] = hr_overrides
            config = md2word.Config(data)
            md2word.set_config(config)

            md2word.create_word_document(str(markdown), str(output), config=config)

            document = Document(output)
            rule_paragraphs = [
                paragraph
                for paragraph in document.paragraphs
                if paragraph.text == "─" * 10
            ]
            self.assertEqual(len(rule_paragraphs), 1, "character 模式应输出重复字符行")
            self.assertFalse(
                any(_is_border_rule_paragraph(paragraph) for paragraph in document.paragraphs),
                "character 模式不应写入段落底边框",
            )

    def test_book_publish_exact_headings_use_native_page_break_before(self):
        with TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            markdown = temp_dir / "heading-pagination.md"
            markdown.write_text(
                "# 分页回归\n\n"
                "普通正文提到动手练习，但不是标题。\n\n"
                "<div align=\"center\">**表1-1：动手练习安排**</div>\n\n"
                "## 本章小结\n\n"
                "小结正文。\n\n"
                "## 本章小结与展望\n\n"
                "近似标题正文。\n\n"
                "## 动手练习\n\n"
                "二级练习正文。\n\n"
                "### 动手练习\n\n"
                "三级练习正文。\n\n"
                "```text\n"
                "## 动手练习\n"
                "```\n",
                encoding="utf-8",
            )

            book_output = temp_dir / "book.docx"
            book_config = md2word.get_preset("book-publish")
            md2word.set_config(book_config)
            md2word.create_word_document(
                str(markdown), str(book_output), config=book_config
            )

            document = Document(book_output)
            target_paragraphs = [
                paragraph
                for paragraph in document.paragraphs
                if paragraph.text in {"本章小结", "动手练习"}
            ]
            self.assertEqual(
                [paragraph.text for paragraph in target_paragraphs],
                ["本章小结", "动手练习", "动手练习"],
            )
            self.assertTrue(
                all(
                    paragraph.paragraph_format.page_break_before is True
                    for paragraph in target_paragraphs
                )
            )

            non_targets = [
                paragraph
                for paragraph in document.paragraphs
                if paragraph.text
                in {
                    "普通正文提到动手练习，但不是标题。",
                    "表1-1：动手练习安排",
                    "本章小结与展望",
                    "## 动手练习",
                }
            ]
            self.assertEqual(len(non_targets), 4)
            self.assertTrue(
                all(
                    not paragraph.paragraph_format.page_break_before
                    for paragraph in non_targets
                )
            )

            summary, h2_practice, h3_practice = target_paragraphs
            for paragraph in (summary, h2_practice):
                self.assertEqual(paragraph.runs[0].font.size.pt, 14)
                self.assertTrue(paragraph.runs[0].bold)
                self.assertEqual(paragraph.paragraph_format.first_line_indent.pt, 24)
                self.assertEqual(paragraph.paragraph_format.space_before.pt, 12)
                self.assertEqual(paragraph.paragraph_format.space_after.pt, 6)
            self.assertEqual(h3_practice.runs[0].font.size.pt, 12)
            self.assertTrue(h3_practice.runs[0].bold)
            self.assertEqual(h3_practice.paragraph_format.first_line_indent.pt, 24)
            self.assertEqual(h3_practice.paragraph_format.space_before.pt, 6)
            self.assertEqual(h3_practice.paragraph_format.space_after.pt, 3)

            with zipfile.ZipFile(book_output) as archive:
                document_root = ET.fromstring(archive.read("word/document.xml"))
            self.assertEqual(
                len(list(document_root.iter(qn("w:pageBreakBefore")))), 3
            )
            self.assertEqual(len(list(document_root.iter(qn("w:sectPr")))), 1)
            self.assertEqual(len(list(document_root.iter(qn("w:br")))), 0)
            self.assertEqual(len(document.sections), 1)
            self.assertEqual(
                [paragraph.text for paragraph in document.paragraphs if not paragraph.text],
                [],
                "标题原生 pageBreakBefore 不得插入额外空段",
            )

            for name, config in (
                ("legal", md2word.get_preset("legal")),
                (
                    "custom-empty",
                    md2word.Config(
                        {
                            **book_config.to_dict(),
                            "pagination": {"page_break_before_headings": []},
                        }
                    ),
                ),
            ):
                output = temp_dir / f"{name}.docx"
                md2word.set_config(config)
                md2word.create_word_document(
                    str(markdown), str(output), config=config
                )
                with zipfile.ZipFile(output) as archive:
                    root = ET.fromstring(archive.read("word/document.xml"))
                self.assertEqual(
                    len(list(root.iter(qn("w:pageBreakBefore")))),
                    0,
                    f"{name} 空列表不得触发标题分页",
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
