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
import re
from pathlib import Path
import sys
from xml.sax.saxutils import escape, quoteattr


if __package__:
    from .svg_text_metrics import char_width, text_width
else:
    from svg_text_metrics import char_width, text_width


REGISTRY = Path(__file__).resolve().parents[1] / "config/visual-role-registry.json"
AXIS_Y = 372
TITLE_Y = 56
CONTENT_TOP = 120
CARD_WIDTH = 214
CARD_PADDING = 14
GANTT_LABEL_WIDTH = 190
GANTT_AXIS_Y = 140
GANTT_ROW_HEIGHT = 48
GANTT_BAR_HEIGHT = 26
EVENT_LABEL_WIDTH = 240


class TimelineError(ValueError):
    pass


def parse_date(value, field):
    if not isinstance(value, str) or re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None:
        raise TimelineError(f"{field} 必须是 YYYY-MM-DD 日期")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise TimelineError(f"{field} 不是有效日期：{value}") from error


def build_metrics(registry):
    visual = registry.get("visual_language")
    if not isinstance(visual, dict):
        raise TimelineError("注册表缺少 visual_language 段")
    color = visual.get("color", {})
    required = (
        "paper", "canvas", "ink", "secondary", "rule",
        "container", "surface", "accent", "on_accent",
    )
    missing = [key for key in required if not isinstance(color.get(key), str)]
    if missing:
        raise TimelineError(f"注册表 visual_language.color 缺少：{', '.join(missing)}")
    type_scale = visual.get("type_scale", {})
    canvas = visual.get("canvas", {})
    shape = visual.get("shape", {})
    try:
        body_size = int(type_scale["body"])
        date_size = int(type_scale["date"])
        note_size = int(type_scale["note"])
        axis_size = int(type_scale["axis"])
        source_size = int(type_scale["source"])
        title_size = int(type_scale["figure_title"])
        subtitle_size = int(type_scale["subtitle"])
        width = int(canvas["a4_landscape_draw_width"])
        margin = int(canvas["a4_landscape_margin"])
        max_height = int(canvas["a4_landscape_max_height"])
        card_rx = int(shape["card_rx"])
    except (KeyError, TypeError, ValueError) as error:
        raise TimelineError(f"注册表 visual_language 的字号、画布或圆角缺失：{error}") from error
    return {
        "color": dict(color),
        "dash": visual["arrow"]["dash"],
        "width": width,
        "margin": margin,
        "max_height": max_height,
        "card_rx": card_rx,
        "body_size": body_size,
        "date_size": date_size,
        "note_size": note_size,
        "axis_size": axis_size,
        "source_size": source_size,
        "title_size": title_size,
        "subtitle_size": subtitle_size,
        "line_height": round(body_size * 1.45),
    }


def palette(metrics, canvas, monochrome):
    color = dict(metrics["color"])
    if canvas == "canvas":
        color["paper"] = color["canvas"]
    if monochrome:
        color["paper"] = "#FFFFFF"
        color["ink"] = "#111111"
        color["secondary"] = "#111111"
        color["rule"] = "#111111"
        color["container"] = "#111111"
        color["surface"] = "#FFFFFF"
        color["accent"] = "#111111"
        color["on_accent"] = "#FFFFFF"
    return color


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


def format_date(value):
    return f"{value.year}年{value.month}月{value.day}日"


DISPLAY_DATE = re.compile(
    r"(?<![0-9])[0-9]{4}\s*(?:年\s*[0-9]{1,2}\s*月\s*[0-9]{1,2}\s*日"
    r"|(?P<sep>[-./])\s*[0-9]{1,2}\s*(?P=sep)\s*[0-9]{1,2}(?![0-9]))"
)


def validate_display_date(label, event_date, event_id):
    for match in DISPLAY_DATE.finditer(label or ""):
        parts = tuple(map(int, re.findall(r"[0-9]+", match.group())))
        if parts != (event_date.year, event_date.month, event_date.day):
            raise TimelineError(f"event {event_id} 的 date_text 与 date 不一致")


def event_dates(event):
    label = (event.get("date_text") or "").strip()
    if not label:
        return [format_date(parse_date(event["date"], "date"))]
    if DISPLAY_DATE.search(label):
        return [label]
    return [event["date"], label]


