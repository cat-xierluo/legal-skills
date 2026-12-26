"""候选外可复用的审查报告完整性校验。

本模块不负责渲染或写出报告。调用方必须在生成正式交付物前调用它，
避免“渲染未报错”被误判为“报告可以交付”。
"""

from __future__ import annotations

import re
from typing import Any

MISSING_PLACEHOLDER = "待补充"
MAX_MISSING_PLACEHOLDERS = 10
_BASIS_PREFIX = "- 法律依据："
_BASIS_SEPARATOR = re.compile(r"[；;，,、/／|｜\r\n]+")
_BASIS_PLACEHOLDERS = {"", "待补", MISSING_PLACEHOLDER, "未提及", "依据待补"}


def _findings(plan: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(plan, dict):
        return []
    raw = plan.get("findings") or plan.get("risks") or []
    return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []


def _has_meaningful_legal_basis(value: Any) -> bool:
    """计划列表和渲染后的分号拼接文本都须含至少一段非占位文本。"""
    entries = value if isinstance(value, (list, tuple, set)) else [value]
    return any(
        "".join(part.split()) not in _BASIS_PLACEHOLDERS
        for entry in entries
        if isinstance(entry, str)
        for part in _BASIS_SEPARATOR.split(entry)
    )


def _basis_counts_by_finding(report: str) -> list[int]:
    """按详细意见的标题划分归属。空字段不得跨行借用下一字段或标题。"""
    counts: list[int] = []
    in_details = False
    pending_basis = False
    for raw_line in report.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            if in_details:
                break
            in_details = line == "## 四、详细审查意见"
        elif in_details and line.startswith("### "):
            counts.append(0)
        if counts and line.startswith(_BASIS_PREFIX):
            value = line[len(_BASIS_PREFIX):]
        elif pending_basis and raw_line[:1].isspace() and line and not line.startswith(("#", "-", "*", "+")):
            # 允许紧随字段的缩进续行，遇到空行、标题或其他列表字段就结束。
            value = line
        else:
            pending_basis = False
            continue
        pending_basis = not _has_meaningful_legal_basis(value)
        if not pending_basis:
            counts[-1] += 1
    return counts


def check_plan_integrity(plan: dict[str, Any]) -> dict[str, Any]:
    """检查每一项结构化审查 finding 是否具有可交付的法律依据。"""
    missing_ids: list[str] = []
    findings = _findings(plan)
    for index, finding in enumerate(findings, start=1):
        if not _has_meaningful_legal_basis(finding.get("legal_basis")):
            missing_ids.append(str(finding.get("id") or f"R{index:03d}"))
    problems = []
    if missing_ids:
        problems.append("以下审查项缺少法律依据：" + "、".join(missing_ids))
    return {
        "passed": not problems,
        "finding_count": len(findings),
        "missing_legal_basis_ids": missing_ids,
        "problems": problems,
    }


def check_report_integrity(report: str) -> dict[str, Any]:
    """检查最终文本的字段塌缩和详细审查项法律依据覆盖。"""
    # 模板类合同正文自带【待补充：…】填空标记，引用原条款/建议修改时必然包含；
    # 门禁关注的是报告作者自身的字段塌缩，故先剔除全角括号内的模板标记再计数。
    report_wo_template_markers = re.sub(r"【[^】]*】", "", report)
    missing_count = report_wo_template_markers.count(MISSING_PLACEHOLDER)
    basis_counts = _basis_counts_by_finding(report)
    missing_items = [str(index) for index, count in enumerate(basis_counts, start=1) if not count]

    problems: list[str] = []
    if missing_count > MAX_MISSING_PLACEHOLDERS:
        problems.append(
            f"报告存在 {missing_count} 处“{MISSING_PLACEHOLDER}”占位，"
            f"超过阈值 {MAX_MISSING_PLACEHOLDERS}，字段未落地"
        )
    if missing_items:
        problems.append("详细审查意见第 " + "、".join(missing_items) + " 项缺少法律依据")
    return {
        "passed": not problems,
        "missing_placeholder_count": missing_count,
        "finding_count": len(basis_counts),
        "legal_basis_count": sum(basis_counts),
        "empty_legal_basis_count": len(missing_items),
        "problems": problems,
    }


def check_delivery_integrity(plan: dict[str, Any], report: str) -> dict[str, Any]:
    """合并计划与最终报告校验，作为正式交付物的唯一完整性门禁。"""
    plan_result = check_plan_integrity(plan)
    report_result = check_report_integrity(report)
    problems = [*plan_result["problems"], *report_result["problems"]]
    if plan_result["finding_count"] != report_result["finding_count"]:
        problems.append(
            f"审查计划有 {plan_result['finding_count']} 项，"
            f"报告详细审查意见有 {report_result['finding_count']} 项，请核对明细"
        )
    return {
        "passed": not problems,
        "plan": plan_result,
        "report": report_result,
        "problems": problems,
    }


def format_integrity_failure(result: dict[str, Any]) -> str:
    lines = ["报告未通过完整性复核："]
    lines.extend(f"  - {problem}" for problem in result.get("problems", []))
    lines.append("  请补齐审查计划中的对应字段后重新生成正式交付物。")
    return "\n".join(lines)
