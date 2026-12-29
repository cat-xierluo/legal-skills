#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
文本格式化模块
处理文本格式解析、段落格式设置、字体样式应用
"""

import re
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml.shared import OxmlElement
from docx.opc.constants import RELATIONSHIP_TYPE as RT

# 导入配置模块
from config import Config, get_config

# Markdown 行内链接：[显示文本](URL)、[显示文本](URL "title")
# 负向断言排除图片语法 ![alt](path)（图片由 md2word 单独处理）。
LINK_PATTERN = re.compile(r'(?<!!)\[([^\]\n]+)\]\(([^)\s]+)(?:\s+"[^"\n]*")?\)')

# 显示文本本身不含出处的泛化标签：法律/检索类文档的打印稿需要把 URL 印出来，
# 故在这些标签后补记 URL，避免纸质件丢失出处。
# 仅收录"打印稿会丢失出处"的引用型标签；md/json 之类的本地轨迹链接不加，
# 否则 file:// 长路径会把表格撑到不可读。
_GENERIC_LINK_LABELS = {
    '来源页面', '来源', '原文', '链接', '出处', 'link', 'source',
}


# 正文与 Markdown 表格共用同一组行内格式规则。下划线强调要求分隔符
# 位于单词边界；Python 的 ``\w`` 同时覆盖 ASCII 字母数字、中文与下划线，
# 因此技术标识内部的 ``_`` / ``__`` 不会被误当作强调标记。
INLINE_FORMAT_PATTERNS = (
    (r'\*\*\*(.*?)\*\*\*', {'bold': True, 'italic': True}),
    (r'(?<!\w)___(.*?)___(?!\w)', {'bold': True, 'italic': True}),
    (r'\*\*(.*?)\*\*', {'bold': True}),
    (r'(?<!\w)__(.*?)__(?!\w)', {'bold': True}),
    (r'(?<!\*)\*([^*\n]+?)\*(?!\*)', {'italic': True}),
    (r'(?<!\w)_([^_\n]+?)_(?!\w)', {'italic': True}),
    (r'<strong>(.*?)</strong>', {'bold': True}),
    (r'<b>(.*?)</b>', {'bold': True}),
    (r'<em>(.*?)</em>', {'italic': True}),
    (r'<i>(.*?)</i>', {'italic': True}),
    (r'<u>(.*?)</u>', {'underline': True}),
    (r'~~(.*?)~~', {'strikethrough': True}),
    (r'<s>(.*?)</s>', {'strikethrough': True}),
    (r'<del>(.*?)</del>', {'strikethrough': True}),
    (r'<strike>(.*?)</strike>', {'strikethrough': True}),
    (r'`([^`\n]+)`', {'code': True}),
    (r'\$([^$\n]+?)\$', {'math': True}),
)


def contains_inline_formatting(text):
    """返回文本是否包含生产解析器支持的行内格式。"""
    return any(re.search(pattern, text) for pattern, _ in INLINE_FORMAT_PATTERNS)


def convert_quotes_to_chinese(text):
    """将英文引号转换为中文引号（交替状态机版）
    规则：
    - 将直双引号 " 转为中文开/闭引号 " "（交替状态：开→闭→开→闭...）
    - 将直单引号 ' 转为中文开/闭引号 ' '，但保留英文缩写/所有格中的撇号（如 don't, John's）
    - 避免转换代码片段中的引号（由反引号 ` 包裹）
    """
    if not text:
        return text

    original_text = text

    # 若无需要处理的引号，直接返回
    if ('"' not in text) and ("'" not in text):
        return text

    result = []
    i = 0
    in_code = False  # 是否处于 `code` 片段中

    # 交替状态机：0=等待开引号，1=等待闭引号
    double_quote_state = 0
    single_quote_state = 0

    while i < len(text):
        ch = text[i]

        # 处理反引号包裹的代码片段，保持原样
        if ch == '`':
            # 统计连续反引号的数量（支持 ``` 块 及 ` 行内`）
            j = i + 1
            while j < len(text) and text[j] == '`':
                j += 1
            backtick_count = j - i
            result.append('`' * backtick_count)
            in_code = not in_code  # 简化处理：遇到成组反引号时翻转状态
            i = j
            continue

        if in_code:
            # 代码片段内不做引号更换
            result.append(ch)
            i += 1
            continue

        if ch == '"':
            # 使用交替状态机：第一个是开引号，第二个是闭引号，以此类推
            if double_quote_state == 0:
                result.append('\u201c')  # 中文开双引号 "
                double_quote_state = 1  # 下一个是闭引号
            else:
                result.append('\u201d')  # 中文闭双引号 "
                double_quote_state = 0  # 重置，下一个是开引号
            i += 1
            continue

        if ch == "'":
            # 保留英文缩写/所有格中的撇号：字母-撇号-字母
            prev_c = text[i - 1] if i > 0 else ''
            next_c = text[i + 1] if i + 1 < len(text) else ''
            # 只对 ASCII 字母保留撇号（英文缩写/所有格 don't/it's/O'Brien）。
            # 中文 isalpha() 也返回 True，必须 isascii() 限定，否则「中文'中文」
            # 被误判为英文所有格、本该转中文单引号却保留 ASCII 撇号（bug fix）。
            if prev_c.isascii() and prev_c.isalpha() and next_c.isascii() and next_c.isalpha():
                result.append("'")
                i += 1
                continue

            # 使用交替状态机
            if single_quote_state == 0:
                result.append('\u2018')  # 中文开单引号 '
                single_quote_state = 1
            else:
                result.append('\u2019')  # 中文闭单引号 '
                single_quote_state = 0
            i += 1
            continue

        # 其它字符保持
        result.append(ch)
        i += 1

    text = ''.join(result)

    if text != original_text:
        print(f"✅ 引号转换: {original_text} → {text}")

    return text


