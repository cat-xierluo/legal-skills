#!/usr/bin/env python3
"""
钉钉 AI 听记 —— 本地归档 + 增量同步

将 dws 中的 AI 听记同步到本技能 archive/ 目录，仅拉取新增内容（增量）。
每条听记存为:
    archive/<YYMMDD>_<标题>/meta.json     # 列表元数据 + 摘要/关键词/待办
    archive/<YYMMDD>_<标题>/transcript.md # 语音转写逐字稿（已翻页拉全）
目录名格式：日期(YYMMDD，如 260508) + 下划线 + 听记标题（文件系统安全化）。

同步状态记录在:
    archive/index.json              # last_sync(上次同步时间) + synced_uuids(已同步集合) + uuid_to_dir(uuid→目录名映射)

增量原理: 用 index.json 里的 last_sync 作为 dws `minutes list all --start` 的参数，
          服务端只返回该时间之后的听记；本地已存在的 uuid 跳过，避免重复拉取。
          目录名虽可读化，但去重与增量判定仍以 uuid 为准，通过 uuid_to_dir 回溯目录。

登记规则: 只有逐字稿拉取成功且落盘产物完整（meta.json + transcript.md 校验通过）
          的听记才会写入 synced_uuids。逐字稿获取失败、为空或写盘残缺时，
          该条不登记、last_sync 不推进，下次重跑自动重试补齐，避免"假成功"丢条目。

用法:
    python sync.py                  # 增量同步（默认 archive/ 相对 skill 根）
    python sync.py --archive-dir /path/to/archive
    python sync.py --full          # 忽略 last_sync，全量重扫（仍跳过已存在的 uuid）
    python sync.py --dry-run       # 预览将同步哪些，不写文件
    python sync.py --list-new      # 只输出本次新增的标题清单，不拉逐字稿
    python sync.py --no-mirror     # 本次只存档，不自动镜像到外部文件夹

自动镜像: 本次有新增存档且 config/mirror-target.local.json 存在时，
同步完成后自动调用同目录 mirror_output.py（增量 sha256，顺带补齐之前
未镜像成功的文件）；未配置镜像目标时跳过并提示，不影响存档结果。

依赖: dws CLI (PATH 中可执行)，Python 标准库。
"""

import sys
import os
import json
import subprocess
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import List, Any, Optional, Dict

# 尝试复用同目录的列表解析辅助（若存在）
_scripts_dir = Path(__file__).resolve().parent
if str(_scripts_dir) not in sys.path:
    sys.path.insert(0, str(_scripts_dir))
try:
    from minutes_list_parse import parse_list_payload
except Exception:
    parse_list_payload = None


_DWS_FAILED = False  # 任一 dws 调用失败（非零退出/超时）即置位，main 据此显式失败


def run_dws(args: List[str], dry_run: bool = False) -> Optional[Any]:
    global _DWS_FAILED
    cmd = ["dws"] + args
    if dry_run:
        print(f"  [dry-run] {' '.join(cmd)}")
        return None
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        _DWS_FAILED = True
        print(f"  [dws error] 找不到 dws 命令（PATH 问题？）: {' '.join(cmd)}", file=sys.stderr)
        return None
    except subprocess.TimeoutExpired:
        _DWS_FAILED = True
        print(f"  [timeout] {' '.join(cmd)}", file=sys.stderr)
        return None
    if proc.returncode != 0:
        _DWS_FAILED = True
        print(f"  [dws error] {proc.stderr.strip()}", file=sys.stderr)
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        # NDJSON（如 keywords 接口逐行返回）→ 透传原始文本，由调用方逐行解析
        return {"_raw": proc.stdout}


def load_index(archive_dir: Path) -> Dict[str, Any]:
    idx_path = archive_dir / "index.json"
    if idx_path.exists():
        try:
            return json.loads(idx_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"last_sync": None, "synced_uuids": [], "uuid_to_dir": {}, "updated_at": None}


def base_dirname(title: str, date_yymmdd: str) -> str:
    """生成可读基础目录名：YYMMDD_标题（文件名安全化）。"""
    # 文件名安全化：去斜杠、控制字符，压缩空白
    clean = "".join(c if c.isalnum() or c in " _-（）()．." else "_" for c in (title or "(无标题)"))
    clean = clean.strip().strip("_")
    if not clean:
        clean = "(无标题)"
    return f"{date_yymmdd}_{clean}"


