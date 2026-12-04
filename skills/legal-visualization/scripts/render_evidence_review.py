"""Generate linked chronology, source comparison and review items from local JSON."""

import argparse
from datetime import date
from html import escape
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit


SKILL = Path(__file__).resolve().parents[1]
STATUS = {
    "record": "材料记载",
    "asserted": "一方主张",
    "inferred": "推断",
    "missing": "缺件",
}


def text_field(item, name):
    value = item.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} 须为非空文本")
    return value.strip()


def by_id(items, kind):
    if not isinstance(items, list) or not items:
        raise ValueError(f"{kind} 须有记录")
    result = {}
    for item in items:
        if not isinstance(item, dict):
            raise ValueError(f"{kind} 须为对象数组")
        key = text_field(item, "id")
        if (
            not key.isascii() or not key[0].isalpha()
            or not all(character.isalnum() or character in "-_" for character in key)
            or key in result
        ):
            raise ValueError(f"{kind} ID 无效或重复：{key}")
        result[key] = item
    return result


def validate_date(value):
    if value is None:
        return
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}(-[0-9]{2})?", value):
        raise ValueError("日期须为 YYYY-MM、YYYY-MM-DD 或 null")
    date.fromisoformat(value + "-01" if len(value) == 7 else value)


def source_location(source):
    caption = f'{escape(text_field(source, "id"))} · {escape(text_field(source, "title"))} · {escape(text_field(source, "locator"))}'
    if "href" not in source:
        return caption
    href = text_field(source, "href")
    parsed = urlsplit(href)
    if (parsed.scheme or parsed.netloc or not parsed.path or parsed.path.startswith("/")
            or "\\" in href or any(ord(character) < 32 for character in href)):
        raise ValueError("证据入口须为本地相对链接")
    return f'<a href="{escape(href, quote=True)}">{caption}</a>'


def date_scope(data):
    if "as_of" not in data and "materials_through" not in data:
        return ""
    if any(key not in data for key in ("as_of", "materials_through")):
        raise ValueError("状态基准日和材料截止日须同时提供")
    as_of, cutoff = (text_field(data, key) for key in ("as_of", "materials_through"))
    for value in (as_of, cutoff):
        validate_date(value)
        if len(value) != 10:
            raise ValueError("状态基准日与材料截止日须为 YYYY-MM-DD")
    if date.fromisoformat(as_of) > date.fromisoformat(cutoff):
        raise ValueError("状态基准日须早于或等于材料截止日")
    return f'<p class="record-meta">状态基准日 <time>{as_of}</time> · 材料截止日 <time>{cutoff}</time></p>\n'


def read_views(data):
    sources = by_id(data["sources"], "来源")
    facts = by_id(data["facts"], "事实")
    locations = {key: source_location(source) for key, source in sources.items()}
    dated, undated, comparisons, pending = [], [], [], []
    for key, fact in facts.items():
        title = escape(text_field(fact, "title"))
        track = escape(text_field(fact, "track"))
        target = f'<a href="#fact-{key}">{key} · {title}</a>'
        records = fact["records"]
        if not isinstance(records, list) or not records:
            raise ValueError(f"{key} 须有来源记载")
        entries = []
        for record in records:
            if not isinstance(record, dict):
                raise ValueError(f"{key} 的来源记载须为对象")
            source = text_field(record, "source")
            status = text_field(record, "status")
            statement = escape(text_field(record, "statement"))
            recorded = record.get("date")
            validate_date(recorded)
            if source not in sources or status not in STATUS:
                raise ValueError(f"{key} 的来源编号或状态无效：{source} / {status}")
            if status == "missing":
                if "href" in sources[source] or recorded or not fact.get("review"):
                    raise ValueError(f"{key} 缺件记录须保留待核动作，链接与日期设为空")
            elif "href" not in sources[source]:
                raise ValueError(f"{key} 的已见材料缺少原件入口：{source}")
            date_label = recorded or "日期未明"
            status_label = STATUS[status]
            entries.append(
                f'<li>{statement}<div class="record-meta"><span class="date">{date_label}</span> · '
                f'{status_label} · {locations[source]}</div></li>'
            )
            row = (f'<tr><th scope="row" class="date">{date_label}</th><td>{track}</td>'
                   f'<td>{target}<br><span class="record-meta">{source} · {status_label}</span></td></tr>')
            if recorded:
                dated.append((recorded, row))
            else:
                undated.append(row)
        note = ""
        if "review" in fact:
            action = escape(text_field(fact, "review"))
            note = f'<p class="review-note">待核 · {action}</p>'
            pending.append(f'<li>{target} · {action}</li>')
        comparisons.append(
            f'<article id="fact-{key}" tabindex="-1"><h3>{key} · {title}</h3>'
            f'<ul class="observations">{"".join(entries)}</ul>{note}</article>'
        )
    timeline = "".join(row for _, row in sorted(dated, key=lambda item: item[0]))
    return timeline + "".join(undated), "".join(comparisons), "".join(pending)


