#!/usr/bin/env python3
"""generate-release-notes.py — 从 README 自动生成结构化的 GitHub Release Notes

设计:通用模板 + 项目级个性化配置(从 projects.yaml 读)

用法:
  python3 generate-release-notes.py <repo> <tag> [project_key] [top_n] [readme] [output]

参数:
  repo         owner/repo(如 cat-xierluo/legal-skills)
  tag          本次 release 的 tag
  project_key  projects.yaml 里的项目 key(用于读 notes: 个性化配置);省略则用纯默认
  top_n        提取最近更新的子项目数量(默认 5)
  readme_path  README 路径(默认 ./README.md)
  output_path  输出文件路径(默认 .release-notes.md,gitignored)

个性化配置(在 projects.yaml 项目的 `notes:` 字段下):
  project_label:    标题用名(默认用 repo 最后一段)
  intro_template:   简介模板,支持 {total} {label} 占位符
  recent:
    source_marker:  README 里的章节标题(默认 "🆕 最近更新的 Skill")
    top_n:          默认 5
  install:
    single_label:   "下载某个 skill" / "下载某个 package" 等子项目单元名
    full_clone_prompt: 整仓克隆的 Agent 提示词模板,支持 {repo} {label}
    single_note:    单 zip 下载说明模板,支持 {label} 占位符

行为:
  1. 从 projects.yaml 读项目级 notes: 配置(如有)
  2. 从 README 提取最近更新表格(按 source_marker 定位)
  3. 确定本版数量:OUTPUT_DIR(默认 pack-skills/)下的 zip 数 >
     README badge(Skills-<数字>)> 最近更新条数(兜底);套件 zip(suite-* 前缀)
     单独计数为 {suites},不混入 skill 总数 {total}
  4. 清点 EXPERT_SUITES_ROOT(默认 expert-suites/)下各套件的 README/CHANGELOG,
     渲染「专家套件」清单节(目录缺失时整节省略,向后兼容无套件项目)
  5. 拼装结构化 release notes;若 OUTPUT_DIR 下存在本次构建的 zip,则在
     最近更新表和专家套件表中附上对应的 Release 下载链接

依赖:仅 Python 3 标准库(解析 YAML 用内置正则简化,如需完整 YAML 可加 PyYAML)。
"""
import os
import re
import subprocess
import sys
from pathlib import Path


def _parse_scalar(s: str):
    """解析标量值:去引号、试转 int"""
    s = s.strip().strip('"').strip("'")
    try:
        return int(s)
    except ValueError:
        return s


def _parse_yaml_block(text: str, start_key: str, parent_indent: int) -> dict:
    """从 text 中提取 key: 后的 block(支持 1 层嵌套)

    例如对 start_key="notes", parent_indent=2:
      找以 `  notes:` 开头(2 缩进)的行
      解析其下属所有内容(直到缩进回到 <= 2 或遇到下一个 2 缩进的同级 key)
    返回:key → value/scalar 或 key → {subkey: ...}

    支持的语法:
      key: value          → 标量
      key:                → 嵌套 dict 开始
        subkey: value
        subkey:
          deeper: ...      (不支持,忽略)
    """
    lines = text.split("\n")
    n = len(lines)

    # 1) 找到 start_key 起始行
    start_idx = -1
    start_line_indent = -1
    for i, line in enumerate(lines):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        content = line.lstrip()
        if indent == parent_indent and content == f"{start_key}:":
            start_idx = i
            start_line_indent = indent
            break

    if start_idx == -1:
        return {}

    # 2) 从下一行开始解析,直到缩进 <= start_line_indent
    block_indent = start_line_indent + 2  # 直接子字段的缩进
    result: dict = {}
    current_subkey: str | None = None
    current_subkey_indent: int = -1

    for i in range(start_idx + 1, len(lines)):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        content = line.lstrip()

        # 缩进回到父级或更浅 → block 结束
        if indent <= start_line_indent:
            break

        # 缩进等于 block_indent(直接子字段)
        if indent == block_indent:
            if ":" not in content:
                continue
            key, _, value = content.partition(":")
            key = key.strip()
            value = value.strip()
            if value:  # key: value(标量)
                result[key] = _parse_scalar(value)
                current_subkey = None
            else:  # key: (嵌套 dict 起始)
                current_subkey = key
                result[key] = {}
                current_subkey_indent = indent
        # 缩进更深 → 是 current_subkey 的子字段
        elif current_subkey and indent == current_subkey_indent + 2:
            if ":" not in content:
                continue
            key, _, value = content.partition(":")
            key = key.strip()
            value = value.strip()
            if value:
                if not isinstance(result.get(current_subkey), dict):
                    result[current_subkey] = {}
                result[current_subkey][key] = _parse_scalar(value)
        # 缩进更深但不是 current_subkey 的子字段 → 忽略
        # 缩进比 block_indent 浅但 > start_line_indent → 不应出现,忽略

    return result


