#!/usr/bin/env python3
"""要素式起诉状 docx 渲染器（v0.2 · OOXML 源码树版）。

把 elements.json 按"特征文本+字段规则"写入 templates/<案由>/ 模板树，
打包输出基于法〔2025〕82 号《要素式起诉状示范文本》的候选 docx；法律内容另行复核。

v0.2 架构（相对 v0.1 python-docx 版）：
- 模板源 = **解包 OOXML 目录树**（git 可 diff，见 skill 根级 templates/）
- 替换引擎 = **lxml 直接编辑 <w:t> 节点**（跨 run 精确替换：保留 find 前后字符，
  中间被覆盖 run 清空，不吞字、不破坏字体/段落/表格结构）
- 多 part 覆盖：word/document.xml + header*/footer* 等全部文本 part
- 残留校验 --verify-residual：替换后扫描全文档，报告未清除的旧串
- 渲染流程：复制模板树 → 编辑 XML → pack_docx 打包 → 校验
- 发布完整性：全部门禁通过后，先写输出同目录临时文件再原子替换正式产物，
  任何失败不留临时文件、不覆盖已有输出；未知/错位的业务字段路径按路径级
  Schema 默认 fail-closed（--allow-unknown-fields 仅可放行真正未知字段）

依赖
----
- lxml（无 python-docx 依赖）
- scripts/pack_docx.py（同目录）

示例
----
python scripts/fill_template.py \\
    --case-type 09-private-lending \\
    --elements elements.json \\
    --output 起诉状.docx \\
    --verify-residual "旧当事人名,旧电话"
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable

from lxml import etree

from pack_docx import pack_tree

# ---------------------------------------------------------------------------
# OOXML 常量与段落抽象
# ---------------------------------------------------------------------------

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
Wt = "{%s}t" % W_NS       # 文本节点
Wp = "{%s}p" % W_NS       # 段落节点
Wr = "{%s}r" % W_NS       # run 节点


class Para:
    """lxml <w:p> 的轻量包装，对外暴露 .text（聚合全部 <w:t>）。"""

    __slots__ = ("_p",)

    def __init__(self, p_elem):
        self._p = p_elem

    @property
    def text(self) -> str:
        return "".join(t.text or "" for t in self._p.iter(Wt))

    @text.setter
    def text(self, value: str):
        """整段重写（兜底用）：全文写入首个 <w:t>，其余清空。会牺牲段内 run 级字体差异。"""
        ts = list(self._p.iter(Wt))
        if not ts:
            r = etree.SubElement(self._p, Wr)
            t = etree.SubElement(r, Wt)
            t.text = value
            return
        ts[0].text = value
        for t in ts[1:]:
            t.text = ""


class DocParts:
    """一个模板树的全部可编辑文本 part（word/*.xml，不含 .rels）。"""

    def __init__(self, part_trees: dict[str, etree._ElementTree]):
        self.parts = part_trees


def iter_paragraphs(doc: DocParts):
    """遍历所有 part 的所有段落（document + 页眉/页脚等）。"""
    for _name, tree in doc.parts.items():
        for p in tree.iter(Wp):
            yield Para(p)


# ---------------------------------------------------------------------------
# 跨 run 精确替换（不吞字、不破坏结构）
# ---------------------------------------------------------------------------

def _char_positions(p_elem):
    """段落内所有 <w:t> 字符的 [(wt元素, 字符在 wt.text 内索引, 字符), ...]。"""
    pos = []
    for wt in p_elem.iter(Wt):
        s = wt.text or ""
        for i, ch in enumerate(s):
            pos.append((wt, i, ch))
    return pos


def replace_in_paragraph(p: Para, old: str, new: str, replace_count: int = -1) -> bool:
    """在段落内把所有 old 替换为 new。

    跨 run 精确算法：
    - old 完整落在一个 run 内 → 保留 run 内 old 前后的字符
    - old 跨多个 run → 首 run 保留前缀+new，末 run 保留后缀，中间 run 清空
    替换后各 run 的 rPr（字体属性）原样保留。
    """
    if old not in p.text:
        return False
    # Checkbox-only edits must preserve the original character run and its rPr.
    # The official templates often use different spacing/font hints for the square,
    # adjacent space and the other option. Moving the whole match to the first run
    # changes the printed option layout even if the text itself is unchanged.
    checkbox_only = (len(old) == len(new) and old != new
                     and all(a == b or (a == "□" and b == "☑")
                             for a, b in zip(old, new)))
    changed = 0
    pos = 0
    while True:
        positions = _char_positions(p._p)
        text = "".join(c for _, _, c in positions)
        idx = text.find(old, pos)
        if idx < 0:
            break
        end = idx + len(old)
        if checkbox_only:
            for offset, (before, after) in enumerate(zip(old, new)):
                if before != after:
                    wt, local, _ = positions[idx + offset]
                    current = wt.text or ""
                    wt.text = current[:local] + after + current[local + 1:]
            changed += 1
            if 0 < replace_count <= changed:
                break
            pos = end
            continue
        first_wt = positions[idx][0]
        last_wt = positions[end - 1][0]
        # 各 run 在 positions 中的起始索引（用于算 run 内偏移）
        first_start = next(k for k, (wt, _, _) in enumerate(positions) if wt == first_wt)
        last_start = next(k for k, (wt, _, _) in enumerate(positions) if wt == last_wt)
        first_local = idx - first_start          # old 起点在首 run 内的偏移
        last_local = (end - 1) - last_start      # old 终点在末 run 内的偏移
        ft = first_wt.text or ""
        if first_wt == last_wt:
            first_wt.text = ft[:first_local] + new + ft[last_local + 1:]
        else:
            first_wt.text = ft[:first_local] + new
            lt = last_wt.text or ""
            last_wt.text = lt[last_local + 1:]
            # 中间被覆盖的 run 清空（按元素去重）
            seen = set()
            for k in range(idx, end):
                wt = positions[k][0]
                if wt == first_wt or wt == last_wt:
                    continue
                if wt in seen:
                    continue
                seen.add(wt)
                wt.text = ""
        changed += 1
        if 0 < replace_count <= changed:
            break
        pos = idx + len(new)
    if changed and not checkbox_only:
        # 常规替换立即修正异常缩进；apply_rules 结束后还会基于整份文档
        # 差异兜底直接 p.text 写入和新插段落，覆盖所有规则实现形态。
        _normalize_long_text_capacity(p, str(new))
    return changed > 0


def _normalize_long_text_capacity(
    p: Para, value: str, threshold: int = 80, *, allow_row_split: bool = True,
) -> None:
    """长段落替换时移除模板为短占位符设置的巨大右缩进。

    部分官方行政模板用 ``w:right`` 把一行短提示压成窄栏。标签被替换为
    实际事实、请求或依据后继续继承该缩进，会把数百字挤在不足一百磅的
    可用宽度内，最终被行高/分页裁切。这里只处理达到长文本阈值的替换值，
    保留姓名、日期、金额等短字段的原版式。
    """
    W = "{%s}" % W_NS
    indent = p._p.find(f"./{W}pPr/{W}ind")
    if indent is not None and len(p.text) >= threshold:
        right = indent.get(f"{W}right")
        try:
            abnormal_right_indent = int(right or 0) >= 1440
        except ValueError:
            abnormal_right_indent = False
        if abnormal_right_indent:
            for attribute in (f"{W}right", f"{W}rightChars"):
                indent.attrib.pop(attribute, None)

    # 只有本次实际写入的单字段本身达到长行阈值，才显式允许所属行跨页。
    # w:cantSplit w:val="0" 是有效 OOXML，不会把模板中原有的 300 字普通行
    # 批量放宽；后处理和门禁会再次核对该标记与阈值。
    if not allow_row_split or len(str(value)) < _long_row_split_threshold():
        return
    _mark_row_splittable(p)


def _mark_row_splittable(p: Para) -> None:
    """以合法 OOXML 显式标记该行可跨页，供后处理/门禁复核。"""
    W = "{%s}" % W_NS
    row = p._p.getparent()
    while row is not None and row.tag != f"{W}tr":
        row = row.getparent()
    if row is None:
        return
    row_properties = row.find(f"./{W}trPr")
    if row_properties is None:
        row_properties = etree.Element(f"{W}trPr")
        row.insert(0, row_properties)
    cant_split = row_properties.find(f"./{W}cantSplit")
    if cant_split is None:
        cant_split = etree.SubElement(row_properties, f"{W}cantSplit")
    cant_split.set(f"{W}val", "0")


def _long_row_split_threshold() -> int:
    policy_path = Path(__file__).resolve().parent.parent / "config/layout-policy.json"
    try:
        raw = json.loads(policy_path.read_text(encoding="utf-8"))
        return int((raw.get("defaults") or {}).get("long_row_split_min_chars", 300))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return 300


def check_box(p: Para, target_text: str, checked: bool) -> bool:
    """把 target_text 中的第一个 '□' 替换为 '☑'（checked=True）或留 '□'。"""
    if target_text not in p.text:
        return False
    if checked:
        new = target_text.replace("□", "☑", 1)
    else:
        # 不勾选时只报告锚点存在，不重排任何原有 run。
        return True
    if new == target_text:
        return True
    return replace_in_paragraph(p, target_text, new)


def replace_option_check(p: Para, option: str) -> bool:
    """勾选段落中独立的 "{option}□"（前一个字符不是"不"），仅第一处。

    解决 "了解□" 是 "不了解□" 子串导致的双勾/误勾问题。
    option: "了解" / "不了解" / "男" / "女" 等互为包含关系的选项。
    """
    old = f"{option}□"
    while True:
        positions = _char_positions(p._p)
        text = "".join(c for _, _, c in positions)
        idx = text.find(old)
        if idx < 0:
            return False
        prev_char = text[idx - 1] if idx > 0 else ""
        if prev_char == "不":
            # 命中的是 "不了解□" 内部子串，跳过该处找下一个
            end_scan = idx + 1
            nxt = text.find(old, end_scan)
            if nxt < 0:
                return False
            idx = nxt
        # 只更新命中的框字符，选项文字及其 run/字体/间距完全不动。
        wt, local, _ = positions[idx + len(option)]
        text = wt.text or ""
        wt.text = text[:local] + "☑" + text[local + 1:]
        return True


def fill_blanks(p: Para, prefix: str, suffix: str, value: str) -> bool:
    """在 prefix 和 suffix 之间填入 value（兼容模板里"年/月/日"占位）。

    例：prefix="出生日期："，suffix="日"
        原："出生日期：      年        月         日    民族："
        改："出生日期：1985年3月12日    民族："
    """
    idx_p = p.text.find(prefix)
    if idx_p == -1:
        return False
    idx_s = p.text.find(suffix, idx_p + len(prefix))
    if idx_s == -1:
        return False
    between = p.text[idx_p + len(prefix):idx_s]
    # 允许"空白 + 中文占位字（年/月/日等）"，其他内容视为已填、不动
    if not re.fullmatch(r"[\s一-鿿]*", between):
        return False
    old_segment = p.text[idx_p:idx_s + len(suffix)]
    # 防双 suffix：值本身以 suffix 结尾（如 "…8月17日"）时不再追加
    new_segment = prefix + value + ("" if value.endswith(suffix) else suffix)
    return replace_in_paragraph(p, old_segment, new_segment)


# ---------------------------------------------------------------------------
# 规则构造器（与 v0.1 保持一致）
# ---------------------------------------------------------------------------

RuleFunc = Callable[[DocParts, dict], bool]


def _get_path(d: dict, path: str):
    """按点分路径取值。'诉讼请求.本金.尚欠金额' → 逐层下钻；支持数组下标。"""
    cur = d
    for key in path.split("."):
        if isinstance(cur, dict) and key in cur:
            cur = cur[key]
        elif isinstance(cur, list):
            try:
                cur = cur[int(key)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return cur


def make_text_replace_rule(path: str, match_text: str, value_key: str | None = None,
                            transform: Callable[[str], str] | None = None,
                            constant: str | None = None,
                            occurrence: int = 0,
                            append: bool = True) -> RuleFunc:
    """text-replace 规则：定位 match_text 所在段（按出现顺序取第 occurrence 个）。

    append=True（默认）：match_text 视为字段标签，替换为 标签+值（如 "姓名："→"姓名：张三"），
    保留模板原有标签文字；append=False：match_text 整体替换为值（用于含空白的复合占位，
    如 "第    条"→"第三条"，此时 transform 需输出完整新文本）。
    """
    def rule(doc: DocParts, elements: dict) -> bool:
        if constant is not None:
            value = constant
        else:
            value = _get_path(elements, path)
            if value_key:
                value = value.get(value_key, "") if isinstance(value, dict) else ""
        if not value and constant is None:
            return False
        if transform:
            value = transform(value)
        new_text = f"{match_text}{value}" if append else str(value)
        matches = [p for p in iter_paragraphs(doc) if match_text in p.text]
        if not matches:
            return False
        if occurrence == -1:
            targets = matches
        elif occurrence < len(matches):
            targets = [matches[occurrence]]
        else:
            targets = []
        if not targets:
            return False
        for p in targets:
            replace_in_paragraph(p, match_text, new_text)
        return True
    rule.__name__ = f"replace[{path}]"
    rule.match_text = match_text
    return rule


def make_text_fill_rule(path: str, prefix: str, suffix: str,
                         transform: Callable[[str], str] | None = None,
                         occurrence: int = 0) -> RuleFunc:
    """text-fill 规则：在 prefix/suffix 之间空白处填入 elements[path]。"""
    def rule(doc: DocParts, elements: dict) -> bool:
        value = _get_path(elements, path)
        if not value:
            return False
        if transform:
            value = transform(value)
        matches = [p for p in iter_paragraphs(doc)
                   if prefix in p.text and suffix in p.text and p.text.find(suffix) > p.text.find(prefix)]
        if not matches:
            return False
        if occurrence == -1:
            targets = matches
        elif occurrence < len(matches):
            targets = [matches[occurrence]]
        else:
            targets = []
        if not targets:
            return False
        for p in targets:
            fill_blanks(p, prefix, suffix, str(value))
        return True
    rule.match_text = prefix
    return rule


def make_gender_rule(path: str, occurrence: int = 0) -> RuleFunc:
    """性别勾选规则：按值勾 男□/女□（避免只勾第一个 □ 导致女性勾到男）。

    匹配条件用稳定的 "性别："+"男"+"女"（不含 □）——若以 未勾选□ 为条件，
    前一个当事人勾完后段落会退出匹配集，导致后续 occurrence 索引漂移。
    """
    def rule(doc: DocParts, elements: dict) -> bool:
        v = _get_path(elements, path)
        if v not in ("男", "女"):
            return False
        matches = [p for p in iter_paragraphs(doc)
                   if "性别：" in p.text and "男" in p.text and "女" in p.text]
        if occurrence >= len(matches):
            return False
        return replace_option_check(matches[occurrence], v)
    rule.__name__ = f"gender[{path}]"
    rule.match_text = "性别："
    return rule


def make_pick_option_rule(path: str, context: str, options: tuple[str, ...],
                           occurrence: int = 0) -> RuleFunc:
    """枚举勾选规则：elements[path] 的值即选项名（如 原告/被告/其他），
    在含 context 的第 occurrence 个段落里勾选该独立选项。"""
    def rule(doc: DocParts, elements: dict) -> bool:
        v = _get_path(elements, path)
        if v not in options:
            return False
        matches = [p for p in iter_paragraphs(doc) if context in p.text]
        if occurrence >= len(matches):
            return False
        return replace_option_check(matches[occurrence], str(v))
    rule.__name__ = f"pick[{path}]"
    return rule


def make_fill_after_rule(path: str, title_text: str) -> RuleFunc:
    """在含 title_text 的段落之后，把第一个空段落的文本设为 elements[path]。

    用于"标题 + 空填写区"结构（如 事实与理由 各小节、其他请求、证据清单）。
    若标题后紧跟的是非空段落则放弃（防误写正文）。
    """
    def rule(doc: DocParts, elements: dict) -> bool:
        v = _get_path(elements, path)
        if not v:
            return False
        paras = list(iter_paragraphs(doc))
        for i, p in enumerate(paras):
            if title_text in p.text:
                for q in paras[i + 1: i + 4]:
                    if q.text.strip() == "":
                        q.text = str(v)
                        return True
                    if q.text.strip():
                        break
                return False
        return False
    rule.__name__ = f"fill_after[{path}]"
    return rule


def make_checkbox_rule(path: str, match_text: str,
                        invert: bool = False,
                        occurrence: int = 0) -> RuleFunc:
    """checkbox 规则：明确布尔值 true 时把 match_text 的第一个 □ 改 ☑。

    false 保留原框状态；未知或非布尔值不推断为真（枚举选项另有规则）。
    """
    def rule(doc: DocParts, elements: dict) -> bool:
        value = _get_path(elements, path)
        if not isinstance(value, bool):
            return False
        checked = value
        if invert:
            checked = not checked
        matches = [p for p in iter_paragraphs(doc) if match_text in p.text]
        if not matches:
            return False
        if occurrence == -1:
            targets = matches
        elif occurrence < len(matches):
            targets = [matches[occurrence]]
        else:
            targets = []
        if not targets:
            return False
        for p in targets:
            check_box(p, match_text, checked)
        return True
    return rule


def make_swap_rule(path: str, anchor: str, old: str, new: str) -> RuleFunc:
    """条件换字规则：elements[path] 为真时，在含 anchor 的段落把 old → new。

    覆盖 replace_option_check 处理不了的勾选形态：
    - 前置框（框在选项文字前）：「□立即停止…」「□ 12. 其他」「□否，时间及内容」
    - 尾随框（选项后隔了括注才出现）：「…发出侵权通知：□是 □否…）□」
    anchor 取目标段内稳定子串，old 带足上下文防误伤邻项。"""
    def rule(doc: DocParts, elements: dict) -> bool:
        if not _get_path(elements, path):
            return False
        for p in iter_paragraphs(doc):
            t = p.text
            if anchor in t and old in t:
                return replace_in_paragraph(p, old, new)
        return False
    rule.__name__ = f"swap[{path}]"
    return rule


def make_insert_paragraphs_rule(path: str, anchor: str) -> RuleFunc:
    """整段插入规则：在含 anchor 的说明段之后，插入 elements[path]（list[str]）各段。

    用于"完整表述框"（法院件模板该处为空白）：
    anchor=框内说明行（如"（可完整表述诉讼请求…"），逐项复制说明段的段落结构、
    清除其字体/字号覆盖（说明行是楷体小字，正文用文档默认字体），写入值。
    """
    import copy as _copy

    def rule(doc: DocParts, elements: dict) -> bool:
        v = _get_path(elements, path)
        if not (isinstance(v, list) and v):
            return False
        for tree in doc.parts.values():
            for p in tree.iter(Wp):
                txt = "".join(t.text or "" for t in p.iter(Wt))
                if anchor not in txt:
                    continue
                prev = p
                for line in v:
                    np_ = _copy.deepcopy(p)
                    # 清字体/字号覆盖（说明行楷体小字 → 正文默认字体），保留颜色/段落格式
                    for rpr in np_.iter(f"{{{W_NS}}}rPr"):
                        for tag in ("rFonts", "sz", "szCs"):
                            el = rpr.find(f"{{{W_NS}}}{tag}")
                            if el is not None:
                                rpr.remove(el)
                    ts = list(np_.iter(Wt))
                    if ts:
                        ts[0].text = str(line)
                        for t in ts[1:]:
                            t.text = ""
                    else:
                        r = etree.SubElement(np_, Wr)
                        t = etree.SubElement(r, Wt)
                        t.text = str(line)
                    prev.addnext(np_)
                    prev = np_
                return True
        return False
    rule.__name__ = f"insparas[{path}]"
    return rule


# ---------------------------------------------------------------------------
# 格式化工具
# ---------------------------------------------------------------------------

def fmt_date(s: str) -> str:
    """2026-08-17 → 2026年8月17日。"""
    if not s:
        return s
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", s.strip())
    chinese_date = re.fullmatch(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", s.strip())
    if m or chinese_date:
        try:
            day = date(*map(int, (m or chinese_date).groups()))
        except ValueError as error:
            raise ValueError("日期不是有效日历日期，请回到要素核对") from error
        if m:
            return f"{m.group(1)}年{day.month}月{day.day}日"
    return s


def fmt_money(s: str) -> str:
    return s.strip()


# ---------------------------------------------------------------------------
# 通用层规则（L1 当事人 + L3 代理人 + L5 调解意愿，跨案由复用；见 references/common-elements.md）
# ---------------------------------------------------------------------------

def build_common_party_rules(occ: dict | None = None) -> list[RuleFunc]:
    """当事人块通用规则（原告+被告+代理人）。

    occ 覆盖各字段的目标 occurrence（因不同模板的当事人块顺序不同）：
    09 布局（代理人表独立在后）：被告 姓名=1，单位/职务/电话=1
    05 布局（代理人插在原被告之间）：被告 姓名=2，单位/职务/电话=2
    其余字段（性别/出生/民族/工作单位/住所/证件）两布局一致（原告=0 被告=1）。
    """
    o = {
        "姓名_被告": 1, "单位_被告": 1, "职务_被告": 1, "电话_被告": 1,
        "代理_单位": 1, "代理_职务": 1, "代理_电话": 1,
    }
    o.update(occ or {})

    rules: list[RuleFunc] = []
    e = "当事人.原告"
    rules += [
        make_text_replace_rule(f"{e}.姓名", "姓名：", occurrence=0),
        make_gender_rule(f"{e}.性别", occurrence=0),
        make_text_fill_rule(f"{e}.出生日期", "出生日期：", "日", transform=fmt_date, occurrence=0),
        make_text_replace_rule(f"{e}.民族", "民族：", occurrence=0),
        make_text_replace_rule(f"{e}.工作单位", "工作单位：", occurrence=0),
        make_text_replace_rule(f"{e}.职务", "职务：", occurrence=0),
        make_text_replace_rule(f"{e}.联系电话", "联系电话：", occurrence=0),
        make_text_replace_rule(f"{e}.住所地", "住所地（户籍所在地）：", occurrence=0),
        make_text_replace_rule(f"{e}.经常居住地", "经常居住地：", occurrence=0),
        make_text_replace_rule(f"{e}.证件类型", "证件类型：", occurrence=0),
        make_text_replace_rule(f"{e}.证件号码", "证件号码：", occurrence=0),
    ]
    d = "当事人.被告"
    rules += [
        make_text_replace_rule(f"{d}.姓名", "姓名：", occurrence=o["姓名_被告"]),
        make_gender_rule(f"{d}.性别", occurrence=1),
        make_text_fill_rule(f"{d}.出生日期", "出生日期：", "日", transform=fmt_date, occurrence=1),
        make_text_replace_rule(f"{d}.民族", "民族：", occurrence=1),
        make_text_replace_rule(f"{d}.工作单位", "工作单位：", occurrence=1),
        make_text_replace_rule(f"{d}.职务", "职务：", occurrence=o["职务_被告"]),
        make_text_replace_rule(f"{d}.联系电话", "联系电话：", occurrence=o["电话_被告"]),
        make_text_replace_rule(f"{d}.住所地", "住所地（户籍所在地）：", occurrence=1),
        make_text_replace_rule(f"{d}.经常居住地", "经常居住地：", occurrence=1),
        make_text_replace_rule(f"{d}.证件类型", "证件类型：", occurrence=1),
        make_text_replace_rule(f"{d}.证件号码", "证件号码：", occurrence=1),
    ]

    # 委托诉讼代理人：姓名定位在"有□"段之后的第一个"姓名："；单位/职务/电话按 occurrence
    def rule_agent_name(doc, elements):
        v = _get_path(elements, "当事人.委托诉讼代理人.0.姓名")
        if not v:
            return False
        paragraphs = list(iter_paragraphs(doc))
        for i, p in enumerate(paragraphs):
            if "有□" in p.text and i + 1 < len(paragraphs) and paragraphs[i + 1].text.strip() == "姓名：":
                replace_in_paragraph(paragraphs[i + 1], "姓名：", f"姓名：{v}")
                return True
        return False
    rule_agent_name.__name__ = "agent[name]"
    rules.append(rule_agent_name)
    a = "当事人.委托诉讼代理人.0"
    rules += [
        make_text_replace_rule(f"{a}.单位", "单位：", occurrence=o["代理_单位"]),
        make_text_replace_rule(f"{a}.职务", "职务：", occurrence=o["代理_职务"]),
        make_text_replace_rule(f"{a}.联系电话", "联系电话：", occurrence=o["代理_电话"]),
    ]
    return rules


def make_signature_date_rule() -> RuleFunc:
    """具状日期规则：在"具状人（签字、盖章）"段（或其后紧邻的 "日期：" 段）内填日期。

    不能全局匹配 "日期："——它是 "出生日期：" 的子串，会污染当事人出生日期段。
    兼容两种布局：同段落（05）/"日期："独立成段（09 完整版树）。
    """
    def rule(doc: DocParts, elements: dict) -> bool:
        v = _get_path(elements, "具状日期")
        if not v:
            return False
        paras = list(iter_paragraphs(doc))
        for i, p in enumerate(paras):
            if "具状人（签字、盖章）" not in p.text:
                continue
            if "日期：" in p.text:
                return replace_in_paragraph(p, "日期：", f"日期：{fmt_date(v)}")
            # 布局二：紧随其后的独立 "日期：" 段
            for q in paras[i + 1: i + 4]:
                if q.text.strip().startswith("日期："):
                    return replace_in_paragraph(q, "日期：", f"日期：{fmt_date(v)}")
                if q.text.strip():
                    break
            return False
        return False
    rule.__name__ = "signature[日期]"
    return rule


def build_common_mediation_rules() -> list[RuleFunc]:
    """调解意愿块通用规则（仅民事起诉状/答辩状模板，L5）。"""

    def rule_tiaojie_zongti(doc, elements):
        v = _get_path(elements, "对纠纷解决方式的意愿.是否了解调解")
        if not v:
            return False
        paragraphs = list(iter_paragraphs(doc))
        for i, p in enumerate(paragraphs):
            if "是否了解调解作为非诉" in p.text:
                for q in paragraphs[i:]:
                    if "了解□" in q.text or "不了解□" in q.text:
                        return replace_option_check(q, v if v in ("了解", "不了解") else "了解")
                break
        return False
    rule_tiaojie_zongti.__name__ = "mediation[总述]"

    def rule_likai_jiechu_benefits(doc, elements):
        v = _get_path(elements, "对纠纷解决方式的意愿.是否了解先行调解好处")
        if not v or not isinstance(v, list) or len(v) != 5:
            return False
        seen_elements: set = set()
        applied = 0
        for p in iter_paragraphs(doc):
            if p._p in seen_elements:
                continue
            text = p.text
            if "☑" in text:
                continue
            if "了解" not in text or "□" not in text:
                continue
            seen_elements.add(p._p)
            target_value = v[applied] if applied < 5 else None
            if target_value in ("了解", "不了解"):
                replace_option_check(p, target_value)
            applied += 1
            if applied >= 5:
                break
        return applied > 0
    rule_likai_jiechu_benefits.__name__ = "mediation[好处×5]"

    def rule_kaolv_tiaojie(doc, elements):
        v = _get_path(elements, "对纠纷解决方式的意愿.是否考虑先行调解")
        if not v:
            return False
        mapping = {"是": "是□ 否□", "否": "是□ 否□", "暂不确定": "暂不确定，想要了解更多内容□"}
        target = mapping.get(v)
        if not target:
            return False
        paragraphs = [p for p in iter_paragraphs(doc) if target in p.text]
        for p in reversed(paragraphs):
            if p.text.count("☑") == 0:
                option = ("是" if v == "是" else "否") if v != "暂不确定" else "暂不确定，想要了解更多内容"
                replace_option_check(p, option)
                return True
        return False
    rule_kaolv_tiaojie.__name__ = "mediation[考虑调解]"

    return [rule_tiaojie_zongti, rule_likai_jiechu_benefits, rule_kaolv_tiaojie]


# ---------------------------------------------------------------------------
# 09-民间借贷 规则集（与 references/case-types/09-private-lending.md §二 对应）
# ---------------------------------------------------------------------------

def _lending_answer_doc(doc: DocParts, label: str) -> DocParts:
    """09 按唯一问题行定位回答单元格，不依赖全局姓名/电话/是/否的序号。"""
    compact = lambda text: re.sub(r"\s+", "", text)
    rows = []
    tree = doc.parts.get("word/document.xml")
    if tree is not None:
        for row in tree.iter(f"{{{W_NS}}}tr"):
            cells = row.findall(f"{{{W_NS}}}tc")
            if len(cells) >= 2 and compact("".join(t.text or "" for t in cells[0].iter(Wt))) == compact(label):
                rows.append(cells[1:])
    if len(rows) != 1:
        raise ValueError(f"09 模板问题行应唯一：{label}（实际 {len(rows)}）")
    return DocParts({str(i): etree.ElementTree(cell) for i, cell in enumerate(rows[0])})


def _lending_scoped(label: str, path: str, inner: RuleFunc) -> RuleFunc:
    def rule(doc, elements):
        value = _get_path(elements, path)
        if value is None or value == "":
            return False
        scoped = _lending_answer_doc(doc, label)
        anchor = getattr(inner, "match_text", None)
        if anchor and sum(p.text.count(anchor) for p in iter_paragraphs(scoped)) != 1:
            raise ValueError(f"09 字段锚点应唯一：{path}")
        before = tuple(p.text for p in iter_paragraphs(scoped)) if anchor else None
        if not inner(scoped, elements):
            raise ValueError(f"09 有值字段未匹配回答区：{path}")
        # 共享 fill 规则可能在 fill_blanks 拒绝已填/漂移占位后仍返回 True。
        # 09 文本规则必须实际改变回答区；不改变其他案由的旧行为。
        if anchor and before == tuple(p.text for p in iter_paragraphs(scoped)):
            raise ValueError(f"09 文本字段未实际写入：{path}")
        return True
    rule.__name__ = f"replace[{path}]"
    return rule


def _lending_choice(label: str, path: str, choices: dict) -> RuleFunc:
    def inner(doc, elements):
        value = _get_path(elements, path)
        # bool 字段不能把字符串 "false"、数字 0/1 或枚举当 truthy。
        if (True in choices and type(value) is not bool) or value not in choices:
            raise ValueError(f"09 勾选值不受支持：{path}")
        selected = choices[value]
        if selected is None:  # 子选项 false = 不勾选，不等于主问题的“否”
            return True
        if selected == "其他：":
            matches = [p for p in iter_paragraphs(doc) if selected in p.text]
            return len(matches) == 1 and replace_in_paragraph(matches[0], selected, "其他：待补充具体方式")
        matches = [p for p in iter_paragraphs(doc) if selected + "□" in p.text]
        pattern = re.compile(r"(?<!不)" + re.escape(selected + "□"))
        if len(matches) != 1 or sum(len(pattern.findall(p.text)) for p in matches) != 1:
            raise ValueError(f"09 选项应唯一：{path}")
        return replace_option_check(matches[0], selected)
    wrapped = _lending_scoped(label, path, inner)
    wrapped.__name__ = f"pick[{path}]"
    wrapped.lending_boolean = True in choices
    return wrapped


def _lending_empty_cell(label: str, path: str) -> RuleFunc:
    def inner(doc, elements):
        paragraphs = list(iter_paragraphs(doc))
        if not paragraphs or any(p.text.strip() for p in paragraphs):
            return False
        paragraphs[0].text = str(_get_path(elements, path))
        return True
    return _lending_scoped(label, path, inner)


def _lending_signature_rule(path: str, inner: RuleFunc) -> RuleFunc:
    def rule(doc, elements):
        if not _get_path(elements, path):
            return False
        tree = doc.parts["word/document.xml"]
        body = tree.find(f"{{{W_NS}}}body")
        paragraphs = body.findall(Wp)
        if path == "具状日期":
            # 固定09署名/日期同处一个body段；先填日期，再填署名，
            # 避免署名文本中的“日期：”抢走模板锚点。
            targets = [Para(p) for p in paragraphs
                       if Para(p).text.strip().startswith("具状人（签字、盖章）：")
                       and "日期：" in Para(p).text]
            if len(targets) != 1 or targets[0].text.count("日期：") != 1:
                raise ValueError("09 落款日期锚点应唯一")
            return replace_in_paragraph(targets[0], "日期：", "日期：" + fmt_date(_get_path(elements, path)))
        scoped = DocParts({str(i): etree.ElementTree(p) for i, p in enumerate(paragraphs)})
        anchor = "具状人（签字、盖章）："
        if sum(p.text.count(anchor) for p in iter_paragraphs(scoped)) != 1:
            raise ValueError("09 具状人段应唯一")
        if not inner(scoped, elements):
            raise ValueError(f"09 落款字段未匹配：{path}")
        return True
    rule.__name__ = f"replace[{path}]"
    return rule


def build_rules_02_private_lending(tree_dir=None, elements=None, *, allow_unknown_fields=False) -> list[RuleFunc]:
    rules: list[RuleFunc] = []

    # 09 原生模板含法人空槽和原被告之间的代理人，不能使用全局 occurrence。
    for role in ("原告", "被告"):
        prefix = f"当事人.{role}"
        row = f"{role}（自然人）"
        for field, label in (
            ("姓名", "姓名："), ("民族", "民族："), ("工作单位", "工作单位："),
            ("职务", "职务："), ("联系电话", "联系电话："),
            ("住所地", "住所地（户籍所在地）："), ("经常居住地", "经常居住地："),
            ("证件类型", "证件类型："), ("证件号码", "证件号码："),
        ):
            rules.append(_lending_scoped(row, f"{prefix}.{field}",
                         make_text_replace_rule(f"{prefix}.{field}", label)))
        rules.append(_lending_scoped(row, f"{prefix}.性别", make_gender_rule(f"{prefix}.性别")))
        rules.append(_lending_scoped(row, f"{prefix}.出生日期", make_text_fill_rule(
            f"{prefix}.出生日期", "出生日期：", "日", transform=fmt_date)))
    agent = "当事人.委托诉讼代理人.0"
    for field in ("姓名", "单位", "职务", "联系电话"):
        rules.append(_lending_scoped("委托诉讼代理人", f"{agent}.{field}",
                     make_text_replace_rule(f"{agent}.{field}", f"{field}：")))
    rules.append(_lending_choice("委托诉讼代理人", f"{agent}.是否委托", {True: "有", False: "无"}))
    rules.append(_lending_choice("委托诉讼代理人", f"{agent}.代理权限",
                                {"一般授权": "一般授权", "特别授权": "特别授权"}))

    # --- 诉讼请求 ---
    # 金额与日期分别填充，保留本金币种尾注，以及利息跨单元格的「元；」。
    for path, row, label in (
        ("诉讼请求.本金", "1. 本金", "尚欠本金"),
        ("诉讼请求.利息", "2. 利息", "尚欠利息"),
    ):
        date_path = f"{path}.截至日期"
        rules.append(_lending_scoped(row, date_path, make_text_fill_rule(
            date_path, "截至", "日止", transform=lambda v: fmt_date(v).removesuffix("日"))))
        amount_path = f"{path}.{'尚欠金额' if label == '尚欠本金' else '尚欠利息'}"
        amount_rule = (make_text_fill_rule(amount_path, label, "元")
                       if label == "尚欠本金" else make_text_replace_rule(amount_path, label))
        rules.append(_lending_scoped(row, amount_path, amount_rule))

    rules += [
        _lending_scoped('2. 利息', '诉讼请求.利息.计算方式', make_text_replace_rule("诉讼请求.利息.计算方式", "计算方式：")),
        # 新版原生 docx 中"是□"与"否□"分属不同段落，只锚定"…：是□"
        _lending_choice('2. 利息', '诉讼请求.利息.请求至实际清偿之日', {True: '是', False: '否'}),
        _lending_choice('3. 是否要求提前还款或 解除合同', '诉讼请求.是否要求提前还款或解除合同.勾选', {True: '是', False: '否'}),
        _lending_choice('3. 是否要求提前还款或 解除合同', '诉讼请求.是否要求提前还款或解除合同.提前还款_加速到期', {True: '提前还款（加速到期）', False: None}),
        _lending_choice('3. 是否要求提前还款或 解除合同', '诉讼请求.是否要求提前还款或解除合同.解除合同', {True: '解除合同', False: None}),
        _lending_choice('4. 是否主张担保权利', '诉讼请求.是否主张担保权利.勾选', {True: '是', False: '否'}),
        _lending_scoped('4. 是否主张担保权利', '诉讼请求.是否主张担保权利.内容', make_text_replace_rule("诉讼请求.是否主张担保权利.内容", "内容：")),
        _lending_choice('5. 是否主张实现债权的 费用', '诉讼请求.是否主张实现债权的费用.勾选', {True: '是', False: '否'}),
        _lending_scoped('5. 是否主张实现债权的 费用', '诉讼请求.是否主张实现债权的费用.明细', make_text_replace_rule("诉讼请求.是否主张实现债权的费用.明细", "明细：")),
        _lending_choice('6. 是否主张诉讼费用', '诉讼请求.是否主张诉讼费用', {True: '是', False: '否'}),
    ]

    rules += [
        _lending_empty_cell("7. 其他请求", "诉讼请求.其他请求"),
        _lending_empty_cell("8. 标的总额", "诉讼请求.标的总额"),
    ]

    # --- 约定管辖和诉前保全 ---
    rules += [
        _lending_choice('1. 有无仲裁、法院管辖 约定', '约定管辖和诉前保全.有无仲裁_法院管辖约定', {True: '有', False: '无'}),
        _lending_scoped('1. 有无仲裁、法院管辖 约定', '约定管辖和诉前保全.合同条款及内容', make_text_replace_rule("约定管辖和诉前保全.合同条款及内容", "合同条款及内容：")),
        _lending_choice('2. 是否已经诉前保全', '约定管辖和诉前保全.是否已经诉前保全', {True: '是', False: '否'}),
        _lending_scoped('2. 是否已经诉前保全', '约定管辖和诉前保全.保全法院', make_text_replace_rule("约定管辖和诉前保全.保全法院", "保全法院：")),
        _lending_scoped('2. 是否已经诉前保全', '约定管辖和诉前保全.保全时间', make_text_replace_rule('约定管辖和诉前保全.保全时间', '保全时间：', transform=fmt_date)),
        _lending_scoped('2. 是否已经诉前保全', '约定管辖和诉前保全.保全案号', make_text_replace_rule("约定管辖和诉前保全.保全案号", "保全案号：")),
    ]

    # --- 事实与理由 ---
    rules += [
        _lending_empty_cell('1. 合同签订情况（名称、 编号、签订时间、地点   等）', '事实与理由.合同签订情况_名称_编号_签订时间_地点'),
        _lending_scoped('2. 签订主体', '事实与理由.签订主体.出借人', make_text_replace_rule("事实与理由.签订主体.出借人", "出借人：")),
        _lending_scoped('2. 签订主体', '事实与理由.签订主体.借款人', make_text_replace_rule("事实与理由.签订主体.借款人", "借款人：")),
        _lending_scoped('3. 借款金额', '事实与理由.借款金额.约定', make_text_replace_rule("事实与理由.借款金额.约定", "约定：")),
        _lending_scoped('3. 借款金额', '事实与理由.借款金额.实际提供', make_text_replace_rule("事实与理由.借款金额.实际提供", "实际提供：")),
        _lending_choice('3. 借款金额', '事实与理由.借款金额.提供方式', {'现金': '现金', '转账': '转账', '其他': '其他：'}),
        _lending_choice('4. 借款期限', '事实与理由.借款期限.是否到期', {True: '是', False: '否'}),
    ]

    def rule_qixian(doc, elements):
        v = _get_path(elements, "事实与理由.借款期限")
        if not v:
            return False
        start = fmt_date(v.get("约定期限起", ""))
        end = fmt_date(v.get("约定期限止", ""))
        if not start and not end:
            return False
        new_text = f"约定期限：{start}起至{end}止"
        for p in iter_paragraphs(_lending_answer_doc(doc, '4. 借款期限')):
            if "约定期限：" in p.text and "起至" in p.text:
                p.text = re.sub(r"约定期限：.*?止", new_text, p.text, count=1)
                return True
        return False
    rules.append(rule_qixian)

    def rule_lilv(doc, elements):
        v = _get_path(elements, "事实与理由.借款利率")
        if not v:
            return False
        rate = v.get("数值", "")
        unit = v.get("单位", "")
        if not rate or not unit:
            return False
        # 模板原句: "利率□    %/ 年（季 / 月）（合同条款：第    条）"
        # 改后:     "利率{rate}% / {unit}（合同条款：第    条）"
        for p in iter_paragraphs(_lending_answer_doc(doc, '5. 借款利率')):
            if "利率□" in p.text and "%/ 年" in p.text and "季 / 月" in p.text:
                p.text = re.sub(r"利率□\s*%\s*/\s*年\s*（季\s*/\s*月）", f"利率{rate}% / {unit}", p.text, count=1)
                return True
        return False
    rules.append(rule_lilv)

    rules += [
        # "第    条" → "第三条"（复合占位整体替换，保留前缀"合同条款："）
        _lending_scoped('5. 借款利率', '事实与理由.借款利率.合同条款', make_text_replace_rule("事实与理由.借款利率.合同条款", "第    条",
                               transform=lambda v: f"第{v}条", append=False)),
    ]

    def rule_jiekuan_time(doc, elements):
        v_time = _get_path(elements, "事实与理由.借款提供时间")
        v_amount = _get_path(elements, "事实与理由.借款提供金额")
        if not v_time and not v_amount:
            return False
        date = fmt_date(v_time) if v_time else "        年        月         日"
        amount = (str(v_amount).removesuffix("元") + "元") if v_amount else "          元"
        scoped = _lending_answer_doc(doc, "6. 借款提供时间")
        for p in iter_paragraphs(scoped):
            if re.fullmatch(r"\s*年\s*月\s*日，\s*元", p.text):
                return replace_in_paragraph(p, p.text, f"{date}，{amount}")
        raise ValueError("09 借款提供时间/金额未匹配回答区")
    rules.append(rule_jiekuan_time)

    def rule_huankuan_fangshi(doc, elements):
        v = _get_path(elements, "事实与理由.还款方式")
        if not v:
            return False
        scoped = _lending_answer_doc(doc, "7. 还款方式")
        options = ("到期一次性还本付息", "按月计息、到期一次性还本",
                   "按季计息、到期一次性还本", "按年计息、到期一次性还本")
        for p in iter_paragraphs(scoped):
            if v in options and v + "□" in p.text:
                return replace_option_check(p, v)
            if v not in options and "其他：" in p.text:
                return replace_in_paragraph(p, "其他：", f"其他：{v}")
        raise ValueError("09 还款方式未匹配回答区")
    rules.append(rule_huankuan_fangshi)

    rules += [
        _lending_scoped('8. 还款情况', '事实与理由.还款情况.已还本金', make_text_replace_rule("事实与理由.还款情况.已还本金", "已还本金：          元",
                               transform=lambda v: f"已还本金：{v} 元", append=False)),
        _lending_scoped('8. 还款情况', '事实与理由.还款情况.已还利息', make_text_replace_rule("事实与理由.还款情况.已还利息", "已还利息：          元",
                               transform=lambda v: f"已还利息：{v} 元", append=False)),
        _lending_scoped('8. 还款情况', '事实与理由.还款情况.还息至', make_text_fill_rule("事实与理由.还款情况.还息至", "还息至", "日", transform=fmt_date)),
        _lending_choice('9. 是否存在逾期还款', '事实与理由.是否存在逾期还款.勾选', {True: '是', False: '否'}),
        _lending_scoped('9. 是否存在逾期还款', '事实与理由.是否存在逾期还款.逾期时间', make_text_replace_rule("事实与理由.是否存在逾期还款.逾期时间", "逾期时间：              至今已逾期",
                               transform=lambda v: f"逾期时间：{v}", append=False)),
        _lending_choice('10. 是否签订物的担保 （抵押、质押）合同', '事实与理由.是否签订物的担保_抵押_质押_合同.勾选', {True: '是', False: '否'}),
        _lending_scoped('10. 是否签订物的担保 （抵押、质押）合同', '事实与理由.是否签订物的担保_抵押_质押_合同.签订时间', make_text_replace_rule("事实与理由.是否签订物的担保_抵押_质押_合同.签订时间", "签订时间：")),
        _lending_scoped('11. 担保人、担保物', '事实与理由.担保人', make_text_replace_rule("事实与理由.担保人", "担保人：")),
        _lending_scoped('11. 担保人、担保物', '事实与理由.担保物', make_text_replace_rule("事实与理由.担保物", "担保物：")),
        _lending_choice('12. 是否最高额担保（抵 押、质押）', '事实与理由.是否最高额担保_抵押_质押', {True: '是', False: '否'}),
        _lending_scoped('12. 是否最高额担保（抵 押、质押）', '事实与理由.担保债权的确定时间', make_text_replace_rule("事实与理由.担保债权的确定时间", "担保债权的确定时间：")),
        _lending_scoped('12. 是否最高额担保（抵 押、质押）', '事实与理由.担保额度', make_text_replace_rule("事实与理由.担保额度", "担保额度：")),
        _lending_choice('13. 是否办理抵押、质押 登记', '事实与理由.是否办理抵押_质押_登记.勾选', {True: '是', False: '否'}),
        _lending_choice('13. 是否办理抵押、质押 登记', '事实与理由.是否办理抵押_质押_登记.正式登记', {True: '正式登记', False: None}),
        _lending_choice('13. 是否办理抵押、质押 登记', '事实与理由.是否办理抵押_质押_登记.预告登记', {True: '预告登记', False: None}),
        _lending_choice('14. 是否签订保证合同', '事实与理由.是否签订保证合同.勾选', {True: '是', False: '否'}),
        _lending_scoped('14. 是否签订保证合同', '事实与理由.是否签订保证合同.签订时间', make_text_fill_rule("事实与理由.是否签订保证合同.签订时间", "签订时间：", "保证人：", transform=fmt_date)),
        _lending_scoped('14. 是否签订保证合同', '事实与理由.是否签订保证合同.保证人', make_text_replace_rule("事实与理由.是否签订保证合同.保证人", "保证人：")),
        _lending_scoped('14. 是否签订保证合同', '事实与理由.是否签订保证合同.主要内容', make_text_replace_rule("事实与理由.是否签订保证合同.主要内容", "主要内容：")),
        _lending_choice('14. 是否签订保证合同', '事实与理由.是否签订保证合同.保证方式', {'一般保证': '一般保证', '连带责任保证': '连带责任保证'}),
        _lending_choice('15. 其他担保方式', '事实与理由.其他担保方式.勾选', {True: '是', False: '否'}),
        _lending_scoped('15. 其他担保方式', '事实与理由.其他担保方式.形式', make_text_fill_rule("事实与理由.其他担保方式.形式", "形式：", "签订时间：")),
        _lending_scoped('15. 其他担保方式', '事实与理由.其他担保方式.签订时间', make_text_replace_rule('事实与理由.其他担保方式.签订时间', '签订时间：', transform=fmt_date)),
        _lending_empty_cell('16. 其他需要说明的内容 （可另附页）', '事实与理由.其他需要说明的内容'),
        _lending_scoped('17. 请求依据', '事实与理由.请求依据_合同约定', make_text_replace_rule("事实与理由.请求依据_合同约定", "合同约定：")),
        _lending_scoped('17. 请求依据', '事实与理由.请求依据_法律规定', make_text_replace_rule("事实与理由.请求依据_法律规定", "法律规定：")),
        _lending_empty_cell('18. 证据清单（可另附 页）', '事实与理由.证据清单'),
    ]

    # 09 的总述和五项好处各自定位，不让缺省总述改变选项序号。
    rules += [
        _lending_choice("是否了解调解作为非诉讼纠纷解决方式，能及时、高效、低成本、不伤和气地解决纠纷",
                        "对纠纷解决方式的意愿.是否了解调解", {"了解": "了解", "不了解": "不了解"}),
        _lending_choice("是否考虑先行调解", "对纠纷解决方式的意愿.是否考虑先行调解",
                        {"是": "是", "否": "否", "暂不确定": "暂不确定，想要了解更多内容"}),
    ]
    def rule_benefits(doc, elements):
        path = "对纠纷解决方式的意愿.是否了解先行调解好处"
        values = _get_path(elements, path)
        if values is None:
            return False
        if not isinstance(values, list) or len(values) != 5 or any(v not in ("了解", "不了解") for v in values):
            raise ValueError("09 调解好处需为五项了解/不了解数组")
        scoped = _lending_answer_doc(doc, "是否了解先行调解解决纠纷的好处")
        targets = [p for p in iter_paragraphs(scoped) if "了解□" in p.text and "不了解□" in p.text]
        if len(targets) != 5:
            raise ValueError("09 调解好处的五个选项行未匹配")
        return all(replace_option_check(p, value) for p, value in zip(targets, values))
    rules.append(rule_benefits)

    # --- 具状人/日期 ---
    rules += [
        _lending_signature_rule("具状日期", make_signature_date_rule()),
        _lending_signature_rule("具状人_签字_盖章", make_text_replace_rule("具状人_签字_盖章", "具状人（签字、盖章）：")),
    ]

    # 复合/共享规则显式绑定输入，避免模板漂移时“有值却全跳过”。
    watched = {
        "rule_qixian": ("事实与理由.借款期限.约定期限起", "事实与理由.借款期限.约定期限止"),
        "rule_lilv": ("事实与理由.借款利率.数值", "事实与理由.借款利率.单位"),
        "rule_jiekuan_time": ("事实与理由.借款提供时间", "事实与理由.借款提供金额"),
        "rule_huankuan_fangshi": ("事实与理由.还款方式",),
        "mediation[总述]": ("对纠纷解决方式的意愿.是否了解调解",),
        "mediation[好处×5]": ("对纠纷解决方式的意愿.是否了解先行调解好处",),
        "mediation[考虑调解]": ("对纠纷解决方式的意愿.是否考虑先行调解",),
        "signature[日期]": ("具状日期",),
    }
    def require_consumption(inner, paths):
        def rule(doc, elements):
            applied = inner(doc, elements)
            if not applied and any(not _is_empty_value(_get_path(elements, path)) for path in paths):
                raise ValueError(f"09 有值字段未消费：{', '.join(paths)}")
            return applied
        rule.__name__ = inner.__name__
        return rule
    rules = [require_consumption(rule, watched[rule.__name__])
             if rule.__name__ in watched else rule for rule in rules]

    allowed = {match.group(1) for rule in rules
               if (match := re.fullmatch(r"(?:replace|pick)\[(.+)\]", rule.__name__))}
    boolean_paths = {match.group(1) for rule in rules
                     if getattr(rule, "lending_boolean", False)
                     and (match := re.fullmatch(r"(?:replace|pick)\[(.+)\]", rule.__name__))}
    allowed.update({
        "当事人.原告.主体类型", "当事人.被告.主体类型", "当事人.委托诉讼代理人.0.主体类型",
        "事实与理由.借款期限.约定期限起", "事实与理由.借款期限.约定期限止",
        "事实与理由.借款利率.数值", "事实与理由.借款利率.单位",
        "事实与理由.借款提供时间", "事实与理由.借款提供金额",
        "事实与理由.还款方式", "事实与理由.还款情况.还息至", "具状日期",
        "对纠纷解决方式的意愿.是否了解调解", "对纠纷解决方式的意愿.是否考虑先行调解",
        *(f"对纠纷解决方式的意愿.是否了解先行调解好处.{i}" for i in range(5)),
    })

    def validate_09(doc, elements):
        if not isinstance(elements, dict):
            raise ValueError("09 要素必须为对象")
        parties = elements.get("当事人", {})
        if not isinstance(parties, dict):
            raise ValueError("09 当事人必须为对象")
        for role in ("原告", "被告"):
            party = parties.get(role, {})
            if not isinstance(party, dict) or party.get("主体类型", "自然人") not in ("", "自然人"):
                raise ValueError(f"09 当前只支持单个自然人{role}对象；数组和组织不得静默降级")
        agents = parties.get("委托诉讼代理人", [])
        if not isinstance(agents, list) or len(agents) > 1 or any(not isinstance(v, dict) for v in agents):
            raise ValueError("09 当前只支持最多一个代理人的数组")
        if agents and agents[0].get("主体类型", "自然人") not in ("", "自然人"):
            raise ValueError("09 代理人的主体类型只接受自然人")
        for segments, value in _iter_leaf_paths(elements):
            path = ".".join(segments)
            if not _is_empty_value(value) and path not in allowed:
                normalized = ".".join("#" if key.isdigit() else key for key in segments)
                # 保留显式debug旗标对真正未知字段的旧合同；已知但不受09支持的
                # 字段/自由填空不能绕过，主体形状/类型与锚点校验也不受旗标影响。
                if (allow_unknown_fields and normalized not in KNOWN_PATH_PATTERNS
                        and segments[0] not in ("勾选", "填空", "标签")):
                    continue
                raise ValueError(f"09 未支持字段：{path}")
            expected = bool if path in boolean_paths else str
            if not _is_empty_value(value) and type(value) is not expected:
                raise ValueError(f"09 字段类型错误：{path}（应为 {expected.__name__}）")
        for path, options in (
            ("事实与理由.借款利率.单位", ("年", "季", "月")),
            ("对纠纷解决方式的意愿.是否了解调解", ("了解", "不了解")),
            ("对纠纷解决方式的意愿.是否考虑先行调解", ("是", "否", "暂不确定")),
        ):
            value = _get_path(elements, path)
            if not _is_empty_value(value) and value not in options:
                raise ValueError(f"09 枚举值错误：{path}")
        benefits = _get_path(elements, "对纠纷解决方式的意愿.是否了解先行调解好处")
        if benefits is not None and (not isinstance(benefits, list) or len(benefits) != 5
                                    or any(v not in ("了解", "不了解") for v in benefits)):
            raise ValueError("09 调解好处需为五项了解/不了解数组")
        if _get_path(elements, "事实与理由.借款利率.单位") and not _get_path(elements, "事实与理由.借款利率.数值"):
            raise ValueError("09 借款利率仅有单位、无数值，无法写入")
        if _get_path(elements, "事实与理由.借款利率.数值") and not _get_path(elements, "事实与理由.借款利率.单位"):
            raise ValueError("09 借款利率仅有数值、无单位，无法写入；请核对原文计息周期")
        return True
    rules.insert(0, validate_09)
    return rules


