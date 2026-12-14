"""Render bounded litigation diagrams from approved, short labels."""

import argparse
import json
from pathlib import Path
import sys
import unicodedata
from xml.sax.saxutils import escape


REGISTRY = Path(__file__).resolve().parents[1] / "config/visual-role-registry.json"
RELATION_LABELS = {
    "confirmed": "已核",
    "asserted": "一方主张",
    "disputed": "有争议",
    "inferred": "推断",
    "missing": "待核",
}


def estimated_em(value):
    return sum(0.72 if char.isascii() else 1 for char in value)


def label(value, size, width, field):
    if not isinstance(value, str) or not value.strip() or any(
        unicodedata.category(character).startswith("C") for character in value
    ):
        raise ValueError(f"{field} 应为单行可见文字")
    estimated = estimated_em(value) * size
    if estimated > width:
        raise ValueError(f"{field} 超出固定版面，请缩短标签或拆图")
    return escape(value.strip())


def text(value, x, y, size, *, fill, weight=400, anchor="start"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
            f'text-anchor="{anchor}" fill="{fill}">{value}</text>')


def render(data, registry, animate=False, *, embedded=False, monochrome=False):
    if not isinstance(data, dict):
        raise ValueError("输入必须是 JSON 对象")
    diagram = data["type"]
    if diagram not in ("relationship", "strategy") or (animate and diagram != "strategy"):
        raise ValueError("仅支持 relationship、strategy；旧动效参数仅适用 strategy")

    theme = data.get("theme", "client_report")
    categories = registry["themes"][theme]["categories"]
    style = registry["figure_style"]
    color = registry["visual_language"]["color"]
    ink = "#111111" if monochrome else color["ink"]
    paper = color["paper"]
    surface = paper if monochrome else color["surface"]
    rule = ink if monochrome else color["rule"]
    secondary = ink if monochrome else color["secondary"]
    hub_fill = paper if monochrome else categories["conclusion"]["fontColor"]
    plate_stroke = ink if monochrome else "none"
    title = label(data["title"], 27, 680, "title")
    hub = label(data["hub"], 21, 250, "hub")
    branches = data["branches"]
    if not isinstance(branches, list) or len(branches) != 2:
        raise ValueError("branches 必须有两个节点")

    offset = 0 if embedded else 58
    height = 248 + offset
    body = [f'<rect width="740" height="{height}" fill="{paper}"/>']
    if not embedded:
        body.extend([f'<g font-family="{style["title_font"]}">',
                     text(title, 20, 38, 28, fill=ink, weight=700), '</g>'])
    body.append(f'<g transform="translate(0 {offset})" font-family="{style["body_font"]}">')
    body.extend([
        '<g data-role="hub">',
        f'<rect x="12" y="86" width="316" height="76" rx="5" '
        f'fill="{hub_fill}" stroke="{plate_stroke}" stroke-width="2"/>',
        text(hub, 170, 133, 26, fill=ink if monochrome else paper, weight=700, anchor="middle"),
        '</g>',
        f'<path d="M328 124H342" fill="none" stroke="{rule}" stroke-width="2"/>',
    ])
    descriptions = []
    is_relation = diagram == "relationship"
    for index, branch in enumerate(branches):
        if not isinstance(branch, dict):
            raise ValueError("每个分支必须是对象")
        target = label(branch["label"], 21, 292, f"branches[{index}].label")
        center = (60, 184)[index]
        main_baseline = center + 9
        line_color = rule
        dash = ""
        annotations = []
        if is_relation:
            status = branch["status"]
            edge_style = registry["relation_statuses"][status]
            if not monochrome:
                line_color = edge_style["strokeColor"]
            if edge_style.get("dashed") == "1":
                dash = f' stroke-dasharray="{edge_style.get("dashPattern", "7 5")}"'
            edge = label(branch["relation"] + " · " + RELATION_LABELS[status], 18, 308,
                         f"branches[{index}].relation")
            main_baseline = center - 4
            raw_edge = branch["relation"] + " · " + RELATION_LABELS[status]
            if estimated_em(raw_edge) * 26 > 334:
                main_baseline = center - 22
                annotations.append(text(escape(branch["relation"]), 381, center + 9, 26, fill=secondary))
                annotations.append(text(RELATION_LABELS[status], 381, center + 39, 26, fill=secondary))
            else:
                annotations.append(text(edge, 381, center + 28, 26, fill=secondary))
            descriptions.append(f"{hub} → {target}（{edge}）")
        else:
            descriptions.append(target)
        body.extend([
            f'<g data-role="branch" data-id="{index + 1}">',
            f'<path d="M342 124V{center}H363" fill="none" stroke="{line_color}" stroke-width="2"{dash}/>',
            f'<rect x="370" y="{center - 50}" width="360" height="100" rx="5" '
            f'fill="{surface}" stroke="{plate_stroke}"/>',
            text(target, 381, main_baseline, 26, fill=ink, weight=650),
            *annotations, '</g>',
        ])
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="740" height="{height}" '
        f'viewBox="0 0 740 {height}" role="img" aria-labelledby="title description">',
        f'<title id="title">{title}</title>', f'<desc id="description">{"；".join(descriptions)}</desc>',
        *body, '</g>', '</svg>', '',
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--embedded", action="store_true", help="沿用正文标题")
    parser.add_argument("--monochrome", action="store_true", help="输出同构图的黑白稿")
    parser.add_argument("--animate", action="store_true", help="旧参数，并行策略同时呈现")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"))
        registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
        if args.output.suffix.lower() != ".svg" or args.output.resolve() == args.input.resolve():
            raise ValueError("请指定独立的 .svg 输出路径")
        contents = render(data, registry, args.animate, embedded=args.embedded, monochrome=args.monochrome)
        if args.animate:
            print("并列策略以静态对照交付。", file=sys.stderr)
        args.output.write_text(contents, encoding="utf-8")
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(f"无法生成 SVG：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