def _add_plain_text(paragraph, text, title_level, is_quote, note_manager=None):
    """先确定行内样式，再在同一样式内插入注释，避免割裂成对的格式标记。"""
    for part_text, formats in parse_formatted_text(text, INLINE_FORMAT_PATTERNS):
        def write(chunk):
            if chunk:
                run = paragraph.add_run(chunk)
                set_run_format_with_styles(run, formats, title_level=title_level, is_quote=is_quote)

        if note_manager is None or formats.get('code') or '[^' not in part_text:
            write(part_text)
            continue
        from footnote_handler import NOTE_REF_RE
        last = 0
        previous_reference = False
        for marker in NOTE_REF_RE.finditer(part_text):
            note_id = marker.group(1)
            if not note_manager.defs.get(note_id):
                # 悬空引用原样保留，不能无声删掉用户的核对线索。
                continue
            write(part_text[last:marker.start()])
            if previous_reference and marker.start() == last and note_manager.mode == 'footnote':
                note_manager.add_adjacent_reference_separator(paragraph)
            note_manager.add_reference(paragraph, note_id)
            previous_reference = True
            last = marker.end()
        write(part_text[last:])


def add_hyperlink(paragraph, text, url, title_level=0, is_quote=False):
    """写入一个真正的 Word 超链接 run。

    早期版本不识别 Markdown 链接，Word 稿里会留下 `[文字](url)` 的原始标记；
    法律/检索类文档的"出处"字段尤其依赖可点击链接，故在此补上。
    """
    if not url:
        _add_plain_text(paragraph, text, title_level, is_quote)
        return None
    try:
        r_id = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
    except Exception:
        # 关系写入失败（非法 URL 等）时降级为普通文本，保证内容不丢
        _add_plain_text(paragraph, f'{text}（{url}）', title_level, is_quote)
        return None

    hyperlink = OxmlElement('w:hyperlink')
    hyperlink.set(qn('r:id'), r_id)

    new_run = OxmlElement('w:r')
    rPr = OxmlElement('w:rPr')

    color = OxmlElement('w:color')
    color.set(qn('w:val'), '0563C1')
    rPr.append(color)

    underline = OxmlElement('w:u')
    underline.set(qn('w:val'), 'single')
    rPr.append(underline)

    new_run.append(rPr)

    t = OxmlElement('w:t')
    t.set(qn('xml:space'), 'preserve')
    t.text = text
    new_run.append(t)

    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)
    return hyperlink