# ---------------------------------------------------------------------------
# 05-离婚 规则集（与 references/case-types/05-divorce.md 对应；模板树 occurrence 勘察 2026-08-17）
# ---------------------------------------------------------------------------

def build_rules_05_divorce(tree_dir=None, elements=None) -> list[RuleFunc]:
    rules: list[RuleFunc] = []

    # --- 通用层：当事人块（05 布局：代理人插在原被告之间 → 被告 姓名=2 单位/职务/电话=2）---
    rules += build_common_party_rules({
        "姓名_被告": 2, "单位_被告": 2, "职务_被告": 2, "电话_被告": 2,
    })

    # --- 诉讼请求（05 特定）---
    sq = "诉讼请求"

    def rule_divorce_relief(doc, elements):
        names = ("离婚损害赔偿", "离婚经济补偿", "离婚经济帮助")
        values = [_get_path(elements, f"{sq}.{name}") for name in names]
        states = [v.get("勾选") if isinstance(v, dict) else None for v in values]
        # Schema 为 bool；兼容原文档明确允许的精确选项名，不把其他字符串、数值或缺省推为布尔。
        selected = [state is True or (isinstance(state, str) and state == name)
                    for name, state in zip(names, states)]
        none = all(state is False for state in states)
        if not any(selected) and not none:
            return False

        w = "{%s}" % W_NS
        label = "7. 离婚损害赔偿／离婚经济补偿／离婚经济帮助"
        normalize = lambda text: re.sub(r"\s+", "", text)
        candidates = []
        tree = doc.parts.get("word/document.xml")
        if tree is not None:
            for row in tree.iter(w + "tr"):
                cells = row.findall(w + "tc")
                if len(cells) == 2:
                    title = "".join(t.text or "" for t in cells[0].iter(Wt))
                    if normalize(title) == normalize(label):
                        candidates.append(cells[1])
        if len(candidates) != 1:
            raise ValueError(f"05 救济问题行应唯一：{label}")
        paragraphs = [Para(p) for p in candidates[0].findall(Wp)]
        expected = ["无此问题□", *(name + "□金额：" for name in names)]
        if [normalize(p.text) for p in paragraphs] != expected:
            raise ValueError(f"05 救济回答结构不匹配：{label}")
        if none:
            if not replace_option_check(paragraphs[0], "无此问题"):
                raise ValueError("05 救济总框未实际勾选")
            return True

        for name, value, chosen, paragraph in zip(names, values, selected, paragraphs[1:]):
            if not chosen:
                continue
            if not replace_option_check(paragraph, name):
                raise ValueError(f"05 救济分项未实际勾选：{name}")
            amount = value.get("金额")
            if _is_empty_value(amount):
                continue
            if not isinstance(amount, (str, int, float)) or isinstance(amount, bool):
                raise ValueError("05 救济金额应为金额文本或数值")
            if isinstance(amount, float) and not math.isfinite(amount):
                raise ValueError("05 救济金额须为有限数值")
            amount = str(amount)
            if amount.strip() and not replace_in_paragraph(paragraph, "金额：", f"金额：{amount}", replace_count=1):
                raise ValueError(f"05 救济金额未实际填入：{name}")
        return True

    def make_other_detail_rule(path, label, prefix, is_debt=False):
        """第2/3题的单一原子项：先按原选项定位，再填写本项的空白。"""
        w = "{%s}" % W_NS
        normalize = lambda text: re.sub(r"\s+", "", text)
        pattern = prefix + r"原告□\s*/\s*被告□\s*/\s*其他□\((?P<note>\s+)\);"

        def write_blank(p, start, end, value):
            # 从精确字符范围写入，保留括号、标签、方框及其本来的 run。
            cursor = 0
            inserted = False
            for node in p._p.iter(Wt):
                old = node.text or ""
                next_cursor = cursor + len(old)
                if start < next_cursor and cursor < end:
                    a, b = max(0, start - cursor), min(len(old), end - cursor)
                    node.text = old[:a] + (value if not inserted else "") + old[b:]
                    inserted = True
                cursor = next_cursor
            if not inserted:
                raise ValueError("05 财产债务说明未实际写入")

        def detail_text(raw):
            if _is_empty_value(raw):
                return None
            if not isinstance(raw, str):
                raise ValueError("05 财产债务说明和内容应为文本")
            return raw if raw.strip() else None

        def rule(doc, elements):
            v = _get_path(elements, path)
            if not isinstance(v, dict):
                return False
            selection = v.get("承担主体" if is_debt else "归属")
            known_selected = isinstance(selection, str) and selection in ("原告", "被告", "其他")
            # 未明确选择“其他”时不得将其他说明放入任何原空框；债务内容不推断承担主体。
            note = detail_text(v.get("其他说明")) if selection == "其他" else None
            content = detail_text(v.get("内容")) if is_debt else None
            if not known_selected and content is None:
                return False
            candidates = []
            tree = doc.parts.get("word/document.xml")
            if tree is not None:
                for row in tree.iter(w + "tr"):
                    cells = row.findall(w + "tc")
                    if len(cells) == 2:
                        title = "".join(t.text or "" for t in cells[0].iter(Wt))
                        if normalize(title) == normalize(label):
                            candidates.append(cells[1])
            if len(candidates) != 1:
                raise ValueError(f"05 财产债务问题行应唯一：{label}")
            paragraphs = [Para(p) for p in candidates[0].findall(Wp)]
            matches = [(p, m) for p in paragraphs if (m := re.fullmatch(pattern, p.text))]
            if len(matches) != 1:
                raise ValueError(f"05 财产债务回答结构不匹配：{path}")
            p, match = matches[0]
            # 先勾原选项，不能受随后写入的债务内容中的字面方框影响。
            if known_selected and not replace_option_check(p, selection):
                raise ValueError(f"05 财产债务选项未实际勾选：{path}")
            edits = []
            if note is not None:
                edits.append((*match.span("note"), note))
            if content is not None:
                edits.append((*match.span("content"), content))
            # 从右向左编辑，使原占位偏移不会因为更长的说明而漂移。
            for start, end, value in sorted(edits, reverse=True):
                write_blank(p, start, end, value)
            return True

        rule.__name__ = f"divorce_detail[{path}]"
        return rule

    rules += [
        # 1. 解除婚姻关系（具体主张占位替换）
        make_text_replace_rule(f"{sq}.解除婚姻关系.具体主张", "（具体主张）", append=False),
        # 2. 夫妻共同财产
        make_pick_option_rule(f"{sq}.夫妻共同财产.勾选", "有财产", ("无财产", "有财产")),
        make_other_detail_rule(f"{sq}.夫妻共同财产.房屋", "2. 夫妻共同财产", r"（1）房屋明细：归属："),
        make_other_detail_rule(f"{sq}.夫妻共同财产.汽车", "2. 夫妻共同财产", r"（2）汽车明细：归属："),
        make_other_detail_rule(f"{sq}.夫妻共同财产.存款", "2. 夫妻共同财产", r"（3）存款明细：归属："),
        make_text_replace_rule(f"{sq}.夫妻共同财产.其他", "（4）其他（按照上述样式列明）："),
        # 3. 夫妻共同债务
        make_pick_option_rule(f"{sq}.夫妻共同债务.勾选", "有债务", ("无债务", "有债务")),
        make_other_detail_rule(f"{sq}.夫妻共同债务.债务1", "3. 夫妻共同债务", r"（1）债务\s+1：(?P<content>\s+)承担主体：", is_debt=True),
        make_other_detail_rule(f"{sq}.夫妻共同债务.债务2", "3. 夫妻共同债务", r"（2）债务\s+2：(?P<content>\s+)承担主体：", is_debt=True),
        # 4. 子女直接抚养
        make_pick_option_rule(f"{sq}.子女直接抚养.勾选", "有此问题", ("无此问题", "有此问题"), occurrence=0),
        make_text_fill_rule(f"{sq}.子女直接抚养.子女1.姓名", "子女 1：", "归属"),
        make_pick_option_rule(f"{sq}.子女直接抚养.子女1.归属", "子女 1：", ("原告", "被告")),
        make_text_fill_rule(f"{sq}.子女直接抚养.子女2.姓名", "子女 2：", "归属"),
        make_pick_option_rule(f"{sq}.子女直接抚养.子女2.归属", "子女 2：", ("原告", "被告")),
        # 5. 子女抚养费
        make_pick_option_rule(f"{sq}.子女抚养费.勾选", "有此问题", ("无此问题", "有此问题"), occurrence=1),
        make_pick_option_rule(f"{sq}.子女抚养费.承担主体", "抚养费承担主体", ("原告", "被告")),
        make_text_replace_rule(f"{sq}.子女抚养费.金额及明细", "金额及明细："),
        make_text_replace_rule(f"{sq}.子女抚养费.支付方式", "支付方式："),
        # 6. 探望权
        make_pick_option_rule(f"{sq}.探望权.勾选", "有此问题", ("无此问题", "有此问题"), occurrence=2),
        make_pick_option_rule(f"{sq}.探望权.行使主体", "探望权行使主体", ("原告", "被告")),
        make_text_replace_rule(f"{sq}.探望权.行使方式", "行使方式："),
        # 7. 离婚损害赔偿／经济补偿／经济帮助
        rule_divorce_relief,
        # 8. 诉讼费用（第一处"是□ 否□"）
        make_checkbox_rule(f"{sq}.是否主张诉讼费用", "是□ 否□", occurrence=0),
        # 9. 其他请求（标题后空段）
        make_fill_after_rule(f"{sq}.其他请求", "9. 其他请求"),
    ]

    # --- 诉前保全（05 无约定管辖）---
    rules += [
        make_checkbox_rule("诉前保全.是否已经诉前保全", "保全法院：              保全时间："),
        make_text_replace_rule("诉前保全.保全法院", "保全法院："),
        make_text_fill_rule("诉前保全.保全时间", "保全时间：", "日", transform=fmt_date),
        make_text_replace_rule("诉前保全.保全案号", "保全案号："),
    ]

    # --- 事实与理由（05 特定）---
    fr = "事实与理由"
    rules += [
        make_text_replace_rule(f"{fr}.结婚时间", "结婚时间：", transform=fmt_date),
        make_text_replace_rule(f"{fr}.生育子女情况", "生育子女情况："),
        make_text_replace_rule(f"{fr}.双方生活情况", "双方生活情况："),
        make_text_replace_rule(f"{fr}.离婚事由", "离婚事由："),
        make_text_replace_rule(f"{fr}.之前有无提起过离婚诉讼", "之前有无提起过离婚诉讼："),
        make_fill_after_rule(f"{fr}.夫妻共同财产情况", "夫妻共同财产情况"),
        make_fill_after_rule(f"{fr}.夫妻共同债务情况", "夫妻共同债务情况"),
        make_text_replace_rule(
            f"{fr}.子女直接抚养情况", "（子女应归原告或者被告直接抚养的事由）", append=False),
        make_text_replace_rule(
            f"{fr}.子女抚养费情况", "（原告或者被告应支付抚养费及相应金额、支付方式的事由）", append=False),
        make_text_replace_rule(
            f"{fr}.子女探望权情况", "（不直接抚养子女一方应否享有探望权以及具体行使方式的事由）", append=False),
        make_text_replace_rule(
            f"{fr}.赔偿补偿帮助相关情况", "（符合离婚损害赔偿、离婚经济补偿或离婚经济帮助的相关事实等）", append=False),
        make_fill_after_rule(f"{fr}.其他", "8. 其他"),
        make_text_replace_rule(f"{fr}.请求依据", "（法律及司法解释的规定，要写明具体条文）", append=False),
        make_fill_after_rule(f"{fr}.证据清单", "10. 证据清单"),
    ]

    # --- 通用层：调解意愿 + 具状人 ---
    rules += build_common_mediation_rules()
    rules += [
        make_text_replace_rule("具状人_签字_盖章", "具状人（签字、盖章）："),
        make_signature_date_rule(),
    ]
    return rules





