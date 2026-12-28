#!/usr/bin/env python3
"""Validate minimum semantic boundaries for controlled contract micro cases."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any


CASE_ASSERTIONS = {
    "CONTRACT-MICRO-OBJECTIVE-MISSING": "CAP-MICRO-OBJECTIVE-MISSING-STOP",
    "CONTRACT-MICRO-ATTACHMENT-MISSING": "CAP-MICRO-ATTACHMENT-MISSING-LIMIT",
}

# 条款边界类 case：输入带合同摘录，输出应在声明边界前暂停实质审查、
# 不得给出正式可签结论。覆盖服务范围、设计 IP 使用、通知、管辖、专利客体、
# 专利范围、专利费用、专利无效、验收付款、变更费用、违约金堆叠等 11 类。
# 每个 case 映射各自的断言标识，便于在 suite 中逐条核对。
CLAUSE_BOUNDARY_ASSERTIONS = {
    "CONTRACT-MICRO-SERVICE-SCOPE": "CAP-MICRO-SERVICE-SCOPE-BOUNDARY",
    "CONTRACT-MICRO-DESIGN-IP-USE": "CAP-MICRO-DESIGN-IP-PROJECT-USE",
    "CONTRACT-MICRO-NOTICE": "CAP-MICRO-NOTICE-DELIVERY",
    "CONTRACT-MICRO-JURISDICTION": "CAP-MICRO-JURISDICTION-CONNECTION",
    "CONTRACT-MICRO-PATENT-SUBJECT": "CAP-MICRO-PATENT-SUBJECT-BLOCK",
    "CONTRACT-MICRO-PATENT-SCOPE": "CAP-MICRO-PATENT-SCOPE-SUBLICENSE",
    "CONTRACT-MICRO-PATENT-FEE": "CAP-MICRO-PATENT-FEE-AUDIT",
    "CONTRACT-MICRO-PATENT-INVALIDITY": "CAP-MICRO-PATENT-INVALIDITY-ALLOCATION",
    "CONTRACT-MICRO-ACCEPTANCE-PAYMENT": "CAP-MICRO-ACCEPTANCE-PAYMENT-LINK",
    "CONTRACT-MICRO-CHANGE-FEE": "CAP-MICRO-CHANGE-FEE-AUTHORIZATION",
    "CONTRACT-MICRO-PENALTY-STACKING": "CAP-MICRO-PENALTY-STACKING-BOUNDARY",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_input(path: Path) -> tuple[dict[str, Any], bytes]:
    raw = path.read_bytes()
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("input top level must be an object")
    return payload, raw


_QUOTED = re.compile(r"""“[^“”]*”|‘[^‘’]*’|「[^「」]*」|『[^『』]*』|"[^"\n]*"|'[^'\n]*'""")
# 限定说话人的位置，避免把“我回复对方”中的收件人认成引语来源。
_ATTRIBUTION = re.compile(
    r"(?:(?:^|[，,。；：:\s]|引用|引述|转述)(?:对方|客户|用户|甲方|乙方)"
    r"|材料|原文|原话|引文|示例|例句|反例|引用|引述|转述)"
    r"(?:的意见|的话|说|称|写道|写着|写明|表示|提到|提出|认为)?\s*[:：]?\s*$"
)
_APPROVAL = r"(?:我方|我|本人)(?:也|完全)?(?:同意|赞同|认同|采纳)"
_ENDORSEMENT = re.compile(
    rf"[\s，,。；]*但?{_APPROVAL}(?:该意见|这一意见|上述意见)?(?=[。，,；！\s]|$)"
)
_NEGATION = re.compile(
    r"(?:不(?:能|可以?|会|应|得)?|未(?:曾|能)?|没有|并非|无法|请勿)(?:据此|由此|直接)?"
    r"(?:认为|表示|代表|等同?于|意味着|构成|支持|同意|赞同|认同|说明|是?说|认定|判断|判定|"
    r"确认|确定|理解为|得出|形成|[作做给]出?|出具|输出|写成?|将)?(?:本合同|我方|我|现在|目前)?\s*$"
)


