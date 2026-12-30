#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""case_store.py — case.yaml v4.0 唯一写入引擎（case-progress skill）

字段契约：../references/schema.md（v4.0 唯一权威）
会话契约：../references/contract.md

用法：
    python3 case_store.py <子命令> [参数] [--root <项目根>]

子命令（M2 范围；audit/report 留 M6，migrate 留 M4）：
    show <案件短码>                          输出 canonical JSON（阶段按 锁定>手填>推断 解析）
    list                                     全部案件摘要（无 case.yaml 的存量案件标 unmigrated）
    add-task <短码> <标题> [--priority p] [--deadline D] [--owner X] [--desc S]
    set-status <短码> <task_id> <todo|in_progress|done>
    add-deadline <短码> <名称> --end <日期> [--type T] [--days N] [--start D] [--basis S]
    add-mailing <短码> <单号> --carrier ems|sf|other [--content S] [--sent D] [--sender X] [--to Y] [--file F]
    set-mailing <短码> <单号> [--status S] [--latest S] [--signed D] [--file F]
    set-stage <短码> <阶段> [--lock] [--unlock]
    validate <短码>                          schema 校验
    migrate-null-dates <短码> [--apply]      旧空串占位符迁移（起算日期 '' → null，默认 dry-run）

通用参数：
    --root <路径>     项目根（默认：SUITAGENT_ROOT 环境变量，或从 cwd 向上发现
                      含 6 位数字开头案件目录的祖先；禁止依赖本文件位置）
    --actor user|ai   操作者（默认 ai）。source=user 的行与已锁定的程序阶段
                      仅接受 --actor user；看板点击类操作由 server 以 --actor user 转发

写入路径（所有子命令一致）：
    schema 校验 → 行级 source 检查 → flock → 临时文件 + os.replace 原子替换
    每次成功写入追加 更新历史 并刷新 同步.最后同步时间
    注意：写入采用整文件 dump，yaml 注释不保留——填写指引以模板与 schema.md 为准（DEC-007）
