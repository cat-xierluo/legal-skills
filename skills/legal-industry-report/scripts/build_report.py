#!/usr/bin/env python3
"""校验并打包行业报告或客户简报为 HTML、A4 PDF 与证据元数据。"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from datetime import date, datetime
from html import escape
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parent.parent


def _run(command: list[str]) -> None:
    result = subprocess.run(command, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"命令失败({result.returncode}): {' '.join(command)}")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _urls(text: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"https?://[^\s<>\])}，。；、]+", text)))


def _profile_value(path: Path, key: str, fallback: str = "") -> str:
    if not path.is_file():
        return fallback
    match = re.search(rf"(?m)^-\s+{re.escape(key)}\s*:\s*(.+?)(?:\s+#.*)?$", path.read_text(encoding="utf-8"))
    return match.group(1).strip().strip('"\'') if match else fallback


def _profile_error(profile: Path) -> str | None:
    for key in ("law_firm", "lead_lawyer"):
        value = _profile_value(profile, key)
        lowered = value.lower()
        if not value or "占位" in value or "placeholder" in lowered or value.startswith("XX"):
            return f"profile 必填字段 {key} 尚未填写"
    for key in ("contact_wechat", "contact_phone"):
        value = _profile_value(profile, key)
        if value and ("占位" in value or "placeholder" in value.lower()):
            return f"profile 字段 {key} 仍是占位值；不需要时请留空"
    return None


def _write_checklist(target: Path, profile: Path, start: str, end: str, cadence: str) -> None:
    template = SKILL_DIR / "templates" / "checklist-template.md"
    if not template.is_file():
        return
    text = template.read_text(encoding="utf-8")
    replacements = {
        "{editor}": "待人工签署",
        "{period_start}": start,
        "{period_end}": end,
        "{cadence}": cadence,
        "{cover_style}": _profile_value(profile, "cover_style", "W1-minimal"),
        "{YYYY-MM-DD HH:MM}": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    target.write_text(text, encoding="utf-8")


def _required_file(path_text: str | None, label: str) -> Path:
    if not path_text:
        raise ValueError(f"缺少 {label}")
    path = Path(path_text).resolve()
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"{label} 不存在或为空: {path}")
    return path


def _identity(path: Path) -> tuple[int, ...]:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"交付目标不是普通文件：{path.name}")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


class _Conflict(RuntimeError):
    """交付路径已变化或无法确认归属，需要保留现场。"""


def _check(path: Path, expected: tuple[int, ...], snapshot: Path | None = None) -> None:
    try:
        if _identity(path) == expected and (snapshot is None or _sha256(path) == _sha256(snapshot)):
            return
    except (OSError, ValueError) as exc:
        raise _Conflict(f"无法核对交付文件：{path.name}") from exc
    raise _Conflict(f"构建期间交付文件已变化：{path.name}")


def _take(target: Path, slot: Path, expected: tuple[int, ...], snapshot: Path) -> None:
    """只向本次私有目录的空槽移动。核实实际移入的文件，不能凭移动前的检查认领。"""
    _check(target, expected)
    try:
        os.rename(target, slot)
    except OSError:
        _check(target, expected)  # 区分移动失败与原件已被移走。
        raise
    try:
        _check(slot, expected, snapshot)
    except _Conflict:
        # 检查后恰逢另存。原位仍空才放回，之后又有写入则两份都留下。
        try:
            os.link(slot, target, follow_symlinks=False)
        except OSError as exc:
            raise _Conflict(f"移出的文件无法放回，请核对 {slot.parent.name}/{slot.name}") from exc
        raise


@contextmanager
def _stage_outputs(outputs: list[Path], existing: dict[Path, tuple[int, ...]]):
    """全部构建完成后逐件交付，元数据最后落位。只回滚本次写入的文件。"""
    stage = Path(tempfile.mkdtemp(prefix=".report-build-", dir=outputs[0].parent))
    previous = stage / "previous"
    pinned = stage / "pinned"
    ready = stage / "ready"
    taken = stage / "taken"
    withdrawn = stage / "withdrawn"
    changed: dict[Path, tuple[int, ...] | None] = {}

    def check_result(rollback: bool) -> None:
        # 先核对仍可能被打开的文件，再集中核对原位置，缩短逐件检查的间隔。
        for path, expected in existing.items():
            _check(pinned / path.name, expected, previous / path.name)
        for path, installed in changed.items():
            if installed is not None:
                _check(ready / path.name, installed, stage / path.name)
        for path, expected in (existing if rollback else changed).items():
            if expected is None:
                raise _Conflict(f"交付文件未安装：{path.name}")
            _check(path, expected)
        if rollback:
            # 交付前就可能有人补齐缺件，此时 changed 仍为空。
            for path in outputs:
                if path not in existing and os.path.lexists(path):
                    raise _Conflict(f"回滚时出现同名文件：{path.name}")

    def restore(path: Path, installed: tuple[int, ...] | None) -> None:
        original = taken / path.name
        removed = withdrawn / path.name
        if path in existing:
            _check(original, existing[path], previous / path.name)
        if installed is not None:
            _take(path, removed, installed, stage / path.name)
        if path in existing:
            try:
                os.link(original, path)
            except FileExistsError:
                raise
            except OSError:
                # 旧件还原受阻时尽量留回刚移出的版本，原位被占用则仍不覆盖。
                if installed is not None:
                    os.link(removed, path)
                raise

    keep = False
    backups_ready = False
    try:
        for folder in (previous, pinned, ready, taken, withdrawn):
            folder.mkdir()
        for target, expected in existing.items():
            # 在移动旧件前验证硬链接可用性并固定 inode。独立副本不随原地编辑改变。
            original = pinned / target.name
            os.link(target, original, follow_symlinks=False)
            _check(original, expected)
            shutil.copy2(original, previous / target.name)
            _check(original, expected, previous / target.name)
        backups_ready = True
        yield stage
        for target in outputs:
            item = stage / target.name
            if item.is_symlink() or not item.is_file() or not item.stat().st_size:
                raise RuntimeError(f"派生文件缺失或为空：{target.name}")
            if target not in existing and os.path.lexists(target):
                raise _Conflict(f"交付前已有同名文件：{target.name}")
            shutil.copy2(item, ready / target.name)
        for target in outputs:
            item = ready / target.name
            identity = _identity(item)
            if target in existing:
                _take(target, taken / target.name, existing[target], previous / target.name)
                changed[target] = None  # 旧件已移出，即使本件安装失败也要还原。
            try:
                os.link(item, target)
            except FileExistsError as exc:
                raise _Conflict(f"交付时出现同名文件：{target.name}") from exc
            changed[target] = identity
        check_result(rollback=False)
    except BaseException as exc:
        keep = True
        incomplete = isinstance(exc, _Conflict) or not isinstance(exc, Exception)
        for target, identity in reversed(changed.items()):
            try:
                restore(target, identity)
            except (OSError, _Conflict):
                incomplete = True
        if backups_ready and not incomplete:
            try:
                check_result(rollback=True)
            except _Conflict:
                incomplete = True
        keep = incomplete
        raise
    finally:
        if keep:
            print(f"[error] 交付冲突或回滚未完成，保留现场：{stage}。"
                  "请核对原位置、生成稿、previous/、taken/ 和 withdrawn/，勿直接覆盖。", file=sys.stderr)
        else:
            try:
                shutil.rmtree(stage)
            except OSError:
                print(f"[warn] 本次临时目录清理失败，请核对：{stage}", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description="报告构建入口: validate → HTML → PDF → meta")
    parser.add_argument("--input", "-i", required=True, help="已完成的 Markdown")
    parser.add_argument("--kind", choices=("report", "brief"), required=True)
    parser.add_argument("--profile", default=str(SKILL_DIR / "config" / "report-profile.md"))
    parser.add_argument("--whitelist", default=str(SKILL_DIR / "config" / "sources-whitelist.txt"))
    parser.add_argument("--audience-profile", default=str(SKILL_DIR / "config" / "audience-profile.md"))
    parser.add_argument("--moments-copy", help="brief 必需：朋友圈 DRAFT Markdown")
    parser.add_argument("--wechat-draft", help="brief 必需：公众号 DRAFT Markdown")
    parser.add_argument("--cadence", choices=("daily", "weekly", "event"), help="brief 必需")
    parser.add_argument("--period-start", help="brief 信息窗口起始日 YYYY-MM-DD")
    parser.add_argument("--period-end", help="brief 信息窗口结束日 YYYY-MM-DD")
    parser.add_argument("--output-dir", help="派生文件目录，默认与输入文件相同")
    parser.add_argument("--force", action="store_true", help="重建已核对的同名派生文件，遇到交付冲突时停止")
    args = parser.parse_args()

    try:
        source = _required_file(args.input, "输入 Markdown")
        profile = _required_file(args.profile, "品牌配置")
    except ValueError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2
    if profile_error := _profile_error(profile):
        print(f"[error] {profile_error}", file=sys.stderr)
        return 2
    configured_kind = _profile_value(profile, "report_kind")
    if configured_kind != args.kind:
        print(f"[error] profile 的 report_kind={configured_kind or '未设置'}，与 --kind {args.kind} 不一致", file=sys.stderr)
        return 2

    whitelist = Path(args.whitelist).resolve()
    audience_profile = Path(args.audience_profile).resolve()
    moments = None
    wechat = None
    if args.kind == "brief":
        try:
            whitelist = _required_file(args.whitelist, "信源白名单")
            audience_profile = _required_file(args.audience_profile, "客户画像")
            moments = _required_file(args.moments_copy, "朋友圈草稿")
            wechat = _required_file(args.wechat_draft, "公众号草稿")
        except ValueError as exc:
            print(f"[error] {exc}", file=sys.stderr)
            return 2
        if not args.cadence or not args.period_start or not args.period_end:
            print("[error] client brief 必须提供 --cadence、--period-start 和 --period-end", file=sys.stderr)
            return 2
        try:
            start = date.fromisoformat(args.period_start)
            end = date.fromisoformat(args.period_end)
        except ValueError:
            print("[error] 日期必须使用 YYYY-MM-DD", file=sys.stderr)
            return 2
        if start > end:
            print("[error] 起始日不能晚于结束日", file=sys.stderr)
            return 2

    output_dir = Path(args.output_dir).resolve() if args.output_dir else source.parent
    html_path = output_dir / f"{source.stem}.html"
    pdf_path = output_dir / f"{source.stem}.pdf"
    meta_path = output_dir / f"{source.stem}.meta.json"
    checklist_path = output_dir / f"{source.stem}.checklist.md"
    outputs = [html_path, pdf_path] + ([checklist_path] if args.kind == "brief" else []) + [meta_path]
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        existing = {}
        for path in outputs:
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise ValueError(f"交付目标不是普通文件：{path}")
            if path.exists():
                if path in (source, profile, moments, wechat, whitelist, audience_profile):
                    raise ValueError(f"交付目标与输入重合：{path}")
                existing[path] = _identity(path)
    except (OSError, ValueError) as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2
    if existing and not args.force:
        print(f"[error] 派生文件已存在；复核后使用 --force 重建: {', '.join(map(str, existing))}", file=sys.stderr)
        return 2

    validate_command = [sys.executable, str(SKILL_DIR / "scripts" / "validate_report.py"), "--input", str(source), "--kind", args.kind]
    if args.kind == "brief":
        validate_command.extend(["--whitelist", str(whitelist), "--period-start", args.period_start, "--period-end", args.period_end])

    try:
        inputs = [source, profile]
        if moments and wechat:
            inputs.extend([moments, wechat, audience_profile, whitelist])
        with _stage_outputs(outputs, existing) as stage:
            hashes = {item: _sha256(item) for item in inputs}
            _run(validate_command)
            if args.kind == "brief" and moments and wechat:
                _run([sys.executable, str(SKILL_DIR / "scripts" / "validate_channels.py"), "--moments", str(moments), "--wechat", str(wechat), "--whitelist", str(whitelist), "--brief", str(source)])
            staged_html = stage / html_path.name
            staged_pdf = stage / pdf_path.name
            render_command = [
                sys.executable,
                str(SKILL_DIR / "scripts" / "render.py"),
                "--input", str(source),
                "--output", str(staged_html),
                "--profile", str(profile),
                "--report-kind", args.kind,
            ]
            if args.kind == "brief":
                render_command.extend(["--period-start", args.period_start, "--period-end", args.period_end, "--cadence", args.cadence])
            _run(render_command)
            # PDF 临时副本使用最终 HTML 的目录作为相对资源基址；交付 HTML 保持原样。
            render_html = stage / ("pdf-render-" + html_path.name)
            html = staged_html.read_text(encoding="utf-8")
            base = f'<base href="{escape(html_path.as_uri(), quote=True)}">'
            html, count = re.subn(r"(<head\b[^>]*>)", lambda m: m.group(1) + base, html, count=1, flags=re.I)
            if count != 1:
                raise ValueError("渲染 HTML 缺少 head，无法设置资源基址")
            render_html.write_text(html, encoding="utf-8")
            try:
                _run([sys.executable, str(SKILL_DIR / "scripts" / "pdf.py"), "--input", str(render_html), "--output", str(staged_pdf), "--profile", str(profile)])
            finally:
                render_html.unlink(missing_ok=True)

            input_text = source.read_text(encoding="utf-8")
            artifacts = {
                "source_markdown": {"path": str(source), "sha256": hashes[source]},
                "html": {"path": str(html_path), "sha256": _sha256(staged_html)},
                "pdf": {"path": str(pdf_path), "sha256": _sha256(staged_pdf)},
            }
            if moments and wechat:
                artifacts["moments_copy"] = {"path": str(moments), "sha256": hashes[moments]}
                artifacts["wechat_draft"] = {"path": str(wechat), "sha256": hashes[wechat]}

            metadata = {
                "schema_version": 2,
                "kind": args.kind,
                "status": "DRAFT" if args.kind == "brief" else "PUBLIC_REVIEW",
                "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "artifacts": artifacts,
                "source_urls": _urls(input_text),
                "cadence": args.cadence if args.kind == "brief" else None,
                "period_window": ({"start": args.period_start, "end": args.period_end} if args.kind == "brief" else None),
                "config_sha256": {
                    "report_profile": hashes[profile],
                    **({"audience_profile": hashes[audience_profile], "whitelist": hashes[whitelist]} if args.kind == "brief" else {}),
                },
            }
            (stage / meta_path.name).write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            if args.kind == "brief":
                _write_checklist(stage / checklist_path.name, profile, args.period_start, args.period_end, args.cadence)
            if any(_sha256(item) != digest for item, digest in hashes.items()):
                raise RuntimeError("构建期间输入发生变化，请核对后重试")
    except (RuntimeError, OSError, ValueError) as exc:
        print(f"[error] 构建中止: {exc}", file=sys.stderr)
        return 1
    print(f"构建完成: {pdf_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
