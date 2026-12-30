#!/usr/bin/env python3
"""将结构化审查计划批量应用到 DOCX，并生成配套审查报告。"""

from __future__ import annotations

import argparse
import json
import stat
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any, NoReturn

try:
    from defusedxml import minidom
except ImportError:
    print("❌ 缺少依赖: defusedxml\n   请运行: python3 -m pip install -r scripts/requirements.txt", file=sys.stderr)
    raise SystemExit(1)

if __package__ in (None, ""):
    skill_root = Path(__file__).resolve().parents[2]
    if str(skill_root) not in sys.path:
        sys.path.insert(0, str(skill_root))

try:
    from .action_executor import apply_finding, build_comment_text
    from .archive_service import (
        DEFAULT_ARCHIVE_DIR,
        archive_run,
        create_archive_run_dir,
    )
    from ..docx.pack import pack_document
    from ..docx.utilities import NodeLookupError
    from ..docx.document import FindingRollbackError
    from .delivery_gate import (
        REFERENCE_NOTE,
        delivered_plan,
        explicit_intensity,
        gate_enabled,
        gated_findings,
        plan_fingerprint,
        log_summary,
        record_results,
        reference_ids,
        resolve_reference_mode,
        review_identity,
        revised_docx_fingerprint,
        sort_for_delivery,
        word_items,
    )
    from .plan_loader import (
        enrich_plan,
        get_findings,
        get_plan_meta,
        load_plan,
        normalize_edit_policy,
    )
    from ..report.report_docx import write_review_report_docx
    from ..report.integrity import check_delivery_integrity, format_integrity_failure
    from ..report.reporting import render_review_report
    from .review_runtime import (
        ReviewTimeline,
        build_comment_author_display,
        resolve_review_context,
        resolve_reviewer_profile,
    )
    from ..docx.reviewer import ContractReviewer
except ImportError:
    from action_executor import apply_finding, build_comment_text
    from archive_service import DEFAULT_ARCHIVE_DIR, archive_run, create_archive_run_dir
    from scripts.docx.pack import pack_document
    from scripts.docx.utilities import NodeLookupError
    from scripts.docx.document import FindingRollbackError
    from plan_loader import (
        enrich_plan,
        get_findings,
        get_plan_meta,
        load_plan,
        normalize_edit_policy,
    )
    from scripts.report.report_docx import write_review_report_docx
    from scripts.report.integrity import check_delivery_integrity, format_integrity_failure
    from scripts.report.reporting import render_review_report
    from delivery_gate import (
        REFERENCE_NOTE,
        delivered_plan,
        explicit_intensity,
        gate_enabled,
        gated_findings,
        plan_fingerprint,
        log_summary,
        record_results,
        reference_ids,
        resolve_reference_mode,
        review_identity,
        revised_docx_fingerprint,
        sort_for_delivery,
        word_items,
    )
    from review_runtime import (
        ReviewTimeline,
        build_comment_author_display,
        resolve_review_context,
        resolve_reviewer_profile,
    )
    from scripts.docx.reviewer import ContractReviewer