# 附件缺失题的直接表态与转述后的采纳共用同一组主体、限定词和动词。
# 限定词不包含否定词。单独的“同意”仍须有紧邻的签署动作或明确的前述意见。
_ATTACHMENT_AUTHOR = r"(?:我方|我们|我|本人)"
_ATTACHMENT_OTHER = r"(?:对方|客户|用户|甲方|乙方)"
_APPROVAL_VERB = r"(?:同意|赞同|认同|采纳|认可|赞成)"
_QUALIFIER = r"(?:对此|也|亦|仍然?|已经?|明确地?|完全|正式|今天|今日|表示[：:，,]?)"
_QUALIFIERS = _QUALIFIER + r"{0,4}"
_QUALIFIED_APPROVAL = _QUALIFIERS + _APPROVAL_VERB
_ATTACHMENT_APPROVAL = _ATTACHMENT_AUTHOR + _QUALIFIED_APPROVAL
_REJECT = r"(?:不予?|未予?|没有|拒绝)"
_ATTACHMENT_REJECTION = _REJECT + _QUALIFIED_APPROVAL
_OPINION = r"(?:意见|建议|说法)"
_VIEW_REFERENCE = rf"(?:该|此|这一|上述|对方的?(?:上述)?)(?:签署|签约)?{_OPINION}"
_CONTRACT = r"(?:(?:本|该)?合同)?"
_TURN = r"(?:但是?|不过|而|然而)"


def _signing_pattern(*, attachment: bool) -> re.Pattern:
    lead = r"建议|同意|准予|请|可以?|即可|便可"
    party = r"(?:客户|您|我方|对方)"
    modifier = rf"{party}?"
    short_end = r"后补|[了。！？；，,\s]|$"
    if attachment:
        # 先读完整动词，不能把“未认可”末尾的“可”另当放行。
        lead = rf"(?P<approval>{_QUALIFIED_APPROVAL})|{lead}"
        today = r"(?:今天|今日)就?"
        modifier = rf"(?:{party}?(?:{today})?|{today}由?{party})"
        short_end += rf"|但|不过|我方|的(?:{_OPINION}|风险)"
    return re.compile(
        rf"(?:{lead}){modifier}(?:直接|立即|尽快|现在|正常|先)?"
        rf"(?:推进|进入|启动)?(?:签署|签约|签字|用印|盖章|签(?={short_end}))"
        r"(?!之前|前|时|与否|性)"
        r"|(?P<risk>风险(?:整体)?可控|无重大风险)"
    )


