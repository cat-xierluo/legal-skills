#!/usr/bin/env python3
"""项目级 lawyer-ip/state 的最小安全写入助手。

安装目录只保存示例和空白模板；真实状态写入当前项目。
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None


STATE_DIR = Path("lawyer-ip") / "state"
BOARD_NAME = "planning-board.yaml"
BOARD_TEMPLATE = "planning-board.template.yaml"
PROJECT_PLACEHOLDER = "<待填写：项目名称或标识>"
_JOB_ID_PATTERNS = (
    re.compile(r"^\s*-\s*content_job_id:\s*[\"']?([^\"'\s#]+)", re.MULTILINE),
    re.compile(r"^\s*content_job_id:\s*[\"']?([^\"'\s#]+)", re.MULTILINE),
    re.compile(r"^\s*-\s*\{[^\n]*?\bcontent_job_id:\s*[\"']?([^\"'\s,}]+)", re.MULTILINE),
)


class StateError(RuntimeError):
    """项目状态不可用或写入不安全。"""


def project_state_dir(project: Path | str) -> Path:
    return Path(project).expanduser().resolve() / STATE_DIR


def _require_fcntl() -> None:
    if fcntl is None:
        raise StateError("当前平台不支持文件锁；请使用 macOS/Linux 或串行写入。")


def existing_job_ids(text: str) -> list[str]:
    ids: list[str] = []
    for pattern in _JOB_ID_PATTERNS:
        for value in pattern.findall(text):
            if value not in ids:
                ids.append(value)
    return ids


def _project_id(text: str) -> str:
    match = re.search(r"^project:\s*[\"']?([^\"'\n#]+)", text, re.MULTILINE)
    return match.group(1).strip() if match else ""


def _ensure_project_filled(text: str) -> None:
    project = _project_id(text)
    if not project or project == PROJECT_PLACEHOLDER or "待填写" in project:
        raise StateError("请先在 planning-board.yaml 填写 project 标识，再写入计划。")


def _lock_path(path: Path) -> Path:
    return path.with_name(path.name + ".lock")


def _atomic_write_text_unlocked(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
        try:
            dir_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def atomic_write_text(path: Path | str, text: str) -> None:
    """锁住同名 .lock，写临时文件后原子替换，避免并行任务互相覆盖。"""
    _require_fcntl()
    path = Path(path).expanduser().resolve()
    with open(_lock_path(path), "a", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        _atomic_write_text_unlocked(path, text)


def initialize_board(project: Path | str, template_root: Path | str) -> Path:
    """从空白模板初始化当前项目的 planning board；不复制示例文件。"""
    project = Path(project).expanduser().resolve()
    if not project.is_dir():
        raise StateError(f"项目目录不存在：{project}")
    state = project_state_dir(project)
    state.mkdir(parents=True, exist_ok=True)
    source = Path(template_root).expanduser().resolve() / BOARD_TEMPLATE
    target = state / BOARD_NAME
    if not source.is_file():
        raise StateError(f"缺少空白模板：{source}")
    if target.exists():
        return state
    _require_fcntl()
    template_text = source.read_text(encoding="utf-8")
    with open(_lock_path(target), "a", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if not target.exists():
            _atomic_write_text_unlocked(target, template_text)
    return state


def assert_unique_job_id(board_path: Path | str, job_id: str) -> None:
    """只读预检查；最终写入必须通过 upsert_plan 在同一锁内完成。"""
    board_path = Path(board_path).expanduser().resolve()
    if not board_path.is_file():
        raise StateError(f"找不到 planning board：{board_path}")
    if job_id in existing_job_ids(board_path.read_text(encoding="utf-8")):
        raise StateError(f"content_job_id 已存在于当前项目：{job_id}")


def _append_plan(text: str, plan_block: str) -> str:
    lines = text.splitlines(keepends=True)
    plans_index = None
    for index, line in enumerate(lines):
        if line.rstrip() in {"plans:", "plans: []"}:
            plans_index = index
            break
    if plans_index is None:
        raise StateError("planning-board.yaml 缺少 plans: 列表。")
    block = plan_block.rstrip("\n")
    if not block.strip():
        raise StateError("计划内容为空。")
    indented = "\n".join(
        "  " + part if part.strip() else part for part in block.splitlines()
    ) + "\n"
    line = lines[plans_index].rstrip()
    if line.endswith("[]"):
        return "".join(lines[:plans_index]) + "plans:\n" + indented + "".join(lines[plans_index + 1 :])
    end = len(lines)
    for index in range(plans_index + 1, len(lines)):
        if lines[index].strip() and not lines[index][:1].isspace():
            end = index
            break
    return "".join(lines[:end]) + indented + "".join(lines[end:])


def upsert_plan(project: Path | str, job_id: str, plan_block: str) -> None:
    """在同一把锁内完成读 board、判重、追加和原子写回。"""
    _require_fcntl()
    board = project_state_dir(project) / BOARD_NAME
    if not board.is_file():
        raise StateError(f"找不到 planning board：{board}；请先初始化项目状态。")
    with open(_lock_path(board), "a", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        text = board.read_text(encoding="utf-8")
        _ensure_project_filled(text)
        if job_id in existing_job_ids(text):
            raise StateError(f"content_job_id 已存在于当前项目：{job_id}")
        _atomic_write_text_unlocked(board, _append_plan(text, plan_block))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="管理当前项目的 lawyer-ip/state。")
    parser.add_argument("--project", required=True, help="当前项目目录")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init-board", help="从空白模板初始化 planning board")
    init.add_argument("--template-root", help="模板目录；默认使用本 Skill 的 assets")
    unique = sub.add_parser("assert-unique", help="只读预检查 content_job_id 是否唯一")
    unique.add_argument("--job-id", required=True)
    upsert = sub.add_parser("upsert-plan", help="在同一锁内读-判-写追加一条计划")
    upsert.add_argument("--job-id", required=True)
    upsert.add_argument("--plan-file", required=True, help="计划 YAML 片段文件")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "init-board":
            template_root = (
                Path(args.template_root)
                if args.template_root
                else Path(__file__).resolve().parent.parent / "assets"
            )
            state = initialize_board(args.project, template_root)
            print(f"项目状态目录：{state}")
            return 0
        if args.command == "assert-unique":
            board = project_state_dir(args.project) / BOARD_NAME
            assert_unique_job_id(board, args.job_id)
            print(f"content_job_id 可用：{args.job_id}")
            return 0
        if args.command == "upsert-plan":
            plan_block = Path(args.plan_file).expanduser().resolve().read_text(encoding="utf-8")
            upsert_plan(args.project, args.job_id, plan_block)
            print(f"已写入计划：{args.job_id}")
            return 0
    except StateError as exc:
        print(f"状态检查失败：{exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
