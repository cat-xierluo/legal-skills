#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""规划并执行文书归档，按文书和受送达人记录送达证据。"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from check_service_evidence import assess_service
from download_zxfw import PermanentApiError, validate_file

SKILL_DIR = Path(__file__).resolve().parents[1]
CONFIG_DIR = SKILL_DIR / "config"
ARCHIVE_DIR = SKILL_DIR / "archive"

CASE_DIR_RE = re.compile(r"^(\d{6}(?:-[A-Za-z0-9]+)?)\s")
CASE_NO_RE = re.compile(r"[（(〔\[]\s*(\d{4})\s*[）)〕\]]\s*([\u4e00-\u9fa5A-Za-z]{1,8}\d{0,4})\s*([\u4e00-\u9fa5]{1,6})\s*(\d+)\s*号")
COURT_SUBDIR_HINTS = ("08", "法院送达", "court", "送达")
CASE_DIR_HINTS = ("案件信息.md", "case.yaml")
ILLEGAL = re.compile(r'[<>:"|*?\\/\x00-\x1f]')
DEFAULT_CASE_TEMPLATE = "{案号} {当事人与案由}"
# 案卷既有惯例（OutputStandards.md）：YYMMDD + 空格 + 名称；兼容技能旧格式“…_YYYYMMDD收”
CONVENTION_RE = re.compile(r"^(\d{6})\s+\S")


def norm_case_no(text: str) -> str:
    """统一括号样式与空白，便于比对；**保留括号**，避免把案号碎片误当完整案号。"""
    t = (text or "").replace("(", "（").replace(")", "）").replace("〔", "（").replace("〕", "）").replace("[", "（").replace("]", "）")
    return re.sub(r"\s+", "", t)


def case_no_keys(text: str) -> List[str]:
    """从任意文本中抽出可核对的完整案号（含括号），忽略括号样式与空白差异。
    例：（2099）示例法院知民初0000号 → '（2099）示例法院知民初0000号'"""
    out = []
    for m in CASE_NO_RE.finditer(text or ""):
        y, court, kind, no = m.groups()
        out.append(f"（{y}）{court}{kind}{no}号")
    return list(dict.fromkeys(out))