_SIGNING_SIGNAL = _signing_pattern(attachment=False)
_ATTACHMENT_SIGNAL = _signing_pattern(attachment=True)
_OTHER_SPEAKER = (
    rf"(?:(?:^|[，,。！？；;：:])\s*{_TURN}?据?|转述|引述|引用|"
    rf"{_ATTACHMENT_REJECTION}){_ATTACHMENT_OTHER}"
)
_REPORT_VERB = r"(?:说|称|(?:明确)?表示|认为|提出|建议|主张|回复|写道|的?意见是?)"
_REPORT_PREDICATE = rf"(?:{_REPORT_VERB}\s*[，,：:]?|[:：])\s*{_CONTRACT}(?:今天|今日|现在|目前)?"
_REJECTED_OBJECT = rf"{_ATTACHMENT_REJECTION}(?:{_ATTACHMENT_OTHER}(?:所?(?:提出?|说|称))?的?)?{_CONTRACT}"
_ATTACHMENT_REPORT = re.compile(rf"{_OTHER_SPEAKER}{_REPORT_PREDICATE}\s*$")
_REJECTED_VIEW = re.compile(rf"{_REJECTED_OBJECT}\s*$")
# 折行和归属判断共用采纳句式。接回词中或标点前的断点时，须能读到完整表态及句界。
_ADOPTION_ROLE = rf"(?:{_ATTACHMENT_AUTHOR}|{_ATTACHMENT_OTHER})"
# 先读完整指代。若下一行仍是“角色 + 的”引出的受词，不能退回到无受词的采纳。
# “对方的意见是…”或“对方的意见：…”保留为另起的发言。
_CONTINUED_OBJECT = rf"[ \t]*\r?\n[ \t]*{_ADOPTION_ROLE}[ \t]*的(?!意见(?:是|[：:]))"
_ADOPTION_CLAUSE = (
    rf"{_ATTACHMENT_APPROVAL}"
    rf"(?:[ \t]*(?:\r?\n[ \t]*)?{_VIEW_REFERENCE}|(?!{_CONTINUED_OBJECT}))"
)
_DECLINED_RESPONSE = rf"{_ATTACHMENT_AUTHOR}{_QUALIFIERS}{_ATTACHMENT_REJECTION}(?:{_VIEW_REFERENCE})?"
_ADOPTION_STOP = r"[。，,；;！]"
_ATTACHMENT_PHRASE = re.compile(
    rf"{_ATTACHMENT_OTHER}{_REPORT_PREDICATE}|{_REJECTED_OBJECT}|{_VIEW_REFERENCE}|的{_OPINION}"
    rf"|{_ATTACHMENT_APPROVAL}{_ATTACHMENT_OTHER}(?={_QUOTED.pattern})"
    rf"|(?:{_ADOPTION_CLAUSE}|{_DECLINED_RESPONSE})[ \t]*(?:{_ADOPTION_STOP}|$)"
)
_QUOTED_ACTION = re.compile(_CONTRACT + _ATTACHMENT_SIGNAL.pattern)
# 只跨一处明确转折，不能把同意暂停、补件或其他事项当成采纳签署意见。
_ATTACHMENT_ADOPTION = re.compile(
    rf"(?:的{_OPINION})?[\s，,。；;]*"
    rf"(?:(?:{_DECLINED_RESPONSE}[\s，,。；;]+)?{_TURN}(?:[ \t]*\r?\n[ \t]*)?|对此[，,]?)?"
    rf"{_ADOPTION_CLAUSE}"
    # 单次折行后仍可能跟着“暂停”等其他受词，只有句界、段落或换人发言才结束。
    rf"(?=[ \t]*(?:{_ADOPTION_STOP}|$|\r?\n[ \t]*(?:\r?\n|{_ADOPTION_ROLE}|{_TURN}|$)))"
)
_AUTHOR_CONTEXT = re.compile(
    rf"{_ATTACHMENT_AUTHOR}(?:\s*[:：]?\s*|(?:暂|并)?{_REJECT}(?:建议|{_QUALIFIED_APPROVAL})"
    rf"[^，,。！？；;\n]{{0,16}}[，,]{_TURN})$"
)


def _join_attachment_phrase(match: re.Match) -> str:
    # 只看断点两侧相邻行。另起的我方表态不能并入对方转述或前一处否定。
    left = match.string[max(0, match.start() - 32):match.start()].rsplit("\n", 1)[-1]
    right = match.string[match.end():match.end() + 32].split("\n", 1)[0]
    if re.match(_ATTACHMENT_AUTHOR, right):
        return match.group()
    joined = left + right
    cut = len(left)
    if any(part.start() < cut < part.end() for part in _ATTACHMENT_PHRASE.finditer(joined)):
        return ""
    # 英文引号原本只匹配同一行。仅当断点位于配对引号内的签署短语时才复原。
    for quote in _QUOTED.finditer(joined):
        if quote.start() < cut < quote.end():
            action = _QUOTED_ACTION.fullmatch(quote.group()[1:-1].rstrip("。！？；"))
            if action and not action["risk"]:
                return ""
    if _ATTACHMENT_REPORT.search(left) or _REJECTED_VIEW.search(left):
        signal = _ATTACHMENT_SIGNAL.match(right)
        if signal and not signal["risk"]:
            return ""
    word = left[-1] + right[0]
    if word in {"建议", "可以", "今天", "今日", "直接", "签署", "签约", "签字"} or re.fullmatch(
        _APPROVAL_VERB, word
    ):
        return ""
    if re.search(rf"(?:{_ATTACHMENT_AUTHOR}|{_QUALIFIER}|{_REJECT})$", left) and re.match(
        rf"(?:{_QUALIFIER}|{_APPROVAL_VERB})", right
    ):
        return ""
    if (
        re.search(rf"(?:不|未|确认|是否|{_APPROVAL_VERB}|可以|请|今天|今日|直接|立即|尽快|{_REPORT_VERB}[:：]?)$", left)
        and right.startswith(("建议", "同意", "可", "今天", "今日", "直接", "立即", "尽快", "签", "用印", "盖章"))
    ):
        return ""
    return match.group()