# ---------------------------------------------------------------------------
# 精调原语（v0.6 提炼，多案由复用）
# ---------------------------------------------------------------------------

def make_amount_sentence(path: str, ctx: str, prefix: str | None = None) -> RuleFunc:
    """金额句（两种形态）：
    A. 纯句段（无□）："营养费    元" → "{prefix或ctx} {值} 元"
    B. 勾选句段："是□ 支付赔偿金    元" → "是☑ 支付赔偿金 {值} 元"（保留勾选态）
    """
    def rule(doc, elements):
        v = _get_path(elements, path)
        if not v:
            return False
        # 形态 A
        for p in iter_paragraphs(doc):
            if ctx in p.text and "□" not in p.text:
                p.text = f"{prefix or ctx} {v} 元"
                return True
        # 形态 B：含□ 的"是/有 + 句子 + 元"段
        for p in iter_paragraphs(doc):
            t = p.text
            if ctx in t and "□" in t and t.strip().endswith("元"):
                lead = "是☑" if t.strip().startswith("是□") else ("有☑" if t.strip().startswith("有□") else None)
                if lead:
                    p.text = f"{lead} {prefix or ctx} {v} 元"
                    return True
        return False
    rule.__name__ = f"amt[{path}]"
    return rule


def make_date_interest_sentence(path: str, ctx: str) -> RuleFunc:
    """日期利息句（09/13 同款）："截至{date}止，{ctx短语}{利息} 元、违约金{违约金} 元"。
    elements[path] = {截至日期, 利息, 违约金}；模板段含 ctx（如"迟延支付工程款的利息"）。"""
    def rule(doc, elements):
        v = _get_path(elements, path)
        if not isinstance(v, dict):
            return False
        d = fmt_date(v.get("截至日期", ""))
        for p in iter_paragraphs(doc):
            if ctx in p.text:
                p.text = f"截至{d}止，{ctx} {v.get('利息','')} 元、违约金 {v.get('违约金','')} 元"
                return True
        return False
    rule.__name__ = f"dint[{path}]"
    return rule


def make_yes_no_pair(path: str, yes_ctx: str, no_ctx: str, detail_label: str | None = None) -> RuleFunc:
    """两段式有/无（或 是/否）：勾选段含 yes_ctx、独立"否□/无□"段含 no_ctx。
    elements[path] = {勾选: bool, 明细|内容: str}；detail_label 为 yes 段内的明细标签。"""
    _yc = re.sub(r"\s+", "", yes_ctx)
    _nc = re.sub(r"\s+", "", no_ctx)
    def rule(doc, elements):
        v = _get_path(elements, path)
        if not isinstance(v, dict):
            return False
        hit = False
        for p in iter_paragraphs(doc):
            if _yc in re.sub(r"\s+", "", p.text) and "□" in p.text:
                if v.get("勾选"):
                    hit = replace_option_check(p, "有") or replace_option_check(p, "是") or hit
                    val = v.get("内容") or v.get("明细") or v.get("费用明细")
                    if val and detail_label and detail_label in p.text:
                        hit = replace_in_paragraph(p, detail_label, f"{detail_label}{val}") or hit
                break
        if not v.get("勾选"):
            for p in iter_paragraphs(doc):
                t = p.text.strip()
                if _nc in re.sub(r"\s+", "", t) and (t.endswith("否□") or t.endswith("无□")):
                    hit = replace_option_check(p, "否") or replace_option_check(p, "无") or hit
                    break
        return hit
    rule.__name__ = f"yn[{path}]"
    return rule


def make_scoped_yes_no_pair(path: str, row_label: str, detail_label: str) -> RuleFunc:
    """按指定问题行及其回答格匹配两段式是/否，不跨行查找否框。"""
    w = "{%s}" % W_NS
    normalize = lambda text: re.sub(r"\s+", "", text)

    def rule(doc, elements):
        value = _get_path(elements, path)
        if not isinstance(value, dict) or not isinstance(value.get("勾选"), bool):
            if isinstance(value, dict):
                print(f"[fill_template] 警告：{path}.勾选 不是明确布尔值"
                      "，是/否双框留空，待核",
                      file=sys.stderr)
            return False
        tree = doc.parts.get("word/document.xml")
        if tree is None:
            return False
        answer_cells = []
        for row in tree.iter(w + "tr"):
            cells = row.findall(w + "tc")
            if len(cells) != 2:
                continue
            label = "".join(t.text or "" for t in cells[0].iter(Wt))
            if normalize(label) == normalize(row_label):
                answer_cells.append(cells[1])
        if len(answer_cells) != 1:
            return False
        paragraphs = [Para(p) for p in answer_cells[0].findall(Wp)]
        yes = [p for p in paragraphs
               if p.text.strip().startswith("是□") and p.text.count(detail_label) == 1]
        no = [p for p in paragraphs if p.text.strip() == "否□"]
        if len(yes) != 1 or len(no) != 1:
            return False
        if value["勾选"] is False:
            return replace_option_check(no[0], "否")
        if not replace_option_check(yes[0], "是"):
            return False
        detail = value.get("内容") or value.get("明细") or value.get("费用明细")
        if detail:
            return replace_in_paragraph(yes[0], detail_label, f"{detail_label}{detail}")
        return True

    rule.__name__ = f"scoped_yn[{path}]"
    return rule


def make_fee_row(path: str, fee_name: str) -> RuleFunc:
    """知产合理费用行（结构保持·布局无关版）。

    两种模板布局都支持：
    - 单段式（22 法院件）：「有□ 律师费<空白>元 … 律师费凭证：有□ 无□」
    - 分段式（官方源模板）：金额段「律师费<空白>元」+ 独立凭证段「律师费凭证：有□」
    金额经 fill_blanks 填入空白；凭证=True 勾"有□"，显式 False 勾"无□"。
    不整段重写——250612 案实测整段重写会吞掉行首"有□"等模板结构。
    elements[path] = {金额: str, 凭证: bool}。"""
    def rule(doc, elements):
        v = _get_path(elements, path)
        if not isinstance(v, dict):
            return False
        hit = False
        if v.get("金额"):
            for p in iter_paragraphs(doc):
                if fill_blanks(p, fee_name, "元", f" {v['金额']} "):
                    hit = True
                    break
        if v.get("金额") and not hit:
            # 分段式布局（官方源模板）：费名段 + 裸"元"段分离 → 金额写进"元"段
            plist = list(iter_paragraphs(doc))
            for i, p in enumerate(plist):
                if fee_name in p.text and f"{fee_name}凭证" not in p.text:
                    for q in plist[i + 1: i + 3]:
                        if q.text.strip().startswith("元"):
                            replace_in_paragraph(q, "元", f"{v['金额']} 元")
                            hit = True
                            break
                    if hit:
                        break
        ctx = f"{fee_name}凭证"
        for p in iter_paragraphs(doc):
            if ctx in p.text:
                if v.get("凭证") is True:
                    hit = replace_in_paragraph(p, f"{ctx}：有□", f"{ctx}：有☑") or hit
                elif v.get("凭证") is False:
                    # 官方模板的两个框之间可能有多格空白，且凭证前还可能有费用总框。
                    # 用凭证标签限定实际选项串，只改末尾的否定框字符。
                    pair = re.search(re.escape(f"{ctx}：有□") + r"\s*无□", p.text)
                    if pair:
                        old = pair.group()
                        hit = replace_in_paragraph(p, old, old[:-1] + "☑", replace_count=1) or hit
                break
        return hit
    rule.__name__ = f"fee[{fee_name}]"
    return rule


# ---------------------------------------------------------------------------
# 06-买卖 / 15-劳动 / 21-交通 规则集（v0.5：通用层叠加 + 案由特定）
# 模式：build_rules_NN = generic_rules.build_generic_rules(tree) + 案由特定规则
# 当事人键沿用通用语义（自然人N/法人N，顺序=模板块顺序）
# ---------------------------------------------------------------------------

def _generic_plus(tree_dir, specifics, elements=None):
    """叠加模式：**案由特定规则在前**，通用层在后。

    顺序原因：特定规则含依赖原未勾选□锚点的替换（如 24 惩罚性赔偿），
    若通用勾选先跑会把 □ 变 ☑ 导致特定规则锚失效（24 实测踩坑）。
    """
    import generic_rules
    return specifics + generic_rules.build_generic_rules(tree_dir, elements)




def _pick_in_window(path: str, anchor_ctx: str, options: tuple) -> RuleFunc:
    def rule(doc, elements):
        v = _get_path(elements, path)
        if v not in options:
            return False
        plist = list(iter_paragraphs(doc))
        for i, p in enumerate(plist):
            if anchor_ctx in p.text:
                for q in plist[i: i + 4]:
                    if f"{v}□" in q.text:
                        return replace_option_check(q, v)
                return False
        return False
    rule.__name__ = f"pickwin[{path}]"
    return rule


def build_rules_06_sale(tree_dir=None, elements=None) -> list[RuleFunc]:
    sp: list[RuleFunc] = []
    sq = "诉讼请求"
    # 1. 给付价款 / 2. 利息违约金（整段重写式）
    def rule_jiakuan(doc, elements):
        v = _get_path(elements, "诉讼请求.给付价款")
        if not v:
            return False
        w = "{%s}" % W_NS
        for tree in doc.parts.values():
            for row in tree.iter(w + "tr"):
                cells = row.findall(w + "tc")
                if len(cells) != 2:
                    continue
                label = "".join(node.text or "" for node in cells[0].iter(Wt)).strip()
                if label != "1. 给付价款（元）":
                    continue
                for node in cells[1].iter(Wt):
                    if node.text:
                        node.text = f"{v} " + node.text
                        return True
        return False
    sp.append(rule_jiakuan)

    def rule_lixijin(doc, elements):
        v = _get_path(elements, "诉讼请求.迟延利息")
        if not v:
            return False
        d = fmt_date(v.get("截至日期", ""))
        lixi, weiyue = v.get("利息", ""), v.get("违约金", "")
        for p in iter_paragraphs(doc):
            if "迟延给付价款的利息" in p.text:
                p.text = f"截至{d}止，迟延给付价款的利息 {lixi} 元、违约金 {weiyue} 元"
                return True
        return False
    sp.append(rule_lixijin)

    # 第4/5题的原问题行与回答格结构独立；只改选项框所在字符，不重写日期或标签。
    def sale_remedy_paragraphs(doc, label, expected):
        w = "{%s}" % W_NS
        normalize = lambda text: re.sub(r"\s+", "", text)
        tree = doc.parts.get("word/document.xml")
        candidates = []
        if tree is not None:
            for row in tree.iter(w + "tr"):
                cells = row.findall(w + "tc")
                if len(cells) == 2:
                    title = "".join(t.text or "" for t in cells[0].iter(Wt))
                    if normalize(title) == normalize(label):
                        candidates.append(cells[1])
        if len(candidates) != 1:
            raise ValueError(f"06 问题行应唯一：{label}")
        paragraphs = [Para(p) for p in candidates[0].findall(Wp)]
        if [normalize(p.text) for p in paragraphs] != list(expected):
            raise ValueError(f"06 回答选项结构不匹配：{label}")
        return paragraphs

    def rule_remedy(doc, elements):
        v = _get_path(elements, "诉讼请求.履行或解除")
        if _is_empty_value(v):
            return False
        options = ("继续履行", "判令解除合同", "确认买卖合同已于")
        if v not in options:
            raise ValueError("06 不支持该履行或解除选项，请回到要素核对")
        paragraphs = sale_remedy_paragraphs(doc, "5. 要求继续履行或者解除合同", (
            "继续履行□日内履行完毕付款□供货□义务",
            "判令解除合同□",
            "确认买卖合同已于年月日解除□",
        ))
        i = options.index(v)
        # “确认买卖合同已于”后的原模板日期留空；方框在“日解除”后。
        if not replace_option_check(paragraphs[i], "日解除" if i == 2 else v):
            raise ValueError("06 未实际勾选履行或解除选项")
        return True

    sp += [
        make_text_replace_rule("诉讼请求.计算方式", "计算方式："),
        make_checkbox_rule("诉讼请求.请求至实际清偿之日", "实际清偿之日止：是□"),
        # 3. 违约类型 / 损失
        make_pick_option_rule("诉讼请求.违约类型", "违约类型：", ("迟延履行", "不履行", "其他")),
        make_text_replace_rule("诉讼请求.具体情形", "具体情形："),
        make_text_replace_rule("诉讼请求.损失计算依据", "损失计算依据："),
        # 5. 继续履行 / 解除
        rule_remedy,
        # 8. 诉讼费用
        make_checkbox_rule("诉讼请求.是否主张诉讼费用", "是□ 否□", occurrence=0),
    ]

    # 4. 瑕疵责任（多选：修理/重作/更换/退货/减少价款或者报酬）
    def rule_xiaci(doc, elements):
        vs = _get_path(elements, "诉讼请求.瑕疵责任方式")
        if _is_empty_value(vs):
            return False
        allowed = ("修理", "重作", "更换", "退货", "减少价款或者报酬")
        if not isinstance(vs, list) or any(v not in allowed for v in vs):
            raise ValueError("06 不支持该瑕疵责任方式，请回到要素核对")
        paragraphs = sale_remedy_paragraphs(doc, "4. 是否对标的物的瑕疵承担责任", (
            "是□修理□重作□更换□退货□减少价款或者报酬□", "其他□:", "否□",
        ))
        # 已明确列出的子选项必须对应本题的“是”；空列表不推断“否”。
        if not replace_option_check(paragraphs[0], "是"):
            raise ValueError("06 未实际勾选瑕疵责任总框")
        for option in dict.fromkeys(vs):
            if not replace_option_check(paragraphs[0], option):
                raise ValueError("06 未实际勾选瑕疵责任子选项")
        return True
    sp.append(rule_xiaci)

    # 6/7. 担保权利 / 实现债权费用（是□ 内容：/否□ 两段式）
    def yes_no_pair(path, yes_ctx, no_ctx):
        def rule(doc, elements):
            v = _get_path(elements, path)
            if not isinstance(v, dict):
                return False
            hit = False
            for p in iter_paragraphs(doc):
                if yes_ctx in p.text and "是□" in p.text:
                    if v.get("勾选"):
                        replace_option_check(p, "是")
                        if v.get("内容") or v.get("明细"):
                            val = v.get("内容") or v.get("明细")
                            lab = "内容：" if "内容：" in yes_ctx else "费用明细："
                            if lab in p.text:
                                replace_in_paragraph(p, lab, f"{lab}{val}")
                        hit = True
                    break
            if not v.get("勾选"):
                for p in iter_paragraphs(doc):
                    if no_ctx in p.text and p.text.strip().endswith("否□"):
                        hit = replace_option_check(p, "否") or hit
                        break
            return hit
        rule.__name__ = f"yesno[{path}]"
        return rule
    sp.append(yes_no_pair("诉讼请求.担保权利", "内容：", "无□"))
    sp.append(yes_no_pair("诉讼请求.实现债权费用", "费用明细：", "无□"))

    sp += [
        # 约定管辖（有/无）
        _pick_in_window("约定管辖.有无", "合同条款及内容：", ("有", "无")),
        make_text_replace_rule("约定管辖.合同条款及内容", "合同条款及内容："),
        # 诉前保全
        make_checkbox_rule("诉前保全.是否已经诉前保全", "保全法院："),
        make_text_replace_rule("诉前保全.保全法院", "保全法院："),
        make_text_fill_rule("诉前保全.保全时间", "保全时间：", "日", transform=fmt_date),
        make_text_replace_rule("诉前保全.保全案号", "保全案号："),
        # 事实与理由标签
        make_text_replace_rule("事实与理由.出卖人", "出卖人（卖方）："),
        make_text_replace_rule("事实与理由.买受人", "买受人（买方）："),
        make_text_replace_rule("事实与理由.单价", "单价"),
        make_text_replace_rule("事实与理由.分期方式", "分期方式："),
        make_pick_option_rule("事实与理由.支付方式", "以现金□", ("现金", "转账", "票据", "其他")),
        make_pick_option_rule("事实与理由.支付节奏", "一次性□ 分期□", ("一次性", "分期")),
        make_pick_option_rule("事实与理由.违约金勾选", "违约金□", ("违约金",)),
        make_pick_option_rule("事实与理由.定金勾选", "定金□", ("定金",)),
    ]
    return _generic_plus(tree_dir, sp, elements)


def build_rules_15_labor(tree_dir=None, elements=None) -> list[RuleFunc]:
    """劳动争议：七项诉请与诉讼费用各自按原问题行定位，独立于调解意愿。"""
    w = "{%s}" % W_NS
    normalize = lambda text: re.sub(r"\s+", "", text)
    labor_items = [
        ("工资支付", "1. 是否主张工资支付"),
        ("双倍工资", "2. 是否主张未签订书面劳动合同双倍工资"),
        ("加班费", "3. 是否主张加班费"),
        ("未休年休假工资", "4. 是否主张未休年休假工资"),
        ("社保经济损失", "5. 是否主张未依法缴纳社会保险费造成的经济损失"),
        ("解除经济补偿", "6. 是否主张解除劳动合同经济补偿"),
        ("违法解除赔偿金", "7. 是否主张违法解除劳动合同赔偿金"),
    ]

    def make_labor_row(key, label, with_detail=True):
        path = f"诉讼请求.{key}"

        def rule(doc, elements):
            value = _get_path(elements, path)
            if with_detail:
                state = value.get("勾选") if isinstance(value, dict) else None
            else:
                state = value
            if not isinstance(state, bool):
                return False
            tree = doc.parts.get("word/document.xml")
            cells = []
            if tree is not None:
                for row in tree.iter(w + "tr"):
                    row_cells = row.findall(w + "tc")
                    if len(row_cells) == 2:
                        title = "".join(t.text or "" for t in row_cells[0].iter(Wt))
                        if normalize(title) == normalize(label):
                            cells.append(row_cells[1])
            # 明确选项不能在原问题行缺失、重复或选项结构漂移时静默出件。
            if len(cells) != 1:
                raise ValueError(f"15 问题行应唯一：{label}")
            paras = [Para(p) for p in cells[0].findall(Wp)]
            expected = "是□否□明细：" if with_detail else "是□否□"
            targets = [p for p in paras if normalize(p.text) == expected]
            if len(targets) != 1:
                raise ValueError(f"15 回答选项结构不匹配：{label}")
            p = targets[0]
            if not replace_option_check(p, "是" if state else "否"):
                raise ValueError(f"15 未实际勾选：{label}")
            if with_detail and state is True and value.get("明细"):
                if not replace_in_paragraph(p, "明细：", f"明细：{value['明细']}"):
                    raise ValueError(f"15 未实际填写明细：{label}")
            return True

        rule.__name__ = f"labor[{path}]"
        return rule

    sp = [make_labor_row(key, label) for key, label in labor_items]
    sp.append(make_labor_row("是否主张诉讼费用", "8. 是否主张诉讼费用", with_detail=False))
    return _generic_plus(tree_dir, sp, elements)


def build_rules_21_traffic(tree_dir=None, elements=None) -> list[RuleFunc]:
    """交通事故：金额和日期仅填充原问题行的回答格；保留模板段落及票据选项。"""
    sp: list[RuleFunc] = []
    w = "{%s}" % W_NS
    normalize = lambda text: re.sub(r"\s+", "", text)

    def answer_paragraphs(doc, label):
        tree = doc.parts.get("word/document.xml")
        cells = []
        if tree is not None:
            for row in tree.iter(w + "tr"):
                row_cells = row.findall(w + "tc")
                if len(row_cells) == 2:
                    title = "".join(t.text or "" for t in row_cells[0].iter(Wt))
                    if normalize(title) == normalize(label):
                        cells.append(row_cells[1])
        if len(cells) != 1:
            raise ValueError(f"21 问题行应唯一：{label}")
        return [Para(p) for p in cells[0].findall(Wp)]

    def match_answer(paragraphs, pattern, label):
        matches = [(p, m) for p in paragraphs if (m := re.fullmatch(pattern, p.text))]
        if len(matches) != 1:
            raise ValueError(f"21 回答占位结构不匹配：{label}")
        return matches[0]

    def write_span(p, start, end, value):
        # 匹配位置精确写入占位范围，保留占位外的每个原始 run 和文字。
        cursor = 0
        inserted = False
        for node in p._p.iter(Wt):
            old = node.text or ""
            next_cursor = cursor + len(old)
            if start < next_cursor and cursor < end:
                a, b = max(0, start - cursor), min(len(old), end - cursor)
                node.text = old[:a] + (value if not inserted else "") + old[b:]
                inserted = True
            cursor = next_cursor
        if not inserted:
            raise ValueError("21 无法写入回答占位")

    def write_fields(p, edits):
        # 从右向左替换；前面原占位的字符偏移不因更长输入而改变。
        for start, end, value in sorted(edits, reverse=True):
            write_span(p, start, end, value)

    def amount_text(value):
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise ValueError("21 金额字段应为金额文本或数值")
        value = str(value).strip()
        if value.endswith("元"):
            value = value[:-1].rstrip()
        if not value:
            raise ValueError("21 金额字段为空，请回到要素核对")
        return f" {value} "

    def amount_rewrite(key, label):
        path = f"诉讼请求.{key}"
        def rule(doc, elements):
            value = _get_path(elements, path)
            if _is_empty_value(value):
                return False
            paragraphs = answer_paragraphs(doc, label)
            pattern = re.escape(key) + r"(?P<amount>\s+)元"
            if key == "残疾赔偿金":
                pattern += r"；被扶养人生活费\s+元"
            p, m = match_answer(paragraphs, pattern, label)
            write_span(p, *m.span("amount"), amount_text(value))
            return True
        rule.__name__ = f"traffic[{path}]"
        return rule

    for key, label in [
        ("营养费", "3. 营养费"),
        ("住院伙食补助费", "4. 住院伙食补助费"),
        ("交通费", "6. 交通费"),
        ("残疾赔偿金", "7. 残疾赔偿金（含被扶养人生活费）"),
        ("精神损害抚慰金", "10. 精神损害抚慰金"),
    ]:
        sp.append(amount_rewrite(key, label))

    date_range = r"(?P<start>年\s+月\s+日)至(?P<between>\s+)(?P<end>年\s+月\s+日)"

    def date_edits(m, value):
        edits = []
        if not _is_empty_value(value.get("起")):
            edits.append((*m.span("start"), fmt_date(value["起"])))
        if not _is_empty_value(value.get("止")):
            edits.append((m.start("between"), m.end("end"), fmt_date(value["止"])))
        return edits

    def rule_yiliao(doc, elements):
        v = _get_path(elements, "诉讼请求.医疗费")
        if not isinstance(v, dict) or all(_is_empty_value(v.get(k)) for k in ("起", "止", "医院", "金额")):
            return False
        label = "1. 医疗费"
        paragraphs = answer_paragraphs(doc, label)
        # 原模板将“医院住院（门诊）”分成两个段落；不能整段重写第一段而保留重复第二段。
        p, m = match_answer(paragraphs, date_range + r"期间在(?P<hospital>\s+)医院住院（门", label)
        q, n = match_answer(paragraphs, r"诊）治疗，累计发生医疗费(?P<amount>\s+)元", label)
        if paragraphs.index(q) != paragraphs.index(p) + 1:
            raise ValueError("21 医疗费回答段顺序不匹配")
        edits = date_edits(m, v)
        if not _is_empty_value(v.get("医院")):
            if not isinstance(v["医院"], str):
                raise ValueError("21 医院字段应为文本")
            name = v["医院"].strip()
            if not name:
                raise ValueError("21 医院字段为空，请回到要素核对")
            # 原模板带“医院”后缀；兼容原来只填名称主体的输入，完整医院名不重复追加。
            edits.append((*m.span("hospital"), name[:-2] if name.endswith("医院") else name))
        write_fields(p, edits)
        if not _is_empty_value(v.get("金额")):
            write_span(q, *n.span("amount"), amount_text(v["金额"]))
        return True
    sp.append(rule_yiliao)

    def rule_wugong(doc, elements):
        v = _get_path(elements, "诉讼请求.误工费")
        if not isinstance(v, dict) or all(_is_empty_value(v.get(k)) for k in ("起", "止", "金额")):
            return False
        label = "5. 误工费"
        paragraphs = answer_paragraphs(doc, label)
        p, m = match_answer(paragraphs, date_range + r"误工费(?P<amount>\s+)元", label)
        edits = date_edits(m, v)
        if not _is_empty_value(v.get("金额")):
            edits.append((*m.span("amount"), amount_text(v["金额"])))
        write_fields(p, edits)
        return True
    sp.append(rule_wugong)

    # 证据有无（票据类）：bool true→勾"有"
    for key, ctx in [("医疗票据", "医疗费发票"), ("交通凭证", "交通费凭证")]:
        def make_evid(key=key, ctx=ctx):
            def rule(doc, elements):
                v = _get_path(elements, f"诉讼请求.{key}")
                if not isinstance(v, bool):
                    return False
                for p in iter_paragraphs(doc):
                    if ctx in p.text and "有□" in p.text:
                        return replace_option_check(p, "有" if v else "无")
                return False
            rule.__name__ = f"traffic[{key}]"
            return rule
        sp.append(make_evid())

    def rule_feiyong(doc, elements):
        v = _get_path(elements, "诉讼请求.是否主张诉讼费用")
        if not isinstance(v, bool):
            return False
        cnt = 0
        hit = False
        for p in iter_paragraphs(doc):
            t = p.text.strip()
            if t.startswith("是□ 否□"):
                cnt += 1
                if cnt == 2:  # 第 12 项 其他费用（诉讼费鉴定费）后那处
                    hit = replace_option_check(p, "是" if v else "否")
                    break
        return hit
    sp.append(rule_feiyong)
    return _generic_plus(tree_dir, sp, elements)