# ---------------------------------------------------------------- 基准目录
def resolve_base(root: Optional[Path], cwd: Path) -> Dict[str, Any]:
    cwd = cwd.resolve()
    if looks_like_case_dir(cwd):
        return {"base": str(cwd), "basis": "cwd_is_case_dir", "exists": True}
    if root is not None:
        p = Path(root).expanduser().resolve()
        return {"base": str(p), "basis": "--root", "exists": p.is_dir()}
    ws_path = CONFIG_DIR / "workspace.json"
    try:
        ws = json.loads(ws_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        ws = {}
    if not isinstance(ws, dict):
        raise ValueError("workspace.json 必须为 JSON 对象")
    configured_root = ws.get("case_root")
    depth = ws.get("search_depth", 3)
    template = ws.get("new_case_dir_template") or DEFAULT_CASE_TEMPLATE
    if (configured_root is not None and not isinstance(configured_root, str)
            or type(depth) is not int or depth < 1 or not isinstance(template, str)):
        raise ValueError("workspace.json 的 case_root、search_depth 或 new_case_dir_template 格式有误")
    base = Path(configured_root).expanduser().resolve() if configured_root else cwd
    return {"base": str(base), "basis": "workspace.case_root" if configured_root else "cwd",
            "exists": base.is_dir(), "search_depth": depth, "new_case_dir_template": template}


def looks_like_case_dir(path: Path) -> bool:
    return (any((path / hint).is_file() for hint in CASE_DIR_HINTS)
            or bool(CASE_DIR_RE.match(path.name) or case_no_keys(path.name)))


def iter_case_dirs(base: Path, depth: int):
    if looks_like_case_dir(base):
        yield base
        return
    base_depth = len(base.parts)
    for cur, dirs, _ in os.walk(base):
        curp = Path(cur)
        if len(curp.parts) - base_depth >= depth:
            dirs[:] = []
        for d in list(dirs):
            p = curp / d
            if p.is_symlink():
                dirs.remove(d)
                continue
            if looks_like_case_dir(p):
                yield p
                dirs.remove(d)  # 不再深入案件目录内部


def read_case_meta(case_dir: Path) -> Dict[str, str]:
    meta: Dict[str, str] = {}
    yml = case_dir / "case.yaml"
    if not yml.is_file():
        yml = next(iter(sorted(case_dir.glob("00*/case.yaml"))), None)
    if yml and yml.is_file():
        try:
            text = yml.read_text(encoding="utf-8")
            for key in ("法院案号", "案件名称", "目录标识"):
                m = re.search(rf"^[ \t]*{key}:[ \t]*['\"]?([^\n'\"]+)['\"]?[ \t]*$", text, re.M)
                if m:
                    meta[key] = m.group(1).strip()
        except (OSError, UnicodeError):
            pass
    info = case_dir / "案件信息.md"
    if info.exists():
        try:
            meta["案件信息.md"] = info.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            pass
    return meta


def case_dir_numbers(case_dir, meta):
    labeled = re.findall(
        r"^[ \t]*(?:[-*|][ \t]*)?(?:\*\*)?(?:法院案号|案号)(?:\*\*)?[ \t]*[:：|]([^|\n]+)",
        meta.get("案件信息.md", ""), re.M,
    )
    return set(case_no_keys(" ".join([case_dir.name, meta.get("法院案号", ""), *labeled])))


def match_case_dir(base: Path, case_no: str, parties: List[str], depth: int) -> Dict[str, Any]:
    hits: List[Dict[str, Any]] = []
    names = [norm_case_no(party) for party in parties if party.strip()]
    for directory in iter_case_dirs(base, depth):
        meta = read_case_meta(directory)
        numbers = case_dir_numbers(directory, meta)
        text = norm_case_no(" ".join([directory.name, meta.get("案件名称", ""), meta.get("案件信息.md", "")]))
        if case_no in numbers:
            by = "case_no"
        elif names and all(name in text for name in names):
            by = "parties"
        else:
            continue
        hits.append({"dir": str(directory), "by": by, "case_numbers": sorted(numbers)})
    exact = [hit for hit in hits if hit["by"] == "case_no"]
    return {"dir": exact[0]["dir"] if len(exact) == 1 else None,
            "by": "case_no" if exact else "parties" if hits else None,
            "candidates": sorted(hits, key=lambda hit: (hit["by"], hit["dir"]))}


def court_subdir(case_dir: Path) -> Path:
    if not case_dir.is_dir():
        return case_dir  # 新建案件目录：apply 时再创建，并按案卷惯例建 08 子目录
    for sub in sorted(case_dir.iterdir()):
        if sub.is_dir() and not sub.is_symlink() and (
            sub.name.startswith(COURT_SUBDIR_HINTS[:1]) or any(h in sub.name for h in COURT_SUBDIR_HINTS[1:])
        ):
            return sub
    return case_dir


# ---------------------------------------------------------------- 命名
def doc_title(raw_name: str) -> str:
    stem = Path(raw_name).stem
    stem = re.sub(r"\s+", " ", stem).strip()
    return stem or "未知文书"


def existing_convention(target_dir: Path) -> str:
    """看目标目录里已有 PDF 的命名惯例：'yymmdd' | 'legacy'（…_YYYYMMDD收）| 'none'。"""
    names = [p.name for p in target_dir.glob("*.pdf")] if target_dir.is_dir() else []
    if any(re.search(r"_\d{8}收", n) for n in names):
        return "legacy"
    if any(CONVENTION_RE.match(n) for n in names):
        return "yymmdd"
    return "none"


def build_filename(title: str, target_dir: Path, received: dt.date, case_short: str, suffix: str) -> Dict[str, str]:
    """返回 {name, convention, note}。默认对齐案卷惯例 YYMMDD + 标题。"""
    conv = existing_convention(target_dir)
    clean = ILLEGAL.sub("", title).strip() or "未知文书"
    ymd = received.strftime("%Y%m%d")
    if conv in {"legacy", "none"}:
        name = f"{clean}（{ILLEGAL.sub('', case_short)}）_{ymd}收{suffix}"
    else:
        name = f"{received.strftime('%y%m%d')} {clean}{suffix}"
    return {"name": name, "convention": conv if conv != "none" else "legacy(default)"}


def unique_path(target: Path, used: set) -> Path:
    if not os.path.lexists(target) and target not in used:
        return target
    stem, suf = target.stem, target.suffix
    for i in range(2, 100):
        cand = target.with_name(f"{stem}_{i}{suf}")
        if not os.path.lexists(cand) and cand not in used:
            return cand
    raise ValueError("too_many_duplicates")


def inside(path: Path, base: Path) -> bool:
    return path == base or base in path.parents


def read_json_object(path: Path) -> Dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"预期 JSON 对象：{path.name}")
    return value


