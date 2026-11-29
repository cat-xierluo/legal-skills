#!/usr/bin/env python3
"""报告同一篇文章各图的动画轨道构成，辅助定位需复核的图。

  python3 scripts/motion_audit.py article.md --report-only
  python3 scripts/motion_audit.py figures/ --json

只读输入。统计非透明度轨道、仅透明度图及计划中的主动作与画法。
轨道属性无法证明动作对理解有无帮助。正式配图使用 --report-only，
自定义测试仍可用阈值返回非零退出码。
"""

import argparse
import json
import pathlib
import re
import sys
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation


SVG = re.compile(r"<svg\b.*?</svg>", re.S)


def figures_of(path):
    text = path.read_text(encoding="utf-8")
    return [text] if path.suffix.lower() == ".svg" else SVG.findall(text)


def constant(values):
    """整条轨道取值不变的不算动作。"""
    if not values:
        return False
    parts = [part.strip() for part in values.split(";")]
    try:
        numeric_parts = [tuple(Decimal(v) for v in re.split(r"[\s,]+", part)) for part in parts]
        return all(part == numeric_parts[0] for part in numeric_parts)
    except InvalidOperation:
        return len(set(parts)) == 1


def classify(svg):
    real, fade = 0, 0
    for animation in ET.fromstring(svg).iter():
        if animation.tag.rsplit("}", 1)[-1] not in ("animate", "animateTransform"):
            continue
        if constant(animation.get("values")):
            continue
        if animation.get("attributeName") == "opacity":
            fade += 1
        else:
            real += 1
    return real, fade


def style_hints(svg):
    hints = set()
    if re.search(r"界面示意", svg):
        hints.add("界面节选")
    if re.search(r'stroke-dasharray', svg) and len(re.findall(r"<path\b", svg)) >= 8:
        hints.add("连线示意")
    if len(re.findall(r"<rect\b", svg)) >= 8:
        hints.add("栏格")
    return hints


def read_plan(plan_path):
    """仅从配图计划的具名列读取，避免位置或任务描述覆盖主动作。"""
    motions, styles = {}, {}
    if not plan_path:
        return motions, styles
    text = plan_path.read_text(encoding="utf-8").replace("\\|", "\u0001")
    columns = {}
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            columns = {}
            continue
        cells = [cell.strip().replace("\u0001", "|") for cell in line.strip("|").split("|")]
        if not re.fullmatch(r"\d+", cells[0]):
            if "主动作" in cells or "画法" in cells:
                columns = {label: cells.index(label) for label in ("主动作", "画法") if label in cells}
            continue
        number = cells[0].zfill(2)
        for label, words, result in (
            ("主动作", MOTION_WORDS, motions), ("画法", STYLE_WORDS, styles)
        ):
            index = columns.get(label)
            if index is None or index >= len(cells):
                continue
            value = cells[index]
            if value:
                hits = sorted((value.find(word), word) for word in words if word in value)
                result[number] = hits[0][1] if hits else value
    return motions, styles


# 有序：单元格里有多个词时取先出现的那个。
MOTION_WORDS = ("交接", "分流", "累积", "替换", "停驻", "生长", "聚焦", "展开", "汇合", "下钻")
STYLE_WORDS = ("界面节选", "时间轴", "数据条", "结构示意", "实体材料", "数据图表")


def expand(targets):
    paths = []
    for target in targets:
        path = pathlib.Path(target)
        if path.is_dir():
            paths.extend(sorted(p for p in path.iterdir() if p.suffix.lower() in (".svg", ".md")))
        elif path.is_file():
            paths.append(path)
        else:
            raise SystemExit(f"找不到输入：{target}")
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("targets", nargs="+")
    parser.add_argument("--plan", help="配图计划 Markdown，用于读取逐图主动作与画法")
    parser.add_argument("--min-real", type=float, default=0.2)
    parser.add_argument("--max-pure-fade", type=float, default=1/3)
    parser.add_argument("--min-motions", type=int, default=4)
    parser.add_argument("--min-styles", type=int, default=2)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    svgs = []
    for path in expand(args.targets):
        svgs.extend(figures_of(path))
    if not svgs:
        raise SystemExit("没有找到 SVG 图块")

    counts = []
    for number, svg in enumerate(svgs, 1):
        try:
            counts.append(classify(svg))
        except ET.ParseError as error:
            parser.error(f"第 {number} 张 SVG XML 解析失败：{error}")
    real = sum(r for r, f in counts)
    fade = sum(f for r, f in counts)
    pure_fade_indices = [i for i, (r, f) in enumerate(counts, 1) if r == 0 and f > 0]
    pure = len(pure_fade_indices)
    total = real + fade
    motions, styles = read_plan(pathlib.Path(args.plan) if args.plan else None)

    summary = {
        "figures": len(svgs),
        "tracks": total,
        "real": real,
        "fade": fade,
        "real_share": round(real / total, 2) if total else 0,
        "pure_fade_figures": pure,
        "pure_fade_indices": pure_fade_indices,
        "pure_fade_share": round(pure / len(svgs), 2),
        "motion_kinds": len(set(motions.values())),
        "motions": motions,
        "style_kinds": len(set(styles.values())),
        "styles": styles,
        "style_hints": sorted({h for svg in svgs for h in style_hints(svg)}),
    }

    problems, notes = [], []
    real_share = (real / total) if total else 0
    pure_share = pure / len(svgs)
    if real_share < args.min_real:
        problems.append({"code": "TOO_FEW_REAL_MOTION",
                         "detail": f'非透明度轨道 {real}/{total}，占 {real_share:.1%}，下限 {args.min_real:.0%}'})
    if pure_share > args.max_pure_fade:
        problems.append({"code": "TOO_MANY_PURE_FADE",
                         "detail": f'仅透明度图 {pure}/{len(svgs)}，占 {pure_share:.1%}，上限 {args.max_pure_fade:.0%}'})
    if motions and summary["motion_kinds"] < args.min_motions:
        problems.append({"code": "TOO_FEW_MOTION_KINDS",
                         "detail": f'主动作 {summary["motion_kinds"]} 种，下限 {args.min_motions}'})
    if not motions:
        notes.append("未提供计划或计划里读不到主动作，主动作种数未核")
    if styles and summary["style_kinds"] < args.min_styles:
        problems.append({"code": "TOO_FEW_STYLES", "detail": f'画法 {summary["style_kinds"]} 种，下限 {args.min_styles}'})
    if not styles:
        notes.append("未提供计划或计划里读不到画法，画法种数未核")

    report = {"summary": summary, "problems": problems, "notes": notes, "ok": not problems}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f'图 {summary["figures"]} 张  轨道 {total}  非透明度轨道 {real} ({summary["real_share"]:.0%})  '
              f'仅透明度图 {pure}/{summary["figures"]} {pure_fade_indices}')
        print(f'主动作 {summary["motion_kinds"]} 种 {sorted(set(motions.values()))}  '
              f'画法 {summary["style_kinds"]} 种 {sorted(set(styles.values()))}')
        status = "MOTION_OK"
        if problems:
            status = "MOTION_WARN" if args.report_only else "MOTION_FAIL"
        print(status)
        for problem in problems:
            print(f'  {problem["code"]}: {problem["detail"]}')
        for note in notes:
            print(f'  备注: {note}')
    return 0 if (not problems or args.report_only) else 1


if __name__ == "__main__":
    sys.exit(main())