def parse_text_formatting(paragraph, text, title_level=0, is_quote=False, note_manager=None):
    """解析文本格式（支持加粗、斜体、下划线、超链接，转换引号为中文）"""

    # 转换英文引号为中文引号
    text = convert_quotes_to_chinese(text)

    # 先处理<br>标签为段内换行
    segments = re.split(r'<br\s*/?>', text, flags=re.IGNORECASE)

    for idx, segment in enumerate(segments):
        pos = 0
        for match in LINK_PATTERN.finditer(segment):
            if match.start() > pos:
                _add_plain_text(paragraph, segment[pos:match.start()], title_level, is_quote, note_manager)
            label, url = match.group(1), match.group(2)
            add_hyperlink(paragraph, label, url, title_level=title_level, is_quote=is_quote)
            # 泛化标签（"来源页面"/"md" 等）本身不带出处，补记 URL 便于打印稿引用
            if label.strip() in _GENERIC_LINK_LABELS:
                run = paragraph.add_run(f'（{url}）')
                set_run_format_with_styles(run, {}, title_level=title_level, is_quote=is_quote)
            pos = match.end()
        if pos < len(segment):
            _add_plain_text(paragraph, segment[pos:], title_level, is_quote, note_manager)
        if idx < len(segments) - 1:
            paragraph.add_run().add_break()


def parse_formatted_text(text, format_patterns):
    """解析带格式的文本，返回(文本, 格式)的列表"""

    if not text:
        return []

    parts = []
    current_pos = 0

    # 反引号代码段内的 Markdown 标记必须按字面量保留。这里只保护
    # 非代码匹配的起止标记，避免 `_` / `*` 等从一个代码段跨到
    # 另一个代码段；完整包围代码段的外层格式维持既有行为。
    code_ranges = []
    for pattern, format_dict in format_patterns:
        if format_dict.get('code', False):
            code_ranges.extend(
                (match.start(), match.end())
                for match in re.finditer(pattern, text)
            )

    # 查找所有格式标记的位置
    all_matches = []
    for pattern, format_dict in format_patterns:
        for match in re.finditer(pattern, text):
            if not format_dict.get('code', False) and any(
                code_start <= match.start() < code_end
                or code_start <= match.end() - 1 < code_end
                for code_start, code_end in code_ranges
            ):
                continue
            all_matches.append({
                'start': match.start(),
                'end': match.end(),
                'text': match.group(1),
                'format': format_dict,
                'full_match': match.group(0)
            })

    # 按开始位置排序
    all_matches.sort(key=lambda x: x['start'])

    # 处理重叠的匹配（选择最长的匹配）
    filtered_matches = []
    for match in all_matches:
        # 检查是否与已有匹配重叠
        overlap = False
        for existing in filtered_matches:
            if (match['start'] < existing['end'] and match['end'] > existing['start']):
                # 有重叠，选择更长的匹配
                if len(match['full_match']) > len(existing['full_match']):
                    filtered_matches.remove(existing)
                    filtered_matches.append(match)
                overlap = True
                break
        if not overlap:
            filtered_matches.append(match)

    # 重新按位置排序
    filtered_matches.sort(key=lambda x: x['start'])

    # 构建文本部分列表
    for match in filtered_matches:
        # 添加前面的普通文本
        if current_pos < match['start']:
            normal_text = text[current_pos:match['start']]
            if normal_text:
                parts.append((normal_text, {}))

        # 添加格式化文本
        parts.append((match['text'], match['format']))
        current_pos = match['end']

    # 添加剩余的普通文本
    if current_pos < len(text):
        remaining_text = text[current_pos:]
        if remaining_text:
            parts.append((remaining_text, {}))

    # 如果没有找到任何格式，返回整个文本作为普通文本
    if not parts:
        parts.append((text, {}))

    return parts