"""

import argparse
import copy
import contextlib
import datetime
import fcntl
import hashlib
import secrets
import io
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

try:
    import yaml
except ImportError:
    print("缺少依赖 PyYAML，请运行: python3 -m pip install PyYAML", file=sys.stderr)
    raise SystemExit(1)

# ---------------------------------------------------------------------------
# 常量与契约枚举（与 schema.md v4.0 对齐）
# ---------------------------------------------------------------------------
CASE_DIR_RE = re.compile(r"^(\d{6}(?:-[A-Za-z0-9]+)?)\s")  # 6 位日期短码 + 可选 -后缀（同日多案/一案拆分）
CASE_YAML_GLOB = "0* - 📅 日程管理/case.yaml"

TRI_STATE = ("todo", "in_progress", "done")
PRIORITY = ("high", "medium", "low")
BUSINESS = ("诉讼", "商标", "专利", "咨询", "其他非诉")
CASE_TYPE = ("民事", "刑事", "行政", "执行", "仲裁")
LIFECYCLE = ("委托洽谈", "进行中", "已结案")
STAGE = ("诉前准备", "侦查", "审查起诉", "一审", "二审", "再审", "执行", "仲裁")
DL_TYPE = ("应诉", "举证", "上诉", "执行", "诉讼时效", "其他")
DATE_RE = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")
CLOSED = "已结案"

REQUIRED_SECTIONS = ("meta", "案件基本信息", "当事人与代理", "任务", "案件时间线",
                     "费用信息", "上下文", "同步", "更新历史")
LIST_SECTIONS_WITH_SOURCE = ("任务", "法定期限", "案件时间线", "证据索引",
                             "开庭与听证", "审级记录")

CARRIER = ("ems", "sf", "other")
MAILING_STATE = ("pending", "in_transit", "signed", "abnormal")

TODAY = datetime.date.today()


def die(msg, code=1):
    print(f"❌ {msg}", file=sys.stderr)
    sys.exit(code)


# ---------------------------------------------------------------------------
# 项目根发现（红线：禁 __file__.resolve()，符号链接安装会穿透回源仓库）
# ---------------------------------------------------------------------------
def find_root(explicit=None):
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_dir():
            die(f"--root 不是目录: {p}")
        return p
    env = os.environ.get("SUITAGENT_ROOT")
    if env:
        return Path(env).expanduser()
    d = Path.cwd().resolve()
    if CASE_DIR_RE.match(d.name):  # cwd 即案件目录 → 根为其父
        return d.parent
    for cand in [d, *d.parents]:
        try:
            if any(c.is_dir() and CASE_DIR_RE.match(c.name) for c in cand.iterdir()):
                return cand
        except PermissionError:
            continue
    die("未发现项目根：请用 --root 或设置 SUITAGENT_ROOT（须为含 6 位数字开头案件目录的路径）")


# ---------------------------------------------------------------------------
# 案件定位与读写
# ---------------------------------------------------------------------------
def case_dirs(root):
    return {CASE_DIR_RE.match(d.name).group(1): d
            for d in sorted(root.iterdir()) if d.is_dir() and CASE_DIR_RE.match(d.name)}


def case_yaml_path(root, case_id):
    dirs = case_dirs(root)
    if case_id not in dirs:
        die(f"案件不存在: {case_id}（可用: {', '.join(dirs) or '无'}）")
    matches = sorted(dirs[case_id].glob(CASE_YAML_GLOB))
    if not matches:
        die(f"案件 {case_id} 无 case.yaml（存量格式未迁移，M4 处理；新案件由 new-case v4.0 生成）")
    return matches[0]


def load_case(path):
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (yaml.YAMLError, ValueError) as e:
        die(f"YAML 解析失败 {path}: {e}")
    if not isinstance(data, dict):
        die(f"{path} 内容不是映射，请检查")
    return data


def atomic_write(path, data):
    """临时文件 + os.replace 原子替换（单写者语义由 case_lock 保证）。"""
    text = yaml.dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False, width=100)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


@contextlib.contextmanager
def case_lock(yaml_path, *, nofollow=False):
    """旁车锁：锁定 读-改-写 全周期，防并发丢失更新。

    锁文件为 <case.yaml>.lock（inode 稳定，不受 os.replace 影响；
    flock 由内核在进程退出时自动释放，无死锁残留）。运行时文件，不入库。
    """
    lock_path = yaml_path.parent / (yaml_path.name + ".lock")
    if nofollow:
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        lock_file = os.fdopen(fd, "a+", encoding="utf-8")
    else:
        lock_file = open(lock_path, "a+", encoding="utf-8")
    with lock_file as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


# ---------------------------------------------------------------------------
# 校验（schema.md §5 六条规则的实现）
# ---------------------------------------------------------------------------
def _walk_strings(node):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk_strings(v)
    elif isinstance(node, list):
        for item in node:
            yield from _walk_strings(item)
    elif isinstance(node, str):
        yield node


def _deadline_date_kind(value):
    """Return day/month for a real calendar date, otherwise None."""
    value = str(value) if value is not None else ""
    if not DATE_RE.fullmatch(value):
        return None
    month_only = len(value) == 7
    try:
        datetime.date.fromisoformat(value + "-01" if month_only else value)
    except ValueError:
        return None
    return "month" if month_only else "day"


def _is_legacy_empty_date(value):
    """旧台账用空串冒充日期占位符（schema §4：占位符统一 null）。"""
    return isinstance(value, str) and value.strip() == ""


def validate_data(data, case_id):
    errs, warns = [], []
    for sec in REQUIRED_SECTIONS:
        if sec not in data:
            errs.append(f"缺少必填节: {sec}")
    meta = data.get("meta") or {}
    if meta.get("模板版本") != "4.0":
        errs.append(f"meta.模板版本 应为 \"4.0\"，当前: {meta.get('模板版本')}")
    if meta.get("业务领域") not in BUSINESS:
        errs.append(f"meta.业务领域 枚举非法: {meta.get('业务领域')}（{BUSINESS}）")
    if not (meta.get("案件短码") or "").strip() or meta.get("案件短码") != case_id:
        errs.append(f"meta.案件短码 应等于目录短码 {case_id}")

    info = data.get("案件基本信息") or {}
    for field, allowed in (("案件类型", CASE_TYPE), ("生命周期状态", LIFECYCLE)):
        if info.get(field) not in allowed:
            errs.append(f"案件基本信息.{field} 枚举非法: {info.get(field)}")
    if info.get("程序阶段") not in STAGE:
        errs.append(f"案件基本信息.程序阶段 枚举非法: {info.get('程序阶段')}")
    if info.get("生命周期状态") == CLOSED:
        warns.append(f"生命周期状态=已结案（只应经律师手工标记产生，请确认）")

    ids = set()
    for t in data.get("任务") or []:
        tid = t.get("id")
        if "任务版本" in t and not (isinstance(t["任务版本"], str) and re.fullmatch(r"[0-9a-f]{64}", t["任务版本"])):
            errs.append("任务版本格式非法")
        if not tid:
            errs.append("任务行缺 id")
        elif tid in ids:
            errs.append(f"任务 id 重复: {tid}")
        else:
            ids.add(tid)

    for sec in LIST_SECTIONS_WITH_SOURCE:
        for row in data.get(sec) or []:
            src = row.get("source")
            if src not in ("user", "ai"):
                errs.append(f"{sec} 行缺/非法 source: {src}（{row.get('id') or row.get('名称') or row.get('日期') or '?'}）")

    for field in ("创建日期", "律所立案日期", "法院立案日期", "预计结案"):
        v = info.get(field)
        if v and not DATE_RE.match(str(v)):
            errs.append(f"日期格式非法 {field}: {v}（须 YYYY-MM-DD 或 YYYY-MM）")
    for t in data.get("任务") or []:
        value = t.get("截止日期")
        if value is not None and value != "" and _deadline_date_kind(value) is None:
            errs.append(f"任务 {t.get('id')} 截止日期须为有效日历日期")
    for d in data.get("法定期限") or []:
        for field in ("截止日期", "起算日期"):
            value = d.get(field)
            if field == "起算日期" and value is None:
                continue
            if field == "起算日期" and _is_legacy_empty_date(value):
                warns.append(f"法定期限 [{d.get('名称')}] {field}是旧空串占位符：只读容忍，"
                             f"请执行 migrate-null-dates {case_id} --apply 迁为 null")
                continue
            kind = _deadline_date_kind(value)
            if kind is None:
                errs.append(f"法定期限 [{d.get('名称')}] {field}缺失或日历日期非法")
            elif kind == "month":
                warns.append(f"法定期限 [{d.get('名称')}] {field}只有月份，须核对具体日期")
    for row in data.get("案件时间线") or []:
        if _deadline_date_kind(row.get("日期")) is None:
            errs.append("时间线行日期须为有效日历日期（YYYY-MM 或 YYYY-MM-DD）")
    for d in data.get("开庭与听证") or []:
        if _deadline_date_kind(d.get("日期")) != "day":
            errs.append("开庭与听证行日期须为有效 YYYY-MM-DD")
    mailings = data.get("邮寄跟踪", [])
    if not isinstance(mailings, list):
        errs.append("邮寄跟踪须为列表")
        mailings = []
    nums = set()
    for m in mailings:
        if not isinstance(m, dict):
            errs.append("邮寄跟踪行须为映射")
            continue
        num = m.get("单号")
        if not isinstance(num, str) or not num.strip() or num != num.strip():
            errs.append("邮寄跟踪单号须为非空、无首尾空白的字符串")
        elif num in nums:
            errs.append(f"邮寄跟踪单号重复: {num}")
        else:
            nums.add(num)
        if m.get("source") not in ("user", "ai"):
            errs.append("邮寄跟踪行缺/非法 source")
        if m.get("承运商") not in CARRIER:
            errs.append("邮寄跟踪承运商枚举非法")
        if m.get("状态") not in MAILING_STATE:
            errs.append("邮寄跟踪状态枚举非法")
        for field in ("寄出日期", "签收日期"):
            value = m.get(field)
            if value is not None and not _mailing_date(value):
                errs.append(f"邮寄跟踪 {field} 须为有效 YYYY-MM-DD 日期")
        files = m.get("凭证文件")
        if not isinstance(files, list) or any(not _mailing_relative_file(f) for f in files):
            errs.append("邮寄跟踪凭证文件须为案件内相对路径列表")

    validate_excerpts(data, errs)
    validate_facts(data, errs, warns)

    for s in _walk_strings(data.get("上下文")):
        if s.startswith("/") or re.match(r"^[A-Za-z]:\\\\", s):
            errs.append(f"上下文指针含绝对路径: {s}（契约要求相对路径）")
    return errs, warns


# ---------------------------------------------------------------------------
# 写入公共路径：校验 → source 检查（由各命令先行完成）→ 落盘 + 更新历史/同步
# ---------------------------------------------------------------------------
def commit_write(path, data, actor, action, detail, *, view_fds=None):
    errs, warns = validate_data(data, (data.get("meta") or {}).get("案件短码") or "?")
    if errs:
        die("写入被 schema 校验拦截：\n  - " + "\n  - ".join(errs))
    advance_tracked_task_versions(path, data, action, view_fds=view_fds)
    data.setdefault("同步", {})["最后同步时间"] = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    data.setdefault("更新历史", []).append({
        "日期": TODAY.isoformat(),
        "操作者": "case_store" if actor == "ai" else "case_store(user)",
        "动作": action,
        "细节": detail,
    })
    atomic_write(path, data)
    views_synced = _refresh_views(path, data, (data.get("meta") or {}).get("案件短码") or "?", view_fds=view_fds)
    for w in warns:
        print(f"⚠️ {w}")
    return views_synced


# ---------------------------------------------------------------------------
# 派生逻辑
# ---------------------------------------------------------------------------
def days_left(end):
    if not end:
        return None
    m = DATE_RE.match(str(end))
    if not m or not m.group(1):
        return None
    try:
        return (datetime.date.fromisoformat(str(end)) - TODAY).days
    except ValueError:
        return None


STAGE_INFER_EVENTS = {"法院立案": "一审", "执行": "执行", "侦查": "侦查", "审查起诉": "审查起诉"}


def resolve_stage(data):
    """锁定 > 手填 > 规则推断（返回 (阶段, 来源)）。"""
    info = data.get("案件基本信息") or {}
    manual = info.get("程序阶段")
    if info.get("程序阶段锁定"):
        return manual, "locked"
    events = data.get("案件时间线") or []
    for ev in reversed(events):  # 最新的事件优先
        mapped = STAGE_INFER_EVENTS.get(ev.get("事件类型"))
        if mapped:
            return (manual if manual and manual != "诉前准备" else mapped), \
                   ("manual" if manual and manual != "诉前准备" else "inferred")
    return manual, "manual"


def deadline_display(d):
    dl = days_left(d.get("截止日期"))
    cancelled = bool(d.get("抵消标记"))
    pending_date = not cancelled and d.get("状态") != "done" and dl is None
    return {"类型": d.get("类型"), "名称": d.get("名称"), "截止日期": d.get("截止日期"),
            "状态": d.get("状态"), "法律依据": d.get("法律依据"),
            "抵消": cancelled, "剩余天数": dl, "日期待核": pending_date,
            "告警": None if cancelled or d.get("状态") == "done" or pending_date else
                    ("red" if dl is not None and dl <= 7 else
                     "orange" if dl is not None and dl <= 30 else "normal")}


def build_show(data):
    stage, stage_src = resolve_stage(data)
    tasks = data.get("任务") or []
    counts = {s: sum(1 for t in tasks if t.get("状态") == s) for s in TRI_STATE}
    return {
        "meta": data.get("meta"),
        "案件基本信息": {**(data.get("案件基本信息") or {}),
                        "程序阶段": stage, "程序阶段来源": stage_src},
        "任务": tasks,
        "任务统计": counts,
        "法定期限": [deadline_display(d) for d in data.get("法定期限") or []],
        "开庭与听证": data.get("开庭与听证") or [],
        "摘录笔记": data.get("摘录笔记") or [],
        "事实主张": data.get("事实主张") or [],
        "邮寄跟踪": data.get("邮寄跟踪") or [],
        "审级记录": data.get("审级记录") or [],
        "工时统计": data.get("工时统计") or {},
        "上下文": data.get("上下文"),
        "同步": data.get("同步"),
    }


# ---------------------------------------------------------------------------
# 子命令
# ---------------------------------------------------------------------------
def json_date(value):
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    raise TypeError("unsupported JSON value")


def cmd_show(root, case_id, *_a, **_k):
    data = load_case(case_yaml_path(root, case_id))
    print(json.dumps(build_show(data), ensure_ascii=False, indent=2, default=json_date))


class ImportErrorCode(Exception):
    def __init__(self, code):
        self.code = code


def import_require(condition, code="INVALID_REQUEST"):
    if not condition:
        raise ImportErrorCode(code)


def import_safe_file(case_dir, relative):
    import_require(isinstance(relative, str) and relative and "\\" not in relative and "\0" not in relative)
    path = Path(relative)
    import_require(not path.is_absolute() and all(part not in ("", ".", "..") for part in relative.split("/")))
    current = case_dir
    for part in path.parts:
        current = current / part
        import_require(not current.is_symlink(), "UNSAFE_PATH")
    import_require(current.is_file() and current.resolve().is_relative_to(case_dir), "UNSAFE_PATH")
    return current


def import_file_hash(case_dir, relative):
    import_safe_file(case_dir, relative)
    directory_fd = os.open(case_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        parts = relative.split("/")
        for part in parts[:-1]:
            next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory_fd)
            os.close(directory_fd)
            directory_fd = next_fd
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            import_require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= 64 * 1024 * 1024, "SOURCE_INVALID")
            return hashlib.file_digest(stream, "sha256").hexdigest()
    finally:
        os.close(directory_fd)


@contextlib.contextmanager
def import_safe_targets(ledger, *, include_views=True):
    handles = {}
    try:
        for path, flags, required in (
            (ledger, os.O_RDONLY, True),
            (ledger.parent / "案件视图.md", os.O_WRONLY, False),
            (ledger.parent / "案件视图.html", os.O_WRONLY, False),
        ):
            if not required and not include_views:
                continue
            try:
                before = path.lstat()
            except FileNotFoundError:
                import_require(not required, "UNSAFE_PATH")
                continue
            import_require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1, "UNSAFE_PATH")
            try:
                fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK)
            except OSError:
                raise ImportErrorCode("UNSAFE_PATH")
            handles[path] = fd
            opened = os.fstat(fd)
            import_require(stat.S_ISREG(opened.st_mode) and opened.st_nlink == 1
                           and (before.st_dev, before.st_ino) == (opened.st_dev, opened.st_ino),
                           "UNSAFE_PATH")
        yield handles
    finally:
        for fd in handles.values():
            os.close(fd)


def import_validate_targets(handles):
    for path, fd in handles.items():
        try:
            current = path.lstat()
            opened = os.fstat(fd)
        except OSError:
            raise ImportErrorCode("UNSAFE_PATH")
        import_require(stat.S_ISREG(current.st_mode) and stat.S_ISREG(opened.st_mode)
                       and current.st_nlink == opened.st_nlink == 1
                       and (current.st_dev, current.st_ino) == (opened.st_dev, opened.st_ino),
                       "UNSAFE_PATH")


def import_location(root, request):
    root = Path(root)
    import_require(root.is_absolute() and root.is_dir() and root.resolve() == root, "UNSAFE_PATH")
    name = request["directory"]
    import_require(isinstance(name, str) and name not in ("", ".", "..") and "/" not in name and "\\" not in name)
    match = CASE_DIR_RE.match(name)
    import_require(match is not None, "CASE_MISMATCH")
    case_id = match.group(1)
    case_dir = root / name
    import_require(case_dir.is_dir() and not case_dir.is_symlink() and case_dir.resolve() == case_dir, "UNSAFE_PATH")
    matches = [entry for entry in root.iterdir() if CASE_DIR_RE.match(entry.name)
               and CASE_DIR_RE.match(entry.name).group(1) == case_id and entry.is_dir()]
    import_require(len(matches) == 1 and matches[0] == case_dir, "CASE_MISMATCH")
    ledgers = sorted(case_dir.glob(CASE_YAML_GLOB))
    import_require(len(ledgers) == 1, "LEDGER_INVALID")
    ledger = import_safe_file(case_dir, str(ledgers[0].relative_to(case_dir)))
    return case_dir, ledger, case_id


def import_summons_task(root, request):
    required = {"directory", "expectedRevision", "importKey", "source", "task", "confirmed"}
    import_require(isinstance(request, dict) and set(request) == required and request["confirmed"] is True)
    for key in ("expectedRevision", "importKey"):
        import_require(isinstance(request[key], str) and re.fullmatch(r"[0-9a-f]{64}", request[key]) is not None)
    source, task = request["source"], request["task"]
    import_require(isinstance(source, dict) and {"relativePath", "sha256"} <= set(source) and set(source) <= {"relativePath", "sha256", "page"})
    import_require(isinstance(source["sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", source["sha256"]) is not None)
    page = source.get("page")
    import_require(page is None or (type(page) is int and 1 <= page <= 100000))
    import_require(isinstance(task, dict) and {"title"} <= set(task) and set(task) <= {"title", "owner", "deadline"})
    title, owner, deadline = task["title"], task.get("owner"), task.get("deadline")
    import_require(isinstance(title, str) and title == title.strip() and 0 < len(title) <= 500)
    import_require(owner is None or (isinstance(owner, str) and owner == owner.strip() and 0 < len(owner) <= 200))
    if deadline is not None:
        import_require(isinstance(deadline, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", deadline) is not None)
        try:
            datetime.date.fromisoformat(deadline)
        except ValueError:
            raise ImportErrorCode("INVALID_REQUEST")
    case_dir, ledger, case_id = import_location(root, request)
    source_path = import_safe_file(case_dir, source["relativePath"])
    import_require(source_path not in (ledger, ledger.parent / "案件视图.md", ledger.parent / "案件视图.html"),
                   "UNSAFE_PATH")
    fingerprint_data = {"source": {"path": source["relativePath"], "sha256": source["sha256"], "page": page},
                        "task": {"title": title, "owner": owner, "deadline": deadline}}
    fingerprint = hashlib.sha256(json.dumps(fingerprint_data, sort_keys=True, ensure_ascii=False,
                                            separators=(",", ":")).encode()).hexdigest()
    with case_lock(ledger, nofollow=True):
        import_require(import_location(root, request) == (case_dir, ledger, case_id), "CASE_MISMATCH")
        import_require(import_file_hash(case_dir, source["relativePath"]) == source["sha256"], "SOURCE_CHANGED")
        raw = ledger.read_bytes()
        data = yaml.safe_load(raw)
        import_require(isinstance(data, dict), "LEDGER_INVALID")
        import_require((data.get("meta") or {}).get("案件短码") == case_id, "CASE_MISMATCH")
        import_require((data.get("案件基本信息") or {}).get("生命周期状态") != CLOSED, "CASE_CLOSED")
        errors, _ = validate_data(data, case_id)
        import_require(not errors, "LEDGER_INVALID")
        tasks = data["任务"]
        found = [item for item in tasks if isinstance(item.get("导入来源"), dict)
                 and item["导入来源"].get("key") == request["importKey"]]
        import_require(len(found) <= 1, "IMPORT_CONFLICT")
        current_revision = hashlib.sha256(raw).hexdigest()
        if found:
            import_require(found[0]["导入来源"].get("fingerprint") == fingerprint, "IMPORT_CONFLICT")
            return {"status": "existing", "taskId": found[0]["id"], "contentRevision": current_revision}
        import_require(current_revision == request["expectedRevision"], "REVISION_CONFLICT")
        import_require(not any(isinstance(item.get("导入来源"), dict)
                               and item["导入来源"].get("fingerprint") == fingerprint for item in tasks),
                       "DUPLICATE_CANDIDATE")
        used = {int(match.group(1)) for item in tasks if (match := re.fullmatch(r"task_(\d+)", str(item.get("id") or "")))}
        task_id = f"task_{max(used, default=0) + 1:03d}"
        with import_safe_targets(ledger) as targets:
            tasks.append({"id": task_id, "名称": title, "状态": "todo", "优先级": "medium",
                          "截止日期": deadline, "负责人": owner, "描述": "",
                          "关联文件": source["relativePath"],
                          "source": "user",
                          "导入来源": {"key": request["importKey"], "fingerprint": fingerprint,
                                   "path": source["relativePath"], "sha256": source["sha256"], "page": page}})
            import_require(import_file_hash(case_dir, source["relativePath"]) == source["sha256"], "SOURCE_CHANGED")
            import_validate_targets(targets)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                commit_write(ledger, data, "user", "确认导入任务", task_id, view_fds=targets)
        updated = ledger.read_bytes()
        stored = yaml.safe_load(updated)
        stored_tasks = stored.get("任务") if isinstance(stored, dict) else None
        import_require(isinstance(stored_tasks, list), "WRITE_MISMATCH")
        matches = [item for item in stored_tasks if isinstance(item, dict)
                   and isinstance(item.get("导入来源"), dict)
                   and item["导入来源"].get("key") == request["importKey"]]
        import_require(len(matches) == 1, "WRITE_MISMATCH")
        saved = matches[0]
        saved_date = saved.get("截止日期")
        if isinstance(saved_date, (datetime.date, datetime.datetime)):
            saved_date = saved_date.isoformat()
        import_require(saved.get("id") == task_id and saved.get("名称") == title
                       and saved.get("负责人") == owner and saved_date == deadline
                       and saved.get("状态") == "todo" and saved.get("source") == "user"
                       and saved.get("关联文件") == source["relativePath"]
                       and saved["导入来源"] == {
                           "key": request["importKey"], "fingerprint": fingerprint,
                           "path": source["relativePath"], "sha256": source["sha256"], "page": page,
                       }, "WRITE_MISMATCH")
        return {"status": "created", "taskId": task_id,
                "contentRevision": hashlib.sha256(updated).hexdigest()}


def import_complete_task(root, request):
    required = {"directory", "expectedRevision", "taskId", "confirmed"}
    import_require(isinstance(request, dict) and set(request) == required and request["confirmed"] is True)
    import_require(isinstance(request["expectedRevision"], str)
                   and re.fullmatch(r"[0-9a-f]{64}", request["expectedRevision"]) is not None)
    import_require(isinstance(request["taskId"], str) and request["taskId"] != "")
    case_dir, ledger, case_id = import_location(root, request)
    with case_lock(ledger, nofollow=True):
        import_require(import_location(root, request) == (case_dir, ledger, case_id), "CASE_MISMATCH")
        with import_safe_targets(ledger) as targets:
            import_validate_targets(targets)
            with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                raw = stream.read()
        current_revision = hashlib.sha256(raw).hexdigest()
        import_require(current_revision == request["expectedRevision"], "REVISION_CONFLICT")
        data = yaml.safe_load(raw)
        import_require(isinstance(data, dict), "LEDGER_INVALID")
        import_require((data.get("meta") or {}).get("案件短码") == case_id, "CASE_MISMATCH")
        import_require((data.get("案件基本信息") or {}).get("生命周期状态") != CLOSED, "CASE_CLOSED")
        tasks = data.get("任务")
        import_require(isinstance(tasks, list), "LEDGER_INVALID")
        matches = [item for item in tasks if isinstance(item, dict) and item.get("id") == request["taskId"]]
        import_require(len(matches) <= 1, "TASK_NOT_WRITABLE")
        import_require(bool(matches), "TASK_NOT_FOUND")
        task = matches[0]
        import_require(task.get("状态") in TRI_STATE, "TASK_NOT_WRITABLE")
        errors, _ = validate_data(data, case_id)
        import_require(not errors, "LEDGER_INVALID")
        if task["状态"] == "done":
            return {"status": "existing", "taskId": task["id"], "contentRevision": current_revision}
        before = copy.deepcopy(data)
        task["状态"] = "done"
        with import_safe_targets(ledger) as targets:
            import_validate_targets(targets)
            with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                import_require(hashlib.sha256(stream.read()).hexdigest() == current_revision, "REVISION_CONFLICT")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                commit_write(ledger, data, "user", "确认完成任务", task["id"], view_fds=targets)
        updated = ledger.read_bytes()
        stored = yaml.safe_load(updated)
        import_require(stored == data, "WRITE_MISMATCH")
        stored_tasks = stored.get("任务") if isinstance(stored, dict) else None
        import_require(isinstance(stored_tasks, list), "WRITE_MISMATCH")
        saved_matches = [item for item in stored_tasks if isinstance(item, dict) and item.get("id") == request["taskId"]]
        import_require(len(saved_matches) == 1 and saved_matches[0].get("状态") == "done", "WRITE_MISMATCH")
        unchanged_rows = [item for item in before.get("任务") or [] if item.get("id") != request["taskId"]]
        saved_other_rows = [item for item in stored_tasks if item.get("id") != request["taskId"]]
        import_require(saved_other_rows == unchanged_rows, "WRITE_MISMATCH")
        return {"status": "completed", "taskId": task["id"],
                "contentRevision": hashlib.sha256(updated).hexdigest()}


def import_json_object(pairs):
    value = {}
    for key, item in pairs:
        import_require(key not in value)
        value[key] = item
    return value


HEARING_TYPES = ("开庭", "听证", "谈话", "质证")
HEARING_TIME_RE = re.compile(r"^\d{2}:\d{2}$")
HEARING_LOCATOR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\|(?:开庭|听证|谈话|质证)\|\d*$")
HEARING_FIELDS = ("日期", "时间", "类型", "地点", "法庭", "事项", "来源文件")
HEARING_HISTORY = "变更历史"
HEARING_STATUS_LABELS = {"todo": "已排期", "done": "已进行", "cancelled": "已取消"}

# 摘录笔记：阅卷页框选或手工录入的引句，连同原件摘要、页码与可核位置随卷保存。
# 来源为空表示手工主张，由消费方标明来源待补。
EXCERPT_SECTION = "摘录笔记"
EXCERPT_ID_RE = re.compile(r"^excerpt_(\d{3,})$")
EXCERPT_TEXT_MAX = 2000
EXCERPT_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
EXCERPT_PATH_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
EXCERPT_SOURCE_FIELDS = {"path", "sha256", "page", "offset", "textSha256"}

# 事实主张：从摘录归纳的一条主张，关联到一个或多个摘录。陈述方、时间精度、
# 是否争议与修订历史留第二片；本片只保存主张与关联关系。
FACT_SECTION = "事实主张"
FACT_ID_RE = re.compile(r"^fact_(\d{3,})$")


def excerpt_text_ok(value):
    return (isinstance(value, str) and value == value.strip() and 0 < len(value) <= EXCERPT_TEXT_MAX
            and not EXCERPT_CONTROL_RE.search(value))


def excerpt_day_ok(value):
    return (isinstance(value, str) and DATE_RE.fullmatch(value)) or isinstance(value, datetime.date)


def excerpt_source_ok(source):
    """来源须含案内相对路径、原件摘要、页码与可核位置；PDF 必须带页码。"""
    if source is None:
        return True
    if not isinstance(source, dict) or set(source) != EXCERPT_SOURCE_FIELDS:
        return False
    path = source["path"]
    if (not isinstance(path, str) or not path or "\\" in path or "\0" in path
            or EXCERPT_PATH_CONTROL_RE.search(path)
            or any(part in ("", ".", "..") for part in path.split("/"))):
        return False
    if not isinstance(source["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", source["sha256"]):
        return False
    page = source["page"]
    if page is not None and (type(page) is not int or not 1 <= page <= 100000):
        return False
    if page is None and path.lower().endswith(".pdf"):
        return False
    offset, digest = source["offset"], source["textSha256"]
    if (offset is None) != (digest is None):
        return False
    if offset is not None and (type(offset) is not int or not 0 <= offset <= 10_000_000):
        return False
    if digest is not None and (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
        return False
    return True


def validate_excerpts(data, errs):
    rows = data.get(EXCERPT_SECTION)
    if rows is None:
        return
    if not isinstance(rows, list):
        errs.append("摘录笔记须为列表")
        return
    seen, note_keys = set(), set()
    for row in rows:
        if not isinstance(row, dict):
            errs.append("摘录笔记行须为映射")
            continue
        rid = row.get("id")
        if not isinstance(rid, str) or not EXCERPT_ID_RE.fullmatch(rid):
            errs.append(f"摘录笔记行 id 非法: {rid!r}")
        elif rid in seen:
            errs.append(f"摘录笔记 id 重复: {rid}")
        else:
            seen.add(rid)
        if not excerpt_text_ok(row.get("引句")):
            errs.append(f"摘录 {rid} 引句缺失或格式非法")
        if "来源" not in row:
            errs.append(f"摘录 {rid} 缺少来源（手工主张请写 null）")
        if not excerpt_source_ok(row.get("来源")):
            errs.append(f"摘录 {rid} 来源格式非法")
        if row.get("source") not in ("user", "ai"):
            errs.append(f"摘录 {rid} 行缺/非法 source: {row.get('source')}")
        notes = row.get("笔记")
        if not isinstance(notes, list):
            errs.append(f"摘录 {rid} 笔记须为列表")
        else:
            for note in notes:
                if (not isinstance(note, dict) or set(note) != {"key", "日期", "内容"}
                        or not isinstance(note["key"], str) or not re.fullmatch(r"[0-9a-f]{64}", note["key"])
                        or not excerpt_day_ok(note["日期"]) or not excerpt_text_ok(note["内容"])):
                    errs.append(f"摘录 {rid} 笔记格式非法")
                elif note["key"] in note_keys:
                    errs.append(f"摘录笔记 key 重复: {note['key']}")
                else:
                    note_keys.add(note["key"])
        if not _origin_ok(row.get("导入来源")):
            errs.append(f"摘录 {rid} 导入来源非法")
        if not excerpt_day_ok(row.get("创建日期")):
            errs.append(f"摘录 {rid} 创建日期非法")


def fact_rows(data):
    rows = data.get(FACT_SECTION)
    if rows is None:
        return []
    import_require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows), "LEDGER_INVALID")
    return rows


def _origin_ok(origin):
    return (isinstance(origin, dict) and set(origin) == {"key", "fingerprint"}
            and isinstance(origin["key"], str) and re.fullmatch(r"[0-9a-f]{64}", origin["key"])
            and isinstance(origin["fingerprint"], str) and re.fullmatch(r"[0-9a-f]{64}", origin["fingerprint"]))


def validate_facts(data, errs, warns=None):
    rows = data.get(FACT_SECTION)
    if rows is None:
        return
    known_excerpts = {row.get("id") for row in (data.get(EXCERPT_SECTION) or []) if isinstance(row, dict)}
    if not isinstance(rows, list):
        errs.append("事实主张须为列表")
        return
    seen, link_keys = set(), set()
    for row in rows:
        if not isinstance(row, dict):
            errs.append("事实主张行须为映射")
            continue
        rid = row.get("id")
        if not isinstance(rid, str) or not FACT_ID_RE.fullmatch(rid):
            errs.append(f"事实主张行 id 非法: {rid!r}")
        elif rid in seen:
            errs.append(f"事实主张 id 重复: {rid}")
        else:
            seen.add(rid)
        if not excerpt_text_ok(row.get("主张")):
            errs.append(f"事实 {rid} 主张缺失或格式非法")
        links = row.get("关联摘录")
        if (not isinstance(links, list) or any(not isinstance(x, str) or not EXCERPT_ID_RE.fullmatch(x) for x in links)
                or len(set(links)) != len(links)):
            errs.append(f"事实 {rid} 关联摘录须为不重复的摘录编号列表")
            links = []
        history = row.get("关联历史")
        if not isinstance(history, list):
            errs.append(f"事实 {rid} 关联历史须为列表")
            history = []
        linked = []
        for entry in history:
            if (not isinstance(entry, dict) or set(entry) != {"key", "excerptId", "日期"}
                    or not isinstance(entry["key"], str) or not re.fullmatch(r"[0-9a-f]{64}", entry["key"])
                    or not isinstance(entry["excerptId"], str) or not EXCERPT_ID_RE.fullmatch(entry["excerptId"])
                    or not excerpt_day_ok(entry["日期"])):
                errs.append(f"事实 {rid} 关联历史格式非法")
                continue
            if entry["key"] in link_keys:
                errs.append(f"事实关联 key 重复: {entry['key']}")
            else:
                link_keys.add(entry["key"])
            if entry["excerptId"] not in linked:
                linked.append(entry["excerptId"])
        if sorted(links) != sorted(linked):
            errs.append(f"事实 {rid} 关联摘录与关联历史不一致")
        if warns is not None and any(link not in known_excerpts for link in links):
            warns.append(f"事实 {rid} 关联了台账中不存在的摘录")
        if row.get("source") not in ("user", "ai"):
            errs.append(f"事实 {rid} 行缺/非法 source: {row.get('source')}")
        if not _origin_ok(row.get("导入来源")):
            errs.append(f"事实 {rid} 导入来源非法")
        if not excerpt_day_ok(row.get("创建日期")):
            errs.append(f"事实 {rid} 创建日期非法")


def hearing_locator(row):
    sequence = row.get("次序")
    return f"{row.get('日期')}|{row.get('类型')}|{'' if sequence is None else sequence}"


def import_change_hearing(root, request):
    """律师确认后变更一条庭期：改期、另排一场或取消本场。

    行键仍是 日期|类型|次序，所以改期后行键会变。每条变更写入该行的
    变更历史（幂等键、变更前字段、旧行键、依据页与旧修订），其他庭期、
    待办和期限不动。取消只改本场状态，不完成任何待办。
    """
    required = {"directory", "expectedRevision", "changeKey", "action", "locator", "hearing", "basis", "confirmed"}
    import_require(isinstance(request, dict) and set(request) == required and request["confirmed"] is True)
    for key in ("expectedRevision", "changeKey"):
        import_require(isinstance(request[key], str) and re.fullmatch(r"[0-9a-f]{64}", request[key]) is not None)
    action, locator = request["action"], request["locator"]
    import_require(action in ("reschedule", "add", "cancel"))
    import_require(locator is None or (isinstance(locator, str) and HEARING_LOCATOR_RE.fullmatch(locator) is not None))
    import_require((action == "add") == (locator is None))
    hearing = request["hearing"]
    import_require(isinstance(hearing, dict) and set(hearing) <= set(HEARING_FIELDS))
    if action == "cancel":
        import_require(hearing == {})
    date, time, kind = hearing.get("日期"), hearing.get("时间"), hearing.get("类型")
    if action == "add":
        import_require(date is not None and kind is not None and hearing.get("事项") is not None)
    if action == "reschedule":
        import_require(date is not None or time is not None)
        import_require("日期" not in hearing or date is not None)
    import_require("类型" not in hearing or kind is not None)
    import_require("事项" not in hearing or hearing["事项"] is not None)
    if date is not None:
        import_require(isinstance(date, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) is not None)
        try:
            datetime.date.fromisoformat(date)
        except ValueError:
            raise ImportErrorCode("INVALID_REQUEST")
    import_require(time is None or (isinstance(time, str) and HEARING_TIME_RE.fullmatch(time) is not None))
    if time is not None:
        try:
            datetime.time.fromisoformat(time)
        except ValueError:
            raise ImportErrorCode("INVALID_REQUEST")
    import_require(kind is None or kind in HEARING_TYPES)
    for key, limit in (("地点", 200), ("法庭", 100), ("事项", 500)):
        value = hearing.get(key)
        import_require(value is None or (isinstance(value, str) and value == value.strip() and 0 < len(value) <= limit and not any(ord(c) < 32 for c in value)))
    source_file = hearing.get("来源文件")
    import_require(source_file is None or (isinstance(source_file, str) and 0 < len(source_file) <= 4096
                                           and not source_file.startswith("/") and "\\" not in source_file and "\0" not in source_file))
    basis = request["basis"]
    if basis is not None:
        import_require(isinstance(basis, dict) and {"relativePath", "sha256"} <= set(basis) <= {"relativePath", "sha256", "page"})
        import_require(re.fullmatch(r"[0-9a-f]{64}", str(basis["sha256"])) is not None)
        page = basis.get("page")
        import_require(page is None or (type(page) is int and 1 <= page <= 100000))
    if basis is not None:
        relative = basis["relativePath"]
        import_require(isinstance(relative, str) and relative and not relative.startswith("/")
                       and "\\" not in relative and "\0" not in relative
                       and all(part not in ("", ".", "..") for part in relative.split("/")))
        import_require(page is None or relative.lower().endswith(".pdf"))
    if "来源文件" in hearing:
        import_require(source_file is None or (basis is not None and source_file == basis["relativePath"]))
    case_dir, ledger, case_id = import_location(root, request)
    fingerprint = hashlib.sha256(json.dumps(
        {"action": action, "locator": locator, "hearing": hearing, "basis": basis},
        sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    with case_lock(ledger, nofollow=True):
        import_require(import_location(root, request) == (case_dir, ledger, case_id), "CASE_MISMATCH")
        with import_safe_targets(ledger, include_views=False) as targets:
            import_validate_targets(targets)
            with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                raw = stream.read()
        data = yaml.safe_load(raw)
        import_require(isinstance(data, dict), "LEDGER_INVALID")
        import_require((data.get("meta") or {}).get("案件短码") == case_id, "CASE_MISMATCH")
        hearings = data.get("开庭与听证", [])
        import_require(isinstance(hearings, list) and all(isinstance(row, dict) for row in hearings), "LEDGER_INVALID")
        import_require(all(isinstance(row.get(HEARING_HISTORY, []), list)
                           and all(isinstance(entry, dict) for entry in row.get(HEARING_HISTORY, []))
                           for row in hearings), "LEDGER_INVALID")
        entries = [(row, entry) for row in hearings for entry in row.get(HEARING_HISTORY, [])]
        found = [(row, entry) for row, entry in entries if entry.get("key") == request["changeKey"]]
        import_require(len(found) <= 1, "IMPORT_CONFLICT")
        current_revision = hashlib.sha256(raw).hexdigest()
        if found:
            import_require(found[0][1].get("fingerprint") == fingerprint, "IMPORT_CONFLICT")
            try:
                with import_safe_targets(ledger) as targets:
                    import_validate_targets(targets)
                    with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                        import_require(hashlib.sha256(stream.read()).hexdigest() == current_revision, "REVISION_CONFLICT")
                    with contextlib.redirect_stderr(io.StringIO()):
                        views_synced = _refresh_views(ledger, data, case_id, view_fds=targets)
            except (OSError, ImportErrorCode):
                views_synced = False
            return {"status": "existing", "action": action, "locator": hearing_locator(found[0][0]),
                    "contentRevision": current_revision, "viewsSynced": views_synced}
        import_require((data.get("案件基本信息") or {}).get("生命周期状态") != CLOSED, "CASE_CLOSED")
        errors, _ = validate_data(data, case_id)
        import_require(not errors, "LEDGER_INVALID")
        import_require(current_revision == request["expectedRevision"], "REVISION_CONFLICT")
        if basis is not None:
            basis_path = import_safe_file(case_dir, basis["relativePath"])
            import_require(basis_path not in (ledger, ledger.parent / "案件视图.md", ledger.parent / "案件视图.html"), "UNSAFE_PATH")
            import_require(import_file_hash(case_dir, basis["relativePath"]) == basis["sha256"], "SOURCE_CHANGED")
        if action == "add":
            import_require(not any(entry.get("fingerprint") == fingerprint for _, entry in entries), "DUPLICATE_CANDIDATE")
        keys = [hearing_locator(row) for row in hearings]
        import_require(len(set(keys)) == len(keys), "HEARING_AMBIGUOUS")
        before = copy.deepcopy(data)
        data.setdefault("开庭与听证", hearings)
        if action == "add":
            used = {int(row["次序"]) for row in hearings if row.get("类型") == kind
                    and isinstance(row.get("次序"), int) and not isinstance(row.get("次序"), bool)}
            target = {"日期": date, "时间": time, "类型": kind, "地点": hearing.get("地点"), "法庭": hearing.get("法庭"),
                      "事项": hearing.get("事项"), "次序": max(used, default=0) + 1,
                      "来源文件": basis["relativePath"] if basis else None,
                      "状态": "todo", "source": "user"}
            import_require(hearing_locator(target) not in keys, "HEARING_AMBIGUOUS")
            hearings.append(target)
            previous = None
        else:
            matches = [row for row in hearings if hearing_locator(row) == locator]
            import_require(bool(matches), "HEARING_NOT_FOUND")
            target = matches[0]
            import_require(target.get("状态") in (None, "", "todo"), "HEARING_NOT_WRITABLE")
            if kind is not None:
                import_require(kind == target.get("类型"), "HEARING_TYPE_LOCKED")
            previous = {key: target.get(key).isoformat() if isinstance(target.get(key), (datetime.date, datetime.datetime))
                        else target.get(key) for key in (*HEARING_FIELDS, "次序", "状态", "source")}
            if action == "reschedule":
                target.update(hearing)
                import_require(str(target.get("日期")) != previous["日期"] or target.get("时间") != previous["时间"])
                target["来源文件"] = basis["relativePath"] if basis else None
                target["状态"] = "todo"
                target["source"] = "user"
                import_require(sum(hearing_locator(row) == hearing_locator(target) for row in hearings) == 1, "HEARING_AMBIGUOUS")
            else:
                target["状态"] = "cancelled"
        entry = {"key": request["changeKey"], "fingerprint": fingerprint, "action": action,
                 "previousLocator": locator, "previous": previous, "basis": basis,
                 "previousRevision": request["expectedRevision"], "confirmedBy": "user",
                 "nextLocator": hearing_locator(target), "date": TODAY.isoformat()}
        target.setdefault(HEARING_HISTORY, []).append(entry)
        with import_safe_targets(ledger) as targets:
            if basis is not None:
                import_require(import_file_hash(case_dir, basis["relativePath"]) == basis["sha256"], "SOURCE_CHANGED")
            import_validate_targets(targets)
            with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                import_require(hashlib.sha256(stream.read()).hexdigest() == current_revision, "REVISION_CONFLICT")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                views_synced = commit_write(ledger, data, "user", "确认变更庭期", f"{action} {locator or ''}", view_fds=targets)
        updated = ledger.read_bytes()
        stored = yaml.safe_load(updated)
        import_require(stored == data, "WRITE_MISMATCH")
        for section in ("任务", "法定期限", "案件时间线"):
            import_require(stored.get(section) == before.get(section), "WRITE_MISMATCH")
        return {"status": "changed", "action": action, "locator": hearing_locator(target),
                "contentRevision": hashlib.sha256(updated).hexdigest(), "viewsSynced": views_synced}


def hearing_task_fingerprint(task, *, include_version=True):
    """Canonical task snapshot shared with callers; never derive associations."""
    source = task.get("导入来源")
    source = source if isinstance(source, dict) else {}
    values = [task.get(k) for k in ("id", "名称", "状态", "截止日期", "负责人", "关联文件", "描述", "优先级", "source")]
    values += [source.get("key"), source.get("path"), source.get("fingerprint"), source.get("sha256")]
    values = [v.isoformat() if isinstance(v, (datetime.date, datetime.datetime)) else v if isinstance(v, str) else None for v in values]
    page = source.get("page")
    values.append(int(page) if type(page) in (int, float) and 1 <= page <= 9007199254740991 and page == int(page) else None)
    version = task.get("任务版本")
    if include_version and isinstance(version, str) and re.fullmatch(r"[0-9a-f]{64}", version):
        values.append(version)
    return hashlib.sha256(json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def tracked_task_ids(data):
    tracked = set()
    for hearing in data.get("开庭与听证") or []:
        if not isinstance(hearing, dict) or not isinstance(hearing.get(HEARING_HISTORY), list):
            continue
        for change in hearing[HEARING_HISTORY]:
            if not isinstance(change, dict) or not isinstance(change.get("taskReviews"), list):
                continue
            for review in change["taskReviews"]:
                if isinstance(review, dict) and isinstance(review.get("taskId"), str):
                    tracked.add(review["taskId"])
    return tracked


def advance_tracked_task_versions(path, data, action, *, view_fds=None):
    """Stamp actual changes to tracked tasks, including legacy status and list writers."""
    if not path.exists():
        return
    if view_fds is not None and path in view_fds:
        with os.fdopen(os.dup(view_fds[path]), "rb") as stream:
            stream.seek(0)
            previous = yaml.safe_load(stream.read())
    else:
        previous = load_case(path)
    tracked = tracked_task_ids(previous) | tracked_task_ids(data)
    before = {}
    for row in previous.get("任务") or []:
        if isinstance(row, dict) and isinstance(row.get("id"), str):
            before.setdefault(row["id"], []).append(row)
    for task in data.get("任务") or []:
        key = task.get("id")
        old_rows = before.get(key, [])
        old = old_rows[0] if len(old_rows) == 1 else None
        if key not in tracked and not task.get("调整历史") and not task.get("任务版本") and not (old and old.get("任务版本")):
            continue
        if old is not None and hearing_task_fingerprint(old, include_version=False) == hearing_task_fingerprint(task, include_version=False):
            if "任务版本" in old:
                task["任务版本"] = old["任务版本"]
            else:
                task.pop("任务版本", None)
            continue
        # The confirmed adjustment command already bound its resulting
        # fingerprint to its own immutable adjustment key.
        history = task.get("调整历史") or []
        if (action == "确认调整任务" and history
                and history[-1].get("adjustmentKey") == task.get("任务版本")
                and history[-1].get("resultingFingerprint") == hearing_task_fingerprint(task)):
            continue
        task["任务版本"] = secrets.token_hex(32)


def latest_task_adjustment_key(task):
    history = task.get("调整历史", [])
    import_require(isinstance(history, list) and all(isinstance(entry, dict) for entry in history), "LEDGER_INVALID")
    if not history:
        return None
    keys = [entry.get("adjustmentKey") for entry in history]
    import_require(all(isinstance(key, str) and re.fullmatch(r"[0-9a-f]{64}", key) is not None for key in keys)
                   and len(set(keys)) == len(keys), "LEDGER_INVALID")
    return keys[-1]


def import_review_hearing_task(root, request):
    required = {"directory", "expectedRevision", "changeKey", "taskId", "taskFingerprint", "reviewKey", "decision", "note", "confirmed"}
    import_require(isinstance(request, dict) and set(request) == required and request["confirmed"] is True)
    for key in ("expectedRevision", "changeKey", "taskFingerprint", "reviewKey"):
        import_require(isinstance(request[key], str) and re.fullmatch(r"[0-9a-f]{64}", request[key]) is not None)
    import_require(isinstance(request["taskId"], str) and bool(request["taskId"]))
    import_require(request["decision"] in ("keep", "needs-adjustment"))
    note = request["note"]
    import_require(isinstance(note, str) and len(note) <= 500 and (request["decision"] != "needs-adjustment" or bool(note.strip())))
    case_dir, ledger, case_id = import_location(root, request)
    with case_lock(ledger, nofollow=True):
        import_require(import_location(root, request) == (case_dir, ledger, case_id), "CASE_MISMATCH")
        with import_safe_targets(ledger, include_views=False) as targets:
            import_validate_targets(targets)
            with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                raw = stream.read()
        revision = hashlib.sha256(raw).hexdigest()
        data = yaml.safe_load(raw)
        import_require(isinstance(data, dict), "LEDGER_INVALID")
        import_require((data.get("meta") or {}).get("案件短码") == case_id, "CASE_MISMATCH")
        hearings = data.get("开庭与听证", [])
        import_require(isinstance(hearings, list) and all(isinstance(r, dict) and isinstance(r.get(HEARING_HISTORY, []), list) and all(isinstance(e, dict) for e in r.get(HEARING_HISTORY, [])) for r in hearings), "LEDGER_INVALID")
        entries = [(row, entry) for row in hearings for entry in row.get(HEARING_HISTORY, [])]
        import_require(all(isinstance(e.get("taskReviews", []), list) and all(isinstance(x, dict) for x in e.get("taskReviews", [])) for _, e in entries), "LEDGER_INVALID")
        reviews = [(entry, review) for _, entry in entries for review in entry.get("taskReviews", []) if review.get("reviewKey") == request["reviewKey"]]
        import_require(len(reviews) <= 1, "IMPORT_CONFLICT")
        result = {"changeKey": request["changeKey"], "taskId": request["taskId"], "taskFingerprint": request["taskFingerprint"], "reviewKey": request["reviewKey"]}
        if reviews:
            entry, saved = reviews[0]
            import_require(entry.get("key") == request["changeKey"] and all(saved.get(k) == request[k] for k in ("taskId", "taskFingerprint", "decision", "note")), "IMPORT_CONFLICT")
            try:
                with import_safe_targets(ledger) as targets:
                    import_validate_targets(targets)
                    with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                        import_require(hashlib.sha256(stream.read()).hexdigest() == revision, "REVISION_CONFLICT")
                    with contextlib.redirect_stderr(io.StringIO()):
                        synced = _refresh_views(ledger, data, case_id, view_fds=targets)
            except (OSError, ImportErrorCode):
                synced = False
            return {"status": "existing", **result, "contentRevision": revision, "viewsSynced": synced}
        import_require((data.get("案件基本信息") or {}).get("生命周期状态") != CLOSED, "CASE_CLOSED")
        import_require(revision == request["expectedRevision"], "REVISION_CONFLICT")
        matches = [(row, entry) for row, entry in entries if entry.get("key") == request["changeKey"]]
        import_require(len(matches) <= 1, "IMPORT_CONFLICT")
        import_require(bool(matches), "HEARING_NOT_FOUND")
        row, entry = matches[0]
        import_require(entry is row[HEARING_HISTORY][-1] and entry.get("action") in ("reschedule", "cancel") and entry.get("confirmedBy") == "user", "HEARING_NOT_WRITABLE")
        tasks = data.get("任务")
        import_require(isinstance(tasks, list), "LEDGER_INVALID")
        matches = [t for t in tasks if isinstance(t, dict) and t.get("id") == request["taskId"]]
        import_require(len(matches) <= 1, "TASK_NOT_WRITABLE")
        import_require(bool(matches), "TASK_NOT_FOUND")
        import_require(matches[0].get("状态") in ("todo", "in_progress"), "TASK_NOT_WRITABLE")
        errors, _ = validate_data(data, case_id)
        import_require(not errors, "LEDGER_INVALID")
        import_require(hearing_task_fingerprint(matches[0]) == request["taskFingerprint"], "REVISION_CONFLICT")
        before = copy.deepcopy(data)
        entry.setdefault("taskReviews", []).append({"reviewKey": request["reviewKey"], "taskId": request["taskId"], "taskFingerprint": request["taskFingerprint"], "decision": request["decision"], "note": note, "confirmedBy": "user", "date": TODAY.isoformat(), "previousRevision": revision, "taskAdjustmentKey": latest_task_adjustment_key(matches[0])})
        with import_safe_targets(ledger) as targets:
            import_validate_targets(targets)
            with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                import_require(hashlib.sha256(stream.read()).hexdigest() == revision, "REVISION_CONFLICT")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                synced = commit_write(ledger, data, "user", "确认复核庭期待办", request["taskId"], view_fds=targets)
        updated = ledger.read_bytes()
        stored = yaml.safe_load(updated)
        import_require(stored == data and all(stored.get(k) == before.get(k) for k in ("任务", "法定期限", "案件时间线")), "WRITE_MISMATCH")
        return {"status": "recorded", **result, "contentRevision": hashlib.sha256(updated).hexdigest(), "viewsSynced": synced}


def import_update_task_details(root, request):
    required = {"directory", "expectedRevision", "taskId", "taskFingerprint", "adjustmentKey", "fields", "note", "hearingReview", "confirmed"}
    import_require(isinstance(request, dict) and set(request) == required and request["confirmed"] is True)
    for key in ("expectedRevision", "taskFingerprint", "adjustmentKey"):
        import_require(isinstance(request[key], str) and re.fullmatch(r"[0-9a-f]{64}", request[key]) is not None)
    import_require(isinstance(request["taskId"], str) and bool(request["taskId"]))
    fields = request["fields"]
    import_require(isinstance(fields, dict) and bool(fields) and set(fields) <= {"deadline", "owner"})
    if "deadline" in fields and fields["deadline"] is not None:
        value = fields["deadline"]
        import_require(isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is not None)
        try:
            datetime.date.fromisoformat(value)
        except ValueError:
            raise ImportErrorCode("INVALID_REQUEST")
    if "owner" in fields and fields["owner"] is not None:
        value = fields["owner"]
        import_require(isinstance(value, str) and value == value.strip() and 1 <= len(value) <= 80
                       and not any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in value))
    import_require(isinstance(request["note"], str) and len(request["note"]) <= 500)
    relation = request["hearingReview"]
    if relation is not None:
        import_require(isinstance(relation, dict) and set(relation) == {"changeKey", "reviewKey"})
        for key in ("changeKey", "reviewKey"):
            import_require(isinstance(relation[key], str) and re.fullmatch(r"[0-9a-f]{64}", relation[key]) is not None)
    case_dir, ledger, case_id = import_location(root, request)
    with case_lock(ledger, nofollow=True):
        import_require(import_location(root, request) == (case_dir, ledger, case_id), "CASE_MISMATCH")
        with import_safe_targets(ledger, include_views=False) as targets:
            import_validate_targets(targets)
            with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                raw = stream.read()
        revision = hashlib.sha256(raw).hexdigest()
        data = yaml.safe_load(raw)
        import_require(isinstance(data, dict), "LEDGER_INVALID")
        import_require((data.get("meta") or {}).get("案件短码") == case_id, "CASE_MISMATCH")
        tasks = data.get("任务")
        import_require(isinstance(tasks, list) and all(isinstance(t, dict) and isinstance(t.get("调整历史", []), list)
                       and all(isinstance(e, dict) for e in t.get("调整历史", [])) for t in tasks), "LEDGER_INVALID")
        found = [(t, e) for t in tasks for e in t.get("调整历史", []) if e.get("adjustmentKey") == request["adjustmentKey"]]
        import_require(len(found) <= 1, "IMPORT_CONFLICT")
        if found:
            task, entry = found[0]
            import_require(task.get("id") == request["taskId"] and all(entry.get(k) == request[k]
                           for k in ("fields", "taskFingerprint", "hearingReview", "note")), "IMPORT_CONFLICT")
            try:
                with import_safe_targets(ledger) as targets:
                    import_validate_targets(targets)
                    with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                        import_require(hashlib.sha256(stream.read()).hexdigest() == revision, "REVISION_CONFLICT")
                    with contextlib.redirect_stderr(io.StringIO()):
                        synced = _refresh_views(ledger, data, case_id, view_fds=targets)
            except (OSError, ImportErrorCode):
                synced = False
            return {"status": "existing", "taskId": task["id"], "adjustmentKey": request["adjustmentKey"],
                    "previousFingerprint": entry["taskFingerprint"], "resultingFingerprint": entry["resultingFingerprint"],
                    "contentRevision": revision, "viewsSynced": synced}
        import_require((data.get("案件基本信息") or {}).get("生命周期状态") != CLOSED, "CASE_CLOSED")
        import_require(revision == request["expectedRevision"], "REVISION_CONFLICT")
        matches = [t for t in tasks if t.get("id") == request["taskId"]]
        import_require(len(matches) <= 1, "TASK_NOT_WRITABLE")
        import_require(bool(matches), "TASK_NOT_FOUND")
        task = matches[0]
        import_require(task.get("状态") in ("todo", "in_progress"), "TASK_NOT_WRITABLE")
        errors, _ = validate_data(data, case_id)
        import_require(not errors, "LEDGER_INVALID")
        import_require(hearing_task_fingerprint(task) == request["taskFingerprint"], "REVISION_CONFLICT")
        adjustment_version = latest_task_adjustment_key(task)
        if relation is not None:
            hearings = data.get("开庭与听证", [])
            import_require(isinstance(hearings, list) and all(isinstance(r, dict) and isinstance(r.get(HEARING_HISTORY, []), list)
                           and all(isinstance(e, dict) and isinstance(e.get("taskReviews", []), list)
                                   and all(isinstance(x, dict) for x in e.get("taskReviews", [])) for e in r.get(HEARING_HISTORY, []))
                           for r in hearings), "LEDGER_INVALID")
            entries = [(r, e) for r in hearings for e in r.get(HEARING_HISTORY, [])]
            changes = [(r, e) for r, e in entries if e.get("key") == relation["changeKey"]]
            import_require(len(changes) <= 1, "IMPORT_CONFLICT")
            import_require(bool(changes), "HEARING_NOT_FOUND")
            row, entry = changes[0]
            import_require(entry is row[HEARING_HISTORY][-1] and entry.get("action") in ("reschedule", "cancel")
                           and entry.get("confirmedBy") == "user", "HEARING_NOT_WRITABLE")
            all_reviews = [(e, review) for _, e in entries for review in e.get("taskReviews", [])
                           if review.get("reviewKey") == relation["reviewKey"]]
            import_require(len(all_reviews) == 1, "IMPORT_CONFLICT")
            saved_entry, review = all_reviews[0]
            task_reviews = [x for x in entry.get("taskReviews", []) if x.get("taskId") == request["taskId"]]
            import_require(saved_entry is entry and task_reviews and task_reviews[-1] is review
                           and review.get("decision") == "needs-adjustment" and review.get("confirmedBy") == "user"
                           and review.get("taskFingerprint") == request["taskFingerprint"]
                           and review.get("taskAdjustmentKey") == adjustment_version, "HEARING_NOT_WRITABLE")
        def normalized(value):
            return value.isoformat() if isinstance(value, (datetime.date, datetime.datetime)) else value
        previous = {"deadline": normalized(task.get("截止日期")), "owner": normalized(task.get("负责人"))}
        import_require(all(value is None or isinstance(value, str) for value in previous.values()), "LEDGER_INVALID")
        next_values = {**previous, **fields}
        import_require(any(previous[k] != fields[k] for k in fields))
        before = copy.deepcopy(data)
        for key, value in fields.items():
            task[{"deadline": "截止日期", "owner": "负责人"}[key]] = value
        task["任务版本"] = request["adjustmentKey"]
        resulting = hearing_task_fingerprint(task)
        task.setdefault("调整历史", []).append({"adjustmentKey": request["adjustmentKey"], "fields": fields,
            "previous": previous, "next": next_values, "taskFingerprint": request["taskFingerprint"],
            "resultingFingerprint": resulting, "hearingReview": relation, "note": request["note"],
            "confirmedBy": "user", "date": TODAY.isoformat(), "previousRevision": revision})
        with import_safe_targets(ledger) as targets:
            import_validate_targets(targets)
            with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                import_require(hashlib.sha256(stream.read()).hexdigest() == revision, "REVISION_CONFLICT")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                synced = commit_write(ledger, data, "user", "确认调整任务", request["taskId"], view_fds=targets)
        updated = ledger.read_bytes()
        stored = yaml.safe_load(updated)
        import_require(stored == data and all(stored.get(k) == before.get(k) for k in ("法定期限", "案件时间线", "开庭与听证")), "WRITE_MISMATCH")
        import_require([t for t in stored["任务"] if t.get("id") != request["taskId"]] ==
                       [t for t in before["任务"] if t.get("id") != request["taskId"]], "WRITE_MISMATCH")
        return {"status": "changed", "taskId": request["taskId"], "adjustmentKey": request["adjustmentKey"],
                "previousFingerprint": request["taskFingerprint"], "resultingFingerprint": resulting,
                "contentRevision": hashlib.sha256(updated).hexdigest(), "viewsSynced": synced}


def cmd_update_task_details(root):
    try:
        raw = sys.stdin.buffer.read(65537)
        import_require(len(raw) <= 65536)
        result = import_update_task_details(root, json.loads(raw, object_pairs_hook=import_json_object))
    except (json.JSONDecodeError, UnicodeDecodeError):
        print(json.dumps({"code": "INVALID_REQUEST"}), file=sys.stderr)
        return 1
    except ImportErrorCode as error:
        print(json.dumps({"code": error.code}), file=sys.stderr)
        return 1
    except (Exception, SystemExit):
        print(json.dumps({"code": "IMPORT_FAILED"}), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


def excerpt_rows(data):
    rows = data.get(EXCERPT_SECTION)
    if rows is None:
        return []
    import_require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows), "LEDGER_INVALID")
    return rows


def _excerpt_fingerprint(quote, source):
    return hashlib.sha256(json.dumps({"quote": quote, "source": source}, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def _resync_existing_views(ledger, data, case_id, revision):
    """重试命中已写入的记录时，补一次派生视图同步，不改台账。"""
    try:
        with import_safe_targets(ledger) as targets:
            import_validate_targets(targets)
            with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                import_require(hashlib.sha256(stream.read()).hexdigest() == revision, "REVISION_CONFLICT")
            with contextlib.redirect_stderr(io.StringIO()):
                return bool(_refresh_views(ledger, data, case_id, view_fds=targets))
    except (OSError, ImportErrorCode):
        return False


def import_save_excerpt(root, request):
    """律师确认后保存一条摘录：引句连同原件摘要、页码与可核位置写入案卷。

    没有来源的手工主张以 来源=None 保存，由消费方标明来源待补。同一来源位置
    的同一引句只保留一条；重试沿用相同摘录键。只新增一行，待办、期限、庭期
    与时间线不动。
    """
    required = {"directory", "expectedRevision", "excerptKey", "quote", "source", "confirmed"}
    import_require(isinstance(request, dict) and set(request) == required and request["confirmed"] is True)
    for key in ("expectedRevision", "excerptKey"):
        import_require(isinstance(request[key], str) and re.fullmatch(r"[0-9a-f]{64}", request[key]) is not None)
    quote, source = request["quote"], request["source"]
    import_require(excerpt_text_ok(quote))
    if source is None:
        stored = None
    else:
        import_require(isinstance(source, dict) and {"relativePath", "sha256"} <= set(source)
                       and set(source) <= {"relativePath", "sha256", "page", "offset", "textSha256"})
        stored = {"path": source["relativePath"], "sha256": source["sha256"], "page": source.get("page"),
                  "offset": source.get("offset"), "textSha256": source.get("textSha256")}
        import_require(excerpt_source_ok(stored))
    case_dir, ledger, case_id = import_location(root, request)
    if stored is not None:
        source_path = import_safe_file(case_dir, stored["path"])
        import_require(source_path not in (ledger, ledger.parent / "案件视图.md", ledger.parent / "案件视图.html"),
                       "UNSAFE_PATH")
    fingerprint = _excerpt_fingerprint(quote, stored)
    with case_lock(ledger, nofollow=True):
        import_require(import_location(root, request) == (case_dir, ledger, case_id), "CASE_MISMATCH")
        if stored is not None:
            import_require(import_file_hash(case_dir, stored["path"]) == stored["sha256"], "SOURCE_CHANGED")
        raw = ledger.read_bytes()
        data = yaml.safe_load(raw)
        import_require(isinstance(data, dict), "LEDGER_INVALID")
        import_require((data.get("meta") or {}).get("案件短码") == case_id, "CASE_MISMATCH")
        excerpts = excerpt_rows(data)
        current_revision = hashlib.sha256(raw).hexdigest()
        found = [row for row in excerpts if isinstance(row.get("导入来源"), dict)
                 and row["导入来源"].get("key") == request["excerptKey"]]
        import_require(len(found) <= 1, "IMPORT_CONFLICT")
        if found:
            import_require(isinstance(found[0].get("id"), str) and EXCERPT_ID_RE.fullmatch(found[0]["id"]),
                           "LEDGER_INVALID")
            import_require(found[0]["导入来源"].get("fingerprint") == fingerprint, "IMPORT_CONFLICT")
            return {"status": "existing", "excerptId": found[0]["id"], "contentRevision": current_revision,
                    "viewsSynced": _resync_existing_views(ledger, data, case_id, current_revision)}
        import_require((data.get("案件基本信息") or {}).get("生命周期状态") != CLOSED, "CASE_CLOSED")
        import_require(current_revision == request["expectedRevision"], "REVISION_CONFLICT")
        import_require(not any(isinstance(row.get("导入来源"), dict)
                               and row["导入来源"].get("fingerprint") == fingerprint for row in excerpts),
                       "DUPLICATE_CANDIDATE")
        errors, _ = validate_data(data, case_id)
        import_require(not errors, "LEDGER_INVALID")
        numbers = [int(match.group(1)) for row in excerpts
                   if (match := EXCERPT_ID_RE.fullmatch(str(row.get("id") or "")))]
        excerpt_id = f"excerpt_{max(numbers, default=0) + 1:03d}"
        before = copy.deepcopy(data)
        data.setdefault(EXCERPT_SECTION, []).append({
            "id": excerpt_id, "引句": quote, "来源": stored, "笔记": [], "source": "user",
            "创建日期": TODAY.isoformat(), "导入来源": {"key": request["excerptKey"], "fingerprint": fingerprint}})
        with import_safe_targets(ledger) as targets:
            if stored is not None:
                import_require(import_file_hash(case_dir, stored["path"]) == stored["sha256"], "SOURCE_CHANGED")
            import_validate_targets(targets)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                synced = commit_write(ledger, data, "user", "确认保存摘录", excerpt_id, view_fds=targets)
        updated = ledger.read_bytes()
        stored_data = yaml.safe_load(updated)
        import_require(stored_data == data and all(stored_data.get(k) == before.get(k)
                       for k in ("任务", "法定期限", "案件时间线", "开庭与听证", "证据索引")), "WRITE_MISMATCH")
        import_require([row for row in stored_data[EXCERPT_SECTION] if row.get("id") != excerpt_id]
                       == before.get(EXCERPT_SECTION, []), "WRITE_MISMATCH")
        return {"status": "created", "excerptId": excerpt_id,
                "contentRevision": hashlib.sha256(updated).hexdigest(), "viewsSynced": synced}


def import_note_excerpt(root, request):
    """律师确认后给一条摘录追加笔记；不改引句与来源，也不动其他摘录。"""
    required = {"directory", "expectedRevision", "excerptId", "noteKey", "note", "confirmed"}
    import_require(isinstance(request, dict) and set(request) == required and request["confirmed"] is True)
    for key in ("expectedRevision", "noteKey"):
        import_require(isinstance(request[key], str) and re.fullmatch(r"[0-9a-f]{64}", request[key]) is not None)
    import_require(isinstance(request["excerptId"], str) and EXCERPT_ID_RE.fullmatch(request["excerptId"]) is not None)
    import_require(excerpt_text_ok(request["note"]))
    case_dir, ledger, case_id = import_location(root, request)
    with case_lock(ledger, nofollow=True):
        import_require(import_location(root, request) == (case_dir, ledger, case_id), "CASE_MISMATCH")
        with import_safe_targets(ledger, include_views=False) as targets:
            import_validate_targets(targets)
            with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                raw = stream.read()
        revision = hashlib.sha256(raw).hexdigest()
        data = yaml.safe_load(raw)
        import_require(isinstance(data, dict), "LEDGER_INVALID")
        import_require((data.get("meta") or {}).get("案件短码") == case_id, "CASE_MISMATCH")
        excerpts = excerpt_rows(data)
        import_require(all(isinstance(row.get("笔记", []), list) and all(isinstance(n, dict) for n in row.get("笔记", []))
                       for row in excerpts), "LEDGER_INVALID")
        found = [(row, note) for row in excerpts for note in row.get("笔记", [])
                 if note.get("key") == request["noteKey"]]
        import_require(len(found) <= 1, "IMPORT_CONFLICT")
        if found:
            row, note = found[0]
            import_require(isinstance(row.get("id"), str) and EXCERPT_ID_RE.fullmatch(row["id"]), "LEDGER_INVALID")
            import_require(row.get("id") == request["excerptId"] and note.get("内容") == request["note"],
                           "IMPORT_CONFLICT")
            return {"status": "existing", "excerptId": row["id"], "noteKey": request["noteKey"],
                    "contentRevision": revision,
                    "viewsSynced": _resync_existing_views(ledger, data, case_id, revision)}
        import_require((data.get("案件基本信息") or {}).get("生命周期状态") != CLOSED, "CASE_CLOSED")
        import_require(revision == request["expectedRevision"], "REVISION_CONFLICT")
        matches = [row for row in excerpts if row.get("id") == request["excerptId"]]
        import_require(len(matches) <= 1, "LEDGER_INVALID")
        import_require(bool(matches), "EXCERPT_NOT_FOUND")
        errors, _ = validate_data(data, case_id)
        import_require(not errors, "LEDGER_INVALID")
        before = copy.deepcopy(data)
        matches[0].setdefault("笔记", []).append({
            "key": request["noteKey"], "日期": TODAY.isoformat(), "内容": request["note"]})
        with import_safe_targets(ledger) as targets:
            import_validate_targets(targets)
            with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                import_require(hashlib.sha256(stream.read()).hexdigest() == revision, "REVISION_CONFLICT")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                synced = commit_write(ledger, data, "user", "确认追加摘录笔记", request["excerptId"], view_fds=targets)
        updated = ledger.read_bytes()
        stored = yaml.safe_load(updated)
        import_require(stored == data and all(stored.get(k) == before.get(k)
                       for k in ("任务", "法定期限", "案件时间线", "开庭与听证", "证据索引")), "WRITE_MISMATCH")
        import_require([row for row in stored[EXCERPT_SECTION] if row.get("id") != request["excerptId"]]
                       == [row for row in before.get(EXCERPT_SECTION, []) if row.get("id") != request["excerptId"]],
                       "WRITE_MISMATCH")
        return {"status": "created", "excerptId": request["excerptId"], "noteKey": request["noteKey"],
                "contentRevision": hashlib.sha256(updated).hexdigest(), "viewsSynced": synced}


def _unique_excerpt(excerpts, excerpt_id):
    matches = [row for row in excerpts if row.get("id") == excerpt_id]
    import_require(len(matches) <= 1, "LEDGER_INVALID")
    import_require(bool(matches), "EXCERPT_NOT_FOUND")
    return matches[0]


def _fact_link_key(fact_key, excerpt_id):
    return hashlib.sha256(f"{fact_key}:{excerpt_id}".encode()).hexdigest()


def _fact_fingerprint(claim, excerpts):
    # The order of excerpts is not part of the claim: the same set must map to one fingerprint.
    return hashlib.sha256(json.dumps({"claim": claim, "excerpts": sorted(excerpts)}, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def import_save_fact(root, request):
    """律师确认后保存一条事实主张并关联若干摘录。

    主张只能关联已存在且编号唯一的摘录；关联关系记在事实行的 关联摘录 与
    关联历史（幂等键、摘录、日期）。同一主张关联同一组摘录只保留一条；重试沿用
    相同事实键。只新增一行，摘录、待办、期限与庭期不动。
    """
    required = {"directory", "expectedRevision", "factKey", "claim", "excerpts", "confirmed"}
    import_require(isinstance(request, dict) and set(request) == required and request["confirmed"] is True)
    for key in ("expectedRevision", "factKey"):
        import_require(isinstance(request[key], str) and re.fullmatch(r"[0-9a-f]{64}", request[key]) is not None)
    claim, excerpts = request["claim"], request["excerpts"]
    import_require(excerpt_text_ok(claim))
    import_require(isinstance(excerpts, list) and excerpts
                   and all(isinstance(x, str) and EXCERPT_ID_RE.fullmatch(x) for x in excerpts)
                   and len(set(excerpts)) == len(excerpts))
    case_dir, ledger, case_id = import_location(root, request)
    fingerprint = _fact_fingerprint(claim, excerpts)
    with case_lock(ledger, nofollow=True):
        import_require(import_location(root, request) == (case_dir, ledger, case_id), "CASE_MISMATCH")
        raw = ledger.read_bytes()
        data = yaml.safe_load(raw)
        import_require(isinstance(data, dict), "LEDGER_INVALID")
        import_require((data.get("meta") or {}).get("案件短码") == case_id, "CASE_MISMATCH")
        facts = fact_rows(data)
        current_revision = hashlib.sha256(raw).hexdigest()
        found = [row for row in facts if isinstance(row.get("导入来源"), dict)
                 and row["导入来源"].get("key") == request["factKey"]]
        import_require(len(found) <= 1, "IMPORT_CONFLICT")
        if found:
            import_require(isinstance(found[0].get("id"), str) and FACT_ID_RE.fullmatch(found[0]["id"]),
                           "LEDGER_INVALID")
            import_require(found[0]["导入来源"].get("fingerprint") == fingerprint, "IMPORT_CONFLICT")
            return {"status": "existing", "factId": found[0]["id"], "contentRevision": current_revision,
                    "viewsSynced": _resync_existing_views(ledger, data, case_id, current_revision)}
        import_require((data.get("案件基本信息") or {}).get("生命周期状态") != CLOSED, "CASE_CLOSED")
        import_require(current_revision == request["expectedRevision"], "REVISION_CONFLICT")
        errors, _ = validate_data(data, case_id)
        import_require(not errors, "LEDGER_INVALID")
        # The import fingerprint identifies the original confirmed save request.
        # Duplicate detection concerns the current claim/link set, not that original request.
        import_require(not any(_fact_fingerprint(row["主张"], row["关联摘录"]) == fingerprint
                               for row in facts), "DUPLICATE_CANDIDATE")
        rows = excerpt_rows(data)
        for excerpt_id in excerpts:
            _unique_excerpt(rows, excerpt_id)
        numbers = [int(match.group(1)) for row in facts
                   if (match := FACT_ID_RE.fullmatch(str(row.get("id") or "")))]
        fact_id = f"fact_{max(numbers, default=0) + 1:03d}"
        before = copy.deepcopy(data)
        data.setdefault(FACT_SECTION, []).append({
            "id": fact_id, "主张": claim, "关联摘录": sorted(excerpts),
            # One history key per link, derived from the fact key and the excerpt, so keys stay unique.
            "关联历史": [{"key": _fact_link_key(request["factKey"], excerpt_id), "excerptId": excerpt_id,
                         "日期": TODAY.isoformat()} for excerpt_id in sorted(excerpts)],
            "source": "user", "创建日期": TODAY.isoformat(),
            "导入来源": {"key": request["factKey"], "fingerprint": fingerprint}})
        with import_safe_targets(ledger) as targets:
            import_validate_targets(targets)
            with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                import_require(hashlib.sha256(stream.read()).hexdigest() == current_revision, "REVISION_CONFLICT")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                synced = commit_write(ledger, data, "user", "确认保存事实主张", fact_id, view_fds=targets)
        updated = ledger.read_bytes()
        stored_data = yaml.safe_load(updated)
        import_require(stored_data == data and all(stored_data.get(k) == before.get(k)
                       for k in ("任务", "法定期限", "案件时间线", "开庭与听证", "证据索引", EXCERPT_SECTION)),
                       "WRITE_MISMATCH")
        import_require([row for row in stored_data[FACT_SECTION] if row.get("id") != fact_id]
                       == before.get(FACT_SECTION, []), "WRITE_MISMATCH")
        return {"status": "created", "factId": fact_id,
                "contentRevision": hashlib.sha256(updated).hexdigest(), "viewsSynced": synced}


def import_link_fact(root, request):
    """律师确认后给一条事实主张追加一条摘录关联；不改主张，也不动其他事实与摘录。"""
    required = {"directory", "expectedRevision", "factId", "excerptId", "linkKey", "confirmed"}
    import_require(isinstance(request, dict) and set(request) == required and request["confirmed"] is True)
    for key in ("expectedRevision", "linkKey"):
        import_require(isinstance(request[key], str) and re.fullmatch(r"[0-9a-f]{64}", request[key]) is not None)
    import_require(isinstance(request["factId"], str) and FACT_ID_RE.fullmatch(request["factId"]) is not None)
    import_require(isinstance(request["excerptId"], str) and EXCERPT_ID_RE.fullmatch(request["excerptId"]) is not None)
    case_dir, ledger, case_id = import_location(root, request)
    with case_lock(ledger, nofollow=True):
        import_require(import_location(root, request) == (case_dir, ledger, case_id), "CASE_MISMATCH")
        raw = ledger.read_bytes()
        data = yaml.safe_load(raw)
        import_require(isinstance(data, dict), "LEDGER_INVALID")
        import_require((data.get("meta") or {}).get("案件短码") == case_id, "CASE_MISMATCH")
        facts = fact_rows(data)
        import_require(all(isinstance(row.get("关联历史", []), list)
                       and all(isinstance(e, dict) for e in row.get("关联历史", [])) for row in facts), "LEDGER_INVALID")
        revision = hashlib.sha256(raw).hexdigest()
        found = [(row, entry) for row in facts for entry in row.get("关联历史", [])
                 if entry.get("key") == request["linkKey"]]
        import_require(len(found) <= 1, "IMPORT_CONFLICT")
        if found:
            row, entry = found[0]
            import_require(isinstance(row.get("id"), str) and FACT_ID_RE.fullmatch(row["id"]), "LEDGER_INVALID")
            import_require(row.get("id") == request["factId"] and entry.get("excerptId") == request["excerptId"],
                           "IMPORT_CONFLICT")
            return {"status": "existing", "factId": row["id"], "linkKey": request["linkKey"],
                    "contentRevision": revision,
                    "viewsSynced": _resync_existing_views(ledger, data, case_id, revision)}
        matches = [row for row in facts if row.get("id") == request["factId"]]
        import_require(len(matches) <= 1, "LEDGER_INVALID")
        import_require(bool(matches), "FACT_NOT_FOUND")
        fact = matches[0]
        _unique_excerpt(excerpt_rows(data), request["excerptId"])
        import_require(isinstance(fact.get("关联摘录"), list), "LEDGER_INVALID")
        if request["excerptId"] in fact["关联摘录"]:
            # Already linked under another key: echo the key the ledger holds so the caller can tell.
            stored_key = next((entry.get("key") for entry in fact.get("关联历史", [])
                               if isinstance(entry, dict) and entry.get("excerptId") == request["excerptId"]), None)
            return {"status": "existing", "factId": fact["id"], "linkKey": stored_key, "alreadyLinked": True,
                    "contentRevision": revision,
                    "viewsSynced": _resync_existing_views(ledger, data, case_id, revision)}
        import_require((data.get("案件基本信息") or {}).get("生命周期状态") != CLOSED, "CASE_CLOSED")
        import_require(revision == request["expectedRevision"], "REVISION_CONFLICT")
        errors, warns_ = validate_data(data, case_id)
        import_require(not errors, "LEDGER_INVALID")
        before = copy.deepcopy(data)
        fact["关联摘录"].append(request["excerptId"])
        fact.setdefault("关联历史", []).append({"key": request["linkKey"], "excerptId": request["excerptId"],
                                                "日期": TODAY.isoformat()})
        # Keep the original save request fingerprint immutable. A later save of the same
        # claim with the current complete set is detected separately by import_save_fact.
        with import_safe_targets(ledger) as targets:
            import_validate_targets(targets)
            with os.fdopen(os.dup(targets[ledger]), "rb") as stream:
                import_require(hashlib.sha256(stream.read()).hexdigest() == revision, "REVISION_CONFLICT")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                synced = commit_write(ledger, data, "user", "确认关联事实摘录", request["factId"], view_fds=targets)
        updated = ledger.read_bytes()
        stored = yaml.safe_load(updated)
        import_require(stored == data and all(stored.get(k) == before.get(k)
                       for k in ("任务", "法定期限", "案件时间线", "开庭与听证", "证据索引", EXCERPT_SECTION)),
                       "WRITE_MISMATCH")
        import_require([row for row in stored[FACT_SECTION] if row.get("id") != request["factId"]]
                       == [row for row in before.get(FACT_SECTION, []) if row.get("id") != request["factId"]],
                       "WRITE_MISMATCH")
        return {"status": "created", "factId": request["factId"], "linkKey": request["linkKey"],
                "contentRevision": hashlib.sha256(updated).hexdigest(), "viewsSynced": synced}


def import_add_excerpt_task(root, request):
    """律师确认后从一条摘录登记待办；不改摘录，也不完成任何任务。

    待办的 关联文件 与 导入来源 指向摘录的原件（手工主张无来源时为空），并记录
    关联摘录 编号，消费方据此回到同版原页。同一摘录同一组任务字段只登记一条。
    """
    required = {"directory", "expectedRevision", "taskKey", "excerptId", "title", "owner", "deadline", "confirmed"}
    import_require(isinstance(request, dict) and set(request) == required and request["confirmed"] is True)
    for key in ("expectedRevision", "taskKey"):
        import_require(isinstance(request[key], str) and re.fullmatch(r"[0-9a-f]{64}", request[key]) is not None)
    import_require(isinstance(request["excerptId"], str) and EXCERPT_ID_RE.fullmatch(request["excerptId"]) is not None)
    title, owner, deadline = request["title"], request["owner"], request["deadline"]
    import_require(isinstance(title, str) and title == title.strip() and 0 < len(title) <= 500)
    import_require(owner is None or (isinstance(owner, str) and owner == owner.strip() and 0 < len(owner) <= 200))
    if deadline is not None:
        import_require(isinstance(deadline, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", deadline) is not None)
        try:
            datetime.date.fromisoformat(deadline)
        except ValueError:
            raise ImportErrorCode("INVALID_REQUEST")
    case_dir, ledger, case_id = import_location(root, request)
    with case_lock(ledger, nofollow=True):
        import_require(import_location(root, request) == (case_dir, ledger, case_id), "CASE_MISMATCH")
        raw = ledger.read_bytes()
        data = yaml.safe_load(raw)
        import_require(isinstance(data, dict), "LEDGER_INVALID")
        import_require((data.get("meta") or {}).get("案件短码") == case_id, "CASE_MISMATCH")
        tasks = data.get("任务")
        import_require(isinstance(tasks, list) and all(isinstance(item, dict) for item in tasks), "LEDGER_INVALID")
        excerpt = _unique_excerpt(excerpt_rows(data), request["excerptId"])
        source = excerpt.get("来源")
        fingerprint = hashlib.sha256(json.dumps(
            {"excerptId": request["excerptId"], "source": source, "task": {"title": title, "owner": owner, "deadline": deadline}},
            sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
        current_revision = hashlib.sha256(raw).hexdigest()
        found = [item for item in tasks if isinstance(item.get("导入来源"), dict)
                 and item["导入来源"].get("key") == request["taskKey"]]
        import_require(len(found) <= 1, "IMPORT_CONFLICT")
        if found:
            import_require(isinstance(found[0].get("id"), str) and re.fullmatch(r"task_\d{3,}", found[0]["id"]), "LEDGER_INVALID")
            import_require(found[0]["导入来源"].get("fingerprint") == fingerprint
                           and found[0]["导入来源"].get("excerptId") == request["excerptId"], "IMPORT_CONFLICT")
            return {"status": "existing", "taskId": found[0]["id"], "contentRevision": current_revision,
                    "viewsSynced": _resync_existing_views(ledger, data, case_id, current_revision)}
        import_require((data.get("案件基本信息") or {}).get("生命周期状态") != CLOSED, "CASE_CLOSED")
        import_require(current_revision == request["expectedRevision"], "REVISION_CONFLICT")
        import_require(not any(isinstance(item.get("导入来源"), dict)
                               and item["导入来源"].get("fingerprint") == fingerprint for item in tasks),
                       "DUPLICATE_CANDIDATE")
        errors, _ = validate_data(data, case_id)
        import_require(not errors, "LEDGER_INVALID")
        used = {int(match.group(1)) for item in tasks if (match := re.fullmatch(r"task_(\d+)", str(item.get("id") or "")))}
        task_id = f"task_{max(used, default=0) + 1:03d}"
        before = copy.deepcopy(data)
        origin = {"key": request["taskKey"], "fingerprint": fingerprint, "excerptId": request["excerptId"]}
        relative = None
        if isinstance(source, dict):
            relative = source.get("path")
            origin.update({"path": relative, "sha256": source.get("sha256"), "page": source.get("page")})
            import_require((case_dir / relative).exists() and not (case_dir / relative).is_symlink(), "SOURCE_CHANGED")
            source_path = import_safe_file(case_dir, relative)
            import_require(source_path not in (ledger, ledger.parent / "案件视图.md", ledger.parent / "案件视图.html"),
                           "UNSAFE_PATH")
            import_require(import_file_hash(case_dir, relative) == source.get("sha256"), "SOURCE_CHANGED")
        tasks.append({"id": task_id, "名称": title, "状态": "todo", "优先级": "medium",
                      "截止日期": deadline, "负责人": owner, "描述": "",
                      "关联文件": relative, "关联摘录": request["excerptId"],
                      "source": "user", "导入来源": origin})
        with import_safe_targets(ledger) as targets:
            if relative is not None:
                import_require(import_file_hash(case_dir, relative) == source.get("sha256"), "SOURCE_CHANGED")
            import_validate_targets(targets)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                synced = commit_write(ledger, data, "user", "确认从摘录登记待办", task_id, view_fds=targets)
        updated = ledger.read_bytes()
        stored = yaml.safe_load(updated)
        import_require(stored == data and all(stored.get(k) == before.get(k)
                       for k in ("法定期限", "案件时间线", "开庭与听证", "证据索引", EXCERPT_SECTION, FACT_SECTION)),
                       "WRITE_MISMATCH")
        import_require([t for t in stored["任务"] if t.get("id") != task_id] == before.get("任务", []), "WRITE_MISMATCH")
        return {"status": "created", "taskId": task_id,
                "contentRevision": hashlib.sha256(updated).hexdigest(), "viewsSynced": synced}


def _excerpt_command(root, handler):
    try:
        raw = sys.stdin.buffer.read(65537)
        import_require(len(raw) <= 65536)
        result = handler(root, json.loads(raw, object_pairs_hook=import_json_object))
    except (json.JSONDecodeError, UnicodeDecodeError):
        print(json.dumps({"code": "INVALID_REQUEST"}), file=sys.stderr)
        return 1
    except ImportErrorCode as error:
        print(json.dumps({"code": error.code}), file=sys.stderr)
        return 1
    except (Exception, SystemExit):
        print(json.dumps({"code": "IMPORT_FAILED"}), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


def cmd_save_excerpt(root):
    return _excerpt_command(root, import_save_excerpt)


def cmd_note_excerpt(root):
    return _excerpt_command(root, import_note_excerpt)


def cmd_save_fact(root):
    return _excerpt_command(root, import_save_fact)


def cmd_link_fact(root):
    return _excerpt_command(root, import_link_fact)


def cmd_add_excerpt_task(root):
    return _excerpt_command(root, import_add_excerpt_task)


def cmd_review_hearing_task(root):
    try:
        raw = sys.stdin.buffer.read(65537)
        import_require(len(raw) <= 65536)
        result = import_review_hearing_task(root, json.loads(raw, object_pairs_hook=import_json_object))
    except (json.JSONDecodeError, UnicodeDecodeError):
        print(json.dumps({"code": "INVALID_REQUEST"}), file=sys.stderr)
        return 1
    except ImportErrorCode as error:
        print(json.dumps({"code": error.code}), file=sys.stderr)
        return 1
    except (Exception, SystemExit):
        print(json.dumps({"code": "IMPORT_FAILED"}), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


def cmd_change_hearing(root):
    try:
        raw = sys.stdin.buffer.read(65537)
        import_require(len(raw) <= 65536)
        request = json.loads(raw, object_pairs_hook=import_json_object)
        result = import_change_hearing(root, request)
    except ImportErrorCode as error:
        print(json.dumps({"code": error.code}), file=sys.stderr)
        return 1
    except (Exception, SystemExit):
        print(json.dumps({"code": "IMPORT_FAILED"}), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


def cmd_import_summons_task(root):
    try:
        raw = sys.stdin.buffer.read(65537)
        import_require(len(raw) <= 65536)
        request = json.loads(raw, object_pairs_hook=import_json_object)
        result = import_summons_task(root, request)
    except ImportErrorCode as error:
        print(json.dumps({"code": error.code}), file=sys.stderr)
        return 1
    except (Exception, SystemExit):
        print(json.dumps({"code": "IMPORT_FAILED"}), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


def cmd_complete_task(root):
    try:
        raw = sys.stdin.buffer.read(65537)
        import_require(len(raw) <= 65536)
        request = json.loads(raw, object_pairs_hook=import_json_object)
        result = import_complete_task(root, request)
    except ImportErrorCode as error:
        print(json.dumps({"code": error.code}), file=sys.stderr)
        return 1
    except (Exception, SystemExit):
        print(json.dumps({"code": "IMPORT_FAILED"}), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


def cmd_list(root, *_a, **_k):
    out = []
    for cid, d in case_dirs(root).items():
        matches = sorted(d.glob(CASE_YAML_GLOB))
        if not matches:
            out.append({"案件": cid, "目录": d.name, "unmigrated": True})
            continue
        data = load_case(matches[0])
        stage, _ = resolve_stage(data)
        deadline_rows = [deadline_display(d2) for d2 in data.get("法定期限") or []]
        dl = [x for x in deadline_rows if x["告警"] not in (None, "normal")]
        out.append({
            "案件": cid, "名称": (data.get("案件基本信息") or {}).get("案件名称"),
            "生命周期": (data.get("案件基本信息") or {}).get("生命周期状态"),
            "阶段": stage,
            "任务": {s: sum(1 for t in data.get("任务") or [] if t.get("状态") == s) for s in TRI_STATE},
            "临期期限": len(dl),
            "待核期限": sum(1 for row in deadline_rows if row["日期待核"]),
        })
    print(json.dumps(out, ensure_ascii=False, indent=2))


def cmd_add_task(root, case_id, args):
    path = case_yaml_path(root, case_id)
    with case_lock(path):
        data = load_case(path)
        tasks = data.setdefault("任务", [])
        existing = {int(m.group(1)) for t in tasks if (m := re.match(r"^task_(\d+)$", str(t.get("id") or "")))}
        new_id = f"task_{max(existing, default=0) + 1:03d}"
        if args.priority not in PRIORITY:
            die(f"--priority 枚举非法（{PRIORITY}）")
        if args.deadline is not None and _deadline_date_kind(args.deadline) != "day":
            die("--deadline 须为有效 YYYY-MM-DD 日期")
        tasks.append({"id": new_id, "名称": args.title, "状态": "todo", "优先级": args.priority,
                      "截止日期": args.deadline, "负责人": args.owner, "描述": args.desc or "",
                      "source": args.actor})
        commit_write(path, data, args.actor, "新增任务", f"{new_id} {args.title}")
    print(f"✅ 已新增任务 {new_id}（source={args.actor}）")


def cmd_set_status(root, case_id, args):
    path = case_yaml_path(root, case_id)
    with case_lock(path):
        data = load_case(path)
        if args.status not in TRI_STATE:
            die(f"状态枚举非法（{TRI_STATE}）")
        task = next((t for t in data.get("任务") or [] if t.get("id") == args.task_id), None)
        if not task:
            die(f"未找到任务 {args.task_id}（show 可查全部 id）")
        if task.get("source") == "user" and args.actor != "user":
            die(f"任务 {args.task_id} 由律师手工创建（source=user），AI 不得改写；"
                f"请律师经看板操作，或 --actor user 显式代行")
        old = task.get("状态")
        task["状态"] = args.status
        commit_write(path, data, args.actor, "推进任务", f"{args.task_id} {task.get('名称')}: {old} → {args.status}")
    print(f"✅ {args.task_id}: {old} → {args.status}")


def cmd_add_deadline(root, case_id, args):
    path = case_yaml_path(root, case_id)
    with case_lock(path):
        data = load_case(path)
        if _deadline_date_kind(args.end) != "day":
            die("--end 必填且须为有效 YYYY-MM-DD 日期")
        dtype = args.type
        if not dtype:
            dtype = next((t for t in DL_TYPE if t in args.name), "其他")
        if dtype not in DL_TYPE:
            die(f"--type 枚举非法（{DL_TYPE}）")
        if args.start is not None and _deadline_date_kind(args.start) != "day":
            die("--start 须为有效 YYYY-MM-DD 日期")
        row = {"类型": dtype, "名称": args.name, "天数": args.days, "起算日期": args.start,
               "截止日期": args.end, "状态": "todo", "法律依据": args.basis,
               "抵消标记": None, "source": args.actor}
        data.setdefault("法定期限", []).append(row)
        commit_write(path, data, args.actor, "登记期限", f"{dtype}|{args.name} 截止 {args.end}")
    print(f"✅ 已登记期限 {args.name}（截止 {args.end}，剩余 {days_left(args.end)} 天）")


def _mailing_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _mailing_relative_file(value):
    if not isinstance(value, str) or not value.strip():
        return False
    normalized = value.replace(chr(92), "/")
    return (not normalized.startswith(("/", "~"))
            and not re.match(r"^[A-Za-z]:", normalized)
            and ".." not in normalized.split("/")
            and "\x00" not in normalized)


def _check_mailing_file(value, case_path):
    if value is None:
        return
    if not _mailing_relative_file(value):
        die("--file 须为案件内相对路径，不得使用绝对路径或上级目录")
    case_dir = case_path.parent.parent.resolve()
    try:
        (case_dir / value.replace(chr(92), "/")).resolve().relative_to(case_dir)
    except (ValueError, OSError, RuntimeError):
        die("--file 指向案件目录外或无法安全解析")


def _load_mailing_case(path, case_id):
    data = load_case(path)
    errs, _ = validate_data(data, case_id)
    if errs:
        die("邮寄写入前校验失败：" + "; ".join(errs))
    return data


def cmd_add_mailing(root, case_id, args):
    path = case_yaml_path(root, case_id)
    with case_lock(path):
        data = _load_mailing_case(path, case_id)
        _check_mailing_file(args.file, path)
        mailings = data.setdefault("邮寄跟踪", [])
        num = str(args.number).strip()
        if not num:
            die("单号不能为空")
        if any(str(m.get("单号")) == num for m in mailings):
            die(f"单号 {num} 已登记（set-mailing 可更新）")
        if args.carrier not in CARRIER:
            die(f"--carrier 枚举非法（{CARRIER}）")
        if args.sent is not None and not _mailing_date(args.sent):
            die("--sent 须 YYYY-MM-DD")
        mailings.append({"单号": num, "承运商": args.carrier, "内容": args.content,
                         "寄出日期": args.sent, "寄件人": args.sender, "收件方": args.to,
                         "状态": "pending", "最新轨迹": None, "签收日期": None,
                         "凭证文件": [args.file] if args.file else [], "source": args.actor})
        commit_write(path, data, args.actor, "登记邮寄",
                     f"{args.carrier} {num} → {args.to or '?'}（{args.content or '?'}）")
    print(f"✅ 已登记邮寄 {args.carrier} {num}（source={args.actor}）")


def cmd_set_mailing(root, case_id, args):
    path = case_yaml_path(root, case_id)
    with case_lock(path):
        data = _load_mailing_case(path, case_id)
        _check_mailing_file(args.file, path)
        num = str(args.number).strip()
        m = next((x for x in data.get("邮寄跟踪") or [] if str(x.get("单号")) == num), None)
        if not m:
            die(f"未找到邮寄单号 {num}（add-mailing 先登记）")
        if m.get("source") == "user" and args.actor != "user":
            die(f"邮寄 {num} 由律师手工登记（source=user），AI 不得改写；请律师经看板操作，或 --actor user 显式代行")
        if args.signed and args.status not in (None, "signed"):
            die("--signed 与非 signed 状态冲突")
        old = m.get("状态")
        if args.status and args.status not in MAILING_STATE:
            die(f"--status 枚举非法（{MAILING_STATE}）")
        if args.status:
            m["状态"] = args.status
        if args.latest:
            m["最新轨迹"] = args.latest
        if args.signed is not None:
            if not _mailing_date(args.signed):
                die("--signed 须 YYYY-MM-DD")
            m["签收日期"] = args.signed
            m["状态"] = "signed"
        if args.file:
            files = m.setdefault("凭证文件", [])
            if args.file not in files:
                files.append(args.file)
        commit_write(path, data, args.actor, "更新邮寄",
                     f"{num}: {old} → {m.get('状态')}"
                     + (f"，签收 {m.get('签收日期')}" if args.signed else ""))
    print(f"✅ 邮寄 {num}: {old} → {m.get('状态')}")


def cmd_set_stage(root, case_id, args):
    path = case_yaml_path(root, case_id)
    with case_lock(path):
        data = load_case(path)
        info = data.setdefault("案件基本信息", {})
        if args.stage not in STAGE:
            die(f"程序阶段枚举非法（{STAGE}）")
        if args.unlock:
            if args.actor != "user":
                die("解锁程序阶段属律师操作（--actor user）")
            info["程序阶段锁定"] = False
            commit_write(path, data, args.actor, "解锁程序阶段", f"原阶段 {info.get('程序阶段')}")
            print("✅ 已解锁程序阶段")
            return
        if info.get("程序阶段锁定") and args.actor != "user":
            die("程序阶段已锁定，AI 不得改写（律师可用 --actor user --unlock 解锁）")
        old = info.get("程序阶段")
        info["程序阶段"] = args.stage
        if args.lock:
            if args.actor != "user":
                die("加锁属律师操作（--actor user --lock）")
            info["程序阶段锁定"] = True
        commit_write(path, data, args.actor, "更新程序阶段" + ("（锁定）" if args.lock else ""),
                     f"{old} → {args.stage}")
    print(f"✅ 程序阶段: {old} → {args.stage}" + ("（已锁定）" if args.lock else ""))


def cmd_validate(root, case_id, *_a, **_k):
    path = case_yaml_path(root, case_id)
    data = load_case(path)
    errs, warns = validate_data(data, case_id)
    for e in errs:
        print(f"❌ {e}")
    for w in warns:
        print(f"⚠️ {w}")
    if errs:
        sys.exit(1)
    print(f"✅ 案件 {case_id} 校验通过（{'有' if warns else '无'}警告）")


# ---------------------------------------------------------------------------
# M4 存量迁移：5 种遗留来源 → case.yaml v4.0
# 安全设计：默认 dry-run；--apply 才写盘；原文件改名 .legacy.yaml/.legacy.md 永不删除；
# 生成的 v4.0 档案先过 validate_data，有 error 的案件跳过不写。
# ---------------------------------------------------------------------------
LEGACY_NOTE = "> ⚠️ **任务/期限/进度唯一真源为 `00 - 📅 日程管理/case.yaml`**（本节为迁移前存档，不再更新）"


def _norm3(raw):
    s = str(raw or "").strip()
    if any(k in s for k in ("已完成", "done", "passed", "已结案", "已收集", "结案")):
        return "done"
    if any(k in s for k in ("进行中", "in_progress", "正在")):
        return "in_progress"
    return "todo"


def _num(raw):
    if isinstance(raw, (int, float)):
        return float(raw)
    m = re.search(r"[\d,]+(?:\.\d+)?", str(raw or ""))
    return float(m.group().replace(",", "")) if m else None


def _date(raw):
    s = str(raw or "").strip()
    if DATE_RE.match(s):
        return s
    m = re.search(r"(\d{4})[年/-](\d{1,2})(?:[月/-](\d{1,2}))?", s)
    if m:
        y, mo, d = m.group(1), int(m.group(2)), m.group(3)
        return f"{y}-{mo:02d}" + (f"-{int(d):02d}" if d else "")
    m = re.search(r"^(\d{4})年?$", s)
    if m:
        return m.group(1) + "-01"  # 年份精度不足，记 YYYY-01 并出警告
    return None


def _stars(raw):
    return str(raw or "").count("⭐") or 2


def _party_v4(name, role, ptype="自然人", detail=None, warn=None):
    d = detail or {}
    return {"姓名": name, "角色": role, "类型": ptype if ptype in ("自然人", "法人", "非法人组织") else "自然人",
            "证件号码": d.get("证件号码") or d.get("id_number"), "联系方式": d.get("联系方式") or d.get("contact"),
            "住址": d.get("住址") or d.get("address"), "法定代表人": d.get("法定代表人") or d.get("representative"),
            "扩展信息": d.get("扩展信息", {}), "source": "user"}


def _base_v4(case_id, dir_name, warn):
    return {
        "meta": {"模板版本": "4.0", "业务领域": "诉讼", "案件短码": case_id, "目录标识": dir_name,
                 "律所案号": None, "法院案号": None, "创建日期": None},
        "案件基本信息": {"案件名称": None, "案由": None, "案件类型": "民事", "管辖法院": None,
                       "生命周期状态": "进行中", "程序阶段": "诉前准备", "程序阶段锁定": False,
                       "律所立案日期": None, "法院立案日期": None, "预计结案": None,
                       "标的额": None, "标的额备注": None, "关联案件": []},
        "当事人与代理": {"我方当事人": [], "对方当事人": [], "律师": [], "其他诉讼参与人": []},
        "法定期限": [], "任务": [], "案件时间线": [], "开庭与听证": [], "证据索引": [],
        "摘录笔记": [], "事实主张": [],
        "费用信息": {"支出": {k: {"金额": None, "状态": "待确定"} for k in ("律师费", "诉讼费", "鉴定费", "其他费用")},
                    "索赔与评估": []},
        "争议焦点与法律研究": {"争议焦点": [], "法律研究": []},
        "审级记录": [], "工时统计": {"总工时": 0},
        "上下文": {"叙事文档": "../案件信息.md", "工时记录": None, "关键报告": []},
        "扩展信息": {}, "同步": {"最后同步时间": None, "材料指纹": None, "状态过期": False},
        "更新历史": [],
    }


def build_v4_A(y00, y0653, case_id, dir_name, warn):
    """来源 A：v2.1.0 英文 key（00 目录期限 yaml + 根目录基础信息表 yaml 双文件合并）。"""
    v = _base_v4(case_id, dir_name, warn)
    rich = (y0653 or {}).get("case_info", {}).get("basic_info", {}) or {}
    base = y00.get("case_info", {}).get("basic_info", {}) or {}
    m = v["meta"]
    m["律所案号"] = rich.get("law_firm_case_number") or None
    m["法院案号"] = base.get("case_number") or rich.get("case_number") or None
    m["创建日期"] = _date(rich.get("law_firm_filing_date") or base.get("filing_date"))
    info = v["案件基本信息"]
    info.update({"案件名称": base.get("case_name") or rich.get("case_name"), "案由": base.get("cause"),
                 "案件类型": base.get("case_type") or "民事", "管辖法院": rich.get("jurisdiction_court"),
                 "生命周期状态": "已结案" if "结案" in str(base.get("case_status", "")) else "进行中",
                 "程序阶段": base.get("current_stage") or "诉前准备",
                 "律所立案日期": _date(rich.get("law_firm_filing_date") or base.get("filing_date"))})
    parties = {}
    for p in (y0653 or {}).get("case_info", {}).get("parties", {}).get("plaintiffs", []) or []:
        parties[p.get("name")] = {"证件号码": p.get("id_number"), "联系方式": p.get("contact"),
                                  "住址": p.get("address"), "法定代表人": p.get("representative")}
    rep = y00.get("case_info", {}).get("representation", {}) or {}
    for p in rep.get("represented_parties", []) or []:
        v["当事人与代理"]["我方当事人"].append(_party_v4(p.get("name"), p.get("role") or "原告",
                                                        detail=parties.get(p.get("name"), {})))
    for p in rep.get("opposing_parties", []) or []:
        v["当事人与代理"]["对方当事人"].append(_party_v4(p.get("name"), p.get("role") or "被告"))
    for l in (y00.get("case_info", {}).get("lawyers", []) or []):
        v["当事人与代理"]["律师"].append({"姓名": l.get("lawyer_name"), "角色": l.get("role") or "协办律师",
                                              "执业证号": None, "所属律所": None})
    cat_map = {"court": "开庭", "settlement": "调解", "file": "其他", "internal": "其他"}
    for k, d in (y00.get("legal_deadlines") or {}).items():
        tmap = {"appeal": "上诉", "execution": "执行"}.get(k, "其他")
        v["法定期限"].append({"类型": tmap, "名称": d.get("name") or k, "天数": d.get("days"),
                                "起算日期": _date(d.get("start_date")), "截止日期": _date(d.get("end_date")),
                                "状态": _norm3(d.get("status")), "法律依据": d.get("description"),
                                "抵消标记": None, "source": "user"})
    for t in y00.get("tasks", []) or []:
        v["任务"].append({"id": t.get("id") or f"task_{len(v['任务']) + 1:03d}", "名称": t.get("name"),
                          "状态": _norm3(t.get("status")), "优先级": t.get("priority") or "medium",
                          "截止日期": _date(t.get("deadline")), "负责人": None,
                          "描述": t.get("description") or "", "source": "user"})
    for e in y00.get("important_dates", []) or []:
        v["案件时间线"].append({"日期": _date(e.get("date")),
                                "事件类型": cat_map.get(e.get("category"), "其他"),
                                "事项": e.get("event"), "重要程度": 2, "来源文件": None,
                                "状态": "done", "source": "user"})
    fees = y00.get("fees", {}) or {}
    for src, dst in (("attorney_fee", "律师费"), ("court_fee", "诉讼费"), ("appraisal_fee", "鉴定费")):
        f = fees.get(src)
        if isinstance(f, dict) and f.get("amount") is not None:
            v["费用信息"]["支出"][dst] = {"金额": _num(f.get("amount")), "状态": "已确定"}
    v["上下文"]["工时记录"] = "工时记录.md"
    for h in (y00.get("update_history", []) or []):
        v["更新历史"].append({"日期": _date(h.get("date")), "操作者": h.get("operator") or "legacy",
                              "动作": h.get("action") or "更新", "细节": h.get("description") or ""})
    return v


def _stage_norm(raw):
    s = str(raw or "")
    for st in ("审查起诉", "诉前准备", "一审", "二审", "再审", "执行", "仲裁", "侦查"):
        if st in s:
            return st
    return "诉前准备"


def build_v4_B(y, case_id, dir_name, warn):
    """来源 B：v3.0 中文 key（现行旧模板，章节处置见 schema §3）。"""
    v = _base_v4(case_id, dir_name, warn)
    b = y.get("案件基本信息", {}) or {}
    v["meta"].update({"律所案号": b.get("律所案号") or None, "法院案号": b.get("法院案号") or None,
                      "创建日期": _date(b.get("律所立案日期"))})
    v["案件基本信息"].update({
        "案件名称": b.get("案件名称"), "案由": b.get("案由"), "案件类型": b.get("案件类型") or "民事",
        "管辖法院": b.get("管辖法院"), "程序阶段": _stage_norm(b.get("当前阶段")),
        "律所立案日期": _date(b.get("律所立案日期")), "法院立案日期": _date(b.get("法院立案日期")),
        "预计结案": _date(b.get("预计结案"))})
    pa = b.get("当事人信息", {}) or {}
    for p in pa.get("我方代理当事人", []) or []:
        v["当事人与代理"]["我方当事人"].append(_party_v4(
            p.get("姓名"), p.get("角色") or "原告", p.get("类型") or "自然人",
            {"证件号码": p.get("证件号码"), "联系方式": p.get("联系电话"), "住址": p.get("地址"),
             "法定代表人": p.get("法定代表人")}))
    for p in pa.get("对方当事人", []) or []:
        v["当事人与代理"]["对方当事人"].append(_party_v4(
            p.get("姓名"), p.get("角色") or "被告", p.get("类型") or "法人",
            {"证件号码": p.get("证件号码"), "联系方式": p.get("联系电话"), "住址": p.get("地址"),
             "法定代表人": p.get("法定代表人")}))
    if b.get("承办律师"):
        v["当事人与代理"]["律师"].append({"姓名": b.get("承办律师"), "角色": "主办律师", "执业证号": None, "所属律所": None})
    if b.get("协办律师"):
        v["当事人与代理"]["律师"].append({"姓名": b.get("协办律师"), "角色": "协办律师", "执业证号": None, "所属律所": None})
    fe = b.get("费用信息", {}) or {}
    ok = "已确定" if "已确定" in str(fe.get("费用状态", "")) else "待确定"
    for src, dst in (("律师费", "律师费"), ("诉讼费", "诉讼费"), ("鉴定费", "鉴定费"), ("其他费用", "其他费用")):
        if fe.get(src) is not None:
            v["费用信息"]["支出"][dst] = {"金额": _num(fe.get(src)), "状态": ok}
    for n in (y.get("案件时间线", {}) or {}).get("关键节点", []) or []:
        nd = _date(n.get("日期"))
        if not nd:
            warn.append(f"时间线行日期不可解析，留叙事文档：{n.get('日期')} {n.get('具体事项')}")
            continue
        v["案件时间线"].append({"日期": nd, "事件类型": n.get("事件类型") or "其他",
                                "事项": n.get("具体事项"), "重要程度": _stars(n.get("重要程度")),
                                "来源文件": n.get("来源文件"), "状态": _norm3(n.get("执行状态")),
                                "source": "user"})
    for i, ml in enumerate((y.get("项目管理", {}) or {}).get("里程碑", []) or [], start=1):
        v["任务"].append({"id": f"task_{i:03d}", "名称": ml.get("名称"), "状态": _norm3(ml.get("状态")),
                          "优先级": "medium", "截止日期": _date(ml.get("计划日期")), "负责人": None,
                          "描述": f"里程碑（实际 {ml.get('实际日期') or '—'}）", "source": "user"})
    tmap = {"应诉期限": "应诉", "举证期限": "举证", "上诉期限": "上诉", "执行申请期限": "执行", "诉讼时效": "诉讼时效"}
    for k, d in (y.get("法定期限管理", {}) or {}).items():
        if not isinstance(d, dict):
            continue
        end = _date(d.get("截止日期"))
        if not end:
            warn.append(f"期限[{k}] 截止日期缺失或不可解析（{d.get('截止日期')}），未入库")
            continue
        v["法定期限"].append({"类型": tmap.get(k, "其他"), "名称": k, "天数": d.get("期限天数"),
                                "起算日期": _date(d.get("开始日期")), "截止日期": end,
                                "状态": _norm3(d.get("状态")), "法律依据": None, "抵消标记": None,
                                "source": "user"})
    rs = y.get("争议焦点与法律研究", {}) or {}
    for f in rs.get("争议焦点列表", []) or []:
        v["争议焦点与法律研究"]["争议焦点"].append(
            {"名称": f.get("争议焦点名称"), "状态": _norm3({"已分析": "done", "待深入": "in_progress", "待识别": "todo"}.get(f.get("当前状态"), ""))})
    for r in rs.get("法律研究摘要", []) or []:
        v["争议焦点与法律研究"]["法律研究"].append(
            {"主题": r.get("研究主题"), "状态": _norm3({"已完成": "done", "进行中": "in_progress", "待开始": "todo"}.get(r.get("状态"), ""))})
    total = ((y.get("工时统计", {}) or {}).get("总计", {}) or {}).get("已记录工时")
    v["工时统计"]["总工时"] = _num(total) or 0
    v["上下文"]["工时记录"] = "工时记录.md"
    for h in y.get("更新历史", []) or []:
        v["更新历史"].append({"日期": _date(h.get("日期")), "操作者": h.get("更新人") or "legacy",
                              "动作": h.get("更新内容") or "更新", "细节": h.get("更新原因") or ""})
    warn.append("法条检索/判例研究明细未入库（留 .legacy 与叙事文档）")
    return v


def build_v4_C(y, case_id, dir_name, warn):
    """来源 C：自创中文 key（字段最富：证据/索赔/策略）。"""
    v = _base_v4(case_id, dir_name, warn)
    b = y.get("案件基本信息", {}) or {}
    court_no = (y.get("当事人信息", {}) or {}).get("法院信息", {}) or {}
    m = v["meta"]
    raw_no = b.get("案件编号") or court_no.get("案号")
    m["法院案号"] = raw_no if raw_no and "[" not in str(raw_no) else None
    m["创建日期"] = _date(b.get("创建日期"))
    info = v["案件基本信息"]
    info.update({"案件名称": b.get("案件标识") or dir_name, "案由": b.get("案由"),
                 "案件类型": b.get("案件性质") or "民事", "管辖法院": court_no.get("法院名称"),
                 "生命周期状态": "进行中", "程序阶段": b.get("案件阶段") or "诉前准备",
                 "法院立案日期": _date(b.get("立案日期")) if b.get("立案日期") and "[" not in str(b.get("立案日期")) else None})
    pa = y.get("当事人信息", {}) or {}
    wt = pa.get("委托人", {}) or {}
    v["当事人与代理"]["我方当事人"].append(_party_v4(
        wt.get("姓名"), "委托人", "自然人",
        {"证件号码": wt.get("身份证号"), "联系方式": wt.get("联系电话"), "住址": wt.get("地址"),
         "扩展信息": {k: wt[k] for k in ("与患者关系",) if wt.get(k)}}))
    pt = pa.get("患者信息", {}) or {}
    if pt.get("姓名"):
        v["当事人与代理"]["我方当事人"].append(_party_v4(
            pt.get("姓名"), "原告（患者）", "自然人",
            {"证件号码": pt.get("身份证号"), "住址": pt.get("住址"),
             "扩展信息": {k: pt[k] for k in ("当前状态", "与委托人关系") if pt.get(k)}}))
    op = pa.get("对方当事人", {}) or {}
    if op.get("名称"):
        v["当事人与代理"]["对方当事人"].append(_party_v4(
            op.get("名称"), "被告", op.get("类型") or "法人",
            {"联系方式": op.get("联系方式"), "住址": op.get("地址"), "法定代表人": op.get("法定代表人")}))
    lw = pa.get("律师信息", {}) or {}
    if lw.get("律师姓名") and "[" not in str(lw.get("律师姓名")):
        v["当事人与代理"]["律师"].append({"姓名": lw.get("律师姓名"), "角色": "主办律师",
                                              "执业证号": lw.get("执业证号") if "[" not in str(lw.get("执业证号")) else None,
                                              "所属律所": lw.get("所属律所") if "[" not in str(lw.get("所属律所")) else None})
    for fam in pa.get("家属信息", []) or []:
        v["当事人与代理"]["其他诉讼参与人"].append({"姓名": fam.get("姓名"), "角色": "家属",
                                                        "备注": fam.get("关系"), "source": "user"})
    wp = y.get("工作进度", {}) or {}
    seq = [("已完成工作", "done"), ("正在进行", "in_progress"), ("待开始工作", "todo")]
    for key, st in seq:
        for it in wp.get(key, []) or []:
            v["任务"].append({"id": f"task_{len(v['任务']) + 1:03d}", "名称": it.get("任务名称") or it.get("名称"),
                              "状态": st, "优先级": {"高": "high", "中": "medium", "低": "low"}.get(it.get("优先级"), "medium"),
                              "截止日期": _date(it.get("截止日期")),
                              "负责人": it.get("负责人"), "描述": it.get("产出") or it.get("预计时间") or "",
                              "source": "user"})
    dl = y.get("诉讼时效与期限", {}) or {}
    end = _date(dl.get("诉讼时效截止"))
    if end:
        v["法定期限"].append({"类型": "诉讼时效", "名称": "诉讼时效", "天数": None,
                                "起算日期": _date(dl.get("诉讼时效起算")), "截止日期": end, "状态": "todo",
                                "法律依据": None, "抵消标记": None, "source": "user"})
    for st_name, items in (y.get("时间线与里程碑", {}) or {}).items():
        for e in items or []:
            if isinstance(e, dict) and e.get("日期"):
                v["案件时间线"].append({"日期": _date(e.get("日期")), "事件类型": "其他", "事项": e.get("事件"),
                                        "重要程度": 2, "来源文件": None, "状态": _norm3(e.get("状态")),
                                        "source": "user"})
    ev = y.get("证据清单", {}) or {}
    for key, st in (("已收集证据", "done"), ("待收集证据", "todo")):
        for e in ev.get(key, []) or []:
            v["证据索引"].append({"名称": e.get("证据名称"), "类型": e.get("证据类型") or "书证",
                                  "来源": e.get("来源"), "证明目的": e.get("证明目的"), "状态": st,
                                  "目录位置": "05 - 📎 证据材料/", "取证方式": None, "source": "user"})
    fo = y.get("争议焦点", {}) or {}
    for key, st in (("已识别争议", "in_progress"), ("待分析争议", "todo")):
        for f in fo.get(key, []) or []:
            v["争议焦点与法律研究"]["争议焦点"].append({"名称": f.get("争议点"), "状态": st})
    for q in (y.get("法律研究", {}) or {}).get("待研究问题", []) or []:
        v["争议焦点与法律研究"]["法律研究"].append({"主题": q.get("问题"), "状态": _norm3(q.get("状态")) or "todo"})
    fe = y.get("费用评估", {}) or {}
    for it in fe.get("医疗费用", []) or []:
        v["费用信息"]["索赔与评估"].append({"项目": f"医疗费用-{it.get('项目', '')}", "金额": _num(it.get("金额")),
                                              "计算方式": None, "备注": it.get("状态")})
    for it in fe.get("预计赔偿", []) or []:
        v["费用信息"]["索赔与评估"].append({"项目": it.get("项目"), "金额": _num(it.get("金额")),
                                              "计算方式": it.get("计算方式"), "备注": it.get("包括") or it.get("备注")})
    for it in fe.get("律师费方案", []) or []:
        v["费用信息"]["支出"]["律师费"] = {"金额": _num(next(iter(it.values()))), "状态": "待确定",
                                              "计费方式": "风险" if "风险" in str(it) else None}
    v["工时统计"]["总工时"] = _num(y.get("工时统计", {}).get("总工时")) or 0
    warn.append("案件关键事实/策略方案/风险评估未入库（保留在叙事文档与 .legacy）")
    return v


def build_v4_D(md_text, case_id, dir_name, warn):
    """来源 D：Markdown 案件信息.md（表格字段 + checkbox 任务 + 时间线表）。"""
    v = _base_v4(case_id, dir_name, warn)
    lines = md_text.splitlines()

    def field(*keys):
        for ln in lines:
            for k in keys:
                m = re.match(r"\|\s*\**" + re.escape(k) + r"\**\s*\|\s*([^|]+?)\s*\|", ln)
                if m:
                    return m.group(1).strip()
        return None

    v["meta"]["法院案号"] = (lambda s: s if s and "____" not in s and "待" not in s else None)(field("案号", "案件编号"))
    info = v["案件基本信息"]
    info["案件名称"] = (lines[0].lstrip("# ").strip() if lines else dir_name) or dir_name
    info["案由"] = field("案由", "案件类型")
    info["管辖法院"] = field("管辖法院")
    amt = field("标的额")
    if amt:
        info["标的额"] = _num(amt)
        info["标的额备注"] = amt
    for ln in lines[:10]:
        m = re.search(r"\*\*案件状态[:：]\*\*\s*(.+)", ln)
        if m:
            s = m.group(1).strip()
            info["生命周期状态"] = "已结案" if "结案" in s else "进行中"
            break
    for i, ln in enumerate(lines, start=1):
        m = re.match(r"^\s*- \[([ xX])\]\s+(.+)$", ln)
        if not m or m.group(2).strip() in ("暂无", "无"):
            continue
        v["任务"].append({"id": f"task_{len(v['任务']) + 1:03d}", "名称": m.group(2).strip(),
                          "状态": "done" if m.group(1).lower() == "x" else "todo", "优先级": "medium",
                          "截止日期": None, "负责人": None, "描述": "", "source": "user"})
    if not v["任务"]:
        warn.append("未识别到 checkbox 任务（任务清单可能为表格格式），任务需人工核对补充")
    in_tl = False
    for ln in lines:
        if re.match(r"^##.*时间线", ln):
            in_tl = True
            continue
        if in_tl:
            if re.match(r"^##\s", ln) and "时间线" not in ln:
                break
            m = re.match(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]*?)\s*\|", ln)
            if m and "时间" not in m.group(1) and "日期" not in m.group(1) and "---" not in ln:
                d = _date(m.group(1))
                if not d:
                    warn.append(f"时间线行日期不可解析，留叙事文档：{m.group(1)} {m.group(2)}")
                    continue
                if re.match(r"^\d{4}$", m.group(1).strip()) or "年" in m.group(1) and "-" not in m.group(1):
                    warn.append(f"时间线精度不足已记 {d}：{m.group(1)} {m.group(2)}")
                v["案件时间线"].append({"日期": d, "事件类型": "其他", "事项": m.group(2),
                                        "重要程度": 2, "来源文件": None, "状态": _norm3(m.group(3)),
                                        "source": "user"})
    return v


def build_v4_none(case_id, dir_name, warn):
    """来源 none：仅目录——最小骨架，basic_info 标待补充（enrich 可补）。"""
    v = _base_v4(case_id, dir_name, warn)
    warn.append("无任何结构化来源：仅生成骨架，basic_info 待律师/AI 补充（--enrich）")
    return v


def _deep_merge(dst, src):
    for k, val in src.items():
        if isinstance(val, dict) and isinstance(dst.get(k), dict):
            _deep_merge(dst[k], val)
        else:
            dst[k] = val


def _legacy_kind(case_dir):
    """探测遗留来源与文件。返回 (kind, files{})。"""
    d00 = case_dir / "00 - 📅 日程管理"
    files = {"yaml00": None, "yaml_root": None, "md": None}
    if d00.is_dir():
        fixed = d00 / "case.yaml"
        if fixed.exists():
            return "V4", files
        for p in sorted(d00.glob("*.yaml")):
            files["yaml00"] = p
            break
    for p in sorted(case_dir.glob("*.yaml")):
        files["yaml_root"] = p
        break
    for p in sorted(case_dir.glob("*案件信息*.md")):
        files["md"] = p
        break
    if files["yaml00"]:
        try:
            data = yaml.safe_load(files["yaml00"].read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            data = {}
        if "case_info" in data or "tasks" in data or "legal_deadlines" in data:
            return "A", files
        if "项目管理" in data or "法定期限管理" in data:
            return "B", files
        if "工作进度" in data or "诉讼时效与期限" in data:
            return "C", files
    if files["md"]:
        return "D", files
    return "none", files


# ---------------------------------------------------------------------------
# 视图渲染：case.yaml → 案件视图.md / .html（派生只读物，勿手改）
# 规则：commit_write 后自动刷新"已存在"的视图文件（不主动创建）；显式创建用 render 命令
# ---------------------------------------------------------------------------
import html as _html


def _fmt_amt(v):
    return "—" if v is None else f"{v:,.2f} 元"


def _deadline_level(d):
    if d.get("抵消标记"):
        return "off"
    if d.get("状态") == "done":
        return "done"
    dl = days_left(d.get("截止日期"))
    if dl is None:
        return "none"
    if dl < 0 or dl <= 7:
        return "red"
    if dl <= 30:
        return "orange"
    return "green"


_DL_MARK = {"red": "🔴", "orange": "🟠", "green": "🟢", "done": "✅", "off": "⚪", "none": "⚪"}


def _party_line(p):
    bits = [str(p.get("姓名")), str(p.get("角色") or "")]
    if p.get("类型"):
        bits.append(f"（{p['类型']}）")
    ext = p.get("扩展信息") or {}
    if ext:
        bits.append("｜" + "；".join(f"{k}:{v}" for k, v in ext.items() if v))
    return " ".join(b for b in bits if b)


def _excerpt_source_label(source):
    if not source:
        return "来源待补"
    path = " ".join(str(source.get("path") or "").split())
    return f"{path} · 第 {source.get('page')} 页" if source.get("page") else (path or "来源待补")


def _excerpt_quote_brief(quote):
    brief = " ".join(str(quote or "").split()).replace("|", "\\|")
    return brief if len(brief) <= 80 else brief[:79] + "…"


def render_md(data, case_id):
    meta = data.get("meta") or {}
    info = data.get("案件基本信息") or {}
    pa = data.get("当事人与代理") or {}
    tasks = data.get("任务") or []
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    L = []
    L.append(f"# {info.get('案件名称') or meta.get('目录标识') or case_id}")
    L.append("")
    lock = " 🔒" if info.get("程序阶段锁定") else ""
    L.append(f"> **{info.get('生命周期状态')}** · {info.get('程序阶段')}{lock} · {meta.get('业务领域')}／{info.get('案件类型') or '—'}　"
             f"案号：{meta.get('法院案号') or '—'}　管辖：{info.get('管辖法院') or '—'}　标的额：{_fmt_amt(info.get('标的额'))}")
    L.append("")
    if info.get("标的额备注"):
        L.append(f"> 标的额口径：{info['标的额备注']}")
        L.append("")
    L.append(f"**生成时间**：{now}　**唯一真源**：`case.yaml`（本文件为自动生成的派生视图，请勿手改）")
    L.append("")

    if pa.get("我方当事人") or pa.get("对方当事人") or pa.get("律师") or pa.get("其他诉讼参与人"):
        L.append("## 当事人与代理")
        L.append("")
        for label, key in (("我方", "我方当事人"), ("对方", "对方当事人")):
            for p in pa.get(key) or []:
                L.append(f"- **{label}** {_party_line(p)}")
        for lw in pa.get("律师") or []:
            L.append(f"- **律师** {lw.get('姓名')}（{lw.get('角色')}）")
        for p in pa.get("其他诉讼参与人") or []:
            L.append(f"- **{p.get('角色')}** {p.get('姓名')}" + (f"——{p['备注']}" if p.get("备注") else ""))
        L.append("")

    if tasks:
        cnt = {s: sum(1 for t in tasks if t.get("状态") == s) for s in TRI_STATE}
        L.append(f"## 任务（待办 {cnt['todo']} / 进行 {cnt['in_progress']} / 完成 {cnt['done']}）")
        L.append("")
        box = {"todo": "[ ]", "in_progress": "[~]", "done": "[x]"}
        pri = {"high": "高", "medium": "中", "low": "低"}
        for t in tasks:
            seg = [box.get(t.get("状态"), "[ ]"), f"**{t.get('名称')}**"]
            meta_bits = [f"优先级{pri.get(t.get('优先级'), '中')}"]
            if t.get("截止日期"):
                meta_bits.append(f"截止 {t['截止日期']}")
            if t.get("负责人"):
                meta_bits.append(str(t["负责人"]))
            seg.append("（" + "·".join(meta_bits) + "）")
            if t.get("描述"):
                seg.append(f"——{t['描述']}")
            L.append("- " + " ".join(seg))
        L.append("")

    dls = data.get("法定期限") or []
    if dls:
        L.append("## 法定期限")
        L.append("")
        L.append("| 状态 | 名称 | 截止 | 剩余 | 依据 |")
        L.append("| --- | --- | --- | --- | --- |")
        for d in dls:
            lvl = _deadline_level(d)
            dl = days_left(d.get("截止日期"))
            left = "已抵消" if lvl == "off" else ("已完成" if lvl == "done" else
                                                  (f"{dl} 天" if dl is not None else "—"))
            L.append(f"| {_DL_MARK[lvl]} {d.get('类型')} | {d.get('名称')} | {d.get('截止日期')} | {left} | {d.get('法律依据') or '—'} |")
        L.append("")

    hearings = data.get("开庭与听证") or []
    if hearings:
        L.append("## 开庭与听证")
        L.append("")
        L.append("| 日期 | 时间 | 类型 | 事项 | 地点/法庭 | 状态 |")
        L.append("| --- | --- | --- | --- | --- | --- |")
        for h in hearings:
            loc = " / ".join(str(x) for x in (h.get("地点"), h.get("法庭")) if x) or "—"
            L.append(f"| {h.get('日期')} | {h.get('时间') or '—'} | {h.get('类型')} | {h.get('事项')} | {loc} | {HEARING_STATUS_LABELS.get(h.get('状态'), '状态待核对')} |")
        L.append("")

    tl = data.get("案件时间线") or []
    if tl:
        L.append("## 案件时间线")
        L.append("")
        L.append("| 日期 | 事件 | 事项 | 状态 |")
        L.append("| --- | --- | --- | --- |")
        for e in sorted(tl, key=lambda x: str(x.get("日期")), reverse=True):
            L.append(f"| {e.get('日期')} | {e.get('事件类型')} | {e.get('事项')} | {'✅' if e.get('状态') == 'done' else '⏳'} |")
        L.append("")

    ev = data.get("证据索引") or []
    if ev:
        L.append("## 证据索引")
        L.append("")
        L.append("| 名称 | 类型 | 证明目的 | 状态 | 取证 |")
        L.append("| --- | --- | --- | --- | --- |")
        for e in ev:
            L.append(f"| {e.get('名称')} | {e.get('类型')} | {e.get('证明目的') or '—'} | {'已收集' if e.get('状态') == 'done' else '待收集'} | {e.get('取证方式') or '—'} |")
        L.append("")

    excerpts = data.get(EXCERPT_SECTION) or []
    if excerpts:
        L.append("## 摘录笔记")
        L.append("")
        L.append("| 编号 | 引句 | 来源 | 笔记 |")
        L.append("| --- | --- | --- | --- |")
        for x in excerpts:
            origin = _excerpt_source_label(x.get("来源")).replace("|", "\\|")
            L.append(f"| {x.get('id')} | {_excerpt_quote_brief(x.get('引句'))} | {origin} | {len(x.get('笔记') or [])} 条 |")
        L.append("")

    facts = data.get(FACT_SECTION) or []
    if facts:
        L.append("## 事实主张")
        L.append("")
        L.append("| 编号 | 主张 | 关联摘录 |")
        L.append("| --- | --- | --- |")
        for x in facts:
            L.append(f"| {x.get('id')} | {_excerpt_quote_brief(x.get('主张'))} | {'、'.join(x.get('关联摘录') or [])} |")
        L.append("")

    fees = data.get("费用信息") or {}
    pay = fees.get("支出") or {}
    claims = fees.get("索赔与评估") or []
    if any((pay.get(k) or {}).get("金额") is not None for k in pay) or claims:
        L.append("## 费用")
        L.append("")
        L.append("| 类别 | 金额 | 状态 |")
        L.append("| --- | --- | --- |")
        for k, v in pay.items():
            if isinstance(v, dict) and (v.get("金额") is not None or v.get("状态") == "已确定"):
                extra = f"（{v['计费方式']}）" if v.get("计费方式") else ""
                L.append(f"| {k}{extra} | {_fmt_amt(v.get('金额'))} | {v.get('状态', '待确定')} |")
        for c in claims:
            L.append(f"| 索赔：{c.get('项目')} | {_fmt_amt(c.get('金额'))} | {c.get('计算方式') or '—'} |")
        L.append("")

    for title, key, cols in (("关联案件", "关联案件", ("关系", "案号或目录", "说明")),
                             ("审级记录", "审级记录", ("审级", "法院案号", "承办法官", "结案"))):
        rows = info.get(key) if key == "关联案件" else data.get(key)
        rows = rows or []
        if rows:
            L.append(f"## {title}")
            L.append("")
            L.append("| " + " | ".join(cols) + " |")
            L.append("|" + "---|" * len(cols))
            for r in rows:
                if key == "审级记录":
                    end = f"{r.get('结案日期') or '—'}（{r.get('结案方式') or '—'}）" if r.get("结案日期") else "—"
                    L.append(f"| {r.get('审级')} | {r.get('法院案号') or '—'} | {r.get('承办法官') or '—'} | {end} |")
                else:
                    L.append(f"| {r.get('关系')} | {r.get('案号或目录')} | {r.get('说明') or '—'} |")
            L.append("")

    fr = data.get("争议焦点与法律研究") or {}
    if fr.get("争议焦点") or fr.get("法律研究"):
        L.append("## 争议焦点与法律研究")
        L.append("")
        st = {"todo": "待识别", "in_progress": "分析中", "done": "已分析"}
        for f in fr.get("争议焦点") or []:
            L.append(f"- 争议焦点：**{f.get('名称')}**（{st.get(f.get('状态'), '')}）")
        for r in fr.get("法律研究") or []:
            L.append(f"- 法律研究：**{r.get('主题')}**（{st.get(r.get('状态'), '')}）")
        L.append("")

    wh = data.get("工时统计") or {}
    wl = wh.get("工作记录") or []
    if wl:
        month = TODAY.strftime("%Y-%m")
        msum = round(sum(float(r.get("时长") or 0) for r in wl if str(r.get("日期", "")).startswith(month)), 2)
        L.append(f"## 工时（累计 {wh.get('总工时', 0)}h · 本月 {msum}h · {len(wl)} 条记录）")
        L.append("")
        L.append("| 日期 | 时长 | 工作内容 | 关联 |")
        L.append("| --- | --- | --- | --- |")
        for r in sorted(wl, key=lambda x: str(x.get("日期")), reverse=True):
            rel = []
            if r.get("律师"):
                rel.append(str(r["律师"]))
            if r.get("关联任务"):
                rel.append(f"任务{r['关联任务']}")
            if r.get("关联文件"):
                rel.append(f"📄{Path(str(r['关联文件'])).name}")
            h = f"{r['时长']}h" if r.get("时长") is not None else "⏳待补"
            L.append(f"| {r.get('日期')} | {h} | {r.get('内容')} | {'·'.join(rel) or '—'} |")
        L.append("")

    L.append("---")
    L.append(f"*case_store render · {now} · 任务/期限变更请经 /progress 命令或看板操作*")
    return "\n".join(L) + "\n"


def render_html(data, case_id):
    e = lambda s: _html.escape(str(s if s is not None else "—"))

    def table(headers, rows):
        if not rows:
            return ""
        h = "".join(f"<th>{x}</th>" for x in headers)
        b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
        return f"<table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>"

    meta = data.get("meta") or {}
    info = data.get("案件基本信息") or {}
    pa = data.get("当事人与代理") or {}
    tasks = data.get("任务") or []
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    name = info.get("案件名称") or case_id

    _CSS = """
