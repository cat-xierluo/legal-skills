#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""archive_document.py — 归档目录解析 + 命名 + 移动 + 内部记录骨架（court-sms 第四步）

把 SKILL.md 第二步/第四步里原本靠 Agent 手工判断的三件事固化为代码：
  1. 归档基准目录判定（案件工作区 > --root > workspace.case_root > cwd）
  2. 案件目录匹配（案号优先 → 当事人 → 不命中时按模板新建或 --no-create 停下）
  3. 文书命名（对齐案卷既有惯例；默认 {YYMMDD} {标题}.pdf）与落盘
并生成 archive/ 内部记录的骨架（含 sms_raw、parsed、download、archive 字段），
送达证据与期限字段留空由 Agent 按服务规则核对后补填。

默认 **dry-run**（只打印计划，不动文件）；加 --apply 才真正移动。绝不修改案件信息.md / case.yaml。

用法：
  python3 scripts/archive_document.py plan  --manifest <download-manifest.json> --case-no "<案号>" [--party 甲 --party 乙] [--root <基准目录>]
  python3 scripts/archive_document.py apply  ...（同上）
  python3 scripts/archive_document.py record --plan-json <上一步输出的 JSON> --sms "<短信原文>" --received-at <ISO> [--service-file <送达证据json>]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

SKILL_DIR = Path(__file__).resolve().parents[1]
CONFIG_DIR = SKILL_DIR / "config"
ARCHIVE_DIR = SKILL_DIR / "archive"

CASE_DIR_RE = re.compile(r"^(\d{6}(?:-[A-Za-z0-9]+)?)\s")
CASE_NO_RE = re.compile(r"[（(〔\[]\s*(\d{4})\s*[）)〕\]]\s*([\u4e00-\u9fa5A-Za-z]{1,8}\d{0,4})\s*([\u4e00-\u9fa5]{1,6})\s*(\d+)\s*号")
COURT_SUBDIR_HINTS = ("08", "法院送达", "court", "送达")
CASE_DIR_HINTS = ("案件信息.md", "case.yaml")
ILLEGAL = re.compile(r'[<>:"|*?\\/\x00-\x1f]')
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
    if root is not None:
        p = Path(root).expanduser()
        return {"base": str(p), "basis": "--root", "exists": p.is_dir()}
    if looks_like_case_dir(cwd):
        return {"base": str(cwd), "basis": "cwd_is_case_dir", "exists": True}
    ws_path = CONFIG_DIR / "workspace.json"
    if ws_path.exists():
        try:
            ws = json.loads(ws_path.read_text(encoding="utf-8"))
            cr = ws.get("case_root")
            if cr:
                p = Path(str(cr)).expanduser()
                return {"base": str(p), "basis": "workspace.case_root", "exists": p.is_dir(),
                        "search_depth": int(ws.get("search_depth", 3)),
                        "new_case_dir_template": ws.get("new_case_dir_template") or "{案号} {当事人与案由}"}
        except (OSError, ValueError):
            pass
    return {"base": str(cwd), "basis": "cwd", "exists": True, "search_depth": 3,
            "new_case_dir_template": "{案号} {当事人与案由}"}


def looks_like_case_dir(path: Path) -> bool:
    return any((path / h).exists() for h in CASE_DIR_HINTS) or bool(CASE_DIR_RE.match(path.name))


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
            if looks_like_case_dir(p):
                yield p
                dirs.remove(d)  # 不再深入案件目录内部


def read_case_meta(case_dir: Path) -> Dict[str, str]:
    meta: Dict[str, str] = {}
    yml = None
    for c in case_dir.glob("0* - */case.yaml"):
        yml = c
        break
    if yml and yml.exists():
        try:
            text = yml.read_text(encoding="utf-8")
            for key in ("法院案号", "案件名称", "目录标识"):
                m = re.search(rf"^\s*{key}:\s*['\"]?([^\n'\"]+)['\"]?\s*$", text, re.M)
                if m:
                    meta[key] = m.group(1).strip()
        except OSError:
            pass
    info = case_dir / "案件信息.md"
    if info.exists():
        try:
            meta["案件信息.md"] = info.read_text(encoding="utf-8")[:4000]
        except OSError:
            pass
    return meta


