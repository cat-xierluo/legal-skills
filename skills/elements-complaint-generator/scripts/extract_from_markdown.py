#!/usr/bin/env python3
"""常规起诉状（Markdown）→ 要素 elements.json 抽取器（C 入口）。

读取律师已写好的"散文版"起诉状（Markdown 格式），按当前案由的 Schema 抽出
结构化要素，写到 elements.json，供 fill_template.py 后续渲染。

设计原则
--------
- **正则优先**：常见当事人字段（姓名、性别、电话、证件号）有强模板特征，用 regex 抽取
- **段落分类**：用小标题（## 一、二、三、）把 md 内容切成"诉讼请求 / 事实与理由 / 调解意愿"等段
- **人机协作**：抽取结果写到 elements.json 后，必须人工复核（CLI 提示）→ 再渲染
- **不臆造**：抽取不到字段保留空值，由人补齐；不强行编造

适用场景
--------
- 当前：09 民间借贷、05 离婚（编号按 67 类完整版上中下顺序）
- 输入：起诉状.md（律师手写或 AI 生成的常规版）
- 输出：elements.json（按 case-types/{案由}.md §一的 Schema）

依赖
----
- Python 3.11+
- 无第三方依赖（纯 stdlib）

示例
----
python scripts/extract_from_markdown.py \\
    --case-type 09-private-lending \\
    --input tests/fixtures/09-private-lending-complaint.md \\
    --output tests/output/09-private-lending-elements.json

然后人工编辑 elements.json 复核后：
python scripts/fill_template.py \\
    --case-type 09-private-lending \\
    --elements tests/output/09-private-lending-elements.json \\
    --output tests/output/09-private-lending-filled.docx
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path


# ---------------------------------------------------------------------------
# 通用 Markdown 段落切分
# ---------------------------------------------------------------------------

def split_into_sections(md_text: str) -> dict[str, str]:
    """把 md 切成 {"title": ..., "原告": ..., "被告": ..., "诉讼请求": ..., "事实与理由": ..., "调解意愿": ..., "other": ...}

    策略：先用 "## " 二级标题切大段（"## 诉讼请求" / "## 事实与理由" 等），
    再在每段内按当事人特征归类。
    """
    md_text = md_text.strip()
    # 按 "## " 二级标题切
    # 找到所有二级标题位置
    h2_pattern = re.compile(r"^##\s+(.+)$", re.MULTILINE)
    parts: list[tuple[str, str]] = []  # [(title, body), ...]
    last_end = 0
    last_title = ""
    for m in h2_pattern.finditer(md_text):
        if last_end > 0:
            body = md_text[last_end: m.start()].strip()
            parts.append((last_title, body))
        last_title = m.group(1).strip()
        last_end = m.end()
    if last_end > 0:
        body = md_text[last_end:].strip()
        parts.append((last_title, body))
    # 标题前部分作 header（包含 "原告/被告/委托诉讼代理人" 等当事人段）
    first_h2_pos = h2_pattern.search(md_text)
    header = md_text[: first_h2_pos.start()].strip() if first_h2_pos else md_text

    sections: dict[str, list[str]] = {
        "title": [], "原告": [], "被告": [], "第三人": [],
        "委托诉讼代理人": [], "诉讼请求": [], "事实与理由": [],
        "调解意愿": [], "具状": [], "other": [],
    }
    if header:
        # 头部分可能含 # 标题 + 原告/被告/委托代理人
        for line in header.split("\n"):
            line = line.strip()
            if not line:
                continue
            if line.startswith("# "):
                if not sections["title"]:
                    sections["title"].append(line)
            elif "委托诉讼代理人" in line:
                sections["委托诉讼代理人"].append(line)
            elif re.search(r"^\s*原告[：:]", line):
                sections["原告"].append(line)
            elif re.search(r"^\s*被告[：:]", line):
                sections["被告"].append(line)
            elif "第三人" in line and "被告" not in line:
                sections["第三人"].append(line)

    # 每个 ## 段按标题分类
    for title, body in parts:
        if not body:
            continue
        body = body.strip()
        if "诉讼请求" in title or "诉请" in title or "请求事项" in title:
            sections["诉讼请求"].append(body)
        elif "事实" in title or "理由" in title or "经审理" in title:
            sections["事实与理由"].append(body)
        elif "调解" in title or "纠纷解决" in title:
            sections["调解意愿"].append(body)
        elif "具状" in title or "此致" in title or "落款" in title:
            sections["具状"].append(body)
        else:
            sections["other"].append(f"## {title}\n{body}")
    # 具状/日期通常在最后一段
    if not sections["具状"] and parts:
        last_body = parts[-1][1]
        if "具状人" in last_body or "此致" in last_body:
            sections["具状"].append(last_body)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


# ---------------------------------------------------------------------------
# 当事人字段抽取（自然人）—— 面向"原告：张三，男，1985年3月12日出生，汉族，..."
# 这种连贯描述式，每个字段用严格锚定 + 短截取
# ---------------------------------------------------------------------------

# 顺序敏感：先抽短字段（姓名/性别/民族），再抽含"出生"长字段，避免 pattern 互相吞噬
PARTY_FIELD_PATTERNS = [
    # 姓名（开头总是"原告/被告：张三，"或"姓名：张三"）
    ("姓名", r"(?:姓名|原告|被告|第三人)[：:]\s*([^\s，,。；;、]{2,4})"),
    # 性别（必须紧跟逗号短字段）
    ("性别", r"，([男女])[，,]"),
    # 出生日期（含"出生"字样，避免吞其他字段）
    ("出生日期", r"(\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日)\s*出生"),
    ("出生日期", r"出生(?:日期)?[：:]?\s*(\d{4}[\-\.年]\d{1,2}[\-\.月]\d{1,2}日?)(?!\d)(?=\s*(?:[，,。；;\n]|$))"),
    # 民族（紧跟"，X族，"或"民族：族"）
    ("民族", r"，(\S{1,3}族)[，,]"),
    ("民族", r"民族[：:]\s*(\S{1,3}族)"),
    # 工作单位 / 职务 / 电话（电话后可能有冒号也可能没）
    ("工作单位", r"(?:工作单位|单位)[：:\s]+([^，,。]+?)(?=[，,。；;]|住所|经常居住地|身份证|电话|职务)"),
    ("职务", r"职务[：:\s]+([^，,。]+?)(?=[，,。；;]|住所|经常居住地|身份证|电话)"),
    ("联系电话", r"(?:联系电话|手机|电话)\s*[：:]?\s*([\d\-]{11,})"),
    # 住所
    ("住所地", r"(?:住所地|住址|户籍地|户籍所在地)\s*[：:]?\s*([^，,。]+?)(?=[，,。；;]|经常居住地|身份证)"),
    ("经常居住地", r"经常居住地\s*[：:]?\s*([^，,。]+?)(?=[，,。；;]|身份证|电话)"),
    # 证件
    ("证件类型", r"证件类型\s*[：:]?\s*(身份证|护照|港澳通行证|台胞证|军官证)"),
    ("证件号码", r"(?:身份证|证件)号码\s*[：:]?\s*([\dxX]+)"),
    ("证件号码", r"身份证\s*号?\s*[：:]?\s*([\dXx]{15,18})"),
    ("统一社会信用代码", r"统一社会信用代码\s*[：:]?\s*([\dA-Z]{18})"),
    ("法定代表人", r"法定代表人\s*[：:\/]?\s*([^\s，,。]+)"),
]


def extract_party(text: str, party_type: str) -> dict:
    """从当事人段落里抽要素。party_type: 原告/被告/第三人/委托诉讼代理人"""
    elements: dict = {"主体类型": "自然人"}
    for field, pattern in PARTY_FIELD_PATTERNS:
        if field in elements and elements[field]:
            continue
        m = re.search(pattern, text)
        if m:
            value = m.group(1).strip().rstrip("，,。；;")
            if field == "姓名" and value in ("原告", "被告", "第三人", "姓名"):
                continue
            if field == "民族" and "出生" in value:
                continue
            # 出生日期归一化为 ISO（YYYY-MM-DD），便于 fill_template.py 的 fmt_date 再格式化
            if field == "出生日期":
                value = _normalize_date(value)
                if not value:
                    continue
            elements[field] = value
    if elements.get("统一社会信用代码") or elements.get("法定代表人"):
        elements["主体类型"] = "法人或非法人组织"
    return elements


def _normalize_date(s: str) -> str:
    """仅将完整且真实存在的日历日期归一为 ISO；缺失或无效时留空待核。"""
    if not s:
        return ""
    text = s.strip()
    m = re.fullmatch(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日?", text)
    if m:
        year, month, day = m.groups()
    else:
        m = re.fullmatch(r"(\d{4})([-./])(\d{1,2})\2(\d{1,2})", text)
        if not m:
            return ""
        year, _, month, day = m.groups()
    try:
        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return ""


# Use explicit source values only; regex fallback must not invent a rate period,
# legal status, missing amount, or mediation choice.
_MONEY = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?"


def _extract_money(text: str, label: str) -> str | None:
    pattern = rf"(?:{label})\s*(?:[：:]|为)?\s*(?:人民币\s*)?({_MONEY})\s*元"
    values = set()
    for clause in _statement_clauses(text):
        matches = list(re.finditer(pattern, clause))
        if matches and re.search(r"不主张|未主张|不要求|放弃|待核|待确认|待查|未确认|不确定|疑似", clause):
            return None
        values.update(m.group(1).replace(",", "") for m in matches)
    return next(iter(values)) if len(values) == 1 else None


def _extract_explicit_rate(text: str) -> tuple[str, str] | None:
    values = set()
    for clause in _statement_clauses(text):
        for match in re.finditer(r"([年季月])?利率\s*[：:]?\s*(\d+(?:\.\d+)?)\s*[%％](?:\s*/\s*([年季月]))?", clause):
            prefix, number, suffix = match.groups()
            if ((prefix and suffix and prefix != suffix) or not (prefix or suffix) or
                    re.search(r"未约定|不主张|未主张|不要求|不认可|待核|待确认|待查|未确认|不确定|疑似", clause)):
                return None
            values.add((number, prefix or suffix))
    return next(iter(values)) if len(values) == 1 else None


def _explicit_boolean(text: str, label: str, positive=(), negative=()) -> bool | None:
    """仅接受明确的字段答复或完整陈述；不从词语出现推断事实。"""
    values = set()
    for clause in re.split(r"[。；;，,\n]", text):
        clause = clause.strip()
        match = re.fullmatch(rf"{re.escape(label)}\s*[：:]\s*(是|否)", clause)
        if match:
            values.add(match.group(1) == "是")
        elif clause in positive:
            values.add(True)
        elif clause in negative:
            values.add(False)
    return next(iter(values)) if len(values) == 1 else None


def _extract_cost_claim(text: str) -> bool | None:
    return _explicit_boolean(text, "是否主张诉讼费用",
                             ("诉讼费由被告承担", "诉讼费用由被告承担", "由被告承担诉讼费", "主张诉讼费"),
                             ("不主张诉讼费", "不主张诉讼费用", "放弃诉讼费"))


# ---------------------------------------------------------------------------
# 02 民间借贷专属抽取
# ---------------------------------------------------------------------------

def extract_02_private_lending(sections: dict[str, str]) -> dict:
    elements: dict = {"当事人": {}, "诉讼请求": {}, "约定管辖和诉前保全": {}, "事实与理由": {}, "对纠纷解决方式的意愿": {}}

    # 原告
    if sections.get("原告"):
        elements["当事人"]["原告"] = extract_party(sections["原告"], "原告")
    else:
        elements["当事人"]["原告"] = {}

    # 被告
    if sections.get("被告"):
        elements["当事人"]["被告"] = extract_party(sections["被告"], "被告")
    else:
        elements["当事人"]["被告"] = {}

    # 委托诉讼代理人（可选）
    if sections.get("委托诉讼代理人"):
        agent_text = sections["委托诉讼代理人"]
        agent = extract_party(agent_text, "委托诉讼代理人")
        # 委托代理人姓名：用"姓名/王律师，"模式；或单独"代理人：王律师"
        m = re.search(r"(?:委托诉讼代理人|代理人)[：:]?\s*([^\s，,。；;、]+?)(?:[，,]|某|的|，)", agent_text)
        if m:
            agent["姓名"] = m.group(1).strip()
        # 委托单位
        m = re.search(r"(?:某)?([^，,。]+?律师事务所|律师事务所)", agent_text)
        if m:
            agent.setdefault("单位", m.group(1).strip())
        elements["当事人"]["委托诉讼代理人"] = [agent]
    else:
        elements["当事人"]["委托诉讼代理人"] = []

    # 诉讼请求
    sr_text = sections.get("诉讼请求", "")
    elements["诉讼请求"] = extract_02_litigation_request(sr_text)

    # 事实与理由
    fr_text = sections.get("事实与理由", "")
    elements["事实与理由"] = extract_02_facts_reasons(fr_text)

    # 未陈述的调解意愿留空，不替当事人默认选择。
    elements["对纠纷解决方式的意愿"] = extract_02_mediation(sections.get("调解意愿", ""))

    # 具状人/日期
    ji_text = sections.get("具状", "")
    if ji_text:
        m = re.search(r"具状人[：:]?\s*([^\n]+)", ji_text)
        if m:
            elements["具状人_签字_盖章"] = m.group(1).strip()
        m = re.search(r"(\d{4}[\-\.年]\d{1,2}[\-\.月]\d{1,2}日?)(?!\d)(?=\s*(?:[，,。；;\n]|$))", ji_text)
        if m and (day := _normalize_date(m.group(1))):
            elements["具状日期"] = day

    return elements


def extract_02_litigation_request(text: str) -> dict:
    """从诉讼请求段抽要素。"""
    res: dict = {}
    # 确切金额和计息周期必须来自原文，缺失/约数/负值不自动变成正金额。
    if (amount := _extract_money(text, r"(?:借款)?本金")) is not None:
        res["本金"] = {"尚欠金额": amount}
    if (amount := _extract_money(text, r"(?:借款)?利息")) is not None:
        res["利息"] = {"尚欠利息": amount}
    if (rate := _extract_explicit_rate(text)) is not None:
        number, unit = rate
        res.setdefault("利息", {})["计算方式"] = f"按{number}%/{unit}计算"
    if (amount := _extract_money(text, r"律师费")) is not None:
        res["是否主张实现债权的费用"] = {"勾选": True, "明细": f"律师费 {amount} 元"}
    if (status := _extract_cost_claim(text)) is not None:
        res["是否主张诉讼费用"] = status
    return res


def extract_02_facts_reasons(text: str) -> dict:
    """从事实与理由段抽要素。"""
    res: dict = {}
    # 签订主体
    m = re.search(r"出借人[：:]?\s*([^\n，,。]+)", text)
    if m:
        res.setdefault("签订主体", {})["出借人"] = m.group(1).strip()
    m = re.search(r"借款人[：:]?\s*([^\n，,。]+?)(?:[，,。]|借款金额|约定)", text)
    if m:
        res.setdefault("签订主体", {})["借款人"] = m.group(1).strip()
    if (amount := _extract_money(text, r"借款(?:金额)?")) is not None:
        res.setdefault("借款金额", {})["约定"] = amount
    # 日期区间不是“已到期”的事实来源；无效/倒置的区间留空。
    m = re.search(r"借款期限[：:]?\s*(\d{4}[\-\.年]\d{1,2}[\-\.月]\d{1,2}日?)\s*起?(?:至|到)\s*(\d{4}[\-\.年]\d{1,2}[\-\.月]\d{1,2}日?)(?!\d)\s*止?(?=\s*(?:[，,。；;\n]|$))", text)
    if m:
        start, stop = _normalize_date(m.group(1)), _normalize_date(m.group(2))
        if start and stop and start <= stop:
            res["借款期限"] = {"约定期限起": start, "约定期限止": stop}
    if (status := _explicit_boolean(text, "是否到期", ("借款已到期",), ("借款未到期", "借款尚未到期"))) is not None:
        res.setdefault("借款期限", {})["是否到期"] = status
    if (rate := _extract_explicit_rate(text)) is not None:
        number, unit = rate
        res["借款利率"] = {"数值": number, "单位": unit}
    if (amount := _extract_money(text, r"(?:已还本金|已归还本金)")) is not None:
        res.setdefault("还款情况", {})["已还本金"] = amount
    if (status := _explicit_boolean(text, "是否存在逾期还款",
                                    ("存在逾期还款", "已逾期还款"),
                                    ("不存在逾期还款", "无逾期还款", "未发生逾期还款"))) is not None:
        res.setdefault("是否存在逾期还款", {})["勾选"] = status
    return res


def extract_02_mediation(text: str) -> dict:
    res = {}
    understanding = set()
    decisions = set()
    for clause in re.split(r"[。；;，,\n]", text):
        clause = clause.strip()
        if clause in ("了解调解", "不了解调解"):
            understanding.add("不了解" if clause.startswith("不") else "了解")
        elif match := re.fullmatch(r"是否了解调解[：:]\s*(了解|不了解)", clause):
            understanding.add(match.group(1))
        if clause in ("同意调解", "愿意调解", "愿意先行调解"):
            decisions.add("是")
        elif clause in ("不同意调解", "不愿调解", "不愿意调解", "不考虑先行调解"):
            decisions.add("否")
        elif clause in ("暂不确定", "暂不考虑"):
            decisions.add("暂不确定")
        elif match := re.fullmatch(r"是否考虑先行调解[：:]\s*(是|否|暂不确定)", clause):
            decisions.add(match.group(1))
    if len(understanding) == 1:
        res["是否了解调解"] = next(iter(understanding))
    if len(decisions) == 1:
        res["是否考虑先行调解"] = next(iter(decisions))
    return res


# ---------------------------------------------------------------------------
# 05 离婚专属抽取（兜底；主路径为 Agent 按 05-divorce.md Schema 抽取）
# ---------------------------------------------------------------------------

_UNCERTAIN_CLAUSE = re.compile(r"待核|待确认|待查|未确认|尚未确认|待核实|不确定|疑似")


def _statement_clauses(text: str) -> list[str]:
    """拆分明确陈述，保留数字分组逗号及紧邻的待核限定。"""
    clauses = []
    for raw in re.split(r"[。；;，\n]|(?<!\d),|,(?!\d)", text):
        clause = re.sub(r"^\s*(?:(?:[0-9]+|[一二三四五六七八九十]+)[.、)）]\s*|[-*+]\s+)", "", raw).strip()
        if not clause:
            continue
        if clauses and re.fullmatch(r"[（(]?\s*(?:该数额|该金额|上述金额|该本金|上述本金|该利率|上述利率|金额|数额|本金|利率|该归属|此归属|该抚养安排|该探望安排|该项|此项)?\s*(?:待核|待确认|待查|未确认|尚未确认|待核实|不确定|疑似)\s*[）)]?", clause):
            clauses[-1] += f"（{clause}）"
        else:
            clauses.append(clause)
    return clauses


def _review_warning(field: str) -> None:
    print(f"⚠️ {field} 存在否定、不明确或冲突记载，未填写肯定要素，须回源稿待核。", file=sys.stderr)


def extract_05_divorce(sections: dict[str, str]) -> dict:
    elements: dict = {"当事人": {}, "诉讼请求": {}, "诉前保全": {}, "事实与理由": {}, "对纠纷解决方式的意愿": {}}
    elements["当事人"]["原告"] = extract_party(sections.get("原告", ""), "原告")
    elements["当事人"]["被告"] = extract_party(sections.get("被告", ""), "被告")
    if sections.get("委托诉讼代理人"):
        agent = extract_party(sections["委托诉讼代理人"], "委托诉讼代理人")
        m = re.search(r"委托诉讼代理人[：:]\s*([^\s，,。；;、]+?)，", sections["委托诉讼代理人"])
        if m:
            agent["姓名"] = m.group(1)
        elements["当事人"]["委托诉讼代理人"] = [agent]
    else:
        elements["当事人"]["委托诉讼代理人"] = []

    sr = sections.get("诉讼请求", "")
    fr = sections.get("事实与理由", "")

    # 财产、债务及子女事项的缺失不是“无”的事实，保留明确陈述。
    combined = sr + "\n" + fr
    clauses = _statement_clauses(combined)

    def attribution(field, kw_pattern):
        owners = set()
        unresolved = False
        for clause in clauses:
            if not re.search(kw_pattern, clause):
                continue
            m = re.fullmatch(rf"(?:{kw_pattern})\s*归\s*(原告|被告)\s*(?:所有)?", clause)
            if m:
                owners.add(m.group(1))
            elif "归" in clause or _UNCERTAIN_CLAUSE.search(clause):
                # The schema has one owner per category; it cannot represent
                # a negative, disputed owner or conflicting entries as a fact.
                unresolved = True
        if unresolved or len(owners) > 1:
            _review_warning(f"夫妻共同财产.{field}.归属")
            return ""
        return next(iter(owners)) if owners else ""

    property_fields = {}
    for key, kw in (("房屋", r"房屋|房产"), ("汽车", r"汽车|车辆"), ("存款", r"存款")):
        if owner := attribution(key, kw):
            property_fields[key] = {"归属": owner}
    property_statuses = set()
    for clause in clauses:
        status = _explicit_boolean(clause, "是否有夫妻共同财产",
                                   ("请求分割夫妻共同财产", "有夫妻共同财产"),
                                   ("无共同财产", "无夫妻共同财产"))
        if status is not None:
            property_statuses.add(status)
    property_scope_uncertain = any("共同财产" in clause and _UNCERTAIN_CLAUSE.search(clause) for clause in clauses)
    if property_scope_uncertain or len(property_statuses) > 1 or (False in property_statuses and property_fields):
        _review_warning("夫妻共同财产")
    elif property_statuses == {False}:
        elements["诉讼请求"]["夫妻共同财产"] = {"勾选": "无财产"}
    elif property_statuses == {True} or property_fields:
        elements["诉讼请求"]["夫妻共同财产"] = {"勾选": "有财产", **property_fields}
    if (debt_status := _explicit_boolean(combined, "是否有夫妻共同债务",
                                         ("有夫妻共同债务",), ("无共同债务", "无夫妻共同债务"))) is not None:
        elements["诉讼请求"]["夫妻共同债务"] = {"勾选": "有债务" if debt_status else "无债务"}

    # 仅完整、明确且无冲突的陈述可写入；否定、待核或指代不清留空。
    custody = set()
    custody_unresolved = False
    custody_none = False
    for clause in clauses:
        if _explicit_boolean(clause, "是否有子女直接抚养问题", (), ("无子女直接抚养问题",)) is False:
            custody_none = True
            continue
        if "抚养" not in clause or "抚养费" in clause:
            continue
        m = re.fullmatch(r"(?:请求|由)?\s*婚生[子女儿]+\s*([^\s，,。由]{2,4})\s*由\s*(原告|被告)\s*(?:直接)?抚养", clause)
        if m and not _UNCERTAIN_CLAUSE.search(clause) and not re.search(r"不由|未由|非由|并非|不是|不应|不直接|不予|不得", clause):
            custody.add(m.groups())
        else:
            custody_unresolved = True
    if custody_unresolved or len(custody) > 1 or (custody and custody_none):
        _review_warning("子女直接抚养")
    elif custody:
        name, owner = next(iter(custody))
        elements["诉讼请求"]["子女直接抚养"] = {
            "勾选": "有此问题", "子女1": {"姓名": name, "归属": owner},
        }
    elif custody_none:
        elements["诉讼请求"]["子女直接抚养"] = {"勾选": "无此问题"}

    # 不把未写支付周期或一次性金额改成每月金额；只允许完整的明确陈述。
    payments = set()
    unresolved_payment = False
    payment_statuses = set()
    for clause in clauses:
        status = _explicit_boolean(clause, "是否有子女抚养费问题", (), ("无子女抚养费问题",))
        if status is not None:
            payment_statuses.add(status)
            continue
        m = re.fullmatch(rf"(原告|被告)\s*(?:应|须|需)?\s*(每月|按月|一次性)?\s*支付抚养费\s*(?:为|[：:])?\s*({_MONEY})\s*元", clause)
        if m:
            payer, period, amount = m.groups()
            payments.add((payer, period, amount.replace(",", "")))
        elif "支付抚养费" in clause or ("抚养费" in clause and _UNCERTAIN_CLAUSE.search(clause)):
            unresolved_payment = True
    if unresolved_payment or len(payments) > 1 or len(payment_statuses) > 1 or (payments and False in payment_statuses):
        _review_warning("子女抚养费")
    elif payments:
        payer, period, amount = next(iter(payments))
        description = f"{period + ' ' if period else ''}{amount} 元"
        elements["诉讼请求"]["子女抚养费"] = {
            "勾选": "有此问题", "承担主体": payer, "金额及明细": description,
        }
    elif payment_statuses == {False}:
        elements["诉讼请求"]["子女抚养费"] = {"勾选": "无此问题"}

    visits = set()
    visit_unresolved = False
    visit_none = False
    for clause in clauses:
        if _explicit_boolean(clause, "是否有探望权问题", (), ("无探望权问题",)) is False:
            visit_none = True
            continue
        if "探望" not in clause:
            continue
        m = re.fullmatch(r"(?:请求)?\s*(原告|被告)\s*(?:每月|按月)\s*探望(?:子女|孩子)?", clause)
        if m and not _UNCERTAIN_CLAUSE.search(clause):
            visits.add(m.group(1))
        else:
            visit_unresolved = True
    if visit_unresolved or len(visits) > 1 or (visits and visit_none):
        _review_warning("探望权")
    elif visits:
        elements["诉讼请求"]["探望权"] = {"勾选": "有此问题", "行使主体": next(iter(visits))}
    elif visit_none:
        elements["诉讼请求"]["探望权"] = {"勾选": "无此问题"}
    if (cost_status := _extract_cost_claim(sr)) is not None:
        elements["诉讼请求"]["是否主张诉讼费用"] = cost_status

    # 结婚时间（"于 2012年5月20日 登记结婚"）
    m = re.search(r"(\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日|\d{4}[\-\.]\d{1,2}[\-\.]\d{1,2})\s*(?:登记)?结婚", fr)
    elements["事实与理由"]["结婚时间"] = _normalize_date(m.group(1)) if m else ""
    m = re.search(r"婚生[子女儿]+([^\s，,。\n]{1,20})", fr)
    if m:
        elements["事实与理由"]["生育子女情况"] = "婚生" + m.group(1)

    elements["对纠纷解决方式的意愿"] = extract_02_mediation(sections.get("调解意愿", ""))
    return elements


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

CASE_TYPE_TO_EXTRACTOR = {
    "09-private-lending": extract_02_private_lending,
    "05-divorce": extract_05_divorce,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--case-type", required=True, choices=list(CASE_TYPE_TO_EXTRACTOR.keys()))
    parser.add_argument("--input", required=True, type=Path, help="起诉状 .md 路径")
    parser.add_argument("--output", required=True, type=Path, help="elements.json 输出路径")
    args = parser.parse_args()

    if not args.input.exists():
        print(f"[extract_from_markdown] 错误：输入不存在 {args.input}", file=sys.stderr)
        return 2

    md_text = args.input.read_text(encoding="utf-8")
    sections = split_into_sections(md_text)
    extractor = CASE_TYPE_TO_EXTRACTOR[args.case_type]
    elements = extractor(sections)

    # 包装成 sample fixture 同样的格式（带 case_type / case_name / elements）
    output_doc = {
        "case_type": args.case_type,
        "case_name": args.input.stem,
        "extracted_at": datetime.now().isoformat(),
        "source_md": str(args.input),
        "elements": elements,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    # 打印人工复核提示
    print(f"[extract_from_markdown] case_type = {args.case_type}")
    print(f"[extract_from_markdown] input     = {args.input}")
    print(f"[extract_from_markdown] output    = {args.output}")
    print()
    print("⚠️  请人工复核 elements.json 的要素（特别是未抽到的字段）：")
    print(f"  - 打开 {args.output}")
    print(f"  - 检查 '诉讼请求.本金.尚欠金额'、'事实与理由.借款利率.数值' 等关键字段是否已抽取")
    print(f"  - 补齐缺失字段（特别是勾选类字段：是否要求提前还款、是否主张担保权利 等）")
    print(f"  - 复核 '对纠纷解决方式的意愿'（未明确的选择留空，按当事人的实际意愿补齐）")
    print()
    print("复核完成后跑：")
    print(f"  python scripts/fill_template.py --case-type {args.case_type} \\")
    print(f"      --elements {args.output} \\")
    print(f"      --output <目标>.docx")

    return 0


if __name__ == "__main__":
    sys.exit(main())