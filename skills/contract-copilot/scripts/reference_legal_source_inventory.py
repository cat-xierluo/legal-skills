#!/usr/bin/env python3
"""Offline inventory of bundled contract review references, not a legal validity checker."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re

REF = Path(__file__).resolve().parents[1] / "references"
INDEX = "legal-source-audit-index.json"
LEVELS = {"P0", "P1", "P2"}
PENDING = "待核验"
VERIFIED = "已核原文"
MISSING = "引用缺失"
HISTORICAL = "历史适用待核"
PARTIAL = "历史适用未单独核对"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_reference(root: Path, relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("索引路径必须为相对路径")
    path = root / rel
    if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
        raise ValueError("索引路径须为 references 内的真实文件")
    return path


def read_rows(root: Path) -> tuple[list[dict], int]:
    rows = []
    files = sorted((root / "contract-types").glob("*/*.md"))
    expected = ["风险名称", "风险等级", "风险后果", "判别标准", "推荐措辞", "风险示例", "法律依据", "整改建议", "相关条款"]
    header_fields = set(expected)
    for file in files:
        safe_reference(root, file.relative_to(root).as_posix())
        seen = set()
        in_risk_table = False
        for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
            cells = [part.strip() for part in re.split(r"(?<!\\)\|", line)]
            looks_like_risk_header = (
                ("风险名称" in cells and header_fields.intersection(cells) - {"风险名称"})
                or (line.lstrip().startswith("|") and len(header_fields.intersection(cells)) >= 4)
            )
            if looks_like_risk_header:
                if cells != [""] + expected + [""]:
                    raise ValueError(f"风险表表头格式未知：{file.relative_to(root)}:{number}")
                in_risk_table = True
                continue
            if not line.lstrip().startswith("|"):
                in_risk_table = False
                continue
            if not in_risk_table:
                continue
            if len(cells) == 11 and all(re.fullmatch(r":?-{3,}:?", c) for c in cells[1:-1]):
                continue
            if len(cells) != 11 or cells[0] or cells[-1] or not cells[1] or cells[2] not in LEVELS:
                raise ValueError(f"风险表格式或等级未知：{file.relative_to(root)}:{number}")
            name = cells[1]
            if name in seen:
                raise ValueError(f"风险行名称重复：{file.relative_to(root)}:{number}")
            seen.add(name)
            rows.append({
                "file": file.relative_to(root).as_posix(), "line": number,
                "risk": name, "level": cells[2], "legal_basis": cells[7],
                "row_sha256": digest(line.encode("utf-8")),
            })
    return rows, len(files)


def is_missing_basis(text: str) -> bool:
    return text.strip(" \t；;、，,。") in {"", "-", "—", "暂无", "无", "待核", "待核验", "待补", "待补充", "未提及"}


def inventory(root: Path = REF, as_of: date | None = None) -> dict:
    as_of = as_of or datetime.now(timezone.utc).date()
    index = json.loads(safe_reference(root, INDEX).read_text(encoding="utf-8"))
    if index.get("schema_version") != 1:
        raise ValueError("未知法源索引版本")
    documents = index["documents"]
    if not isinstance(documents, dict):
        raise ValueError("documents 必须是对象")
    for path, sha in documents.items():
        if not isinstance(path, str) or not path.strip() or not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ValueError("法源页路径或摘要格式无效")
    if not isinstance(index.get("bindings"), list):
        raise ValueError("bindings 必须是数组")
    doc_matches = {
        path: (safe_reference(root, path).is_file() and
               digest(safe_reference(root, path).read_bytes()) == sha)
        for path, sha in documents.items()
    }
    bindings = {}
    for item in index["bindings"]:
        if not isinstance(item, dict):
            raise ValueError("绑定必须是对象")
        for field in ("file", "risk", "source_doc", "verified_scope", "checked_on", "row_sha256", "limitations"):
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ValueError(f"绑定字段缺失或非空白字符串：{field}")
        for field in ("partial_pending", "historical"):
            if field in item and type(item[field]) is not bool:
                raise ValueError(f"{field} 必须为布尔值")
        key = (item["file"], item["risk"])
        safe_reference(root, item["file"])
        if key in bindings or item["source_doc"] not in documents:
            raise ValueError("法源索引绑定重复或指向未知法源页")
        try:
            checked = date.fromisoformat(item["checked_on"])
        except ValueError as exc:
            raise ValueError("核查日期无效") from exc
        if checked.isoformat() != item["checked_on"] or checked > as_of:
            raise ValueError("核查日期格式无效或晚于盘点日")
        if "future_effective_on" in item:
            try:
                effective_on = date.fromisoformat(item["future_effective_on"])
            except ValueError as exc:
                raise ValueError("未来施行日期无效") from exc
            if effective_on.isoformat() != item["future_effective_on"]:
                raise ValueError("未来施行日期格式无效")
            if effective_on <= checked or item.get("partial_pending") is not True:
                raise ValueError("未来施行法源需晚于核查日且明确保留待核状态")
        if not re.fullmatch(r"[0-9a-f]{64}", item["row_sha256"]):
            raise ValueError("风险行核对摘要格式无效")
        bindings[key] = item
    rows, file_count = read_rows(root)
    used = set()
    for row in rows:
        key = (row["file"], row["risk"])
        binding = bindings.get(key)
        if binding:
            used.add(key)
        if is_missing_basis(row["legal_basis"]):
            row.update(status=MISSING, reason="未填写实质法源文字")
        elif not binding:
            row.update(status=PENDING, reason="未登记人工原文核对；不表示错误或过期")
        elif row["row_sha256"] != binding["row_sha256"] or not doc_matches[binding["source_doc"]]:
            row.update(status=PENDING, reason="风险行或法源页内容变更，须重新人工核对")
        else:
            row.update(status=VERIFIED if not binding.get("partial_pending") else PENDING,
                       reason="精确绑定的人工核对仅限所列范围" if not binding.get("partial_pending") else "部分原文已核，其余明确待核",
                       verified_scope=binding["verified_scope"], checked_on=binding["checked_on"],
                       source_doc=binding["source_doc"], limitations=binding["limitations"],
                       time_status=HISTORICAL if binding.get("historical") else PARTIAL)
            if "future_effective_on" in binding:
                row["future_effective_on"] = binding["future_effective_on"]
                row["future_source_status"] = "查验时已公布、尚未施行；到期人工复核"
    counts = Counter(row["status"] for row in rows)
    groups = {}
    for row in rows:
        binding = bindings.get((row["file"], row["risk"]))
        if binding:
            group = groups.setdefault(binding["source_doc"], {VERIFIED: 0, PENDING: 0, MISSING: 0})
            group[row["status"]] += 1
    return {
        "contract_type_files": file_count, "risk_rows": len(rows),
        "status_counts": {key: counts[key] for key in (VERIFIED, PENDING, MISSING)},
        "source_group_counts": dict(sorted(groups.items())),
        "history_note_count": sum(row.get("time_status") == HISTORICAL for row in rows),
        "future_effective_note_count": sum("future_effective_on" in row for row in rows),
        "unmatched_bindings": [list(key) for key in sorted(bindings.keys() - used)],
        "notice": "已核原文仅代表指定来源与精确风险行的人工核查记录，不自动判定适用、效力、结论或其他文字正确性；历史/地方/事实仍须复核。",
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="输出全部公开风险行及具体索引状态")
    parser.add_argument("--as-of", type=date.fromisoformat, help="UTC盘点日 YYYY-MM-DD，默认当前UTC日期")
    parser.add_argument("--strict", action="store_true", help="存在未匹配绑定时非零退出")
    args = parser.parse_args()
    result = inventory(as_of=args.as_of)
    if not args.json:
        result = {key: value for key, value in result.items() if key != "rows"}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if args.strict and result["unmatched_bindings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
