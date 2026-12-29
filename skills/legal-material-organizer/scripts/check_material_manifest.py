#!/usr/bin/env python3
"""验证 materials_manifest.json 的四项可机判不变量。"""

from __future__ import annotations

import argparse
import hashlib
import json
import ntpath
import re
from pathlib import Path
from typing import Any


CONSTRAINT_IDS = (
    "STORAGE-SEPARATION",
    "TRACEABILITY-INTEGRITY",
    "UNCERTAINTY-ROUTING",
    "PROCESSING-CLOSURE",
)
MEASUREMENT_IDS = {
    "STORAGE-SEPARATION": "storage-violation-count",
    "TRACEABILITY-INTEGRITY": "traceability-violation-count",
    "UNCERTAINTY-ROUTING": "uncertainty-violation-count",
    "PROCESSING-CLOSURE": "processing-closure-violation-count",
}
MATERIAL_ID_RE = re.compile(r"^M-\d{6}$")
DISPLAY_CODE_RE = re.compile(r"^[ABCD]\d{3,}$")
MATERIAL_PAYLOAD_KEYS = {
    "body",
    "content",
    "full_text",
    "markdown",
    "ocr_text",
    "raw_text",
    "transcript",
}
MAX_RESULT_EXTRA_BYTES = 8 * 1024


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _normalized_path(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    raw = value.strip().replace("\\", "/")
    if not raw:
        return ""
    # Windows drive paths in a portable manifest are compared lexically on
    # non-Windows hosts. Native paths are resolved without requiring existence.
    if re.match(r"^[A-Za-z]:/", raw) and Path(raw).drive == "":
        return ntpath.normcase(ntpath.normpath(raw)).replace("\\", "/")
    try:
        return str(Path(raw).expanduser().resolve(strict=False)).replace("\\", "/").rstrip("/") or "/"
    except (OSError, RuntimeError, ValueError):
        return ""


def _is_within(child: str, parent: str) -> bool:
    return bool(child and parent and (child == parent or child.startswith(parent.rstrip("/") + "/")))


def _list(value: Any) -> list[dict[str, Any]]:
    return value if isinstance(value, list) and all(isinstance(item, dict) for item in value) else []


def verify_recorded_files(data: dict[str, Any], violations: dict[str, list[str]]) -> int:
    """按清单登记的路径和 SHA-256 重新核对磁盘上的变体文件，返回实际复算的文件数。"""
    missing_material_ids = {
        str(item.get("material_id", ""))
        for item in _list(data.get("materials"))
        if str(item.get("lifecycle_status", "active")) == "missing"
    }
    completed_output_ids = {
        str(item.get("output_variant_id", ""))
        for item in _list(data.get("processing_runs"))
        if str(item.get("status", "")) == "completed"
    }
    extracted_material_ids = {str(item.get("material_id", "")) for item in _list(data.get("materials"))
                              if item.get("extracted_from_archive")}
    work_dir = _normalized_path(data.get("work_dir"))
    checked = 0
    for variant in _list(data.get("variants")):
        variant_id = str(variant.get("variant_id", ""))
        if str(variant.get("material_id", "")) in missing_material_ids:
            continue
        bucket = "PROCESSING-CLOSURE" if variant_id in completed_output_ids else "TRACEABILITY-INTEGRITY"
        raw_path = variant.get("file_path")
        expected_hash = variant.get("file_hash")
        if (
            not isinstance(raw_path, str) or not raw_path.strip()
            or not isinstance(expected_hash, str)
            or re.fullmatch(r"[0-9a-f]{64}", expected_hash) is None
        ):
            violations[bucket].append(f"无法回查变体文件，清单缺少路径或 SHA-256: {variant_id}")
            continue
        path = Path(raw_path)
        if path.is_symlink():
            violations[bucket].append(f"变体文件不存在或不是普通文件: {variant_id}")
            continue
        should_be_work = (variant.get("variant_kind") != "original"
                          or variant_id in completed_output_ids
                          or str(variant.get("material_id", "")) in extracted_material_ids)
        if should_be_work and not _is_within(_normalized_path(raw_path), work_dir):
            violations["STORAGE-SEPARATION"].append(f"处理或解压产物不在 work: {variant_id}")
            continue
        if not path.is_file():
            violations[bucket].append(f"变体文件不存在或不是普通文件: {variant_id}")
            continue
        checked += 1
        if _sha256(path) != expected_hash:
            violations[bucket].append(f"变体文件内容与清单指纹不一致: {variant_id}")
    return checked


def _has_material_payload_key(value: Any) -> bool:
    stack = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            for key, child in current.items():
                if str(key).strip().casefold() in MATERIAL_PAYLOAD_KEYS:
                    return True
                stack.append(child)
        elif isinstance(current, list):
            stack.extend(current)
    return False


def validate_manifest(data: Any) -> tuple[dict[str, list[str]], dict[str, Any]]:
    violations = {constraint_id: [] for constraint_id in CONSTRAINT_IDS}
    if not isinstance(data, dict):
        for constraint_id in CONSTRAINT_IDS:
            violations[constraint_id].append("manifest 顶层不是对象")
        return violations, {"material_ids": [], "uncertainty_routes": [], "processing_closures": []}

    materials = _list(data.get("materials"))
    variants = _list(data.get("variants"))
    material_sets = _list(data.get("material_sets"))
    follow_ups = _list(data.get("follow_up_candidates"))
    processing_runs = _list(data.get("processing_runs"))

    archive_dir = _normalized_path(data.get("archive_dir"))
    work_dir = _normalized_path(data.get("work_dir"))
    storage = violations["STORAGE-SEPARATION"]
    if not archive_dir or not work_dir:
        storage.append("archive_dir/work_dir 缺失")
    elif _is_within(archive_dir, work_dir) or _is_within(work_dir, archive_dir):
        storage.append("archive_dir 与 work_dir 相同或互相包含")

    material_paths: list[tuple[str, str, bool, bool]] = []
    for item in materials:
        material_paths.append(
            (
                str(item.get("material_id", "")),
                _normalized_path(item.get("absolute_path")),
                bool(item.get("extracted_from_archive", False)),
                bool(item.get("absolute_path")),
            )
        )
    for item in variants:
        material_paths.append(
            (
                str(item.get("variant_id", "")),
                _normalized_path(item.get("file_path")),
                str(item.get("variant_kind", "")) != "original",
                bool(item.get("file_path")),
            )
        )
    for item in processing_runs:
        output_path = _normalized_path(item.get("output_path"))
        if output_path:
            material_paths.append((str(item.get("run_id", "")), output_path, True, True))
        elif item.get("output_path"):
            storage.append(f"无法解析处理产物路径: {item.get('run_id', '')}")
    for item_id, path, should_be_work, had_path in material_paths:
        if had_path and not path:
            storage.append(f"无法解析材料或产物路径: {item_id}")
            continue
        if path and _is_within(path, archive_dir):
            storage.append(f"真实材料路径进入 archive: {item_id}")
        if path and should_be_work and not _is_within(path, work_dir):
            storage.append(f"处理或解压产物不在 work: {item_id}")

    trace = violations["TRACEABILITY-INTEGRITY"]
    material_ids = [str(item.get("material_id", "")) for item in materials]
    material_id_set = set(material_ids)
    if not materials:
        trace.append("materials 为空或格式错误")
    if len(material_ids) != len(material_id_set):
        trace.append("material_id 重复")
    for material_id in material_ids:
        if not MATERIAL_ID_RE.fullmatch(material_id):
            trace.append(f"material_id 格式错误: {material_id or '<empty>'}")

    display_codes = [str(item.get("display_code", "")) for item in materials]
    if len(display_codes) != len(set(display_codes)):
        trace.append("display_code 重复")
    for display_code in display_codes:
        if not DISPLAY_CODE_RE.fullmatch(display_code):
            trace.append(f"display_code 格式错误: {display_code or '<empty>'}")

    variant_ids = [str(item.get("variant_id", "")) for item in variants]
    variant_id_set = set(variant_ids)
    variant_by_id = {str(item.get("variant_id", "")): item for item in variants if item.get("variant_id")}
    if len(variant_ids) != len(variant_id_set):
        trace.append("variant_id 重复")
    for item in variants:
        if str(item.get("material_id", "")) not in material_id_set:
            trace.append(f"variant 引用不存在的 material_id: {item.get('variant_id', '')}")
    for item in materials:
        material_id = str(item.get("material_id", ""))
        parent_id = item.get("parent_material_id")
        if parent_id and str(parent_id) not in material_id_set:
            trace.append(f"父材料不存在: {material_id}")
        primary_variant = item.get("primary_variant_id")
        if primary_variant and str(primary_variant) not in variant_id_set:
            trace.append(f"primary_variant_id 不存在: {material_id}")
        elif primary_variant and str(variant_by_id[str(primary_variant)].get("material_id", "")) != material_id:
            trace.append(f"primary_variant_id 指向其他材料: {material_id}")
        readable_variant = item.get("primary_readable_variant_id")
        if readable_variant and str(readable_variant) not in variant_id_set:
            trace.append(f"primary_readable_variant_id 不存在: {material_id}")
        elif readable_variant and str(variant_by_id[str(readable_variant)].get("material_id", "")) != material_id:
            trace.append(f"primary_readable_variant_id 指向其他材料: {material_id}")
        if item.get("extracted_from_archive") and (
            not parent_id or not isinstance(item.get("source_chain"), list) or not item.get("source_chain")
        ):
            trace.append(f"解压材料缺父级来源链: {material_id}")
    for item in material_sets:
        for material_id in item.get("material_ids", []) if isinstance(item.get("material_ids"), list) else []:
            if str(material_id) not in material_id_set:
                trace.append(f"材料组引用不存在的 material_id: {material_id}")
    for item in follow_ups:
        if str(item.get("material_id", "")) not in material_id_set:
            trace.append(f"后续候选引用不存在的 material_id: {item.get('candidate_id', '')}")
    candidate_ids = {str(item.get("candidate_id", "")) for item in follow_ups if item.get("candidate_id")}
    run_ids = [str(item.get("run_id", "")) for item in processing_runs]
    if len(run_ids) != len(set(run_ids)):
        trace.append("run_id 重复")
    for item in processing_runs:
        run_id = str(item.get("run_id", ""))
        if not run_id:
            trace.append("processing_run 缺少 run_id")
        if str(item.get("material_id", "")) not in material_id_set:
            trace.append(f"processing_run 引用不存在的 material_id: {run_id}")
        for field in ("input_variant_id", "output_variant_id"):
            value = item.get(field)
            if value and str(value) not in variant_id_set:
                trace.append(f"processing_run.{field} 不存在: {run_id}")
        candidate_id = item.get("candidate_id")
        if candidate_id and str(candidate_id) not in candidate_ids:
            trace.append(f"processing_run.candidate_id 不存在: {run_id}")
    if isinstance(data.get("total_record_count"), int) and data["total_record_count"] != len(materials):
        trace.append("total_record_count 与 materials 数量不一致")

    uncertainty = violations["UNCERTAINTY-ROUTING"]
    material_by_id = {str(item.get("material_id", "")): item for item in materials}

    def usable_route(item: dict[str, Any]) -> bool:
        status = str(item.get("status", "candidate"))
        if status in {"dismissed", "cancelled"}:
            return False
        if (item.get("candidate_type") == "preprocess_material" and
                status not in {"candidate", "pending", "retry", "in_progress"}):
            return False
        if item.get("candidate_type") == "human_review" and status == "completed":
            material = material_by_id.get(str(item.get("material_id", "")), {})
            reasons = material.get("review_reasons")
            reason = item.get("reason")
            return (isinstance(reasons, list) and all(isinstance(r, str) for r in reasons)
                    and isinstance(reason, str) and bool(reason.strip())
                    and (reason in reasons or reason == "；".join(reasons)))
        return status in {"candidate", "pending", "retry", "in_progress", "needs_review"}

    routed_ids = {str(item.get("material_id", "")) for item in follow_ups if usable_route(item)}
    human_review_ids = {str(item.get("material_id", "")) for item in follow_ups
                        if item.get("candidate_type") == "human_review"}
    usable_review_ids = {str(item.get("material_id", "")) for item in follow_ups
                         if item.get("candidate_type") == "human_review"
                         and usable_route(item)}
    uncertainty_routes: list[str] = []
    for item in materials:
        if str(item.get("lifecycle_status", "active")) == "missing":
            continue
        material_id = str(item.get("material_id", ""))
        readability = str(item.get("readability_status", "unknown"))
        processing_need = str(item.get("processing_need", "none"))
        requires_route = readability in {"", "unknown", "partial", "unreadable", "not_readable", "failed"} or processing_need != "none"
        flagged_review = (item.get("needs_human_review") is True and
                          (material_id not in human_review_ids or material_id in usable_review_ids))
        routed = material_id in routed_ids or flagged_review
        if requires_route and not routed:
            uncertainty.append(f"不确定材料缺后续候选或人工复核: {material_id}")
        if requires_route:
            route = "follow-up" if material_id in routed_ids else "human-review" if routed else "missing"
            uncertainty_routes.append(f"{material_id}:{processing_need}:{route}")

    closure, processing_closures = validate_processing_history(materials, variant_by_id, processing_runs, follow_ups)
    violations["PROCESSING-CLOSURE"] = closure
    observables = {
        "material_ids": sorted(material_id_set),
        "uncertainty_routes": sorted(uncertainty_routes),
        "processing_closures": sorted(processing_closures),
    }
    return violations, observables


PARTIAL_REVIEW_REASON = "处理结果仅部分可读，需人工复核完整性"


def incomplete_review_reason(status: str, error_message: str) -> str:
    prefix = "处理失败" if status == "failed" else "处理结果需人工复核"
    return f"{prefix}：{error_message}"


def validate_processing_history(
    materials: list[dict[str, Any]],
    variant_by_id: dict[str, dict[str, Any]],
    processing_runs: list[dict[str, Any]],
    follow_ups: list[dict[str, Any]],
    *,
    allow_unrecorded: bool = False,
) -> tuple[list[str], list[str]]:
    """只核传入的处理记录，不读取材料文件。回写时允许尚待补记的失败或待复核候选。"""

    def owns_variant(material_id: str, variant_id: object) -> bool:
        variant = variant_by_id.get(variant_id) if isinstance(variant_id, str) else None
        return variant is not None and variant.get("material_id") == material_id

    closure: list[str] = []
    material_by_id = {str(item.get("material_id", "")): item for item in materials if item.get("material_id")}
    candidate_by_id = {
        str(item.get("candidate_id", "")): item for item in follow_ups if item.get("candidate_id")
    }
    writeback_runs = [
        item
        for item in processing_runs
        if isinstance(item.get("extra_json"), dict)
        and item["extra_json"].get("writeback_schema_version") == 1
    ]
    completed_outputs = {
        (str(item.get("run_id", "")), str(item.get("material_id", "")), str(item.get("output_variant_id", "")))
        for item in writeback_runs if item.get("status") == "completed"
    }
    confirmed_primary: set[str] = set()
    review_reasons_by_run: dict[str, dict[str, str]] = {}
    writeback_by_candidate: dict[str, list[dict[str, Any]]] = {}
    processing_closures: list[str] = []
    for run in writeback_runs:
        run_id = str(run.get("run_id", ""))
        material_id = str(run.get("material_id", ""))
        candidate_id = str(run.get("candidate_id") or run.get("extra_json", {}).get("candidate_id") or "")
        status = str(run.get("status", ""))
        if candidate_id:
            writeback_by_candidate.setdefault(candidate_id, []).append(run)
        material = material_by_id.get(material_id)
        candidate = candidate_by_id.get(candidate_id)
        if not isinstance(run.get("producer"), str) or not run["producer"].strip():
            closure.append(f"回写运行缺少有效处理者 producer: {run_id}")
        result_extra = run.get("extra_json", {}).get("result_extra", {})
        if not isinstance(result_extra, dict):
            closure.append(f"回写运行 result_extra 不是对象: {run_id}")
        else:
            extra_size = len(json.dumps(result_extra, ensure_ascii=False, sort_keys=True).encode("utf-8"))
            if extra_size > MAX_RESULT_EXTRA_BYTES or _has_material_payload_key(result_extra):
                closure.append(f"回写运行把材料正文或超大载荷写入元数据: {run_id}")
        if (
            material is None or candidate is None or candidate.get("candidate_type") != "preprocess_material"
            or str(candidate.get("material_id", "")) != material_id
            or run["extra_json"].get("candidate_id", candidate_id) != candidate_id
        ):
            closure.append(f"回写运行缺少有效材料或候选关联: {run_id}")
            continue
        # 旧运行可省略输入。已填的编号在失败或待复核时也必须归属本材料。
        input_id = run.get("input_variant_id")
        if input_id is not None and not owns_variant(material_id, input_id):
            closure.append(f"回写运行的输入变体不存在或属于其他材料: {run_id}")
        if status == "completed":
            output_variant_id = str(run.get("output_variant_id", ""))
            output_variant = variant_by_id.get(output_variant_id)
            if output_variant is None:
                closure.append(f"完成运行缺少输出变体: {run_id}")
                continue
            if str(output_variant.get("material_id", "")) != material_id:
                closure.append(f"完成运行输出变体属于其他材料: {run_id}")
            if input_id == output_variant_id:
                closure.append(f"完成运行的输入变体自指: {run_id}")
            parent_id = output_variant.get("parent_variant_id")
            if parent_id is not None and (
                parent_id == output_variant_id or not owns_variant(material_id, parent_id)
            ):
                closure.append(f"完成运行的父变体自指、不存在或属于其他材料: {run_id}")
            if str(output_variant.get("processing_status", "")) != "completed":
                closure.append(f"完成运行输出变体未标记 completed: {run_id}")
            output_readability = str(output_variant.get("readability_status", ""))
            if output_readability not in {"readable", "partial"}:
                closure.append(f"完成运行输出变体不可读: {run_id}")
            if _normalized_path(run.get("output_path")) != _normalized_path(output_variant.get("file_path")):
                closure.append(f"完成运行输出路径与变体不一致: {run_id}")
            is_current = bool(output_variant_id) and material.get("primary_readable_variant_id") == output_variant_id
            candidate_status = str(candidate.get("status", ""))
            candidate_extra = candidate.get("extra_json")
            last_run_id = candidate_extra.get("last_run_id") if isinstance(candidate_extra, dict) else None
            is_latest = not last_run_id or last_run_id == run_id
            # 每个输出都要能回溯到自己的来源运行。共享输出不能替无快照的其他运行作证。
            origin = output_variant.get("extra_json")
            source_id = str(origin.get("source_run_id") or "") if isinstance(origin, dict) else ""
            if (source_id, material_id, output_variant_id) not in completed_outputs:
                closure.append(f"输出变体缺少有效来源运行，无法确认归属: {output_variant_id}")
            has_snapshot = "readability_status" in run["extra_json"]
            if not has_snapshot and source_id != run_id:
                closure.append(f"旧运行无法确认输出变体的可读性归属: {run_id}")
                continue
            readability = str(run["extra_json"].get("readability_status", output_readability))
            if has_snapshot and readability not in {"readable", "partial"}:
                closure.append(f"完成运行可读性无效: {run_id}")
            if is_latest and readability == "readable" and candidate_status != "completed":
                closure.append(f"可读结果的候选项未闭合为 completed: {candidate_id}")
            if readability == "partial":
                review_reasons_by_run.setdefault(material_id, {})[run_id] = PARTIAL_REVIEW_REASON
                if is_latest and candidate_status != "needs_review":
                    closure.append(f"部分可读结果的候选项未标记 needs_review: {candidate_id}")

            if source_id == run_id:
                # 无快照的旧变体可由来源运行的有效输入追溯。新回写保留明确的父变体。
                parent = parent_id if has_snapshot else parent_id or input_id
                if not parent and material.get("primary_variant_id"):
                    closure.append(f"来源运行缺少可核对的父变体: {run_id}")
                if input_id is not None and parent_id is not None and input_id != parent_id:
                    closure.append(f"来源运行的输入变体与输出的父变体不一致: {run_id}")
                if readability != output_readability:
                    closure.append(f"来源运行与输出变体的可读性不一致: {run_id}")
                if run.get("producer") != output_variant.get("generator"):
                    closure.append(f"来源运行与输出变体的生成者不一致: {run_id}")
            # 历史输出仍核对上述归属和判定，只有当前主变体的来源运行决定材料现态。
            if is_current and source_id == run_id:
                confirmed_primary.add(material_id)
                material_extra = material.get("extra_json")
                integrity = material_extra.get("readable_integrity") if isinstance(material_extra, dict) else None
                drift = isinstance(integrity, dict) and integrity.get("variant_id") == output_variant_id
                routed = any(c.get("candidate_type") == "human_review"
                             and c.get("material_id") == material_id
                             and c.get("status", "candidate") in {"candidate", "pending", "retry", "in_progress", "completed"}
                             and isinstance(c.get("extra_json"), dict)
                             and c["extra_json"].get("variant_id") == output_variant_id
                             for c in follow_ups)
                if drift and (material.get("readability_status") != "unknown"
                              or material.get("processing_need") != "need_review"
                              or material.get("content_status") != "needs_review"
                              or material.get("needs_human_review") is not True
                              or not routed
                              or "主可读变体缺失、内容变化或无法核验，需人工复核" not in (material.get("review_reasons") or [])):
                    closure.append(f"可读产物完整性异常未正确转复核: {material_id}")
                if not drift and readability != material.get("readability_status"):
                    closure.append(f"主可读变体与材料的可读性不一致: {run_id}")
                if not drift and readability == "readable" and material.get("processing_need") != "none":
                    closure.append(f"可读结果仍保留待处理动作: {material_id}")
                if not drift and readability == "partial" and material.get("processing_need") != "need_review":
                    closure.append(f"部分可读结果缺少待处理动作 need_review: {material_id}")
            processing_closures.append(f"{material_id}:{candidate_id}:{status}:{output_variant_id}")
        elif status in {"failed", "needs_review"}:
            error = run.get("error_message")
            if not isinstance(error, str) or not error.strip():
                closure.append(f"失败或待复核运行缺少原因: {run_id}")
            else:
                review_reasons_by_run.setdefault(material_id, {})[run_id] = incomplete_review_reason(status, error)
            if run.get("output_variant_id") or run.get("output_path"):
                closure.append(f"失败或待复核运行错误登记输出: {run_id}")
            processing_closures.append(f"{material_id}:{candidate_id}:{status}:human-review")
        else:
            closure.append(f"回写运行状态不受支持: {run_id}")

    for material_id in sorted({mid for _, mid, _ in completed_outputs} - confirmed_primary):
        closure.append(f"材料未指向完成运行的主可读变体: {material_id}")
    for variant in variant_by_id.values():
        material_id = str(variant.get("material_id", ""))
        if material_id not in confirmed_primary:
            continue
        material = material_by_id[material_id]
        is_current = variant.get("variant_id") == material.get("primary_readable_variant_id")
        if material.get("lifecycle_status") != "missing" and variant.get("is_primary_readable", False) is not is_current:
            closure.append(f"变体的主可读标记与材料指向不一致: {variant.get('variant_id', '')}")

    # 一项复核可复用。每次原因都须留存，单项展示须与其来源运行对应。
    linked_reviews: set[str] = set()
    completed_review_reasons: dict[str, set[str]] = {}
    for review in follow_ups:
        material_id = str(review.get("material_id", ""))
        if material_id not in review_reasons_by_run or review.get("candidate_type") != "human_review":
            continue
        extra = review.get("extra_json")
        if not isinstance(extra, dict) or "source_run_id" not in extra:
            continue
        expected_reason = review_reasons_by_run[material_id].get(str(extra["source_run_id"]))
        reason = review.get("reason")
        reasons = material_by_id[material_id].get("review_reasons")
        if str(review.get("status", "candidate")) in {"dismissed", "cancelled"}:
            continue
        merged = isinstance(reasons, list) and all(isinstance(r, str) for r in reasons) and reason == "；".join(reasons)
        if expected_reason and (reason == expected_reason or merged):
            linked_reviews.add(material_id)
            if review.get("status") == "completed":
                completed_review_reasons.setdefault(material_id, set()).update(
                    review_reasons_by_run[material_id].values() if merged else [expected_reason]
                )
        else:
            closure.append(f"人工复核来源与展示原因不匹配: {material_id}")
    for material_id, expected in review_reasons_by_run.items():
        reasons = material_by_id[material_id].get("review_reasons")
        if (
            not isinstance(reasons, list) or not all(isinstance(r, str) for r in reasons)
            or not set(expected.values()).issubset(reasons)
        ):
            closure.append(f"人工复核原因未完整保留: {material_id}")
        if material_id not in linked_reviews:
            closure.append(f"处理结果未转人工复核或复核来源无效: {material_id}")
        material = material_by_id[material_id]
        historically_reviewed = (material.get("readability_status") == "readable"
                                 and material.get("processing_need") == "none"
                                 and set(expected.values()).issubset(completed_review_reasons.get(material_id, set())))
        if material.get("needs_human_review") is not True and not historically_reviewed:
            closure.append(f"处理结果缺少人工复核标记: {material_id}")

    for candidate in follow_ups:
        if candidate.get("candidate_type") != "preprocess_material":
            continue
        status = str(candidate.get("status", "candidate"))
        if status not in {"completed", "failed", "needs_review"}:
            continue
        candidate_id = str(candidate.get("candidate_id", ""))
        matching_runs = writeback_by_candidate.get(candidate_id, [])
        extra = candidate.get("extra_json")
        extra = extra if isinstance(extra, dict) else {}
        if not matching_runs:
            has_reference = extra.get("last_run_id") or extra.get("output_variant_id")
            if allow_unrecorded and status in {"failed", "needs_review"} and not has_reference:
                continue
            closure.append(f"已闭合候选项缺少回写运行: {candidate_id}")
            continue
        expected_statuses = {"completed"} if status in {"completed", "needs_review"} else {"failed"}
        if status == "needs_review":
            expected_statuses.add("needs_review")
        # 末次编号、状态和输出必须同时命中一条运行。旧清单缺少末次编号时不推断数组顺序。
        if not any(
            str(run.get("status", "")) in expected_statuses
            and ("last_run_id" not in extra or run.get("run_id") == extra["last_run_id"])
            and ("output_variant_id" not in extra or run.get("output_variant_id") == extra["output_variant_id"])
            for run in matching_runs
        ):
            closure.append(f"候选状态、末次运行与输出不一致: {candidate_id}")

    return closure, processing_closures


def main() -> int:
    parser = argparse.ArgumentParser(description="校验法律材料 manifest 的存储、引用、不确定性路由和处理闭环")
    parser.add_argument("--input", required=True, help="materials_manifest.json 路径")
    parser.add_argument(
        "--verify-files",
        action="store_true",
        help="按清单登记的路径和 SHA-256 重新核对磁盘上的变体文件；交付验收时必用",
    )
    args = parser.parse_args()
    path = Path(args.input)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        data = None
        parse_error = str(exc)
    else:
        parse_error = ""

    violations, derived = validate_manifest(data)
    files_checked = 0
    if data is not None and args.verify_files:
        files_checked = verify_recorded_files(data, violations)
    if parse_error:
        for constraint_id in CONSTRAINT_IDS:
            violations[constraint_id].append(f"manifest 无法读取: {parse_error}")
    failed = [constraint_id for constraint_id in CONSTRAINT_IDS if violations[constraint_id]]
    artifact_hash = _sha256(path) if path.is_file() else ""
    measurements = {
        constraint_id: {MEASUREMENT_IDS[constraint_id]: len(violations[constraint_id])}
        for constraint_id in (failed or CONSTRAINT_IDS)
    }
    if failed:
        for constraint_id in failed:
            for message in violations[constraint_id]:
                print(f"[{constraint_id}] {message}")
        print(json.dumps({
            "failed_constraint_ids": failed,
            "artifact_sha256": {"materials-manifest": artifact_hash},
            "measurements": measurements,
        }, ensure_ascii=False, sort_keys=True))
        return 3

    file_scope = f"files-checked={files_checked}" if args.verify_files else "files-unverified"
    print(
        "DOMAIN_VERIFIED "
        "scope=manifest-storage-traceability-uncertainty-processing-closure "
        f"{file_scope} artifact_sha256={artifact_hash}"
    )
    print(json.dumps({
        "passed_constraint_ids": list(CONSTRAINT_IDS),
        "artifact_sha256": {"materials-manifest": artifact_hash},
        "measurements": measurements,
        "observables": {
            "storage-layout": ["archive-metadata-only", "work-real-materials"],
            "material-id-set": derived["material_ids"],
            "uncertainty-route-set": derived["uncertainty_routes"],
            "processing-closure-set": derived["processing_closures"],
            "files-checked": files_checked,
        },
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
