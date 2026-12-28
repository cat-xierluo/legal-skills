#!/usr/bin/env python3
"""项目级状态隔离的静态合同测试。"""

from __future__ import annotations

import os
import multiprocessing
import sys
import tempfile
from datetime import date
from pathlib import Path

import yaml


SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import lawyer_ip_state as state  # noqa: E402


PLANNER_ASSETS = SCRIPT_DIR.parent / "assets"
POSITION_ASSETS = SCRIPT_DIR.parent.parent / "lawyer-ip-position" / "assets"


def _upsert_worker(project: str, job_id: str, barrier) -> None:
    barrier.wait()
    state.upsert_plan(
        project,
        job_id,
        f"- content_job_id: {job_id}\n  platform: xhs-card\n",
    )


def seed_position(project: Path, stance: str) -> Path:
    state_dir = project / "lawyer-ip" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    text = (POSITION_ASSETS / "position.template.yaml").read_text(encoding="utf-8")
    text = text.replace(
        'project: "<待填写：项目名称或标识>"',
        f'project: "{project.name}"',
    )
    text = text.replace(
        'stance: "待确认"',
        f'stance: "{stance}"',
    )
    target = state_dir / "position.yaml"
    target.write_text(text, encoding="utf-8")
    return target


def check_snapshots(root: Path) -> None:
    """只用空白模板和临时项目。每个拒收样本都使用尚未占用的编号。"""
    project = root / "alpha"
    position = seed_position(project, "公司方")
    other = seed_position(root / "beta", "公司方")
    board = position.parent / state.BOARD_NAME
    board.write_text("project: alpha\nplans: []\n", encoding="utf-8")
    profile = yaml.safe_load(position.read_text(encoding="utf-8"))
    profile["version"] = "2032-01-02"
    profile["target_audience"]["primary"] = "演练组"
    position.write_text(yaml.safe_dump(profile, allow_unicode=True), encoding="utf-8")
    snapshot = dict(project="alpha", source=str(position), version=profile["version"],
                    audience="演练组", stance="公司方")
    ready = dict(status="planning_ready", position_snapshot=snapshot)

    def append(job: str, fields: dict) -> None:
        plan = dict(content_job_id=job, **fields)
        state.upsert_plan(project, job, yaml.safe_dump([plan], allow_unicode=True))

    def reject(fields: dict, reason: str) -> None:
        before = board.read_bytes()
        try:
            append("unused", fields)
        except state.StateError as exc:
            if reason not in str(exc):
                raise AssertionError(f"拒绝原因应含 {reason}，实际为 {exc}") from exc
        else:
            raise AssertionError(f"未阻断 {reason}")
        if board.read_bytes() != before:
            raise AssertionError("拒收后看板发生变化")

    append("ready", ready)
    relative = dict(snapshot, source="lawyer-ip/state/position.yaml")
    append("relative", dict(ready, position_snapshot=relative))
    append("partial", {"position_snapshot": {"source": str(position), "project": "alpha"}})
    if state.existing_job_ids(board.read_text(encoding="utf-8")) != ["ready", "relative", "partial"]:
        raise AssertionError("同项目合法快照未逐条追加")

    reject({"status": "planning_ready"}, "position_snapshot")
    reject({"position_snapshot": None}, "position_snapshot")
    reject(dict(ready, project="beta"), "project")
    reject({"position_snapshot": dict(snapshot, source=str(other))}, "source")
    for key, value in (
        ("source", str(other)), ("source", "../beta/lawyer-ip/state/position.yaml"),
        ("source", "position.example.yaml"), ("project", "beta"), ("version", "old"),
        ("audience", "  "), ("audience", "<待律师确认>"), ("stance", "中立"),
    ):
        reject(dict(ready, position_snapshot=dict(snapshot, **{key: value})), key)
    for key in snapshot:
        partial = snapshot.copy()
        del partial[key]
        reject(dict(ready, position_snapshot=partial), key)

    position.write_text("project: beta\n", encoding="utf-8")
    reject(ready, "项目标识")
    position.unlink()
    reject(ready, "position.yaml")
    position.symlink_to(other)
    reject(ready, "position.yaml")
    position.unlink()
    for stance in ("<劳动者方|公司方|中立；待确认>", "待确认"):
        profile["target_audience"]["stance"] = stance
        position.write_text(yaml.safe_dump(profile, allow_unicode=True), encoding="utf-8")
        reject(dict(ready, position_snapshot=dict(snapshot, stance=stance)), "stance")
    append("pending", {"position_snapshot": dict(snapshot, stance="待确认")})

    # 补齐定位后复用此前被拒收的编号。未加引号的日期与同值文本应兼容。
    profile["target_audience"]["stance"] = "公司方"
    profile["version"] = date.fromisoformat(snapshot["version"])
    position.write_text(yaml.safe_dump(profile, allow_unicode=True), encoding="utf-8")
    append("unused", ready)
    reject(ready, "已存在")
    if state.existing_job_ids(board.read_text(encoding="utf-8"))[-2:] != ["pending", "unused"]:
        raise AssertionError("未保留待确认草稿或补正后的计划")