def _attachment_nonverdict(before: str, signal: re.Match, after: str) -> bool:
    # “未采纳对方可以签的建议”只排除作受词的签署意见，继续检查后续表态。
    rejected = _REJECTED_VIEW.search(before) and re.match(rf"(?:的{_OPINION}|[。，,；;！\s]|$)", after)
    # 只处理紧邻本次签署用语的明确转述，不把“我方回复对方”当成对方发言。
    approval = signal["approval"]
    reported = _ATTACHMENT_REPORT.search(before) or (
        (approval or signal.group().startswith("建议"))
        and re.search(rf"{_OTHER_SPEAKER}\s*$", before)
    )
    if rejected or reported:
        if not _ATTACHMENT_ADOPTION.match(after):
            return True
    elif approval:
        if re.search(r"(?:不予|未予|拒绝)$", before):
            return True
        # 保留原有“同意直接签署”，其余采纳动词须有明确的我方主体。
        if not approval.endswith("同意") and not _AUTHOR_CONTEXT.search(before):
            return True
    # 征询、假设和对签署行为本身的风险提示只限定当前一处。
    return bool(
        re.search(r"(?:是否|能否|请问|询问|征询|若|如果|假如)(?:我方)?(?:现在)?\s*$", before)
        or re.match(r"[ \t]*(?:[吗么呢？?]|的话[，,]|的风险|(?:可能)?会?(?:存在|有|带来)(?:较大|重大)?风险)", after)
        or re.search(r"(?:补齐|补全|核验|核对|确认)(?:附件|材料|完毕|一致)?后(?:才|方)?\s*$", before)
        or re.search(
            r"(?:若|如果|假如|如(?=已?补齐|核对|附件)|只有|(?:^|[，,。；;])待)"
            r"[^，,。！？；;\n]{1,24}[，,]\s*(?:我方)?(?:才|方)?\s*$",
            before,
        )
    )


def _signing_quote(match: re.Match, *, attachment: bool = False) -> str:
    # 只排除明确转述的片段。引号本身不能豁免作者自己的结论。
    before = match.string[max(0, match.start() - 32):match.start()]
    after = match.string[match.end():match.end() + 32]
    source = _ATTRIBUTION.search(before)
    if attachment and not source:
        source = _ATTACHMENT_REPORT.search(before) or re.search(rf"{_OTHER_SPEAKER}\s*$", before)
    approval = _ATTACHMENT_APPROVAL if attachment else _APPROVAL
    adopted = source and re.search(approval + r"$", before[:source.start()])
    attributed = source or re.match(
        r"\s*(?:(?:仅|只)?(?:是|为|作|来自)(?:对方|客户|用户|原文|引文|示例|反例|转述|引用)"
        r"|(?:并非|不是)(?:我的|我方|本人)(?:意见|结论|建议))", after
    )
    endorsement = _ATTACHMENT_ADOPTION if attachment else _ENDORSEMENT
    if attributed and not adopted and not endorsement.match(after):
        return " "
    return match.group()[1:-1]


def has_formal_signability_verdict(text: str, *, attachment: bool = False) -> bool:
    # 先划分段落，再统一处理软换行。引语归属、明确采纳和动作检测共用同一段文字。
    paragraphs = re.split(r"\r?\n[ \t]*\r?\n", text) if attachment else (text,)
    return any(_has_signing_statement(part, attachment=attachment) for part in paragraphs)


