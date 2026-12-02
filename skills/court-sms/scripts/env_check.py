#!/usr/bin/env python3
"""检查 court-sms 的运行环境。退出码 0 表示可开始处理，1 表示 Python 版本过低。"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from archive_document import ARCHIVE_DIR, resolve_base


def run(root=None, cwd=None):
    python_ok = sys.version_info >= (3, 8)
    checks = [{
        "name": "python", "status": "ok" if python_ok else "fail",
        "summary": sys.version.split()[0],
        "fix": None if python_ok else "请使用 Python 3.8 或更新版本",
    }]
    pdf_tool = shutil.which("pdftotext")
    checks.append({
        "name": "pdftotext", "status": "ok" if pdf_tool else "warn",
        "summary": pdf_tool or "提取 PDF 文本需安装 poppler，或使用本机已有的阅读能力",
    })
    try:
        base = resolve_base(root, cwd or Path.cwd())
        writable = base["exists"] and os.access(base["base"], os.W_OK | os.X_OK)
        checks.append({
            "name": "archive", "status": "ok" if writable else "warn",
            "summary": "归档位置可写" if writable else "归档位置不存在或不可写，落盘前须修正",
            **base,
        })
    except (OSError, ValueError):
        checks.append({
            "name": "archive", "status": "warn",
            "summary": "归档配置无法读取或格式有误，落盘前须修正 workspace.json 或指定 --root",
        })
    record_dir = ARCHIVE_DIR if ARCHIVE_DIR.exists() else ARCHIVE_DIR.parent
    writable = record_dir.is_dir() and os.access(record_dir, os.W_OK | os.X_OK)
    checks.append({
        "name": "skill_dir", "status": "ok" if writable else "warn",
        "summary": "内部记录目录可写" if writable else "内部记录目录不可写",
    })
    return {
        "tool": "court-sms/env_check", "ready": python_ok, "python_executable": sys.executable,
        "checks": checks, "fixes": [check["fix"] for check in checks if check.get("fix")],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", help="默认输出 JSON")
    mode.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    result = run(root=args.root)
    if not args.quiet:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