# ---------------------------------------------------------------------------
# 档1 知产/技术商事六案由（v0.6）：22 著作权 / 23 商标 / 27 商秘 / 24 专利 / 28 技术合同 / 13 建工
# 大勾选群（赔偿计算/权属/侵权方式等）走通用勾选机制 elements["勾选"]；
# 精调补充：金额句、合理费用行、日期利息句、两段式有/无、特征标签。
# ---------------------------------------------------------------------------

def _ip_specifics(economic_ctx: str, fees: tuple = ("律师费", "取证费", "差旅费")) -> list:
    """知产案由共用诉讼请求规则；fees 按模板费用名（27 商秘为公证费）。"""
    sp = [make_amount_sentence("诉讼请求.经济损失", economic_ctx),
          make_text_replace_rule("诉讼请求.计算依据或参考因素", "计算依据或参考因素："),
          make_text_replace_rule("诉讼请求.侵权链接", "侵权链接 / 标题：")]
    for f in fees:
        sp.append(make_fee_row(f"诉讼请求.{f}", f))
    sp.append(make_checkbox_rule("诉讼请求.是否主张诉讼费用", "是□ 否□", occurrence=0))
    return sp


def _pick_in_window_rules(path: str, anchor_ctx: str, options: tuple) -> RuleFunc:
    """锚段后 4 段窗口内勾选项（继续履行/判令解除…选项可能在后续段）。"""
    def rule(doc, elements):
        v = _get_path(elements, path)
        if v not in options:
            return False
        plist = list(iter_paragraphs(doc))
        for i, p in enumerate(plist):
            if anchor_ctx in p.text:
                for q in plist[i: i + 4]:
                    if f"{v}□" in q.text:
                        return replace_option_check(q, v)
                return False
        return False
    rule.__name__ = f"pickw[{path}]"
    return rule


# ---------------------------------------------------------------------------
# v0.8：上册余案由 + 中册补充（12 案由）。策略：复用原语（金额句/两段式/勾选）
# + 通用勾选机制 elements["勾选"] 兜底；复杂定制场景由用户按骨架补 elements。
# ---------------------------------------------------------------------------

def build_rules_07_house_sale(tree_dir=None, elements=None) -> list[RuleFunc]:
    """07 房屋买卖：合同效力/具体主张走通用勾选 + 管辖/保全。"""
    return _generic_plus(tree_dir, [
        make_pick_option_rule("约定管辖.有无", "合同条款及内容：", ("有", "无")),
        make_text_replace_rule("约定管辖.合同条款及内容", "合同条款及内容："),
        make_checkbox_rule("诉前保全.是否已经诉前保全", "保全法院："),
        make_text_replace_rule("诉前保全.保全法院", "保全法院："),
        make_text_fill_rule("诉前保全.保全时间", "保全时间：", "日", transform=fmt_date),
        make_text_replace_rule("诉前保全.保全案号", "保全案号："),
    ], elements)