def match_case_dir(base: Path, case_no: str, parties: List[str], depth: int) -> Dict[str, Any]:
    """返回 {matched: Path|None, candidates: [...], by: ...}。不新建。"""
    if base.resolve() == Path.cwd().resolve() and looks_like_case_dir(base):
        return {"matched": base, "by": "cwd_is_case_dir", "candidates": []}
    keys = case_no_keys(case_no) if case_no else []
    hits: List[Dict[str, Any]] = []
    for d in iter_case_dirs(base, depth):
        meta = read_case_meta(d)
        blob = norm_case_no(" ".join([d.name, meta.get("法院案号", ""), meta.get("案件名称", ""), meta.get("案件信息.md", "")[:1500]]))
        by = None
        if keys and any(k in blob for k in keys):
            by = "case_no"
        elif parties and all(p in blob for p in parties) and len(parties) >= 1:
            by = "parties"
        if by:
            hits.append({"dir": str(d), "by": by, "mtime": os.path.getmtime(d),
                         "法院案号": meta.get("法院案号"), "案件名称": meta.get("案件名称")})
    hits.sort(key=lambda h: h["mtime"], reverse=True)
    # 案号命中优先于当事人命中
    hits.sort(key=lambda h: 0 if h["by"] == "case_no" else 1)
    matched = Path(hits[0]["dir"]) if hits else None
    return {"matched": matched, "by": hits[0]["by"] if hits else None, "candidates": hits[:5]}


def court_subdir(case_dir: Path) -> Path:
    if not case_dir.is_dir():
        return case_dir  # 新建案件目录：apply 时再创建，并按案卷惯例建 08 子目录
    for sub in sorted(case_dir.iterdir()):
        if sub.is_dir() and (sub.name.startswith(COURT_SUBDIR_HINTS[:1]) or any(h in sub.name for h in COURT_SUBDIR_HINTS[1:])):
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


def build_filename(title: str, target_dir: Path, received: dt.date, case_no: str, case_short: str) -> Dict[str, str]:
    """返回 {name, convention, note}。默认对齐案卷惯例 YYMMDD + 标题。"""
    conv = existing_convention(target_dir)
    clean = ILLEGAL.sub("", title).strip() or "未知文书"
    ymd = received.strftime("%Y%m%d")
    if conv == "legacy":
        name = f"{clean}（{case_short}）_{ymd}收.pdf"
    else:
        name = f"{received.strftime('%y%m%d')} {clean}.pdf"
    return {"name": name, "convention": conv if conv != "none" else "yymmdd(default)",
            "note": "文件名已对齐案卷既有惯例；如与项目 OutputStandards 冲突，以项目规则为准并 --rename 覆盖"}


def unique_path(target: Path) -> Path:
    if not target.exists():
        return target
    stem, suf = target.stem, target.suffix
    for i in range(2, 100):
        cand = target.with_name(f"{stem}_{i}{suf}")
        if not cand.exists():
            return cand
    raise RuntimeError("too_many_duplicates")