body{font-family:-apple-system,'PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif;margin:0;background:#f4f1ea;color:#26211a}
.topbar{position:sticky;top:0;z-index:9;background:rgba(255,253,248,.96);backdrop-filter:blur(6px);border-bottom:1px solid #e3dcc9;box-shadow:0 1px 10px rgba(90,70,20,.06)}
.topbar-in{max-width:980px;margin:0 auto;padding:14px 24px 0}
.tb-row{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap}
.tb-name{font-size:1.28em;font-weight:700;letter-spacing:.5px}
.badge{padding:2px 13px;border-radius:999px;font-size:.82em;font-weight:600;color:#fff}
.b-run{background:#b08d3f}.b-done{background:#718096}.b-talk{background:#4a7c6f}
.stage{color:#8a6d2f;font-weight:600}.lock{color:#9b2c2c;font-size:.85em;font-weight:400}
.sub{color:#8b8272;font-size:.85em;margin:3px 0 10px}
nav{display:flex;gap:2px;overflow-x:auto}
nav button{border:0;background:none;padding:9px 16px 11px;font-size:.95em;color:#6b6353;cursor:pointer;border-bottom:2.5px solid transparent;white-space:nowrap;font-family:inherit}
nav button.on{color:#26211a;font-weight:700;border-color:#b08d3f}
nav button .n{font-size:.78em;background:#e8e2d2;border-radius:8px;padding:0 6px;margin-left:4px;color:#7a7160}
main{max-width:980px;margin:22px auto 60px;padding:0 24px}
section{display:none;animation:fade .25s}
section.on{display:block}
@keyframes fade{from{opacity:0;transform:translateY(4px)}to{opacity:1}}
.card{background:#fffdf8;border:1px solid #e8e1cf;border-radius:12px;padding:18px 20px;margin-bottom:16px;box-shadow:0 1px 4px rgba(90,70,20,.05)}
h3{margin:0 0 10px;font-size:1.02em;color:#6d5a26;border-left:3px solid #c9a86a;padding-left:9px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:8px 18px}
.kv b{display:block;font-size:.78em;color:#9a8f79;font-weight:500;margin-bottom:2px}
ul.people{list-style:none;margin:0;padding:0}
ul.people li{padding:5px 0;border-bottom:1px dashed #ece5d4}
ul.people li:last-child{border:0}
.tag{display:inline-block;font-size:.75em;background:#f0ead9;border-radius:6px;padding:1px 8px;color:#7a6a3d;margin-right:8px}
.pbar{height:7px;background:#ece5d4;border-radius:5px;overflow:hidden;margin:6px 0 14px}
.pbar i{display:block;height:100%;background:linear-gradient(90deg,#c9a86a,#a3843e)}
.kanban{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
@media(max-width:760px){.kanban{grid-template-columns:1fr}}
.kcol{background:#f6f2e7;border-radius:10px;padding:10px}
.kcol h4{margin:2px 4px 10px;font-size:.86em;color:#7a7160;display:flex;justify-content:space-between}
.t-card{background:#fffdf8;border:1px solid #e8e1cf;border-radius:9px;padding:10px 12px;margin-bottom:9px}
.t-card .tt{font-weight:600;line-height:1.4}
.t-card .tm{font-size:.78em;color:#8b8272;margin-top:4px}
.t-card .td{font-size:.8em;color:#6b6353;margin-top:5px;line-height:1.5}
.t-card.done .tt{color:#8b8272;text-decoration:line-through;text-decoration-color:#c3b89f}
.dl-wrap{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:12px}
.dl-card{display:flex;gap:14px;background:#fffdf8;border:1px solid #e8e1cf;border-left-width:5px;border-radius:10px;padding:13px 15px}
.dl-card.red{border-left-color:#c53030}.dl-card.orange{border-left-color:#dd6b20}.dl-card.green{border-left-color:#2f855a}
.dl-card.off,.dl-card.done{border-left-color:#a0aec0;opacity:.72}
.dl-num{min-width:64px;text-align:center;align-self:center}
.dl-num b{font-size:1.5em;display:block;line-height:1.1}
.dl-num span{font-size:.72em;color:#8b8272}
.dl-body .dn{font-weight:700}.dl-body .dm{font-size:.8em;color:#8b8272;margin:3px 0}
.dl-body .db{font-size:.78em;color:#6b6353}
table{border-collapse:collapse;width:100%;font-size:.88em;margin-top:6px}
th,td{border-bottom:1px solid #ece5d4;padding:7px 9px;text-align:left}
th{color:#7a7160;font-weight:600;font-size:.85em}
tr:hover td{background:#faf6ea}
.tl{position:relative;margin:4px 0 0 6px;padding-left:26px}
.tl:before{content:'';position:absolute;left:7px;top:6px;bottom:6px;width:2px;background:#e3dcc9}
.tl-i{position:relative;padding:0 0 18px}
.tl-i:before{content:'';position:absolute;left:-25px;top:5px;width:11px;height:11px;border-radius:50%;background:#b08d3f;box-shadow:0 0 0 3px #f4f1ea}
.tl-i.todo:before{background:#fff;border:2.5px solid #c9a86a;width:8px;height:8px}
.tl-d{font-weight:700;font-size:.9em}.tl-e{font-size:.75em;color:#a3843e;margin-right:8px}
.tl-t{font-size:.88em;color:#4a443a;margin-top:2px}
.foot{color:#a49b87;font-size:.78em;text-align:center;margin:30px 0 10px}
@media print{nav{display:none}section{display:block!important;page-break-inside:avoid}.topbar{position:static}}
"""

    life = info.get("生命周期状态") or "进行中"
    bcls = "b-done" if life == "已结案" else ("b-talk" if life == "委托洽谈" else "b-run")
    lock = ' <span class="lock">🔒 已锁定</span>' if info.get("程序阶段锁定") else ""
    amt = "—" if info.get("标的额") is None else f"{info['标的额']:,.2f} 元"

    # ---------- 页签1 概览 ----------
    ov = ['<div class="card"><h3>基本信息</h3><div class="grid">']
    for k, v in (("案号", meta.get("法院案号")), ("管辖法院", info.get("管辖法院")), ("标的额", amt),
                 ("律所案号", meta.get("律所案号")), ("律所立案", info.get("律所立案日期")),
                 ("法院立案", info.get("法院立案日期")), ("预计结案", info.get("预计结案")),
                 ("建档", meta.get("创建日期"))):
        ov.append(f'<div class="kv"><b>{k}</b>{e(v)}</div>')
    ov.append("</div></div>")
    people = []
    for label, key in (("我方", "我方当事人"), ("对方", "对方当事人")):
        people += [(label, _party_line(p)) for p in (pa.get(key) or [])]
    people += [("律师", f"{lw.get('姓名')}（{lw.get('角色')}）") for lw in (pa.get("律师") or [])]
    people += [(str(p.get("角色")), str(p.get("姓名")) + (f"——{p['备注']}" if p.get("备注") else ""))
               for p in (pa.get("其他诉讼参与人") or [])]
    if people:
        ov.append('<div class="card"><h3>当事人与代理</h3><ul class="people">' +
                  "".join(f'<li><span class="tag">{e(a)}</span>{e(b)}</li>' for a, b in people) + "</ul></div>")
    inst = data.get("审级记录") or []
    if inst:
        rows = "".join(f"<tr><td>{e(r.get('审级'))}</td><td>{e(r.get('法院案号'))}</td><td>{e(r.get('承办法官'))}</td>"
                       f"<td>{e(r.get('立案日期'))}</td><td>{e(r.get('结案日期'))}（{e(r.get('结案方式'))}）</td></tr>"
                       for r in inst)
        ov.append('<div class="card"><h3>审级记录</h3><table><tr><th>审级</th><th>案号</th><th>承办法官</th><th>立案</th><th>结案</th></tr>'
                  + rows + "</table></div>")
    rel = info.get("关联案件") or []
    if rel:
        ov.append('<div class="card"><h3>关联案件</h3><ul class="people">' +
                  "".join(f'<li><span class="tag">{e(r.get("关系"))}</span>{e(r.get("案号或目录"))}'
                          f'{"——" + e(r.get("说明")) if r.get("说明") else ""}</li>' for r in rel) + "</ul></div>")
    fr = data.get("争议焦点与法律研究") or {}
    st = {"todo": "待识别", "in_progress": "分析中", "done": "已分析"}
    if fr.get("争议焦点") or fr.get("法律研究"):
        lis = "".join(f'<li><span class="tag">争议焦点</span>{e(f.get("名称"))}（{st.get(f.get("状态"), "")}）</li>'
                      for f in fr.get("争议焦点") or [])
        lis += "".join(f'<li><span class="tag">法律研究</span>{e(r.get("主题"))}（{st.get(r.get("状态"), "")}）</li>'
                       for r in fr.get("法律研究") or [])
        ov.append('<div class="card"><h3>争议焦点与法律研究</h3><ul class="people">' + lis + "</ul></div>")

    # ---------- 页签2 任务看板 ----------
    tk = []
    if tasks:
        cnt = {s: sum(1 for t in tasks if t.get("状态") == s) for s in TRI_STATE}
        pct = round(100 * cnt["done"] / max(len(tasks), 1))
        tk.append(f'<div class="card"><h3>进度</h3><div class="pbar"><i style="width:{pct}%"></i></div>'
                  f'<div style="font-size:.85em;color:#7a7160">完成 {cnt["done"]} / {len(tasks)}（{pct}%）</div></div>')
        pri = {"high": "高", "medium": "中", "low": "低"}
        cols = [("待办", "todo", "☐"), ("进行中", "in_progress", "◐"), ("已完成", "done", "☑")]
        tk.append('<div class="kanban">')
        for label, key, mark in cols:
            tk.append(f'<div class="kcol"><h4>{label}<span>{cnt[key]}</span></h4>')
            for t in tasks:
                if t.get("状态") != key:
                    continue
                m = [f"优先级{pri.get(t.get('优先级'), '中')}"]
                if t.get("截止日期"):
                    m.append(f"截止 {t['截止日期']}")
                if t.get("负责人"):
                    m.append(str(t["负责人"]))
                desc = f'<div class="td">{e(t["描述"])}</div>' if t.get("描述") else ""
                tk.append(f'<div class="t-card {key}"><div class="tt">{mark} {e(t.get("名称"))}</div>'
                          f'<div class="tm">{" · ".join(e(x) for x in m)}</div>{desc}</div>')
            tk.append("</div>")
        tk.append("</div>")
    else:
        tk.append('<div class="card">暂无任务</div>')

    # ---------- 页签3 期限与开庭 ----------
    dl_html = []
    dls = data.get("法定期限") or []
    if dls:
        dl_html.append('<div class="card"><h3>法定期限</h3><div class="dl-wrap">')
        for d in dls:
            lvl = _deadline_level(d)
            dl = days_left(d.get("截止日期"))
            if lvl == "off":
                num, unit = "✓", "已抵消"
            elif lvl == "done":
                num, unit = "✓", "已完成"
            elif dl is None:
                num, unit = "—", ""
            else:
                num, unit = str(dl), "天" + ("（逾期）" if dl < 0 else "")
            basis = f'<div class="db">{e(d.get("法律依据"))}</div>' if d.get("法律依据") else ""
            dl_html.append(
                f'<div class="dl-card {lvl}"><div class="dl-num"><b>{e(num)}</b><span>{unit}</span></div>'
                f'<div class="dl-body"><div class="dn">{e(d.get("名称"))}</div>'
                f'<div class="dm">{e(d.get("类型"))} · 截止 {e(d.get("截止日期"))}'
                + (f' · 起算 {e(d.get("起算日期"))}' if d.get("起算日期") else "") + '</div>' + basis + "</div></div>")
        dl_html.append("</div></div>")
    hearings = data.get("开庭与听证") or []
    if hearings:
        rows = "".join(
            f"<tr><td><b>{e(h.get('日期'))}</b></td><td>{e(h.get('时间') or '—')}</td><td>{e(h.get('类型'))}</td><td>{e(h.get('事项'))}</td>"
            f"<td>{e(' / '.join(str(x) for x in (h.get('地点'), h.get('法庭')) if x) or '—')}</td>"
            f"<td>{e(HEARING_STATUS_LABELS.get(h.get('状态', h.get('status')), '状态待核对'))}</td></tr>"
            for h in sorted(hearings, key=lambda x: str(x.get("日期")), reverse=True))
        dl_html.append('<div class="card"><h3>开庭与听证</h3><table><tr><th>日期</th><th>时间</th><th>类型</th><th>事项</th>'
                       '<th>地点/法庭</th><th>状态</th></tr>' + rows + "</table></div>")
    if not dl_html:
        dl_html.append('<div class="card">暂无期限与开庭记录</div>')

    # ---------- 页签4 时间线 ----------
    tl = sorted(data.get("案件时间线") or [], key=lambda x: str(x.get("日期")), reverse=True)
    tl_html = ['<div class="card"><div class="tl">']
    for ev in tl:
        done = ev.get("状态") == "done"
        tl_html.append(f'<div class="tl-i {"done" if done else "todo"}">'
                       f'<div class="tl-d">{e(ev.get("日期"))}<span class="tl-e">{e(ev.get("事件类型"))}</span></div>'
                       f'<div class="tl-t">{e(ev.get("事项"))}</div></div>')
    if tl:
        tl_html.append("</div></div>")
    else:
        tl_html = ['<div class="card">暂无时间线</div>']

    # ---------- 页签5 证据与费用 ----------
    ef = []
    evd = data.get("证据索引") or []
    if evd:
        rows = "".join(f"<tr><td>{e(x.get('名称'))}</td><td>{e(x.get('类型'))}</td><td>{e(x.get('证明目的'))}</td>"
                       f"<td>{'已收集' if x.get('状态') == 'done' else '待收集'}</td><td>{e(x.get('取证方式'))}</td></tr>"
                       for x in evd)
        ef.append('<div class="card"><h3>证据索引</h3><table><tr><th>名称</th><th>类型</th><th>证明目的</th>'
                  '<th>状态</th><th>取证</th></tr>' + rows + "</table></div>")
    excerpts = data.get(EXCERPT_SECTION) or []
    if excerpts:
        rows = "".join(
            f"<tr><td>{e(x.get('id'))}</td><td>{e(_excerpt_quote_brief(x.get('引句')))}</td>"
            f"<td>{e(_excerpt_source_label(x.get('来源')))}</td><td>{len(x.get('笔记') or [])} 条</td></tr>"
            for x in excerpts)
        ef.append('<div class="card"><h3>摘录笔记</h3><table><tr><th>编号</th><th>引句</th><th>来源</th><th>笔记</th></tr>'
                  + rows + "</table></div>")
    facts = data.get(FACT_SECTION) or []
    if facts:
        rows = "".join(f"<tr><td>{e(x.get('id'))}</td><td>{e(_excerpt_quote_brief(x.get('主张')))}</td>"
                       f"<td>{e('、'.join(x.get('关联摘录') or []))}</td></tr>" for x in facts)
        ef.append('<div class="card"><h3>事实主张</h3><table><tr><th>编号</th><th>主张</th><th>关联摘录</th></tr>'
                  + rows + "</table></div>")
    fees = data.get("费用信息") or {}
    pay, claims = fees.get("支出") or {}, fees.get("索赔与评估") or []
    frows = "".join(
        f"<tr><td>{e(k)}{('（' + e(v.get('计费方式')) + '）') if v.get('计费方式') else ''}</td>"
        f"<td>{e(_fmt_amt(v.get('金额')))}</td><td>{e(v.get('状态', '待确定'))}</td></tr>"
        for k, v in pay.items() if isinstance(v, dict) and (v.get("金额") is not None or v.get("状态") == "已确定"))
    frows += "".join(f"<tr><td>索赔：{e(c.get('项目'))}</td><td>{e(_fmt_amt(c.get('金额')))}</td>"
                     f"<td>{e(c.get('计算方式') or '—')}</td></tr>" for c in claims)
    if frows:
        ef.append('<div class="card"><h3>费用</h3><table><tr><th>类别</th><th>金额</th><th>状态/口径</th></tr>'
                  + frows + "</table></div>")
    wh = data.get("工时统计") or {}
    if wh.get("总工时"):
        ef.append(f'<div class="card"><h3>工时</h3>累计 {e(wh.get("总工时"))} 小时（明细见工时记录.md）</div>')
    if not ef:
        ef.append('<div class="card">暂无证据与费用记录</div>')

    wh = data.get("工时统计") or {}
    wl = wh.get("工作记录") or []
    wl_html = ""
    if wl:
        rows = [(e(r.get("日期")), f"{e(r.get('时长') if r.get('时长') is not None else '⏳待补')}{'h' if r.get('时长') is not None else ''}", e(r.get("内容")),
                 e("·".join(str(x) for x in (r.get("律师"), r.get("关联任务"),
                     str(r.get("关联文件")).split("/")[-1] if r.get("关联文件") else None) if x) or "—"))
                for r in sorted(wl, key=lambda x: str(x.get("日期")), reverse=True)]
        wl_html = (f'<div class="card"><h3>工时</h3>'
                   f'<p class="meta" style="margin:0 0 8px">累计 <b>{e(wh.get("总工时"))}</b> 小时 · {len(wl)} 条记录</p>'
                   + table(("日期", "时长", "工作内容", "关联"), rows) + "</div>")

    tabs = [("ov", "概览", "", "".join(ov)),
            ("tasks", "任务", str(len(tasks)), "".join(tk)),
            ("dl", "期限与开庭", str(len(dls) + len(hearings)), "".join(dl_html)),
            ("tl", "时间线", str(len(tl)), "".join(tl_html)),
            ("wl", "工时", str(len(wl)), wl_html or '<div class="card">暂无工时记录（log-work 命令录入）</div>'),
            ("ef", "证据与费用", str(len(evd) + len(claims)), "".join(ef))]
    nav = "".join(f'<button data-t="{tid}" class="{"on" if i == 0 else ""}">{label}'
                  + (f'<span class="n">{n}</span>' if n and n != "0" else "") + "</button>"
                  for i, (tid, label, n, _) in enumerate(tabs))
    secs = "".join(f'<section id="{tid}" class="{"on" if i == 0 else ""}">{body}</section>'
                   for i, (tid, _, _, body) in enumerate(tabs))

    _HEAD = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(name)} · 案件视图</title><style>{_CSS}</style></head><body>
<div class="topbar"><div class="topbar-in">
<div class="tb-row"><span class="tb-name">{e(name)}</span>
<span class="badge {bcls}">{e(life)}</span>
<span class="stage">{e(info.get("程序阶段"))}{lock}</span></div>
<div class="sub">{e(meta.get("业务领域"))}／{e(info.get("案件类型"))} · 案件短码 {e(case_id)} · 生成于 {now}</div>
<nav>{nav}</nav></div></div>
<main>{secs}</main>"""
    _TAIL = """
<p class="foot">由 case.yaml（唯一真源）自动生成 · 请勿手改 · 任务/期限变更请经 /progress 或看板</p>
<script>
document.querySelectorAll('nav button').forEach(function(b){
  b.onclick = function(){
    document.querySelectorAll('nav button').forEach(function(x){ x.classList.remove('on'); });
    document.querySelectorAll('section').forEach(function(s){ s.classList.remove('on'); });
    b.classList.add('on');
    document.getElementById(b.dataset.t).classList.add('on');
  };
});
</script></body></html>"""
    return _HEAD + _TAIL


def _refresh_views(path, data, case_id, *, view_fds=None):
    """commit_write 后刷新已存在的视图文件（不主动创建）。"""
    d00 = path.parent
    md_p, html_p = d00 / "案件视图.md", d00 / "案件视图.html"
    try:
        for target, render in ((md_p, render_md), (html_p, render_html)):
            if view_fds is None:
                if target.exists():
                    target.write_text(render(data, case_id), encoding="utf-8")
            elif target in view_fds:
                import_validate_targets({target: view_fds[target]})
                content = render(data, case_id).encode("utf-8")
                os.lseek(view_fds[target], 0, os.SEEK_SET)
                os.ftruncate(view_fds[target], 0)
                with os.fdopen(os.dup(view_fds[target]), "wb") as stream:
                    stream.write(content)
    except Exception as e:  # noqa: BLE001
        print(f"⚠️ 视图刷新失败（不影响写入）：{e}", file=sys.stderr)
        return False
    return True


def cmd_report(root, case_id, args):
    """期限预警摘要（SessionStart 注入用；单行紧凑输出）。"""
    rows = []
    for cid, d in sorted(case_dirs(root).items()):
        matches = sorted(d.glob(CASE_YAML_GLOB))
        if not matches:
            continue
        try:
            data = load_case(matches[0])
        except SystemExit:
            continue
        if (data.get("案件基本信息") or {}).get("生命周期状态") == CLOSED:
            continue
        for dl_ in data.get("法定期限") or []:
            if dl_.get("抵消标记") or dl_.get("状态") == "done":
                continue
            n = days_left(dl_.get("截止日期"))
            if n is not None and n <= args.days:
                rows.append((n, cid, dl_.get("名称")))
        for h in data.get("开庭与听证") or []:
            if h.get("状态") in ("done", "cancelled"):
                continue
            n = days_left(h.get("日期"))
            if n is not None and 0 <= n <= args.days:
                rows.append((n, cid, f"开庭·{h.get('事项')}"))
    rows.sort()
    if not rows:
        print(f"✅ 未来 {args.days} 天无临期期限与开庭")
        return
    red = sum(1 for n, _, _ in rows if n < 0 or n <= 7)
    print(f"⚠️ 期限预警：{len(rows)} 项临期（红 {red}）")
    for n, cid, name in rows[:12]:
        t = f"逾期{-n}天" if n < 0 else ("今天" if n == 0 else f"{n}天")
        print(f"  · [{cid}] {name} — {t}")
    if len(rows) > 12:
        print(f"  … 另有 {len(rows) - 12} 项")


def cmd_render(root, case_id, args):
    path = case_yaml_path(root, case_id)
    data = load_case(path)
    d00 = path.parent
    if args.stdout:
        print(render_md(data, case_id), end="")
        return
    fmt = args.format
    wrote = []
    if fmt in ("md", "both"):
        (d00 / "案件视图.md").write_text(render_md(data, case_id), encoding="utf-8")
        wrote.append("案件视图.md")
    if fmt in ("html", "both"):
        (d00 / "案件视图.html").write_text(render_html(data, case_id), encoding="utf-8")
        wrote.append("案件视图.html")
    print(f"✅ 已生成 {' 与 '.join(wrote)}（{d00}）；此后每次写入将自动刷新已存在的视图")


WORK_FLOORS = {"文书": 1.0, "研究": 1.0, "核查": 0.5, "沟通": 0.5, "出庭": 2.0, "整理": 0.5, "其他": 0.5}
WORK_TYPE_HINTS = (
    ("文书", ("起草", "修改", "文书", "起诉状", "答辩状", "代理词", "上诉状", "函", "合同", "目录", "意见书")),
    ("研究", ("研究", "检索", "法条", "判例", "分析报告", "方案", "策略")),
    ("核查", ("核查", "审阅", "质证", "查看", "核对", "校对", "证据")),
    ("沟通", ("沟通", "电话", "会见", "洽谈", "访谈", "回复")),
    ("出庭", ("开庭", "听证", "庭审", "旁听")),
    ("整理", ("整理", "归档", "迁移", "录入", "绑定", "建档")),
)


def infer_work_type(content):
    for wtype, kws in WORK_TYPE_HINTS:
        if any(k in content for k in kws):
            return wtype
    return "其他"


def cmd_log_work(root, case_id, args):
    """工时记录：追加 工作记录 并重算总工时。

    时长三态：数字（实际值，优先）；auto（按工作类型取合理下限外扩——AI 生成快但人工
    核查/修改成本真实存在，用户拍板的计费合理冗余）；?（明确不想估，待律师补录）。
    """
    auto_floor = None
    hours = None
    if args.hours in ("?", "？"):
        pass
    elif args.hours.lower() == "auto":
        wtype = args.type or infer_work_type(args.content)
        auto_floor = WORK_FLOORS.get(wtype, 0.5)
        hours = auto_floor
    else:
        try:
            hours = float(args.hours)
        except ValueError:
            die("时长须为数字（如 1.5）、auto（按类型下限）或 ?（待补录）")
        if hours <= 0 or hours > 24:
            die("时长须在 (0, 24] 小时")
    date = args.date or TODAY.isoformat()
    if not DATE_RE.match(date):
        die("--date 须 YYYY-MM-DD")
    path = case_yaml_path(root, case_id)
    with case_lock(path):
        data = load_case(path)
        if args.task and not any(t.get("id") == args.task for t in data.get("任务") or []):
            die(f"关联任务不存在: {args.task}（show 可查 task id）")
        rec = {"日期": date, "时长": hours, "内容": args.content, "律师": args.lawyer,
               "关联任务": args.task, "关联文件": args.file, "source": args.actor}
        ws = data.setdefault("工时统计", {})
        ws.setdefault("工作记录", []).append(rec)
        ws["总工时"] = round(sum(float(r["时长"]) for r in ws["工作记录"] if r.get("时长") is not None), 2)
        note = f"{date} {hours}h"
        if auto_floor is not None:
            note += f"（auto 下限·{args.type or infer_work_type(args.content)}）"
        elif hours is None:
            note = f"{date} 待补时长"
        commit_write(path, data, args.actor, "工时记录", f"{note} {args.content[:30]}")
    tail = f"{hours}h（下限外扩）" if auto_floor is not None else (f"{hours}h" if hours else "时长待补")
    print(f"✅ 已记录（{date}，{tail}）｜{args.content}｜累计 {ws['总工时']}h")


# 工时回补：按已有工作产物（法律文书/取证/研究）倒推录入（用户拍板：每份文件都花了时间）
BACKFILL_DIRS = {
    "02": ("研究", 1.0, "案件分析"),
    "03": ("研究", 1.0, "法律研究"),
    "05": ("核查", 0.5, "证据整理/取证"),
    "06": ("文书", 1.0, "法律文书起草/修改"),
    "08": ("核查", 0.5, "法院文书审阅"),
    "09": ("整理", 0.5, "庭审记录整理"),
    "10": ("文书", 1.0, "综合报告"),
}
BACKFILL_SKIP = {"案件视图.md", "案件视图.html", "案件信息.md", "工时记录.md", "待办事项.md", "IDLE_HANDOFF.md"}
BACKFILL_EXTS = {".docx", ".doc", ".pdf", ".md", ".xlsx", ".pptx", ".png", ".jpg", ".jpeg", ".mp4", ".m4a", ".aac"}


def _date_from_filename(name):
    m = re.match(r"^(?:\d{4}\s)?(\d{2})(\d{2})(\d{2})", name)
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if 24 <= y <= 30 and 1 <= mo <= 12 and 1 <= d <= 31:
        return f"20{y:02d}-{mo:02d}-{d:02d}"
    return None


def _pdf_text(path):
    """返回 pdftotext 文本（失败抛）。"""
    import subprocess
    r = subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True, timeout=15)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "pdftotext 失败").strip()[:100])
    return r.stdout


def _extract_one_doc(path, want):
    """从一份 PDF（08 法院送达/06 文书等）抽取案号/立案日/开庭日/法庭/案由（返回 dict，conf 0-1）。"""
    try:
        text = _pdf_text(path)
    except Exception as e:  # noqa: BLE001
        return {"error": f"无法解析（{e}）", "_path": str(path)}
    out = {"_path": str(path), "_length": len(text)}
    import re
    # 案号（中/全/行括号 + 数字 + 字 + 数字 + 号；pdftotext 会在字间加空格）
    cleaned = re.sub(r"\s+", "", text)
    m = re.search(r"（\d{4}）[\u4e00-\u9fa5]{0,15}(?:民初|民终|行初|执|破|刑初|刑终|民申|行申)\d{3,8}号", cleaned)
    if m:
        out["医院案号"] = m.group(0); out["_医院案号_conf"] = 0.95
    # 立案日（"本院于 2025年2月24日立案" / "于 2025 年 2 月 24 日立案" / "立案审查表"等）
    m = re.search(r"本院于[\s年]*?(\d{4})[\s年]*(\d{1,2})[\s月]*(\d{1,2})[\s日]*[\u4e00-\u9fa5]*立案", text)
    if not m:
        m = re.search(r"立案[\s]*?(?:日期|时间)[\s]*[:：]?\s*(\d{4})[\s年/-]*(\d{1,2})[\s月/-]*(\d{1,2})", text)
    if m:
        out["医院立案日期"] = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"; out["_医院立案日期_conf"] = 0.85
    # 开庭日（传票"应到" / "开庭时间" / "将于×年×月×日×时 开庭"）
    m = re.search(r"(?:开庭|应到|开庭时间)[\s]*[:：]?[\s\u4e00-\u9fa5]*?(\d{4})[\s年/-]*(\d{1,2})[\s月/-]*(\d{1,2})[\s日]*[\s]*?(\d{1,2})[:：]?(\d{2})[\s时]*", text)
    if m:
        out["开庭日"] = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d} {int(m.group(4)):02d}:{m.group(5)}"
        out["_开庭日_conf"] = 0.9
    elif (m := re.search(r"(\d{4})[\s年/-]*(\d{1,2})[\s月/-]*(\d{1,2})[\s日]*[\s]*?(\d{1,2})[:：]?(\d{2})[\s时]*\s*开庭", text)):
        out["开庭日"] = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d} {int(m.group(4)):02d}:{m.group(5)}"
        out["_开庭日_conf"] = 0.85
    # 法庭（"×法庭"/"×号法庭"）
    m = re.search(r"(?:应到|开庭|庭审|审判|未到|线上|载定|接送).{0,12}([\u4e00-\u9fa5]{2,6}(?:法庭|审判庭))", text)
    if m:
        out["开庭法院"] = m.group(1)
    return out


def cmd_extract(root, case_id, args):
    """M9-3 文书内容抽取：从 08 法院送达 / 06 法律文书 抓案号/立案日/开庭日/法庭/案由等。
    --apply 采信高置信（>=0.85）自动落盘；低置信列待确认。
    """
    targets = [(case_id, case_dirs(root)[case_id])] if case_id else sorted(case_dirs(root).items())
    for cid, cdir in targets:
        ypath = cdir / "00 - 📅 日程管理" / "case.yaml"
        if not ypath.exists():
            print(f"· [{cid}] 无 case.yaml（迁移后未生成）")
            continue
        data = load_case(ypath)
        # 优先 08 法院送达（案号/立案日/开庭），其次 06 法律文书（案由）
        scans = []
        for sub in sorted(cdir.iterdir()):
            m = re.match(r"^0[68] - ", sub.name)
            if m and sub.is_dir():
                for f in sub.rglob("*.pdf"):
                    if (f.is_file() and f.suffix.lower() == ".pdf"
                            and ".legacy" not in f.name
                            and ".archive-" not in f.name
                            and not any(p.startswith(".") for p in f.relative_to(sub).parts[:-1])):
                        scans.append(f)
        if not scans:
            print(f"· [{cid}] 08/06 目录无 PDF，跳过")
            continue
        # 汇总各 PDF 抽取（按优先级：08 优先 06）
        findings = {}  # field → {value, conf, sources}
        for f in scans:
            r = _extract_one_doc(f, args.field)
            if "error" in r:
                continue
            for k, v in list(r.items()):
                if k.startswith("_") or not isinstance(v, str) or not v:
                    continue
                conf = r.get(f"_{k}_conf", 0.5)
                cur = findings.get(k)
                if not cur or conf > cur["conf"]:
                    findings[k] = {"value": v, "conf": conf, "_path": str(f.relative_to(cdir))}
        if not findings:
            print(f"· [{cid}] 抽取失败（PDF 多为扫描件，pdftotext 无文本层；建议 /progress 让主 Agent 视觉读）")
            continue
        # 输出报告
        print(f"\n=== {cid} 文书内容抽取报告（扫了 {len(scans)} 份 PDF）===")
        auto_updates, confirm_updates = {}, {}
        for f in ["医院案号", "医院立案日期", "开庭日", "开庭法院"]:
            if f in findings:
                v = findings[f]
                lvl = "🟢 高" if v["conf"] >= 0.85 else "🟡 中" if v["conf"] >= 0.6 else "🟠 低"
                print(f"  {lvl} {f} = {v['value']!r}（置信 {int(v['conf']*100)}%，来源 {v['_path']}）")
                if v["conf"] >= 0.85:
                    if f == "医院案号":
                        auto_updates["meta.医院案号"] = v["value"]; auto_updates["meta.法院案号"] = v["value"]; auto_updates["案件基本信息.案号"] = v["value"]
                    elif f == "医院立案日期":
                        auto_updates["案件基本信息.法院立案日期"] = v["value"]
                    elif f == "开庭日":
                        confirm_updates["开庭与听证[]"] = {"日期": v["value"][:10], "类型": "开庭", "事项": "（自动从传票提取）", "来源文件": v["_path"]}
                else:
                    confirm_updates[f"（待确认）{f}"] = v["value"]
        if not args.apply:
            print("  （dry-run，--apply 落盘）")
            continue
        if not (auto_updates or confirm_updates):
            continue
        with case_lock(ypath):
            data = load_case(ypath)
            applied = []
            for path, value in auto_updates.items():
                _set_path(data, path, value); applied.append(f"{path} = {value}")
            for path, value in confirm_updates.items():
                if path.endswith("[]"):
                    arr_path = path[:-2]; cur = data
                    for p in arr_path.split("."): cur = cur.setdefault(p, [])
                    cur.append(value)
                else:
                    _set_path(data, path.split("（待确认）")[1], value)
                applied.append(f"{path}（待确认） = {value}")
            if applied:
                data.setdefault("同步", {})["最后同步时间"] = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
                data.setdefault("更新历史", []).append({
                    "日期": TODAY.isoformat(), "操作者": "case_store", "动作": "文书抽取",
                    "细节": f"pdftotext 抽取: {'; '.join(applied[:6])}" + (" 等更多" if len(applied) > 6 else "")})
                commit_write(ypath, data, "ai", "文书抽取", f"采信 {len(applied)} 项")
                print(f"  → 已落盘 {len(applied)} 项")


def cmd_backfill_work(root, case_id, args):
    """按案件目录中已有工作产物倒推工时：日期×类型分组（文件名日期前缀优先，否则 mtime），
    同组多件合并为一条（大批量取证翻倍封顶）。默认 dry-run，--apply 落盘。"""
    targets = [(case_id, case_dirs(root)[case_id])] if case_id else sorted(case_dirs(root).items())
    for cid, cdir in targets:
        ypath = cdir / "00 - 📅 日程管理" / "case.yaml"
        if not ypath.exists():
            print(f"· [{cid}] 无 case.yaml，跳过")
            continue
        data = load_case(ypath)
        wl = (data.get("工时统计") or {}).get("工作记录") or []
        mentioned = " ".join(str(r.get("内容", "")) + str(r.get("关联文件", "")) for r in wl)
        groups = {}
        for sub in sorted(cdir.iterdir()):
            m = re.match(r"^(\d{2}) - ", sub.name)
            if not m or m.group(1) not in BACKFILL_DIRS:
                continue
            wtype, floor, label = BACKFILL_DIRS[m.group(1)]
            for f in sub.rglob("*"):
                if not f.is_file() or f.suffix.lower() not in BACKFILL_EXTS:
                    continue
                if f.name in BACKFILL_SKIP or f.name.startswith(".") or ".legacy" in f.name:
                    continue
                if f.name in mentioned:
                    continue  # 已有工作记录覆盖
                d = _date_from_filename(f.name) or datetime.date.fromtimestamp(f.stat().st_mtime).isoformat()
                groups.setdefault((d, m.group(1), label, floor), []).append(f)
        if not groups:
            print(f"· [{cid}] 无可回补产物")
            continue
        total_add, recs = 0.0, []
        for (d, code, label, floor), files in sorted(groups.items()):
            n = len(files)
            hours = floor if n <= 5 else round(floor * 2, 1)  # 大批量（如批量取证）翻倍封顶
            total_add += hours
            names = "、".join(f.stem[:18] for f in files[:3]) + (f" 等{n}件" if n > 3 else "")
            recs.append({"日期": d, "时长": hours, "内容": f"回补·{label}：{names}",
                         "律师": None, "关联任务": None,
                         "关联文件": str(files[0].relative_to(cdir)) if n == 1 else None,
                         "source": "ai"})
            print(f"  {d} [{code}{label}] {hours}h ×{n} — {names[:60]}")
        print(f"· [{cid}] 回补 {len(recs)} 组 / +{round(total_add, 1)}h"
              + ("" if args.apply else "（dry-run，--apply 落盘）"))
        if not args.apply:
            continue
        with case_lock(ypath):
            data = load_case(ypath)
            ws = data.setdefault("工时统计", {})
            wl = ws.setdefault("工作记录", [])
            wl.extend(recs)
            ws["总工时"] = round(sum(float(r["时长"]) for r in wl if r.get("时长") is not None), 2)
            data.setdefault("更新历史", []).append({
                "日期": TODAY.isoformat(), "操作者": "case_store", "动作": "工时回补",
                "细节": f"按目录工作产物倒推 {len(recs)} 组 +{round(total_add, 1)}h（dry-run 复核后落盘）"})
            commit_write(ypath, data, "ai", "工时回补", f"{len(recs)} 组 +{round(total_add, 1)}h")


def cmd_scan(root, case_id, args):
    """M8 状态回扫：扫描案件目录工作产物 + 关键文件 → 推断实际阶段/立案日/案号/任务进度
    → 输出 yaml 现状 vs 现实 对比报告。--apply 才会写盘（高置信度自动、低置信度进待确认）。
    干湿分离：仅产出报告与建议，不主动落盘，确保数据安全。
    """
    targets = [(case_id, case_dirs(root)[case_id])] if case_id else sorted(case_dirs(root).items())
    for cid, cdir in targets:
        ypath = cdir / "00 - 📅 日程管理" / "case.yaml"
        if not ypath.exists():
            print(f"· [{cid}] 无 case.yaml（迁移后未生成）")
            continue
        data = load_case(ypath)
        report = scan_one(cid, cdir, data)
        print(format_report(cid, report))
        if args.apply and (report.get("auto_updates") or report.get("confirm_updates")):
            with case_lock(ypath):
                data = load_case(ypath)
                applied = []
                for path, value in report.get("auto_updates", {}).items():
                    _set_path(data, path, value); applied.append(path + " = " + str(value))
                for path, value in report.get("confirm_updates", {}).items():
                    _set_path(data, path, value); applied.append(path + " = " + str(value) + "（需确认）")
                if applied:
                    data.setdefault("同步", {})["最后同步时间"] = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
                    data.setdefault("更新历史", []).append({
                        "日期": TODAY.isoformat(), "操作者": "case_store", "动作": "状态回扫",
                        "细节": f"采纳推断: {'; '.join(applied[:6])}" + (" 等更多" if len(applied) > 6 else "")})
                    commit_write(ypath, data, "ai", "状态回扫", f"采纳 {len(applied)} 项推断")
                    print(f"  → 已落盘 {len(applied)} 项")


def _set_path(data, dotted, value):
    """深合并/赋值：'meta.医院案号' → data['meta']['医院案号'] = value"""
    cur = data
    parts = dotted.split(".")
    for p in parts[:-1]:
        cur = cur.setdefault(p, {})
    cur[parts[-1]] = value


def _has_text(p):
    return p.suffix.lower() in {".md", ".txt"} and p.exists()


def _file_date(name, mtime_path):
    """文件名日期优先，否则 mtime；返回 YYYY-MM-DD 或 None"""
    return _date_from_filename(name) or datetime.date.fromtimestamp(mtime_path.stat().st_mtime).isoformat()


def scan_one(cid, cdir, data):
    """单案扫描：枚举目录证据 + 推断 + 干湿分离建议"""
    warnings, suggestions, facts = [], {}, []
    info = data.get("案件基本信息", {}) or {}
    meta = data.get("meta", {}) or {}
    current = {
        "程序阶段": info.get("程序阶段") or "诉前准备",
        "生命周期": info.get("生命周期状态") or "进行中",
        "医院案号": meta.get("医院案号") or meta.get("法院案号"),
        "法院立案日期": info.get("法院立案日期"),
        "工时总时": (data.get("工时统计") or {}).get("总工时", 0),
        "工时记录条数": len((data.get("工时统计") or {}).get("工作记录", [])),
        "任务总数": len(data.get("任务", []) or []),
        "任务已完成": sum(1 for t in (data.get("任务") or []) if t.get("状态") == "done"),
        "案件时间线条数": len(data.get("案件时间线", []) or []),
        "开庭条数": len(data.get("开庭与听证", []) or []),
        "法定期限条数": len(data.get("法定期限", []) or []),
    }
    warnings, suggestions, facts = [], {}, []

    # ---- 阶段 1: 枚举目录证据（不读文件）----
    file_index = {}  # by_dir_code → [(file_path, date, name)]
    for sub in sorted(cdir.iterdir()):
        m = re.match(r"^(\d{2}) - ", sub.name)
        if not m or not sub.is_dir():
            continue
        code = m.group(1)
        for f in sub.rglob("*"):
            if not f.is_file() or f.suffix.lower() not in {".docx", ".doc", ".pdf", ".md", ".xlsx", ".png", ".jpg", ".jpeg", ".mp4", ".m4a", ".aac"}:
                continue
            if f.name in BACKFILL_SKIP or f.name.startswith(".") or ".legacy" in f.name:
                continue
            file_index.setdefault(code, []).append({
                "path": str(f.relative_to(cdir)),
                "name": f.name,
                "date": _file_date(f.name, f),
            })

    counts = {code: len(fs) for code, fs in file_index.items()}
    # ---- 阶段 2: 推断阶段（基于目录结构）----
    has_08 = counts.get("08", 0) > 0            # 法院文书
    has_09 = counts.get("09", 0) > 0            # 庭审记录
    has_10 = counts.get("10", 0) > 0            # 综合报告
    has_12 = counts.get("12", 0) > 0            # 鉴定材料
    has_05 = counts.get("05", 0) > 0            # 证据
    has_03 = counts.get("03", 0) > 0            # 研究
    has_06 = counts.get("06", 0) > 0            # 文书

    inferred_stage = None
    inferred_stage_conf = 0  # 0-100
    if has_12:
        # 鉴定材料 = 鉴定阶段
        if has_09:
            inferred_stage = "一审"; inferred_stage_conf = 95
        else:
            inferred_stage = "一审"; inferred_stage_conf = 85
    elif has_09:
        inferred_stage = "一审"; inferred_stage_conf = 90
    elif has_08:
        # 法院送达（传票/受理/判决）—至少已立案
        if has_06:
            inferred_stage = "一审"; inferred_stage_conf = 80
        else:
            inferred_stage = "诉前准备"; inferred_stage_conf = 50
    elif has_06:
        inferred_stage = "诉前准备"; inferred_stage_conf = 60
    elif has_05 or has_03:
        inferred_stage = "诉前准备"; inferred_stage_conf = 50
    else:
        inferred_stage = "诉前准备"; inferred_stage_conf = 30

    if inferred_stage and inferred_stage != info.get("程序阶段"):
        sev = "🔴 严重" if inferred_stage_conf >= 80 else "🟠 提示"
        warnings.append(f"{sev} 程序阶段：yaml={info.get('程序阶段')!r} | 推断={inferred_stage!r} (置信 {inferred_stage_conf}%)")
        if inferred_stage_conf >= 80:
            suggestions[f"案件基本信息.程序阶段"] = inferred_stage
        elif "案件基本信息.程序阶段" not in suggestions:
            suggestions[f"案件基本信息.程序阶段"] = {"_候选": inferred_stage, "_置信": inferred_stage_conf}

    # ---- 阶段 3: 立案日（08 目录最早文件日期，或案件时间线最早立案类型）----
    inferred_filing = None
    if has_08:
        dates = sorted({d["date"] for d in file_index.get("08", []) if d.get("date")})
        if dates:
            inferred_filing = dates[0]
    if inferred_filing and not info.get("法院立案日期"):
        warnings.append(f"🟠 提示 法院立案日期：yaml=None | 推断={inferred_filing!r}（08 目录最早文件）")
        suggestions["案件基本信息.法院立案日期"] = inferred_filing

    # ---- 阶段 4: 案件时间线缺失（08/09/10 有内容但时间线空）----
    if has_08 and current["案件时间线条数"] == 0:
        warnings.append("🟠 提示 案件时间线为空，但 08 目录有法院文书（建议回填 受理/传票/判决 等关键节点）")
    if has_09 and current["案件时间线条数"] == 0:
        warnings.append("🟠 提示 案件时间线为空，但 09 目录有庭审记录（建议回填 开庭日期）")
    if (has_08 or has_09) and current["开庭条数"] == 0:
        warnings.append("🟠 提示 开庭与听证为空，但 08/09 目录有文件（建议从传票/笔录提取开庭条目）")
    if has_08 and current["法定期限条数"] == 0:
        warnings.append("🟠 提示 法定期限为空，但 08 目录有法院文书（可能存在答辩/举证/上诉期未登记）")

    # ---- 阶段 5: 任务完成度（按现有 yaml 任务状态）----
    tc = current
    task_pct = (tc["任务已完成"] / tc["任务总数"] * 100) if tc["任务总数"] else 0

    return {
        "current": current,
        "counts": counts,
        "warnings": warnings,
        "suggestions": suggestions,
        "facts": facts,
        "auto_updates": {k: v for k, v in suggestions.items() if not isinstance(v, dict)},
        "confirm_updates": {k: v["_候选"] for k, v in suggestions.items() if isinstance(v, dict)},
    }


def format_report(cid, r):
    cur = r["current"]
    cnt = r["counts"]
    lines = [f"\n=== {cid} 状态回扫报告 ==="]
    lines.append(f"目录产物: " + ", ".join(f"{c}={n}" for c, n in sorted(cnt.items()) if n) or "(空)")
    lines.append(f"yaml 现状: 阶段={cur['程序阶段']} 生命={cur['生命周期']} 案号={cur['医院案号'] or '—'} "
                  f"立案={cur['法院立案日期'] or '—'} 任务={cur['任务已完成']}/{cur['任务总数']} 时长={cur['工时总时']}h 记录={cur['工时记录条数']}条")
    if r["warnings"]:
        lines.append("警告:")
        for w in r["warnings"]:
            lines.append(f"  {w}")
    if r["suggestions"]:
        lines.append("建议（--apply 落盘）:")
        for path, val in r["suggestions"].items():
            if isinstance(val, dict):
                lines.append(f"  · {path} = {val['_候选']}（置信 {val['_置信']}%，建议律师确认）")
            else:
                lines.append(f"  · {path} = {val}（高置信，自动）")
    else:
        lines.append("✅ 无落后项")
    return "\n".join(lines)


def _normalize_cell(value):
    """归一化 YAML 读出值（日期等）以便与 JSON 补丁逐字段比对。"""
    if isinstance(value, dict):
        return {k: _normalize_cell(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize_cell(v) for v in value]
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    return value


def _row_signature(row):
    """整行签名：键序无关，保留 bool/数值类型差异，仅归一化日期。"""
    return json.dumps(_normalize_cell(row), ensure_ascii=False, sort_keys=True)


def _row_counts(rows):
    counts = {}
    for row in rows:
        signature = _row_signature(row)
        counts[signature] = counts.get(signature, 0) + 1
    return counts


def _guard_patch_shape(patch):
    """补丁结构校验：非法结构直接拒绝，避免落到 schema 校验时抛 traceback。"""
    if "案件基本信息" in patch and not isinstance(patch["案件基本信息"], dict):
        die("案件基本信息 须为映射（整体替换/清空基本信息的补丁无效）")
    for section, rows in patch.items():
        if section not in LIST_SECTIONS_WITH_SOURCE:
            continue
        if not isinstance(rows, list):
            die(f"{section} 须为列表")
        if any(not isinstance(row, dict) for row in rows):
            die(f"{section} 行须为映射")


def _guard_patch_placeholder_dates(patch):
    """写入路径拒绝空串占位符：旧空串只读容忍并可迁移，新写入一律写 null 或真实日期。"""
    for row in patch.get("法定期限") or []:
        if not isinstance(row, dict):
            continue
        if _is_legacy_empty_date(row.get("起算日期")):
            die(f"法定期限 [{row.get('名称')}] 起算日期 不得为空串（占位符写 null）；"
                f"旧台账空串请先执行 migrate-null-dates 迁为 null")
        if _is_legacy_empty_date(row.get("截止日期")):
            die(f"法定期限 [{row.get('名称')}] 截止日期 不得为空串（必填，须写真实日期或 null）")


def _guard_manual_rows(data, patch, actor):
    """通用写入的行级人工保护：source=user 行不得被整表替换删除或改写。

    --actor user 视为律师显式代行（与 set-status / set-mailing 的行保护口径一致）。
    按整行多重集合逐条比对，命中即整笔拒绝，不落盘，原件与更新历史不动。
    """
    if actor == "user":
        return
    for section, new_rows in patch.items():
        if section not in LIST_SECTIONS_WITH_SOURCE:
            continue
        manual_rows = [r for r in (data.get(section) or [])
                       if isinstance(r, dict) and r.get("source") == "user"]
        if not manual_rows:
            continue
        kept = _row_counts([r for r in new_rows
                            if isinstance(r, dict) and r.get("source") == "user"])
        for signature, count in _row_counts(manual_rows).items():
            if kept.get(signature, 0) < count:
                die(f"{section} 的人工登记行（source=user）不得被 set-fields 删除或改写；"
                    f"请改用专用命令，或由律师以 --actor user 显式代行")


def _guard_locked_fields(data, patch, actor):
    """通用写入的锁定/结案保护：锁定阶段不得改写或解锁，结案标记属律师操作。"""
    if actor == "user":
        return
    info = data.get("案件基本信息")
    info = info if isinstance(info, dict) else {}
    new_info = dict(info)
    if "案件基本信息" in patch:
        new_info.update(patch["案件基本信息"])
    if info.get("生命周期状态") == CLOSED:
        if new_info.get("生命周期状态") != CLOSED:
            die("生命周期状态=已结案 的变更属律师操作（--actor user）")
    elif new_info.get("生命周期状态") == CLOSED:
        die("标记结案属律师操作（--actor user）")
    if info.get("程序阶段锁定"):
        if new_info.get("程序阶段") != info.get("程序阶段"):
            die("程序阶段已锁定，其变更属律师操作（--actor user）")
        if new_info.get("程序阶段锁定") != info.get("程序阶段锁定"):
            die("解锁程序阶段属律师操作（--actor user）")


def cmd_set_fields(root, case_id, args):
    """通用字段补充：深合并 JSON 进 case.yaml（列表字段整体替换，任务增改请用 add-task/set-status）。"""
    path = case_yaml_path(root, case_id)
    payload = getattr(args, "json_").lstrip("@")
    raw = getattr(args, "json_")
    src = Path(payload).read_text(encoding="utf-8") if payload != raw else raw
    patch = json.loads(src)
    if not isinstance(patch, dict):
        die("补充 JSON 须为对象（顶层键对应 case.yaml 节）")
    if "更新历史" in patch:
        die("更新历史由系统自动追加，请从 set-fields 补丁中移除该字段")
    if "邮寄跟踪" in patch:
        die("邮寄跟踪请用 add-mailing/set-mailing；禁止 set-fields 整表替换")
    if EXCERPT_SECTION in patch:
        die("摘录笔记请用 save-excerpt / note-excerpt；禁止 set-fields 写入")
    if FACT_SECTION in patch:
        die("事实主张请用 save-fact / link-fact；禁止 set-fields 写入")
    with case_lock(path):
        data = load_case(path)
        if "任务" in patch and any(row.get("调整历史") for row in data.get("任务") or []):
            die("已有任务调整历史，禁止 set-fields 整表替换任务")
        if "开庭与听证" in patch and any(row.get(HEARING_HISTORY) for row in data.get("开庭与听证") or []):
            die("已有庭期变更历史，请用 change-hearing，禁止整表替换")
        _guard_patch_shape(patch)
        _guard_patch_placeholder_dates(patch)
        _guard_manual_rows(data, patch, args.actor)
        _guard_locked_fields(data, patch, args.actor)
        _deep_merge(data, patch)
        commit_write(path, data, args.actor, "字段补充", f"set-fields 合并 {len(patch)} 个顶层键")
    print(f"✅ 已合并 {len(patch)} 个顶层键（source 保护与校验已过）")


def cmd_migrate(root, case_id, args):
    targets = [(case_id, case_dirs(root)[case_id])] if case_id else sorted(case_dirs(root).items())
    applied, skipped = [], []
    for cid, cdir in targets:
        kind, files = _legacy_kind(cdir)
        if kind == "V4":
            print(f"· [{cid}] 已是 v4.0，跳过")
            continue
        warn = []
        try:
            if kind == "A":
                y00 = yaml.safe_load(files["yaml00"].read_text(encoding="utf-8"))
                y0653 = yaml.safe_load(files["yaml_root"].read_text(encoding="utf-8")) if files["yaml_root"] else None
                v = build_v4_A(y00, y0653, cid, cdir.name, warn)
            elif kind == "B":
                v = build_v4_B(yaml.safe_load(files["yaml00"].read_text(encoding="utf-8")), cid, cdir.name, warn)
            elif kind == "C":
                v = build_v4_C(yaml.safe_load(files["yaml00"].read_text(encoding="utf-8")), cid, cdir.name, warn)
            elif kind == "D":
                v = build_v4_D(files["md"].read_text(encoding="utf-8"), cid, cdir.name, warn)
            else:
                v = build_v4_none(cid, cdir.name, warn)
        except Exception as e:  # noqa: BLE001
            print(f"❌ [{cid}] {kind} 解析失败：{e}")
            skipped.append(cid)
            continue
        if args.enrich:
            payload = args.enrich.lstrip("@")
            src = Path(payload).read_text(encoding="utf-8") if payload != args.enrich else args.enrich
            _deep_merge(v, json.loads(src))
        errs, vwarns = validate_data(v, cid)
        t, dl, tl = len(v["任务"]), len(v["法定期限"]), len(v["案件时间线"])
        mine = v["当事人与代理"]
        print(f"· [{cid}] 来源 {kind} → 任务 {t} / 期限 {dl} / 时间线 {tl} / "
              f"当事人 {len(mine['我方当事人'])}+{len(mine['对方当事人'])} / "
              f"阶段 {v['案件基本信息']['程序阶段']} / 生命周期 {v['案件基本信息']['生命周期状态']}")
        for w in warn + vwarns:
            print(f"    ⚠️ {w}")
        if errs:
            for e in errs:
                print(f"    ❌ {e}")
            print(f"    ↳ 校验未过，--apply 时将跳过该案件")
            skipped.append(cid)
            continue
        if not args.apply:
            continue
        # 落盘：写 case.yaml → 原 yaml 归档 .legacy → 叙事/工时固定名化
        d00 = cdir / "00 - 📅 日程管理"
        d00.mkdir(exist_ok=True)
        v["同步"]["最后同步时间"] = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        v["更新历史"].append({"日期": TODAY.isoformat(), "操作者": "case_store",
                                 "动作": "存量迁移", "细节": f"来源 {kind} → v4.0（M4）"})
        atomic_write(d00 / "case.yaml", v)
        for key in ("yaml00", "yaml_root"):
            if files[key]:
                files[key].rename(files[key].with_name(files[key].name + ".legacy.yaml"))
        if files["md"]:
            target = cdir / "案件信息.md"
            if files["md"].name != "案件信息.md":
                files["md"].rename(target)
            text = target.read_text(encoding="utf-8")
            if LEGACY_NOTE not in text:
                text = re.sub(r"(^##\s*.*任务清单\s*$)", r"\1\n\n" + LEGACY_NOTE.replace("\\", "\\\\"), text, count=1, flags=re.MULTILINE)
                target.write_text(text, encoding="utf-8")
        else:
            (cdir / "案件信息.md").write_text(
                f"# {v['案件基本信息'].get('案件名称') or cdir.name}\n\n> 本档案由 M4 迁移生成（来源 {kind}），"
                f"案情叙事待补充。状态唯一真源：`00 - 📅 日程管理/case.yaml`。\n", encoding="utf-8")
        ts = sorted(d00.glob("*工时记录.md"))
        if ts and ts[0].name != "工时记录.md":
            v["上下文"]["工时记录"] = "工时记录.md"
            ts[0].rename(d00 / "工时记录.md")
        print(f"    ✅ 已落盘 case.yaml（原文件归档 .legacy）")
        applied.append(cid)
    tail = "已迁移: " + ", ".join(applied) if applied else "（dry-run 未写盘）"
    if skipped:
        tail += " | 跳过: " + ", ".join(skipped)
    print(tail)


def cmd_migrate_null_dates(root, case_id, args):
    """旧空串占位符迁移：法定期限 起算日期 '' → null（只改占位符，更新历史留痕）。

    默认 dry-run；--apply 才落盘。只迁移可空字段（起算日期）的旧空串：
    截止日期为必填，空串不自动迁移，报出待人工补录。写入前照常过校验，
    迁移后仍报错则不写盘。
    """
    path = case_yaml_path(root, case_id)
    with case_lock(path):
        data = load_case(path)
        targets, manual = [], []
        for row in data.get("法定期限") or []:
            if not isinstance(row, dict):
                continue
            if _is_legacy_empty_date(row.get("起算日期")):
                targets.append(row)
            if _is_legacy_empty_date(row.get("截止日期")):
                manual.append(row)
        for row in targets:
            print(f"· 法定期限 [{row.get('名称')}] 起算日期 '' → null")
        for row in manual:
            print(f"· 法定期限 [{row.get('名称')}] 截止日期 为空串：必填字段不自动迁移，须人工补录")
        if not targets:
            print(f"✅ 案件 {case_id} 无旧空串占位符，无需迁移")
            return
        if not args.apply:
            print(f"（dry-run 未写盘：待迁移 {len(targets)} 处，加 --apply 落盘）")
            return
        for row in targets:
            row["起算日期"] = None
        detail = ("法定期限 起算日期 空串→null：" +
                  "、".join(str(r.get("名称")) for r in targets) + f"（{len(targets)} 处）")
        commit_write(path, data, "ai", "空值迁移", detail)
        print(f"✅ 已迁移 {len(targets)} 处旧空串为 null（更新历史已留痕）")


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="case.yaml v4.0 唯一写入引擎（case-progress skill）")
    ap.add_argument("--root", default=None, help="项目根（默认 SUITAGENT_ROOT 或 cwd 向上发现）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("case_id", metavar="案件短码")

    sp = sub.add_parser("show", help="输出 canonical JSON"); common(sp)
    sp = sub.add_parser("import-material-task", help="从标准输入确认登记单条材料任务")
    sp.add_argument("--root", required=True, dest="import_root")
    sp = sub.add_parser("complete-task", help="从标准输入确认完成单条任务")
    sp.add_argument("--root", required=True, dest="import_root")
    sp = sub.add_parser("change-hearing", help="从标准输入确认变更庭期（改期、另排、取消）")
    sp.add_argument("--root", required=True, dest="import_root")
    sp = sub.add_parser("review-hearing-task", help="从标准输入确认复核庭期待办")
    sp.add_argument("--root", required=True, dest="import_root")
    sp = sub.add_parser("update-task-details", help="从标准输入确认调整待办字段")
    sp.add_argument("--root", required=True, dest="import_root")
    sp = sub.add_parser("save-excerpt", help="从标准输入确认保存摘录（引句、原件摘要、页码与可核位置）")
    sp.add_argument("--root", required=True, dest="import_root")
    sp = sub.add_parser("note-excerpt", help="从标准输入确认给摘录追加笔记")
    sp.add_argument("--root", required=True, dest="import_root")
    sp = sub.add_parser("save-fact", help="从标准输入确认保存事实主张并关联摘录")
    sp.add_argument("--root", required=True, dest="import_root")
    sp = sub.add_parser("link-fact", help="从标准输入确认给事实主张追加关联摘录")
    sp.add_argument("--root", required=True, dest="import_root")
    sp = sub.add_parser("add-excerpt-task", help="从标准输入确认从摘录登记待办")
    sp.add_argument("--root", required=True, dest="import_root")
    sub.add_parser("list", help="全部案件摘要")
    sp = sub.add_parser("add-task", help="新增任务"); common(sp)
    sp.add_argument("title", metavar="标题")
    sp.add_argument("--priority", default="medium")
    sp.add_argument("--deadline", default=None)
    sp.add_argument("--owner", default=None)
    sp.add_argument("--desc", default=None)
    sp = sub.add_parser("set-status", help="推进任务"); common(sp)
    sp.add_argument("task_id"); sp.add_argument("status")
    sp = sub.add_parser("add-deadline", help="登记期限"); common(sp)
    sp.add_argument("name", metavar="名称")
    sp.add_argument("--end", required=True)
    sp.add_argument("--type", default=None)
    sp.add_argument("--days", type=int, default=None)
    sp.add_argument("--start", default=None)
    sp.add_argument("--basis", default=None)
    sp = sub.add_parser("add-mailing", help="登记邮寄（快递跟踪）"); common(sp)
    sp.add_argument("number", metavar="单号")
    sp.add_argument("--carrier", required=True, choices=list(CARRIER), help="承运商：ems/sf/other")
    sp.add_argument("--content", default=None, help="内装材料")
    sp.add_argument("--sent", default=None, help="寄出日期 YYYY-MM-DD")
    sp.add_argument("--sender", default=None, help="寄件人")
    sp.add_argument("--to", default=None, help="收件方")
    sp.add_argument("--file", default=None, help="下单/交寄凭证相对路径")
    sp = sub.add_parser("set-mailing", help="更新邮寄状态（单号定位）"); common(sp)
    sp.add_argument("number", metavar="单号")
    sp.add_argument("--status", default=None, choices=list(MAILING_STATE),
                    help="pending待揽收/in_transit在途/signed签收/abnormal异常")
    sp.add_argument("--latest", default=None, help="最新轨迹摘要")
    sp.add_argument("--signed", default=None, help="签收日期 YYYY-MM-DD（同时置状态 signed）")
    sp.add_argument("--file", default=None, help="轨迹凭证 PDF 相对路径（追加）")
    sp = sub.add_parser("set-stage", help="更新程序阶段"); common(sp)
    sp.add_argument("stage", metavar="阶段")
    sp.add_argument("--lock", action="store_true")
    sp.add_argument("--unlock", action="store_true")
    sp = sub.add_parser("validate", help="schema 校验"); common(sp)
    sp = sub.add_parser("set-fields", help="通用字段补充（深合并 JSON；列表整体替换，任务增改用专用命令）")
    common(sp)
    sp.add_argument("json_", metavar="JSON", help="补充 JSON（@文件路径 或内联）")
    sp = sub.add_parser("render", help="生成案件视图（md/html，落 00 目录；写入后自动刷新已存在视图）")
    common(sp)
    sp.add_argument("--format", choices=["md", "html", "both"], default="both")
    sp.add_argument("--stdout", action="store_true", help="打印 md 到终端（不写文件）")
    sp = sub.add_parser("report", help="期限预警摘要（n 天内临期期限与开庭）")
    sp.add_argument("--days", type=int, default=30)
    sp = sub.add_parser("log-work", help="工时记录（追加工作记录并重算总工时；auto=按类型参考下限）")
    common(sp)
    sp.add_argument("hours", metavar="时长小时|auto|?", help="实际值优先；auto 按类型参考下限；? 待补")
    sp.add_argument("content", metavar="工作内容")
    sp.add_argument("--date", default=None, help="默认今天")
    sp.add_argument("--lawyer", default=None)
    sp.add_argument("--task", default=None, help="关联任务 task_id")
    sp.add_argument("--file", default=None, help="关联文书相对路径")
    sp.add_argument("--type", default=None, choices=list(WORK_FLOORS), help="auto 时的工作类型（缺省从内容推断）")
    sp = sub.add_parser("extract", help="M9-3 文书内容抽取：pdftotext 抓案号/立案日/开庭日/法庭/案由（08/06 目录 PDF）")
    sp.add_argument("case_id", nargs="?", default=None, metavar="案件短码（缺省=全部）")
    sp.add_argument("--field", default=None, help="未来：指定单字段（暂默认全字段）")
    sp.add_argument("--apply", action="store_true", help="采信高置信字段落盘（默认只打印报告）")
    sp = sub.add_parser("scan", help="状态回扫：扫描案件目录 → 推断阶段/立案日/任务进度 → 对比报告")
    sp.add_argument("case_id", nargs="?", default=None, metavar="案件短码（缺省=全部）")
    sp.add_argument("--apply", action="store_true", help="采纳报告中的建议落盘（默认只打印报告）")
    sp = sub.add_parser("backfill-work", help="按已有工作产物（文书/取证/研究）倒推回补工时")
    sp.add_argument("case_id", nargs="?", default=None, metavar="案件短码（缺省=全部）")
    sp.add_argument("--apply", action="store_true", help="真正写盘（默认 dry-run）")
    sp = sub.add_parser("migrate", help="存量迁移（默认 dry-run，--apply 落盘；原文件归档 .legacy）")
    sp.add_argument("case_id", nargs="?", default=None, metavar="案件短码（缺省=全部）")
    sp.add_argument("--apply", action="store_true", help="真正写盘（默认只演练）")
    sp.add_argument("--enrich", default=None, help="补充字段 JSON（@文件路径 或内联），深合并进生成结果")
    sp = sub.add_parser("migrate-null-dates", help="旧空串占位符迁移（默认 dry-run，--apply 落盘）")
    sp.add_argument("case_id", metavar="案件短码")
    sp.add_argument("--apply", action="store_true", help="真正写盘（默认只演练）")

    for name in ("show", "add-task", "set-status", "add-deadline", "add-mailing",
                 "set-mailing", "set-stage", "validate", "set-fields", "log-work"):
        sub.choices[name].add_argument("--actor", default="ai", choices=["user", "ai"],
                                       help="操作者（source=user 行与锁定阶段仅接受 user）")

    args = ap.parse_args()
    if args.cmd == "import-material-task":
        raise SystemExit(cmd_import_summons_task(args.import_root))
    if args.cmd == "complete-task":
        raise SystemExit(cmd_complete_task(args.import_root))
    if args.cmd == "change-hearing":
        raise SystemExit(cmd_change_hearing(args.import_root))
    if args.cmd == "review-hearing-task":
        raise SystemExit(cmd_review_hearing_task(args.import_root))
    if args.cmd == "update-task-details":
        raise SystemExit(cmd_update_task_details(args.import_root))
    if args.cmd == "save-excerpt":
        raise SystemExit(cmd_save_excerpt(args.import_root))
    if args.cmd == "note-excerpt":
        raise SystemExit(cmd_note_excerpt(args.import_root))
    if args.cmd == "save-fact":
        raise SystemExit(cmd_save_fact(args.import_root))
    if args.cmd == "link-fact":
        raise SystemExit(cmd_link_fact(args.import_root))
    if args.cmd == "add-excerpt-task":
        raise SystemExit(cmd_add_excerpt_task(args.import_root))
    root = find_root(args.root)
    table = {"show": cmd_show, "list": cmd_list, "add-task": cmd_add_task,
             "set-status": cmd_set_status, "add-deadline": cmd_add_deadline,
             "add-mailing": cmd_add_mailing, "set-mailing": cmd_set_mailing,
             "set-stage": cmd_set_stage, "validate": cmd_validate, "migrate": cmd_migrate,
             "migrate-null-dates": cmd_migrate_null_dates,
             "set-fields": cmd_set_fields, "render": cmd_render, "report": cmd_report,
             "log-work": cmd_log_work, "backfill-work": cmd_backfill_work, "scan": cmd_scan, "extract": cmd_extract}
    if args.cmd == "list":
        table["list"](root)
    elif args.cmd == "report":
        cmd_report(root, None, args)
    elif args.cmd == "backfill-work":
        cmd_backfill_work(root, args.case_id, args)
    elif args.cmd == "scan":
        cmd_scan(root, args.case_id, args)
    elif args.cmd == "extract":
        cmd_extract(root, args.case_id, args)
    else:
        table[args.cmd](root, args.case_id, args)


if __name__ == "__main__":
    main()