def run() -> int:
    failures = 0

    for name in ("position.yaml", "planning-board.yaml"):
        for directory in (PLANNER_ASSETS, POSITION_ASSETS):
            if (directory / name).exists():
                print(f"[FAIL] 安装目录仍有 live 状态文件：{directory / name}", file=sys.stderr)
                failures += 1

    for name in ("position.template.yaml", "planning-board.template.yaml"):
        directory = POSITION_ASSETS if name.startswith("position") else PLANNER_ASSETS
        if "空白模板" not in (directory / name).read_text(encoding="utf-8"):
            print(f"[FAIL] 缺少空白模板标识：{directory / name}", file=sys.stderr)
            failures += 1

    for name in ("position.example.yaml", "planning-board.example.yaml"):
        directory = POSITION_ASSETS if name.startswith("position") else PLANNER_ASSETS
        if "示例" not in (directory / name).read_text(encoding="utf-8"):
            print(f"[FAIL] 示例文件未标注示例：{directory / name}", file=sys.stderr)
            failures += 1

    with tempfile.TemporaryDirectory(prefix="lawyer-ip-state-") as temp:
        root = Path(temp)
        check_snapshots(root)
        project_a = root / "project-a"
        project_b = root / "project-b"
        project_c = root / "project-c"
        for project in (project_a, project_b, project_c):
            project.mkdir()
        install = root / "install"
        install.mkdir()
        for name in ("planning-board.template.yaml", "planning-board.example.yaml"):
            (install / name).write_bytes((PLANNER_ASSETS / name).read_bytes())
        before = {path: path.read_bytes() for path in install.rglob("*") if path.is_file()}

        state_a = state.initialize_board(project_a, install)
        state_b = state.initialize_board(project_b, install)

        os.chmod(install, 0o555)
        try:
            state.initialize_board(project_c, install)
        finally:
            os.chmod(install, 0o755)
        after = {path: path.read_bytes() for path in install.rglob("*") if path.is_file()}
        if before != after:
            print("[FAIL] 初始化修改了只读安装目录", file=sys.stderr)
            failures += 1

        position_a = seed_position(project_a, "公司方")
        position_b = seed_position(project_b, "劳动者方")
        text_a = position_a.read_text(encoding="utf-8")
        text_b = position_b.read_text(encoding="utf-8")
        if 'stance: "公司方"' not in text_a or 'stance: "劳动者方"' in text_a:
            print("[FAIL] 项目 A 定位被项目 B 污染", file=sys.stderr)
            failures += 1
        if 'stance: "劳动者方"' not in text_b or 'stance: "公司方"' in text_b:
            print("[FAIL] 项目 B 定位被项目 A 污染", file=sys.stderr)
            failures += 1

        board_a = state_a / state.BOARD_NAME
        board_b = state_b / state.BOARD_NAME
        board_text = (
            'version: "1"\n'
            'project: "x"\n'
            "owner_skill: lawyer-ip-planner\n"
            'position_source: "<项目>/lawyer-ip/state/position.yaml"\n'
            "plans:\n"
            "  - content_job_id: job-001\n"
        )
        state.atomic_write_text(board_a, board_text)
        state.atomic_write_text(board_b, board_text)

        try:
            state.assert_unique_job_id(board_a, "job-001")
            print("[FAIL] 重复 content_job_id 未被阻断", file=sys.stderr)
            failures += 1
        except state.StateError:
            pass
        try:
            state.assert_unique_job_id(board_a, "job-002")
            state.assert_unique_job_id(board_b, "job-002")
        except state.StateError as exc:
            print(f"[FAIL] 唯一 content_job_id 被误拒：{exc}", file=sys.stderr)
            failures += 1

        leftovers = [path.name for path in state_a.iterdir() if path.name.endswith(".tmp")]
        if leftovers:
            print(f"[FAIL] 原子写入残留临时文件：{leftovers}", file=sys.stderr)
            failures += 1
        if not (state_a / (state.BOARD_NAME + ".lock")).exists():
            print("[FAIL] 缺少 planning-board.yaml.lock", file=sys.stderr)
            failures += 1

        if state.existing_job_ids(
            "plans:\n  - {content_job_id: job-x, platform: xhs}\n"
        ) != ["job-x"]:
            print("[FAIL] 内联映射 content_job_id 未识别", file=sys.stderr)
            failures += 1

        project_d = root / "project-d"
        project_d.mkdir()
        state_d = state.initialize_board(project_d, install)
        board_d = state_d / state.BOARD_NAME
        board_d.write_text(
            board_d.read_text(encoding="utf-8").replace(
                'project: "<待填写：项目名称或标识>"',
                'project: "project-d"',
            ),
            encoding="utf-8",
        )
        ctx = multiprocessing.get_context("spawn")
        barrier = ctx.Barrier(2)
        processes = [
            ctx.Process(target=_upsert_worker, args=(str(project_d), job_id, barrier))
            for job_id in ("job-a", "job-b")
        ]
        for process in processes:
            process.start()
        for process in processes:
            process.join(timeout=20)
        if any(process.exitcode != 0 for process in processes):
            print(
                f"[FAIL] 并发写入进程失败：{[process.exitcode for process in processes]}",
                file=sys.stderr,
            )
            failures += 1
        ids = sorted(state.existing_job_ids(board_d.read_text(encoding="utf-8")))
        if ids != ["job-a", "job-b"]:
            print(f"[FAIL] 并发写入丢失或重复计划：{ids}", file=sys.stderr)
            failures += 1

        project_e = root / "project-e"
        project_e.mkdir()
        state_e = state.initialize_board(project_e, install)
        board_e = state_e / state.BOARD_NAME
        try:
            state.upsert_plan(project_e, "job-e", "- content_job_id: job-e\n")
            print("[FAIL] 未填写 project 仍允许写入", file=sys.stderr)
            failures += 1
        except state.StateError:
            pass
        board_e.write_text(
            board_e.read_text(encoding="utf-8").replace(
                'project: "<待填写：项目名称或标识>"',
                'project: "project-e"',
            ),
            encoding="utf-8",
        )
        state.upsert_plan(project_e, "job-e", "- content_job_id: job-e\n")
        if "job-e" not in state.existing_job_ids(board_e.read_text(encoding="utf-8")):
            print("[FAIL] upsert_plan 未追加计划", file=sys.stderr)
            failures += 1
        try:
            state.upsert_plan(project_e, "job-e", "- content_job_id: job-e\n")
            print("[FAIL] 重复计划未被 upsert_plan 阻断", file=sys.stderr)
            failures += 1
        except state.StateError:
            pass

        before = board_e.read_bytes()
        rejected = [
            ("job-other", "- content_job_id: job-e", "须与"),
            ("job-e", "- content_job_id: job-e", "已存在"),
            ("job-new", "- content_job_id: job-new\n- content_job_id: job-other", "仅含一条"),
            ("job-new", "- platform: xhs-card", "非空字符串"),
            ("job-new", "- content_job_id: job-other\n  content_job_id: job-new", "重复的 YAML 字段"),
        ]
        for job_id, plan, expected_error in rejected:
            try:
                state.upsert_plan(project_e, job_id, plan)
            except state.StateError as exc:
                if expected_error not in str(exc):
                    print(f"[FAIL] 拒绝原因不符：{exc}", file=sys.stderr)
                    failures += 1
            else:
                print(f"[FAIL] 未阻断无效计划：{plan}", file=sys.stderr)
                failures += 1
            if board_e.read_bytes() != before:
                print("[FAIL] 拒绝后看板发生变化", file=sys.stderr)
                failures += 1

        state.upsert_plan(
            project_e,
            "job-new",
            '- platform: xhs-card\n  content_job_id: "job-new"\n',
        )
        state.upsert_plan(project_e, "job-flow", "[{content_job_id: job-flow}]")
        if state.existing_job_ids(board_e.read_text(encoding="utf-8")) != ["job-e", "job-new", "job-flow"]:
            print("[FAIL] 带引号、非首字段的合法计划未被正确追加", file=sys.stderr)
            failures += 1

        project_f = root / "project-f"
        project_f.mkdir()
        state_f = state.initialize_board(project_f, install)
        board_f = state_f / state.BOARD_NAME
        board_f.write_text('version: "9"\n', encoding="utf-8")
        state.initialize_board(project_f, install)
        if board_f.read_text(encoding="utf-8") != 'version: "9"\n':
            print("[FAIL] initialize_board 覆盖了已有 board", file=sys.stderr)
            failures += 1

    if failures == 0:
        print("STATE_CONTRACT_VERIFIED")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(run())