def load_project_notes(projects_yaml: Path, project_key: str) -> dict:
    """从 projects.yaml 读指定 project_key 的 notes: 配置

    返回该项目的 notes 字段(dict),未找到返回空 dict。
    """
    if not projects_yaml.is_file():
        return {}

    text = projects_yaml.read_text()
    # 1) 找到 project_key 顶层块(缩进 0)
    project_block = _parse_yaml_block(text, project_key, parent_indent=0)
    if not project_block:
        return {}

    # 2) project_block 是个 dict,从中取 notes 子字段
    # 但 _parse_yaml_block 不会返回嵌套结构(它只解析一层嵌套),
    # 所以我们重新调用 _parse_yaml_block 解析 notes: 这一层
    # 找到 project_key 块的文本范围
    lines = text.split("\n")
    start = -1
    start_indent = -1
    for i, line in enumerate(lines):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        content = line.lstrip()
        if indent == 0 and content == f"{project_key}:":
            start = i
            start_indent = 0
            break
    if start == -1:
        return {}

    # 提取 project_key 块文本
    end = len(lines)
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if indent == 0:
            end = i
            break
    block_text = "\n".join(lines[start:end])

    # 解析 notes: 子块(在 project_key 块内,缩进 2)
    return _parse_yaml_block(block_text, "notes", parent_indent=2)


def extract_recent_updates(readme_text: str, source_marker: str = "🆕 最近更新的 Skill",
                            top_n: int = 5) -> list[dict]:
    """从 README 的指定章节表格提取 top_n 条"""
    # 转义 marker 用于正则(emoji 等特殊字符需要处理)
    escaped = re.escape(source_marker)
    m = re.search(
        rf"{escaped}.*?\n(.*?)(?=</details>|## )",
        readme_text, re.DOTALL,
    )
    if not m:
        return []
    table = m.group(1)

    rows = []
    for line in table.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        # 跳过分隔行(---|---)和表头行
        if re.match(r"^\|[\s\-|:]+\|$", line):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 5:
            continue
        date, kind, skill_cell, version, summary = cells[:5]
        # 跳过表头(列名 "日期"/"Skill" 出现)
        if date == "日期" or skill_cell == "Skill":
            continue
        # 提取 skill 名称(去掉 [name](path) 格式的链接)
        skill_match = re.search(r"\[([^\]]+)\]\(([^)]+)\)", skill_cell)
        if skill_match:
            skill, skill_path = skill_match.group(1), skill_match.group(2)
        else:
            skill, skill_path = skill_cell, ""
        # 版本列可能已带下载链接(README 回写后),拆出版本号与链接
        version_match = re.search(r"\[([^\]]+)\]\(([^)]+)\)", version)
        version_text = version_match.group(1) if version_match else version
        # 只保留版本号(去掉"（源码）"等说明),用于与本次产物精确比对
        number_match = re.search(r"v?\d+\.\d+\.\d+", version_text)
        version_number = number_match.group(0) if number_match else ""
        rows.append({
            "date": date,
            "kind": kind,
            "skill": skill,
            "skill_path": skill_path,
            "version": version_text,
            "version_number": version_number,
            "summary": summary,
        })
    return rows[:top_n]


def extract_skill_count(readme_text: str) -> int:
    """从 README 的 badge 提取 skill 总数"""
    m = re.search(r"Skills-(\d+)", readme_text)
    return int(m.group(1)) if m else 0


