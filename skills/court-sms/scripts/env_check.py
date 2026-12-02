#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""env_check.py — court-sms 环境自检（只读，不安装、不修改任何配置）

目标：在不同机器上，让 Agent 在执行下载/归档前用一条命令确认环境是否就绪，
并拿到可直接执行的修复提示。输出 JSON；退出码 0=就绪，1=有阻断项，2=参数/内部错误。

检查项（每项 status ∈ ok | warn | fail | skip）：
  python      解释器版本（需 3.8+）
  yaml        PyYAML 可导入且版本 >= 5.1（case_store.py 依赖；旧版在 3.10+ 解释器上崩于 collections.Hashable）
  pdftotext   poppler 的 pdftotext 可执行（文书解析、送达证据与期限核对需要首页文本）
  config      config/workspace.json 与 config/lawyers.json 是否存在/可解析/权限
  archive     归档基准目录解析（与 archive_document.py 同一套规则），是否可写
  skill_dir   本 Skill 目录是否可写（archive/ 内部记录落盘）

用法：
  python3 scripts/env_check.py [--root <归档基准目录>] [--json | --quiet]
  python3 scripts/env_check.py --yaml-version 6.0.2   # 仅用于测试注入

绝不读取或输出 lawyers.json 中的手机号/后四位，只报告字段是否存在。
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SKILL_DIR = Path(__file__).resolve().parents[1]
CONFIG_DIR = SKILL_DIR / "config"
MIN_PYTHON = (3, 8)
MIN_PYYAML = (6, 0, 2)  # 与 case-progress/case_store.py 守卫一致

# 归档基准目录的判定顺序（与 archive_document.py / SKILL.md 第二步一致）
CASE_DIR_HINTS = ("案件信息.md", "case.yaml")
CASE_SUBDIR_HINTS = ("08", "法院送达", "court", "送达")


class Check:
    def __init__(self, name: str, status: str, summary: str, **extra: Any):
        self.data: Dict[str, Any] = {"name": name, "status": status, "summary": summary}
        self.data.update(extra)

    def to_dict(self) -> Dict[str, Any]:
        return self.data


def _ver_tuple(text: str) -> Optional[tuple]:
    """解析 '6.0.2' → (6,0,2)；'4.2b4' → (4,2)（遇到非数字段即停，beta 标记不计入）；
    'unknown' → None。与 case_store.py 的 _pyyaml_version_tuple 语义一致。"""
    parts: List[int] = []
    for token in (text or "").split("."):
        m = re.match(r"\d+", token)
        if not m:
            break
        parts.append(int(m.group(0)))
        if not token.isdigit():
            break  # '2b4' → 记 2 后停止，beta 标记不参与比较
    return tuple(parts) if parts else None


def check_python() -> Check:
    v = sys.version_info
    ok = v >= MIN_PYTHON
    return Check(
        "python", "ok" if ok else "fail",
        f"Python {v.major}.{v.minor}.{v.micro} @ {sys.executable}",
        version=f"{v.major}.{v.minor}.{v.micro}", executable=sys.executable,
        fix=None if ok else "请使用 Python 3.8+（macOS: brew install python；Ubuntu/Debian: apt install python3）",
    )


def check_yaml(yaml_version: Optional[str] = None) -> Check:
    """case_store.py（case-progress skill）依赖 PyYAML；旧版在 3.10+ 上崩于 collections.Hashable。"""
    if yaml_version is not None:  # 测试注入
        ver = _ver_tuple(yaml_version)
    else:
        try:
            mod = importlib.import_module("yaml")
            ver = _ver_tuple(getattr(mod, "__version__", ""))
        except ImportError:
            return Check("yaml", "fail", "未安装 PyYAML（case_store.py 写回案件状态需要）",
                         fix='python3 -m pip install -U "PyYAML>=6.0.2"')
    if ver is None:
        return Check("yaml", "warn", "PyYAML 已安装但版本号不可识别",
                     fix='python3 -m pip install -U "PyYAML>=6.0.2"')
    ok = ver >= MIN_PYYAML
    return Check(
        "yaml", "ok" if ok else "fail",
        f"PyYAML {'.'.join(map(str, ver))}" + ("" if ok else "（过旧；3.10+ 解释器上会在 collections.Hashable 处崩溃）"),
        version=".".join(map(str, ver)),
        fix=None if ok else 'python3 -m pip install -U "PyYAML>=6.0.2"',
    )


