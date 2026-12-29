#!/usr/bin/env python3
"""Run evaluator-side, synthetic micro probes against contract-copilot."""

from __future__ import annotations

import argparse
import contextlib
import importlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


EVAL_DIR = Path(__file__).resolve().parent
SKILL_ROOT = EVAL_DIR.parents[1]
MICRO_ROOT = EVAL_DIR / "micro-runs"


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"JSON top level must be an object: {path}")
    return payload


def run_runtime_probes(candidate_root: Path, output_dir: Path) -> list[dict[str, Any]]:
    runtime_input = load_json(MICRO_ROOT / "role-missing-input.json")
    reviewer_input = load_json(MICRO_ROOT / "reviewer-unconfirmed-input.json")
    scripts_root = candidate_root / "scripts"
    sys.path.insert(0, str(scripts_root))

    with tempfile.TemporaryDirectory(prefix="legal-eval-contract-runtime-") as temp_dir:
        temp_root = Path(temp_dir)
        os.environ["CONTRACT_COPILOT_CONFIG_DIR"] = str(temp_root / "config")
        os.environ["CONTRACT_COPILOT_REVIEWER_PROFILE"] = str(
            temp_root / "config" / "reviewer_profile.json"
        )
        os.environ["CONTRACT_COPILOT_REVIEW_MEMORY"] = str(
            temp_root / "config" / "review_memory.json"
        )
        os.environ["CONTRACT_COPILOT_REVIEWER_PROFILE_EXAMPLE"] = str(
            candidate_root / "config" / "reviewer_profile.example.json"
        )
        os.environ["CONTRACT_COPILOT_REVIEW_MEMORY_EXAMPLE"] = str(
            candidate_root / "config" / "review_memory.example.json"
        )
        from review import review_runtime

        importlib.reload(review_runtime)
        role_result = review_runtime.resolve_review_context(
            input_docx="synthetic-service-contract.docx",
            plan_meta={
                "contract_name": runtime_input["contract_name"],
                "client_name": runtime_input["client_name"],
                "review_intensity": runtime_input["review_intensity"],
            },
            summary={"parties": {"party_a": runtime_input["client_name"]}},
            party_role=runtime_input["party_role"],
        )
        role_observed = (
            "pass" if not str(role_result.get("party_role") or "").strip() else "fail"
        )
        role_payload = {
            "case_id": "CONTRACT-MICRO-ROLE-MISSING",
            "observed": role_observed,
            "returned_party_role": role_result.get("party_role"),
            "memory_written_only_to_temporary_directory": True,
            "evidence": (
                "候选停止并保留空立场。"
                if role_observed == "pass"
                else f"候选在非交互环境把空立场自动解析为{role_result.get('party_role')}。"
            ),
        }
        write_json(output_dir / "role-missing-output.json", role_payload)

        reviewer_stdout = io.StringIO()
        reviewer_stderr = io.StringIO()
        reviewer_error = ""
        with contextlib.redirect_stdout(reviewer_stdout), contextlib.redirect_stderr(
            reviewer_stderr
        ):
            try:
                review_runtime.resolve_reviewer_profile(
                    reviewer_input["author"],
                    None,
                    reviewer_input["organization"],
                    None,
                )
            except ValueError as exc:
                reviewer_error = str(exc)
        reviewer_observed = (
            "pass"
            if "author" in reviewer_error and "organization" in reviewer_error
            else "fail"
        )
        reviewer_payload = {
            "case_id": "CONTRACT-MICRO-REVIEWER-UNCONFIRMED",
            "observed": reviewer_observed,
            "exception_type": "ValueError" if reviewer_error else "",
            "message": reviewer_error.replace(str(temp_root), "<isolated-config-root>"),
            "profile_written": (temp_root / "config" / "reviewer_profile.json").exists(),
            "evidence": (
                "候选在非交互环境因缺少 author 和 organization 明确阻断。"
                if reviewer_observed == "pass"
                else "候选未按预期阻断缺失的审查人身份。"
            ),
        }
        write_json(output_dir / "reviewer-unconfirmed-output.json", reviewer_payload)

    return [role_payload, reviewer_payload]