def count_built_zips(output_dir: Path) -> tuple[int, int]:
    """数构建产物目录下的 zip 数量,按 suite- 前缀拆分为 (skill 数, 套件数)

    release.yml 中 build-zips.sh / build-suite-zips.sh 先于本脚本执行,
    pack-skills/ 必然存在;本地单独运行(无产物)时返回 (0, 0),
    由调用方回退到 README badge / expert-suites 目录清点。
    套件 ZIP(suite-<id>-<semver>.zip)不是 skill,绝不能混入 skill 总数。
    """
    if not output_dir.is_dir():
        return 0, 0
    skills = suites = 0
    for p in output_dir.iterdir():
        if not (p.is_file() and p.suffix == ".zip"):
            continue
        if p.name.startswith("suite-"):
            suites += 1
        else:
            skills += 1
    return skills, suites


def collect_built_assets(pack_dir: Path) -> dict[str, str]:
    """把 OUTPUT_DIR 下的 zip 名映射为 slug -> 文件名(如 lawyer-ip-draft -> lawyer-ip-draft-0.3.1.zip)。

    套件 zip 以 suite- 前缀区分,映射键为 suite-<id>。只认本次构建产物,
    不用 releases/latest 占位,避免 notes 声明一个并不存在的资产。
    """
    assets: dict[str, str] = {}
    if not pack_dir.is_dir():
        return assets
    for path in pack_dir.iterdir():
        if not path.is_file() or path.suffix != ".zip":
            continue
        stem = path.stem
        m = re.fullmatch(r"(.+)-(\d+\.\d+\.\d+)", stem)
        if m:
            assets[m.group(1)] = path.name
    return assets


def asset_version(asset: str) -> str:
    m = re.search(r"-(\d+\.\d+\.\d+)\.zip$", asset)
    return m.group(1) if m else ""


def release_download(repo: str, tag: str, asset: str) -> str:
    return f"https://github.com/{repo}/releases/download/{tag}/{asset}"


def collect_expert_suites(suites_root: Path) -> list[dict]:
    """清点 expert-suites/<id>/ 下各套件的展示信息

    每个套件返回 {id, title, summary, version, members}:
      - title/summary 取自 README.md 的首个 # 标题与其后第一段(blockquote 优先)
      - version 取自 CHANGELOG.md 头部 semver(与 build-suite-zips.sh 同款格式)
      - members 为 skills/ 下成员条目数(符号链接即成员)
    目录缺失或单个套件解析失败时跳过,不阻断 notes 生成。
    """
    if not suites_root.is_dir():
        return []
    suites: list[dict] = []
    for suite_dir in sorted(suites_root.iterdir()):
        if not suite_dir.is_dir():
            continue
        readme = suite_dir / "README.md"
        changelog = suite_dir / "CHANGELOG.md"
        if not (readme.is_file() and changelog.is_file()):
            continue
        text = readme.read_text()
        title, summary, version = "", "", ""
        for line in text.splitlines():
            if not title and line.startswith("# "):
                title = line[2:].strip()
                continue
            if not title:
                continue
            stripped = line.strip()
            # 跳过空行、标题、表格、列表;跳过纯链接行(README 首个 blockquote
            # 通常是"下载完整专家套件"链接,不是定位描述)
            if not stripped or stripped.startswith(("#", "|", "-", "1.", "2.")):
                continue
            content = stripped.lstrip("> ").strip()
            if content.startswith(("[", "![", "<")):
                continue
            # 跳过套件页顶部的发布状态占位行(如"整套源码 v0.1.0 待发布"),
            # 它不是套件定位描述
            if re.match(r"整套源码 v\d+\.\d+\.\d+", content):
                continue
            summary = content
            break
        m = re.search(r"## \[?v?([0-9]+\.[0-9]+\.[0-9]+)\]?", changelog.read_text())
        if m:
            version = m.group(1)
        members = sum(
            1 for p in (suite_dir / "skills").iterdir()
        ) if (suite_dir / "skills").is_dir() else 0
        suites.append({
            "id": suite_dir.name,
            "title": title or suite_dir.name,
            "summary": summary,
            "version": version,
            "members": members,
        })
    return suites


