#!/usr/bin/env python3
"""Offline inventory of bundled contract review references, not a legal validity checker."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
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
    for file in files:
        safe_reference(root, file.relative_to(root).as_posix())
        seen = set()
        for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
            cells = [part.strip() for part in re.split(r"(?<!\\)\|", line)]
            if len(cells) < 3 or cells[2] not in LEVELS:
                continue
            if len(cells) != 11 or cells[0] or cells[-1] or not cells[1]:
                raise ValueError(f"风险表格式未知：{file.relative_to(root)}:{number}")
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


def inventory(root: Path = REF) -> dict:
    index = json.loads(safe_reference(root, INDEX).read_text(encoding="utf-8"))
    if index.get("schema_version") != 1:
        raise ValueError("未知法源索引版本")
    documents = index["documents"]
    doc_matches = {
        path: (safe_reference(root, path).is_file() and
               digest(safe_reference(root, path).read_bytes()) == sha)
        for path, sha in documents.items()
    }
    bindings = {}
    for item in index["bindings"]:
        key = (item["file"], item["risk"])
        if key in bindings or item["source_doc"] not in documents:
            raise ValueError("法源索引绑定重复或指向未知法源页")
        if not all(item.get(k) for k in ("verified_scope", "checked_on", "row_sha256", "limitations")):
            raise ValueError("法源索引绑定缺少人工核对范围或版本")
        checked = date.fromisoformat(item["checked_on"])
        if "future_effective_on" in item:
            effective_on = date.fromisoformat(item["future_effective_on"])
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
    return {
        "contract_type_files": file_count, "risk_rows": len(rows),
        "status_counts": {key: counts[key] for key in (VERIFIED, PENDING, MISSING)},
        "history_note_count": sum(row.get("time_status") == HISTORICAL for row in rows),
        "future_effective_note_count": sum("future_effective_on" in row for row in rows),
        "unmatched_bindings": [list(key) for key in sorted(bindings.keys() - used)],
        "notice": "已核原文仅代表指定来源与精确风险行的人工核查记录，不自动判定适用、效力、结论或其他文字正确性；历史/地方/事实仍须复核。",
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="输出全部公开风险行及具体索引状态")
    args = parser.parse_args()
    result = inventory()
    if not args.json:
        result = {key: value for key, value in result.items() if key != "rows"}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