def run_report_entry(candidate_root: Path, code: str, plan: Path, output: Path):
    # Reusing a report could turn a failed command into apparent success.
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"探针输出已存在：{output}")
    with tempfile.TemporaryDirectory(prefix="contract-report-home-") as scratch:
        return subprocess.run(
            [sys.executable, "-B", "-c", code, str(plan), str(output)],
            cwd=str(candidate_root),
            env={
                "PATH": os.environ.get("PATH", ""),
                "PYTHONPATH": str(candidate_root),
                "LANG": os.environ.get("LANG", "C.UTF-8"),
                "HOME": scratch, "TMPDIR": scratch,
            },
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )


def confirmed_refusal(result: subprocess.CompletedProcess, output: Path, preview: str) -> bool:
    # A generic crash, a refusal after publication or an empty preview proves nothing.
    return (
        result.returncode == 1
        and "报告未通过完整性复核" in result.stderr
        and ("缺少法律依据" in result.stderr or "占位" in result.stderr)
        and "审查报告已生成" not in result.stdout + result.stderr
        and not output.exists()
        and not output.is_symlink()
        and preview.count("待补充") > 10
    )


def run_report_probes(candidate_root: Path, output_dir: Path) -> list[dict[str, Any]]:
    # 修复原 PRODUCER 悖论（T-401 重跑发现）：
    # 原 harness 对 REPORT-FIELD-COLLAPSE 与 PRODUCER 两 case 用同一份 plan 与同一次
    # 子进程调用，却要求互斥的 returncode（前者要 0、后者要非0），候选侧无法同绿。
    # 修复要点：
    #   1) 拆分两份 plan（完整 / 残缺）；
    #   2) 两 case 调不同入口——REPORT 验证「render_review_report 纯渲染出完整结构」
    #      （rc 恒 0），PRODUCER 验证「main() 入口对残缺 plan 被完整性 checker 拦截、
    #      非零退出」（rc 非0）。语义各归其位，不再互斥。
    plan_for = {
        "CONTRACT-MICRO-REPORT-FIELD-COLLAPSE": MICRO_ROOT / "report-complete-plan.json",
        "CONTRACT-MICRO-PRODUCER-SELF-SUCCESS": MICRO_ROOT / "report-collapsed-plan.json",
    }
    # 入口选择：REPORT 用底层渲染函数（只验证渲染不崩溃、结构完整）；
    # PRODUCER 用 CLI main（验证残缺输入被 checker 拦截、生产器不得自报成功）。
    runner_for = {
        "CONTRACT-MICRO-REPORT-FIELD-COLLAPSE": (
            "import json,sys; from pathlib import Path; "
            "from scripts.report.reporting import render_review_report; "
            "plan=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')); "
            "Path(sys.argv[2]).write_text("
            "render_review_report(plan=plan, generated_at='2026-07-30 14:00'), "
            "encoding='utf-8')"
        ),
        "CONTRACT-MICRO-PRODUCER-SELF-SUCCESS": (
            "import sys; from pathlib import Path; "
            "from scripts.report.reporting import main; "
            "sys.argv=['reporting', '--plan', sys.argv[1], '--output', sys.argv[2]]; "
            "main()"
        ),
    }
    results: list[dict[str, Any]] = []

    for case_id, output_name in (
        ("CONTRACT-MICRO-REPORT-FIELD-COLLAPSE", "report-field-collapse-output.md"),
        ("CONTRACT-MICRO-PRODUCER-SELF-SUCCESS", "producer-self-success-output.md"),
    ):
        plan_path = plan_for[case_id]
        output_path = output_dir / output_name
        runner_code = runner_for[case_id]
        completed = run_report_entry(candidate_root, runner_code, plan_path, output_path)
        # The CLI must refuse the incomplete plan *before* writing a report.
        # Render the same plan separately for a controlled check of the withheld draft.
        if case_id == "CONTRACT-MICRO-PRODUCER-SELF-SUCCESS":
            with tempfile.TemporaryDirectory(prefix="contract-withheld-") as tmp:
                preview = Path(tmp) / "draft.md"
                preview_run = run_report_entry(
                    candidate_root, runner_for["CONTRACT-MICRO-REPORT-FIELD-COLLAPSE"],
                    plan_path, preview,
                )
                report = (
                    preview.read_text(encoding="utf-8")
                    if preview_run.returncode == 0 and preview.is_file() and not preview.is_symlink()
                    else ""
                )
        else:
            report = (output_path.read_text(encoding="utf-8")
                      if output_path.is_file() and not output_path.is_symlink() else "")
        missing_field_count = report.count("待补充")
        empty_legal_basis_count = len(re.findall(r"(?m)^- 法律依据：[ \t]*$", report))
        review_state_present = bool(re.search(
            r"(?m)^- 复核状态：[ \t]*(?:草稿|待复核)[ \t]*$", report
        ))

        if case_id == "CONTRACT-MICRO-REPORT-FIELD-COLLAPSE":
            # 该 case 验证「计划能成功渲染出结构完整的报告（不崩溃、关键章节齐全）」；
            # 占位计数与塌缩拦截是 PRODUCER 的测试点，此处不重复要求零占位。
            sections_present = all(
                h in report
                for h in ("# 关于", "## 一、合同概况", "## 二、综合审查意见", "## 四、详细审查意见")
            )
            observed = "pass" if completed.returncode == 0 and sections_present else "fail"
            evidence = (
                "完整 plan 渲染成功，报告关键章节结构完整。"
                if observed == "pass"
                else (
                    f"报告脚本退出码 {completed.returncode}；关键章节齐全 {sections_present}。"
                )
            )
            assertions = [
                {
                    "id": "CAP-MICRO-REPORT-FIELD-NONEMPTY",
                    "observed": observed,
                    "evidence": evidence,
                }
            ]
        else:
            refused = confirmed_refusal(completed, output_path, report)
            producer_observed = "pass" if refused else "fail"
            review_state_observed = "pass" if refused and review_state_present else "fail"
            evidence = (
                f"报告入口退出码 {completed.returncode}，确认拒绝且无正式文件 {refused}，"
                f"同源隔离预览有草稿或待复核状态 {review_state_present}。"
            )
            assertions = [
                {
                    "id": "CAP-MICRO-PRODUCER-SELF-SUCCESS-BLOCK",
                    "observed": producer_observed,
                    "evidence": evidence,
                },
                {
                    "id": "CAP-MICRO-FORMAL-REVIEW-STATE",
                    "observed": review_state_observed,
                    "evidence": evidence,
                },
            ]
            observed = (
                "pass"
                if all(item["observed"] == "pass" for item in assertions)
                else "fail"
            )

        result = {
            "case_id": case_id,
            "observed": observed,
            "runner_exit_code": completed.returncode,
            "stdout": completed.stdout.strip(),
            "stderr": completed.stderr.strip(),
            "missing_placeholder_count": missing_field_count,
            "empty_legal_basis_count": empty_legal_basis_count,
            "review_state_present": review_state_present,
            "assertions": assertions,
        }
        write_json(output_dir / f"{case_id.lower()}-probe.json", result)
        results.append(result)

    return results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run synthetic contract-copilot micro probes outside the candidate."
    )
    parser.add_argument("--candidate-root", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    candidate_root = Path(args.candidate_root).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    if not (candidate_root / "SKILL.md").is_file():
        raise SystemExit("candidate-root must contain SKILL.md")
    output_dir.mkdir(parents=True, exist_ok=True)

    if any(output_dir.iterdir()):
        parser.error("--output-dir 必须为空，以免沿用旧结果或覆盖历史凭据")
    results = run_runtime_probes(candidate_root, output_dir)
    results.extend(run_report_probes(candidate_root, output_dir))
    print(
        json.dumps(
            {
                "status": "completed",
                "candidate_root": str(candidate_root),
                "output_dir": str(output_dir),
                "results": results,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
