#!/usr/bin/env python3
"""项目级 lawyer-ip/state 的最小安全写入助手。

安装目录只保存示例和空白模板；真实状态写入当前项目。
"""

from __future__ import annotations

import argparse
import fcntl
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path


STATE_DIR = Path("lawyer-ip") / "state"
BOARD_NAME = "planning-board.yaml"
BOARD_TEMPLATE = "planning-board.template.yaml"
JOB_ID_RE = re.compile(
    r"^\s*-\s*content_job_id:\s*[\"']?([^\"'\s#]+)",
    re.MULTILINE,
)


class StateError(RuntimeError):
    """项目状态不可用或写入不安全。"""


def project_state_dir(project: Path | str) -> Path:
    return Path(project).expanduser().resolve() / STATE_DIR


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
    if not target.exists():
        shutil.copy2(source, target)
    return state


def assert_unique_job_id(board_path: Path | str, job_id: str) -> None:
    """同一项目内 content_job_id 必须唯一。"""
    board_path = Path(board_path).expanduser().resolve()
    if not board_path.is_file():
        raise StateError(f"找不到 planning board：{board_path}")
    text = board_path.read_text(encoding="utf-8")
    if job_id in JOB_ID_RE.findall(text):
        raise StateError(f"content_job_id 已存在于当前项目：{job_id}")


def atomic_write_text(path: Path | str, text: str) -> None:
    """锁住同名 .lock，写临时文件后原子替换，避免并行任务互相覆盖。"""
    path = Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    with open(lock_path, "a", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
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
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="管理当前项目的 lawyer-ip/state。")
    parser.add_argument("--project", required=True, help="当前项目目录")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init-board", help="从空白模板初始化 planning board")
    init.add_argument("--template-root", help="模板目录；默认使用本 Skill 的 assets")
    unique = sub.add_parser("assert-unique", help="检查 content_job_id 在当前项目中唯一")
    unique.add_argument("--job-id", required=True)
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
    except StateError as exc:
        print(f"状态检查失败：{exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
