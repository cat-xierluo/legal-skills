#!/usr/bin/env python3
"""项目级 lawyer-ip/state 的最小安全写入助手。

安装目录只保存示例和空白模板；真实状态写入当前项目。
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None

try:
    import yaml
except ImportError:
    yaml = None


STATE_DIR = Path("lawyer-ip") / "state"
BOARD_NAME = "planning-board.yaml"
BOARD_TEMPLATE = "planning-board.template.yaml"


class StateError(RuntimeError):
    """项目状态不可用或写入不安全。"""


def project_state_dir(project: Path | str) -> Path:
    return Path(project).expanduser().resolve() / STATE_DIR


def _require_fcntl() -> None:
    if fcntl is None:
        raise StateError("当前平台不支持文件锁；请使用 macOS/Linux 或串行写入。")


def _load_yaml(text: str, label: str):
    if yaml is None or int(yaml.__version__.split(".", 1)[0]) < 6:
        raise StateError("读写规划看板需要 PyYAML 6.0 或更高版本。")

    class UniqueKeyLoader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            mapping = super().construct_mapping(node, deep=deep)
            if len(mapping) != len(node.value):
                raise StateError(f"{label} 含重复的 YAML 字段。")
            return mapping

    loader = UniqueKeyLoader(text)
    try:
        return loader.get_single_data()
    except yaml.YAMLError as exc:
        raise StateError(f"{label} 的 YAML 格式无效。") from exc
    finally:
        loader.dispose()


def _plan_id(plan) -> str:
    value = plan.get("content_job_id") if isinstance(plan, dict) else None
    if not isinstance(value, str) or not value or value != value.strip():
        raise StateError("每条计划须包含非空字符串 content_job_id。")
    return value


def _load_board(text: str) -> tuple[dict, list]:
    board = _load_yaml(text, BOARD_NAME)
    if not isinstance(board, dict) or "plans" not in board:
        raise StateError(f"{BOARD_NAME} 缺少 plans 列表。")
    plans = board["plans"] if board["plans"] is not None else []
    if not isinstance(plans, list):
        raise StateError(f"{BOARD_NAME} 的 plans 须为列表。")
    return board, plans


def _unique_job_ids(plans: list) -> list[str]:
    ids = [_plan_id(plan) for plan in plans]
    if len(set(ids)) != len(ids):
        raise StateError(f"{BOARD_NAME} 已有重复的 content_job_id，请核对后再写入。")
    return ids


def existing_job_ids(text: str) -> list[str]:
    _, plans = _load_board(text)
    return _unique_job_ids(plans)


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
    prefix = "".join(lines[:end])
    if not prefix.endswith("\n"):
        prefix += "\n"
    return prefix + indented + "".join(lines[end:])


def _filled(value: object) -> bool:
    return (
        isinstance(value, str) and bool(value.strip()) and value == value.strip()
        and not value.startswith("<") and value not in {"待确认", "待填写", "待补充"}
    )


def _version(value: object) -> str:
    # YAML 日期可能带引号，也可能解析为 date，统一比较其原有文本形式。
    if type(value) not in (str, int, float, date) or not _filled(str(value)):
        raise StateError("position_snapshot.version 和定位版本须为有效版本号。")
    return str(value)


def _check_snapshot(project: Path | str, board: Path, project_id: str, plan: dict) -> None:
    """只读当前项目的定位文件，绝不按计划中传入的路径打开文件。"""
    ready = plan.get("status") == "planning_ready"
    if "position_snapshot" not in plan and not ready:
        return  # 兼容只占编号、尚未准备交接的计划
    snapshot = plan.get("position_snapshot")
    if not isinstance(snapshot, dict):
        raise StateError("position_snapshot 须为对象，planning_ready 不得缺少快照。")
    if snapshot.get("project") != project_id or plan.get("project", project_id) != project_id:
        raise StateError("position_snapshot.project、计划与看板的项目标识须一致。")

    relative = STATE_DIR / "position.yaml"
    local = board.parent / relative.name
    source = snapshot.get("source")
    if not isinstance(source, str) or Path(source) not in (
        relative, local, Path(project).expanduser().absolute() / relative
    ):
        raise StateError("position_snapshot.source 必须指向当前项目的 lawyer-ip/state/position.yaml。")
    if local.is_symlink() or not local.is_file():
        raise StateError("当前项目缺少独立的 position.yaml，请退回 Position 核对。")
    try:
        position = _load_yaml(local.read_text(encoding="utf-8"), local.name)
    except (OSError, UnicodeError) as exc:
        raise StateError("当前项目的 position.yaml 不可读。") from exc
    if not isinstance(position, dict) or position.get("project") != project_id:
        raise StateError("position.yaml 的项目标识与看板不一致。")

    if ready or "version" in snapshot:
        if _version(snapshot.get("version")) != _version(position.get("version")):
            raise StateError("position_snapshot.version 与当前定位版本不符。")
    if ready and not _filled(snapshot.get("audience")):
        raise StateError("planning_ready 需要填写 position_snapshot.audience。")
    if ready or "stance" in snapshot:
        stance = snapshot.get("stance")
        audience = position.get("target_audience")
        if (stance not in ("劳动者方", "公司方", "中立", "待确认")
                or not isinstance(audience, dict) or stance != audience.get("stance")
                or (ready and stance == "待确认")):
            raise StateError("position_snapshot.stance 须为当前定位的单一立场，待确认时不能交接。")


def upsert_plan(project: Path | str, job_id: str, plan_block: str) -> None:
    """在同一把锁内完成读 board、判重、追加和原子写回。"""
    _require_fcntl()
    board = project_state_dir(project) / BOARD_NAME
    if any(path.is_symlink() for path in (board.parent.parent, board.parent, board, _lock_path(board))):
        raise StateError("看板、锁与项目状态目录不得通过符号链接指向其他位置。")
    if not board.is_file():
        raise StateError(f"找不到 planning board：{board}；请先初始化项目状态。")
    with open(_lock_path(board), "a", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        text = board.read_text(encoding="utf-8")
        current, plans = _load_board(text)
        project_id = current.get("project")
        if not _filled(project_id) or "待填写" in project_id:
            raise StateError("请先在 planning-board.yaml 填写 project 标识，再写入计划。")

        incoming = _load_yaml(plan_block, "计划片段")
        if not isinstance(incoming, list) or len(incoming) != 1:
            raise StateError("计划片段须为仅含一条计划的 YAML 列表。")
        plan = incoming[0]
        plan_id = _plan_id(plan)
        if job_id != plan_id:
            raise StateError("命令行 --job-id 须与计划片段的 content_job_id 一致。")
        if plan_id in _unique_job_ids(plans):
            raise StateError(f"content_job_id 已存在于当前项目：{plan_id}")
        _check_snapshot(project, board, project_id, plan)

        entry = yaml.safe_dump([plan], allow_unicode=True, sort_keys=False)
        updated = _append_plan(text, entry)
        expected = {**current, "plans": [*plans, plan]}
        updated_board, _ = _load_board(updated)
        if updated_board != expected:
            raise StateError("追加后看板结构与预期不符，请核对 YAML 列表格式。")
        _atomic_write_text_unlocked(board, updated)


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
