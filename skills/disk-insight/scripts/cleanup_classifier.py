#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把磁盘扫描结果分成「哪里膨胀」和「哪里可以清」两张清单。

只读消费已有的扫描 JSON 与差分 JSON，不做任何额外扫描。分类规则来自
cleanup_policy.json，按顺序命中，第一条匹配生效；未命中的路径归为
unclassified，不推断可清理性。

同时给出两份口径，二者不可混用：
- growth：本轮可比窗口的增量，回答「哪里在膨胀」
- occupancy：当前占用的存量，回答「哪里堆着可清理的东西」
只看增量会漏掉早就堆积、本轮没有变化的可清理内容。
"""

import argparse
import json
import os
import re
from pathlib import Path

GIB = 1024 ** 3
SKILL_DIR = Path(__file__).resolve().parent.parent
DEFAULT_POLICY = SKILL_DIR / "references" / "cleanup_policy.json"


def load_policy(policy_path=DEFAULT_POLICY):
    policy = json.loads(Path(policy_path).read_text())
    compiled = [(re.compile(rule["match"]), rule) for rule in policy["rules"]]
    return policy, compiled


def classify(path, compiled):
    for pattern, rule in compiled:
        if pattern.search(path):
            return rule
    return {"id": "unknown", "class": "unclassified", "reclaimable": False,
            "risk": "unknown", "reason": "未归类路径，需人工判断。", "recovery": "不适用"}


def decision(rule):
    if rule.get("review"):
        return "review"
    return "candidate" if rule.get("reclaimable") else "keep"


def _deepest_only(paths):
    """保留无已测子项的路径。父目录直属文件可能未单列，合计只表示所列范围。"""
    ancestors = {str(parent) for path in paths for parent in Path(path).parents}
    return set(paths) - ancestors


def _iter_comparable_growth(comparisons):
    for diff in comparisons:
        if not isinstance(diff, dict) or not isinstance(diff.get("status"), str) or not diff["status"].strip():
            raise ValueError("comparisons 每项需包含 status")
        if diff["status"] != "COMPARABLE":
            continue
        if not isinstance(diff.get("top_growth"), list):
            raise ValueError("COMPARABLE 项需包含 top_growth 数组")
        for row in diff["top_growth"]:
            if (not isinstance(row, dict) or not isinstance(row.get("path"), str)
                    or not row["path"].strip() or type(row.get("delta_bytes")) is not int):
                raise ValueError("top_growth 每行需包含路径 path 和整数 delta_bytes")
            if row["delta_bytes"] > 0:
                yield diff.get("id"), row


def growth_view(report, compiled, min_bytes, max_listed):
    entries = []
    for target_id, row in _iter_comparable_growth(report.get("comparisons", [])):
        rule = classify(row["path"], compiled)
        entries.append({
            "target": target_id,
            "path": row["path"],
            "delta_bytes": row["delta_bytes"],
            "before_bytes": row.get("before_bytes"),
            "after_bytes": row.get("after_bytes"),
            "class": rule["class"],
            "decision": decision(rule),
            "reclaimable": decision(rule) == "candidate",
            "risk": rule.get("risk"),
            "reason": rule.get("reason"),
            "recovery": rule.get("recovery"),
        })
    entries.sort(key=lambda item: item["delta_bytes"], reverse=True)
    return entries[:max_listed]


def snapshot_results(report, skipped):
    if report.get("kind") == "scan":
        yield "scan", report
        return
    for measurement in report.get("measurements", []):
        if not isinstance(measurement, dict):
            raise ValueError("measurements 每项必须是对象")
        target = measurement.get("id")
        if measurement.get("status") not in (None, "complete", "COMPLETE"):
            skipped.append({"target": target, "reason": "measurement_incomplete"})
            continue
        try:
            value = measurement["snapshot"]
            if not isinstance(value, str) or not value.strip():
                raise ValueError("invalid snapshot path")
            snapshot = Path(value)
            if not snapshot.is_file():
                raise ValueError("not a file")
            data = json.loads(snapshot.read_text(encoding="utf-8"))
        except (KeyError, OSError, ValueError, TypeError) as exc:
            raise ValueError("snapshot 缺失、不可读取或无法解析") from exc
        yield target, data


def occupancy_view(report, compiled, min_bytes, max_listed, skipped):
    """合并同一时点的完整测量，跨目标消除路径重叠，不推断共享块。"""
    measured = {}
    conflicts = set()
    for target, data in snapshot_results(report, skipped):
        if not isinstance(data, dict) or not isinstance(data.get("results"), list) or not data["results"]:
            raise ValueError("snapshot 缺少扫描结果 results")
        for result in data["results"]:
            if not isinstance(result, dict) or result.get("status") not in ("complete", "partial", "unavailable"):
                raise ValueError("snapshot 缺少有效的扫描状态")
            if (result.get("status") != "complete" or result.get("excluded_mounts")
                    or result.get("error_count") or result.get("budget_exhausted")):
                skipped.append({"target": target, "root": result.get("root"),
                                "reason": "incomplete_or_excluded"})
                continue
            rows = result.get("rows")
            if not isinstance(rows, list) or any(
                    not isinstance(row, dict) or not isinstance(row.get("path"), str)
                    or not row["path"].strip() or type(row.get("allocated_bytes")) is not int
                    or row["allocated_bytes"] < 0 for row in rows):
                raise ValueError("snapshot 扫描行需包含 path 和非负整数 allocated_bytes")
            if not rows:
                skipped.append({"target": target, "root": result.get("root"), "reason": "empty_rows"})
            for row in rows:
                path = str(Path(row["path"]))
                size = row["allocated_bytes"]
                if path in measured and measured[path][0] != size:
                    conflicts.add(path)
                measured[path] = (size, target)

    for path in sorted(conflicts):
        skipped.append({"path": path, "reason": "inconsistent_size"})
    leaves = _deepest_only(measured) - conflicts
    if conflicts:
        # Never promote an aggregate to candidate when all its measured leaves conflict.
        covered = {str(parent) for leaf in leaves for parent in Path(leaf).parents}
        for path in sorted(set(measured) - leaves - conflicts - covered):
            size, target = measured[path]
            skipped.append({"path": path, "target": target, "allocated_bytes": size,
                            "reason": "no_consistent_leaf"})
    buckets = {}
    for path in sorted(leaves):
        size, target = measured[path]
        if size < min_bytes:
            continue
        rule = classify(path, compiled)
        action = decision(rule)
        bucket = buckets.setdefault((rule["class"], action), {
            "class": rule["class"], "decision": action, "reclaimable": action == "candidate",
            "risk": rule.get("risk"), "reason": rule.get("reason"),
            "recovery": rule.get("recovery"), "total_bytes": 0, "paths": [],
        })
        bucket["total_bytes"] += size
        bucket["paths"].append({"path": path, "target": target, "allocated_bytes": size})
    ordered = sorted(buckets.values(), key=lambda b: b["total_bytes"], reverse=True)
    for bucket in ordered:
        bucket["paths"].sort(key=lambda item: item["allocated_bytes"], reverse=True)
        bucket["path_count"] = len(bucket["paths"])
        bucket["paths"] = bucket["paths"][:max_listed]
    return ordered, bool(leaves)


def analyze(report, policy_path=DEFAULT_POLICY):
    if not isinstance(report, dict) or report.get("kind") == "scan-diff":
        raise ValueError("请提供扫描快照或汇总报告，不能直接使用 scan-diff")
    if report.get("kind") != "scan":
        if not isinstance(report.get("measurements"), list) or not report["measurements"]:
            raise ValueError("汇总报告需包含非空 measurements 数组及对应快照")
        if not isinstance(report.get("comparisons"), list):
            raise ValueError("汇总报告需包含 comparisons 数组，无可比历史时传 []")
    policy, compiled = load_policy(policy_path)
    limits = policy["reporting"]
    min_bytes = limits["min_gib"] * GIB
    max_listed = limits["max_listed"]

    skipped = []
    growth = growth_view(report, compiled, min_bytes, max_listed)
    comparable = any(diff["status"] == "COMPARABLE" for diff in report.get("comparisons", []))
    occupancy, has_measurements = occupancy_view(report, compiled, min_bytes, max_listed, skipped)
    reclaimable = [b for b in occupancy if b["reclaimable"]]
    keep = [b for b in occupancy if not b["reclaimable"]]
    available = None
    if report.get("capacity_after"):
        available = round(report["capacity_after"]["available_bytes"] / GIB, 3)
    delta = None
    if report.get("capacity_delta_from_previous_bytes") is not None:
        delta = round(report["capacity_delta_from_previous_bytes"] / GIB, 3)
    return {
        "schema": "disk-insight/cleanup-analysis/1",
        "available_gib": available,
        "capacity_delta_gib": delta,
        "growth_status": "COMPARABLE" if comparable else "INSUFFICIENT_EVIDENCE",
        "occupancy_status": "MEASURED" if has_measurements else "INSUFFICIENT_EVIDENCE",
        "growth_ranking": growth,
        "occupancy_ranking": occupancy,
        "reclaimable_occupancy_gib": round(sum(b["total_bytes"] for b in reclaimable) / GIB, 3) if has_measurements else None,
        "keep_occupancy_gib": round(sum(b["total_bytes"] for b in keep) / GIB, 3) if has_measurements else None,
        "skipped": skipped,
        "review_occupancy_gib": round(sum(b["total_bytes"] for b in keep
                                          if b["decision"] == "review") / GIB, 3) if has_measurements else None,
        "notes": [
            *([] if comparable else ["增长证据不足，缺少可比历史，空排行不能解释为零增长。"]),
            *([] if has_measurements else ["占用证据不足，没有有效测量，不能解释为零占用。"]),
            "growth 回答「哪里在膨胀」，occupancy 回答「哪里堆着可清理的东西」，两者不可混用。",
            "同路径及父子项跨目标去重。只统计达到阈值的完整末级行，未覆盖部分见 skipped。",
            "candidate 仅供优先核实。review 计入 keep，不能再相加。所有分类均不授权删除。",
            "按同卷前后可用空间报告同期净变化。共享块、快照及其他进程可影响结果。",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True, help="disk_probe scan JSON 或监控 report.json")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--out", "--output", dest="out", type=Path,
                        help="输出 JSON 路径（--out 与 --output 等价）")
    args = parser.parse_args()
    try:
        result = analyze(json.loads(args.report.read_text(encoding="utf-8")), args.policy)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        parser.error(f"证据不足，无法生成排行：{exc}")
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        try:
            fd = os.open(args.out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(text)
        except OSError as exc:
            parser.error(str(exc))
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