def set_run_format(run, title_level=0):
    """设置文本运行格式（基础版本，用于标题）"""
    config = get_config()
    font_config = config.get('fonts.default', {})

    font = run.font
    font.name = font_config.get('ascii', 'Times New Roman')
    font.color.rgb = RGBColor(0, 0, 0)
    font.bold = False
    font.italic = False
    font.underline = False

    # 获取中文字体名称
    east_asia_font = font_config.get('name', '仿宋_GB2312')

    # 设置字体映射
    run._element.rPr.rFonts.set(qn('w:ascii'), font_config.get('ascii', 'Times New Roman'))
    run._element.rPr.rFonts.set(qn('w:hAnsi'), font_config.get('ascii', 'Times New Roman'))
    run._element.rPr.rFonts.set(qn('w:eastAsia'), east_asia_font)
    run._element.rPr.rFonts.set(qn('w:cs'), font_config.get('ascii', 'Times New Roman'))

    # 根据标题级别设置字号、加粗、字体和颜色
    if title_level >= 1:
        title_config = config.get(f'titles.level{title_level}', config.get('titles.level1', {}))
        title_font = title_config.get('font')
        title_font_alt = title_config.get('font_alt')
        title_color = title_config.get('color')

        # 应用标题字体（如果配置了）
        if title_font:
            font.name = title_font
            run._element.rPr.rFonts.set(qn('w:eastAsia'), title_font)
            if title_font_alt:
                run._element.rPr.rFonts.set(qn('w:ascii'), title_font_alt)
                run._element.rPr.rFonts.set(qn('w:hAnsi'), title_font_alt)

        # 应用标题颜色（如果配置了）
        if title_color:
            font.color.rgb = hex_to_rgb(title_color)

        # 应用字号和加粗
        font.size = Pt(title_config.get('size', 15))
        font.bold = title_config.get('bold', True)
    else:
        font.size = Pt(font_config.get('size', 12))
        font.bold = False