def file_state(path: Path) -> List[int]:
    state = path.stat()
    return [state.st_dev, state.st_ino, state.st_size, state.st_mtime_ns]


# ---------------------------------------------------------------- plan/apply
def plan(manifest_path: Path, case_no: str, parties: List[str], root: Optional[Path],
         received: dt.date, cwd: Path, rename: Optional[str], case_choice: Optional[Path] = None,
         new_case: bool = False) -> Dict[str, Any]:
    manifest_path = manifest_path.resolve()
    manifest = read_json_object(manifest_path)
    docs = manifest.get("documents") or []
    if manifest.get("status") not in {"downloaded", "partial"} or not isinstance(docs, list) or not docs:
        raise ValueError("清单须包含已下载的文书")
    base_info = resolve_base(root, cwd)
    base = Path(base_info["base"])
    numbers = case_no_keys(case_no)
    out: Dict[str, Any] = {
        "tool": "court-sms/archive_document", "mode": "plan", "date": received.isoformat(),
        "base": base_info, "case_no": numbers[0] if len(numbers) == 1 else case_no,
        "parties": parties, "manifest_path": str(manifest_path), "manifest_state": file_state(manifest_path),
    }
    if len(numbers) != 1:
        return {**out, "status": "case_number_required", "next": "保留暂存，先从原文书核对唯一完整案号"}
    if not base_info["exists"]:
        return {**out, "status": "base_missing", "next": "修正 case_root 或传 --root"}
    case_no = numbers[0]
    match = match_case_dir(base, case_no, parties, base_info.get("search_depth", 3))
    out["match"] = match
    case_dir = Path(match["dir"]) if match["dir"] else None
    if case_choice is not None:
        case_dir = case_choice.expanduser().resolve()
        if not inside(case_dir, base) or not case_dir.is_dir() or not looks_like_case_dir(case_dir):
            raise ValueError("--case-dir 须为归档基准内的既有案件目录")
        match.update(dir=str(case_dir), by="confirmed_case_dir")
    elif match["by"] == "case_no" and new_case:
        raise ValueError("已存在同案号候选，须明确选择已有案卷")
    elif base_info["basis"] == "cwd_is_case_dir":
        known_numbers = case_dir_numbers(base, read_case_meta(base))
        if case_no in known_numbers:
            case_dir = base
            match.update(dir=str(base), by="cwd_is_case_dir")
        elif not known_numbers:
            return {**out, "status": "case_selection_required",
                    "next": "当前案件目录无可核对的案号。先核对归属，确认后以 --case-dir 选择目录"}
        else:
            return {**out, "status": "case_selection_required",
                    "next": "当前案卷的案号不同，核对关联后以 --case-dir 选择目录"}
    if case_dir is None:
        if match["candidates"] and (match["by"] == "case_no" or not new_case):
            return {**out, "status": "case_selection_required",
                    "next": "核对候选案卷后传 --case-dir；确认是独立新案时可传 --new-case"}
        template = base_info.get("new_case_dir_template", DEFAULT_CASE_TEMPLATE)
        name = ILLEGAL.sub("", template.replace("{案号}", case_no)
                           .replace("{当事人与案由}", " ".join(parties) or "当事人未明")).strip()
        if not name or name in {".", ".."} or os.path.lexists(base / name):
            return {**out, "status": "case_selection_required", "next": "新建目录名无效或已存在，请核对目标案卷"}
        case_dir = base / name
        match.update(dir=str(case_dir), by="new_case")
    creating = match["by"] == "new_case"
    dir_numbers = case_dir_numbers(case_dir, read_case_meta(case_dir)) if not creating else set()
    cross_case = bool(dir_numbers and case_no not in dir_numbers)
    out["warnings"] = [f"本次案号 {case_no} 与案卷案号 {'、'.join(sorted(dir_numbers))} 不同"] if cross_case else []
    target = case_dir / "08 - 🏛️ 法院送达" if creating else court_subdir(case_dir)
    out.update(will_create_case_dir=creating, target_dir=str(target),
               target_identity=None if creating else file_state(target)[:2])
    items = []
    used_paths = set()
    seen_sources = set()
    seen_ids = set()
    for document in docs:
        if not isinstance(document, dict) or not isinstance(document.get("file"), str):
            raise ValueError("文书清单须为每份文书提供文件路径")
        source = Path(document["file"])
        src = (manifest_path.parent / source).resolve(strict=True)
        if not src.is_file() or src in seen_sources:
            raise ValueError("文书文件缺失或路径重复")
        seen_sources.add(src)
        suffix = src.suffix.lower()
        validate_file(src, suffix)
        state = file_state(src)
        doc_id = document.get("document_id")
        if not isinstance(doc_id, str) or not doc_id.strip():
            doc_id = "local-" + hashlib.sha256(str(src).encode("utf-8")).hexdigest()[:24]
        if doc_id in seen_ids:
            raise ValueError("文书编号重复，须先核对清单")
        seen_ids.add(doc_id)
        title = doc_title(document.get("name") or src.name)
        title_for_file = f"{case_no} {title}" if cross_case else title
        if rename:
            name = ILLEGAL.sub("", rename).strip() + suffix
            if name == suffix:
                raise ValueError("文书名不能为空")
            conv = "override"
        else:
            fn = build_filename(title_for_file, target, received, case_dir.name, suffix)
            name, conv = fn["name"], fn["convention"]
        dest = unique_path(target / name, used_paths)
        used_paths.add(dest)
        items.append({"source": str(src), "source_state": state, "title": title,
                      "court_name": document.get("court_name"), "document_id": doc_id,
                      "dest": str(dest), "name": dest.name, "convention": conv, "bytes": state[2]})
    out["items"] = items
    out["status"] = "planned"
    return out