def safe_suffix(uuid: str) -> str:
    """生成可安全用作文件名的短 uuid 后缀（不含路径分隔符）。"""
    cleaned = "".join(c for c in (uuid or "")[:6] if c.isalnum())
    if cleaned:
        return cleaned
    import hashlib

    return hashlib.sha256((uuid or "").encode("utf-8")).hexdigest()[:6]


def allocate_dirname(base: str, uuid: str, archive_dir: Path) -> str:
    """为本次写入排他分配目录名。

    用 mkdir(exist_ok=False) 原子占用目录名（只创建子目录，不建父目录）：
    同名路径已存在（人工稿 / 前次残稿 / 悬空链接）即 FileExistsError，换下一个名字，
    绝不覆盖既有内容。只有成功登记的条目才写进 uuid_to_dir 映射，
    因此失败条目重跑时也不会命中旧目录。
    """
    suffix = safe_suffix(uuid)
    n = 0
    while n < 100:
        cand = base if n == 0 else (f"{base}_{suffix}" if n == 1 else f"{base}_{suffix}_{n}")
        try:
            (archive_dir / cand).mkdir(exist_ok=False)
        except FileExistsError:
            n += 1
            continue
        return cand
    raise OSError(f"无法为该听记分配目录名（已尝试 {n} 个候选）")


