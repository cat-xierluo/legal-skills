#!/usr/bin/env python3
"""项目级状态隔离的静态合同测试。"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import lawyer_ip_state as state  # noqa: E402


PLANNER_ASSETS = SCRIPT_DIR.parent / "assets"
POSITION_ASSETS = SCRIPT_DIR.parent.parent / "lawyer-ip-position" / "assets"


def seed_position(project: Path, stance: str) -> Path:
    state_dir = project / "lawyer-ip" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    text = (POSITION_ASSETS / "position.template.yaml").read_text(encoding="utf-8")
    text = text.replace(
        'project: "<待填写：项目名称或标识>"',
        f'project: "{project.name}"',
    )
    text = text.replace(
        'stance: "<劳动者方|公司方|中立；待确认>"',
        f'stance: "{stance}"',
    )
    target = state_dir / "position.yaml"
    target.write_text(text, encoding="utf-8")
    return target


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

    if failures == 0:
        print("STATE_CONTRACT_VERIFIED")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(run())