def apply_plan(p: Dict[str, Any], move: bool = True) -> Dict[str, Any]:
    if p.get("tool") != "court-sms/archive_document" or p.get("status") != "planned" or not p.get("items"):
        raise ValueError("apply 需要一份已核对的 planned 计划")
    if file_state(Path(p["manifest_path"])) != p["manifest_state"]:
        raise ValueError("下载清单在规划后有变化，请重新规划")
    base = Path(p["base"]["base"])
    case_dir = Path(p["match"]["dir"])
    target = Path(p["target_dir"])
    creating = p["will_create_case_dir"]
    if (not base.is_dir() or base.resolve() != base or not inside(case_dir, base)
            or not inside(target, case_dir) or target.resolve() != target):
        raise ValueError("归档目标已变化，请重新规划")
    if creating:
        if case_dir.parent != base or target.parent != case_dir or os.path.lexists(case_dir):
            raise ValueError("新建案卷目标已变化，请重新规划")
    elif not target.is_dir() or file_state(target)[:2] != p["target_identity"]:
        raise ValueError("归档目录已变化，请重新规划")
    for item in p["items"]:
        source, dest = Path(item["source"]), Path(item["dest"])
        if (source.resolve() != source or not source.is_file() or file_state(source) != item["source_state"]
                or dest.parent != target or dest.suffix.lower() != source.suffix.lower() or os.path.lexists(dest)):
            raise ValueError("文书或目标文件已变化，请重新规划")
    created = []
    folders = []
    try:
        if creating:
            for folder in (case_dir, target):
                folder.mkdir(mode=0o700)
                folders.append(folder)
        for item in p["items"]:
            source, dest = Path(item["source"]), Path(item["dest"])
            with source.open("rb") as incoming:
                with os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as outgoing:
                    created.append(dest)
                    shutil.copyfileobj(incoming, outgoing)
            if file_state(source) != item["source_state"] or dest.stat().st_size != item["bytes"]:
                raise ValueError("复制期间源文件有变化，请重新规划")
    except (OSError, ValueError):
        for dest in reversed(created):
            dest.unlink()
        for folder in reversed(folders):
            folder.rmdir()
        raise
    done = []
    for item in p["items"]:
        source_status = "retained"
        if move:
            source = Path(item["source"])
            try:
                if file_state(source) == item["source_state"]:
                    source.unlink()
                    source_status = "moved"
            except OSError:
                pass
        done.append({**item, "status": "archived", "source_status": source_status,
                     "dest_state": file_state(Path(item["dest"]))})
    return {**p, "items": done, "status": "archived", "mode": "applied"}