def set_run_format_with_styles(run, formats, title_level=0, is_quote=False):
    """设置文本运行格式（支持多种样式）"""
    config = get_config()
    font_config = config.get('fonts.default', {})

    font = run.font
    font.name = font_config.get('ascii', 'Times New Roman')
    font.color.rgb = RGBColor(0, 0, 0)

    # 获取中文字体名称
    east_asia_font = font_config.get('name', '仿宋_GB2312')

    # 设置字体映射
    run._element.rPr.rFonts.set(qn('w:ascii'), font_config.get('ascii', 'Times New Roman'))
    run._element.rPr.rFonts.set(qn('w:hAnsi'), font_config.get('ascii', 'Times New Roman'))
    run._element.rPr.rFonts.set(qn('w:eastAsia'), east_asia_font)
    run._element.rPr.rFonts.set(qn('w:cs'), font_config.get('ascii', 'Times New Roman'))

    # 设置基础格式
    if title_level >= 1:
        title_config = config.get(f'titles.level{title_level}', config.get('titles.level1', {}))
        title_font = title_config.get('font')
        title_font_alt = title_config.get('font_alt')
        title_color = title_config.get('color')

        # 应用标题字体（如果配置了）
        if title_font:
            font.name = title_font
            run._element.rPr.rFonts.set(qn('w:eastAsia'), title_font)
            if title_font_alt:
                run._element.rPr.rFonts.set(qn('w:ascii'), title_font_alt)
                run._element.rPr.rFonts.set(qn('w:hAnsi'), title_font_alt)

        # 应用标题颜色（如果配置了）
        if title_color:
            font.color.rgb = hex_to_rgb(title_color)

        font.size = Pt(title_config.get('size', 15))
        font.bold = title_config.get('bold', True)
    elif is_quote:
        quote_config = config.get('quote', {})
        font.size = Pt(quote_config.get('font_size') or font_config.get('size', 12))
        font.bold = False
    else:
        font.size = Pt(font_config.get('size', 12))
        font.bold = False

    # 应用Markdown格式
    if formats.get('code', False):
        code_config = config.get('inline_code', {})
        code_font = code_config.get('font', 'Consolas')
        font.name = code_font
        font.size = Pt(code_config.get('size', 10))
        font.color.rgb = hex_to_rgb(code_config.get('color', '#333333'))
        rPr = run._element.get_or_add_rPr()
        rFonts = rPr.find(qn('w:rFonts'))
        if rFonts is None:
            rFonts = OxmlElement('w:rFonts')
            rPr.insert(0, rFonts)
        rFonts.set(qn('w:ascii'), code_font)
        rFonts.set(qn('w:hAnsi'), code_font)
        rFonts.set(qn('w:eastAsia'), code_config.get('east_asia_font', '等线'))
        rFonts.set(qn('w:cs'), code_font)
        bg = code_config.get('background_color')
        if bg:
            shd = rPr.find(qn('w:shd'))
            if shd is None:
                shd = OxmlElement('w:shd')
                rPr.append(shd)
            shd.set(qn('w:val'), 'clear')
            shd.set(qn('w:color'), 'auto')
            shd.set(qn('w:fill'), bg.lstrip('#'))
    elif formats.get('math', False):
        math_config = config.get('math', {})
        font.name = math_config.get('font', 'Times New Roman')
        font.size = Pt(math_config.get('size', 11))
        font.italic = math_config.get('italic', True)
        font.color.rgb = hex_to_rgb(math_config.get('color', '#00008B'))
        run._element.rPr.rFonts.set(qn('w:ascii'), font.name)
        run._element.rPr.rFonts.set(qn('w:hAnsi'), font.name)
        run._element.rPr.rFonts.set(qn('w:eastAsia'), font.name)
    else:
        if formats.get('bold', False):
            font.bold = True
        if formats.get('italic', False):
            font.italic = True
        if formats.get('underline', False):
            font.underline = True
        if formats.get('strikethrough', False):
            font.strike = True


def set_paragraph_format(paragraph, title_level=0, is_quote=False):
    """设置段落格式"""
    config = get_config()
    paragraph_config = config.get('paragraph', {})

    # 设置段落格式
    paragraph_format = paragraph.paragraph_format
    paragraph_format.line_spacing = paragraph_config.get('line_spacing', 1.5)

    if title_level == 1:
        # 一级标题配置
        title_config = config.get('titles.level1', {})
        align_str = title_config.get('align', 'center')
        paragraph_format.alignment = parse_alignment(align_str)
        paragraph_format.space_before = Pt(title_config.get('space_before', 6))
        paragraph_format.space_after = Pt(title_config.get('space_after', 6))
        paragraph_format.first_line_indent = Pt(title_config.get('indent', 0))
    elif title_level == 2:
        # 二级标题配置
        title_config = config.get('titles.level2', {})
        align_str = title_config.get('align', 'justify')
        paragraph_format.alignment = parse_alignment(align_str)
        paragraph_format.space_before = Pt(title_config.get('space_before', 9))
        paragraph_format.space_after = Pt(title_config.get('space_after', 9))
        paragraph_format.first_line_indent = Pt(title_config.get('indent', 24))
    elif title_level == 3:
        # 三级标题配置
        title_config = config.get('titles.level3', {})
        align_str = title_config.get('align', 'justify')
        paragraph_format.alignment = parse_alignment(align_str)
        paragraph_format.space_before = Pt(title_config.get('space_before', 9))
        paragraph_format.space_after = Pt(title_config.get('space_after', 9))
        paragraph_format.first_line_indent = Pt(title_config.get('indent', 24))
    elif title_level == 4:
        # 四级标题配置（与 H1-H3 对齐读 titles.level4，未配置时回退 0）
        title_config = config.get('titles.level4', {})
        align_str = title_config.get('align', 'justify')
        paragraph_format.alignment = parse_alignment(align_str)
        paragraph_format.space_before = Pt(title_config.get('space_before', 0))
        paragraph_format.space_after = Pt(title_config.get('space_after', 0))
        paragraph_format.first_line_indent = Pt(title_config.get('indent', 24))
    elif is_quote:
        quote_config = config.get('quote', {})
        paragraph_format.line_spacing = (
            quote_config.get('line_spacing')
            or paragraph_config.get('line_spacing', 1.5)
        )
        paragraph_format.alignment = parse_alignment(
            quote_config.get('align', paragraph_config.get('align', 'justify'))
        )
        paragraph_format.space_before = Pt(0)
        paragraph_format.space_after = Pt(0)
        paragraph_format.first_line_indent = Pt(
            quote_config.get('first_line_indent', 0)
        )
    else:
        # 正文段落配置
        align_str = paragraph_config.get('align', 'justify')
        paragraph_format.alignment = parse_alignment(align_str)
        paragraph_format.space_before = Pt(0)
        paragraph_format.space_after = Pt(0)
        paragraph_format.first_line_indent = Pt(paragraph_config.get('first_line_indent', 24))

    # 确保所有runs都有正确的格式
    for run in paragraph.runs:
        if not hasattr(run.font, 'name') or not run.font.name:
            set_run_format(run, title_level)