# ---------------------------------------------------------------- plan/apply
def plan(manifest_path: Path, case_no: str, parties: List[str], root: Optional[Path],
         received: dt.date, cwd: Path, rename: Optional[str]) -> Dict[str, Any]:
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    docs = manifest.get("documents") or []
    if not docs:
        raise ValueError("manifest 含 0 份已下载文书；status=" + str(manifest.get("status")))
    base_info = resolve_base(root, cwd)
    base = Path(base_info["base"])
    out: Dict[str, Any] = {
        "tool": "court-sms/archive_document", "mode": "plan", "date": received.isoformat(),
        "base": base_info, "case_no": case_no, "parties": parties,
    }
    if not base_info["exists"]:
        out["status"] = "base_missing"
        out["next"] = "修正 case_root（config/workspace.json）或传 --root；不要在 cwd 兜底新建案件"
        return out
    m = match_case_dir(base, case_no, parties, int(base_info.get("search_depth", 3)))
    out["match"] = {"by": m["by"], "dir": str(m["matched"]) if m["matched"] else None, "candidates": m["candidates"]}
    if not m["matched"]:
        tmpl = base_info.get("new_case_dir_template") or "{案号} {当事人与案由}"
        if base_info["basis"] == "cwd_is_case_dir":
            m["matched"] = base
        else:
            if base_info["basis"] == "cwd":
                out["status"] = "no_match_in_cwd"
                out["next"] = ("cwd 既不是案件目录、又未配置 case_root，且其中未找到案号/当事人匹配的案件目录。"
                               "请传 --root 指向案件库根目录，或先用 new-case 建档；不要凭「未知案号」建目录")
                return out
            name = tmpl.replace("{案号}", case_no or "未知案号").replace("{当事人与案由}", " ".join(parties) or "当事人未明")
            m["matched"] = base / ILLEGAL.sub("", name).strip()
            out["will_create_case_dir"] = True
    case_dir = m["matched"]
    if out.get("will_create_case_dir"):
        out["case_dir_to_create"] = str(case_dir)
        case_dir = case_dir / "08 - 🏛️ 法院送达"  # 新建案件按 12 层结构落 08 子目录
    meta = read_case_meta(case_dir) if case_dir.exists() else {}
    out["case_meta"] = {k: v for k, v in meta.items() if k != "案件信息.md"}
    # 同名陷阱提示：目录短码与案号年份不一致 / 法院案号不同
    warn = []
    dir_keys = case_no_keys(meta.get("法院案号", "")) + case_no_keys(case_dir.name)
    new_keys = case_no_keys(case_no)
    if dir_keys and new_keys and not (set(dir_keys) & set(new_keys)):
        warn.append(f"目录 case.yaml 法院案号={meta['法院案号']} 与本次送达案号不同，可能为跨法院/多程序或同名当事人，请在报告「与现有项目的关系」中说明")
    out["warnings"] = warn
    target = court_subdir(case_dir)
    case_short = case_dir.name
    items = []
    for d in docs:
        src = Path(d["file"])
        if not src.exists():
            items.append({"source": str(src), "status": "source_missing", "title": d.get("name")})
            continue
        title = doc_title(d.get("name") or src.name)
        if rename:
            name = ILLEGAL.sub("", rename) + src.suffix.lower()
            conv = "override"
        else:
            fn = build_filename(title, target, received, case_no, case_short)
            name, conv = fn["name"], fn["convention"]
        items.append({"source": str(src), "title": title, "court_name": d.get("court_name"),
                      "document_id": d.get("document_id"), "dest": str(target / name),
                      "name": name, "convention": conv, "bytes": src.stat().st_size})
    out["target_dir"] = str(target)
    out["items"] = items
    out["status"] = "planned" if any(i.get("dest") for i in items) else "no_movable_items"
    return out


def apply_plan(p: Dict[str, Any], move: bool = True) -> Dict[str, Any]:
    if p.get("status") not in {"planned", "base_missing"}:
        return p
    if p.get("status") == "base_missing":
        return p
    target = Path(p["target_dir"])
    if p.get("will_create_case_dir"):
        target.mkdir(parents=True, exist_ok=True)
    done = []
    for it in p["items"]:
        if not it.get("dest"):
            continue
        dest = unique_path(Path(it["dest"]))
        if move:
            shutil.move(it["source"], dest)
        else:
            shutil.copy2(it["source"], dest)
        done.append({**it, "dest": str(dest), "status": "archived"})
    p["items"] = done
    p["status"] = "archived"
    p["mode"] = "applied"
    return p


