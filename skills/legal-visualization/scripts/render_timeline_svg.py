"""Render a deterministic litigation timeline SVG from a small semantic JSON.

The model writes only dates, verbatim labels and one optional emphasis. All
positions, sizes, wrapping and collision avoidance are computed here, so the
same JSON always renders the same figure.

This is an optional quality-floor path for timelines with precise dates. It
does not replace the VizSpec / draw.io path used for formal, editable legal
exhibits, and it does not carry role colours or epistemic statuses.
"""

import argparse
from datetime import date
import json
from pathlib import Path
import sys
from xml.sax.saxutils import escape


REGISTRY = Path(__file__).resolve().parents[1] / "config/visual-role-registry.json"
WIDTH = 958
MARGIN = 56
DRAW_WIDTH = WIDTH - MARGIN * 2
CARD_WIDTH = 214
CARD_PADDING = 14
BODY_SIZE = 15
DATE_SIZE = 14
LINE_HEIGHT = 22
AXIS_Y = 372
TITLE_Y = 56
CONTENT_TOP = 120


class TimelineError(ValueError):
    pass


def parse_date(value, field):
    if not isinstance(value, str):
        raise TimelineError(f"{field} 必须是 YYYY-MM-DD 日期")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise TimelineError(f"{field} 不是有效日期：{value}") from error


def char_width(char):
    return 1.0 if ord(char) > 0x2E7F else 0.56


NO_START = "，。、；：！？）】》」』…"
NO_END = "（【《「『"


def wrap_text(value, max_width, font_size):
    """Greedy CJK-aware wrapping with basic kinsoku rules."""
    lines = []
    current = ""
    current_width = 0.0
    for char in value:
        width = char_width(char) * font_size
        if current and current_width + width > max_width:
            if char in NO_START:
                current += char
                lines.append(current)
                current, current_width = "", 0.0
                continue
            if current and current[-1] in NO_END:
                moved = current[-1]
                current = current[:-1]
                lines.append(current)
                current, current_width = moved, char_width(moved) * font_size
            else:
                lines.append(current)
                current, current_width = "", 0.0
        current += char
        current_width += width
    if current:
        lines.append(current)
    return lines or [""]


def text_width(value, font_size):
    return sum(char_width(char) for char in value) * font_size


def format_date(value):
    return f"{value.year}年{value.month}月{value.day}日"


def unique_ids(items, kind):
    seen = set()
    for item in items:
        item_id = item.get("id")
        if not isinstance(item_id, str) or not item_id.strip():
            raise TimelineError(f"{kind} 的 id 必填")
        if item_id in seen:
            raise TimelineError(f"{kind} 的 id 重复：{item_id}")
        seen.add(item_id)
    return seen


def load(data):
    if not isinstance(data, dict):
        raise TimelineError("输入必须是 JSON 对象")
    if data.get("type") != "timeline":
        raise TimelineError("type 必须是 timeline")
    mode = data.get("mode")
    if mode not in ("dated", "gantt"):
        raise TimelineError("mode 必须是 dated 或 gantt")
    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        raise TimelineError("title 必填")
    events = data.get("events") or []
    periods = data.get("periods") or []
    if not isinstance(events, list) or not isinstance(periods, list):
        raise TimelineError("events 与 periods 必须是数组")
    event_ids = unique_ids(events, "event")
    period_ids = unique_ids(periods, "period")
    if event_ids & period_ids:
        raise TimelineError("event 与 period 的 id 不得重复")
    emphasis = data.get("emphasis")
    if emphasis is not None and emphasis not in event_ids | period_ids:
        raise TimelineError(f"emphasis 指向不存在的对象：{emphasis}")
    if mode == "dated" and not events:
        raise TimelineError("dated 模式至少需要一个 event")
    if mode == "dated" and periods:
        raise TimelineError("dated 模式不承载 periods；期间请用 gantt")
    if mode == "gantt" and not periods:
        raise TimelineError("gantt 模式至少需要一个 period")
    for event in events:
        parse_date(event.get("date"), f"event {event.get('id')} 的 date")
        if not isinstance(event.get("text"), str) or not event["text"].strip():
            raise TimelineError(f"event {event.get('id')} 的 text 必填")
        for field in ("date_text", "note"):
            if event.get(field) is not None and not isinstance(event[field], str):
                raise TimelineError(f"event {event.get('id')} 的 {field} 必须是文字")
    for period in periods:
        start = parse_date(period.get("start"), f"period {period.get('id')} 的 start")
        end = parse_date(period.get("end"), f"period {period.get('id')} 的 end")
        if start > end:
            raise TimelineError(f"period {period.get('id')} 的 start 晚于 end")
        if not isinstance(period.get("label"), str) or not period["label"].strip():
            raise TimelineError(f"period {period.get('id')} 的 label 必填")
        if period.get("note") is not None and not isinstance(period["note"], str):
            raise TimelineError(f"period {period.get('id')} 的 note 必须是文字")
    return {
        "mode": mode,
        "title": title.strip(),
        "subtitle": (data.get("subtitle") or "").strip(),
        "source": (data.get("source") or "").strip(),
        "emphasis": emphasis,
        "events": sorted(events, key=lambda item: (item["date"], item["id"])),
        "periods": sorted(periods, key=lambda item: (item["start"], item["id"])),
        "theme": data.get("theme", "formal_neutral"),
        "canvas": data.get("canvas", "paper"),
    }