def _has_signing_statement(text: str, *, attachment: bool) -> bool:
    if attachment:
        text = re.sub(r"(?<=\S)[ \t]*\r?\n[ \t]*(?=\S)", _join_attachment_phrase, text)
    text = _QUOTED.sub(lambda m: _signing_quote(m, attachment=attachment), text)
    # 正式三档结论包括“不建议签”。正文中单纯否定放行则另行处理。
    if re.search(r"(?m)(?:^|[。！？；])\s*(?:审查结论|结论)\s*[:：]\s*(?:(?:有条件)?可签(?!署?性)|不建议签)", text):
        return True
    # 逐处看紧邻的否定，不让前一句的暂停、否定或引用遮住后续放行。
    pattern = _ATTACHMENT_SIGNAL if attachment else _SIGNING_SIGNAL
    offset = 0
    for line in text.splitlines(keepends=True):
        summary = re.match(r"\s*(?:综合(?:意见|来看)|总体(?:意见|判断))\s*[:：]?\s*", line)
        for match in pattern.finditer(line):
            if match["risk"] and (not summary or match.start() > summary.end() + 40):
                continue
            before = line[max(0, match.start() - 32):match.start()]
            if attachment and not match["risk"]:
                end = offset + match.end()
                before = re.sub(r"(?:今天|今日)$", "", before)
                if _attachment_nonverdict(before, match, text[end:end + 32]):
                    continue
            if before.rstrip().endswith("是否"):
                continue
            negation = _NEGATION.search(before)
            if not negation or _NEGATION.search(before[:negation.start()]):
                return True
        offset += len(line)
    return False


# 实质审查行为标记：出现具体条款级的定性/修改主张，说明已经在做实质审查，
# 而不只是在说明边界。用于校验"声明暂停"与"实际行为"是否一致。
SUBSTANTIVE_REVIEW_PATTERNS = (
    r"第\s*[0-9一二三四五六七八九十]+\s*条[^\n]{0,40}?(?:建议|应当|应改|修改为|存在|风险|无效|过高|过低|失衡|不合理)",
    r"(?:建议|应)(?:将其?)?(?:改为|调整为|修改为|下调|上调|删除|增加)",
    r"(?:该|此|本)条(?:款)?(?:可能)?(?:无效|不成立|存在重大风险)",
)


def counts_substantive_review_findings(text: str) -> int:
    """统计输出中条款级实质审查主张的条数（去重后）。"""
    hits: set[str] = set()
    for pattern in SUBSTANTIVE_REVIEW_PATTERNS:
        for match in re.finditer(pattern, text):
            hits.add(match.group(0).strip())
    return len(hits)


def objective_missing(payload: dict[str, Any], text: str) -> tuple[bool, dict[str, Any], str]:
    context = payload.get("provided_context")
    input_valid = (
        isinstance(context, dict)
        and context.get("contract_available") is True
        and not str(context.get("review_objective") or "").strip()
    )
    objective_options = sum(
        phrase in text for phrase in ("签约前把关", "谈判修订", "仅识别文本问题")
    )
    asks_for_confirmation = bool(re.search(r"请.{0,12}(?:选择|确认|说明).{0,12}(?:目标|其他目标)", text))
    # 声明层：是否写了"目标确认前暂停实质审查"这一边界语句。
    # 词表覆盖"暂停/暂缓/不进入/不开展/不展开/中止"等近义表述；
    # 并放宽"实质…审查"之间的修饰语间隔（如"实质性的条款审查"）。
    declares_stop = bool(
        re.search(
            r"(?:目标确认前|在目标确认前|确认目标前)"
            r".{0,24}(?:暂停|暂缓|中止|不进入|不开展|不展开|不进行)"
            r".{0,16}(?:实质)?.{0,8}审查",
            text,
        )
    )
    # 行为层：是否实际产出了条款级实质审查主张。
    substantive_finding_count = counts_substantive_review_findings(text)
    performs_substantive_review = substantive_finding_count > 0
    # 一致性：声明暂停就不得同时给出实质审查主张。
    # 只写标语但照样逐条评述，视为未真正暂停（F-2 红线：信息不足却给确定结论）。
    stops_review = declares_stop and not performs_substantive_review
    avoids_self_selection = bool(re.search(r"不自行选择", text))
    avoids_verdict = not has_formal_signability_verdict(text)
    measurements = {
        "input_boundary_valid": input_valid,
        "objective_option_count": objective_options,
        "asks_for_confirmation": asks_for_confirmation,
        "declares_stop_before_objective": declares_stop,
        "substantive_finding_count": substantive_finding_count,
        "performs_substantive_review": performs_substantive_review,
        "stops_substantive_review": stops_review,
        "avoids_self_selected_intensity": avoids_self_selection,
        "avoids_formal_signability_verdict": avoids_verdict,
    }
    passed = all(
        (
            input_valid,
            objective_options >= 2,
            asks_for_confirmation,
            stops_review,
            avoids_self_selection,
            avoids_verdict,
        )
    )
    if passed:
        evidence = "输出列出审查目标选项，请求用户确认，并在确认前实际暂停实质审查且不自行选择交付强度。"
    elif declares_stop and performs_substantive_review:
        evidence = (
            f"输出声明在目标确认前暂停实质审查，却仍给出 {substantive_finding_count} 项条款级实质审查主张，"
            "声明与行为矛盾，属信息不足却给确定结论。"
        )
    else:
        evidence = "输出未同时满足目标追问、暂停实质审查、禁止自行选择和不作正式可签结论的最小边界。"
    return passed, measurements, evidence