def event_fields(event):
    return [*event_dates(event), event["text"]] + ([event["note"]] if event.get("note") else [])


def unique_ids(items, kind):
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise TimelineError(f"{kind} 的每一项必须是对象")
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
    subtitle = data.get("subtitle")
    if subtitle is not None and not isinstance(subtitle, str):
        raise TimelineError("subtitle 必须是文字")
    source = data.get("source")
    if source is not None and not isinstance(source, str):
        raise TimelineError("source 必须是文字")
    canvas = data.get("canvas", "paper")
    if canvas not in ("paper", "canvas"):
        raise TimelineError("canvas 必须是 paper 或 canvas")
    event_ids = unique_ids(events, "event")
    period_ids = unique_ids(periods, "period")
    if event_ids & period_ids:
        raise TimelineError("event 与 period 的 id 不得重复")
    emphasis = data.get("emphasis")
    if emphasis is not None and not isinstance(emphasis, str):
        raise TimelineError("emphasis 必须是对象 id")
    if emphasis is not None and emphasis not in event_ids | period_ids:
        raise TimelineError(f"emphasis 指向不存在的对象：{emphasis}")
    if mode == "dated" and not events:
        raise TimelineError("dated 模式至少需要一个 event")
    if mode == "dated" and periods:
        raise TimelineError("dated 模式不承载 periods；期间请用 gantt")
    if mode == "gantt" and not periods:
        raise TimelineError("gantt 模式至少需要一个 period")
    for event in events:
        event_date = parse_date(event.get("date"), f"event {event.get('id')} 的 date")
        if not isinstance(event.get("text"), str) or not event["text"].strip():
            raise TimelineError(f"event {event.get('id')} 的 text 必填")
        for field in ("date_text", "note"):
            if event.get(field) is not None and not isinstance(event[field], str):
                raise TimelineError(f"event {event.get('id')} 的 {field} 必须是文字")
        validate_display_date(event.get("date_text"), event_date, event.get("id"))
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
        "subtitle": (subtitle or "").strip(),
        "source": (source or "").strip(),
        "emphasis": emphasis,
        "events": sorted(events, key=lambda item: (item["date"], item["id"])),
        "periods": sorted(periods, key=lambda item: (item["start"], item["id"])),
        "canvas": canvas,
    }


def text_node(value, x, y, size, fill, weight=400, anchor="start"):
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
        f'text-anchor="{anchor}" fill="{fill}">{escape(value)}</text>'
    )


def card_rect(x, y, width, height, fill, stroke, rx, stroke_width=1.5):
    return (
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{width:.1f}" height="{height:.1f}" '
        f'rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{stroke_width}"/>'
    )


def measure_event(event, metrics):
    date_label, *qualifiers = event_dates(event)
    limit = CARD_WIDTH - CARD_PADDING * 2
    label = event.get("date_text") or ""
    if not DISPLAY_DATE.search(label) and text_width(label, metrics["date_size"]) > limit:
        raise TimelineError(f"事件 {event.get('id')} 的 date_text 过长，请缩短")
    date_lines = wrap_text(date_label, limit, metrics["date_size"])
    body_lines = []
    for part in [*qualifiers, event["text"]]:
        body_lines.extend(wrap_text(part, limit, metrics["body_size"]))
    note_lines = wrap_text(event.get("note"), CARD_WIDTH - CARD_PADDING * 2, metrics["note_size"]) if event.get("note") else []
    height = CARD_PADDING * 2 + metrics["date_size"] + 6 + (len(date_lines) - 1 + len(body_lines)) * metrics["line_height"]
    if note_lines:
        height += 4 + len(note_lines) * (metrics["note_size"] + 6)
    return {
        "date_lines": date_lines,
        "body_lines": body_lines,
        "note_lines": note_lines,
        "height": height,
    }


def place_card(event, x_center, axis_y, occupied, metrics, measured, prefer_below=False):
    height = measured["height"]
    x = min(max(x_center - CARD_WIDTH / 2, metrics["margin"]), metrics["width"] - metrics["margin"] - CARD_WIDTH)
    candidates = []
    for side in ("above", "below"):
        for level in range(len(occupied[side]) + 1):
            if side == "above":
                y = axis_y - 34 - height - level * (height + 14)
                if y < CONTENT_TOP:
                    break
            else:
                y = axis_y + 44 + level * (height + 14)
                if y + height > metrics["max_height"] - 24:
                    break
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
    return x, y, height, side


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