def render(data, fragment=False):
    if not isinstance(data, dict):
        raise ValueError("输入须为 JSON 对象")
    title = escape(text_field(data, "title"))
    scope = date_scope(data)
    timeline, comparisons, pending = read_views(data)
    palette = json.loads((SKILL / "config/visual-role-registry.json").read_text(encoding="utf-8"))
    colors = palette["themes"]["lawyer_workpaper"]["categories"]
    tokens = (
        f'--review-ink:{colors["procedure"]["fontColor"]};'
        f'--review-accent:{colors["party"]["strokeColor"]};'
        f'--review-line:{colors["container"]["strokeColor"]};'
        f'--review-surface:{colors["container"]["fillColor"]};'
        f'--review-attention:{colors["finance"]["strokeColor"]}'
    )
    css = (SKILL / "assets/evidence-review.css").read_text(encoding="utf-8")
    pending_list = f"<ul>{pending}</ul>" if pending else "<p>底稿未列待核项。</p>"
    content = f"""<div class="evidence-review" style="{tokens}">
{scope}<nav aria-label="阅卷视图"><a href="#fact-timeline">时间线</a>
<a href="#fact-comparison">各份记载</a><a href="#fact-review">待核</a></nav>
<section id="fact-timeline" aria-labelledby="fact-timeline-title">
<h2 id="fact-timeline-title">时间线</h2>
<p>按各份记载的日期与精度排序。同一事实可能出现多次，日期未明的记载列在末尾。</p>
<table class="fact-timeline"><thead><tr><th scope="col">记载日期</th><th scope="col">线索</th>
<th scope="col">事实及状态</th></tr></thead><tbody>{timeline}</tbody></table>
</section>
<section id="fact-comparison" aria-labelledby="fact-comparison-title">
<h2 id="fact-comparison-title">各份记载</h2>
{comparisons}
</section>
<section id="fact-review" aria-labelledby="fact-review-title">
<h2 id="fact-review-title">待核</h2>
{pending_list}
</section>
</div>
"""
    if fragment:
        return f"<style>\n{css}</style>\n{content}"
    return f"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
@page {{ size: A4; margin: 14mm; }}
body {{ color: #172033; background: #fff; font-family: system-ui, sans-serif;
  max-width: 60rem; margin: 0 auto; padding: 1.2rem clamp(1rem, 4vw, 2.5rem); }}
@media print {{ body {{ padding: 0; }} }}
{css}</style>
<main><h1>{title}</h1>
{content}</main>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fragment", action="store_true")
    args = parser.parse_args()
    try:
        if args.output.suffix.lower() != ".html" or args.input.resolve() == args.output.resolve():
            raise ValueError("请指定独立的 .html 输出路径")
        data = json.loads(args.input.read_text(encoding="utf-8"))
        content = render(data, args.fragment)
        args.output.write_text(content, encoding="utf-8")
    except (KeyError, TypeError, ValueError, OSError) as error:
        print(f"无法生成阅卷视图：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