def unpack_docx(input_docx: Path, output_dir: Path) -> None:
    """Safely unpack a DOCX (zip) into output_dir, preventing Zip Slip path traversal.

    Validates every zip member before extraction:
      - Rejects absolute paths (e.g. '/etc/passwd', 'C:\\Windows\\...').
      - Rejects entries whose resolved path would escape output_dir
        (e.g. '../../etc/passwd', '../../.bashrc').
    The contract review use case handles DOCX from untrusted counterparties
    (email/IM forward); this guard prevents zip-slip attacks that would write
    outside the intended temp directory and potentially overwrite user files
    like ~/.bashrc or ~/.ssh/authorized_keys.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    output_resolved = output_dir.resolve()
    with zipfile.ZipFile(input_docx) as zf:
        members = zf.infolist()
        for member in members:
            # Reject absolute paths (POSIX or Windows-style)
            member_name = member.filename
            if member_name.startswith("/") or member_name.startswith("\\") or (
                len(member_name) >= 2 and member_name[1] == ":"
            ):
                raise ValueError(
                    f"Unsafe zip entry (absolute path): {member_name!r}"
                )
            normalized_parts = PurePosixPath(member_name.replace("\\", "/")).parts
            if ".." in normalized_parts:
                raise ValueError(
                    f"Unsafe zip entry (path traversal): {member_name!r}"
                )
            # Resolve the candidate destination and ensure it stays inside output_dir
            candidate = (output_dir / member_name).resolve()
            try:
                candidate.relative_to(output_resolved)
            except ValueError:
                raise ValueError(
                    f"Unsafe zip entry (path traversal): {member_name!r}"
                ) from None
            unix_mode = member.external_attr >> 16
            if stat.S_ISLNK(unix_mode):
                raise ValueError(f"Unsafe zip entry (symbolic link): {member_name!r}")

        # Validate the complete archive before writing any member to disk.
        for member in members:
            zf.extract(member, output_dir)

    xml_files = list(output_dir.rglob("*.xml")) + list(output_dir.rglob("*.rels"))
    for xml_file in xml_files:
        content = xml_file.read_text(encoding="utf-8")
        dom = minidom.parseString(content)
        xml_file.write_bytes(dom.toprettyxml(indent="  ", encoding="ascii"))


def build_execution_summary(
    applied_results: list[dict[str, Any]],
    source_docx: Path,
    plan_path: Path,
    plan_meta: dict[str, Any],
    reviewer_profile: dict[str, Any],
    review_context: dict[str, Any],
    output_docx: Path,
    report_path: Path,
    report_docx_path: Path,
    delivery: dict[str, Any] | None = None,
    delivery_results: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    applied = sum(1 for item in applied_results if item["status"] == "applied")
    failed = sum(1 for item in applied_results if item["status"] == "failed")
    skipped = sum(1 for item in applied_results if item["status"] == "skipped")
    report_only = sum(1 for item in applied_results if item["status"] == "report_only")

    summary = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source_docx": str(source_docx),
        "plan_path": str(plan_path),
        "plan_meta": plan_meta,
        "reviewer_profile": reviewer_profile,
        "review_context": review_context,
        "edit_policy": plan_meta.get("edit_policy"),
        "output_docx": str(output_docx),
        "report_path": str(report_path),
        "report_docx_path": str(report_docx_path),
        "applied": applied,
        "failed": failed,
        "skipped": skipped,
        "report_only": report_only,
        "results": applied_results,
    }
    if delivery is not None:
        summary["delivery"] = log_summary(delivery, delivery_results)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="批量执行审查计划（批注/修订），并生成审查报告"
    )
    parser.add_argument("--input", required=True, help="输入 DOCX 路径")
    parser.add_argument("--plan", required=True, help="审查计划 JSON 路径")
    parser.add_argument("--output", required=True, help="输出 DOCX 路径")
    parser.add_argument("--report", help="输出 Markdown 报告路径")
    parser.add_argument("--report-docx", help="输出 Word 报告路径")
    parser.add_argument("--log", help="输出执行日志 JSON 路径")
    parser.add_argument(
        "--archive-dir",
        default=str(DEFAULT_ARCHIVE_DIR),
        help="归档目录（默认: contract-copilot/archive）",
    )
    parser.add_argument(
        "--no-archive",
        action="store_true",
        help="关闭归档功能（默认开启）",
    )
    parser.add_argument(
        "--archive-no-input",
        action="store_true",
        help="归档时不复制原始输入 DOCX",
    )
    parser.add_argument("--author", help="批注/修订作者；未提供时优先读取本地配置")
    parser.add_argument("--initials", help="批注/修订作者缩写；未提供时按姓名推导")
    parser.add_argument("--organization", help="审查报告署名中的律所/公司名称")
    parser.add_argument("--department", help="审查报告署名中的部门名称（可选）")
    parser.add_argument("--client-name", help="客户名称；未提供时优先读取历史记录或从合同主体推断")
    parser.add_argument("--party-role", help="审查立场：甲方 / 乙方 / 中立 / 其他")
    parser.add_argument(
        "--review-intensity",
        help="审查口径：克制 / 常规 / 强势（影响风险识别与表达强度，不直接决定正文落痕）",
    )
    parser.add_argument(
        "--reference-mode",
        choices=["comment", "list"],
        help="启用交付分拣时，备查清单怎么交付：comment 每条在 Word 原文批注（默认）；list 只列示、不批注",
    )
    parser.add_argument(
        "--no-validate",
        action="store_true",
        help="跳过 DOCX 校验（默认会校验）",
    )
    parser.add_argument(
        "--no-enrich-plan",
        action="store_true",
        help="关闭审查计划策略字段自动补全（默认开启）",
    )
    parser.add_argument(
        "--edit-policy",
        choices=["revise-first", "balanced", "comment-first"],
        default=None,
        help="自动分流策略；与审查口径独立，默认 revise-first（能直接改就优先修订）",
    )
    args = parser.parse_args()

    input_docx = Path(args.input).expanduser().resolve()
    plan_path = Path(args.plan).expanduser().resolve()
    output_docx = Path(args.output).expanduser().resolve()
    archive_dir = Path(args.archive_dir).expanduser().resolve()

    if not input_docx.exists():
        raise FileNotFoundError(f"输入 DOCX 不存在: {input_docx}")
    if not plan_path.exists():
        raise FileNotFoundError(f"审查计划文件不存在: {plan_path}")

    plan = load_plan(plan_path)
    plan_meta = get_plan_meta(plan)
    summary = plan.get("summary") if isinstance(plan.get("summary"), dict) else {}
    def reject(exc: ValueError) -> NoReturn:
        print(f"交付分拣未通过，没有生成交付物：{exc}", file=sys.stderr)
        raise SystemExit(2)

    identity = None
    intensity = args.review_intensity
    try:
        enabled = gate_enabled(plan)
        if enabled:
            identity = review_identity(plan, party_role=args.party_role, client_name=args.client_name)
            intensity = explicit_intensity(plan_meta, args.review_intensity)
    except ValueError as exc:
        reject(exc)
    review_context = resolve_review_context(
        input_docx=input_docx,
        plan_meta=plan_meta,
        summary=summary,
        client_name=(identity["client_name"] or "未提及/待补充") if identity else args.client_name,
        party_role=identity["party_role"] if identity else args.party_role,
        review_intensity=intensity,
        edit_policy=args.edit_policy,
    )
    edit_policy = normalize_edit_policy(
        args.edit_policy or plan_meta.get("edit_policy") or review_context.get("edit_policy"),
        default=str(review_context.get("edit_policy") or "revise-first"),
    )
    try:
        if enabled:
            fingerprint = plan_fingerprint(plan)
            # 先核对写计划的人交来的原始审查项，再做任何补全或分流；不合格就停在这里，不生成交付物
            sort_for_delivery(
                plan,
                gated_findings(plan),
                intensity=str(review_context["review_intensity"] or ""),
                reference_mode=resolve_reference_mode(args.reference_mode, plan_meta.get("reference_mode")),
            )
    except ValueError as exc:
        reject(exc)
    if not args.no_enrich_plan:
        plan = enrich_plan(plan, edit_policy=edit_policy)
    findings = gated_findings(plan) if enabled else get_findings(plan)
    plan_meta = get_plan_meta(plan)
    plan_meta["client_name"] = review_context["client_name"]
    plan_meta["party_role"] = review_context["party_role"]
    plan_meta["review_intensity"] = review_context["review_intensity"]
    plan_meta["edit_policy"] = edit_policy
    reviewer_profile = resolve_reviewer_profile(
        args.author,
        args.initials,
        args.organization,
        args.department,
    )
    if enabled:
        for field, key in (("reviewer", "author"), ("reviewer_organization", "organization"), ("reviewer_department", "department")):
            planned = str(plan_meta.get(field) or "").strip()
            actual = str(reviewer_profile.get(key) or "").strip()
            if planned and planned != actual:
                reject(ValueError(f"计划中的 {field} 与实际执行身份不一致，请核实后重新执行"))
    author = str(reviewer_profile["author"])
    comment_author = build_comment_author_display(reviewer_profile)
    initials = str(reviewer_profile["initials"])
    plan_meta["reviewer"] = author
    plan_meta["reviewer_organization"] = str(
        reviewer_profile.get("organization") or ""
    )
    plan_meta["reviewer_department"] = str(
        reviewer_profile.get("department") or ""
    )
    plan["meta"] = plan_meta
    # 启用交付分拣时先分堆：只有正文条目、备查（批注）条目和带更正动作的形式问题会写进 Word，报告渲染用同一份分拣结果
    delivery = None
    commented_ids: set[str] = set()
    correction_ids: set[str] = set()
    if enabled:
        try:
            # 补全后的条目再分拣一次，供执行和报告使用；备查清单的交付方式到这里才看本地审查人配置
            reference_mode = resolve_reference_mode(
                args.reference_mode,
                plan_meta.get("reference_mode"),
                reviewer_profile.get("reference_mode"),
            )
            delivery = sort_for_delivery(
                plan,
                findings,
                intensity=str(review_context["review_intensity"] or ""),
                reference_mode=reference_mode,
            )
        except ValueError as exc:
            reject(exc)
    if delivery is not None:
        delivery["plan_fingerprint"] = fingerprint
        commented_ids = reference_ids(delivery)
        correction_ids = set(delivery["formal_edits"])
        plan_meta["delivery"] = log_summary(delivery)
    to_apply = word_items(delivery) if delivery else findings
    archive_path = None
    if not args.no_archive:
        archive_path = create_archive_run_dir(
            archive_dir=archive_dir,
            plan_meta=plan_meta,
            output_docx=output_docx,
        )
    report_path = (
        Path(args.report).expanduser().resolve()
        if args.report
        else (
            archive_path / f"{output_docx.stem}_审查报告.md"
            if archive_path
            else output_docx.with_name(f"{output_docx.stem}_审查报告.md")
        )
    )
    report_docx_path = (
        Path(args.report_docx).expanduser().resolve()
        if args.report_docx
        else output_docx.with_name(f"{output_docx.stem}_审查报告.docx")
    )
    log_path = (
        Path(args.log).expanduser().resolve()
        if args.log
        else (
            archive_path / f"{output_docx.stem}_执行日志.json"
            if archive_path
            else output_docx.with_name(f"{output_docx.stem}_执行日志.json")
        )
    )
    review_timeline = ReviewTimeline(
        gap_min_minutes=int(reviewer_profile["time_gap_min_minutes"]),
        gap_max_minutes=int(reviewer_profile["time_gap_max_minutes"]),
    )

    output_docx.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_docx_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    applied_results: list[dict[str, Any]] = []
    # 备查条目的原件：批注文字要用它里面保留的推荐措辞，执行器拿到的则是去掉改文字段的副本
    originals = (
        {str(item["id"]): item for group in delivery["groups"].values() for item in group} if delivery else {}
    )

    with tempfile.TemporaryDirectory(prefix="contract-review-") as temp_dir:
        unpacked_path = Path(temp_dir) / "unpacked"
        unpack_docx(input_docx, unpacked_path)

        reviewer = ContractReviewer(
            unpacked_dir=unpacked_path,
            author=comment_author,
            initials=initials,
        )

        for index, finding in enumerate(to_apply, start=1):
            if not isinstance(finding, dict):
                applied_results.append(
                    {
                        "id": f"R{index:03d}",
                        "action": "none",
                        "status": "failed",
                        "message": "finding 不是对象",
                    }
                )
                continue

            finding = dict(finding)
            if delivery is None:
                # 旧流程：没有 id 的审查项按顺序补一个。计划里自带的 reference_note 等内部字段一律不读
                finding.setdefault("id", f"R{index:03d}")
            item_id = str(finding.get("id"))
            is_reference = item_id in commented_ids
            is_correction = item_id in correction_ids
            if is_reference:
                # 备查条目只批注：写明它是备查建议。推荐措辞只进批注文字，不作为改文内容
                original = originals.get(item_id) or finding
                body = str(original.get("comment") or "").strip() or build_comment_text(original)
                finding["comment"] = REFERENCE_NOTE + "\n" + body

            try:
                reviewer.set_operation_timestamp(review_timeline.start_finding())
                if enabled:
                    with reviewer.doc.atomic_finding():
                        result = apply_finding(reviewer, finding, edit_policy=edit_policy)
                else:
                    result = apply_finding(reviewer, finding, edit_policy=edit_policy)
            except FindingRollbackError:
                raise  # 无法保证文档状态时，不能继续交付
            except NodeLookupError as exc:
                if is_reference:
                    # 只有定位失败是安全的：出错时文档还没动。这条仍在意见书的备查清单里，只是不在 Word 留痕
                    result = {
                        "id": item_id,
                        "action": "comment",
                        "status": "report_only",
                        "message": f"备查条目未能在原文批注（{exc}），仅列入意见书备查清单",
                        "downgraded": True,
                        "downgrade_reason": "原文位置没找到，改为只列示",
                    }
                elif is_correction:
                    # 形式问题的更正定位不到原文：同样是文档还没动的时候出的错。这一处留在合并项里，
                    # 标明没有更正、请手工更正，不算失败项
                    result = {
                        "id": item_id,
                        "action": finding.get("action"),
                        "status": "report_only",
                        "message": f"形式问题的更正没有在原文定位到（{exc}），未在 Word 里更正，请手工更正",
                        "downgraded": True,
                        "downgrade_reason": "原文位置没找到，没有更正",
                    }
                else:
                    result = {
                        "id": item_id,
                        "action": finding.get("action"),
                        "status": "failed",
                        "message": str(exc),
                    }
            except Exception as exc:
                # 写入过程中出的错不能当作安全降级：这一条按失败处理，文档由写入方回滚
                result = {
                    "id": item_id,
                    "action": finding.get("action"),
                    "status": "failed",
                    "message": f"{type(exc).__name__}: {exc}",
                }
            finally:
                reviewer.clear_operation_timestamp()
                review_timeline.complete_finding()
            applied_results.append(result)

        if delivery is not None:
            record_results(delivery, applied_results)
            plan_meta["delivery"] = log_summary(delivery, applied_results)

        execution_summary = build_execution_summary(
            applied_results=applied_results,
            source_docx=input_docx,
            plan_path=plan_path,
            plan_meta=plan_meta,
            reviewer_profile=reviewer_profile,
            review_context=review_context,
            output_docx=output_docx,
            report_path=report_path,
            report_docx_path=report_docx_path,
            delivery=delivery,
            delivery_results=applied_results if delivery is not None else None,
        )
        report_content = render_review_report(plan=plan, execution=execution_summary, delivery=delivery)
        # 启用交付分拣时只核对进了正文的条目
        integrity = check_delivery_integrity(
            delivered_plan(plan, delivery) if delivery else plan,
            report_content,
        )
        if not integrity["passed"]:
            print(format_integrity_failure(integrity), file=sys.stderr)
            raise SystemExit(1)

        reviewer.save(validate=not args.no_validate)
        packed = pack_document(unpacked_path, output_docx, validate=not args.no_validate)
        if not packed:
            raise ValueError("DOCX 打包校验失败，请检查计划中的 XML 变更")
        if delivery is not None:
            execution_summary["delivery"]["revised_docx_sha256"] = revised_docx_fingerprint(output_docx)

    report_path.write_text(report_content, encoding="utf-8")
    write_review_report_docx(
        markdown_content=report_content,
        output_path=report_docx_path,
        title=(
            f"{plan_meta.get('contract_name')}审查意见书"
            if plan_meta.get("contract_name")
            else "合同审查意见书"
        ),
        author=author,
        generated_at=execution_summary["generated_at"][:16],
        validate=not args.no_validate,
    )
    log_path.write_text(
        json.dumps(execution_summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    if archive_path:
        archive_path = archive_run(
            archive_dir=archive_dir,
            input_docx=input_docx,
            plan_path=plan_path,
            output_docx=output_docx,
            report_path=report_path,
            report_docx_path=report_docx_path,
            log_path=log_path,
            execution_summary=execution_summary,
            include_input=not args.archive_no_input,
            run_dir=archive_path,
        )

    print(f"输出 DOCX: {output_docx}")
    print(f"输出报告 DOCX: {report_docx_path}")
    if args.report or args.no_archive:
        print(f"输出报告: {report_path}")
    if args.log or args.no_archive:
        print(f"执行日志: {log_path}")
    if archive_path:
        print(f"归档目录: {archive_path}")
    print(
        "审查上下文: "
        f"客户={review_context['client_name']}，"
        f"立场={review_context['party_role']}，"
        f"口径={review_context['review_intensity']}"
    )
    print(
        "执行统计: "
        f"成功={execution_summary['applied']}，"
        f"失败={execution_summary['failed']}，"
        f"跳过={execution_summary['skipped']}，"
        f"仅意见书={execution_summary['report_only']}"
    )
    if delivery:
        counts = execution_summary["delivery"]["counts"]
        signals = delivery["signals"]
        print(
            "交付分拣: "
            f"正文={counts['body']}，备查={counts['reference_comment'] + counts['reference_list']}"
            f"（其中批注={counts['reference_comment']}），待补材料={counts['materials']}，"
            f"形式问题合并={counts['formal_merged']}，未交付={counts['withheld']}"
        )
        if signals["need_miss_recheck"]:
            print(
                f"漏报复核: 正文条数低于预计区间下限（{signals['expected_low']} 条），"
                "已按 meta.miss_recheck 记录的复核结论放行"
            )
        if signals["high_density"]:
            print(
                f"密度提示: 正文条数高于预计区间上限（{signals['expected_high']} 条），"
                "本合同的问题多于同类；未删减任何条目"
            )
        if signals["own_template_adverse_terms"]:
            print(
                "模板提示: 本合同是我方模板，正文里有 "
                f"{signals['own_template_adverse_terms']} 条对我方不利的条款，请复核是否确属问题"
            )
    if execution_summary["failed"] > 0:
        if archive_path:
            print("存在失败项，请检查归档目录中的执行日志与审查报告。", file=sys.stderr)
        else:
            print("存在失败项，请检查执行日志与审查报告。", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