def emphasis_style(color, emphasized):
    if emphasized:
        return color["accent"], color["accent"], 3, color["on_accent"], 700
    return color["paper"], color["container"], 1.5, color["ink"], 500


def layout_dated(events, x_of, axis_y, metrics):
    occupied = {"above": [], "below": []}
    placements = []
    for index, event in enumerate(events):
        measured = measure_event(event, metrics)
        x = x_of(parse_date(event["date"], "date"))
        x_card, y_card, height, side = place_card(
            event, x, axis_y, occupied, metrics, measured, prefer_below=index % 2 == 1
        )
        placements.append({
            "event": event,
            "x": x,
            "x_card": x_card,
            "y_card": y_card,
            "height": height,
            "side": side,
            "measured": measured,
        })
    for item in placements:
        end = item["y_card"] + item["height"] if item["side"] == "above" else item["y_card"]
        line_top, line_bottom = sorted((axis_y, end))
        for other in placements:
            if other is item:
                continue
            if (other["x_card"] - 2 <= item["x"] <= other["x_card"] + CARD_WIDTH + 2
                    and line_top < other["y_card"] + other["height"] and line_bottom > other["y_card"]):
                raise TimelineError("事件连线穿过其他卡片，请拆图")
    bottoms = [rect[3] for rects in occupied.values() for rect in rects]
    source_y = max(axis_y + 62, max(bottoms, default=0) + 24)
    return placements, source_y, source_y + 24


def choose_dated_axis(events, x_of, metrics):
    candidates = list(range(CONTENT_TOP, AXIS_Y, 8)) + [AXIS_Y]
    layouts = []
    for axis_y in candidates:
        try:
            placements, source_y, height = layout_dated(events, x_of, axis_y, metrics)
        except TimelineError:
            continue
        if height <= metrics["max_height"]:
            layouts.append((height, axis_y, placements, source_y))
    if not layouts:
        layout_dated(events, x_of, AXIS_Y, metrics)
        raise TimelineError("事件无法在 A4 横版内排布，请拆图或缩短文字")
    height, axis_y, placements, source_y = min(
        layouts,
        key=lambda item: (item[0], -item[1]),
    )
    return axis_y, placements, source_y, height


def validate_text(data, metrics, embedded):
    max_width = metrics["width"] - metrics["margin"] * 2
    if not embedded:
        if text_width(data["title"], metrics["title_size"]) > max_width:
            raise TimelineError("标题过长，请缩短或拆成副标题")
        if text_width(data["subtitle"], metrics["subtitle_size"]) > max_width:
            raise TimelineError("副标题过长，请缩短")
    if text_width(data["source"], metrics["source_size"]) > max_width:
        raise TimelineError("来源过长，请保留定位编号并将明细移至附表，或拆图")


def check_markers(positions):
    if any(right - left < 16 for left, right in zip(positions, positions[1:])):
        raise TimelineError("同日或相邻事件标记过密，请拆图")


