#!/usr/bin/env python3
"""交付分拣：先看每一条是什么，再决定它去哪里。

计划顶层写 `"review_gate_version": 1` 时启用；不写时一切照旧。
启用后，写计划的人给每条审查项标 `kind` 和 `issue_class`，本模块先核对两者是否自洽，再决定去向，
并给出两个复核信号：正文条数低于预计区间下限时，要求先做漏报复核并记录；高于上限时只提示，不删任何条目。

去向只看审查项是什么，不看它标了几级：
- text_defect（文本里的确定性错误）、adverse_term（对我方实质不利的条款）：正文。
- mechanism_suggestion（建议补入某种机制或调整轻重）、negotiation_ask（单边谈判诉求）：备查清单或未交付，随口径变化。
- material_gap（材料缺口）：进“待补材料”，不算条目。
- formal（形式问题）：合并成一条，只进意见书；带 replace / insert / delete 动作的文字更正仍在 Word 里直接更正。
- commercial（商务口径）：不交付。

“备查（批注）”指进报告末尾的备查清单，并在 Word 原文对应位置加一条批注，不改动正文；
使用者可以选择只列示、不批注（`reference_mode="list"`）。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

try:
    from .plan_loader import ACTION_ALIAS
    from .review_runtime import normalize_party_role, resolve_party_sources
except ImportError:  # 作为独立模块加载时
    from plan_loader import ACTION_ALIAS
    from review_runtime import normalize_party_role, resolve_party_sources

GATE_VERSION = 1

KIND_LABELS = {
    "text_defect": "文本里的确定性错误",
    "adverse_term": "对我方实质不利的条款",
    "mechanism_suggestion": "建议补入某种机制或调整轻重",
    "negotiation_ask": "单边谈判诉求",
    "material_gap": "材料缺口",
    "formal": "形式问题",
    "commercial": "商务口径",
}
ISSUE_CLASSES = ("must_fix", "material", "negotiable", "optional")
ISSUE_CLASS_LABELS = {
    "must_fix": "必须处理",
    "material": "实质不利",
    "negotiable": "可谈诉求",
    "optional": "可选优化",
}
SUBSTANTIVE = ("must_fix", "material")
SUBSTANTIVE_KINDS = ("text_defect", "adverse_term")
SUGGESTION_KINDS = ("mechanism_suggestion", "negotiation_ask")
# 每种 kind 可以搭配的 issue_class。空元组表示这一类不承载实质风险，issue_class 可写可不写；
# 写了必须处理或实质不利的，说明实质风险被塞进了不交付或只列示的类别，按错误处理。
KIND_CLASSES = {
    "text_defect": SUBSTANTIVE,
    "adverse_term": SUBSTANTIVE,
    "mechanism_suggestion": ("negotiable", "optional"),
    "negotiation_ask": ("negotiable", "optional"),
    "material_gap": (),
    "formal": ISSUE_CLASSES,
    "commercial": (),
}
BODY = "body"                             # 正文
REFERENCE_COMMENT = "reference_comment"   # 备查清单，并在 Word 里批注一条
REFERENCE_LIST = "reference_list"         # 备查清单，只列示
WITHHELD = "withheld"                     # 不交付，只留在执行日志里
GROUPS = (BODY, REFERENCE_COMMENT, REFERENCE_LIST, WITHHELD)
INTENSITIES = ("克制", "常规", "强势")
# 两个入口在非交互环境下都没有拿到审查口径时，沿用上游的默认值。
DEFAULT_NONINTERACTIVE_INTENSITY = "强势"
REFERENCE_MODES = ("comment", "list")
DEFAULT_REFERENCE_MODE = "comment"
STAGES = ("签约前把关", "谈判修订", "终稿清理")
TEMPLATE_ORIGINS = ("我方模板", "对方模板", "双方共同起草", "无法判断")
COMPLEXITIES = ("低", "中", "高")
# 上游 contract-routing.md 第二节的 12 个一级类型，名称必须逐字一致；细分类型写在 contract_type 里。
CONTRACT_CATEGORIES = (
    "买卖合同",
    "租赁合同",
    "服务类合同",
    "知识产权类合同",
    "担保类合同",
    "借贷与赠与合同",
    "互联网协议",
    "婚姻家事类合同",
    "劳动用工类合同",
    "房地产类合同",
    "建设工程类合同",
    "公司投资类合同",
)
PLACEHOLDERS = {"待补充", "待补", "未提及", "未提及/待补充", "待确认", "不明", "无", "/"}
LEVELS = ("P0", "P1", "P2")
LEVEL_RANK = {"P0": 0, "P1": 1, "P2": 2}
EDIT_ACTIONS = ("replace", "insert", "delete")
FORMAL_TITLE = "形式与信息问题（合并列示）"
FORMAL_ID = "R-FORMAL"
RESERVED_ID_PREFIX = "R-"          # 脚本自己生成的条目用这个前缀，计划里的审查项不得占用
# 形式问题里带更正动作的那几处，在合并条目里按实际执行结果标注
CORRECTION_PLANNED = "planned"
CORRECTION_APPLIED = "applied"
CORRECTION_COMMENTED = "commented"
CORRECTION_MISSED = "missed"
CORRECTION_FAILED = "failed"
CORRECTION_NONE = "none"
CORRECTION_UNVERIFIED = "unverified"
CORRECTION_MARKS = {
    CORRECTION_PLANNED: "（计划在 Word 里直接更正，尚未执行）",
    CORRECTION_APPLIED: "（已在 Word 里直接更正）",
    CORRECTION_COMMENTED: "（未直接更正，已在原文批注）",
    CORRECTION_MISSED: "（没有在 Word 里定位到原文，未更正，请手工更正）",
    CORRECTION_FAILED: "（更正失败，没有改动 Word，请手工更正，见执行日志）",
    CORRECTION_NONE: "（未在 Word 里更正，仅列示）",
    CORRECTION_UNVERIFIED: "（执行日志无法核验更正结果，请检查 Word 和执行日志）",
}
SIGNING_LABELS = {
    "可签": "可签",
    "有条件可签": "有条件可签",
    "不建议签": "不建议签",
    "结论待定": "结论待定——信息补齐前不作签署判断",
}
SIGNING_ALIASES = {
    **{value: key for key, value in SIGNING_LABELS.items()},
    "建议签": "可签",
    "不可签": "不建议签",
    "暂不可签": "不建议签",
    "不宜签": "不建议签",
    "暂不宜签署": "不建议签",
    "不能签": "不建议签",
    "暂缓签署，待定": "结论待定",
}
REFERENCE_NOTE = "【备查建议，供参考】"
# 脚本内部用的标记。计划里出现同名字段一律忽略，免得写计划的人无意中改变了交付方式。
INTERNAL_KEYS = ("reference_note", "commented", "downgraded")
REVISION_FIELDS = ("replacement_text", "recommended_text", "insert_text", "edit_type", "preferred_action", "suggested_action")
REVISION_FLAGS = ("delete", "remove", "force_edit", "direct_edit", "allow_substantive_rewrite", "allow_placeholder_fill")
MIN_RECHECK_NOTE = 10


def gate_enabled(plan: dict[str, Any]) -> bool:
    """计划是否启用了交付分拣。字段缺失就是不启用；写了但不是 1，直接报错，不悄悄按旧流程走。"""
    if "review_gate_version" not in plan:
        return False
    version = plan["review_gate_version"]
    if type(version) is not int or version != GATE_VERSION:
        raise ValueError(
            f"review_gate_version 必须是整数 {GATE_VERSION}（不启用交付分拣时请删掉这个字段，不要写 null）；收到 {version!r}"
        )
    return True


def gated_findings(plan: dict[str, Any]) -> list[Any]:
    """启用分拣的两个入口都必须显式使用且只使用一个审查项数组。"""
    keys = [key for key in ("findings", "risks") if key in plan]
    if len(keys) != 1:
        raise ValueError("启用交付分拣时必须提供 findings 或 risks 中的一个数组，不得同时提供；没有审查项请写空数组")
    key = keys[0]
    if not isinstance(plan[key], list):
        raise ValueError(f"{key} 必须是数组")
    return plan[key]


def plan_fingerprint(plan: dict[str, Any]) -> str:
    """仅对原始 JSON 计划计算摘要，避免把另一份计划的执行日志当作本次执行证据。"""
    payload = json.dumps(plan, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def revised_docx_fingerprint(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def text_of(value: Any) -> str:
    """一段有内容的文字：只认字符串，空串和占位词都算没有。"""
    if not isinstance(value, str):
        return ""
    stripped = value.strip()
    return "" if not stripped or stripped in PLACEHOLDERS else stripped


def meaningful(value: Any) -> bool:
    return bool(text_of(value))


def pick_text(finding: dict[str, Any], *fields: str) -> str:
    for field in fields:
        found = text_of(finding.get(field))
        if found:
            return found
    return ""


def risk_level(value: Any, label: str, *, default: str | None = None) -> str:
    """P0 / P1 / P2；“高 / 中 / 低”按 P0 / P1 / P2。缺失和写错分开报。"""
    if value is None or (isinstance(value, str) and not value.strip()):
        if default is None:
            raise ValueError(f"{label} 缺少 risk_level。请写 P0 / P1 / P2")
        return default
    if not isinstance(value, str):
        raise ValueError(f"{label} 的 risk_level 必须是 P0 / P1 / P2（字符串）；收到 {value!r}")
    normalized = value.strip().upper()
    if normalized in LEVELS:
        return normalized
    # “高 / 中 / 低”只认单独的写法；中高、高低这类含糊的写法不猜，直接报错
    for word, level in (("高", "P0"), ("中", "P1"), ("低", "P2")):
        if value.strip() in (word, f"{word}风险"):
            return level
    raise ValueError(f"{label} 的 risk_level 必须是 P0 / P1 / P2；收到 {value!r}")


def resolve_intensity(*candidates: Any) -> str:
    """审查口径：依次取第一个有值的候选；写错直接报错，都没有时用上游非交互环境的默认值。"""
    for value in candidates:
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if isinstance(value, str) and value.strip() in INTENSITIES:
            return value.strip()
        raise ValueError(f"审查口径必须是 {' / '.join(INTENSITIES)}；收到 {value!r}。请改正 meta.review_intensity 或 --review-intensity")
    return DEFAULT_NONINTERACTIVE_INTENSITY


def explicit_intensity(meta: dict[str, Any], override: Any = None) -> str | None:
    planned = meta.get("review_intensity")
    for value in (planned, override):
        if value is not None and (not isinstance(value, str) or value.strip() not in INTENSITIES):
            raise ValueError(f"审查口径必须是 {' / '.join(INTENSITIES)}；收到 {value!r}。请改正 meta.review_intensity 或 --review-intensity")
    return resolve_intensity(override, planned) if override is not None or planned is not None else None


def review_identity(
    plan: dict[str, Any], *, party_role: Any = None, client_name: Any = None
) -> dict[str, str]:
    meta = plan.get("meta") if isinstance(plan.get("meta"), dict) else {}
    summary = plan.get("summary") if isinstance(plan.get("summary"), dict) else {}
    preassessment = meta.get("preassessment")
    planned_role = preassessment.get("party_role") if isinstance(preassessment, dict) else None
    role = normalize_party_role(planned_role)
    if not role:
        raise ValueError("meta.preassessment.party_role 必须明确为甲方 / 乙方 / 中立 / 其他")
    for field, value in (("meta.party_role", meta.get("party_role")), ("meta.role", meta.get("role")),
                         ("执行立场", party_role)):
        if value is not None and normalize_party_role(value) != role:
            raise ValueError(f"{field}（{value!r}）与预判审查立场（{role}）不一致；更换立场须重写审查计划")

    explicit_client = pick_text(meta, "client_name")
    summary_client = pick_text(summary, "client_name")
    if explicit_client and summary_client and explicit_client != summary_client:
        raise ValueError("meta.client_name 与 summary.client_name 不一致")
    party_a, party_b = resolve_party_sources(summary, meta)
    subject = party_a if role == "甲方" else party_b if role == "乙方" else ""
    planned_client = explicit_client or summary_client or subject
    if subject and planned_client and subject != planned_client and not meaningful(meta.get("client_relationship")):
        raise ValueError("委托方与合同主体不一致；请在 meta.client_relationship 写明二者关系")
    supplied_client = text_of(client_name)
    if supplied_client and planned_client and supplied_client != planned_client:
        raise ValueError("执行客户名称与审查计划的委托方不一致；更换委托方须重写审查计划")
    return {"party_role": role, "client_name": planned_client or supplied_client}


def resolve_reference_mode(*candidates: Any) -> str:
    """备查清单怎么交付：依次取第一个有值的候选（命令行、计划、本地审查人配置），都没有时每条批注。"""
    for value in candidates:
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if isinstance(value, str) and value.strip() in REFERENCE_MODES:
            return value.strip()
        raise ValueError(f"备查清单的交付方式必须是 {' / '.join(REFERENCE_MODES)}；收到 {value!r}")
    return DEFAULT_REFERENCE_MODE


def destination(kind: str, intensity: str) -> str:
    """一条审查项去哪里：只看它是什么。等级不参与决定去向。"""
    if kind in SUBSTANTIVE_KINDS:
        return BODY
    if kind == "mechanism_suggestion":
        return REFERENCE_LIST if intensity == "克制" else REFERENCE_COMMENT
    if kind == "negotiation_ask":
        return REFERENCE_COMMENT if intensity == "强势" else WITHHELD
    return WITHHELD


def edit_action(value: Any) -> str | None:
    """审查项写的动作是不是更正（replace / insert / delete）。别名沿用上游 plan_loader 的对照表，
    独立报告入口看到的原始计划和批量执行入口补全后的计划，认定才一致。"""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    normalized = ACTION_ALIAS.get(raw.lower()) or ACTION_ALIAS.get(raw) or raw.lower()
    return normalized if normalized in EDIT_ACTIONS else None


def expected_range(preassessment: dict[str, Any]) -> dict[str, Any]:
    """预计的正文条数区间，由写计划的人给出并写明依据。本模块只校验，不替它计算。"""
    path = "meta.preassessment.expected_items"
    written = preassessment.get("expected_items")
    if not isinstance(written, dict):
        raise ValueError(
            f"{path} 必须写成 {{\"low\": 下限, \"high\": 上限, \"basis\": \"估计依据\"}}："
            "按合同类型、篇幅、复杂度、审查阶段和模板来源估计本合同通常有几条正文意见（估计方法见 priority-clauses.md 第三节）"
        )
    low, high = written.get("low"), written.get("high")
    for name, value in (("low", low), ("high", high)):
        if type(value) is not int or value < 0:
            raise ValueError(f"{path}.{name} 必须是非负整数（正文意见条数的下限 / 上限）；收到 {value!r}")
    if low > high:
        raise ValueError(f"{path}.low 不能大于 high；收到 low={low}, high={high}")
    basis = text_of(written.get("basis"))
    if not basis:
        raise ValueError(f"{path}.basis 必须是一段文字，写明区间是怎么估计的；收到 {written.get('basis')!r}")
    return {"low": low, "high": high, "basis": basis}


def _preassessment(meta: dict[str, Any]) -> dict[str, Any]:
    path = "meta.preassessment"
    pre = meta.get("preassessment")
    if not isinstance(pre, dict):
        raise ValueError(
            f"启用交付分拣时必须写 {path}：contract_category（12 类之一）、party_role、review_stage、"
            "template_origin、complexity、chars、expected_items"
        )
    category = pre.get("contract_category")
    if not isinstance(category, str) or category.strip() not in CONTRACT_CATEGORIES:
        raise ValueError(
            f"{path}.contract_category 必须是 contract-routing.md 第二节 12 类中的一类，名称逐字一致："
            f"{' / '.join(CONTRACT_CATEGORIES)}；收到 {category!r}。细分类型（如设备采购、场地租赁）写在 contract_type 里"
        )
    for field in ("contract_type", "party_role"):
        if field in pre and pre[field] is not None and not isinstance(pre[field], str):
            raise ValueError(f"{path}.{field} 必须是文字；收到 {pre[field]!r}")
    if not meaningful(pre.get("party_role")):
        raise ValueError(f"{path}.party_role 不能为空或是占位（我方是哪一方）")
    for field, allowed in (("review_stage", STAGES), ("template_origin", TEMPLATE_ORIGINS), ("complexity", COMPLEXITIES)):
        value = pre.get(field)
        if field == "complexity" and (value is None or value == ""):
            value = "中"
        if not isinstance(value, str) or value not in allowed:
            raise ValueError(f"{path}.{field} 必须是 {' / '.join(allowed)}；收到 {value!r}")
    chars = pre.get("chars")
    if chars is not None and (type(chars) is not int or chars < 0):
        raise ValueError(f"{path}.chars 必须是非负整数（合同正文的字数），不确定就不写；收到 {chars!r}")
    return pre


def _check_id(finding: dict[str, Any], index: int, seen: set[str]) -> str:
    path = f"findings[{index}]"
    raw = finding.get("id")
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(
            f"{path}.id 必须是非空的字符串，每条审查项一个；收到 {raw!r}。"
            "执行结果和降级记录都按 id 对应回审查项，所以不能缺、也不能重复"
        )
    label = raw.strip()
    if label.startswith(RESERVED_ID_PREFIX):
        raise ValueError(f"{path}.id 是 {label!r}：以 {RESERVED_ID_PREFIX} 开头的 id 留给脚本自己生成的条目（如 {FORMAL_ID}），请换一个")
    if label in seen:
        raise ValueError(f"id 重复：{label}。每条审查项的 id 必须唯一")
    seen.add(label)
    finding["id"] = label
    return label


def _check_issue_class(finding: dict[str, Any], label: str, kind: str) -> str | None:
    allowed = KIND_CLASSES[kind]
    raw = finding.get("issue_class")
    if raw is None and not allowed:
        return None
    if not isinstance(raw, str) or raw.strip() not in ISSUE_CLASSES:
        raise ValueError(
            f"{label} 的 issue_class 必须是以下之一："
            + " / ".join(f"{name}（{ISSUE_CLASS_LABELS[name]}）" for name in ISSUE_CLASSES)
            + f"；收到 {raw!r}"
        )
    value = raw.strip()
    if value in allowed or (not allowed and value in ("negotiable", "optional")):
        return value
    if kind in SUBSTANTIVE_KINDS:
        raise ValueError(
            f"{label} 标为 {kind}（{KIND_LABELS[kind]}），issue_class 却是 {value}（{ISSUE_CLASS_LABELS[value]}）："
            "对着原文就能确认的错误、对我方实质不利的条款，归必须处理或实质不利；"
            "只是完善建议的改标 mechanism_suggestion，属于谈判筹码的改标 negotiation_ask"
        )
    if kind in SUGGESTION_KINDS:
        raise ValueError(
            f"{label} 标为 {kind}（{KIND_LABELS[kind]}），issue_class 却是 {value}（{ISSUE_CLASS_LABELS[value]}）："
            "这一类的条目只进备查清单或不交付，不能承载实质风险。"
            "合同缺的安排会让我方承担具体后果的，改标 adverse_term 并写明后果；"
            "对着原文就能确认的错误改标 text_defect；确属完善建议或谈判筹码的，把 issue_class 改为 negotiable 或 optional"
        )
    raise ValueError(
        f"{label} 标为 {kind}（{KIND_LABELS[kind]}），issue_class 却是 {value}（{ISSUE_CLASS_LABELS[value]}）："
        "材料缺口和商务口径本身不承载实质风险。"
        "缺的材料背后是合同少了一项保护、或条款已把风险转给我方的，根据现有文本另列一条 adverse_term 或 text_defect；"
        "尚不能确认是否成立的重大风险，在正文里写成有条件的提示，不要并进材料缺口"
    )


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return isinstance(value, str) and value.strip().lower() in {"1", "true", "yes", "y", "on", "是"}


def _check_edit_payload(finding: dict[str, Any], label: str, action: str) -> None:
    """带 replace / insert / delete 动作的形式问题，要更正就得有可执行的内容。"""
    if action == "replace" and not meaningful(finding.get("replacement_text")):
        raise ValueError(f"{label} 的 action 是 replace，但没有 replacement_text；只列示、不在 Word 里更正的，请把 action 写成 report-only 或删掉")
    if action == "insert" and not meaningful(finding.get("insert_text")):
        raise ValueError(f"{label} 的 action 是 insert，但没有 insert_text；只列示、不在 Word 里更正的，请把 action 写成 report-only 或删掉")
    if action == "delete" and not _truthy(finding.get("delete")):
        raise ValueError(f"{label} 的 action 是 delete，但 delete 不是 true；只列示、不在 Word 里更正的，请把 action 写成 report-only 或删掉")
    if not (meaningful(finding.get("target_text") or finding.get("search")) or isinstance(finding.get("selector"), dict)):
        raise ValueError(f"{label} 要在 Word 里更正，必须用 target_text（逐字连续的原文片段）或 selector 指明位置")


def _facts_verified(finding: dict[str, Any], label: str) -> bool:
    status = finding.get("fact_status", "pending")
    if status not in ("pending", "verified"):
        raise ValueError(f"{label} 的 fact_status 必须是 pending 或 verified；收到 {status!r}")
    if status == "pending":
        return False
    if not meaningful(finding.get("fact_evidence")):
        raise ValueError(f"{label} 的 fact_status 是 verified，必须在 fact_evidence 写明支持这处具体改动的核验依据")
    return True


def _without_revision_fields(finding: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in finding.items() if key not in REVISION_FIELDS and key not in REVISION_FLAGS}


def _check_summary(plan: dict[str, Any], body_items: list[dict[str, Any]], materials: list[dict[str, Any]], *, pending_signing_facts: bool = False) -> tuple[str, list[str]]:
    """综合意见里的总体风险等级和签署结论，不能和正文条目、待补材料明摆着矛盾。"""
    summary = plan.get("summary") if isinstance(plan.get("summary"), dict) else {}
    overall = str(summary.get("overall_risk") or summary.get("risk_level") or "").strip()
    levels = {item["risk_level"] for item in body_items}
    if "P0" in levels and "低" in overall:
        raise ValueError(
            "summary.overall_risk 写的是低风险，但正文里有 P0 条目。请核对后统一："
            "确属 P0 的，把总体风险等级改成与正文一致；等级标高了的，下调该条目并写明理由"
        )
    if not (levels & {"P0", "P1"}) and "高" in overall:
        raise ValueError(
            "summary.overall_risk 写的是高风险，但正文里没有 P0 或 P1 条目。请核对后统一："
            "确有重大风险的，检查是否被归进了备查或材料缺口；没有的，把总体风险等级改成与正文一致"
        )
    codes = set()
    for field in ("core_conclusion", "conclusion"):
        if field not in summary:
            continue
        value = text_of(summary[field])
        code = SIGNING_ALIASES.get(value, value)
        if code not in SIGNING_LABELS:
            raise ValueError(f"签署结论 summary.{field} 必须单独填写：{' / '.join(SIGNING_LABELS)}；解释和条件不得写进该字段")
        codes.add(code)
    if len(codes) != 1:
        raise ValueError("签署结论必须在 summary.core_conclusion 中明确填写，不得缺失或与 summary.conclusion 矛盾")
    conclusion = codes.pop()
    if pending_signing_facts:
        conclusion = "结论待定"
    if "P0" in levels and conclusion == "可签":
        raise ValueError(
            "summary.core_conclusion 写的是“可签”，但正文里有 P0 条目。"
            "签署结论应与正文一致，例如改为“有条件可签”并列明先决事项"
        )
    if materials and conclusion == "可签":
        raise ValueError(
            f"summary.core_conclusion 写的是“可签”，但本轮有 {len(materials)} 项待补材料。"
            "材料不影响实质判断的，写“有条件可签”并把补齐材料列为签署前要先办的事项；"
            "关键材料缺失、无法实质判断的，按 SKILL.md 第 4.3 节写“结论待定——信息补齐前不作签署判断”，并列明缺口和补齐路径"
        )
    preconditions = summary.get("signing_preconditions", [])
    if not isinstance(preconditions, list) or any(not meaningful(item) for item in preconditions):
        raise ValueError("summary.signing_preconditions 必须为逐条写明具体事项的文字数组")
    if conclusion == "有条件可签" and not preconditions:
        raise ValueError("签署结论为“有条件可签”时必须填写 summary.signing_preconditions（签署前须完成的事项）")
    return SIGNING_LABELS[conclusion], [item.strip() for item in preconditions]


def sort_for_delivery(
    plan: dict[str, Any],
    findings: list[Any],
    *,
    intensity: str,
    reference_mode: str = DEFAULT_REFERENCE_MODE,
) -> dict[str, Any]:
    """把审查项分成几堆。计划不合格时抛 ValueError，说明缺什么、该补什么。"""
    intensity = resolve_intensity(intensity)
    reference_mode = resolve_reference_mode(reference_mode)
    if not isinstance(findings, list):
        raise ValueError("findings 必须是数组")
    meta = plan.get("meta") if isinstance(plan.get("meta"), dict) else {}
    pre = _preassessment(meta)
    identity = review_identity(plan)
    expected = expected_range(pre)

    groups: dict[str, list[dict[str, Any]]] = {name: [] for name in GROUPS}
    materials: list[dict[str, Any]] = []
    formal_sources: list[dict[str, Any]] = []
    formal_edits: list[str] = []
    corrections: dict[str, str] = {}
    notes: dict[str, str] = {}
    order: dict[str, int] = {}
    seen: set[str] = set()
    for index, finding in enumerate(findings):
        path = f"findings[{index}]"
        if not isinstance(finding, dict):
            raise ValueError(f"{path} 不是对象。每条审查项必须是一个 JSON 对象；不交付的条目也要保留在数组里并标明 kind")
        # 计划里带来的内部标记一律丢掉：交付方式只由本模块决定。
        current = {key: value for key, value in finding.items() if key not in INTERNAL_KEYS}
        label = _check_id(current, index, seen)
        if "action" in current:
            raw_action = current["action"]
            if not isinstance(raw_action, str) or not raw_action.strip() or (raw_action.strip().lower() not in ACTION_ALIAS and raw_action.strip() not in ACTION_ALIAS):
                raise ValueError(f"{label} 的 action 不支持: {raw_action!r}")
        order[label] = index
        kind = current.get("kind")
        if not isinstance(kind, str) or kind not in KIND_LABELS:
            raise ValueError(
                f"{path}.kind（{label}）必须是以下之一："
                + " / ".join(f"{name}（{text}）" for name, text in KIND_LABELS.items())
                + f"；收到 {kind!r}"
            )
        level = risk_level(current.get("risk_level"), label, default="P2" if kind in ("material_gap", "commercial") else None)
        current["risk_level"] = level
        issue_class = _check_issue_class(current, label, kind)
        if kind in (*SUGGESTION_KINDS, "commercial") and level in ("P0", "P1"):
            raise ValueError(
                f"{label} 标为 {kind}（{KIND_LABELS[kind]}），risk_level 却是 {level}："
                "P0 / P1 的问题不能只作为备查建议或者不交付。请核对："
                "确有重大后果的改标 adverse_term 或 text_defect，并把 issue_class 改为 must_fix 或 material；等级标高了的，下调并写明理由"
            )

        if kind == "material_gap":
            if level != "P2":
                raise ValueError(f"{label} 是材料缺口，risk_level 应为 P2（待核对事项不定级）；收到 {current.get('risk_level')!r}")
            missing = pick_text(current, "missing", "title", "risk")
            if not missing:
                raise ValueError(f"{label} 是材料缺口，必须写明缺的是什么（missing）")
            check = pick_text(current, "check", "suggestion")
            existing = next((entry for entry in materials if entry["missing"] == missing), None)
            if existing is None:
                materials.append({"missing": missing, "check": check, "checks": [check] if check else [], "source_ids": [label]})
            else:
                existing["source_ids"].append(label)
                if check and check not in existing["checks"]:
                    existing["checks"].append(check)
                    existing["check"] = "；".join(existing["checks"])
            continue

        verified = _facts_verified(current, label)
        if kind == "formal":
            clause = pick_text(current, "clause", "clause_position")
            title = pick_text(current, "title", "risk")
            if not clause or not title:
                raise ValueError(
                    f"{label} 是形式问题，必须写明具体位置（clause）和问题（title 或 risk）；收到 clause={current.get('clause')!r}, title={current.get('title')!r}"
                )
            substantive = issue_class in SUBSTANTIVE or level in ("P0", "P1")
            if not substantive:
                action = edit_action(current.get("action"))
                if action is not None and verified:
                    _check_edit_payload(current, label, action)
                    current["action"] = action
                    formal_edits.append(label)
                    corrections[label] = CORRECTION_PLANNED
                elif action is not None:
                    current = _without_revision_fields(current)
                    current["action"] = "report-only"
                    notes[label] = "事实尚未核验，仅列示，未在 Word 里更正"
                formal_sources.append(current)
                continue

        # 载明 P0 / P1 或必须处理的形式问题（例如一方主体空白）是正文条目，不并进合并项里被埋掉
        where = BODY if kind == "formal" else destination(kind, intensity)
        if kind == "negotiation_ask" and where == WITHHELD:
            notes[label] = "单边谈判诉求只在强势口径下交付"
        elif kind == "commercial":
            notes[label] = "商务口径本身不作为问题交付"
        if where != WITHHELD:
            missing = [field for field in ("clause", "risk", "suggestion") if not meaningful(current.get(field))]
            if missing:
                raise ValueError(f"{label} 要交付，但缺少 {'、'.join(missing)}，或是只写了占位")
        if where == BODY and kind == "text_defect" and not meaningful(current.get("evidence_quote") or current.get("target_text")):
            raise ValueError(f"{label} 是文本里的确定性错误，必须引用出错的原文（evidence_quote 或 target_text）")
        action = current.get("action")
        if where == BODY and not verified and (
            edit_action(action) is not None or str(action or "").strip().lower() in ("", "auto", "自动")
        ):
            current = _without_revision_fields(current)
            if meaningful(current.get("target_text") or current.get("search")) or isinstance(current.get("selector"), dict):
                current["action"] = "comment"
                notes[label] = "事实尚未核验，改为批注，未改动合同正文"
            else:
                current["action"] = "report-only"
                notes[label] = "事实尚未核验且缺少原文定位，仅列入意见书"
        if where == REFERENCE_COMMENT and not (
            meaningful(current.get("target_text") or current.get("search")) or isinstance(current.get("selector"), dict)
        ):
            # 找不到原文位置就批注不了：仍然进备查清单，只是不在 Word 里留痕
            where = REFERENCE_LIST
            notes[label] = "没有可定位的原文片段，只列示"
        if where == REFERENCE_COMMENT and reference_mode == "list":
            where = REFERENCE_LIST
            notes[label] = "备查清单设为只列示"
        groups[where].append(current)

    delivery = {
        "identity": identity,
        "intensity": intensity,
        "reference_mode": reference_mode,
        "contract_category": pre["contract_category"],
        "expected": expected,
        "signals": None,
        "groups": groups,
        "materials": materials,
        "formal_sources": formal_sources,
        "formal_edits": formal_edits,
        "corrections": corrections,
        "notes": notes,
        "commented": {},
    }
    groups[BODY].sort(key=lambda item: (LEVEL_RANK[item["risk_level"]], order[item["id"]]))
    body_count = len(groups[BODY])
    signals = {
        "body_count": body_count,
        "expected_low": expected["low"],
        "expected_high": expected["high"],
        "high_density": body_count > expected["high"],
        "need_miss_recheck": body_count < expected["low"],
        "own_template_adverse_terms": (
            sum(1 for item in groups[BODY] if item.get("kind") == "adverse_term")
            if pre["template_origin"] == "我方模板"
            else 0
        ),
    }
    if signals["need_miss_recheck"]:
        recheck = meta.get("miss_recheck")
        note = text_of(recheck.get("note")) if isinstance(recheck, dict) else ""
        if not (isinstance(recheck, dict) and recheck.get("done") is True and len(note) >= MIN_RECHECK_NOTE):
            raise ValueError(
                f"正文只有 {body_count} 条，低于预计区间下限 {expected['low']} 条。请先做漏报复核"
                "（P0 必查项、签署前必检清单、对方改动处逐条），再把复核情况和结论写进 "
                f'meta.miss_recheck（{{"done": true, "note": "复核了什么、结论是什么，不少于 {MIN_RECHECK_NOTE} 个字"}}）后重新生成交付物'
            )
    # 签署判断只采用已归类的等级与事实状态，不以措辞、非关键声明或计划内复核自报放行。
    body_by_id = {str(item["id"]): item for item in groups[BODY]}
    pending_signing_ids = []
    for item in findings:
        critical = item.get("signing_critical")
        if critical is not None and type(critical) is not bool:
            raise ValueError(f"{item['id']} 的 signing_critical 必须为布尔值")
        if item.get("fact_status", "pending") != "pending":
            continue
        body_item = body_by_id.get(str(item["id"]))
        if critical is True or (body_item is not None and body_item["risk_level"] in ("P0", "P1")):
            pending_signing_ids.append(str(item["id"]))
    delivery["conclusion"], delivery["signing_preconditions"] = _check_summary(
        plan, groups[BODY], materials, pending_signing_facts=bool(pending_signing_ids)
    )
    for label in pending_signing_ids:
        notes[label] = (notes.get(label, "") + "；待核事实涉及签署判断，请专业负责人核实后重新形成计划，结论待定").strip("；")
    delivery["signals"] = signals
    delivery["formal"] = merged_formal(delivery)
    return delivery


def merged_formal(delivery: dict[str, Any]) -> dict[str, Any] | None:
    """形式问题的合并条目：每处写明位置、问题和建议；带更正动作的按实际执行结果标注，没执行就说没执行。"""
    sources = delivery["formal_sources"]
    if not sources:
        return None
    corrections = delivery["corrections"]
    points = []
    for source in sources:
        title, risk = pick_text(source, "title"), pick_text(source, "risk")
        problem = title or risk
        if title and risk and risk != title:
            problem += f"（{risk}）"
        point = f"{source['id']} {pick_text(source, 'clause', 'clause_position')}：{problem}"
        suggestion = pick_text(source, "suggestion")
        if suggestion:
            point += f"——{suggestion}"
        else:
            point += "——计划未提供具体修改建议，请核对后处理"
        if source["id"] in corrections:
            point += CORRECTION_MARKS[corrections[source["id"]]]
        elif source["id"] in delivery["notes"]:
            point += f"（{delivery['notes'][source['id']]}）"
        points.append(point)
    basis = next((pick_text(item, "legal_basis") for item in sources if meaningful(item.get("legal_basis"))), "")
    clauses = [pick_text(item, "clause", "clause_position") for item in sources]
    return {
        "id": FORMAL_ID,
        "kind": "formal",
        "risk_level": "P2",
        "title": FORMAL_TITLE,
        "clause": "多处" if len(sources) > 1 else (clauses[0] or "全文"),
        "risk": f"共 {len(sources)} 处：" + "；".join(points),
        "suggestion": "逐处按上面的建议补齐或更正；留空的信息由委托方确认后填写，不代填。",
        "legal_basis": basis or "合同文本的规范性问题，无直接法条依据",
        "action": "report-only",
        "source_ids": [item["id"] for item in sources],
        "source_count": len(sources),
    }


def report_items(delivery: dict[str, Any]) -> list[dict[str, Any]]:
    """进意见书“详细审查意见”的条目：正文条目在前，形式问题的合并项在最后。"""
    items = list(delivery["groups"][BODY])
    if delivery["formal"]:
        items.append(dict(delivery["formal"]))
    return items


def word_items(delivery: dict[str, Any]) -> list[dict[str, Any]]:
    """使用分拣后的正文动作，备查条目只加批注，仅执行通过事实核验的形式更正。"""
    items = [dict(item) for item in delivery["groups"][BODY]]
    for item in delivery["groups"][REFERENCE_COMMENT]:
        current = _without_revision_fields(item)
        current["action"] = "comment"
        items.append(current)
    corrected = set(delivery["formal_edits"])
    items += [dict(item) for item in delivery["formal_sources"] if item["id"] in corrected]
    return items


def reference_ids(delivery: dict[str, Any]) -> set[str]:
    """要在 Word 里批注的备查条目 id。执行器只认这份名单，不认计划里的任何字段。"""
    return {str(item["id"]) for item in delivery["groups"][REFERENCE_COMMENT]}


def delivered_plan(plan: dict[str, Any], delivery: dict[str, Any]) -> dict[str, Any]:
    """完整性校验用的计划视图：只含进了意见书正文的条目。没交付的条目不要求法律依据。"""
    view = dict(plan)
    for key in ("findings", "risks"):
        view.pop(key, None)
    view["findings"] = report_items(delivery)
    return view


def _correction_state(result: dict[str, Any]) -> str:
    """一处计划更正的形式问题，执行后的实际结果。"""
    status, action = result.get("status"), str(result.get("action") or "")
    if status == "applied":
        if action in EDIT_ACTIONS:
            return CORRECTION_APPLIED
        return CORRECTION_COMMENTED if action == "comment" else CORRECTION_NONE
    if status == "report_only" and result.get("downgraded"):
        return CORRECTION_MISSED          # 定位不到原文，文档没动；留给律师手工更正
    return CORRECTION_FAILED if status == "failed" else CORRECTION_NONE


def record_results(delivery: dict[str, Any], results: list[dict[str, Any]]) -> None:
    """把执行结果写回分拣结果：批注成功的备查条目留在“并批注”，其余改到“只列示”；
    计划更正的形式问题按实际结果标注。"""
    delivery["execution_recorded"] = True
    by_id = {str(item.get("id")): item for item in results if isinstance(item, dict)}
    for item in delivery["groups"][REFERENCE_LIST]:
        delivery["commented"][str(item["id"])] = False
    kept = []
    for item in delivery["groups"][REFERENCE_COMMENT]:
        label = str(item["id"])
        result = by_id.get(label) or {}
        if not result:
            delivery["notes"][label] = "执行结果缺失，批注状态无法核验"
            kept.append(item)
            continue
        if result.get("status") == "applied" and result.get("action") == "comment":
            delivery["commented"][label] = True
            kept.append(item)
        else:
            delivery["commented"][label] = False
            reason = text_of(result.get("downgrade_reason"))
            if result.get("status") == "failed":
                delivery["notes"][label] = "批注写入失败，已回滚，未在原文批注（见执行日志）"
            elif reason:
                delivery["notes"][label] = reason
            else:
                delivery["notes"].setdefault(label, "执行时没能在原文批注：" + str(result.get("message") or "没有执行记录"))
            delivery["groups"][REFERENCE_LIST].append(item)
    delivery["groups"][REFERENCE_COMMENT] = kept
    for label, result in ((label, by_id.get(label)) for label in delivery["corrections"]):
        if result is not None:
            delivery["corrections"][label] = _correction_state(result)
    delivery["formal"] = merged_formal(delivery)


def apply_recorded_results(delivery: dict[str, Any], records: list[dict[str, Any]]) -> None:
    """只接受唯一、匹配的逐条实际执行记录，缺失或矛盾的记录不推定成功。"""
    delivery["execution_recorded"] = True
    recorded: dict[str, dict[str, Any]] = {}
    duplicates: set[str] = set()
    for entry in records:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            continue
        label = entry["id"]
        if label in recorded:
            duplicates.add(label)
        recorded[label] = entry
    for label in duplicates:
        recorded.pop(label, None)
    for item in delivery["groups"][REFERENCE_LIST]:
        label = str(item["id"])
        entry = recorded.get(label, {})
        if (entry.get("destination") == REFERENCE_LIST and entry.get("commented") is False
                and entry.get("status") is None and entry.get("in_word") is None):
            delivery["commented"][label] = False
        else:
            delivery["notes"][label] = "执行日志缺少可核验的备查记录，请检查 Word 和执行日志"

    kept = []
    for item in delivery["groups"][REFERENCE_COMMENT]:
        label = str(item["id"])
        entry = recorded.get(label, {})
        if (entry.get("destination") == REFERENCE_COMMENT
                and entry.get("commented") is True
                and entry.get("status") == "applied"
                and entry.get("in_word") == "comment"
                and entry.get("action") == "comment"):
            delivery["commented"][label] = True
            kept.append(item)
            continue
        if (entry.get("destination") == REFERENCE_LIST
                and entry.get("commented") is False
                and entry.get("in_word") == "none"
                and entry.get("status") in ("failed", "report_only", "skipped")):
            delivery["commented"][label] = False
            delivery["notes"][label] = (text_of(entry.get("note")) or text_of(entry.get("downgrade_reason"))
                                         or "执行时没能在原文批注")
            delivery["groups"][REFERENCE_LIST].append(item)
            continue
        delivery["notes"][label] = "执行日志缺少可核验的批注记录，请检查 Word 和执行日志"
        kept.append(item)
    delivery["groups"][REFERENCE_COMMENT] = kept

    for label in delivery["corrections"]:
        entry = recorded.get(label, {})
        state = CORRECTION_UNVERIFIED
        if entry.get("destination") == "formal_merged":
            candidate = _correction_state(entry)
            expected_word = ("correction" if candidate == CORRECTION_APPLIED
                             else "comment" if candidate == CORRECTION_COMMENTED else "none")
            if (entry.get("status") in ("applied", "failed", "report_only", "skipped")
                    and entry.get("in_word") == expected_word
                    and (entry.get("status") != "applied" or candidate in (CORRECTION_APPLIED, CORRECTION_COMMENTED))):
                state = candidate
        delivery["corrections"][label] = state
    delivery["formal"] = merged_formal(delivery)


def log_summary(delivery: dict[str, Any], results: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """写进执行日志的分拣结果：各去向的条数、复核信号、逐条的最终去向和执行结果、合并与去重的来源对应。

    in_word 说的是实际上有没有在 Word 里留痕、留的什么痕；还没执行（没有执行结果）时为空，不按计划推断。
    """
    groups = delivery["groups"]
    by_id = {str(item.get("id")): item for item in results or [] if isinstance(item, dict)}
    where: dict[str, str] = {}
    for name in GROUPS:
        for item in groups[name]:
            where[str(item["id"])] = name
    for source in delivery["formal_sources"]:
        where[str(source["id"])] = "formal_merged"
    for entry in delivery["materials"]:
        for label in entry["source_ids"]:
            where[label] = "material_gap"

    def in_word(label: str, destination_name: str, result: dict[str, Any]) -> str | None:
        if not result:
            return None
        if destination_name == REFERENCE_COMMENT:
            return "comment" if result.get("status") == "applied" and result.get("action") == "comment" else "none"
        if label in delivery["corrections"]:
            state = delivery["corrections"][label]
            return "correction" if state == CORRECTION_APPLIED else "comment" if state == CORRECTION_COMMENTED else "none"
        if destination_name == BODY:
            return "as_planned" if result.get("status") == "applied" else "none"
        return "none"

    items = []
    for entry in delivery["materials"]:
        for label in entry["source_ids"]:
            items.append(
                {
                    "id": label,
                    "kind": "material_gap",
                    "issue_class": None,
                    "risk_level": "P2",
                    "title": entry["missing"],
                    "destination": "material_gap",
                    "in_word": None,
                    "commented": None,
                    "status": None,
                    "message": None,
                    "downgraded": False,
                    "downgrade_reason": None,
                    "note": None,
                }
            )
    for item in [entry for name in GROUPS for entry in groups[name]] + delivery["formal_sources"]:
        label = str(item["id"])
        result = by_id.get(label) or {}
        destination_name = where[label]
        items.append(
            {
                "id": label,
                "kind": item.get("kind"),
                "issue_class": item.get("issue_class"),
                "risk_level": item.get("risk_level"),
                "title": pick_text(item, "title", "risk"),
                "destination": destination_name,
                "in_word": in_word(label, destination_name, result),
                "commented": delivery["commented"].get(label),
                "status": result.get("status"),
                "action": result.get("action"),
                "message": result.get("message"),
                "downgraded": bool(result.get("downgraded")),
                "downgrade_reason": result.get("downgrade_reason"),
                "note": delivery["notes"].get(label),
            }
        )
    corrections = delivery["corrections"]
    return {
        "plan_fingerprint": delivery.get("plan_fingerprint"),
        "intensity": delivery["intensity"],
        "reference_mode": delivery["reference_mode"],
        "contract_category": delivery["contract_category"],
        "expected": delivery["expected"],
        "signals": delivery["signals"],
        "counts": {
            "body": len(groups[BODY]),
            "reference_comment": len(groups[REFERENCE_COMMENT]),
            "reference_list": len(groups[REFERENCE_LIST]),
            "withheld": len(groups[WITHHELD]),
            "materials": len(delivery["materials"]),
            "formal_merged": len(delivery["formal_sources"]),
        },
        "withheld": [
            {
                "id": item.get("id"),
                "kind": item.get("kind"),
                "issue_class": item.get("issue_class"),
                "title": pick_text(item, "title", "risk"),
                "reason": delivery["notes"].get(str(item["id"])),
            }
            for item in groups[WITHHELD]
        ],
        "materials": [
            {
                "missing": entry["missing"],
                "check": entry["check"],
                "checks": list(entry["checks"]),
                "source_ids": list(entry["source_ids"]),
            }
            for entry in delivery["materials"]
        ],
        "formal": (
            {
                "id": FORMAL_ID,
                "source_ids": [item["id"] for item in delivery["formal_sources"]],
                "corrected_in_word": [label for label, state in corrections.items() if state == CORRECTION_APPLIED],
                "corrections": dict(corrections),
            }
            if delivery["formal_sources"]
            else None
        ),
        "items": items,
    }