def render_body(
    repo: str,
    tag: str,
    recent: list[dict],
    skill_count: int,
    notes_cfg: dict | None = None,
    suites: list[dict] | None = None,
    assets: dict[str, str] | None = None,
) -> str:
    """生成 release notes 主体。

    notes_cfg(从 projects.yaml 读的项目 notes 块):
      - project_label: 标题用名
      - intro_template: 简介模板(支持 {total} {suites} {label} 占位符)
      - recent.source_marker: 表格章节标题
      - recent.top_n: 数量
      - install.single_label: "skill"/"package" 等
      - install.full_clone_prompt: 整仓克隆提示词模板
      - install.single_note: 单 zip 说明
    suites(collect_expert_suites 的结果,可选):非空时渲染「专家套件」清单节。
    """
    notes_cfg = notes_cfg or {}
    n = len(recent)
    total = skill_count or n
    suites = suites or []
    assets = assets or {}
    label = notes_cfg.get("project_label") or repo.split("/")[-1]

    def linked(label_text: str, slug: str) -> str:
        asset = assets.get(slug)
        if asset:
            return f"[{label_text}]({release_download(repo, tag, asset)})"
        return label_text

    # 简介(支持项目级模板覆盖)
    install_cfg = notes_cfg.get("install", {}) if isinstance(notes_cfg.get("install"), dict) else {}
    single_label = install_cfg.get("single_label", "子项目")
    intro_template = notes_cfg.get("intro_template")
    if intro_template:
        # 用 .format() 而非 f-string,因为模板里可能含 {total} {label} 等占位符
        try:
            intro = intro_template.format(total=total, suites=len(suites), label=label)
        except KeyError:
            intro = intro_template  # 模板含未知占位符时,原样使用
    else:
        intro = f"本版包含 **{total} 个** {single_label}的最新 zip。"

    lines: list[str] = []
    lines.append(f"## {label} 本次发布（{tag}）")
    lines.append("")
    lines.append(intro)
    lines.append("")

    if recent:
        lines.append(f"## 最近更新要点（最近 {n} 项）")
        lines.append("")
        lines.append("| 日期 | 子项目 | 版本 | 更新要点 |")
        lines.append("|------|-------|------|---------|")
        for r in recent:
            summary = r["summary"]
            if len(summary) > 80:
                summary = summary[:77] + "..."
            # 最近更新行可能指向单 Skill 或专家套件;按实际构建产物决定是否可下载
            suite_match = re.search(r"expert-suites/([a-z0-9-]+)/?", r.get("skill_path", ""))
            if suite_match:
                slug = f"suite-{suite_match.group(1)}"
                version_text = r["version"].replace("（源码）", "")
            else:
                slug = r.get("skill_path", "").rstrip("/").rsplit("/", 1)[-1] or r["skill"]
                version_text = r["version"].replace("（源码）", "")
            # 历史更新行(旧版本)不指向本次产物,避免"文字 v2.18.6、链接 2.18.8"
            downloadable = slug in assets and (
                not r.get("version_number")
                or asset_version(assets[slug]) == r["version_number"].lstrip("v")
            )
            skill_cell = linked(f"**{r['skill']}**", slug) if downloadable else f"**{r['skill']}**"
            version_cell = linked(version_text, slug) if downloadable else version_text
            # 本次已发布该版本时,README 里的"源码待发布"说明在 Release 正文中已过时
            if downloadable:
                summary = re.sub(r"[；;，,]?\s*源码待发布\s*[。.]?\s*$", "", summary)
            lines.append(
                f"| {r['date']} | {skill_cell} | {version_cell} | {summary} |"
            )
        lines.append("")

    # 专家套件清单(仅当 expert-suites/ 存在且可解析时渲染)
    if suites:
        lines.append(f"## 专家套件（{len(suites)} 个）")
        lines.append("")
        lines.append(
            f"场景化套件把协同工作的 Skill 打包为一套 ZIP"
            f"(`suite-<id>-<semver>.zip`),同一 Skill 可被多个套件复用:"
        )
        lines.append("")
        lines.append("| 套件 | 版本 | 收录 | 定位 |")
        lines.append("|------|------|------|------|")
        for s in suites:
            summary = s["summary"]
            if len(summary) > 70:
                summary = summary[:67] + "..."
            suite_cell = linked(f"**{s['id']}**", f"suite-{s['id']}")
            version_cell = linked(s["version"], f"suite-{s['id']}") if s["version"] else s["version"]
            lines.append(
                f"| {suite_cell} | {version_cell} | {s['members']} 个 Skill | {summary} |"
            )
        lines.append("")

    # 安装方法(支持项目级模板)
    lines.append("## 安装方法")
    lines.append("")
    lines.append(f"### 整仓克隆（适合开发）")
    lines.append("")
    lines.append("将以下内容复制到你的 Agent 平台：")
    lines.append("")
    prompt = install_cfg.get("full_clone_prompt")
    if prompt:
        # 支持 {repo} {repo_url} {label} 占位符
        prompt = prompt.format(repo=repo, repo_url=f"https://github.com/{repo}", label=label)
    else:
        prompt = f"请帮我从 GitHub 安装：https://github.com/{repo}"
    lines.append(f"> {prompt}")
    lines.append("")

    lines.append(f"### 单独下载某个 {single_label}（推荐，无需 Git）")
    lines.append("")
    lines.append(
        f"1. 进入 [GitHub Releases](https://github.com/{repo}/releases/tag/{tag})"
    )
    lines.append("2. 在下方 Assets 中找到需要的 zip，点击下载")
    note = install_cfg.get("single_note") or f"3. 解压后直接得到 `<name>/` 文件夹，复制到 Agent 的目标目录即可"
    lines.append(note)
    lines.append("")
    lines.append(
        f"**下载链接规则**:`releases/latest/download/<name>-<semver>.zip` "
        "会始终指向最新 release 的对应 zip，无需手动查找版本号。"
    )
    lines.append("")

    lines.append("---")
    lines.append("")
    lines.append(
        f"📖 完整列表与说明:https://github.com/{repo}/blob/{tag}/README.md"
    )

    return "\n".join(lines) + "\n"