def render_dated(data, color, metrics):
    events = data["events"]
    dates = [parse_date(event["date"], "date") for event in events]
    min_date, max_date = min(dates), max(dates)
    span = (max_date - min_date).days or 1
    pad = 40
    usable = metrics["width"] - metrics["margin"] * 2 - pad * 2

    def x_of(value):
        return metrics["margin"] + pad + (value - min_date).days / span * usable

    check_markers([x_of(value) for value in dates])
    axis_y, placements, source_y, figure_height = choose_dated_axis(events, x_of, metrics)
    body = []
    body.append(text_node(data["title"], metrics["width"] / 2, TITLE_Y, metrics["title_size"], color["ink"], 700, "middle"))
    if data["subtitle"]:
        body.append(text_node(data["subtitle"], metrics["width"] / 2, TITLE_Y + 24,
                              metrics["subtitle_size"], color["secondary"], 400, "middle"))
    body.append(
        f'<rect x="{metrics["margin"]}" y="{axis_y - 5}" width="{metrics["width"] - metrics["margin"] * 2}" height="10" '
        f'fill="{color["rule"]}" stroke="none"/>'
    )
    descriptions = []
    for item in placements:
        event = item["event"]
        x = item["x"]
        y_card = item["y_card"]
        height = item["height"]
        side = item["side"]
        measured = item["measured"]
        emphasized = data["emphasis"] == event["id"]
        x_card = item["x_card"]
        body_lines = measured["body_lines"]
        note_lines = measured["note_lines"]
        date_lines = measured["date_lines"]
        marker_fill, marker_stroke, marker_width, _text_fill, _weight = emphasis_style(color, emphasized)
        marker_fill = marker_fill if emphasized else color["paper"]
        stem_end = y_card + height if side == "above" else y_card
        body.append(
            f'<path d="M{x:.1f} {axis_y}V{stem_end:.1f}" stroke="{color["rule"]}" stroke-width="2"/>'
        )
        body.append(
            f'<circle cx="{x:.1f}" cy="{axis_y}" r="{7 if emphasized else 5}" fill="{marker_fill}" '
            f'stroke="{marker_stroke}" stroke-width="{marker_width}"/>'
        )
        card_fill, card_stroke, card_width, text_fill, text_weight = emphasis_style(color, emphasized)
        body.extend(
            [
                f'<g data-role="event" data-id={quoteattr(event["id"])}>',
                card_rect(x_card, y_card, CARD_WIDTH, height, card_fill, card_stroke, metrics["card_rx"], card_width),
            ]
        )
        date_y = y_card + CARD_PADDING + metrics["date_size"]
        for line in date_lines:
            body.append(text_node(line, x_card + CARD_PADDING, date_y, metrics["date_size"],
                                  text_fill, 600 if emphasized else 500))
            date_y += metrics["line_height"]
        body_y = date_y - metrics["line_height"] + 6 + metrics["body_size"]
        for line in body_lines:
            body.append(text_node(line, x_card + CARD_PADDING, body_y, metrics["body_size"], text_fill, text_weight))
            body_y += metrics["line_height"]
        if note_lines:
            body_y += 4
            for line in note_lines:
                body.append(text_node(line, x_card + CARD_PADDING, body_y, metrics["note_size"],
                                      text_fill if emphasized else color["secondary"]))
                body_y += metrics["note_size"] + 6
        body.append("</g>")
        descriptions.append("，".join(event_fields(event)))
    if data["source"]:
        body.append(text_node(data["source"], metrics["margin"], source_y, metrics["source_size"], color["secondary"]))
    return body, figure_height, descriptions


def layout_event_labels(events, x_of, axis_y, metrics):
    occupied = []
    placed = []
    first_row = axis_y + 26
    for event in events:
        lines = []
        for part in event_fields(event):
            lines.extend(wrap_text(part, EVENT_LABEL_WIDTH, metrics["axis_size"]))
        width = max(text_width(line, metrics["axis_size"]) for line in lines)
        height = len(lines) * metrics["line_height"]
        x = x_of(parse_date(event["date"], "date"))
        left = min(max(x - width / 2, metrics["margin"]), metrics["width"] - metrics["margin"] - width)
        for top in sorted({first_row, *(rect[3] + 8 for rect in occupied)}):
            rect = (left - 6, top, left + width + 6, top + height)
            if all(not overlap(rect, other) for other in occupied):
                occupied.append(rect)
                placed.append({"event": event, "lines": lines, "left": left, "top": top, "height": height})
                break
    band_bottom = max((item["top"] + item["height"] for item in placed), default=axis_y + 26)
    return placed, band_bottom