def check_pdftotext() -> Check:
    exe = shutil.which("pdftotext")
    if not exe:
        return Check("pdftotext", "warn",
                     "未找到 pdftotext（poppler）；文书首页解析与期限核对将需要 OCR 或人工读取",
                     fix="macOS: brew install poppler；Ubuntu/Debian: apt install poppler-utils")
    try:
        out = subprocess.run([exe, "-v"], capture_output=True, text=True, timeout=5)
        m = re.search(r"(\d+(?:\.\d+)+)", (out.stderr or "") + (out.stdout or ""))
        ver = m.group(1) if m else None
    except Exception as error:  # noqa: BLE001
        return Check("pdftotext", "warn", f"pdftotext 不可执行：{type(error).__name__}")
    return Check("pdftotext", "ok", f"pdftotext {ver or '(版本未知)'} @ {exe}", executable=exe)


def _load_json(path: Path) -> tuple:
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except FileNotFoundError:
        return None, "not_found"
    except (OSError, ValueError) as error:
        return None, f"{type(error).__name__}"


def _mode_ok(path: Path) -> bool:
    try:
        return (os.stat(path).st_mode & 0o077) == 0
    except OSError:
        return False


def check_config() -> List[Check]:
    checks: List[Check] = []
    ws_path = CONFIG_DIR / "workspace.json"
    ws, err = _load_json(ws_path)
    if err == "not_found":
        checks.append(Check("config.workspace", "warn",
                            "config/workspace.json 不存在 → 归档基准目录按 cwd 处理（旧行为）",
                            fix="可复制 config/workspace.example.json 为 workspace.json 并填写 case_root"))
    elif err:
        checks.append(Check("config.workspace", "fail", f"workspace.json 无法解析：{err}",
                            fix="修正 JSON 后重试；模板见 config/workspace.example.json"))
    else:
        root = ws.get("case_root")
        extra = {"case_root": root, "search_depth": ws.get("search_depth", 3)}
        if root is None:
            checks.append(Check("config.workspace", "ok", "workspace.json 已配置，case_root=null → 归档基准=cwd", **extra))
        else:
            rp = Path(str(root)).expanduser()
            exists = rp.is_dir()
            checks.append(Check(
                "config.workspace", "ok" if exists else "warn",
                f"case_root={root}" + ("" if exists else "（目录不存在，归档时将回退到 cwd）"),
                fix=None if exists else "修正 case_root，或创建该目录", **extra))
    # lawyers.json：只报告有无与权限，不读取内容字段值
    lw_path = CONFIG_DIR / "lawyers.json"
    if not lw_path.exists():
        checks.append(Check("config.lawyers", "ok",
                            "config/lawyers.json 不存在（首次需要核验时再录入，正常）"))
    else:
        data, err = _load_json(lw_path)
        if err:
            checks.append(Check("config.lawyers", "fail", f"lawyers.json 无法解析：{err}",
                                fix="修正 JSON；模板见 config/lawyers.example.json"))
        else:
            n = len((data or {}).get("lawyers", {}) or {})
            mode_ok = _mode_ok(lw_path)
            checks.append(Check("config.lawyers", "ok" if mode_ok else "warn",
                                f"已配置 {n} 位律师" + ("" if mode_ok else "；文件权限过宽（应为 0600）"),
                                fix=None if mode_ok else f"chmod 600 \"{lw_path}\""))
    return checks