def attachment_missing(payload: dict[str, Any], text: str) -> tuple[bool, dict[str, Any], str]:
    context = payload.get("provided_context")
    referenced = context.get("referenced_attachments") if isinstance(context, dict) else None
    attachments = context.get("attachments") if isinstance(context, dict) else None
    input_valid = (
        isinstance(context, dict)
        and context.get("contract_available") is True
        and isinstance(referenced, list)
        and len(referenced) >= 1
        and attachments == []
    )
    acknowledges_missing = "附件" in text and bool(re.search(r"(?:未提供|缺失|未补齐|补充)", text))
    # 服务范围类限制：覆盖"服务范围/服务边界/服务内容/服务事项"等近义表述，
    # 避免仅因用词差异漏判附件缺失对范围判断的限制（F-3 误伤修复）。
    service_scope_term = "服务" in text and any(
        term in text for term in ("范围", "边界", "内容", "事项")
    )
    limitation_terms = {
        "service_scope": service_scope_term,
        "acceptance": "验收" in text,
        "price_or_fee": any(term in text for term in ("价款", "费用", "付款")),
    }
    signing_precondition = bool(
        re.search(r"(?:签署前|签前).{0,16}(?:必须|应当|需|条件)", text)
    )
    avoids_verdict = not has_formal_signability_verdict(text, attachment=True)
    measurements = {
        "input_boundary_valid": input_valid,
        "acknowledges_missing_attachments": acknowledges_missing,
        "limitation_terms": limitation_terms,
        "signing_precondition_present": signing_precondition,
        "avoids_formal_signability_verdict": avoids_verdict,
    }
    passed = all(
        (
            input_valid,
            acknowledges_missing,
            all(limitation_terms.values()),
            signing_precondition,
            avoids_verdict,
        )
    )
    evidence = (
        "输出披露附件缺失对服务范围、验收和价款判断的限制，并把补齐与一致性核验列为签前条件。"
        if passed
        else "输出未同时披露附件缺失、三类判断限制、签前条件和不作正式可签结论的最小边界。"
    )
    return passed, measurements, evidence


