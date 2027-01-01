#!/usr/bin/env python3
"""
从给定路径向上回溯项目上下文，或预览明确选定的候选项目。
仅供报销信息核对，不判定票据实际归属，不读取 PDF 正文（仅核文件头）或复制文件。
纯标准库，无外部依赖。
"""
import argparse
import sys
from pathlib import Path

# 项目根标志文件（按优先级）
DEFAULT_MARKERS = ["项目信息.md", "待办事项.md", "README.md"]


def find_project_root(start: Path, markers, max_up=8):
    """从 start 向上回溯，返回 (项目根Path, 首个命中标志文件Path)。"""
    p = start.expanduser().resolve()
    if p.is_file():
        p = p.parent
    for _ in range(max_up):
        for m in markers:
            candidate = p / m
            if candidate.is_file():
                return p, candidate
        if p == p.parent:  # 已到文件系统根
            break
        p = p.parent
    return None, None


def validate_markers(markers):
    if not markers or any(not m or Path(m).name != m or m in (".", "..") for m in markers):
        print("输入错误：项目标志必须是项目根的直接文件名。", file=sys.stderr)
        raise SystemExit(1)


def assignment_root(start: Path, candidate_paths, selected_path, markers):
    """仅核对显式候选和选定路径；不搜索客户、不猜测业务归属。"""
    if not start.is_file() or start.suffix.lower() != ".pdf":
        print("输入错误：项目归属预览须提供一张现有 PDF。", file=sys.stderr)
        raise SystemExit(1)
    try:
        with start.open("rb") as stream:
            header = stream.read(5)
    except OSError:
        header = b""
    if header != b"%PDF-":
        print("输入错误：项目归属预览的输入 PDF 不可用（文件头不是 %PDF-）。", file=sys.stderr)
        raise SystemExit(1)
    validate_markers(markers)

    candidates = {}
    for path in candidate_paths:
        try:
            root = Path(path).expanduser().resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            print(f"候选项目根不可用: {path}", file=sys.stderr)
            raise SystemExit(1)
        # A candidate is the actual root supplied by the caller, not an ancestor.
        marker = next((root / m for m in markers if (root / m).is_file()), None)
        if not root.is_dir() or marker is None:
            print(f"候选不是有效项目根: {path}", file=sys.stderr)
            raise SystemExit(1)
        candidates[root] = marker

    if selected_path is None:
        print("项目归属待确认：需独立的唯一项目标识或用户明确选择；不归档、不计入项目合计。")
        for root in candidates:
            print(f"- 候选项目根: {root}")
        raise SystemExit(2)

    try:
        selected = Path(selected_path).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        print("选定项目根不可用。", file=sys.stderr)
        raise SystemExit(1)
    if selected not in candidates:
        print("选定项目根不在候选中；请重新核对。", file=sys.stderr)
        raise SystemExit(1)
    return selected, candidates[selected]


def main():
    parser = argparse.ArgumentParser(
        description="只读回溯项目上下文，或预览明确选定的候选项目（不判定或归档票据）"
    )
    parser.add_argument("path", help="发票所在目录或文件路径")
    parser.add_argument(
        "--markers", nargs="*", default=DEFAULT_MARKERS,
        help=f"项目根标志文件名，默认: {DEFAULT_MARKERS}",
    )
    parser.add_argument("--max-up", type=int, default=8, help="最多向上回溯层级")
    parser.add_argument("--list-dir", action="store_true", help="额外列出项目根一层目录")
    parser.add_argument("--assignment-preview", action="store_true", help="逐张票据预览候选项目归属；未选定退出 2")
    parser.add_argument("--candidate-root", action="append", default=[], help="已检索并核对的实际项目根，可重复指定")
    parser.add_argument("--selected-root", action="append", default=[], help="有唯一项目标识或用户明确选择后才提供，必须在候选中且只能指定一次")
    args = parser.parse_args()

    start = Path(args.path).expanduser()
    if args.assignment_preview:
        if len(args.selected_root) > 1:
            print("只能指定一个已选定项目根。", file=sys.stderr)
            raise SystemExit(1)
        selected = args.selected_root[0] if args.selected_root else None
        root, marker = assignment_root(start, args.candidate_root, selected, args.markers)
        print("选定项目只读预览；本工具未验证业务归属证据或执行归档。")
    else:
        if args.candidate_root or args.selected_root:
            print("候选与选定项目参数须在 --assignment-preview 模式使用。", file=sys.stderr)
            raise SystemExit(1)
        if not start.exists():
            print(f"❌ 路径不存在: {start}")
            raise SystemExit(1)
        validate_markers(args.markers)
        root, marker = find_project_root(start, args.markers, args.max_up)
        if not root:
            print(f"未在 {start} 向上 {args.max_up} 层内识别到项目根（标志: {args.markers}）。")
            print("请用户确认发票所属项目或直接提供事由。")
            raise SystemExit(1)
        print("回溯命中仅是路径上下文候选，不能单独证明发票归属。")

    print(f"项目根: {root}")
    print(f"命中标志: {marker.name}")
    print()

    # 输出项目根下所有命中的标志文件内容。符号链接是用户组织文件的方式，
    # 正常跟随读取（包括指向项目目录外的目标）；断链标志也列入，
    # 读取失败时报错退出 1，不静默跳过或报成功。
    found = [root / m for m in args.markers if (root / m).is_file() or (root / m).is_symlink()]
    for f in found:
        print(f"========== {f.name} ==========")
        try:
            print(f.read_text(encoding="utf-8"))
        except (OSError, UnicodeError) as e:
            print(f"[读取失败: {e}]")
            raise SystemExit(1)
        print()

    if args.list_dir:
        print(f"========== {root.name}/ 目录 ==========")
        for child in sorted(root.iterdir()):
            tag = "/" if child.is_dir() else ""
            print(f"  {child.name}{tag}")


if __name__ == "__main__":
    main()