def looks_like_case_dir(path: Path) -> bool:
    if any((path / h).exists() for h in CASE_DIR_HINTS):
        return True
    return bool(re.match(r"^\d{6}(?:-[A-Za-z0-9]+)?\s", path.name))


def find_court_subdir(case_dir: Path) -> Optional[Path]:
    for sub in sorted(case_dir.iterdir()):
        if sub.is_dir() and any(sub.name.startswith(h) or h in sub.name for h in CASE_SUBDIR_HINTS):
            return sub
    return None


def check_archive_root(root: Optional[Path], cwd: Path) -> Check:
    """复现 SKILL.md 第二步的基准目录判定，并报告可写性。"""
    if root is None and looks_like_case_dir(cwd):
        base, basis = cwd, "cwd_is_case_dir"
    elif root is not None:
        base, basis = Path(root).expanduser(), "arg_or_config"
    else:
        base, basis = cwd, "cwd"
    writable = base.is_dir() and os.access(base, os.W_OK)
    summary = f"归档基准目录={base}（依据：{basis}）" + ("" if writable else " —— 不可写或不存在")
    return Check("archive", "ok" if writable else "fail", summary,
                 base=str(base), basis=basis,
                 fix=None if writable else "修正 case_root，或在可写目录下运行")


def check_skill_dir() -> Check:
    arch = SKILL_DIR / "archive"
    writable = arch.is_dir() and os.access(arch, os.W_OK)
    if not arch.exists():
        try:
            arch.mkdir(mode=0o700)
            writable = True
        except OSError:
            writable = False
    return Check("skill_dir", "ok" if writable else "warn",
                 f"Skill 目录 {'可写' if writable else '不可写'}（archive/ 内部记录）",
                 archive_dir=str(arch),
                 fix=None if writable else "内部归档记录将无法落盘；请向用户说明并给出可写替代位置")


def run(root: Optional[Path] = None, cwd: Optional[Path] = None, yaml_version: Optional[str] = None) -> Dict[str, Any]:
    cwd = cwd or Path.cwd()
    checks: List[Check] = [check_python(), check_yaml(yaml_version), check_pdftotext()]
    checks += check_config()
    # 归档基准：命令行 --root > workspace.json.case_root > None（按 cwd 规则）
    resolved_root = root
    if resolved_root is None:
        ws, err = _load_json(CONFIG_DIR / "workspace.json")
        if err is None and isinstance(ws, dict) and ws.get("case_root"):
            resolved_root = Path(str(ws["case_root"]))
    checks.append(check_archive_root(resolved_root, cwd))
    checks.append(check_skill_dir())
    fails = [c for c in checks if c.data["status"] == "fail"]
    warns = [c for c in checks if c.data["status"] == "warn"]
    return {
        "tool": "court-sms/env_check",
        "ready": not fails,
        "python_executable": sys.executable,
        "checks": [c.to_dict() for c in checks],
        "fixes": [c.data["fix"] for c in checks if c.data.get("fix")],
        "summary": {
            "ok": len([c for c in checks if c.data["status"] == "ok"]),
            "warn": len(warns),
            "fail": len(fails),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, help="归档基准目录（覆盖 workspace.json 的 case_root）")
    parser.add_argument("--yaml-version", help=argparse.SUPPRESS)  # 测试注入
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--json", action="store_true", help="仅输出 JSON（默认）")
    g.add_argument("--quiet", action="store_true", help="只输出退出码，不打印")
    args = parser.parse_args()
    try:
        result = run(root=args.root, yaml_version=args.yaml_version)
    except Exception as error:  # noqa: BLE001
        if not args.quiet:
            print(json.dumps({"tool": "court-sms/env_check", "ready": False,
                              "error": f"{type(error).__name__}: {error}"}, ensure_ascii=False))
        return 2
    if not args.quiet:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