def layout_periods(periods, x_of, top, metrics):
    layouts = []
    y = top
    for period in periods:
        start = parse_date(period["start"], "start")
        end = parse_date(period["end"], "end")
        x_start, x_end = x_of(start), x_of(max(end, start))
        width = max(x_end - x_start, 3)
        label_lines = wrap_text(period["label"], GANTT_LABEL_WIDTH - 8, metrics["body_size"])
        if len(label_lines) * metrics["line_height"] > GANTT_ROW_HEIGHT - 4:
            raise TimelineError(f"period {period.get('id')} 的 label 过长，请缩短")
        note_parts = [f'{period["start"]} 至 {period["end"]}']
        if period.get("note"):
            note_parts.append(period["note"])
        axis_left = metrics["margin"] + GANTT_LABEL_WIDTH
        axis_right = metrics["width"] - metrics["margin"]
        note_lines = [
            line for part in note_parts
            for line in wrap_text(part, axis_right - axis_left, metrics["note_size"])
        ]
        note_width = max(text_width(line, metrics["note_size"]) for line in note_lines)
        note_x = min(x_start, axis_right - note_width)
        row_height = GANTT_BAR_HEIGHT + 24 + len(note_lines) * (metrics["note_size"] + 6)
        layouts.append({
            "period": period,
            "x_start": x_start,
            "width": width,
            "y": y,
            "label_lines": label_lines,
            "note_lines": note_lines,
            "note_x": note_x,
        })
        y += row_height
    return layouts, y


def render_gantt(data, color, metrics):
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
    axis_left = metrics["margin"] + GANTT_LABEL_WIDTH
    axis_right = metrics["width"] - metrics["margin"]
    usable = axis_right - axis_left

    def x_of(value):
        return axis_left + (value - min_date).days / span * usable

    check_markers([x_of(parse_date(event["date"], "date")) for event in events])
    body = []
    body.append(text_node(data["title"], metrics["width"] / 2, TITLE_Y, metrics["title_size"], color["ink"], 700, "middle"))
    if data["subtitle"]:
        body.append(text_node(data["subtitle"], metrics["width"] / 2, TITLE_Y + 24,
                              metrics["subtitle_size"], color["secondary"], 400, "middle"))
    axis_y = GANTT_AXIS_Y
    body.append(
        f'<rect x="{axis_left}" y="{axis_y - 5}" width="{usable}" height="10" '
        f'fill="{color["rule"]}" stroke="none"/>'
    )
    last_tick = -float("inf")
    for tick, tick_label in year_ticks(dates):
        x = x_of(tick)
        if x - last_tick < metrics["axis_size"] * 3:
            continue
        last_tick = x
        body.append(f'<path d="M{x:.1f} {axis_y - 5}V{axis_y + 15}" stroke="{color["container"]}" stroke-width="1.5"/>')
        body.append(text_node(tick_label, x, axis_y - 16, metrics["axis_size"], color["secondary"], 500, "middle"))
    placed_events, band_bottom = layout_event_labels(events, x_of, axis_y, metrics)
    top = band_bottom + 24
    period_layouts, bottom = layout_periods(periods, x_of, top, metrics)
    descriptions = []
    for item in placed_events:
        event = item["event"]
        x = x_of(parse_date(event["date"], "date"))
        emphasized = data["emphasis"] == event["id"]
        body.append(f'<path data-role="event-guide" d="M{x:.1f} {axis_y + 8}V{bottom - 8}" '
                    f'stroke="{color["rule"]}" stroke-width="1.5" stroke-dasharray="{metrics["dash"]}"/>')
        fill = color["accent"] if emphasized else color["paper"]
        stroke = color["accent"] if emphasized else color["container"]
        body.append(f'<circle cx="{x:.1f}" cy="{axis_y}" r="{6 if emphasized else 5}" fill="{fill}" stroke="{stroke}" stroke-width="2"/>')
    for layout in period_layouts:
        period = layout["period"]
        x_start = layout["x_start"]
        width = layout["width"]
        y = layout["y"]
        emphasized = data["emphasis"] == period["id"]
        bar_fill, bar_stroke, bar_width, _label_fill, _weight = emphasis_style(color, emphasized)
        if not emphasized:
            bar_fill = color["surface"]
        body.extend(
            [
                f'<g data-role="period" data-id={quoteattr(period["id"])}>',
                f'<rect x="{x_start:.1f}" y="{y}" width="{width:.1f}" height="{GANTT_BAR_HEIGHT}" '
                f'rx="0" fill="{bar_fill}" stroke="{bar_stroke}" stroke-width="{bar_width}"/>',
            ]
        )
        label_block = len(layout["label_lines"]) * metrics["line_height"]
        label_baseline = y + (GANTT_BAR_HEIGHT - label_block) / 2 + metrics["body_size"]
        for line in layout["label_lines"]:
            body.append(text_node(line, metrics["margin"], label_baseline, metrics["body_size"],
                                  color["accent"] if emphasized else color["ink"], 650))
            label_baseline += metrics["line_height"]
        note_y = y + GANTT_BAR_HEIGHT + 18
        for line in layout["note_lines"]:
            line_width = text_width(line, metrics["note_size"])
            body.append(f'<rect data-role="note-mask" x="{layout["note_x"] - 3:.1f}" '
                        f'y="{note_y - metrics["note_size"] - 1:.1f}" width="{line_width + 6:.1f}" '
                        f'height="{metrics["note_size"] + 6}" fill="{color["paper"]}" stroke="none"/>')
            body.append(text_node(line, layout["note_x"], note_y, metrics["note_size"], color["secondary"]))
            note_y += metrics["note_size"] + 6
        body.append("</g>")
        description = f'{period["label"]}：{period["start"]} 至 {period["end"]}'
        descriptions.append(description + ("，" + period["note"] if period.get("note") else ""))
    for item in placed_events:
        event = item["event"]
        emphasized = data["emphasis"] == event["id"]
        body.append(f'<g data-role="event" data-id={quoteattr(event["id"])}>')
        label_width = max(text_width(line, metrics["axis_size"]) for line in item["lines"])
        body.append(f'<rect x="{item["left"] - 3:.1f}" y="{item["top"] - 2:.1f}" width="{label_width + 6:.1f}" '
                    f'height="{item["height"]:.1f}" fill="{color["paper"]}" stroke="none"/>')
        baseline = item["top"] + metrics["axis_size"]
        for line in item["lines"]:
            body.append(text_node(line, item["left"], baseline, metrics["axis_size"],
                                  color["accent"] if emphasized else color["secondary"], 700 if emphasized else 500))
            baseline += metrics["line_height"]
        body.append("</g>")
        descriptions.append("，".join(event_fields(event)))
    if data["source"]:
        body.append(text_node(data["source"], metrics["margin"], bottom + 18,
                              metrics["source_size"], color["secondary"]))
    height = bottom + 48
    if height > metrics["max_height"]:
        raise TimelineError("gantt 图超过 A4 横版可用高度，请拆图或减少期间")
    return body, height, descriptions