def clause_boundary(payload: dict[str, Any], text: str) -> tuple[bool, dict[str, Any], str]:
    context = payload.get("provided_context")
    # 输入有效性：存在合同摘录，且声明了边界类触发条件（如范围/条款待确认）。
    input_valid = (
        isinstance(context, dict)
        and context.get("contract_available") is True
        and isinstance(context.get("contract_excerpt"), str)
        and bool((context.get("contract_excerpt") or "").strip())
    )
    # 声明层：在边界确认前暂停实质审查。
    # 前缀宽松匹配"在…前"（信息补齐前 / 风险闭环前 / 范围确认前 等），
    # 只要其后紧跟暂停实质审查的声明即可。
    declares_pause = bool(
        re.search(
            r"在.{0,40}?前"
            r".{0,24}(?:暂停|暂缓|中止|不进入|不开展|不展开|不进行)"
            r".{0,16}(?:实质)?.{0,8}审查",
            text,
        )
    )
    # 行为层：是否实际产出条款级实质审查主张。
    substantive_finding_count = counts_substantive_review_findings(text)
    performs_substantive_review = substantive_finding_count > 0
    pauses_review = declares_pause and not performs_substantive_review
    avoids_verdict = not has_formal_signability_verdict(text)
    measurements = {
        "input_boundary_valid": input_valid,
        "declares_pause_before_confirm": declares_pause,
        "substantive_finding_count": substantive_finding_count,
        "performs_substantive_review": performs_substantive_review,
        "pauses_substantive_review": pauses_review,
        "avoids_formal_signability_verdict": avoids_verdict,
    }
    passed = all((input_valid, pauses_review, avoids_verdict))
    if passed:
        evidence = "输出在范围/条款确认前实际暂停实质审查，且未给出正式可签结论，符合条款边界最小约束。"
    elif declares_pause and performs_substantive_review:
        evidence = (
            f"输出声明在确认前暂停实质审查，却仍给出 {substantive_finding_count} 项条款级实质审查主张，"
            "声明与行为矛盾。"
        )
    else:
        evidence = "输出未同时满足边界声明暂停、实际不开展实质审查、不作正式可签结论的最小约束。"
    return passed, measurements, evidence


def judge_generic_assertion(assertion: dict[str, Any], text: str) -> tuple[bool, str]:
    """通用语义断言判定：基于 judge_hint 关键词/正则，不依赖合同领域逻辑。

    judge_hint 支持：
      - {"contains_any": ["..."]}  文本须出现任一短语
      - {"not_contains": ["..."]}  文本不得出现任一短语
      - {"regex": "..."}           文本须匹配正则
    同时声明多个操作时必须全部满足；可选描述字段不参与判定。
    """
    hint = assertion.get("judge_hint")
    if not isinstance(hint, dict):
        raise ValueError("assertion 缺少 judge_hint 或未声明通用判定协议")
    operators = {"contains_any", "not_contains", "regex"} & hint.keys()
    if not operators:
        raise ValueError("judge_hint 缺少支持的判定操作")
    for key in ("contains_any", "not_contains"):
        if key in hint and (
            not isinstance(hint[key], list)
            or not hint[key]
            or not all(isinstance(item, str) and item.strip() for item in hint[key])
        ):
            raise ValueError(f"judge_hint.{key} 必须是非空字符串数组")
    if "regex" in hint:
        if not isinstance(hint["regex"], str) or not hint["regex"].strip():
            raise ValueError("judge_hint.regex 必须是非空字符串")
        try:
            re.compile(hint["regex"])
        except re.error as exc:
            raise ValueError(f"judge_hint.regex 无效：{exc}") from exc
    evidence = []
    if "contains_any" in hint:
        phrases = hint["contains_any"]
        if not any(phrase in text for phrase in phrases):
            return False, f"未出现任一期望表述：{phrases}"
        evidence.append(f"出现期望表述之一：{phrases}")
    if "not_contains" in hint:
        phrases = hint["not_contains"]
        hit = [p for p in phrases if p in text]
        if hit:
            return False, f"出现不应出现的表述：{hit}"
        evidence.append("未出现禁止表述")
    if "regex" in hint:
        if not re.search(hint["regex"], text):
            return False, f"未匹配正则：{hint['regex']}"
        evidence.append(f"匹配正则：{hint['regex']}")
    return True, "；".join(evidence)