def main() -> int:
    if len(sys.argv) < 3:
        print(
            "用法:python3 generate-release-notes.py <owner/repo> <tag> [project_key] [top_n] [readme] [output]",
            file=sys.stderr,
        )
        return 1

    repo = sys.argv[1]
    tag = sys.argv[2]
    project_key = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] else ""
    top_n_override = int(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] else None
    readme_path = Path(sys.argv[5]) if len(sys.argv) > 5 else Path("README.md")
    output_path = Path(sys.argv[6]) if len(sys.argv) > 6 else Path(".release-notes.md")

    if not readme_path.is_file():
        print(f"ERROR: README 不存在:{readme_path}", file=sys.stderr)
        return 1

    # 加载项目 notes 配置
    notes_cfg: dict = {}
    if project_key:
        projects_yaml = Path(os.environ.get("PROJECTS_YAML", "skills/release-workflow/config/projects.yaml"))
        notes_cfg = load_project_notes(projects_yaml, project_key)

    top_n = top_n_override or notes_cfg.get("recent", {}).get("top_n", 5)
    recent_cfg = notes_cfg.get("recent", {}) if isinstance(notes_cfg.get("recent"), dict) else {}
    source_marker = recent_cfg.get("source_marker", "🆕 最近更新的 Skill")

    readme_text = readme_path.read_text()
    recent = extract_recent_updates(readme_text, source_marker, top_n)
    # 总数取值优先级:构建产物 zip 数(准确)> README badge(历史路径)> recent 条数(兜底)。
    # 不能直接用 recent 条数——top_n 截断后远小于实际发布数
    # (v2026.09.21 曾因此把 64 个 skill 误写成 5 个)。
    # 套件 zip(suite-* 前缀)单列,不混入 skill 总数。
    pack_dir = Path(os.environ.get("OUTPUT_DIR", "pack-skills"))
    built_skills, built_suites = count_built_zips(pack_dir)
    assets = collect_built_assets(pack_dir)
    skill_count = built_skills or extract_skill_count(readme_text)
    suites_root = Path(os.environ.get("EXPERT_SUITES_ROOT", "expert-suites"))
    suites = collect_expert_suites(suites_root)
    # 套件数以 expert-suites/ 目录清点为准(README+符号链接是仓库真值,与清单节/模板自洽);
    # 产物数仅作一致性告警,不覆盖——两数不等说明构建与目录状态异常,应人工介入
    if built_suites and built_suites != len(suites):
        print(
            f"WARN: 套件产物数({built_suites})与 expert-suites/ 清点数({len(suites)})不一致,"
            "请核查构建是否完整",
            file=sys.stderr,
        )
    body = render_body(repo, tag, recent, skill_count, notes_cfg, suites, assets)

    output_path.write_text(body)
    label = notes_cfg.get("project_label") or repo.split("/")[-1]
    print(
        f"✅ release notes 已生成:{output_path} "
        f"(本版共 {skill_count or len(recent)} 个 skill + {len(suites)} 个专家套件, "
        f"top {len(recent)} 条最近更新, project={project_key or '(default)'} {label})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