def write_record(p: Dict[str, Any], sms_raw: str, received_at: str, case_no: str, parties: List[str],
                 source_url: str, manifest_path: Optional[Path], service_file: Optional[Path]) -> Dict[str, Any]:
    ARCHIVE_DIR.mkdir(mode=0o700, exist_ok=True)
    now = dt.datetime.now().astimezone()
    case_tail = re.sub(r"\D", "", case_no)[-4:] or "0000"
    rid = f"{now:%Y%m%d_%H%M%S}_{case_tail}"
    man = json.loads(Path(manifest_path).read_text(encoding="utf-8")) if manifest_path and Path(manifest_path).exists() else {}
    svc = json.loads(Path(service_file).read_text(encoding="utf-8")) if service_file and Path(service_file).exists() else None
    rec = {
        "id": rid, "timestamp": now.isoformat(timespec="seconds"),
        "sms_raw": sms_raw,
        "parsed": {"type": "document_delivery", "case_number": case_no, "parties": parties, "court": None,
                   "sent_at": None, "received_at": received_at},
        "download": {
            "source_url": source_url, "params": man.get("params") or {k: v for k, v in (man.get("delivery_params") or {}).items()},
            "method": "cli", "status": "success" if man.get("status") == "downloaded" else (man.get("status") or "unknown"),
            "document_title": [d.get("name") for d in man.get("documents", [])],
            "direct_api": man.get("direct_api"), "identity": {k: v for k, v in (man.get("identity") or {}).items()
                                                                if k in {"status", "reason", "attempts_used", "attempts_limit", "next_action"}},
            "receipt": man.get("receipt", {"status": "not_requested"}),
            "api_response": {"c_fymc": next((d.get("court_name") for d in man.get("documents", []) if d.get("court_name")), None),
                             "documents": [{"c_wsmc": d.get("name"), "c_wsbh": d.get("document_id")} for d in man.get("documents", [])]},
            "manifest_path": str(manifest_path) if manifest_path else None,
        },
        "document": {
            "type": None, "sent_at": None, "sent_at_source": None, "received_at": received_at,
            "document_id": next((d.get("document_id") for d in man.get("documents", []) if d.get("document_id")), None),
            "recipient_id": None, "time_clues": [],
            "service": (svc or {"status": "pending", "served_on": None, "evidence_refs": [], "reason": "未取得该文书送达凭证"}),
            "deadline_status": "pending", "deadline_basis": None,
            "appeal_deadline": None, "appeal_days_remaining": None, "payment_due": None,
        },
        "archive": {
            "matched_case": Path(p.get("match", {}).get("dir") or "").name or None,
            "target_path": [str(Path(i["dest"]).relative_to(p["base"])) if str(i["dest"]).startswith(str(p["base"])) else i["dest"] for i in p.get("items", [])],
            "root": p.get("base", {}).get("base"),
            "context_notes": p.get("warnings", []),
            "summary": None,
        },
    }
    path = ARCHIVE_DIR / f"{rid}.json"
    with path.open("x", encoding="utf-8") as f:
        os.chmod(path, 0o600)
        f.write(json.dumps(rec, ensure_ascii=False, indent=2) + "\n")
    return {"record_path": str(path), "record": rec}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "apply"):
        s = sub.add_parser(name)
        s.add_argument("--manifest", type=Path, required=True)
        s.add_argument("--case-no", default="")
        s.add_argument("--party", action="append", default=[])
        s.add_argument("--root", type=Path)
        s.add_argument("--received", help="接收日 YYYY-MM-DD（默认今天）")
        s.add_argument("--rename", help="覆盖文书名（不含扩展名）")
        s.add_argument("--copy", action="store_true", help="复制而非移动")
    r = sub.add_parser("record")
    r.add_argument("--plan-json", type=Path, required=True)
    r.add_argument("--sms", required=True)
    r.add_argument("--received-at", required=True)
    r.add_argument("--source-url", default="")
    r.add_argument("--manifest", type=Path)
    r.add_argument("--service-file", type=Path)
    args = ap.parse_args()
    try:
        if args.cmd in ("plan", "apply"):
            received = dt.date.fromisoformat(args.received) if args.received else dt.date.today()
            p = plan(args.manifest, args.case_no, args.party, args.root, received, Path.cwd(), args.rename)
            if args.cmd == "apply":
                p = apply_plan(p, move=not args.copy)
            print(json.dumps(p, ensure_ascii=False, indent=2))
            return 0 if p.get("status") in {"planned", "archived"} else 2
        pj = json.loads(args.plan_json.read_text(encoding="utf-8"))
        out = write_record(pj, args.sms, args.received_at, pj.get("case_no", ""), pj.get("parties", []),
                           args.source_url, args.manifest, args.service_file)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError) as error:
        print(json.dumps({"status": "error", "reason": f"{type(error).__name__}: {error}"}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
