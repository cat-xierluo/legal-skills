#!/usr/bin/env python3
"""审计当前案由的逐叶输入覆盖，不生成可交付 DOCX。

退出码：0=每个非空叶均有规则级 XML 差异证据或有条件的案由元数据忽略，
2=仍需复核，3=规则错误。
XML 差异不证明写入位置、语义正确或最终内容存活。False 的合法不勾选、
主体类型等辅助元数据也可能需要人工确认，不自动豁免。报告不保存字段值。
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from fill_template import (DocParts, all_text_of_parts, apply_rules, case_contract_ignores,
                           find_unknown_fields, load_text_parts, resolve_case)


def source_hash(root, files):
    digest = hashlib.sha256()
    for file in sorted(files):
        digest.update(file.relative_to(root).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(file.read_bytes()).digest())
    return digest.hexdigest()


def audit(case_type, elements, templates_dir=None):
    tree, builder = resolve_case(case_type, templates_dir)
    doc = DocParts(load_text_parts(tree))
    result = apply_rules(doc, builder(elements), elements,
                         audit_consumption=True)
    errors = [name for status, name in result["details"] if status == "error"]
    unknown = find_unknown_fields(elements)
    contract_ignores = case_contract_ignores(
        case_type, elements, result["input_consumption"], all_text_of_parts(doc.parts)
    )
    ignored = {path: contract_ignores[path] for path in result["unconsumed_inputs"]
               if path in contract_ignores}
    needs_review = sorted(set(result["unconsumed_inputs"]) - ignored.keys())
    for path, reason in ignored.items():
        result["input_consumption"][path] = {
            "status": "ignored_by_case_contract", "rules": [], "reason": reason,
        }
    # 不使用 PASS/DOMAIN_VERIFIED：此诊断不是完整消费合同，也不验证法律语义。
    status = "RULE_ERROR" if errors else "NEEDS_REVIEW" if unknown or needs_review else "OBSERVED"
    return {
        "schema_version": 1, "case_type": case_type, "template": tree.name,
        "status": status,
        "scope": "rule-level XML differential; not final-content or semantic verification",
        "input_sha256": hashlib.sha256(json.dumps(elements, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        "producer_sha256": source_hash(Path(__file__).parent, [Path(__file__).parent / name for name in
                                   ("audit_input_consumption.py", "input_consumption.py", "fill_template.py", "generic_rules.py")]),
        "template_sha256": source_hash(tree, [file for file in tree.rglob("*") if file.is_file()]),
        "unknown_paths": unknown, "needs_review": needs_review,
        "ignored_paths": ignored,
        "rule_error_count": len(errors),
        "paths": result["input_consumption"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case-type", required=True)
    parser.add_argument("--elements", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="新建诊断 JSON，拒绝覆盖现有文件")
    parser.add_argument("--templates-dir", type=Path)
    args = parser.parse_args()
    raw = json.loads(args.elements.read_text(encoding="utf-8"))
    elements = raw.get("elements", raw) if isinstance(raw, dict) else raw
    if not isinstance(elements, dict):
        parser.error("elements 必须为对象")
    if args.output.exists() or args.output.is_symlink():
        parser.error("诊断输出已存在，拒绝覆盖")
    report = audit(args.case_type, elements, args.templates_dir)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(f"{report['status']}: {len(report['paths'])} 个非空叶；"
          f"{len(report['needs_review'])} 个待复核；报告 {args.output}")
    return {"OBSERVED": 0, "NEEDS_REVIEW": 2, "RULE_ERROR": 3}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