def palette(registry, canvas, monochrome):
    visual = registry.get("visual_language", {})
    color = dict(visual.get("color", {}))
    color.setdefault("paper", "#FFFFFF")
    color.setdefault("canvas", "#F3F4F4")
    color.setdefault("ink", "#1F2933")
    color.setdefault("secondary", "#5B6670")
    color.setdefault("rule", "#C3C9D2")
    color.setdefault("container", "#D6DAE0")
    color.setdefault("surface", "#F3F4F6")
    color.setdefault("accent", "#215D55")
    color.setdefault("on_accent", "#FFFFFF")
    if canvas == "canvas":
        color["paper"] = color["canvas"]
    if monochrome:
        color["ink"] = "#111111"
        color["secondary"] = "#111111"
        color["rule"] = "#111111"
        color["container"] = "#111111"
        color["surface"] = "#FFFFFF"
        color["accent"] = "#111111"
        color["on_accent"] = "#FFFFFF"
    return color


def text_node(value, x, y, size, fill, weight=400, anchor="start"):
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
        f'text-anchor="{anchor}" fill="{fill}">{escape(value)}</text>'
    )


def card_rect(x, y, width, height, fill, stroke, rx):
    return (
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{width:.1f}" height="{height:.1f}" '
        f'rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>'
    )


def place_card(event, x_center, axis_y, occupied, color, emphasized, prefer_below=False):
    date_text = event.get("date_text") or format_date(parse_date(event["date"], "date"))
    body_lines = wrap_text(event["text"], CARD_WIDTH - CARD_PADDING * 2, BODY_SIZE)
    note = event.get("note")
    note_lines = wrap_text(note, CARD_WIDTH - CARD_PADDING * 2, DATE_SIZE) if note else []
    height = CARD_PADDING * 2 + DATE_SIZE + 6 + len(body_lines) * LINE_HEIGHT
    if note_lines:
        height += 4 + len(note_lines) * (DATE_SIZE + 6)
    x = min(max(x_center - CARD_WIDTH / 2, MARGIN), WIDTH - MARGIN - CARD_WIDTH)
    candidates = []
    for side in ("above", "below"):
        for level in range(len(occupied[side]) + 1):
            if side == "above":
                y = axis_y - 34 - height - level * (height + 14)
            else:
                y = axis_y + 44 + level * (height + 14)
            rect = (x, y, x + CARD_WIDTH, y + height)
            if all(not overlap(rect, other) for other in occupied[side]):
                candidates.append((level, side, y, rect))
                break
    if not candidates:
        raise TimelineError(f"事件 {event.get('id')} 无法在画布内排布，请拆图或缩短文字")
    preferred = "below" if prefer_below else "above"
    candidates.sort(key=lambda item: (item[0], 0 if item[1] == preferred else 1))
    _level, side, y, rect = candidates[0]
    occupied[side].append(rect)
    return x, y, height, side, body_lines, note_lines, date_text