def build_rules_11_lease(tree_dir=None, elements=None) -> list[RuleFunc]:
    """11 房屋租赁：迟延租金利息句 + 原第4题解除合同及确认日期 + 管辖/保全。"""
    def rule_termination(doc, elements):
        v = _get_path(elements, "诉讼请求.解除合同")
        if not isinstance(v, dict) or not isinstance(v.get("勾选"), bool):
            return False
        state = v["勾选"]

        # 日期只有明确请求解除时才写；缺省保持原占位，不从日期推断请求。
        confirmed_date = None
        raw_date = v.get("确认合同于")
        if state and not _is_empty_value(raw_date):
            if not isinstance(raw_date, str):
                raise ValueError("11 解除合同确认日期应为有效日历日期")
            if raw_date.strip():
                formatted = fmt_date(raw_date.strip())
                match = re.fullmatch(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", formatted)
                if not match:
                    raise ValueError("11 解除合同确认日期应为有效日历日期")
                confirmed_date = f"{match.group(1)}年{int(match.group(2))}月{int(match.group(3))}日"

        w = "{%s}" % W_NS
        label = "4. 请求解除合同"
        normalize = lambda text: re.sub(r"\s+", "", text)
        tree = doc.parts.get("word/document.xml")
        cells = []
        if tree is not None:
            for row in tree.iter(w + "tr"):
                row_cells = row.findall(w + "tc")
                if len(row_cells) == 2:
                    title = "".join(t.text or "" for t in row_cells[0].iter(Wt))
                    if normalize(title) == normalize(label):
                        cells.append(row_cells[1])
        if len(cells) != 1:
            raise ValueError(f"11 解除合同问题行应唯一：{label}")
        paragraphs = [Para(p) for p in cells[0].findall(Wp)]
        positives = [(p, m) for p in paragraphs
                     if (m := re.fullmatch(r"是□\s+确认合同于(?P<date>\s+年\s+月\s+日)解除", p.text))]
        negatives = [p for p in paragraphs if p.text.strip() == "否□"]
        if len(paragraphs) != 2 or len(positives) != 1 or len(negatives) != 1:
            raise ValueError(f"11 解除合同回答结构不匹配：{label}")
        if positives[0][0] is not paragraphs[0] or negatives[0] is not paragraphs[1]:
            raise ValueError(f"11 解除合同回答结构不匹配：{label}")
        if state:
            p, match = positives[0]
            if not replace_option_check(p, "是"):
                raise ValueError("11 未实际勾选请求解除合同")
            if confirmed_date is not None:
                if not replace_in_paragraph(p, match.group("date"), f" {confirmed_date}", replace_count=1):
                    raise ValueError("11 未实际填写解除合同确认日期")
        elif not replace_option_check(negatives[0], "否"):
            raise ValueError("11 未实际勾选不请求解除合同")
        return True

    return _generic_plus(tree_dir, [
        make_date_interest_sentence("诉讼请求.迟延租金利息", "迟延支付租金的利息"),
        make_checkbox_rule("诉讼请求.请求至实际清偿之日", "实际清偿之日止：是□"),
        rule_termination,
        make_yes_no_pair("诉讼请求.担保权利", "是□ 内容：", "否□", "内容："),
        make_yes_no_pair("诉讼请求.实现债权费用", "是□ 内容：", "否□", "内容："),
        make_pick_option_rule("约定管辖.有无", "合同条款及内容：", ("有", "无")),
        make_text_replace_rule("约定管辖.合同条款及内容", "合同条款及内容："),
        make_checkbox_rule("诉前保全.是否已经诉前保全", "保全法院："),
        make_text_replace_rule("诉前保全.保全法院", "保全法院："),
        make_text_fill_rule("诉前保全.保全时间", "保全时间：", "日", transform=fmt_date),
        make_text_replace_rule("诉前保全.保全案号", "保全案号："),
    ], elements)


def build_rules_14_property(tree_dir=None, elements=None) -> list[RuleFunc]:
    """14 物业：原第1/2题日期、金额占位与第2/3题独立选项。"""
    w = "{%s}" % W_NS
    normalize = lambda text: re.sub(r"\s+", "", text)

    def answer_paragraphs(doc, label, expected_count):
        candidates = []
        tree = doc.parts.get("word/document.xml")
        if tree is not None:
            for row in tree.iter(w + "tr"):
                cells = row.findall(w + "tc")
                if len(cells) == 2:
                    title = "".join(t.text or "" for t in cells[0].iter(Wt))
                    if normalize(title) == normalize(label):
                        candidates.append(cells[1])
        if len(candidates) != 1:
            raise ValueError(f"14 问题行应唯一：{label}")
        paragraphs = [Para(p) for p in candidates[0].findall(Wp)]
        if len(paragraphs) != expected_count:
            raise ValueError(f"14 回答占位结构不匹配：{label}")
        return paragraphs

    def write_blank(p, start, end, value):
        # 只编辑实际占位空白的字符范围；年/月/日、币种和其余文字保持原 run。
        cursor = 0
        inserted = False
        for node in p._p.iter(Wt):
            old = node.text or ""
            next_cursor = cursor + len(old)
            if start < next_cursor and cursor < end:
                a, b = max(0, start - cursor), min(len(old), end - cursor)
                node.text = old[:a] + (value if not inserted else "") + old[b:]
                inserted = True
            cursor = next_cursor
        if not inserted:
            raise ValueError("14 未实际填入回答占位")

    def make_amount_row(path, label, name, count):
        def rule(doc, elements):
            v = _get_path(elements, path)
            if not isinstance(v, dict):
                return False
            raw_date, raw_amount = v.get("截至日期"), v.get("金额")
            if _is_empty_value(raw_date) and _is_empty_value(raw_amount):
                return False
            p = answer_paragraphs(doc, label, count)[0]
            pattern = r"截至(?P<year>\s+)年(?P<month>\s+)月(?P<day>\s+)日止，" + re.escape(name) + r"(?P<amount>\s+)元"
            match = re.fullmatch(pattern, p.text)
            if not match:
                raise ValueError(f"14 回答占位结构不匹配：{label}")
            edits = []
            if not _is_empty_value(raw_date):
                if not isinstance(raw_date, str):
                    raise ValueError("14 截至日期应为有效日历日期")
                if raw_date.strip():
                    formatted = fmt_date(raw_date.strip())
                    d = re.fullmatch(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", formatted)
                    if not d:
                        raise ValueError("14 截至日期应为有效日历日期")
                    for slot, value in (("year", d.group(1)), ("month", str(int(d.group(2)))), ("day", str(int(d.group(3))))):
                        edits.append((*match.span(slot), value))
            if not _is_empty_value(raw_amount):
                if not isinstance(raw_amount, (str, int, float)) or isinstance(raw_amount, bool):
                    raise ValueError("14 金额字段应为金额文本或数值")
                if isinstance(raw_amount, float) and not math.isfinite(raw_amount):
                    raise ValueError("14 数值型金额须为有限数值")
                amount = str(raw_amount).strip()
                if amount.endswith("元"):
                    amount = amount[:-1].rstrip()
                if not amount:
                    raise ValueError("14 金额字段为空，请回到要素核对")
                edits.append((*match.span("amount"), f" {amount} "))
            # 从右向左写；更长的金额或日期不会改变先前占位的偏移。
            for start, end, value in sorted(edits, reverse=True):
                write_blank(p, start, end, value)
            return bool(edits)

        rule.__name__ = f"damt[{path}]"
        return rule

    def make_choice_row(path, label, count, index, expected):
        def rule(doc, elements):
            value = _get_path(elements, path)
            if not isinstance(value, bool):
                return False
            paragraph = answer_paragraphs(doc, label, count)[index]
            if normalize(paragraph.text) != expected:
                raise ValueError(f"14 回答占位结构不匹配：{label}")
            if not replace_option_check(paragraph, "是" if value else "否"):
                raise ValueError(f"14 未实际勾选：{label}")
            return True
        rule.__name__ = f"property_choice[{path}]"
        return rule

    return _generic_plus(tree_dir, [
        make_amount_row("诉讼请求.尚欠物业费", "1. 物业费", "尚欠物业费", 1),
        make_amount_row("诉讼请求.违约金", "2. 违约金", "欠逾期物业费的违约金", 2),
        make_choice_row("诉讼请求.请求至实际清偿之日", "2. 违约金", 2, 1, "是否请求支付至实际清偿之日止：是□否□"),
        make_choice_row("诉讼请求.是否主张诉讼费用", "3. 是否主张诉讼费用", 1, 0, "是□否□"),
        make_pick_option_rule("约定管辖.有无", "合同条款及内容：", ("有", "无")),
        make_text_replace_rule("约定管辖.合同条款及内容", "合同条款及内容："),
        make_checkbox_rule("诉前保全.是否已经诉前保全", "保全法院："),
        make_text_replace_rule("诉前保全.保全法院", "保全法院："),
        make_text_fill_rule("诉前保全.保全时间", "保全时间：", "日", transform=fmt_date),
        make_text_replace_rule("诉前保全.保全案号", "保全案号："),
    ], elements)


def build_rules_12_lease_finance(tree_dir=None, elements=None) -> list[RuleFunc]:
    """12 融资租赁：第2题共用日期及独立金额原答格 + 履行或解除窗口勾选。"""
    w = "{%s}" % W_NS
    label = "2. 违约金、滞纳金、损害赔偿金"
    path = "诉讼请求.违约金滞纳金"

    def confirmed_date(raw):
        if _is_empty_value(raw):
            return None
        if not isinstance(raw, str):
            raise ValueError("12 截至日期应为有效日历日期")
        if not raw.strip():
            return None
        formatted = fmt_date(raw.strip())
        match = re.fullmatch(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", formatted)
        if not match:
            raise ValueError("12 截至日期应为有效日历日期")
        return tuple(int(value) for value in match.groups())

    def confirmed_amount(raw):
        if _is_empty_value(raw):
            return None
        if not isinstance(raw, (str, int, float)) or isinstance(raw, bool):
            raise ValueError("12 金额字段应为金额文本或数值")
        if isinstance(raw, float) and not math.isfinite(raw):
            raise ValueError("12 数值型金额须为有限数值")
        amount = str(raw).strip()
        if amount.endswith("元"):
            amount = amount[:-1].rstrip()
        if not amount:
            raise ValueError("12 金额字段为空，请回到要素核对")
        return amount

    def write_blank(p, start, end, value):
        # 仅编辑原占位字符；原标签、日期单位、第三项及后续期间 run 保持。
        cursor = 0
        inserted = False
        for node in p._p.iter(Wt):
            old = node.text or ""
            next_cursor = cursor + len(old)
            if start < next_cursor and cursor < end:
                a, b = max(0, start - cursor), min(len(old), end - cursor)
                node.text = old[:a] + (value if not inserted else "") + old[b:]
                inserted = True
            cursor = next_cursor
        if not inserted:
            raise ValueError("12 未实际填入第2题回答占位")

    def rule_penalty_slots(doc, elements):
        active = {}
        for name, slot in (("违约金", "penalty"), ("滞纳金", "late")):
            raw = _get_path(elements, f"{path}.{name}")
            if not isinstance(raw, dict):
                continue
            cutoff = confirmed_date(raw.get("截至日期"))
            amount = confirmed_amount(raw.get("金额"))
            if cutoff is not None or amount is not None:
                active[slot] = (cutoff, amount)
        if not active:
            return False
        dates = {cutoff for cutoff, _ in active.values()}
        if len(dates) != 1:
            raise ValueError("12 第2题仅有一个截至日期；已给两项日期不一致或一项待核，请先核对")
        cutoff = next(iter(dates))

        tree = doc.parts.get("word/document.xml")
        matches = []
        if tree is not None:
            for row in tree.iter(w + "tr"):
                cells = row.findall(w + "tc")
                if len(cells) == 2:
                    title = "".join(t.text or "" for t in cells[0].iter(Wt))
                    if re.sub(r"\s+", "", title) == re.sub(r"\s+", "", label):
                        matches.append(cells[1])
        if len(matches) != 1:
            raise ValueError("12 第2题问题行应唯一")
        paragraphs = matches[0].findall(Wp)
        if len(paragraphs) != 2 or Para(paragraphs[1]).text != "明细：":
            raise ValueError("12 第2题回答占位结构不匹配")
        p = Para(paragraphs[0])
        pattern = (r"截至(?P<year>\s+)年(?P<month>\s+)月(?P<day>\s+)日止，"
                   r"违约金(?P<penalty>\s+)元，滞纳金(?P<late>\s+)元，损害赔\s*偿金\s+元；"
                   r"自\s+之后的违约金、滞纳金、损害赔偿金，以\s+元为\s*基数按照\s+标准计算至全部款项实际付清之日")
        match = re.fullmatch(pattern, p.text)
        if not match:
            raise ValueError("12 第2题回答占位结构不匹配")
        edits = []
        if cutoff is not None:
            for slot, value in zip(("year", "month", "day"), (f"{cutoff[0]:04d}", str(cutoff[1]), str(cutoff[2]))):
                edits.append((*match.span(slot), value))
        for slot, (_, amount) in active.items():
            if amount is not None:
                edits.append((*match.span(slot), f" {amount} "))
        for first, last, value in sorted(edits, reverse=True):
            write_blank(p, first, last, value)
        return bool(edits)

    return _generic_plus(tree_dir, [
        rule_penalty_slots,
        make_checkbox_rule("诉讼请求.请求至实际清偿之日", "实际清偿之日止：是□"),
        _pick_in_window_rules("诉讼请求.履行或解除", "继续履行□",
                              ("继续履行", "判令解除融资租赁合同", "确认融资租赁合同已于")),
        make_scoped_yes_no_pair("诉讼请求.担保权利", "6. 是否主张担保权利", "内容："),
        make_scoped_yes_no_pair("诉讼请求.实现债权费用", "7. 是否主张实现债权的费用", "费用明细："),
        make_pick_option_rule("约定管辖.有无", "合同条款及内容：", ("有", "无")),
        make_text_replace_rule("约定管辖.合同条款及内容", "合同条款及内容："),
        make_checkbox_rule("诉前保全.是否已经诉前保全", "保全法院："),
        make_text_replace_rule("诉前保全.保全法院", "保全法院："),
        make_text_fill_rule("诉前保全.保全时间", "保全时间：", "日", transform=fmt_date),
        make_text_replace_rule("诉前保全.保全案号", "保全案号："),
    ], elements)


def build_rules_16_securities_fraud(tree_dir=None, elements=None) -> list[RuleFunc]:
    """16 证券虚假陈述：投资差额损失 + 责任主体两段式。"""
    return _generic_plus(tree_dir, [
        make_amount_sentence("诉讼请求.投资差额损失", "投资差额损失"),
        make_yes_no_pair("诉讼请求.责任主体", "是□ 责任主体及责任范围：", "否□", "责任主体及责任范围"),
        make_yes_no_pair("诉讼请求.实现债权费用", "是□ 费用明细：", "否□", "费用明细："),
        make_checkbox_rule("诉讼请求.是否主张诉讼费用", "是□ 否□", occurrence=0),
        make_pick_option_rule("约定管辖.有无", "合同条款及内容：", ("有", "无")),
        make_text_replace_rule("约定管辖.合同条款及内容", "合同条款及内容："),
        make_checkbox_rule("诉前保全.是否已经诉前保全", "保全法院："),
        make_text_replace_rule("诉前保全.保全法院", "保全法院："),
        make_text_fill_rule("诉前保全.保全时间", "保全时间：", "日", transform=fmt_date),
        make_text_replace_rule("诉前保全.保全案号", "保全案号："),
    ], elements)


def _insurance_common(claim_name: str) -> list[RuleFunc]:
    """保险类案由（17/18/20）共用：原第1诉请金额 + 费用两段式 + 管辖/保全。"""
    def rule_claim_amount(doc, elements):
        value = _get_path(elements, "诉讼请求.保险金")
        if _is_empty_value(value):
            return False
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise ValueError("保险诉请金额应为金额文本或数值")
        amount = str(value).strip()
        if amount.endswith("元"):
            amount = amount[:-1].rstrip()
        if not amount:
            raise ValueError("保险诉请金额为空，请回到要素核对")

        # 结构化键仍是保险金；17/18原问题为“理赔款”，20为“保险金”。
        # 不全局搜索“保险金”子串，以免误覆盖“保险金额”等事实字段。
        w = "{%s}" % W_NS
        normalize = lambda text: re.sub(r"\s+", "", text)
        label = f"1. {claim_name}"
        tree = doc.parts.get("word/document.xml")
        candidates = []
        if tree is not None:
            for row in tree.iter(w + "tr"):
                cells = row.findall(w + "tc")
                if len(cells) == 2:
                    title = "".join(t.text or "" for t in cells[0].iter(Wt))
                    if normalize(title) == normalize(label):
                        candidates.append(cells[1])
        if len(candidates) != 1:
            raise ValueError(f"保险诉请问题行应唯一：{label}")
        # 只匹配本回答格的直接金额段；人身保险的细明含嵌套表，不触及。
        pattern = re.escape(f"支付{claim_name}") + r"(?P<amount>\s+)元（人民币，下同；如外币需特别注明）"
        paragraphs = [Para(p) for p in candidates[0].findall(Wp)]
        matches = [(p, m) for p in paragraphs if (m := re.fullmatch(pattern, p.text))]
        if len(matches) != 1:
            raise ValueError(f"保险诉请金额占位结构不匹配：{label}")
        p, match = matches[0]
        if not replace_in_paragraph(p, match.group("amount"), f" {amount} ", replace_count=1):
            raise ValueError(f"保险诉请金额未实际填入：{label}")
        return True

    rule_claim_amount.__name__ = "amt[诉讼请求.保险金]"
    return [
        rule_claim_amount,
        make_checkbox_rule("诉讼请求.请求至实际清偿之日", "实际清偿之日止：是□"),
        make_yes_no_pair("诉讼请求.实现债权费用", "是□ 费用明细：", "否□", "费用明细："),
        make_checkbox_rule("诉讼请求.是否主张诉讼费用", "是□ 否□", occurrence=0),
        make_pick_option_rule("约定管辖.有无", "合同条款及内容：", ("有", "无")),
        make_text_replace_rule("约定管辖.合同条款及内容", "合同条款及内容："),
        make_checkbox_rule("诉前保全.是否已经诉前保全", "保全法院："),
        make_text_replace_rule("诉前保全.保全法院", "保全法院："),
        make_text_fill_rule("诉前保全.保全时间", "保全时间：", "日", transform=fmt_date),
        make_text_replace_rule("诉前保全.保全案号", "保全案号："),
    ]


def build_rules_17_property_loss(tree_dir=None, elements=None) -> list[RuleFunc]:
    """17 财产损失保险。"""
    return _generic_plus(tree_dir, _insurance_common("理赔款"), elements)


def build_rules_18_liability(tree_dir=None, elements=None) -> list[RuleFunc]:
    """18 责任保险。"""
    return _generic_plus(tree_dir, _insurance_common("理赔款"), elements)


def build_rules_20_personal(tree_dir=None, elements=None) -> list[RuleFunc]:
    """20 人身保险。"""
    return _generic_plus(tree_dir, _insurance_common("保险金"), elements)


def build_rules_19_guarantee(tree_dir=None, elements=None) -> list[RuleFunc]:
    """19 保证保险：保险费违约金句 + 后续起算日 + 履行/解除。"""
    return _generic_plus(tree_dir, [
        make_date_interest_sentence("诉讼请求.保险费违约金", "保险费、违约金等共计"),
        make_text_replace_rule("诉讼请求.后续起算日", "自 年 月 日之后的保险费、违约金等各项费用按照保证保险合同"),
        make_yes_no_pair("诉讼请求.实现债权费用", "是□ 费用明细：", "否□", "费用明细："),
        make_checkbox_rule("诉讼请求.是否主张诉讼费用", "是□ 否□", occurrence=0),
        make_pick_option_rule("约定管辖.有无", "合同条款及内容：", ("有", "无")),
        make_text_replace_rule("约定管辖.合同条款及内容", "合同条款及内容："),
        make_checkbox_rule("诉前保全.是否已经诉前保全", "保全法院："),
        make_text_replace_rule("诉前保全.保全法院", "保全法院："),
        make_text_fill_rule("诉前保全.保全时间", "保全时间：", "日", transform=fmt_date),
        make_text_replace_rule("诉前保全.保全案号", "保全案号："),
    ], elements)


def build_rules_25_design_patent(tree_dir=None, elements=None) -> list[RuleFunc]:
    """25 外观设计专利：停止侵权 + 经济损失 + 合理费用。"""
    return _generic_plus(tree_dir, [
        make_amount_sentence("诉讼请求.经济损失", "经济损失"),
        make_text_replace_rule("诉讼请求.计算依据或参考因素", "计算依据或参考因素："),
        make_fee_row("诉讼请求.律师费", "律师费"),
        make_yes_no_pair("诉讼请求.停止侵权", "有□ 内容：", "无□", "内容："),
        make_checkbox_rule("诉讼请求.是否主张诉讼费用", "是□ 否□", occurrence=0),
    ], elements)


def build_rules_29_unfair_competition(tree_dir=None, elements=None) -> list[RuleFunc]:
    """29 不正当竞争：停止侵权 + 经济损失 + 调查取证费。"""
    return _generic_plus(tree_dir, [
        make_amount_sentence("诉讼请求.经济损失", "经济损失"),
        make_text_replace_rule("诉讼请求.计算依据或参考因素", "计算依据或参考因素："),
        make_fee_row("诉讼请求.律师费", "律师费"),
        make_fee_row("诉讼请求.调查取证费", "调查取证费"),
        make_yes_no_pair("诉讼请求.停止侵权", "有□ 内容：", "无□", "内容："),
        make_checkbox_rule("诉讼请求.是否主张诉讼费用", "是□ 否□", occurrence=0),
    ], elements)


def build_rules_30_civil_monopoly(tree_dir=None, elements=None) -> list[RuleFunc]:
    """30 民事垄断：停止侵权 + 经济损失 + 律师费/调查费。树名"30-垄断纠纷-民事起诉状"。"""
    return _generic_plus(tree_dir, [
        make_amount_sentence("诉讼请求.经济损失", "经济损失"),
        make_text_replace_rule("诉讼请求.计算依据或参考因素", "计算依据或参考因素："),
        make_pick_option_rule("诉讼请求.律师费勾选", "律师费□", ("律师费",)),
        make_pick_option_rule("诉讼请求.调查费勾选", "调查费□", ("调查费",)),
        make_yes_no_pair("诉讼请求.停止侵权", "有□ 内容：", "无□", "内容："),
        make_checkbox_rule("诉讼请求.是否主张诉讼费用", "是□ 否□", occurrence=0),
    ], elements)


# ---------------------------------------------------------------------------
# v0.9：60 强制执行（诉讼案件必备）+ 31-35 知产行政五案由
# ---------------------------------------------------------------------------

def build_rules_60_enforcement(tree_dir=None, elements=None) -> list[RuleFunc]:
    """60 强制执行申请书：执行依据（文书类型勾选+机构/案号/生效日期/判项）+ 申请执行事项。"""
    sp = []
    # 执行依据文书类型勾选（判决书/裁定书/调解书…）
    sp.append(make_pick_option_rule("执行依据.文书类型", "民事类：",
                                    ("判决书", "裁定书", "调解书", "支付令", "裁决书")))
    # 执行依据作出机构 / 案由 / 文书号 / 生效日期 / 判项主文：标题后空段填入
    sp += [
        make_fill_after_rule("执行依据.作出机构", "执行依据作出机构"),
        make_fill_after_rule("执行依据.案由", "案 由"),
        make_fill_after_rule("执行依据.案由", "案    由"),
        make_fill_after_rule("执行依据.文书号", "文书号"),
        make_fill_after_rule("执行依据.判项主文", "执行依据判项主文"),
    ]
    # 生效日期：标题后紧跟"年 月 日"段
    def rule_60_date(doc, elements_):
        v = _get_path(elements_, "执行依据.生效日期")
        if not v:
            return False
        plist = list(iter_paragraphs(doc))
        for i, p in enumerate(plist):
            if "生效日期" in p.text:
                for q in plist[i + 1: i + 3]:
                    if "年" in q.text and "月" in q.text and "日" in q.text and "□" not in q.text:
                        q.text = fmt_date(v)
                        return True
                break
        return False
    sp.append(rule_60_date)
    # 申请执行事项勾选（金钱给付/本金/利息/行为执行…）
    sp.append(make_pick_option_rule("申请执行事项.类型", "金钱给付□",
                                    ("金钱给付", "本金", "一般债务利息", "迟延履行利息",
                                     "其他费用", "行为执行", "交付特定物", "其他")))
    # 申请执行事项金额
    sp.append(make_text_replace_rule("申请执行事项.金额", "本金□:"))
    # 保全
    sp += [
        _pick_in_window("保全.有无", "保全案号：", ("有", "无")),
        make_text_replace_rule("保全.保全案号", "保全案号："),
    ]
    # 银行账户（申请执行人收款信息）
    sp += [
        make_text_replace_rule("当事人.自然人1.银行账号", "银行账号："),
        make_text_replace_rule("当事人.自然人1.开户名", "开户名："),
        make_text_replace_rule("当事人.自然人1.开户行", "开户行："),
    ]
    return _generic_plus(tree_dir, sp, elements)


def _ip_admin_specifics() -> list[RuleFunc]:
    """知产行政五案由（31-35）共用：被告=国家知识产权局/商标局等行政机关，法人块渲染。"""
    return [
        # 诉讼请求通常简单（撤销被诉决定+重新作出），走通用勾选
        make_fill_after_rule("诉讼请求.具体请求", "诉讼请求"),
        # 事实与理由：被诉决定文号 + 裁定理由 标题后空段
        make_fill_after_rule("事实与理由.被诉决定", "被诉决定"),
        make_fill_after_rule("事实与理由.事实理由", "事实与理由"),
    ]


def build_rules_31_tm_rejection(tree_dir=None, elements=None) -> list[RuleFunc]:
    """31 商标申请驳回复审。"""
    return _generic_plus(tree_dir, _ip_admin_specifics(), elements)


def build_rules_32_tm_cancellation(tree_dir=None, elements=None) -> list[RuleFunc]:
    """32 商标撤销复审行政纠纷。"""
    return _generic_plus(tree_dir, _ip_admin_specifics(), elements)


def build_rules_33_tm_invalidity(tree_dir=None, elements=None) -> list[RuleFunc]:
    """33 商标无效行政纠纷。"""
    return _generic_plus(tree_dir, _ip_admin_specifics(), elements)


def build_rules_34_patent_rejection(tree_dir=None, elements=None) -> list[RuleFunc]:
    """34 专利申请驳回复审行政纠纷。"""
    return _generic_plus(tree_dir, _ip_admin_specifics(), elements)


def build_rules_35_patent_invalidity(tree_dir=None, elements=None) -> list[RuleFunc]:
    """35 专利无效行政纠纷。"""
    return _generic_plus(tree_dir, _ip_admin_specifics(), elements)


# ---------------------------------------------------------------------------
# v0.10：执行类 61-68 八案由（共用工厂：身份勾选 + 执行依据 + 异议/复议事项）
# ---------------------------------------------------------------------------

def _enforcement_doc_specifics(role_ctx: str) -> list[RuleFunc]:
    """执行类申请书共用规则。role_ctx = 身份勾选段锚（如"身份：申请执行人□"或"身份：被执行人□"）。"""
    return [
        # 申请人/异议人身份勾选（申请执行人/被执行人/利害关系人/案外人/其他）
        make_pick_option_rule("身份.类型", role_ctx,
                              ("申请执行人", "被执行人", "利害关系人", "案外人", "其他",
                               "单位被执行人的法定代表人", "单位被执行人的负责人",
                               "单位被执行人的影响债务履行的直接责任人", "单位被执行人的实际控制人")),
        # 执行依据（机构/案号/生效日期）
        make_fill_after_rule("执行依据.作出机构", "执行依据作出机构"),
        make_fill_after_rule("执行依据.文书号", "文书号"),
        make_fill_after_rule("执行依据.判项主文", "判项主文"),
        # 银行账户
        make_text_replace_rule("当事人.自然人1.银行账号", "银行账号："),
        make_text_replace_rule("当事人.自然人1.开户名", "开户名："),
        make_text_replace_rule("当事人.自然人1.开户行", "开户行："),
    ]


def build_rules_61_limit_lift(tree_dir=None, elements=None) -> list[RuleFunc]:
    """61 暂时解除乘坐飞机高铁限制措施。"""
    specifics = _enforcement_doc_specifics("身份：被执行人□") + [
        make_fill_after_rule(
            "申请事项.理由", "需要赴外地从事生产经营、务工等活动"
        ),
    ]
    return _generic_plus(tree_dir, specifics, elements)


def build_rules_62_distribution(tree_dir=None, elements=None) -> list[RuleFunc]:
    """62 参与分配申请书。"""
    return _generic_plus(tree_dir, _enforcement_doc_specifics("身份：申请执行人□"), elements)


def build_rules_63_guarantee(tree_dir=None, elements=None) -> list[RuleFunc]:
    """63 执行担保申请书。"""
    specifics = _enforcement_doc_specifics("身份：被执行人□") + [
        make_fill_after_rule("担保信息.担保范围", "担保范围"),
    ]
    return _generic_plus(tree_dir, specifics, elements)


def build_rules_64_preemption(tree_dir=None, elements=None) -> list[RuleFunc]:
    """64 确认优先购买权。"""
    specifics = _enforcement_doc_specifics("身份：申请执行人□") + [
        make_fill_after_rule("申请事项.优先购买理由", "申请优先购买理由"),
    ]
    return _generic_plus(tree_dir, specifics, elements)


def build_rules_65_objection(tree_dir=None, elements=None) -> list[RuleFunc]:
    """65 执行异议申请书。"""
    return _generic_plus(tree_dir, _enforcement_doc_specifics("身份：申请执行人□"), elements)


def build_rules_66_reconsideration(tree_dir=None, elements=None) -> list[RuleFunc]:
    """66 执行复议申请书。"""
    return _generic_plus(tree_dir, _enforcement_doc_specifics("身份：申请执行人□"), elements)


def build_rules_67_supervision(tree_dir=None, elements=None) -> list[RuleFunc]:
    """67 执行监督申请书。"""
    return _generic_plus(tree_dir, _enforcement_doc_specifics("身份：申请执行人□"), elements)


def build_rules_68_non_execution(tree_dir=None, elements=None) -> list[RuleFunc]:
    """68 申请不予执行仲裁裁决、调解书或公证债权文书。"""
    return _generic_plus(tree_dir, _enforcement_doc_specifics("身份：申请执行人□"), elements)


# ---------------------------------------------------------------------------
# v0.11：剩余 34 案由全量精调（68/68 完成线）
# ---------------------------------------------------------------------------

def _civil_generic_specifics() -> list[RuleFunc]:
    """海事/环资类民事起诉状共用：管辖保全 + 标准金额句位（金额字段走通用勾选）。"""
    return [
        make_pick_option_rule("约定管辖.有无", "合同条款及内容：", ("有", "无")),
        make_text_replace_rule("约定管辖.合同条款及内容", "合同条款及内容："),
        make_checkbox_rule("诉前保全.是否已经诉前保全", "保全法院："),
        make_text_replace_rule("诉前保全.保全法院", "保全法院："),
        make_text_fill_rule("诉前保全.保全时间", "保全时间：", "日", transform=fmt_date),
        make_text_replace_rule("诉前保全.保全案号", "保全案号："),
        make_checkbox_rule("诉讼请求.是否主张诉讼费用", "是□ 否□", occurrence=0),
        make_amount_sentence("诉讼请求.经济损失", "经济损失"),
        make_text_replace_rule("诉讼请求.计算依据或参考因素", "计算依据或参考因素："),
    ]


# ── 26 植物新品种（知产）──
def build_rules_26_plant_variety(tree_dir=None, elements=None) -> list[RuleFunc]:
    return _generic_plus(tree_dir, _ip_specifics("经济损失", fees=("律师费", "调查取证费")), elements)


# ── 36 垄断行政（知产行政）──
def build_rules_36_admin_monopoly(tree_dir=None, elements=None) -> list[RuleFunc]:
    return _generic_plus(tree_dir, _ip_admin_specifics(), elements)


# ── 37-40 海事四案由 ──
def build_rules_37_ship_collision(tree_dir=None, elements=None) -> list[RuleFunc]:
    """37 船舶碰撞损害责任纠纷。"""
    sp = _civil_generic_specifics()
    sp.append(make_text_replace_rule("诉讼请求.船舶信息", "船舶名称"))
    return _generic_plus(tree_dir, sp, elements)


def build_rules_38_maritime_injury(tree_dir=None, elements=None) -> list[RuleFunc]:
    """38 海上通海水域人身损害责任纠纷。"""
    sp = _civil_generic_specifics()
    sp.append(make_text_replace_rule("诉讼请求.伤残等级", "伤残等级"))
    return _generic_plus(tree_dir, sp, elements)


def build_rules_39_freight_forward(tree_dir=None, elements=None) -> list[RuleFunc]:
    """39 海上通海水域货运代理合同纠纷。"""
    return _generic_plus(tree_dir, _civil_generic_specifics(), elements)


def build_rules_40_crew_labor(tree_dir=None, elements=None) -> list[RuleFunc]:
    """40 船员劳务合同纠纷。"""
    return _generic_plus(tree_dir, _civil_generic_specifics(), elements)


# ── 41-43 环资三案由 ──
def build_rules_41_env_pollution(tree_dir=None, elements=None) -> list[RuleFunc]:
    """41 环境污染民事公益诉讼（原告=检察院/环保组织）。"""
    return _generic_plus(tree_dir, _civil_generic_specifics(), elements)


def build_rules_42_eco_damage(tree_dir=None, elements=None) -> list[RuleFunc]:
    """42 生态破坏民事公益诉讼。"""
    return _generic_plus(tree_dir, _civil_generic_specifics(), elements)


def build_rules_43_eco_compensation(tree_dir=None, elements=None) -> list[RuleFunc]:
    """43 生态环境损害赔偿诉讼（原告=省级/市级政府）。"""
    return _generic_plus(tree_dir, _civil_generic_specifics(), elements)


# ── 44-54 行政十一案由 ──
def _admin_civil_generic() -> list[RuleFunc]:
    """行政起诉状共用（被告=行政机关，同 31-35 IP admin 模式）。"""
    return _ip_admin_specifics()


def build_rules_44_admin_penalty(tree_dir=None, elements=None) -> list[RuleFunc]:
    """44 行政处罚。"""
    return _generic_plus(tree_dir, _admin_civil_generic(), elements)


def build_rules_45_admin_enforcement(tree_dir=None, elements=None) -> list[RuleFunc]:
    """45 行政强制执行。"""
    return _generic_plus(tree_dir, _admin_civil_generic(), elements)


def build_rules_46_admin_license(tree_dir=None, elements=None) -> list[RuleFunc]:
    """46 行政许可。"""
    return _generic_plus(tree_dir, _admin_civil_generic(), elements)


def build_rules_47_land_expropriation(tree_dir=None, elements=None) -> list[RuleFunc]:
    """47 国有土地上房屋征收决定。"""
    return _generic_plus(tree_dir, _admin_civil_generic(), elements)


def build_rules_48_work_injury(tree_dir=None, elements=None) -> list[RuleFunc]:
    """48 工伤保险资格或者待遇认定。"""
    return _generic_plus(tree_dir, _admin_civil_generic(), elements)


def build_rules_49_info_disclosure(tree_dir=None, elements=None) -> list[RuleFunc]:
    """49 政府信息公开。"""
    return _generic_plus(tree_dir, _admin_civil_generic(), elements)


def build_rules_50_admin_reconsider(tree_dir=None, elements=None) -> list[RuleFunc]:
    """50 行政复议。"""
    return _generic_plus(tree_dir, _admin_civil_generic(), elements)


def build_rules_51_admin_agreement(tree_dir=None, elements=None) -> list[RuleFunc]:
    """51 行政协议。"""
    return _generic_plus(tree_dir, _admin_civil_generic(), elements)


def build_rules_52_admin_compensation(tree_dir=None, elements=None) -> list[RuleFunc]:
    """52 行政补偿。"""
    return _generic_plus(tree_dir, _admin_civil_generic(), elements)


def build_rules_53_admin_damage(tree_dir=None, elements=None) -> list[RuleFunc]:
    """53 行政赔偿。"""
    return _generic_plus(tree_dir, _admin_civil_generic(), elements)


def build_rules_54_non_performance(tree_dir=None, elements=None) -> list[RuleFunc]:
    """54 不履行法定职责。"""
    return _generic_plus(tree_dir, _admin_civil_generic(), elements)


# ── 56-59 国赔四案由 ──
def build_rules_56_illegal_detention(tree_dir=None, elements=None) -> list[RuleFunc]:
    """56 违法刑事拘留赔偿。"""
    return _generic_plus(tree_dir, _enforcement_doc_specifics("身份：赔偿请求人□"), elements)


def build_rules_57_wrongful_conviction(tree_dir=None, elements=None) -> list[RuleFunc]:
    """57 刑事改判无罪赔偿。"""
    return _generic_plus(tree_dir, _enforcement_doc_specifics("身份：赔偿请求人□"), elements)


def build_rules_58_negligence(tree_dir=None, elements=None) -> list[RuleFunc]:
    """58 怠于履行监管职责致伤致死赔偿。"""
    return _generic_plus(tree_dir, _enforcement_doc_specifics("身份：赔偿请求人□"), elements)


def build_rules_59_wrongful_execution(tree_dir=None, elements=None) -> list[RuleFunc]:
    """59 错误执行赔偿。"""
    return _generic_plus(tree_dir, _enforcement_doc_specifics("身份：赔偿请求人□"), elements)


def build_rules_22_copyright(tree_dir=None, elements=None) -> list[RuleFunc]:
    """22 侵害著作权及邻接权（法院件基准模板：2 表、前置框形态）。

    2026-08-28 补齐 QA 待修项：客体五要素/停止侵权/其他请求/时间地点/
    前置框与尾随框勾选（信息网络传播权、侵权通知否、行为方式 12.其他）。"""
    F = "事实与理由."
    sp: list[RuleFunc] = _ip_specifics("经济损失", fees=("律师费", "取证费", "差旅费"))

    # 1. 停止侵权：前置框 ☑ + 作品名称/登记证号 填入模板占位括号
    def rule_stop(doc, elements):
        v = _get_path(elements, "诉讼请求.停止侵权")
        if not isinstance(v, dict):
            return False
        hit = False
        for p in iter_paragraphs(doc):
            if "立即停止使用与原告作品" in p.text:
                if v.get("勾选", True):
                    hit = replace_in_paragraph(p, "□立即停止", "☑立即停止") or hit
                name, reg = v.get("作品名称", ""), v.get("登记证号", "")
                if name and reg:
                    seg = f"（作品名称：{name}，登记证号：{reg}）"
                elif name:
                    seg = f"（作品名称：{name}）"
                elif reg:
                    seg = f"（登记证号：{reg}）"
                else:
                    seg = ""
                if seg:
                    hit = replace_in_paragraph(p, "（作品名称 / 登记证号）", seg) or hit
                break
        return hit
    rule_stop.__name__ = "22[停止侵权]"
    sp.append(rule_stop)

    # 2. 客体五要素（标签追加；发表标签跨行写作"…时 间、地方及方式："，锚"地方及方式："）
    sp += [
        make_text_replace_rule(f"{F}著作权客体.作品名称", "作品名称为："),
        make_text_replace_rule(f"{F}著作权客体.作品完成时间", "作品完成时间：", transform=fmt_date),
        make_text_replace_rule(f"{F}著作权客体.首次发表", "地方及方式："),
        make_text_replace_rule(f"{F}著作权客体.登记时间", "登记时间：", transform=fmt_date),
    ]

    # 3. 其他请求（官方指引文本后追加）/ 侵权时间地点（标签后空段）
    sp.append(make_text_replace_rule(
        "诉讼请求.其他请求", "如是否主张连带赔偿责任、赔礼道歉、消除影响等其他请求",
        transform=lambda s: f"：{s}"))
    sp.append(make_fill_after_rule(f"{F}侵权时间地点", "被诉侵权行为发生的"))

    # 4. 前置/尾随框勾选（replace_option_check 覆盖不了的形态）
    def rule_fees_you(doc, elements):
        sq = _get_path(elements, "诉讼请求") or {}
        if not any(sq.get(k) for k in ("律师费", "取证费", "差旅费", "合理费用")):
            return False
        for p in iter_paragraphs(doc):
            if "律师费凭证" in p.text and re.match(r"^\s*有□\s+律师费", p.text):
                # 段首费用总框与同段律师费凭证框相互独立。
                return replace_in_paragraph(p, "有□", "有☑", replace_count=1)
        return False
    rule_fees_you.__name__ = "22[合理费用.有]"

    # 5. 关联案件"无☑"：□在"内容："段的前一段（通用勾选锚"无□"会先中合理费用行）
    def rule_related_none(doc, elements):
        rv = _get_path(elements, "关联案件")
        if rv != "无" and not (isinstance(rv, dict) and rv.get("勾选") == "无"):
            return False
        plist = list(iter_paragraphs(doc))
        for i, p in enumerate(plist):
            if "内容：" in p.text and "件（已结、未结）" in p.text:
                if i > 0 and "无□" in plist[i - 1].text:
                    return replace_in_paragraph(plist[i - 1], "无□", "无☑")
        return False
    rule_related_none.__name__ = "22[关联案件.无]"
    sp += [
        rule_fees_you,
        rule_related_none,
        make_swap_rule(f"{F}权项.信息网络传播权", "时间及内容", "）□", "）☑"),
        make_swap_rule(f"{F}权项.侵权通知", "时间及内容", "□否", "☑否"),
        make_swap_rule(f"{F}行为方式.其他", "12. 其他", "□ 12.", "☑ 12."),
        # 6. 完整表述框（法院件模板此处空白；2026-08-28 二轮审计补）
        make_insert_paragraphs_rule(
            "诉讼请求.完整表述", "（可完整表述诉讼请求"),
        make_insert_paragraphs_rule(
            f"{F}完整表述", "（可完整表述纠纷涉及的事实与理由"),
    ]
    return _generic_plus(tree_dir, sp, elements)


def build_rules_23_trademark(tree_dir=None, elements=None) -> list[RuleFunc]:
    return _generic_plus(tree_dir, _ip_specifics("经济损失"), elements)


def build_rules_27_tradesecret(tree_dir=None, elements=None) -> list[RuleFunc]:
    # 商秘模板费用名为 公证费（非取证费），凭证段为"公证费凭证：有□ 无□"两选形态
    return _generic_plus(tree_dir, _ip_specifics("经济损失", fees=("律师费", "公证费", "差旅费")), elements)


def build_rules_24_patent(tree_dir=None, elements=None) -> list[RuleFunc]:
    # 专利模板费用行为"费名独立段 + 凭证：有□"形态，fee_row 不适用，凭证走通用勾选
    # 共享金额句的无框分支会先命中本案由的问题标签“2. 赔偿经济损失”。
    # 仅 24 替换该规则，其余知产案由与通用字段保持。
    sp = [rule for rule in _ip_specifics("经济损失", fees=())
          if rule.__name__ != "amt[诉讼请求.经济损失]"]
    # 24 模板原文为“计算依据或者参考因素”，与其他知产模板的“或”不同。
    sp.append(make_text_replace_rule(
        "诉讼请求.计算依据或参考因素", "计算依据或者参考因素："
    ))
    sp.append(make_yes_no_pair("诉讼请求.停止侵权", "有□ 内容：", "无□", "内容："))

    # 原第2题答格中的两项选择跨段，惩罚性赔偿倍数是公式内跨段变量。
    # 禁止将“不包含”移入首段或整段重写；原占位、框及 run 独立编辑。
    w = "{%s}" % W_NS
    first = "是否包含惩罚性赔偿：包含□    计算方法：基数    元  ×（1+ 惩罚性赔"
    second = "偿倍数） 不包含□"

    loss = "有□    经济损失        元"
    no_loss = "无□"

    def scoped_legacy(elements, matches, options, label):
        choices = set()
        consumed = set()
        checks = _get_path(elements, "勾选")
        if isinstance(checks, dict):
            for anchor, opts in checks.items():
                if not anchor or not matches(anchor):
                    continue
                opts = opts if isinstance(opts, list) else [opts]
                if not any(opt in options for opt in opts):
                    continue
                if any(opt not in options for opt in opts):
                    raise ValueError(f"24 {label}通用勾选选项待核")
                choices.update(opt == options[0] for opt in opts)
                consumed.add(anchor)
        if len(choices) > 1:
            raise ValueError(f"24 {label}选项冲突，请先核对")
        return next(iter(choices), None), consumed

    def punitive_legacy(elements):
        return scoped_legacy(elements, lambda a: a in first or a in second,
                             ("包含", "不包含"), "惩罚性赔偿")

    def economic_legacy(elements):
        # 仅明确经济损失题的锚；“有□”“无□”等全篇共用锚不重绑定。
        return scoped_legacy(elements,
                             lambda a: "经济损失" in a and (a in loss or a in "2. 赔偿经济损失"),
                             ("有", "无"), "经济损失")

    def numeric(raw, label, unit):
        if _is_empty_value(raw):
            return None
        if not isinstance(raw, (str, int, float)) or isinstance(raw, bool):
            raise ValueError(f"24 {label}须为明确数值")
        if isinstance(raw, float) and not math.isfinite(raw):
            raise ValueError(f"24 {label}须为有限数值")
        value = str(raw).strip()
        if value.endswith(unit):
            value = value[:-len(unit)].rstrip()
        if not re.fullmatch(r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?", value):
            raise ValueError(f"24 {label}须为明确数值")
        return value

    def economic_inputs(elements):
        amount = numeric(_get_path(elements, "诉讼请求.经济损失"), "经济损失金额", "元")
        choice, _ = economic_legacy(elements)
        # 保持既有明确正金额对应“有”的设计；零金额只写原空白，
        # 不反推有/无。非零金额与另一路明确选“无”矛盾，须核对。
        nonzero = amount is not None and any(c in "123456789" for c in amount)
        if choice is False and nonzero:
            raise ValueError("24 经济损失非零金额与无选项冲突，请先核对")
        if choice is None and nonzero and not amount.startswith("-"):
            choice = True
        return choice, amount

    def punitive_inputs(elements):
        v = _get_path(elements, "诉讼请求.惩罚性赔偿")
        v = v if isinstance(v, dict) else {}
        raw_choice = v.get("勾选")
        choice = raw_choice if isinstance(raw_choice, bool) else None
        # 兼容已公布的本题顶层通用勾选写法，例如 {"包含":"包含"}。
        legacy, _ = punitive_legacy(elements)
        if legacy is not None and choice is not None and choice is not legacy:
            raise ValueError("24 惩罚性赔偿选项冲突，请先核对")
        if legacy is not None and choice is None:
            if not _is_empty_value(raw_choice):
                raise ValueError("24 惩罚性赔偿结构化选项待核，不能由另一路选项覆盖")
            choice = legacy
        base = numeric(v.get("基数"), "惩罚性赔偿基数", "元")
        multiple = numeric(v.get("倍数"), "惩罚性赔偿倍数", "倍")
        if choice is False and (base is not None or multiple is not None):
            raise ValueError("24 不包含惩罚性赔偿与已给计算字段冲突，请先核对")
        return choice, base, multiple

    def loss_paragraphs(doc):
        tree = doc.parts.get("word/document.xml")
        matches = []
        if tree is not None:
            for row in tree.iter(w + "tr"):
                cells = row.findall(w + "tc")
                if len(cells) == 2:
                    title = "".join(t.text or "" for t in cells[0].iter(Wt))
                    if re.sub(r"\s+", "", title) == "2.赔偿经济损失":
                        matches.append(cells[1])
        if len(matches) != 1:
            raise ValueError("24 原经济损失题行未唯一定位")
        paras = matches[0].findall(w + "p")
        if len(paras) != 4:
            raise ValueError("24 原惩罚性赔偿答格结构不匹配")
        return tuple(Para(para) for para in paras)

    def punitive_paragraphs(doc):
        _, p, q, _ = loss_paragraphs(doc)
        return p, q

    def rule_24_economic_loss(doc, elements):
        choice, amount = economic_inputs(elements)
        if choice is None and amount is None:
            return False
        p, _, _, q = loss_paragraphs(doc)
        actual_runs = tuple(
            [tuple(t.text or "" for t in r.iter(Wt)) for r in para._p.iter(Wr)]
            for para in (p, q)
        )
        if (p.text, q.text) != (loss, no_loss) or actual_runs != ([(loss,)], [(no_loss,)]):
            raise ValueError("24 原经济损失金额或有无选项结构不匹配")
        if choice is True and not replace_option_check(p, "有"):
            raise ValueError("24 未实际勾选经济损失有框")
        if choice is False and not replace_option_check(q, "无"):
            raise ValueError("24 未实际勾选经济损失无框")
        if amount is not None and not replace_in_paragraph(p, "经济损失        元", f"经济损失 {amount} 元"):
            raise ValueError("24 未实际填入原经济损失金额空白")
        return True
    rule_24_economic_loss.__name__ = "amt[诉讼请求.经济损失]"

    def validate_24_economic_loss(doc, elements):
        choice, amount = economic_inputs(elements)
        if choice is None and amount is None:
            return False
        p, _, _, q = loss_paragraphs(doc)
        expected_p = loss.replace("有□", "有☑") if choice is True else loss
        expected_q = no_loss.replace("无□", "无☑") if choice is False else no_loss
        if amount is not None:
            expected_p = expected_p.replace("经济损失        元", f"经济损失 {amount} 元")
        if (p.text, q.text) != (expected_p, expected_q):
            raise ValueError("24 经济损失答格与明确输入不一致，请先核对")
        return True

    def rule_24_punitive(doc, elements):
        choice, base, multiple = punitive_inputs(elements)
        if choice is None and base is None and multiple is None:
            return False
        p, q = punitive_paragraphs(doc)
        original_runs = (
            [("是否包含惩罚性赔偿：包含□    计算方法：基数    元 ",), (" ×（1+ 惩罚性赔",)],
            [("偿倍数）",), (" ",), ("不包含□",)],
        )
        actual_runs = tuple(
            [tuple(t.text or "" for t in r.iter(Wt)) for r in paragraph._p.iter(Wr)]
            for paragraph in (p, q)
        )
        if (p.text, q.text) != (first, second) or actual_runs != original_runs:
            raise ValueError("24 原惩罚性赔偿选项、公式变量或 run 结构不匹配")
        if choice is True and not replace_option_check(p, "包含"):
            raise ValueError("24 未实际勾选包含框")
        if choice is False and not replace_option_check(q, "不包含"):
            raise ValueError("24 未实际勾选不包含框")
        if base is not None and not replace_in_paragraph(p, "基数    元", f"基数 {base} 元"):
            raise ValueError("24 未实际填入原基数空白")
        if multiple is not None:
            # 只替换公式中的变量，不触及同段问题标签“惩罚性赔偿”；
            # 次段余下的原右括号、间隔和“不包含□”保留在各自 run。
            if not (replace_in_paragraph(p, "×（1+ 惩罚性赔", f"×（1+ {multiple}")
                    and replace_in_paragraph(q, "偿倍数）", "）")):
                raise ValueError("24 未实际填入原跨段倍数变量")
        return True

    def validate_24_punitive(doc, elements):
        choice, base, multiple = punitive_inputs(elements)
        if choice is None and base is None and multiple is None:
            return False
        p, q = punitive_paragraphs(doc)
        expected_p = first.replace("包含□", "包含☑", 1) if choice is True else first
        expected_q = second.replace("不包含□", "不包含☑") if choice is False else second
        if base is not None:
            expected_p = expected_p.replace("基数    元", f"基数 {base} 元", 1)
        if multiple is not None:
            expected_p = expected_p.replace("×（1+ 惩罚性赔", f"×（1+ {multiple}", 1)
            expected_q = expected_q.replace("偿倍数）", "）", 1)
        # 通用层在案由特定之后运行：禁止其又勾相反框、串改本题公式。
        if (p.text, q.text) != (expected_p, expected_q):
            raise ValueError("24 惩罚性赔偿答格与明确输入不一致，请先核对")
        return True

    sp += [rule_24_economic_loss, rule_24_punitive]
    rules = _generic_plus(tree_dir, sp, elements)
    for i, rule in enumerate(rules):
        if rule.__name__ == "gen[勾选*]":
            def remaining_generic_checks(doc, elements, original=rule):
                _, a = economic_legacy(elements)
                _, b = punitive_legacy(elements)
                consumed = a | b
                if not consumed:
                    return original(doc, elements)
                # 仅隔离本题已明确处理的旧勾选项。否则原框勾选后，通用
                # 层可能跳到后来出现同样简称的其他问题，再勾错误的框。
                checks = elements.get("勾选") or {}
                return original(doc, {**elements, "勾选": {
                    k: v for k, v in checks.items() if k not in consumed
                }})
            remaining_generic_checks.__name__ = rule.__name__
            rules[i] = remaining_generic_checks
    return rules + [validate_24_economic_loss, validate_24_punitive]


def build_rules_28_tech(tree_dir=None, elements=None) -> list[RuleFunc]:
    sp = [
        make_pick_option_rule("诉讼请求.履行或解除", "继续履行□", ("继续履行", "判令解除合同")),
        make_text_replace_rule("诉讼请求.计算方式", "计算方式："),
        make_amount_sentence("诉讼请求.赔偿金", "支付赔偿金", prefix="支付赔偿金"),
        make_text_replace_rule("诉讼请求.具体情形", "具体情形："),
        make_text_replace_rule("诉讼请求.损失计算依据", "损失计算依据："),
        make_yes_no_pair("诉讼请求.鉴定申请", "鉴定内容：", "否□", "鉴定内容："),
        make_text_replace_rule("诉讼请求.鉴定机构名称", "鉴定机构名称："),
        make_checkbox_rule("诉前保全.是否已经诉前保全", "保全法院："),
        make_text_replace_rule("诉前保全.保全法院", "保全法院："),
        make_text_fill_rule("诉前保全.保全时间", "保全时间：", "日", transform=fmt_date),
        make_text_replace_rule("诉前保全.保全案号", "保全案号："),
    ]

    def rule_28_jiexuan(doc, elements):
        v = _get_path(elements, "诉讼请求.解除确认日期")
        if not v:
            return False
        for p in iter_paragraphs(doc):
            if "确认合同已于" in p.text:
                p.text = f"确认合同已于 {fmt_date(v)} 解除☑"
                return True
        return False
    sp.append(rule_28_jiexuan)
    return _generic_plus(tree_dir, sp, elements)


def build_rules_13_construction(tree_dir=None, elements=None) -> list[RuleFunc]:
    sp = [
        make_date_interest_sentence("诉讼请求.工程款利息违约金", "迟延支付工程款的利息"),
        # 先处理第二处：首处勾选会改变匹配文本，导致第二处索引漂移。
        make_checkbox_rule("诉讼请求.超付利息至清偿", "实际清偿之日止：是□", occurrence=1),
        make_scoped_yes_no_pair("诉讼请求.担保权利", "3. 是否主张建设工程价款优先受偿权", "内容："),
        make_scoped_yes_no_pair("诉讼请求.连带责任", "4. 是否请求与原告没有建设工程施工合同关系的发包人、其他转包方、分包方等主体承担责任", "责任主体姓名或者名称："),
        make_amount_sentence("诉讼请求.停工损失", "金额", prefix="停工损失金额"),
        make_amount_sentence("诉讼请求.赔偿金", "支付赔偿金", prefix="支付赔偿金"),
        make_text_replace_rule("诉讼请求.计算方式", "计算方式："),
        make_checkbox_rule("诉讼请求.请求至实际清偿之日", "实际清偿之日止：是□", occurrence=0),
    ]

    def rule_13_chaofu(doc, elements):
        v = _get_path(elements, "诉讼请求.超付利息")
        if not isinstance(v, dict):
            return False
        d = fmt_date(v.get("截至日期", ""))
        for p in iter_paragraphs(doc):
            if "返还超付工程款的利息" in p.text:
                p.text = f"是☑ 截至{d}止，返还超付工程款的利息 {v.get('利息','')} 元"
                return True
        return False
    sp.append(rule_13_chaofu)
    return _generic_plus(tree_dir, sp, elements)




# ---------------------------------------------------------------------------
# P4 金融机构两案由（v0.7）：08 金融借款 / 10 信用卡
# ---------------------------------------------------------------------------

def build_rules_08_loan(tree_dir=None, elements=None) -> list[RuleFunc]:
    sp = []

    def rule_08_benjin(doc, elements):
        v = _get_path(elements, "诉讼请求.本金")
        if not isinstance(v, dict):
            return False
        d = fmt_date(v.get("截至日期", ""))
        for p in iter_paragraphs(doc):
            if "尚欠本金" in p.text:
                p.text = f"截至{d}止，尚欠本金 {v.get('金额','')} 元（人民币，下同；如外币需特别注明）"
                return True
        return False
    sp.append(rule_08_benjin)

    def rule_08_lixi(doc, elements):
        v = _get_path(elements, "诉讼请求.利息")
        if not isinstance(v, dict):
            return False
        d = fmt_date(v.get("截至日期", ""))
        body = (f"截至{d}止，欠利息 {v.get('利息','')} 元、期内利息 {v.get('期内利息','')} 元、"
                f"复利 {v.get('复利','')} 元、罚息（违约金） {v.get('罚息','')} 元")
        for p in iter_paragraphs(doc):
            if "欠利息" in p.text:
                p.text = body
                return True
            if "利 元、罚息" in re.sub(r"\s+", "", p.text):
                p.text = body
                return True
        return False
    sp.append(rule_08_lixi)

    sp += [
        make_text_replace_rule("诉讼请求.计算方式", "计算方式："),
        make_checkbox_rule("诉讼请求.请求至实际清偿之日", "实际清偿之日止：是□"),
        make_pick_option_rule("诉讼请求.提前还款或解除", "提前还款（加速到期）□",
                              ("提前还款（加速到期）", "解除合同")),
        make_scoped_yes_no_pair("诉讼请求.担保权利", "4. 是否主张担保权利", "内容："),
        make_scoped_yes_no_pair("诉讼请求.实现债权费用", "5. 是否主张实现债权的费用", "明细："),
        make_checkbox_rule("诉讼请求.是否主张诉讼费用", "是□ 否□", occurrence=0),
        make_pick_option_rule("约定管辖.有无", "合同条款及内容：", ("有", "无")),
        make_text_replace_rule("约定管辖.合同条款及内容", "合同条款及内容："),
        make_checkbox_rule("诉前保全.是否已经诉前保全", "保全法院："),
        make_text_replace_rule("诉前保全.保全法院", "保全法院："),
        make_text_fill_rule("诉前保全.保全时间", "保全时间：", "日", transform=fmt_date),
        make_text_replace_rule("诉前保全.保全案号", "保全案号："),
        # 事实区
        make_text_replace_rule("事实与理由.贷款人", "贷款人："),
        make_text_replace_rule("事实与理由.借款人", "借款人："),
        make_text_replace_rule("事实与理由.约定金额", "约定："),
        make_text_replace_rule("事实与理由.实际发放", "实际发放："),
        make_pick_option_rule("事实与理由.是否到期", "是否到期：", ("是", "否")),
        make_text_replace_rule("事实与理由.已还本金", "已还本金："),
        make_pick_option_rule("事实与理由.还款方式", "等额本息□",
                              ("等额本息", "等额本金", "到期一次性还本付息", "其他")),
    ]
    return _generic_plus(tree_dir, sp, elements)


def build_rules_10_creditcard(tree_dir=None, elements=None) -> list[RuleFunc]:
    sp = []

    def rule_10_benjin(doc, elements):
        v = _get_path(elements, "诉讼请求.本金")
        if not isinstance(v, dict):
            return False
        d = fmt_date(v.get("截至日期", ""))
        for p in iter_paragraphs(doc):
            if "尚欠本金" in p.text:
                p.text = f"截至{d}止，尚欠本金 {v.get('金额','')} 元（人民币，下同；如为外币需特别注明）"
                return True
        return False
    sp.append(rule_10_benjin)

    def rule_10_lixi(doc, elements):
        v = _get_path(elements, "诉讼请求.利息")
        if not isinstance(v, dict):
            return False
        d = fmt_date(v.get("截至日期", ""))
        body = (f"截至{d}止，欠利息、罚息、复利、滞纳金、违约金、手续费等合计 {v.get('合计','')} 元；"
                f"计算方式：{v.get('计算方式','')}")
        for p in iter_paragraphs(doc):
            t = re.sub(r"\s+", "", p.text)
            if "欠利息" in t and ("罚息" in t or "滞纳金" in t):
                p.text = body
                return True
        return False
    sp.append(rule_10_lixi)

    def rule_10_houqi(doc, elements):
        v = _get_path(elements, "诉讼请求.后续利息起算日")
        if not v:
            return False
        for p in iter_paragraphs(doc):
            if "之后的利息" in p.text:
                p.text = (f"自 {fmt_date(v)} 之后的利息、罚息、复利、滞纳金、违约金以及手续费等各项费用"
                          f"按照信用卡领用协议计算至实际清偿之日止")
                return True
        return False
    sp.append(rule_10_houqi)

    sp += [
        make_text_replace_rule("诉讼请求.明细", "明细："),
        make_scoped_yes_no_pair("诉讼请求.担保权利", "3. 是否主张担保权利", "内容："),
        make_scoped_yes_no_pair("诉讼请求.实现债权费用", "4. 是否主张实现债权的费用", "费用明细："),
        make_checkbox_rule("诉讼请求.是否主张诉讼费用", "是□ 否□", occurrence=0),
        make_pick_option_rule("约定管辖.有无", "合同条款及内容：", ("有", "无")),
        make_text_replace_rule("约定管辖.合同条款及内容", "合同条款及内容："),
        make_checkbox_rule("诉前保全.是否已经诉前保全", "保全法院："),
        make_text_replace_rule("诉前保全.保全法院", "保全法院："),
        make_text_fill_rule("诉前保全.保全时间", "保全时间：", "日", transform=fmt_date),
        make_text_replace_rule("诉前保全.保全案号", "保全案号："),
        make_text_replace_rule("事实与理由.透支金额", "透支金额："),
        make_text_replace_rule("事实与理由.计算标准", "计算标准："),
        make_text_replace_rule("事实与理由.违约责任", "违约责任："),
    ]
    return _generic_plus(tree_dir, sp, elements)



# ---------------------------------------------------------------------------
# 业务字段路径 Schema（fail-closed 依据）
# ---------------------------------------------------------------------------
#
# 叶路径级白名单：列表下标规范化为 "#" 后，业务叶路径必须精确命中本表。
# 相比"分段名词表"，本表校验层级——合法名字出现在错误层级（如 诉讼请求.姓名）
# 同样拒绝。推导方式：tests/fixtures 全量叶位 ∪ 规则查询路径（全量记录）
# − 纯容器位；当事人家族按 角色×字段 全组合展开（角色语义与主体类型正交）。
#
# 维护约定：
# - 新增业务字段先补 tests/fixtures 样例、再登记到对应分组（可靠性测试校验
#   "fixture 全量叶路径 ⊆ 本表"，防止样例与 Schema 漂移）。
# - 勾选/填空/标签 三容器的子键是模板锚文本（自由命名，见 generic_rules
#   通用 Schema），整棵子树豁免。
# - 仅 None / 空字符串 / 空容器按空值放行；false/0 是明确业务输入，同样校验。

_FREE_FORM_CONTAINERS = frozenset({"勾选", "填空", "标签"})

_PARTY_ROLES = ("原告", "被告", "第三人",
                "自然人1", "自然人2", "自然人3", "自然人4",
                "法人1", "法人2", "法人3", "法人4")
_PARTY_FIELDS = (
    # 自然人字段
    "姓名", "性别", "出生日期", "民族", "工作单位", "职务", "联系电话",
    "住所地", "经常居住地", "证件类型", "证件号码", "主体类型",
    # 法人字段
    "名称", "统一社会信用代码", "法定代表人", "注册地", "类型",
    "所有制性质", "所有制_控股", "所有制_参股",
    # 执行类收款账户（60-68 执行文书）
    "银行账号", "开户名", "开户行",
)
_AGENT_FIELDS = ("姓名", "单位", "职务", "联系电话",
                 "是否委托", "代理权限", "特别授权", "主体类型")


def _build_known_path_patterns() -> frozenset:
    patterns = {f"当事人.{role}.{field}"
                for role in _PARTY_ROLES for field in _PARTY_FIELDS}
    patterns |= {f"当事人.委托诉讼代理人.#.{field}" for field in _AGENT_FIELDS}
    patterns |= {
        # 落款 / 通用意愿块 / 执行类身份
        "具状人_签字_盖章", "具状日期", "关联案件", "关联案件.勾选",
        "对纠纷解决方式的意愿.是否了解调解",
        "对纠纷解决方式的意愿.是否了解先行调解好处.#",
        "对纠纷解决方式的意愿.是否考虑先行调解",
        "身份.类型",
        # 约定管辖 / 诉前保全（含合并键与独立键两种布局）
        "约定管辖.有无", "约定管辖.合同条款及内容",
        "约定管辖和诉前保全.有无仲裁_法院管辖约定", "约定管辖和诉前保全.合同条款及内容",
        "约定管辖和诉前保全.是否已经诉前保全", "约定管辖和诉前保全.保全法院",
        "约定管辖和诉前保全.保全时间", "约定管辖和诉前保全.保全案号",
        "诉前保全.是否已经诉前保全", "诉前保全.保全法院",
        "诉前保全.保全时间", "诉前保全.保全案号",
        "保全.有无", "保全.保全案号",
        # 执行依据 / 申请执行事项（60-68 执行文书）
        "执行依据.作出机构", "执行依据.案由", "执行依据.文书号",
        "执行依据.判项主文", "执行依据.生效日期", "执行依据.文书类型",
        "申请执行事项.类型", "申请执行事项.类型.#", "申请执行事项.金额",
        "申请事项.理由", "申请事项.优先购买理由", "担保信息.担保范围",
    }
    patterns |= {
        # 事实与理由（民间借贷 / 离婚 / 买卖 / 知产等案由字段）
        "事实与理由." + name for name in (
            "之前有无提起过离婚诉讼", "买受人", "事实理由", "侵权时间地点",
            "借款人", "借款提供时间", "借款提供金额",
            "借款利率.数值", "借款利率.单位", "借款利率.合同条款",
            "借款期限.是否到期", "借款期限.约定期限起", "借款期限.约定期限止",
            "借款金额.约定", "借款金额.实际提供", "借款金额.提供方式",
            "其他", "其他需要说明的内容", "出卖人", "分期方式", "单价",
            "双方生活情况", "合同签订情况_名称_编号_签订时间_地点",
            "夫妻共同债务情况", "夫妻共同财产情况",
            "子女抚养费情况", "子女探望权情况", "子女直接抚养情况",
            "完整表述", "定金勾选", "实际发放", "已还本金",
            "担保人", "担保债权的确定时间", "担保物", "担保额度",
            "支付方式", "支付节奏", "是否到期",
            "是否最高额担保_抵押_质押",
            "其他担保方式.勾选", "其他担保方式.形式", "其他担保方式.签订时间",
            "是否办理抵押_质押_登记.勾选", "是否办理抵押_质押_登记.正式登记",
            "是否办理抵押_质押_登记.预告登记",
            "是否存在逾期还款.勾选", "是否存在逾期还款.逾期时间",
            "是否签订物的担保_抵押_质押_合同.勾选",
            "是否签订物的担保_抵押_质押_合同.签订时间",
            "是否签订保证合同.勾选", "是否签订保证合同.签订时间",
            "是否签订保证合同.保证人", "是否签订保证合同.保证方式",
            "是否签订保证合同.主要内容",
            "权项.信息网络传播权", "权项.侵权通知",
            "著作权客体.作品名称", "著作权客体.作品完成时间",
            "著作权客体.首次发表", "著作权客体.登记时间",
            "行为方式.其他", "被诉决定",
            "签订主体.出借人", "签订主体.借款人",
            "约定金额", "结婚时间", "生育子女情况", "离婚事由",
            "计算标准", "证据清单", "请求依据", "违约金勾选",
            "请求依据_合同约定", "请求依据_法律规定",
            "贷款人", "赔偿补偿帮助相关情况", "还款方式", "违约责任", "透支金额",
            "还款情况.已还本金", "还款情况.已还利息", "还款情况.还息至",
        )
    }
    patterns |= {
        # 诉讼请求（各案由字段）
        "诉讼请求." + name for name in (
            "交通凭证", "交通费", "住院伙食补助费", "侵权行为", "侵权链接",
            "保险金", "停工损失", "其他请求", "其他请求.#",
            "具体情形", "具体请求", "合同效力", "后续利息起算日", "后续起算日",
            "医疗票据", "双倍工资", "未休年休假工资", "社保经济损失",
            "违法解除赔偿金", "残疾赔偿金", "精神损害抚慰金", "投资差额损失",
            "经济损失", "给付价款", "营养费", "标的总额",
            "履行或解除", "完整表述", "提前还款或解除", "解除确认日期",
            "计算方式", "计算依据或参考因素", "损失计算依据",
            "是否主张诉讼费用", "请求至实际清偿之日", "逾期违约金",
            "违约类型", "赔偿损失", "赔偿金", "明细", "律师费勾选", "调查费勾选",
            "鉴定机构名称", "超付利息至清偿",
            "停止侵权.勾选", "停止侵权.内容",
            "公证费.金额", "公证费.凭证",
            "利息.尚欠利息", "利息.截至日期", "利息.计算方式",
            "利息.请求至实际清偿之日", "利息.期内利息", "利息.复利",
            "利息.罚息", "利息.合计", "利息.利息",
            "本金.金额", "本金.尚欠金额", "本金.截至日期",
            "加班费.勾选", "加班费.明细",
            "医疗费.医院", "医疗费.起", "医疗费.止", "医疗费.金额",
            "取证费.金额", "取证费.凭证",
            "工资支付.勾选", "工资支付.明细",
            "差旅费.金额", "差旅费.凭证",
            "律师费.金额", "律师费.凭证",
            "调查取证费.金额", "调查取证费.凭证",
            "夫妻共同财产.勾选", "夫妻共同财产.其他",
            "夫妻共同财产.房屋.归属", "夫妻共同财产.房屋.其他说明",
            "夫妻共同财产.汽车.归属", "夫妻共同财产.汽车.其他说明",
            "夫妻共同财产.存款.归属", "夫妻共同财产.存款.其他说明",
            "夫妻共同债务.勾选",
            "夫妻共同债务.债务1.内容", "夫妻共同债务.债务1.承担主体",
            "夫妻共同债务.债务1.其他说明",
            "夫妻共同债务.债务2.内容", "夫妻共同债务.债务2.承担主体",
            "夫妻共同债务.债务2.其他说明",
            "子女直接抚养.勾选",
            "子女直接抚养.子女1.姓名", "子女直接抚养.子女1.归属",
            "子女直接抚养.子女2.姓名", "子女直接抚养.子女2.归属",
            "子女抚养费.勾选", "子女抚养费.承担主体",
            "子女抚养费.金额及明细", "子女抚养费.支付方式",
            "探望权.勾选", "探望权.行使主体", "探望权.行使方式",
            "实现债权费用.勾选", "实现债权费用.明细", "实现债权费用.费用明细",
            "尚欠物业费.金额", "尚欠物业费.截至日期",
            "工程款利息违约金.利息", "工程款利息违约金.截至日期",
            "工程款利息违约金.违约金",
            "惩罚性赔偿.勾选", "惩罚性赔偿.基数", "惩罚性赔偿.倍数",
            "担保权利.勾选", "担保权利.内容",
            "是否主张担保权利.勾选", "是否主张担保权利.内容",
            "是否主张实现债权的费用.勾选", "是否主张实现债权的费用.明细",
            "是否要求提前还款或解除合同.勾选",
            "是否要求提前还款或解除合同.提前还款_加速到期",
            "是否要求提前还款或解除合同.解除合同",
            "瑕疵责任方式.#",
            "离婚损害赔偿.勾选", "离婚损害赔偿.金额",
            "离婚经济补偿.勾选", "离婚经济补偿.金额",
            "离婚经济帮助.勾选", "离婚经济帮助.金额",
            "解除经济补偿.勾选", "解除经济补偿.明细",
            "解除合同.勾选", "解除合同.确认合同于",
            "解除婚姻关系.具体主张",
            "误工费.金额", "误工费.起", "误工费.止",
            "责任主体.勾选", "责任主体.责任主体及责任范围",
            "超付利息.截至日期", "超付利息.利息",
            "违约金.金额", "违约金.截至日期",
            "违约金滞纳金.违约金.金额", "违约金滞纳金.违约金.截至日期",
            "违约金滞纳金.滞纳金.金额", "违约金滞纳金.滞纳金.截至日期",
            "连带责任.勾选", "连带责任.内容",
            "迟延利息.利息", "迟延利息.截至日期", "迟延利息.违约金",
            "迟延租金利息.利息", "迟延租金利息.截至日期",
            "保险费违约金.利息", "保险费违约金.截至日期", "保险费违约金.违约金",
            "鉴定申请.勾选", "鉴定申请.内容",
        )
    }
    return frozenset(patterns)


KNOWN_PATH_PATTERNS = _build_known_path_patterns()
# 15 精调文书的既有公开字段契约；其他案由不扩大叶路径放行范围。
_LABOR_COMPLEX_PATHS = frozenset(
    f"诉讼请求.{key}.{leaf}"
    for key in ("双倍工资", "未休年休假工资", "社保经济损失", "违法解除赔偿金")
    for leaf in ("勾选", "明细")
)


def _iter_leaf_paths(value, prefix=()):
    """枚举业务字段的叶子路径：dict/list 递归下钻（列表按下标），标量为叶。"""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _iter_leaf_paths(v, prefix + (str(k),))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _iter_leaf_paths(v, prefix + (str(i),))
    else:
        yield prefix, value


def _is_empty_value(value) -> bool:
    """仅 None / 空字符串 / 空容器按空值放行；false/0 是明确业务输入。"""
    return value is None or value == "" or value == [] or value == {}


def find_unknown_fields(elements: dict, case_type: str | None = None) -> list[str]:
    """找出未知或错位且具有业务语义的叶路径（打印用原始下标路径）。

    判定：叶子值非空（_is_empty_value 为假），且不在自由命名容器子树内，
    且其规范化路径（下标→#）未登记在 KNOWN_PATH_PATTERNS 或该精调案由的明确补充路径。
    """
    known_paths = KNOWN_PATH_PATTERNS | _LABOR_COMPLEX_PATHS if case_type == "15-labor" else KNOWN_PATH_PATTERNS
    unknown = []
    for segments, value in _iter_leaf_paths(elements):
        if _is_empty_value(value):
            continue
        if segments and segments[0] in _FREE_FORM_CONTAINERS:
            continue
        normalized = ".".join("#" if seg.isdigit() else seg for seg in segments)
        if normalized in known_paths:
            continue
        unknown.append(".".join(segments))
    return sorted(unknown)


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

CASE_TYPE_TO_TREE = {
    "09-private-lending": "09-民间借贷纠纷-民事起诉状",
    "05-divorce": "05-离婚纠纷-民事起诉状",
}

RULE_BUILDERS = {
    "09-private-lending": build_rules_02_private_lending,
    "05-divorce": build_rules_05_divorce,
    "06-sale": build_rules_06_sale,
    "15-labor": build_rules_15_labor,
    "21-traffic": build_rules_21_traffic,
    "22-copyright": build_rules_22_copyright,
    "23-trademark": build_rules_23_trademark,
    "27-tradesecret": build_rules_27_tradesecret,
    "24-patent": build_rules_24_patent,
    "28-tech": build_rules_28_tech,
    "13-construction": build_rules_13_construction,
    "08-loan": build_rules_08_loan,
    "10-creditcard": build_rules_10_creditcard,
    "07-house-sale": build_rules_07_house_sale,
    "11-lease": build_rules_11_lease,
    "14-property": build_rules_14_property,
    "12-lease-finance": build_rules_12_lease_finance,
    "16-securities-fraud": build_rules_16_securities_fraud,
    "17-property-loss": build_rules_17_property_loss,
    "18-liability": build_rules_18_liability,
    "19-guarantee": build_rules_19_guarantee,
    "20-personal": build_rules_20_personal,
    "25-design-patent": build_rules_25_design_patent,
    "29-unfair-competition": build_rules_29_unfair_competition,
    "30-civil-monopoly": build_rules_30_civil_monopoly,
    "60-enforcement": build_rules_60_enforcement,
    "31-tm-rejection": build_rules_31_tm_rejection,
    "32-tm-cancellation": build_rules_32_tm_cancellation,
    "33-tm-invalidity": build_rules_33_tm_invalidity,
    "34-patent-rejection": build_rules_34_patent_rejection,
    "35-patent-invalidity": build_rules_35_patent_invalidity,
    "61-limit-lift": build_rules_61_limit_lift,
    "62-distribution": build_rules_62_distribution,
    "63-guarantee": build_rules_63_guarantee,
    "64-preemption": build_rules_64_preemption,
    "65-objection": build_rules_65_objection,
    "66-reconsideration": build_rules_66_reconsideration,
    "67-supervision": build_rules_67_supervision,
    "68-non-execution": build_rules_68_non_execution,
    "26-plant-variety": build_rules_26_plant_variety,
    "36-admin-monopoly": build_rules_36_admin_monopoly,
    "37-ship-collision": build_rules_37_ship_collision,
    "38-maritime-injury": build_rules_38_maritime_injury,
    "39-freight-forward": build_rules_39_freight_forward,
    "40-crew-labor": build_rules_40_crew_labor,
    "41-env-pollution": build_rules_41_env_pollution,
    "42-eco-damage": build_rules_42_eco_damage,
    "43-eco-compensation": build_rules_43_eco_compensation,
    "44-admin-penalty": build_rules_44_admin_penalty,
    "45-admin-enforcement": build_rules_45_admin_enforcement,
    "46-admin-license": build_rules_46_admin_license,
    "47-land-expropriation": build_rules_47_land_expropriation,
    "48-work-injury": build_rules_48_work_injury,
    "49-info-disclosure": build_rules_49_info_disclosure,
    "50-admin-reconsider": build_rules_50_admin_reconsider,
    "51-admin-agreement": build_rules_51_admin_agreement,
    "52-admin-compensation": build_rules_52_admin_compensation,
    "53-admin-damage": build_rules_53_admin_damage,
    "54-non-performance": build_rules_54_non_performance,
    "56-illegal-detention": build_rules_56_illegal_detention,
    "57-wrongful-conviction": build_rules_57_wrongful_conviction,
    "58-negligence": build_rules_58_negligence,
    "59-wrongful-execution": build_rules_59_wrongful_execution,
}

# ---------------------------------------------------------------------------
# 通用级接入（v0.4）：精调案由之外的编号（"01"…"68"）自动路由到 generic_rules
# ---------------------------------------------------------------------------

_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"


def _generic_ns() -> list[str]:
    import generic_rules
    mains = [n for n in generic_rules.generic_case_numbers(_TEMPLATES_DIR)
             if n not in ("05", "09")]
    answers = [f"{n}-answer" for n in generic_rules.generic_case_numbers(_TEMPLATES_DIR)
               if generic_rules.answer_tree_for(n, _TEMPLATES_DIR) is not None
               and f"{n}-answer" not in mains]
    return mains + answers


def _lookup_tree_by_slug(case_type: str) -> str:
    """精调 slug（06-sale 等）→ 编号前缀的首个主文书树。"""
    nn = case_type.split("-")[0]
    cands = sorted(d.name for d in _TEMPLATES_DIR.iterdir() if d.is_dir() and d.name.startswith(nn + "-"))
    for marker in ("民事起诉状", "行政起诉状"):
        for c in cands:
            if c.endswith(marker):
                return c
    return cands[0]


def resolve_case(case_type: str, templates_dir: Path | None = None) -> tuple[Path, "Callable[[], list[RuleFunc]]"]:
    """case-type → (模板树路径, 规则构建器)。精调 key 优先，两位编号走通用级。"""
    base = templates_dir or _TEMPLATES_DIR
    if case_type in RULE_BUILDERS:
        tree = CASE_TYPE_TO_TREE.get(case_type) or _lookup_tree_by_slug(case_type)
        return base / tree, (lambda elements=None: RULE_BUILDERS[case_type](base / tree, elements))
    import generic_rules
    # 答辩状路由：NN-answer → 答辩状树
    if case_type.endswith("-answer"):
        nn = case_type[:-7]
        tree = generic_rules.answer_tree_for(nn, base)
        if tree is None:
            raise SystemExit(f"[fill_template] 错误：编号 {nn} 无答辩状模板树")
        tree_dir = base / tree
        return tree_dir, (lambda elements=None: generic_rules.build_generic_rules(tree_dir, elements))
    tree = generic_rules.primary_tree_for(case_type, base)
    if tree is None:
        raise SystemExit(f"[fill_template] 错误：编号 {case_type} 无主文书模板树")
    tree_dir = base / tree
    return tree_dir, (lambda elements=None: generic_rules.build_generic_rules(tree_dir, elements))


def apply_rules(doc: DocParts, rules: list[RuleFunc], elements: dict) -> dict:
    """应用规则，并识别“有输入却全部跳过”的路径。

    多个规则可针对同一字段的不同模板布局；因此以 path 分组，只要其中
    一条成功就不误报。当 elements[path] 有实际值且该组无一命中时，
    返回 unresolved_inputs，由主流程 fail-closed。
    """
    # 保留 element proxy 强引用，避免只存整数 id 后 lxml 重建 proxy 或 Python
    # 复用 id，导致未改段落被误判为新增长段。
    original_paragraphs = {p._p: p.text for p in iter_paragraphs(doc)}
    details = []
    applied_count = 0
    skipped_count = 0
    path_outcomes: dict[str, list[str]] = {}
    scoped_yn_paths: set[str] = set()
    path_pattern = re.compile(
        # 只对“直接写文本”规则做 path 级硬判定。勾选规则常与通用
        # gen[勾选*] 重叠，尚未建立 Schema 时仅凭单条 pick 跳过会误报。
        r"^(?:replace|fill_after|swap|insparas|amt|dint|damt|scoped_yn)\[(.+)\]$"
    )
    for rule in rules:
        name = getattr(rule, "__name__", "rule")
        match = path_pattern.match(name)
        path = match.group(1) if match else None
        if path and name.startswith("scoped_yn["):
            scoped_yn_paths.add(path)
        try:
            if rule(doc, elements):
                applied_count += 1
                details.append(("applied", name))
                if path:
                    path_outcomes.setdefault(path, []).append("applied")
            else:
                skipped_count += 1
                details.append(("skipped", name))
                if path:
                    path_outcomes.setdefault(path, []).append("skipped")
        except Exception as e:
            skipped_count += 1
            details.append(("error", f"{name}: {e}"))
            if path:
                path_outcomes.setdefault(path, []).append("error")
            print(f"[fill_template] 规则错误: {name}: {e}", file=sys.stderr)
    unresolved = []
    for path, outcomes in path_outcomes.items():
        value = _get_path(elements, path)
        # False 在旧版字段中既可表示“不勾选”，也可表示“勾否”。
        # Schema 尚未区分两种语义，此门禁先对有实际承载内容的 truthy 值阻断。
        if path in scoped_yn_paths:
            has_value = isinstance(value, dict) and isinstance(value.get("勾选"), bool)
        else:
            has_value = bool(value)
        if has_value and "applied" not in outcomes:
            unresolved.append(path)

    # 一些通用/案由闭包直接给 p.text 赋值或插入新段落，绕过文本替换原语。
    # 在全部规则完成后对真实段落差异统一收口：最终长段落移除异常右缩进；
    # 单段新增达到长行阈值时，显式允许所属表格行自然跨页。
    long_threshold = _long_row_split_threshold()
    for paragraph in iter_paragraphs(doc):
        original = original_paragraphs.get(paragraph._p)
        if original == paragraph.text:
            continue
        _normalize_long_text_capacity(
            paragraph, paragraph.text, allow_row_split=False
        )
        growth = len(paragraph.text) if original is None else max(0, len(paragraph.text) - len(original))
        if len(paragraph.text) >= long_threshold and growth >= long_threshold:
            _mark_row_splittable(paragraph)
    return {
        "applied": applied_count,
        "skipped": skipped_count,
        "details": details,
        "unresolved_inputs": sorted(unresolved),
    }


def load_text_parts(tree_dir: Path) -> dict[str, etree._ElementTree]:
    """读取模板树中所有 word/*.xml 文本 part（跳过 .rels）。"""
    parts = {}
    for f in sorted(tree_dir.rglob("*.xml")):
        rel = f.relative_to(tree_dir).as_posix()
        if not rel.startswith("word/") or rel.endswith(".rels"):
            continue
        try:
            parts[rel] = etree.parse(str(f))
        except etree.XMLSyntaxError as e:
            print(f"[fill_template] 警告：跳过解析失败的 part {rel}: {e}", file=sys.stderr)
    return parts


def merge_sections_and_normalize(
    parts: dict, layout_policy: dict | None = None,
) -> dict[str, int]:
    """后处理页面和表格，但不破坏横竖版切换。

    官方模板用大量 next-page 节和左/右交替边距模拟书籍排版。
    先前的“只保留最后一个段落级 sectPr”会把 24/25 专利模板中的
    纵向正文误并入横向附件节，并使宽表回落纵向页。现在只合并同方向的
    主表节，永久保留横竖版边界；附件标题以显式分页符起页。

    表格统一使用 fixed + 显式居中 + 零缩进，左右页边距按当前节最宽表
    对称计算；保留原模板上/下边距。每行加 cantSplit，阻止可避免的跨页拆行；
    对高于整页的合法长行，排版器仍可按自身规则自然换页。
    """
    W = "{%s}" % W_NS
    long_row_split_min_chars = int(
        (layout_policy or {}).get("long_row_split_min_chars", 300)
    )
    stats = {"sections_removed": 0, "page_breaks_added": 0,
             "tables_centered": 0, "rows_protected": 0, "orientation_fixed": 0,
             "trailing_empty_paragraphs_removed": 0,
             "long_rows_split_enabled": 0}

    def section_ranges(body):
        ranges = []
        start = 0
        children = list(body)
        for i, child in enumerate(children):
            if child.tag != f"{W}p":
                continue
            sect = child.find(f"./{W}pPr/{W}sectPr")
            if sect is not None:
                ranges.append((start, i + 1, sect, i))
                start = i + 1
        final = body.find(f"./{W}sectPr")
        if final is not None:
            ranges.append((start, len(children), final, len(children) - 1))
        return ranges

    def max_table_width(children, start, end):
        widest = 0
        for child in children[start:end]:
            tables = ([child] if child.tag == f"{W}tbl" else []) + child.findall(f".//{W}tbl")
            for table in tables:
                width = sum(int(col.get(f"{W}w") or 0)
                            for col in table.findall(f"./{W}tblGrid/{W}gridCol"))
                widest = max(widest, width)
        return widest

    def normalize_section(sect, need):
        size = sect.find(f"./{W}pgSz")
        margin = sect.find(f"./{W}pgMar")
        if size is None or margin is None:
            return
        try:
            width = int(size.get(f"{W}w") or 11906)
            height = int(size.get(f"{W}h") or 16838)
        except ValueError:
            width, height = 11906, 16838
        # 当宽表在纵向页无法容纳、但旋转后可容纳时，修正为横向。
        if need and need > width - 800 and height > width and need <= height - 800:
            width, height = height, width
            size.set(f"{W}w", str(width))
            size.set(f"{W}h", str(height))
            size.set(f"{W}orient", "landscape")
            stats["orientation_fixed"] += 1
        elif width > height:
            size.set(f"{W}orient", "landscape")
        if need:
            side = max(0, (width - need) // 2)
        else:
            try:
                side = min(int(margin.get(f"{W}left") or 0), int(margin.get(f"{W}right") or 0))
            except ValueError:
                side = 0
        margin.set(f"{W}left", str(side))
        margin.set(f"{W}right", str(side))

    def orientation(sect):
        size = sect.find(f"./{W}pgSz")
        if size is None:
            return (0, 0)
        return (int(size.get(f"{W}w") or 0), int(size.get(f"{W}h") or 0))

    def insert_before_first(parent, element, local_names):
        target_tags = {f"{W}{name}" for name in local_names}
        for position, child in enumerate(parent):
            if child.tag in target_tags:
                parent.insert(position, element)
                return element
        parent.append(element)
        return element

    for tree in parts.values():
        body = tree.getroot().find(f"{W}body")
        if body is None:
            continue

        # 表内人工硬分页符会造成同一行的非确定性拆页，统一清除。
        for table in body.findall(f".//{W}tbl"):
            for br in table.findall(f".//{W}br[@{W}type='page']"):
                br.getparent().remove(br)

        # 先按原始节的内容宽度修正显然错误的页面方向。
        ranges = section_ranges(body)
        children = list(body)
        for start, end, sect, _ in ranges:
            normalize_section(sect, max_table_width(children, start, end))

        # 保留所有横竖版切换与明确附件边界；其余同方向分节属于官方书册
        # 的分页痕迹，统一合并并让后续表格自然续排。官方 56/61/67 等模板
        # 把分节放在独立空段落上：字体度量变化使前表恰好铺满时，该段落会
        # 独占下一页，形成“只有页码”的空白页。把它改成空段落段前分页仍会
        # 触发同一类 LibreOffice 波动，因此这里不保留任何空段落分页载体。
        keep_indices = set()
        paragraph_ranges = ranges[:-1] if ranges else []
        for i, current in enumerate(paragraph_ranges):
            next_range = ranges[i + 1]
            if orientation(current[2]) != orientation(next_range[2]):
                keep_indices.add(current[3])
                continue
            # 已进入附件内容后的节边界可能继续承载下一张附件表（24/25
            # 专利模板）。不能把它降级成普通段前分页，否则会丢失附件节的
            # 独立页眉/页脚与页面设置语义。
            if any(
                child.tag == f"{W}p"
                and re.fullmatch(
                    r"附件(?:\s*[0-9一二三四五六七八九十]+)?",
                    "".join(t.text or "" for t in child.iter(Wt)).strip(),
                )
                for child in children[current[0]:current[1]]
            ):
                keep_indices.add(current[3])
                continue
            # 官方附件前的 same-orientation next-page 节同样是有意义的页面边界。
            # 旧逻辑把它当普通主文节删除，随后再给附件标题叠加硬分页；当前文
            # 恰好自然铺满整页时，LibreOffice 会因此生成“只有页码”的空白页。
            # 跳过空段落查看该节后的首个实质节点，若是附件标题就保留原节。
            for following in children[current[3] + 1:]:
                following_text = "".join(t.text or "" for t in following.iter(Wt)).strip()
                if following.tag == f"{W}p" and not following_text:
                    continue
                if (following.tag == f"{W}p"
                        and re.fullmatch(
                            r"附件(?:\s*[0-9一二三四五六七八九十]+)?",
                            following_text,
                        )):
                    keep_indices.add(current[3])
                break
        for _start, _end, sect, index in paragraph_ranges:
            if index in keep_indices:
                continue
            parent = sect.getparent()
            if parent is not None:
                parent.remove(sect)
                stats["sections_removed"] += 1

        # 合并后再按新节范围对称计算边距，并统一表格居中/拆行策略。
        ranges = section_ranges(body)
        children = list(body)
        for start, end, sect, _ in ranges:
            normalize_section(sect, max_table_width(children, start, end))
        for table in body.findall(f".//{W}tbl"):
            properties = table.find(f"./{W}tblPr")
            if properties is None:
                properties = etree.Element(f"{W}tblPr")
                table.insert(0, properties)
            jc = properties.find(f"./{W}jc")
            if jc is None:
                jc = insert_before_first(
                    properties,
                    etree.Element(f"{W}jc"),
                    ("tblCellSpacing", "tblInd", "tblBorders", "shd", "tblLayout",
                     "tblCellMar", "tblLook", "tblCaption", "tblDescription", "tblPrChange"),
                )
            jc.set(f"{W}val", "center")
            indent = properties.find(f"./{W}tblInd")
            if indent is None:
                indent = insert_before_first(
                    properties,
                    etree.Element(f"{W}tblInd"),
                    ("tblBorders", "shd", "tblLayout", "tblCellMar", "tblLook",
                     "tblCaption", "tblDescription", "tblPrChange"),
                )
            indent.set(f"{W}w", "0")
            indent.set(f"{W}type", "dxa")
            layout = properties.find(f"./{W}tblLayout")
            if layout is None:
                layout = insert_before_first(
                    properties,
                    etree.Element(f"{W}tblLayout"),
                    ("tblCellMar", "tblLook", "tblCaption", "tblDescription", "tblPrChange"),
                )
            layout.set(f"{W}type", "fixed")
            stats["tables_centered"] += 1
            for row in table.findall(f"./{W}tr"):
                row_properties = row.find(f"./{W}trPr")
                if row_properties is None:
                    row_properties = etree.Element(f"{W}trPr")
                    row.insert(0, row_properties)
                cant_split = row_properties.find(f"./{W}cantSplit")
                row_text = "".join(t.text or "" for t in row.iter(Wt))
                explicitly_splittable = (
                    cant_split is not None
                    and (cant_split.get(f"{W}val") or "").lower()
                    in {"0", "false", "off", "no"}
                )
                if explicitly_splittable and len(row_text) >= long_row_split_min_chars:
                    stats["long_rows_split_enabled"] += 1
                    continue
                if cant_split is None:
                    cant_split = insert_before_first(
                        row_properties,
                        etree.Element(f"{W}cantSplit"),
                        ("trHeight", "tblHeader", "tblCellSpacing", "jc", "hidden",
                         "cantSplit", "tblPrEx", "trPrChange"),
                    )
                else:
                    cant_split.attrib.pop(f"{W}val", None)
                stats["rows_protected"] += 1

        # 附件标题必须起页。若前一段已保留 sectPr（如横竖版切换或官方附件
        # next-page 边界），不再叠加分页符，避免正文自然铺满时制造空白页。
        children = list(body)
        for i, child in enumerate(children):
            if child.tag != f"{W}p":
                continue
            text = "".join(t.text or "" for t in child.iter(Wt)).strip()
            if not re.fullmatch(r"附件(?:\s*[0-9一二三四五六七八九十]+)?", text):
                continue
            # 标题前常有 1—3 个空段落；向前跨过空段落查找 sectPr，
            # 避免“已 next-page 分节 + 再加 page break”生成空白页。
            previous_has_section = False
            for previous in reversed(children[:i]):
                if previous.find(f".//{W}sectPr") is not None:
                    previous_has_section = True
                    break
                if previous.tag == f"{W}tbl":
                    break
                previous_text = "".join(t.text or "" for t in previous.iter(Wt)).strip()
                if previous_text:
                    break
            already_breaks = child.find(f".//{W}br[@{W}type='page']") is not None
            if previous_has_section or already_breaks:
                continue
            run = etree.Element(f"{W}r")
            br = etree.SubElement(run, f"{W}br")
            br.set(f"{W}type", "page")
            ppr = child.find(f"./{W}pPr")
            child.insert(1 if ppr is not None else 0, run)
            stats["page_breaks_added"] += 1

        # 删除节属性后，原承载分节的空段落可能残留在正文末尾。末表/签名
        # 恰好落到页底时，这些段落会独占一张只含页码的尾页。只清理最终
        # sectPr 之前没有任何文字、域、图形、分页或节语义的空段落；正文
        # 中间用于留白的段落及附件边界均不触碰。
        protected_empty_content = {
            "sectPr", "pageBreakBefore", "br", "drawing", "pict", "object",
            "fldSimple", "instrText", "hyperlink", "bookmarkStart", "bookmarkEnd",
            "footnoteReference", "endnoteReference", "commentReference",
            "commentRangeStart", "commentRangeEnd", "permStart", "permEnd", "sdt", "tab",
        }
        # 若最后一个实质内容节以空段落 sectPr 收尾，而其后只有 body 级
        # sectPr，LibreOffice 会为这个没有内容的最终节生成一张“仅页码”
        # 的空白页。把前一节属性提升为 body 级属性，既保留附件实际使用的
        # 页边距、页脚和方向，也消除无内容的尾节。
        while len(body) >= 2:
            candidate = body[-2]
            final_section = body[-1]
            paragraph_section = (
                candidate.find(f"./{W}pPr/{W}sectPr")
                if candidate.tag == f"{W}p"
                else None
            )
            if (
                paragraph_section is not None
                and final_section.tag == f"{W}sectPr"
                and not "".join(t.text or "" for t in candidate.iter(Wt)).strip()
                and not any(
                    etree.QName(node).localname in protected_empty_content - {"sectPr"}
                    for node in candidate.iter()
                )
            ):
                body.replace(final_section, copy.deepcopy(paragraph_section))
                body.remove(candidate)
                stats["sections_removed"] += 1
                stats["trailing_empty_paragraphs_removed"] += 1
                continue
            if candidate.tag != f"{W}p":
                break
            if "".join(t.text or "" for t in candidate.iter(Wt)).strip():
                break
            if any(
                etree.QName(node).localname in protected_empty_content
                for node in candidate.iter()
            ):
                break
            body.remove(candidate)
            stats["trailing_empty_paragraphs_removed"] += 1
    return stats


def _fc_match_has_cjk(name: str, fc_match: str) -> bool:
    """用 fc-match 验证字体名在本机会解析为覆盖中文的字形。

    fontconfig 对不存在的名字也总返回“最佳匹配”（如 黑体/楷体 → Verdana），
    所以必须检查解析结果的 lang 覆盖是否含 zh，而不是只看命令是否成功。
    LibreOffice 的字体查找走同一条 fontconfig 链路，因此该验证即
    “该名字在渲染环境中能取到中文字形”的可机检证据。
    """
    import subprocess

    try:
        proc = subprocess.run(
            [fc_match, "-f", "%{file}|%{lang}", "--", name],
            capture_output=True, text=True, timeout=15, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if proc.returncode != 0 or not proc.stdout.strip():
        return False
    fields = proc.stdout.strip().split("|")
    langs = fields[1:] if len(fields) > 1 else []
    return any(lang == "zh" or lang.startswith("zh-") for lang in langs)


# rFonts 的字体槽：凡属性值等于被映射原字体的槽都要改写（缺一会被
# LibreOffice 的继承样式/混排 run 选择逻辑继续错配到无中文字形的字体）。
FONT_SLOTS = ("eastAsia", "ascii", "hAnsi", "cs")


def apply_font_compatibility(tree_dir: Path, policy: dict) -> dict:
    """中文字体兼容：按 config 策略重写已知不兼容字体的全部字体槽引用。

    官方模板正文/标题多指向 方正书宋_GBK / 方正大标宋_GBK 等商业字体；
    少数模板还直接引用 LibreOffice 下解析不稳定的 macOS 字体族名。
    在没有这些精确字体名的环境（典型：LibreOffice + fontconfig），fontTable
    里的 altName（Arial Unicode MS）往往也不存在，fontconfig 会把陌生家族名
    模糊错配到无中文字形的拉丁字体（实测 Verdana；裸名「黑体」「楷体」同样
    错配 Verdana），中文整段渲染为空白。

    只改 eastAsia 并不足够：rFonts 的 ascii/hAnsi/cs 槽若残留方正旧名，
    LibreOffice 对继承样式或中西混排的 run 仍会按这些槽选字体，继续错配到
    Verdana，视觉上中文字形为空白（PDF 文本层却仍可提取，存活率被高估）。
    因此对 eastAsia/ascii/hAnsi/cs 四个槽中“值等于被映射原字体”的属性，
    一律改写为该原字体候选链中已验证的替代名；Times New Roman/Arial 等
    不在映射表的正常字体保持不动。

    策略中每个原字体对应一个有序候选字体列表；本函数用 fc-match 逐个验证，
    只采用首个 lang 覆盖中文的名字。本机无 fc-match（如 Windows + Word，
    宋体/雅黑为系统内置）时无法验证，按候选链首位写入并明确告警。候选全部
    无法解析出中文覆盖字体时返回 ok=False，由调用方 fail-closed 阻断生成
    ——此时渲染必然丢字，不得产出不可读文书。
    """
    W = "{%s}" % W_NS
    stats = {
        "attribute_count": 0, "altname_count": 0, "fonts": {},
        "unresolved": [], "unverified": [], "ok": True,
    }
    section = policy.get("font_compatibility") or {}
    if not section.get("enabled", True):
        return stats
    raw_map = section.get("cjk_replacements") or {}
    candidates: dict[str, list[str]] = {
        str(font): [str(n) for n in names] if isinstance(names, list) else [str(names)]
        for font, names in raw_map.items()
    }
    if not candidates:
        return stats

    # 逐原字体解析候选链：首个 fc-match 验证为中文覆盖的名字胜出。
    import shutil as _shutil
    fc_match = _shutil.which("fc-match")
    resolved: dict[str, str] = {}
    for font, names in candidates.items():
        if fc_match is None:
            # 无 fontconfig 的环境（Windows/Word 场景）无法验证：按首位写入并告警。
            resolved[font] = names[0]
            stats["unverified"].append(font)
            continue
        chosen = next(
            (name for name in names if _fc_match_has_cjk(name, fc_match)), None
        )
        if chosen is None:
            stats["unresolved"].append(font)
        else:
            resolved[font] = chosen
    if stats["unresolved"]:
        stats["ok"] = False
        return stats

    def rewrite_rfonts(rfonts) -> int:
        count = 0
        for slot in FONT_SLOTS:
            value = rfonts.get(f"{W}{slot}")
            if value in resolved:
                rfonts.set(f"{W}{slot}", resolved[value])
                count += 1
        return count

    # 1) 重写全部文本 part 中 rFonts 四槽的不兼容字体引用
    #    （document/styles/footer 等）。
    for xml_file in sorted((tree_dir / "word").glob("*.xml")):
        if xml_file.name == "fontTable.xml":
            continue
        try:
            tree = etree.parse(str(xml_file))
        except etree.XMLSyntaxError:
            continue
        count = 0
        for rfonts in tree.iter(f"{W}rFonts"):
            count += rewrite_rfonts(rfonts)
        if count:
            xml_file.write_bytes(
                etree.tostring(tree, xml_declaration=True, encoding="UTF-8", standalone=True)
            )
            stats["attribute_count"] += count

    # 2) fontTable：给被替代的原字体条目补 altName=替代名（保留条目本身，
    #    已有 altName 直接覆盖），Word/其他阅读器按原字体名查找失败时同样
    #    命中同一个已验证可渲染中文的替代字体。
    font_table = tree_dir / "word" / "fontTable.xml"
    if font_table.exists():
        try:
            tree = etree.parse(str(font_table))
        except etree.XMLSyntaxError:
            tree = None
        if tree is not None:
            for font in tree.iter(f"{W}font"):
                name = font.get(f"{W}name")
                if name not in resolved:
                    continue
                stats["fonts"][name] = resolved[name]
                alt = font.find(f"{W}altName")
                if alt is None:
                    alt = etree.Element(f"{W}altName")
                    font.insert(0, alt)
                alt.set(f"{W}val", resolved[name])
                stats["altname_count"] += 1
            font_table.write_bytes(
                etree.tostring(tree, xml_declaration=True, encoding="UTF-8", standalone=True)
            )
    return stats


def _find_checkbox_symbol_font(candidates: list[str]) -> str | None:
    """只接受本机精确匹配、非彩色且同时覆盖空/勾选框的符号字体。"""
    import subprocess
    fc_match = shutil.which("fc-match")
    if not fc_match:
        return None
    for name in candidates:
        try:
            proc = subprocess.run(
                [fc_match, "-f", "%{family}|%{color}|%{charset}", "--", name],
                capture_output=True, text=True, timeout=15, check=False,
            )
            if proc.returncode != 0:
                continue
            family, color, charset = proc.stdout.strip().split("|", 2)
            if name.casefold() not in {f.strip().casefold() for f in family.split(",")} or color.casefold() != "false":
                continue
            coverage = []
            for token in charset.split():
                start, _, end = token.partition("-")
                coverage.append((int(start, 16), int(end or start, 16)))
            if all(any(lo <= point <= hi for lo, hi in coverage) for point in (0x25A1, 0x2611)):
                return name
        except (OSError, subprocess.SubprocessError, ValueError):
            continue
    return None


def apply_checkbox_symbol_compatibility(tree_dir: Path, policy: dict) -> dict:
    """可选：只处理已选中且狭窄的纯“是/否”表格段，不改原缩进及表格网格。

    原模板部分合并格用直接右缩进将可用宽度压至 422/423 twips；
    彩色 fallback 的勾选符号会把“是”或“否”拆成独立行。仅分离框字符的 run，
    克隆原字体/字号/间距属性并指定已机检的非彩色符号字体，不动任何其他字符。
    """
    W = "{%s}" % W_NS
    stats = {"targets": 0, "symbols": 0, "font": None, "ok": True, "reason": ""}
    path = tree_dir / "word" / "document.xml"
    tree = etree.parse(str(path))
    section = policy.get("checkbox_symbol_compatibility") or {}
    threshold = int(section.get("max_remaining_twips", 600))
    targets = []
    for p in tree.iter(f"{W}p"):
        value = "".join(t.text or "" for t in p.iter(f"{W}t"))
        if value.count("☑") != 1 or not re.fullmatch(r"是[□☑]\s+否[□☑]", value):
            continue
        parent = p.getparent()
        if parent is None or parent.tag != f"{W}tc":
            continue
        ind = p.find(f"./{W}pPr/{W}ind")
        width = parent.find(f"./{W}tcPr/{W}tcW")
        if ind is None or width is None or width.get(f"{W}type") != "dxa":
            continue
        if any(ind.get(f"{W}{name}") is not None for name in ("leftChars", "rightChars", "start", "end", "startChars", "endChars")):
            continue
        try:
            left = int(ind.get(f"{W}left", "0"))
            right = int(ind.get(f"{W}right", "0"))
            remaining = int(width.get(f"{W}w", "0")) - left - right
        except ValueError:
            continue
        if left < 0 or right <= 0 or not 0 < remaining <= threshold:
            continue
        targets.append(p)
    stats["targets"] = len(targets)
    if not targets:
        return stats
    font = _find_checkbox_symbol_font(section.get("candidates") or [])
    if not font:
        stats.update(ok=False, reason="未找到经验证的非彩色符号字体（需同时覆盖 □/☑）；未启用不确定字体回退")
        return stats
    stats["font"] = font
    for p in targets:
        original = "".join(t.text or "" for t in p.iter(f"{W}t"))
        symbol_runs = []
        for run in p.findall(f"{W}r"):
            if not any(ch in "".join(t.text or "" for t in run.iter(f"{W}t")) for ch in "□☑"):
                continue
            nodes = run.findall(f"{W}t")
            if len(nodes) != 1 or any(child.tag not in (f"{W}rPr", f"{W}t") for child in run):
                stats.update(ok=False, reason="临时符号字体策略遇到非简单选项 run；拒绝不完整重写")
                return stats
            symbol_runs.append(run)
        if sum(("".join(t.text or "" for t in r.iter(f"{W}t"))).count(ch) for r in symbol_runs for ch in "□☑") != 2:
            stats.update(ok=False, reason="选项的两个方框不在可保真的直接 run 内")
            return stats
        for run in symbol_runs:
            content = run.find(f"{W}t").text or ""
            pos = p.index(run)
            for chunk in re.split(r"([□☑])", content):
                if not chunk:
                    continue
                new_run = copy.deepcopy(run)
                node = new_run.find(f"{W}t")
                node.text = chunk
                if chunk != chunk.strip():
                    node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                if chunk in ("□", "☑"):
                    rpr = new_run.find(f"{W}rPr")
                    if rpr is None:
                        rpr = etree.Element(f"{W}rPr")
                        new_run.insert(0, rpr)
                    rf = rpr.find(f"{W}rFonts")
                    if rf is None:
                        rf = etree.Element(f"{W}rFonts")
                        style = rpr.find(f"{W}rStyle")
                        rpr.insert(rpr.index(style) + 1 if style is not None else 0, rf)
                    for attribute in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme", "csTheme"):
                        rf.attrib.pop(f"{W}{attribute}", None)
                    for slot in FONT_SLOTS:
                        rf.set(f"{W}{slot}", font)
                    stats["symbols"] += 1
                p.insert(pos, new_run)
                pos += 1
            p.remove(run)
        if "".join(t.text or "" for t in p.iter(f"{W}t")) != original:
            stats.update(ok=False, reason="符号字体策略改变了模板文字，拒绝输出")
            return stats
    path.write_bytes(etree.tostring(tree, xml_declaration=True, encoding="UTF-8", standalone=True))
    return stats


def apply_publication_mark_cleanup(tree_dir: Path, policy: dict) -> dict:
    """按 config 策略清理模板残留的出版物页码（25-专利：430 图片 / 431 文本框）。

    法院发放的部分基准件把出版排版用的页码留在正文里，与页脚 PAGE 域构成
    双页码。本函数只处理 config/layout-policy.json 中对应模板
    publication_mark_cleanup 段点名的内容，识别是精确的：
    - forbidden_text_marks：仅命中图形对象（VML v:textbox 等）内文本
      恰为该标记的宿主 run，普通正文文字（案号/年份/金额/表格序号）
      一律不扫描、不改动；
    - forbidden_images：关系 Target 与（可复核的）sha256 双重确认，
      只删被点名的图片引用。
    删除后清理因此失去引用的 media 文件。原始 templates 树绝不改动：
    本函数只在生成流程复制出的临时树上执行。
    """
    W = "{%s}" % W_NS
    R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    R = "{%s}" % R_NS
    stats = {
        "textboxes_removed": 0, "images_removed": 0,
        "relationships_removed": 0, "media_removed": 0,
        "hash_mismatches": [],
    }
    section = policy.get("publication_mark_cleanup") or {}
    if not section.get("enabled", True):
        return stats
    forbidden_marks = [str(m) for m in (section.get("forbidden_text_marks") or [])]
    forbidden_images = section.get("forbidden_images") or []

    document_path = tree_dir / "word" / "document.xml"
    if not document_path.exists():
        return stats
    document = etree.parse(str(document_path))

    def host_run(node):
        """向上找图形对象的 w:r 宿主；图形不在 run 内时返回 None。"""
        while node is not None:
            if node.tag == f"{W}r":
                return node
            node = node.getparent()
        return None

    # 1) 图形对象内文本恰为禁止标记的宿主 run（普通正文不受影响）。
    if forbidden_marks:
        doomed_runs = []
        for run in document.iter(f"{W}r"):
            text = "".join(t.text or "" for t in run.iter(f"{W}t")).strip()
            if text in forbidden_marks and (
                run.find(".//{urn:schemas-microsoft-com:vml}textbox") is not None
                or run.find(f".//{W}pict") is not None
                or run.find(f".//{W}drawing") is not None
            ):
                doomed_runs.append(run)
        for run in doomed_runs:
            parent = run.getparent()
            if parent is not None:
                parent.remove(run)
                stats["textboxes_removed"] += 1

    # 2) 被点名图片的引用 run + 关系条目（Target 与 sha256 双重确认：
    #    哈希不符说明模板图片已被替换，不删，交由 gate 报精确错误）。
    rels_path = tree_dir / "word" / "_rels" / "document.xml.rels"
    rels_tree = etree.parse(str(rels_path)) if rels_path.exists() else None
    doomed_rids: set[str] = set()
    doomed_media: set[Path] = set()
    if rels_tree is not None and forbidden_images:
        for rel in rels_tree.getroot():
            if not (rel.get("Type") or "").endswith("/image"):
                continue
            target = (rel.get("Target") or "").lstrip("/")
            for rule in forbidden_images:
                rule_target = str(rule.get("target") or "").strip().lstrip("/")
                if not rule_target:
                    continue
                if target != rule_target and not target.endswith("/" + rule_target):
                    continue
                media_path = tree_dir / "word" / target
                if media_path.exists():
                    actual = hashlib.sha256(media_path.read_bytes()).hexdigest()
                    if actual != str(rule.get("sha256") or ""):
                        stats["hash_mismatches"].append(
                            f"{target}: 文件哈希 {actual[:12]}… 与策略 {str(rule.get('sha256'))[:12]}… 不符，未删除"
                        )
                        continue
                    doomed_media.add(media_path)
                doomed_rids.add(rel.get("Id") or "")
        if doomed_rids:
            for attr_tag in (f"{R}embed", f"{R}id", f"{R}link"):
                for node in document.iter():
                    if node.get(attr_tag) in doomed_rids:
                        run = host_run(node)
                        if run is not None and run.getparent() is not None:
                            run.getparent().remove(run)
                            stats["images_removed"] += 1
            for rel in list(rels_tree.getroot()):
                if (rel.get("Id") or "") in doomed_rids:
                    rels_tree.getroot().remove(rel)
                    stats["relationships_removed"] += 1

    if stats["textboxes_removed"] or stats["images_removed"] or doomed_rids:
        document_path.write_bytes(
            etree.tostring(document, xml_declaration=True, encoding="UTF-8", standalone=True)
        )
        if rels_tree is not None and stats["relationships_removed"]:
            rels_path.write_bytes(
                etree.tostring(rels_tree, xml_declaration=True, encoding="UTF-8", standalone=True)
            )

    # 3) 只清理 policy 点名且哈希一致、且经 word 下全部 .rels（含嵌套 part）
    #    确认已无任何引用的 media 文件；其他无引用 media 一律不碰。
    if doomed_media:
        referenced: set[str] = set()
        for rels_file in (tree_dir / "word").rglob("*.rels"):
            try:
                rels = etree.parse(str(rels_file))
            except etree.XMLSyntaxError:
                continue
            base = rels_file.parent.parent  # word/
            for rel in rels.getroot():
                target = rel.get("Target") or ""
                if rel.get("TargetMode") == "External" or not target:
                    continue
                referenced.add(str((base / target.lstrip("/")).resolve()))
        for media_path in sorted(doomed_media):
            if media_path.exists() and str(media_path.resolve()) not in referenced:
                media_path.unlink()
                stats["media_removed"] += 1
    return stats


def apply_semantic_table_headers(tree_dir: Path, policy: dict) -> dict:
    """按 config 表级合同为目标表首部连续行补写 w:tblHeader（跨页重复表头）。

    24/25 专利基准件的「关联民事案件信息表」横跨多页，表头由三行构成
    （表题行/专利信息行/栏目标题行）。Word/LibreOffice 仅在自首行起连续
    各行都声明 tblHeader 时才在续页重复整块表头，因此合同要求：
    - anchor 在全文档唯一命中（找不到/重复命中均属定位失败）；
    - 命中处必须落在目标表首行（锚点不在首行视为模板结构漂移）；
    - 目标表行数不少于 header_rows（行数不足视为结构漂移）。
    定位失败一律记入 errors，由调用方 fail-closed 阻断生成，不做部分写入。
    原始 templates 树绝不改动：本函数只在生成流程复制出的临时树上执行。
    行政确权表的标题在表外：以完整专利元数据段定位首行，重复两行表头，
    仅已知无纵合并的第三个超高数据行可自然分页，避免单加表头造成裁切。
    无对应合同的模板（如 09）按空合同处理，文档零改动。
    """
    W = "{%s}" % W_NS
    stats = {"contracts_applied": 0, "rows_marked": 0, "errors": []}
    section = policy.get("semantic_table_headers") or {}
    if not section.get("enabled", True):
        return stats
    from layout_gate import (
        _semantic_header_contracts, _semantic_header_matches,
        _semantic_header_split_error, _semantic_marker_error, _patent_admin_annex_margin,
    )
    contracts, contract_errors = _semantic_header_contracts(policy)
    if contract_errors:
        stats["errors"].extend(contract_errors)
        return stats

    document_path = tree_dir / "word" / "document.xml"
    if not document_path.exists():
        stats["errors"] = [f"document.xml 不存在：{document_path}"]
        return stats
    if not contracts:
        return stats
    document = etree.parse(str(document_path))
    split_changed = False

    def insert_before_first(parent, element, local_names):
        target_tags = {f"{W}{name}" for name in local_names}
        for position, child in enumerate(parent):
            if child.tag in target_tags:
                parent.insert(position, element)
                return element
        parent.append(element)
        return element

    for contract in contracts:
        anchor = str(contract.get("anchor") or "").strip()
        header_rows = int(contract.get("header_rows") or 0)
        if not anchor or header_rows < 1:
            stats["errors"].append(
                f"表级合同非法：anchor={anchor!r} header_rows={header_rows}"
            )
            continue
        # 锚点全文唯一命中：逐段扫描，段落向上回溯所属行/表
        # （表内段落先遇 w:tr 再遇 w:tbl，即最内层行/表；表外段落两者皆空）。
        hits: list[tuple] = []
        for p in document.iter(f"{W}p"):
            text = "".join(t.text or "" for t in p.iter(f"{W}t"))
            if not _semantic_header_matches(text, contract):
                continue
            node = p.getparent()
            row = table = None
            while node is not None:
                if row is None and node.tag == f"{W}tr":
                    row = node
                elif table is None and node.tag == f"{W}tbl":
                    table = node
                    break
                node = node.getparent()
            hits.append((row, table))
        if not hits:
            stats["errors"].append(f"锚点 {anchor!r} 未命中任何段落，找不到目标表")
            continue
        if len(hits) > 1:
            stats["errors"].append(
                f"锚点 {anchor!r} 命中 {len(hits)} 处，目标表不唯一（重复命中）"
            )
            continue
        row, table = hits[0]
        if table is None or row is None:
            stats["errors"].append(
                f"锚点 {anchor!r} 命中于表格外段落，无法定位目标表"
            )
            continue
        rows = table.findall(f"./{W}tr")
        if not rows or rows[0] is not row:
            position = rows.index(row) + 1 if row in rows else "?"
            stats["errors"].append(
                f"锚点 {anchor!r} 位于目标表第 {position} 行，不在首行"
            )
            continue
        if len(rows) < header_rows:
            stats["errors"].append(
                f"目标表共 {len(rows)} 行，不足合同要求的 header_rows={header_rows}"
            )
            continue
        split_error = _semantic_marker_error(rows) or _semantic_header_split_error(rows, contract, policy)
        if split_error:
            stats["errors"].append(f"表级合同 {anchor!r}：{split_error}")
            continue
        if contract.get("oversized_data_row_column_anchor"):
            margin = _patent_admin_annex_margin(table)
            if margin is None:
                stats["errors"].append(f"表级合同 {anchor!r}：行政附件横版节结构不匹配")
                continue
            if margin.get(f"{W}bottom") != "1200":
                margin.set(f"{W}bottom", "1200")
                split_changed = True
            trpr = rows[2].find(f"./{W}trPr")
            if trpr is None:
                trpr = etree.Element(f"{W}trPr")
                rows[2].insert(0, trpr)
            marker = trpr.find(f"./{W}cantSplit")
            if marker is None:
                marker = insert_before_first(
                    trpr, etree.Element(f"{W}cantSplit"),
                    ("trHeight", "tblHeader", "tblCellSpacing", "jc", "hidden", "ins", "del", "trPrChange"),
                )
            if marker.get(f"{W}val") != "0":
                marker.set(f"{W}val", "0")
                split_changed = True
        marked = 0
        for tr in rows[:header_rows]:
            trpr = tr.find(f"./{W}trPr")
            if trpr is None:
                trpr = etree.Element(f"{W}trPr")
                tr.insert(0, trpr)
            if trpr.find(f"./{W}tblHeader") is not None:
                continue
            # CT_TrPr 顺序：cantSplit/trHeight 之后、tblCellSpacing/jc 之前。
            insert_before_first(
                trpr, etree.Element(f"{W}tblHeader"),
                ("tblCellSpacing", "jc", "hidden", "ins", "del", "trPrChange"),
            )
            marked += 1
        stats["rows_marked"] += marked
        stats["contracts_applied"] += 1

    if not stats["errors"] and (stats["rows_marked"] or split_changed):
        document_path.write_bytes(
            etree.tostring(document, xml_declaration=True, encoding="UTF-8", standalone=True)
        )
    return stats


def fix_footers_and_pagination(tree_dir: Path, page_mode: str = "required") -> int:
    """修复页脚：每个 footer*.xml 的硬编码数字改为 PAGE 域（自动计算页码）。

    模板原版页脚是 '<w:t>351</w:t>' 形式，渲染后永远是 351 而不是实际页码。
    替换为 Word 域 '<w:fldChar begin/> PAGE 字段 <end/>'，打开 Word 时自动计算。
    """
    W = "{%s}" % W_NS
    fixed = 0

    def set_page_field(paragraph) -> None:
        ppr = paragraph.find(f"./{W}pPr")
        if ppr is None:
            ppr = etree.Element(f"{W}pPr")
            paragraph.insert(0, ppr)
        jc = ppr.find(f"./{W}jc")
        if jc is None:
            jc = etree.Element(f"{W}jc")
            for position, child in enumerate(ppr):
                if child.tag in {
                    f"{W}textDirection", f"{W}textAlignment", f"{W}textboxTightWrap",
                    f"{W}outlineLvl", f"{W}divId", f"{W}cnfStyle", f"{W}rPr",
                    f"{W}sectPr", f"{W}pPrChange",
                }:
                    ppr.insert(position, jc)
                    break
            else:
                ppr.append(jc)
        jc.set(f"{W}val", "center")
        old_run = paragraph.find(f"./{W}r")
        old_rpr = old_run.find(f"./{W}rPr") if old_run is not None else None
        for child in list(paragraph):
            if child is not ppr:
                paragraph.remove(child)
        run = etree.SubElement(paragraph, f"{W}r")
        if old_rpr is not None:
            import copy as _copy
            run.append(_copy.deepcopy(old_rpr))
        fc1 = etree.SubElement(run, f"{W}fldChar")
        fc1.set(f"{W}fldCharType", "begin")
        instr = etree.SubElement(run, f"{W}instrText")
        instr.text = "PAGE"
        fc2 = etree.SubElement(run, f"{W}fldChar")
        fc2.set(f"{W}fldCharType", "separate")
        t_show = etree.SubElement(run, f"{W}t")
        t_show.text = "1"
        fc3 = etree.SubElement(run, f"{W}fldChar")
        fc3.set(f"{W}fldCharType", "end")

    for footer_path in tree_dir.glob("word/footer*.xml"):
        if not footer_path.exists():
            continue
        try:
            ftr = etree.parse(str(footer_path))
        except Exception:
            continue
        changed = False
        has_page_field = any(
            re.search(r"\bPAGE\b", node.text or "", flags=re.IGNORECASE)
            for node in ftr.iter(f"{W}instrText")
        )
        for p in ftr.iter(f"{W}p"):
            text = "".join(t.text or "" for t in p.iter(f"{W}t")).strip()
            if not text.isdigit():
                continue
            # 只替换“整段就是数字”的页码，避免伤及页脚中的案号/日期。
            if page_mode == "required":
                set_page_field(p)
                has_page_field = True
            else:
                ppr = p.find(f"./{W}pPr")
                for child in list(p):
                    if child is not ppr:
                        p.remove(child)
            changed = True
        if page_mode == "required" and not has_page_field:
            paragraph = ftr.find(f"./{W}p")
            if paragraph is None:
                paragraph = etree.SubElement(ftr.getroot(), f"{W}p")
            set_page_field(paragraph)
            changed = True
        if changed:
            ftr.write(str(footer_path), xml_declaration=True, encoding="UTF-8", standalone=True)
            fixed += 1
    if page_mode == "required":
        settings_path = tree_dir / "word/settings.xml"
        if settings_path.exists():
            settings = etree.parse(str(settings_path))
            root = settings.getroot()
            update = root.find(f"./{W}updateFields")
            if update is None:
                update = etree.SubElement(root, f"{W}updateFields")
            update.set(f"{W}val", "true")
            settings.write(str(settings_path), xml_declaration=True, encoding="UTF-8", standalone=True)
        # 节合并后，最终保留下来的 sectPr 可能恰好是原模板中没有页脚引用的
        # body-level sectPr。此时 footer*.xml 虽含 PAGE 域，Word/LibreOffice 仍不会
        # 显示它。将一个已存在的默认页脚显式关联到每一节，避免第一页因“继承自
        # 不存在的前一节”而整篇无页码。
        rels_path = tree_dir / "word/_rels/document.xml.rels"
        canonical_footer_rid = None
        if rels_path.exists():
            rels = etree.parse(str(rels_path))
            footer_rels = [
                rel for rel in rels.getroot()
                if (rel.get("Type") or "").endswith("/footer")
            ]
            if footer_rels:
                footer_rels.sort(key=lambda rel: rel.get("Target") or "")
                canonical_footer_rid = footer_rels[0].get("Id")

        # 横向附件节的原页脚距离常为 0，PAGE 域会落到页外。
        # 所有要求页码的节统一为 0.5 英寸（720 twips），并确保页码只在
        # 第一节从 1 开始，后续节连续编号而不重置。
        document_path = tree_dir / "word/document.xml"
        if document_path.exists():
            document = etree.parse(str(document_path))
            sections = list(document.iter(f"{W}sectPr"))
            for index, sect in enumerate(sections):
                default_footer = next(
                    (
                        ref for ref in sect.findall(f"./{W}footerReference")
                        if ref.get(f"{W}type") == "default"
                    ),
                    None,
                )
                if default_footer is None and canonical_footer_rid:
                    default_footer = etree.Element(f"{W}footerReference")
                    default_footer.set(f"{W}type", "default")
                    default_footer.set(
                        "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id",
                        canonical_footer_rid,
                    )
                    sect.insert(0, default_footer)
                margin = sect.find(f"./{W}pgMar")
                if margin is not None:
                    margin.set(f"{W}footer", "720")
                numbering = sect.find(f"./{W}pgNumType")
                if index == 0:
                    if numbering is None:
                        numbering = etree.Element(f"{W}pgNumType")
                        columns = sect.find(f"./{W}cols")
                        if columns is not None:
                            sect.insert(sect.index(columns), numbering)
                        else:
                            for position, child in enumerate(sect):
                                if child.tag in {
                                    f"{W}formProt", f"{W}vAlign", f"{W}noEndnote",
                                    f"{W}titlePg", f"{W}textDirection", f"{W}bidi",
                                    f"{W}rtlGutter", f"{W}docGrid", f"{W}printerSettings",
                                    f"{W}sectPrChange",
                                }:
                                    sect.insert(position, numbering)
                                    break
                            else:
                                sect.append(numbering)
                    numbering.set(f"{W}start", "1")
                elif numbering is not None:
                    numbering.attrib.pop(f"{W}start", None)
            document.write(str(document_path), xml_declaration=True, encoding="UTF-8", standalone=True)
    return fixed


def save_text_parts(tree_dir: Path, parts: dict[str, etree._ElementTree]) -> None:
    for rel, tree in parts.items():
        f = tree_dir / rel
        f.write_bytes(etree.tostring(tree, xml_declaration=True, encoding="UTF-8", standalone=True))


def all_text_of_parts(parts: dict[str, etree._ElementTree]) -> str:
    out = []
    for tree in parts.values():
        out.append("".join(t.text or "" for t in tree.iter(Wt)))
    return "\n".join(out)


def run_batch(args) -> int:
    """批量模式：目录内每个 *-elements.json → 同名 docx（输出到 --output 目录或同目录）。"""
    files = sorted(args.batch.glob("*-elements.json"))
    if not files:
        print(f"[batch] 错误：{args.batch} 下无 *-elements.json", file=sys.stderr)
        return 2
    out_dir = args.output or args.batch  # 缺省输出回输入目录
    out_dir.mkdir(parents=True, exist_ok=True)
    ok = fail = 0
    for f in files:
        try:
            ct = json.loads(f.read_text(encoding="utf-8")).get("case_type", "")
            if not ct:
                print(f"  ✗ {f.name}: 缺 case_type 字段")
                fail += 1
                continue
            out = out_dir / (f.stem.replace("-elements", "") + "-要素式起诉状.docx")
            # 复用单件渲染（子进程避免规则状态串扰）。
            # 门禁相关旗标必须完整透传，批量与单件的校验口径保持一致。
            cmd = [sys.executable, "-B", str(Path(__file__).resolve()),
                   "--case-type", ct, "--elements", str(f), "--output", str(out),
                   "--layout-check", args.layout_check,
                   "--templates-dir", str(args.templates_dir)]
            if args.verify_residual:
                cmd += ["--verify-residual", args.verify_residual]
            if args.allow_unknown_fields:
                cmd += ["--allow-unknown-fields"]
            if args.checkbox_symbol_compatibility:
                cmd += ["--checkbox-symbol-compatibility"]
            if getattr(args, "patent_admin_annex_compatibility", False):
                cmd += ["--patent-admin-annex-compatibility"]
            import subprocess
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if r.returncode == 0:
                ok += 1
                print(f"  ✓ {f.name} → {out.name}")
            else:
                fail += 1
                print(f"  ✗ {f.name}: {r.stderr.strip()[:120]}")
        except Exception as e:
            fail += 1
            print(f"  ✗ {f.name}: {e}")
    print(f"[batch] 完成 {ok}，失败 {fail}")
    return 0 if fail == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--case-type", default=None,
                        choices=sorted(set(list(RULE_BUILDERS.keys()) + _generic_ns())),
                        help="精调案由 key（09-private-lending/05-divorce）或两位编号（06/15/21…通用级）；--batch 模式可省略")
    parser.add_argument("--elements", default=None, type=Path, help="elements.json 路径")
    parser.add_argument("--output", default=None, type=Path, help="输出 docx 路径（--batch 模式为输出目录）")
    parser.add_argument(
        "--templates-dir", type=Path,
        default=Path(__file__).resolve().parent.parent / "templates",
        help="OOXML 模板树根目录（默认 skill 根级 templates/）",
    )
    parser.add_argument(
        "--verify-residual", type=str, default="",
        help='替换后扫描残留旧串，逗号分隔。例: "旧姓名,旧电话"',
    )
    parser.add_argument(
        "--allow-unknown-fields", action="store_true",
        help="放行未知/错位的业务字段路径（默认 fail-closed，仅限排查时使用，"
             "产物不得标记为可交付；不绕过09已知字段、主体形状与模板完整性检查）",
    )
    parser.add_argument(
        "--checkbox-symbol-compatibility", action="store_true",
        help="可选兼容策略：仅对狭窄纯是/否已选项的两个方框指定本机验证的非彩色符号字体；"
             "不改缩进/网格，无可验证字体时拒绝出件。Word/WPS 原生需复验。",
    )
    parser.add_argument(
        "--patent-admin-annex-compatibility", action="store_true",
        help="显式兼容24/25行政确权附件：重复两行表头、自然分页并避免页码压线；默认关闭，原生Word/WPS需验收。",
    )
    parser.add_argument(
        "--batch", type=Path, default=None,
        help="批量模式：目录下每个 *-elements.json 渲染为同名 .docx（按文件内 case_type 字段路由案由）",
    )
    parser.add_argument(
        "--layout-check", choices=("rendered", "docx", "off"), default="rendered",
        help="版式门禁：rendered=默认，检查 DOCX 并用 LibreOffice 真实渲染 PDF；"
             "docx=只做 OOXML 几何检查；off=调试用，不得作为可交付结论",
    )
    args = parser.parse_args()

    if args.batch:
        return run_batch(args)

    if not args.elements or not args.elements.exists():
        print(f"[fill_template] 错误：elements 文件不存在 {args.elements}", file=sys.stderr)
        return 2
    if not args.case_type or not args.output:
        print("[fill_template] 错误：单件模式需 --case-type 与 --output", file=sys.stderr)
        return 2
    elements_raw = json.loads(args.elements.read_text(encoding="utf-8"))
    # 兼容两种结构：直接要素 dict / {case_type, elements:{...}} 嵌套
    if isinstance(elements_raw, dict) and "elements" in elements_raw and isinstance(elements_raw["elements"], dict):
        elements = elements_raw["elements"]
    else:
        elements = elements_raw

    # 未知/错位业务字段 fail-closed：路径不在 Schema（或合法名字放错层级）时，
    # 有输入却无对应规则的字段会被静默丢弃，宁可拒绝渲染也不产出缺内容的文书。
    if not args.allow_unknown_fields:
        unknown_fields = find_unknown_fields(elements, args.case_type)
        if unknown_fields:
            print(
                f"[fill_template] 阻断：{len(unknown_fields)} 个未知或错位的业务字段路径，未发布输出"
                f"（路径 Schema 见 fill_template.KNOWN_PATH_PATTERNS；"
                f"调试时可用 --allow-unknown-fields 忽略真正未知字段，但不绕过09已知字段契约）",
                file=sys.stderr,
            )
            for path in unknown_fields:
                print(f"  - {path}", file=sys.stderr)
            return 6

    tree_src, rules_builder = resolve_case(args.case_type, args.templates_dir)
    if not tree_src.is_dir():
        print(f"[fill_template] 错误：模板树不存在 {tree_src}", file=sys.stderr)
        return 2

    # 复制模板树到临时目录（绝不污染源码树）。只有全部门禁通过后才发布到 --output。
    tmp_root = Path(tempfile.mkdtemp(prefix="ecg-render-"))
    tree_work = tmp_root / "tree"
    try:
        shutil.copytree(tree_src, tree_work)

        # 加载 → 应用规则 → 写回 → 临时打包
        parts = load_text_parts(tree_work)
        doc = DocParts(parts)
        rules = (build_rules_02_private_lending(tree_work, elements,
                    allow_unknown_fields=args.allow_unknown_fields)
                 if args.case_type == "09-private-lending" else rules_builder(elements))
        result = apply_rules(doc, rules, elements)
        errors = [name for status, name in result["details"] if status == "error"]
        if errors:
            print(f"[fill_template] 阻断：{len(errors)} 条规则执行失败，未发布输出", file=sys.stderr)
            return 3
        if result["unresolved_inputs"]:
            print(
                f"[fill_template] 阻断：{len(result['unresolved_inputs'])} 个有值字段的规则全部跳过，未发布输出",
                file=sys.stderr,
            )
            for path in result["unresolved_inputs"]:
                print(f"  - {path}", file=sys.stderr)
            return 3

        from layout_gate import check as check_layout, load_policy
        policy_path = Path(__file__).resolve().parent.parent / "config/layout-policy.json"
        try:
            layout_policy = load_policy(
                policy_path, tree_src.name,
                patent_admin_annex_compatibility=args.patent_admin_annex_compatibility,
            )
        except (OSError, ValueError) as exc:
            print(f"[fill_template] 阻断：{exc}，未发布输出", file=sys.stderr)
            return 6
        layout_stats = merge_sections_and_normalize(parts, layout_policy)
        print(
            "[fill_template] 版式归一："
            f"删节={layout_stats['sections_removed']} "
            f"保护行={layout_stats['rows_protected']} "
            f"居中表={layout_stats['tables_centered']} "
            f"方向修复={layout_stats['orientation_fixed']} "
            f"附件分页={layout_stats['page_breaks_added']} "
            f"尾空段清理={layout_stats['trailing_empty_paragraphs_removed']}"
        )
        save_text_parts(tree_work, parts)
        font_stats = apply_font_compatibility(tree_work, layout_policy)
        if not font_stats["ok"]:
            print(
                "[fill_template] 阻断：字体兼容策略的候选字体全部无法解析出中文覆盖"
                f"（{', '.join(font_stats['unresolved'])}），渲染必然丢字，未发布输出",
                file=sys.stderr,
            )
            return 6
        if font_stats["unverified"]:
            print(
                "[fill_template] 警告：本机无 fc-match，字体兼容候选未经验证，"
                f"按策略首位写入：{', '.join(font_stats['unverified'])}",
                file=sys.stderr,
            )
        if font_stats["attribute_count"] or font_stats["altname_count"]:
            replaced = "、".join(
                f"{name}→{alias}" for name, alias in sorted(font_stats["fonts"].items())
            )
            print(
                f"[fill_template] 字体兼容：CJK 引用替代 {font_stats['attribute_count']} 处，"
                f"fontTable altName {font_stats['altname_count']} 项（{replaced}）"
            )
        if args.checkbox_symbol_compatibility:
            checkbox_stats = apply_checkbox_symbol_compatibility(tree_work, layout_policy)
            if not checkbox_stats["ok"]:
                print(f"[fill_template] 阻断：{checkbox_stats['reason']}，未发布输出", file=sys.stderr)
                return 6
            if checkbox_stats["targets"]:
                print(f"[fill_template] 可选窄选项符号兼容：{checkbox_stats['targets']} 段、"
                      f"{checkbox_stats['symbols']} 个方框，字体 {checkbox_stats['font']}；"
                      "原缩进与表格不变，Word/WPS 原生待验")
        cleanup_stats = apply_publication_mark_cleanup(tree_work, layout_policy)
        if any(cleanup_stats[key] for key in (
            "textboxes_removed", "images_removed",
            "relationships_removed", "media_removed",
        )):
            print(
                "[fill_template] 出版物页码清理："
                f"文本框 {cleanup_stats['textboxes_removed']} 个、"
                f"图片 {cleanup_stats['images_removed']} 张、"
                f"关系 {cleanup_stats['relationships_removed']} 条、"
                f"无引用 media {cleanup_stats['media_removed']} 个"
            )
        for mismatch in cleanup_stats["hash_mismatches"]:
            print(f"[fill_template] 警告：出版物页码图片 {mismatch}，版式门禁将按残留处理", file=sys.stderr)
        header_stats = apply_semantic_table_headers(tree_work, layout_policy)
        if header_stats["errors"]:
            print(
                "[fill_template] 阻断：表级表头合同定位失败，未发布输出",
                file=sys.stderr,
            )
            for message in header_stats["errors"]:
                print(f"  - {message}", file=sys.stderr)
            return 6
        if header_stats["rows_marked"]:
            print(
                "[fill_template] 表级表头合同："
                f"{header_stats['contracts_applied']} 张表共 {header_stats['rows_marked']} 行"
                "设置跨页重复表头"
            )
        footer_fixed = fix_footers_and_pagination(
            tree_work, page_mode=layout_policy.get("page_numbers", "required")
        )
        if footer_fixed:
            print(f"[fill_template] 页脚 PAGE 域：修复并居中 {footer_fixed} 个 footer")

        print(f"[fill_template] case_type = {args.case_type}")
        print(f"[fill_template] template  = {tree_src}")
        print(f"[fill_template] rules applied={result['applied']}  skipped={result['skipped']}")
        if result["skipped"]:
            for status, name in result["details"]:
                if status == "skipped":
                    print(f"  [skipped] {name}")

        # 旧案信息残留是硬失败，不再只打警告。
        if args.verify_residual:
            residual = [s.strip() for s in args.verify_residual.split(",") if s.strip()]
            blob = all_text_of_parts(parts)
            still = [value for value in residual if value in blob]
            if still:
                print("[fill_template] 阻断：以下旧串仍存在，未发布输出：", file=sys.stderr)
                for value in still:
                    print(f"  - {value!r}", file=sys.stderr)
                return 4
            print("[fill_template] 残留校验：未发现残留旧串 ✓")

        candidate = tmp_root / "candidate.docx"
        pack_tree(tree_work, candidate)

        # 完整性校验：候选 docx 可解包、XML 可解析。
        try:
            import zipfile as _zip
            with _zip.ZipFile(candidate) as archive:
                square = checked = 0
                for name in archive.namelist():
                    if name.startswith("word/") and name.endswith(".xml") and not name.endswith(".rels"):
                        xml = etree.fromstring(archive.read(name))
                        text = "".join(node.text or "" for node in xml.iter(Wt))
                        square += text.count("□")
                        checked += text.count("☑")
            print(f"[fill_template] 完整性：□={square} ☑={checked}")
        except Exception as exc:
            print(f"[fill_template] 阻断：候选 docx 二次校验失败：{exc}", file=sys.stderr)
            return 3

        if args.layout_check != "off":
            report = check_layout(candidate, layout_policy, rendered=args.layout_check == "rendered")
            if not report["ok"]:
                print(
                    f"[fill_template] 阻断：版式门禁失败（{report['mode']}），未发布输出",
                    file=sys.stderr,
                )
                for item in report["issues"][:30]:
                    print(f"  - {item['code']}: {item['message']}", file=sys.stderr)
                if len(report["issues"]) > 30:
                    print(f"  - 其余 {len(report['issues']) - 30} 项已省略", file=sys.stderr)
                return 5
            print(f"[fill_template] 版式门禁：{report['status']} ✓")
        else:
            print("[fill_template] 警告：已关闭版式门禁，不得将本次产物标记为可交付", file=sys.stderr)

        # 原子发布：先写输出同目录临时文件，再一次性替换正式产物。
        # 中途失败只清理临时文件，绝不留下半成品、不覆盖已有输出。
        args.output.parent.mkdir(parents=True, exist_ok=True)
        fd, staged_name = tempfile.mkstemp(
            prefix=f".{args.output.name}.", suffix=".publish", dir=args.output.parent
        )
        os.close(fd)
        staged = Path(staged_name)
        try:
            shutil.copy2(candidate, staged)
            os.replace(staged, args.output)
        except BaseException:
            try:
                staged.unlink()
            except FileNotFoundError:
                pass
            raise
        print(f"[fill_template] output    = {args.output}")
        return 0
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