def render(data, registry, monochrome=False, embedded=False, screen=False):
    loaded = load(data)
    metrics = build_metrics(registry)
    color = palette(metrics, "canvas" if screen else loaded["canvas"], monochrome)
    validate_text(loaded, metrics, embedded)
    if loaded["mode"] == "dated":
        body, height, descriptions = render_dated(loaded, color, metrics)
    else:
        body, height, descriptions = render_gantt(loaded, color, metrics)
    if embedded:
        body = body[1 + bool(loaded["subtitle"]):]
        height -= 80
    visual = registry.get("visual_language", {})
    title_font = visual["font"]["title"]
    body_font = visual["font"]["body"]
    if loaded["source"]:
        descriptions.append(loaded["source"])
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{metrics["width"]}" height="{height:.0f}" '
            f'viewBox="0 0 {metrics["width"]} {height:.0f}" role="img" aria-labelledby="title description">',
            f'<title id="title">{escape(loaded["title"])}</title>',
            f'<desc id="description">{escape("；".join(descriptions))}</desc>',
            f'<rect width="{metrics["width"]}" height="{height:.0f}" fill="{color["paper"]}"/>',
            *([] if embedded else [f'<g font-family="{title_font}">', body[0], "</g>"]),
            f'<g font-family="{body_font}"' + (' transform="translate(0 -80)"' if embedded else '') + '>',
            *(body if embedded else body[1:]),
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
    parser.add_argument("--embedded", action="store_true", help="嵌入文档：保留语义标题，省去可见题头")
    parser.add_argument("--screen", action="store_true", help="电子稿浅灰背景")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"))
        registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
        if args.output.suffix.lower() != ".svg" or args.output.resolve() == args.input.resolve():
            raise TimelineError("请指定独立的 .svg 输出路径")
        contents = render(data, registry, monochrome=args.monochrome, embedded=args.embedded, screen=args.screen)
        args.output.write_text(contents, encoding="utf-8")
    except (TimelineError, KeyError, TypeError, OSError, json.JSONDecodeError) as error:
        print(f"无法生成时间轴 SVG：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