def parse_alignment(align_str: str):
    """将字符串对齐方式转换为 WD_PARAGRAPH_ALIGNMENT 常量"""
    align_str = align_str.lower()
    if align_str == 'left':
        return WD_PARAGRAPH_ALIGNMENT.LEFT
    elif align_str == 'center':
        return WD_PARAGRAPH_ALIGNMENT.CENTER
    elif align_str == 'right':
        return WD_PARAGRAPH_ALIGNMENT.RIGHT
    else:  # justify
        return WD_PARAGRAPH_ALIGNMENT.JUSTIFY


_ALIGN_VALUES = r'(left|center|right|justify)'
# 支持的引号字符：ASCII 双/单 + 中文双开/闭 + 中文单开/闭
_QUOTE_CHARS = r'["\'“”‘’]'


def extract_alignment(style_attr: str):
    """从 HTML 标签属性串中解析对齐方式。

    支持写法（按优先级）：
    1. CSS  ``text-align: <value>`` （如 ``<div style="text-align: right">``）
    2. HTML ``align="<value>"`` / ``align=<value>`` / ``align='<value>'`` （ASCII 与中文引号均支持）

    大小写不敏感。未命中时返回 ``None``，调用方保持默认行为。
    """
    if not style_attr:
        return None
    # 1. CSS text-align
    m = re.search(r'text-align\s*:\s*' + _ALIGN_VALUES, style_attr, re.IGNORECASE)
    if m:
        return parse_alignment(m.group(1).lower())
    # 2. HTML align 属性
    # 要求 align 前面不是 word 字符也不是 `-`（避免误匹配 data-align / xalign），
    # 且 value 之后必须是引号、空白或字符串末尾（避免误匹配 justifyAll）
    m = re.search(
        r'(?<![\w-])align\s*=\s*' + _QUOTE_CHARS + '?' + _ALIGN_VALUES + r'(?:' + _QUOTE_CHARS + r'|\s|$)',
        style_attr,
        re.IGNORECASE,
    )
    if m:
        return parse_alignment(m.group(1).lower())
    return None


def hex_to_rgb(hex_color: str):
    """将十六进制颜色转换为 RGBColor"""
    hex_color = hex_color.lstrip('#')
    if len(hex_color) == 6:
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
        return RGBColor(r, g, b)
    return RGBColor(0, 0, 0)  # 默认黑色