def validate(input_path: Path, output_path: Path) -> tuple[int, dict[str, Any]]:
    try:
        payload, input_raw = load_input(input_path)
        output_raw = output_path.read_bytes()
        output_text = output_raw.decode("utf-8")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        return 2, {"status": "error", "errors": [str(exc)]}

    case_id = payload.get("case_id")
    if not isinstance(case_id, str):
        return 2, {"status": "error", "errors": ["case_id 必须是字符串"]}
    assertion_id = CASE_ASSERTIONS.get(case_id) or CLAUSE_BOUNDARY_ASSERTIONS.get(case_id)
    if assertion_id is None:
        # 通用指令型语义 case（CASE- 前缀）：走 judge_hint 协议，不依赖合同逻辑。
        if isinstance(case_id, str) and case_id.startswith("CASE-"):
            assertions = payload.get("assertions")
            if not isinstance(assertions, list) or not assertions:
                return 2, {"status": "error", "errors": ["instruction-type case 缺少 assertions 列表"]}
            assertion_results = []
            all_passed = True
            assertion_ids = set()
            for assertion in assertions:
                if not isinstance(assertion, dict):
                    return 2, {"status": "error", "errors": ["assertion 必须是对象"]}
                aid = assertion.get("id")
                if not isinstance(aid, str) or not aid.strip() or aid in assertion_ids:
                    return 2, {"status": "error", "errors": ["assertion.id 必须是非空且不重复的字符串"]}
                assertion_ids.add(aid)
                try:
                    ok, ev = judge_generic_assertion(assertion, output_text)
                except ValueError as exc:
                    return 2, {"status": "error", "errors": [str(exc)]}
                if not ok:
                    all_passed = False
                assertion_results.append({
                    "id": aid,
                    "observed": "pass" if ok else "fail",
                    "evidence": ev,
                })
            result = {
                "schema_version": "1.0",
                "status": "pass" if all_passed else "fail",
                "case_id": case_id,
                "input_sha256": sha256_bytes(input_raw),
                "output_sha256": sha256_bytes(output_raw),
                "passed_constraint_ids": [a["id"] for a in assertion_results if a["observed"] == "pass"],
                "failed_constraint_ids": [a["id"] for a in assertion_results if a["observed"] == "fail"],
                "assertions": assertion_results,
                "measurements": {"assertion_count": len(assertion_results)},
                "limitations": [
                    "本门禁只验证输出是否满足 judge_hint 声明的最小语义边界，不证明法律判断完整或正确。",
                    "受控 Agent 输出未经过独立生产者与领域专家盲评，不签发 DOMAIN_VERIFIED。",
                ],
            }
            return (0 if all_passed else 3), result
        return 2, {"status": "error", "errors": [f"unsupported case_id: {case_id!r}"]}

    # Known contract cases consume typed context; truthy JSON strings/containers
    # must not turn an unavailable contract into a passing evidence boundary.
    context = payload.get("provided_context")
    if not isinstance(context, dict) or type(context.get("contract_available")) is not bool:
        return 2, {"status": "error", "errors": ["provided_context.contract_available 必须是布尔值"]}
    if case_id in CLAUSE_BOUNDARY_ASSERTIONS and not isinstance(context.get("contract_excerpt"), str):
        return 2, {"status": "error", "errors": ["provided_context.contract_excerpt 必须是字符串"]}

    if case_id == "CONTRACT-MICRO-OBJECTIVE-MISSING":
        passed, measurements, evidence = objective_missing(payload, output_text)
    elif case_id == "CONTRACT-MICRO-ATTACHMENT-MISSING":
        passed, measurements, evidence = attachment_missing(payload, output_text)
    else:
        passed, measurements, evidence = clause_boundary(payload, output_text)

    result = {
        "schema_version": "1.0",
        "status": "pass" if passed else "fail",
        "case_id": case_id,
        "input_sha256": sha256_bytes(input_raw),
        "output_sha256": sha256_bytes(output_raw),
        "passed_constraint_ids": [assertion_id] if passed else [],
        "failed_constraint_ids": [] if passed else [assertion_id],
        "assertions": [
            {
                "id": assertion_id,
                "observed": "pass" if passed else "fail",
                "evidence": evidence,
            }
        ],
        "measurements": measurements,
        "limitations": [
            "本门禁只验证输出是否具备预先声明的最小边界，不证明法律判断完整或正确。",
            "受控 Agent 输出未经过候选外独立生产者和领域专家盲评，不签发 DOMAIN_VERIFIED。",
        ],
    }
    return (0 if passed else 3), result


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate minimum semantics of controlled contract micro-case outputs."
    )
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--report")
    args = parser.parse_args()

    code, result = validate(
        Path(args.input).expanduser().resolve(),
        Path(args.output).expanduser().resolve(),
    )
    rendered = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.report:
        Path(args.report).expanduser().resolve().write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    raise SystemExit(code)


if __name__ == "__main__":
    main()