def overlap(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def year_ticks(dates):
    min_date, max_date = min(dates), max(dates)
    ticks = []
    for year in sorted({value.year for value in dates}):
        january = date(year, 1, 1)
        if min_date <= january <= max_date:
            ticks.append((january, str(year)))
        elif year == min_date.year and min_date > january:
            ticks.append((min_date, str(year)))
    return ticks


def render_dated(data, color, monochrome):
    events = data["events"]
    dates = [parse_date(event["date"], "date") for event in events]
    min_date, max_date = min(dates), max(dates)
    span = (max_date - min_date).days or 1
    pad = 40
    usable = DRAW_WIDTH - pad * 2

    def x_of(value):
        return MARGIN + pad + (value - min_date).days / span * usable

    body = []
    body.append(text_node(data["title"], WIDTH / 2, TITLE_Y, 30, color["ink"], 700, "middle"))
    if data["subtitle"]:
        body.append(text_node(data["subtitle"], WIDTH / 2, TITLE_Y + 24, 14, color["secondary"], 400, "middle"))
    body.append(
        f'<rect x="{MARGIN}" y="{AXIS_Y - 5}" width="{DRAW_WIDTH}" height="10" '
        f'fill="{color["rule"]}" stroke="none"/>'
    )
    for tick, tick_label in year_ticks(dates):
        x = x_of(tick)
        body.append(f'<path d="M{x:.1f} {AXIS_Y - 5}V{AXIS_Y + 15}" stroke="{color["container"]}" stroke-width="1.5"/>')
        body.append(text_node(tick_label, x, AXIS_Y + 32, 13, color["secondary"], 500, "middle"))
    occupied = {"above": [], "below": []}
    descriptions = []
    for index, event in enumerate(events):
        value = parse_date(event["date"], "date")
        x = x_of(value)
        emphasized = data["emphasis"] == event["id"]
        x_card, y_card, height, side, body_lines, note_lines, date_text = place_card(
            event, x, AXIS_Y, occupied, color, emphasized, prefer_below=index % 2 == 1
        )
        marker_fill = color["accent"] if emphasized and not monochrome else color["paper"]
        marker_stroke = color["accent"] if emphasized and not monochrome else color["ink"]
        body.append(
            f'<circle cx="{x:.1f}" cy="{AXIS_Y}" r="6" fill="{marker_fill}" '
            f'stroke="{marker_stroke}" stroke-width="2"/>'
        )
        stem_end = y_card + height if side == "above" else y_card
        body.append(
            f'<path d="M{x:.1f} {AXIS_Y}V{stem_end:.1f}" stroke="{color["rule"]}" stroke-width="2"/>'
        )
        card_fill = color["accent"] if emphasized and not monochrome else color["paper"]
        card_stroke = color["accent"] if emphasized and not monochrome else color["container"]
        body.extend(
            [
                f'<g data-role="event" data-id="{escape(event["id"])}">',
                card_rect(x_card, y_card, CARD_WIDTH, height, card_fill, card_stroke, 10),
                text_node(date_text, x_card + CARD_PADDING, y_card + CARD_PADDING + DATE_SIZE,
                          DATE_SIZE, color["on_accent"] if emphasized and not monochrome else color["secondary"]),
            ]
        )
        body_y = y_card + CARD_PADDING + DATE_SIZE + 6 + BODY_SIZE
        for line in body_lines:
            body.append(text_node(line, x_card + CARD_PADDING, body_y, BODY_SIZE,
                                  color["on_accent"] if emphasized and not monochrome else color["ink"],
                                  600 if emphasized and not monochrome else 500))
            body_y += LINE_HEIGHT
        if note_lines:
            body_y += 4
            for line in note_lines:
                body.append(text_node(line, x_card + CARD_PADDING, body_y, DATE_SIZE,
                                      color["on_accent"] if emphasized and not monochrome else color["secondary"]))
                body_y += DATE_SIZE + 6
        body.append("</g>")
        descriptions.append(f'{date_text}，{event["text"]}')
    bottoms = [rect[3] for rects in occupied.values() for rect in rects]
    source_y = max(AXIS_Y + 62, max(bottoms) + 24 if bottoms else 0)
    if data["source"]:
        body.append(text_node(data["source"], MARGIN, source_y, 12, color["secondary"]))
    height = source_y + 24
    return body, height, descriptions


def render_gantt(data, color, monochrome):
    periods = data["periods"]
    events = data["events"]
    dates = []
    for period in periods:
        dates.append(parse_date(period["start"], "start"))
        dates.append(parse_date(period["end"], "end"))
    for event in events:
        dates.append(parse_date(event["date"], "date"))
    min_date, max_date = min(dates), max(dates)
    span = (max_date - min_date).days or 1
    label_width = 190
    axis_left = MARGIN + label_width
    axis_right = WIDTH - MARGIN
    usable = axis_right - axis_left

    def x_of(value):
        return axis_left + (value - min_date).days / span * usable

    body = []
    body.append(text_node(data["title"], WIDTH / 2, TITLE_Y, 30, color["ink"], 700, "middle"))
    if data["subtitle"]:
        body.append(text_node(data["subtitle"], WIDTH / 2, TITLE_Y + 24, 14, color["secondary"], 400, "middle"))
    axis_y = 170
    body.append(
        f'<rect x="{axis_left}" y="{axis_y - 5}" width="{usable}" height="10" '
        f'fill="{color["rule"]}" stroke="none"/>'
    )
    for tick, tick_label in year_ticks(dates):
        x = x_of(tick)
        body.append(f'<path d="M{x:.1f} {axis_y - 5}V{axis_y + 15}" stroke="{color["container"]}" stroke-width="1.5"/>')
        body.append(text_node(tick_label, x, axis_y - 16, 13, color["secondary"], 500, "middle"))
    descriptions = []
    row_height = 48
    bar_height = 26
    top = axis_y + 46
    for index, period in enumerate(periods):
        start = parse_date(period["start"], "start")
        end = parse_date(period["end"], "end")
        x_start, x_end = x_of(start), x_of(max(end, start))
        width = max(x_end - x_start, 3)
        y = top + index * row_height
        emphasized = data["emphasis"] == period["id"]
        bar_fill = color["accent"] if emphasized and not monochrome else color["surface"]
        bar_stroke = color["accent"] if emphasized and not monochrome else color["container"]
        label_fill = color["accent"] if emphasized and not monochrome else color["ink"]
        body.extend(
            [
                f'<g data-role="period" data-id="{escape(period["id"])}">',
                text_node(period["label"], MARGIN, y + bar_height / 2 + 5, 15, label_fill, 650),
                f'<rect x="{x_start:.1f}" y="{y}" width="{width:.1f}" height="{bar_height}" '
                f'rx="0" fill="{bar_fill}" stroke="{bar_stroke}" stroke-width="1.5"/>',
            ]
        )
        label = period.get("label", "")
        if text_width(label, 14) + 16 <= width:
            body.append(text_node(label, x_start + width / 2, y + bar_height / 2 + 5, 14,
                                  color["on_accent"] if emphasized and not monochrome else color["ink"], 600, "middle"))
        elif x_end + 8 + text_width(label, 14) < WIDTH - MARGIN:
            body.append(text_node(label, x_end + 8, y + bar_height / 2 + 5, 14, color["ink"], 600))
        elif x_start - 8 - text_width(label, 14) > MARGIN:
            body.append(text_node(label, x_start - 8, y + bar_height / 2 + 5, 14, color["ink"], 600, "end"))
        else:
            body.append(text_node(label, x_start, y - 8, 13, color["ink"], 600))
        if period.get("note"):
            body.append(text_node(period["note"], x_start, y + bar_height + 16, 13, color["secondary"]))
        body.append("</g>")
        descriptions.append(f'{period["label"]}：{period["start"]} 至 {period["end"]}')
    for event in events:
        x = x_of(parse_date(event["date"], "date"))
        body.append(f'<path d="M{x:.1f} {axis_y + 15}V{top + len(periods) * row_height - 8}" '
                    f'stroke="{color["secondary"]}" stroke-width="1.5" stroke-dasharray="6 4"/>')
        body.append(text_node(event["text"], x, axis_y + 32, 13, color["secondary"], 500, "middle"))
        descriptions.append(f'{event["date"]}，{event["text"]}')
    if data["source"]:
        body.append(text_node(data["source"], MARGIN, top + len(periods) * row_height + 18, 12, color["secondary"]))
    height = top + len(periods) * row_height + 48
    return body, height, descriptions


def render(data, registry, monochrome=False):
    loaded = load(data)
    color = palette(registry, loaded["canvas"], monochrome)
    if loaded["mode"] == "dated":
        body, height, descriptions = render_dated(loaded, color, monochrome)
    else:
        body, height, descriptions = render_gantt(loaded, color, monochrome)
    title_font = registry.get("visual_language", {}).get("font", {}).get(
        "title", "Songti SC, Noto Serif CJK SC, STSong, serif"
    )
    body_font = registry.get("visual_language", {}).get("font", {}).get(
        "body", "PingFang SC, Microsoft YaHei, Noto Sans CJK SC, sans-serif"
    )
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height:.0f}" '
            f'viewBox="0 0 {WIDTH} {height:.0f}" role="img" aria-labelledby="title description">',
            f'<title id="title">{escape(loaded["title"])}</title>',
            f'<desc id="description">{escape("；".join(descriptions))}</desc>',
            f'<rect width="{WIDTH}" height="{height:.0f}" fill="{color["paper"]}"/>',
            f'<g font-family="{title_font}">',
            body[0],
            "</g>",
            f'<g font-family="{body_font}">',
            *body[1:],
            "</g>",
            "</svg>",
            "",
        ]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--monochrome", action="store_true", help="输出同几何的黑白稿")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"))
        registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
        if args.output.suffix.lower() != ".svg" or args.output.resolve() == args.input.resolve():
            raise TimelineError("请指定独立的 .svg 输出路径")
        contents = render(data, registry, monochrome=args.monochrome)
        args.output.write_text(contents, encoding="utf-8")
    except (TimelineError, KeyError, TypeError, OSError, json.JSONDecodeError) as error:
        print(f"无法生成时间轴 SVG：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