def save_index(archive_dir: Path, index: Dict[str, Any]) -> None:
    archive_dir.mkdir(parents=True, exist_ok=True)
    (archive_dir / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def auto_mirror(archive_dir: Path) -> None:
    """同步后自动镜像到外部文件夹（调用同目录 mirror_output.py，增量 sha256）。

    - 镜像是副本操作，失败/未配置只提示，不影响已完成的存档（archive 是权威源）。
    - mirror_output.py 退出码 2 = 未配置镜像目标 → 静默降级为提示跳过。
    """
    mirror_script = _scripts_dir / "mirror_output.py"
    if not mirror_script.exists():
        print("⚠️ 未找到 mirror_output.py，跳过自动镜像。", file=sys.stderr)
        return
    print("\n🪞 自动镜像到外部文件夹 …", flush=True)
    proc = subprocess.run(
        [sys.executable, str(mirror_script), "--archive-dir", str(archive_dir)]
    )
    if proc.returncode == 2:
        print("ℹ️ 未配置镜像目标（config/mirror-target.local.json 缺失），跳过自动镜像；存档不受影响。")
    elif proc.returncode != 0:
        print(f"⚠️ 自动镜像失败（退出码 {proc.returncode}），存档已完成；可稍后单独运行 mirror_output.py 重试。", file=sys.stderr)


def list_minutes_since(start_iso: Optional[str], dry_run: bool) -> List[Dict[str, Any]]:
    """翻页拉取 list all，按 --start 过滤。返回 itemList 扁平列表。"""
    items: List[Dict[str, Any]] = []
    next_token: Optional[str] = None
    while True:
        args = ["minutes", "list", "all", "--format", "json", "--max", "50"]
        if start_iso:
            args += ["--start", start_iso]
        if next_token:
            args += ["--next-token", next_token]
        data = run_dws(args, dry_run=dry_run)
        if not data:
            break
        res = data.get("result")
        if not isinstance(res, dict):
            break  # 响应结构异常 → 不再翻页（本次结果不完整，由 _DWS_FAILED/条目级判定兜底）
        page_items = res.get("itemList", [])
        if not isinstance(page_items, list):
            page_items = []
        items.extend(page_items)
        next_token = res.get("nextToken")
        if not next_token or not res.get("hasMore"):
            break
    return items


def get_transcription(uuid: str, dry_run: bool) -> Optional[List[str]]:
    """翻页拉取完整逐字稿，返回段落文本列表（含发言人前缀）。

    返回 None 表示本条逐字稿不可用，调用方不得落盘、不得登记为已同步：
    - 任一页 dws 调用失败（报错/超时/命令缺失）或响应结构异常
    - hasNext 为真却没有后续游标，或游标重复出现（翻页不完整或会死循环）
    - 段落只有说话人前缀、正文空白，或页面缺 paragraphList / 出现畸形行
    - 游标不是非空字符串
    失败时返回 None 而不是已取到的部分段落，避免把局部结果当成完整逐字稿。
    """
    paras: List[str] = []
    cursor: Optional[str] = None
    seen_cursors: set = set()
    page_no = 0
    while True:
        args = ["minutes", "get", "transcription", "--id", uuid, "--format", "json"]
        if cursor:
            args += ["--next-token", cursor]
        data = run_dws(args, dry_run=dry_run)
        if not data:
            return None
        res = data.get("result")
        if not isinstance(res, dict):
            return None
        if "paragraphList" not in res:
            return None  # 页面缺 paragraphList → 响应畸形，逐字稿不完整
        page_paras = res.get("paragraphList")
        if not isinstance(page_paras, list):
            return None  # 畸形行：paragraphList 不是列表
        if not page_paras and page_no > 0:
            return None  # 后续页为空 → 逐字稿不完整
        for p in page_paras:
            if not isinstance(p, dict):
                return None  # 畸形行
            text = p.get("paragraph")
            if not isinstance(text, str) or not text.strip():
                return None  # 只有说话人前缀或正文空白 → 不算完整逐字稿
            sp = p.get("nickName")
            if sp is None:
                display = p.get("speakerDisplay")
                sp = display.get("nickName") if isinstance(display, dict) else None
            if sp is not None and not isinstance(sp, str):
                return None  # 畸形行：发言人字段类型不对
            paras.append(f"【{sp or '?'}】{text}")
        if not res.get("hasNext"):
            break
        next_cursor = res.get("nextToken")
        if not isinstance(next_cursor, str) or not next_cursor:
            return None  # hasNext 为真但没有后续游标 → 逐字稿不完整
        if next_cursor in seen_cursors:
            return None  # 游标重复 → 翻页会死循环
        seen_cursors.add(next_cursor)
        cursor = next_cursor
        page_no += 1
    return paras


def get_extra(uuid: str, sub: str, dry_run: bool) -> Optional[Any]:
    """拉取单条听记的附属内容。keywords 接口返回 NDJSON（多行 JSON），需逐行解析。"""
    if sub == "keywords":
        # keywords 是 NDJSON：每行一个 {"keywords":[...]}
        out = run_dws(
            ["minutes", "get", sub, "--id", uuid, "--format", "json"], dry_run=dry_run
        )
        if out is None:
            return None
        text = out.get("_raw") if isinstance(out, dict) and out.get("_raw") else ""
        if text:
            kws: List[str] = []
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    kws.extend(obj.get("keywords", []))
                except Exception:
                    pass
            return {"keywords": kws}
        # 兜底：尝试标准 JSON
        return out.get("result") if isinstance(out, dict) else None
    data = run_dws(
        ["minutes", "get", sub, "--id", uuid, "--format", "json"], dry_run=dry_run
    )
    return data.get("result") if data else None


def transcript_complete(path: Path, paragraphs: List[str]) -> bool:
    """校验已落盘的逐字稿是否完整。

    以磁盘内容为准（而非内存里的拼接结果），避免残缺文件或部分写入被误判为成功：
    - 文件存在且含「## 逐字稿」小节
    - 小节正文非空
    - 文件结尾确实是本次拉到的最后一段（截断写入会被判定为不完整）
    """
    if not paragraphs:
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except Exception:
        return False
    marker = "## 逐字稿"
    if marker not in text:
        return False
    body = text.split(marker, 1)[1].strip()
    if not body:
        return False
    tail = "\n\n".join(paragraphs).rstrip()
    if not tail:
        return False
    return text.rstrip().endswith(tail)


def meta_complete(path: Path, uuid: str) -> bool:
    """校验 meta.json 已落盘且属于本条听记（uuid 一致）。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return False
    return isinstance(data, dict) and data.get("uuid") == uuid


def _todos_to_lines(todos: Any) -> List[str]:
    """把 get todos 的 result 转成可读待办行。"""
    if isinstance(todos, dict):
        lines: List[str] = []
        actions = todos.get("actions") or []
        for a in actions:
            if isinstance(a, str):
                try:
                    a = json.loads(a)
                except Exception:
                    lines.append(f"- {a}")
                    continue
            if isinstance(a, dict) and a.get("value"):
                lines.append(f"- {a['value']}")
        if not lines and todos.get("dingtalkTodoList"):
            for t in todos["dingtalkTodoList"]:
                if isinstance(t, dict):
                    lines.append(f"- {t.get('title', '')}")
        return lines
    if isinstance(todos, list):
        return [f"- {t}" for t in todos]
    return [str(todos)]


def parse_iso(s: str) -> datetime:
    # 处理 +08:00 这样的偏移
    return datetime.fromisoformat(s)


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="钉钉 AI 听记 本地归档/增量同步")
    ap.add_argument("--archive-dir", default=None, help="存档目录（默认 <skill根>/archive）")
    ap.add_argument("--full", action="store_true", help="忽略 last_sync，全量重扫")
    ap.add_argument("--list-new", action="store_true", help="只列新增标题，不拉逐字稿")
    ap.add_argument("--dry-run", action="store_true", help="预览，不写文件")
    ap.add_argument("--with-audio", action="store_true", help="同时下载原始音频 mp3 到 archive（默认不下载，单条约 150MB）")
    ap.add_argument("--no-mirror", action="store_true", help="本次只存档，不自动镜像到外部文件夹（默认有新增时自动镜像）")
    args = ap.parse_args()

    skill_root = _scripts_dir.parent
    archive_dir = Path(args.archive_dir) if args.archive_dir else (skill_root / "archive")

    index = load_index(archive_dir)
    synced: set = set(index.get("synced_uuids", []))
    uuid_to_dir: Dict[str, str] = index.get("uuid_to_dir", {})
    last_sync = None if args.full else index.get("last_sync")

    print(f"存档目录: {archive_dir}")
    if last_sync:
        print(f"上次同步时间(last_sync): {last_sync}  → 仅拉取此后的新增")
    else:
        print("无 last_sync  → 全量扫描（已存在 uuid 仍会跳过）")

    items = list_minutes_since(last_sync, dry_run=args.dry_run)
    print(f"dws 返回听记条数: {len(items)}")

    new_uuids: List[Dict[str, Any]] = []
    max_time = last_sync
    seen_uuids: set = set()
    invalid_items = 0
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get("uuid"), str) or not it["uuid"].strip():
            invalid_items += 1
            continue
        uuid = it.get("uuid")
        start_iso = it.get("startTimeISO")
        # last_sync 取"本次列表里最新一条"的开始时间（含已同步条目）：
        # 已同步条目推进是安全的（uuid 去重），可避免失败条目导致窗口反复重扫；
        # 未完成的条目则完全不推进 last_sync，下次重跑必定重新列到它。
        if isinstance(start_iso, str) and start_iso:
            try:
                if max_time is None or parse_iso(start_iso) > parse_iso(max_time):
                    max_time = start_iso
            except Exception:
                pass
        if uuid in synced or uuid in seen_uuids:
            continue  # 已同步 / 本批重复 uuid，跳过（同一条不写两次）
        seen_uuids.add(uuid)
        new_uuids.append(it)

    if invalid_items:
        print(f"⚠️ 列表中有 {invalid_items} 条记录缺少可识别的 uuid 或格式异常；last_sync 不推进，请检查后重试。", file=sys.stderr)

    if not new_uuids:
        if invalid_items:
            return 1
        if _DWS_FAILED:
            print(
                "❌ dws 调用失败（见上方 [dws error]），本次结果不可信，"
                "不更新 last_sync。请先修复 dws（如 dws auth login）后重跑。",
                file=sys.stderr,
            )
            return 1
        print("✅ 没有新增听记，本地存档已是最新。")
        if not args.dry_run:
            index["last_sync"] = max_time or last_sync
            index["updated_at"] = datetime.now(timezone.utc).isoformat()
            save_index(archive_dir, index)
        return 0

    print(f"🔄 本次新增 {len(new_uuids)} 条:")
    for it in new_uuids:
        print(f"   - {it.get('title')}  ({it.get('startTimeISO')})  [{it.get('uuid')}]")

    if args.list_new:
        print("(--list-new: 仅列出，未拉取逐字稿)")
        return 1 if invalid_items or _DWS_FAILED else 0

    # 落盘
    if not args.dry_run:
        archive_dir.mkdir(parents=True, exist_ok=True)

    failed_uuids: List[str] = []
    for it in new_uuids:
        uuid = it["uuid"]
        title = it.get("title")
        if not isinstance(title, str) or not title.strip():
            title = "(无标题)"
        if args.dry_run:
            print(f"  [dry-run] 将写入 archive/{uuid}/")
            continue
        # 目录名：YYMMDD_标题（可读化）
        start_iso = it.get("startTimeISO")
        if not isinstance(start_iso, str):
            start_iso = ""
        try:
            dt = parse_iso(start_iso)
            date_yymmdd = dt.strftime("%y%m%d")
        except Exception:
            date_yymmdd = "000000"

        dir_name = ""
        try:
            # 先取逐字稿：取不到（失败/翻页不完整）或为空，本条一律不落盘、不登记为已同步。
            # 逐字稿是唯一必需产物——没有它这条听记等于没同步成功，登记后重跑会被 uuid 跳过而丢条目。
            paras = get_transcription(uuid, dry_run=args.dry_run)
            if paras is None:
                failed_uuids.append(uuid)
                print(
                    f"   ⚠️ 逐字稿获取失败，未登记为已同步（下次重跑自动重试）: {title}  ({uuid})",
                    file=sys.stderr,
                )
                continue
            if not paras:
                failed_uuids.append(uuid)
                print(
                    f"   ⚠️ 逐字稿为空，未登记为已同步（下次重跑自动重试）: {title}  ({uuid})",
                    file=sys.stderr,
                )
                continue

            # 1) 元数据（结构化，不含大段文本）
            summary = get_extra(uuid, "summary", args.dry_run)
            todos = get_extra(uuid, "todos", args.dry_run)
            keywords = get_extra(uuid, "keywords", args.dry_run)
            audio = get_extra(uuid, "audio", args.dry_run)
            creator_info = it.get("flashUserInfo")
            creator = creator_info.get("name") if isinstance(creator_info, dict) else None
            meta = {
                "uuid": uuid,
                "title": title,
                "startTimeISO": it.get("startTimeISO"),
                "endTimeISO": it.get("endTimeISO"),
                "durationMicros": it.get("durationMicros"),
                "shareUrl": it.get("shareUrl"),
                "creator": creator,
                "keywords": (keywords or {}).get("keywords") if isinstance(keywords, dict) else keywords,
                "audio": {
                    "videoUrl": (audio or {}).get("videoUrl"),
                    "audioUrl": (audio or {}).get("audioUrl"),
                    "size": (audio or {}).get("size"),
                    "duration": (audio or {}).get("duration"),
                    "filtered": (audio or {}).get("filtered"),
                    "note": "URL 带过期鉴权，需重新执行 `dws minutes get audio` 获取有效地址；如需本地留底音频请加 --with-audio 下载",
                },
                "synced_at": datetime.now(timezone.utc).isoformat(),
            }

            # 2) 逐字稿（含概览头）
            md = f"# {title}\n\n"
            md += f"> 开始时间: {it.get('startTimeISO')}  \n"
            md += f"> 分享链接: {it.get('shareUrl')}  \n"
            if meta.get("creator"):
                md += f"> 创建人: {meta['creator']}  \n"
            md += "\n---\n\n"

            # 概览：关键词 / AI 摘要 / 待办（来自 get 详细接口，比列表版完整）
            kw_list = meta.get("keywords") or []
            kw_text = [str(k) for k in kw_list] if isinstance(kw_list, list) else []
            if kw_text:
                md += f"## 关键词\n\n{', '.join(kw_text)}\n\n"
            if isinstance(summary, dict) and summary.get("fullSummary"):
                md += f"## AI 摘要\n\n{summary['fullSummary']}\n\n"
            if todos:
                md += "## 待办事项\n\n"
                md += "\n".join(_todos_to_lines(todos)) + "\n\n"

            md += "---\n\n## 逐字稿\n\n"
            md += "\n\n".join(paras)

            # 排他分配目录（原子占用目录名，不覆盖既有目录/悬空链接）
            dir_name = allocate_dirname(base_dirname(title, date_yymmdd), uuid, archive_dir)
            rec_dir = archive_dir / dir_name
            (rec_dir / "meta.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            (rec_dir / "transcript.md").write_text(md, encoding="utf-8")

            # 3) 拆分独立文件（信息越全越好，便于单独检索）
            if isinstance(summary, dict) and summary.get("fullSummary"):
                (rec_dir / "summary.md").write_text(
                    f"# {title} — AI 摘要\n\n{summary['fullSummary']}", encoding="utf-8"
                )
            if keywords:
                kw = kw_text
                (rec_dir / "keywords.md").write_text(
                    f"# {title} — 关键词\n\n"
                    + ("\n".join(f"- {k}" for k in kw) if kw else str(keywords)),
                    encoding="utf-8",
                )
            if todos:
                tlines = "\n".join(_todos_to_lines(todos))
                (rec_dir / "todos.md").write_text(
                    f"# {title} — 待办事项\n\n{tlines}", encoding="utf-8"
                )

            # 4) 可选：下载原始音频（URL 带过期鉴权，下载后才真正留底）
            if args.with_audio:
                url = (audio or {}).get("videoUrl") or (audio or {}).get("audioUrl")
                if url:
                    import urllib.request

                    aud_path = rec_dir / "audio.mp3"
                    try:
                        urllib.request.urlretrieve(url, aud_path)
                        print(f"   🎵 已下载音频: {aud_path.name}")
                    except Exception as e:
                        print(f"   [audio error] {e}", file=sys.stderr)
        except Exception as e:
            failed_uuids.append(uuid)
            print(
                f"   ⚠️ 落盘失败，未登记为已同步（下次重跑自动重试）: {title}  ({uuid}): {e}",
                file=sys.stderr,
            )
            continue

        # 登记前按磁盘内容校验产物：残缺文件/部分写入不得判为成功
        if not (
            transcript_complete(rec_dir / "transcript.md", paras)
            and meta_complete(rec_dir / "meta.json", uuid)
        ):
            failed_uuids.append(uuid)
            print(
                f"   ⚠️ 落盘产物不完整，未登记为已同步（下次重跑自动重试）: {title}  ({uuid})",
                file=sys.stderr,
            )
            continue

        # 只有完整落盘成功的条目才写映射与登记（失败目录不作为成功映射）
        uuid_to_dir[uuid] = dir_name
        synced.add(uuid)
        extra = " + summary/keywords/todos/audio元数据" if not args.dry_run else ""
        print(f"   ✅ 已存档: {title}  ({len(paras)} 段{extra})")

    if not args.dry_run:
        index["updated_at"] = datetime.now(timezone.utc).isoformat()
        index["synced_uuids"] = sorted(synced)
        index["uuid_to_dir"] = uuid_to_dir
        if failed_uuids or _DWS_FAILED or invalid_items:
            if _DWS_FAILED:
                print(
                    "⚠️  本次有 dws 调用失败（见上方 [dws error]）。"
                    "已存档的内容保留，但 last_sync 不推进，下次重跑会重新扫描。",
                    file=sys.stderr,
                )
            if failed_uuids:
                print(
                    f"⚠️  本次有 {len(failed_uuids)} 条听记未完成（逐字稿缺失、为空或落盘不完整），"
                    "未写入 synced_uuids，last_sync 不推进，下次重跑自动补齐："
                    + ", ".join(sorted(failed_uuids)),
                    file=sys.stderr,
                )
            save_index(archive_dir, index)
            return 1
        index["last_sync"] = max_time or last_sync
        save_index(archive_dir, index)
        print(f"\n📌 同步完成。last_sync 更新为: {index['last_sync']}")
        print(f"📁 已存档 {len(synced)} 条听记于: {archive_dir}")
        if not args.no_mirror:
            auto_mirror(archive_dir)
        else:
            print("ℹ️ --no-mirror：本次跳过自动镜像。")

    return 1 if invalid_items or _DWS_FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