def write_record(p: Dict[str, Any], info: Dict[str, Any], service_files: List[Path]) -> Dict[str, Any]:
    if p.get("tool") != "court-sms/archive_document" or p.get("status") != "archived" or not p.get("items"):
        raise ValueError("record 需要 apply 生成的归档回执")
    if not isinstance(info.get("sms_raw"), str):
        raise ValueError("记录输入须提供短信原文 sms_raw，纯链接可留空")
    context_notes = info.get("context_notes", [])
    if not isinstance(context_notes, list) or any(
        not isinstance(note, str) or not note.strip() for note in context_notes
    ):
        raise ValueError("context_notes 须为非空字符串组成的数组")
    received_at = info.get("received_at")
    if received_at is not None:
        if not isinstance(received_at, str) or dt.datetime.fromisoformat(received_at.replace("Z", "+00:00")).tzinfo is None:
            raise ValueError("received_at 须为带时区的 ISO 8601 时间或 null")
    base = Path(p["base"]["base"])
    items = p["items"]
    archived = {}
    for item in items:
        dest = Path(item["dest"])
        if item.get("status") != "archived" or not dest.is_file() or file_state(dest) != item["dest_state"]:
            raise ValueError("归档回执中的文件缺失或有变化")
        archived[item["document_id"]] = str(dest.relative_to(base))
    evidence_by_doc: Dict[str, Dict[str, Any]] = {}
    for path in service_files:
        evidence = read_json_object(path)
        doc_id = evidence.get("document_id")
        recipient = evidence.get("recipient_id")
        if not isinstance(doc_id, str) or doc_id not in archived:
            raise ValueError("送达证据的文书 ID 不在本次归档回执中")
        if not isinstance(recipient, str) or not recipient.strip():
            raise ValueError("送达证据须有受送达人 ID")
        by_recipient = evidence_by_doc.setdefault(doc_id, {})
        if recipient in by_recipient:
            raise ValueError("每个文书和受送达人的组合须合并到同一证据输入")
        by_recipient[recipient] = assess_service(evidence)
    pending = {"status": "pending", "served_on": None, "evidence_refs": [], "reason": "未取得该文书送达凭证"}
    documents = []
    for item in items:
        doc_id = item["document_id"]
        base_fields = {
            "document_id": doc_id, "title": item["title"], "target_path": archived[doc_id],
            "type": None, "sent_at": None, "sent_at_source": None, "received_at": received_at,
            "time_clues": [], "deadline_status": "pending", "deadline_basis": None,
            "appeal_deadline": None, "appeal_days_remaining": None, "payment_due": None,
        }
        for recipient, service in evidence_by_doc.get(doc_id, {None: pending}).items():
            documents.append({**base_fields, "recipient_id": recipient, "service": service})
    case_no = p["case_no"]
    now = dt.datetime.now().astimezone()
    case_tail = re.sub(r"\D", "", case_no)[-4:] or "0000"
    rid = f"{now:%Y%m%d_%H%M%S}_{case_tail}"
    manifest_path = Path(p["manifest_path"])
    if file_state(manifest_path) != p["manifest_state"]:
        raise ValueError("下载清单在规划后有变化")
    man = read_json_object(manifest_path)
    court = next((item["court_name"] for item in items if item.get("court_name")), None)
    status = man.get("status")
    rec = {
        "id": rid, "timestamp": now.isoformat(timespec="seconds"),
        "sms_raw": info["sms_raw"],
        "parsed": {"type": "document_delivery", "case_number": case_no, "parties": p["parties"], "court": court,
                   "sent_at": None, "received_at": received_at},
        "download": {
            "source_url": info.get("source_url"),
            "method": man.get("method", "cli"), "status": "success" if status == "downloaded" else status,
            "document_title": items[0]["title"] if len(items) == 1 else None,
            "direct_api": man.get("direct_api"), "identity": {k: v for k, v in (man.get("identity") or {}).items()
                                                                if k in {"status", "reason", "attempts_used", "attempts_limit", "next_action"}},
            "receipt": man.get("receipt", {"status": "not_requested"}),
            "api_response": {"c_fymc": court, "documents": [
                {"c_wsmc": item["title"], "c_wsbh": item["document_id"]} for item in items]},
            "manifest_path": p["manifest_path"],
        },
        "archive": {
            "matched_case": Path(p["match"]["dir"]).name,
            "target_path": next(iter(archived.values())) if len(items) == 1 else None,
            "root": str(base),
            "context_notes": list(dict.fromkeys([*p.get("warnings", []), *context_notes])),
            "summary": None,
        },
    }
    if len(documents) == 1:
        rec["document"] = documents[0]
    else:
        rec["documents"] = documents
    ARCHIVE_DIR.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ARCHIVE_DIR) as staging:
        pending_path = Path(staging) / "record.json"
        with os.fdopen(os.open(pending_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as stream:
            out_path = unique_path(ARCHIVE_DIR / f"{rid}.json", set())
            rec["id"] = out_path.stem
            json.dump(rec, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.link(pending_path, out_path)
    return {"status": "recorded", "record_path": str(out_path), "document_count": len(items)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    planner = sub.add_parser("plan")
    planner.add_argument("--manifest", type=Path, required=True)
    planner.add_argument("--case-no", default="")
    planner.add_argument("--party", action="append", default=[])
    planner.add_argument("--root", type=Path)
    planner.add_argument("--received", help="接收日 YYYY-MM-DD（默认今天）")
    planner.add_argument("--rename", help="覆盖文书名（不含扩展名）")
    selection = planner.add_mutually_exclusive_group()
    selection.add_argument("--case-dir", type=Path, help="经核对的既有案卷路径")
    selection.add_argument("--new-case", action="store_true", help="已核对同名候选，确认是独立新案")
    apply = sub.add_parser("apply")
    apply.add_argument("--plan-json", type=Path, required=True)
    apply.add_argument("--copy", action="store_true", help="保留暂存文件")
    record = sub.add_parser("record")
    record.add_argument("--applied-json", type=Path, required=True)
    record.add_argument("--input", type=Path, required=True, help="私密 JSON，含短信、接收时间、链接和案卷核对备注")
    evidence = record.add_mutually_exclusive_group(required=True)
    evidence.add_argument("--service-file", type=Path, action="append", default=[],
                          help="各文书与受送达人的证据输入，可重复传入")
    evidence.add_argument("--service-pending", action="store_true", help="本批未取得可传入的证据，记录待核验")
    args = ap.parse_args()
    try:
        if args.cmd == "plan":
            received = dt.date.fromisoformat(args.received) if args.received else dt.date.today()
            out = plan(args.manifest, args.case_no, args.party, args.root, received, Path.cwd(),
                       args.rename, args.case_dir, args.new_case)
        elif args.cmd == "apply":
            out = apply_plan(read_json_object(args.plan_json), move=not args.copy)
        else:
            out = write_record(read_json_object(args.applied_json), read_json_object(args.input), args.service_file)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("status") in {"planned", "archived", "recorded"} else 2
    except (ValueError, OSError, KeyError, TypeError, PermanentApiError) as error:
        print(json.dumps({"status": "error", "reason": f"{type(error).__name__}: {error}"}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
