#!/usr/bin/env python3
"""报告同一篇文章各图的动画轨道构成，辅助定位需复核的图。

  python3 scripts/motion_audit.py article.md --report-only
  python3 scripts/motion_audit.py figures/ --json

只读输入。统计轨道和计划标签，提示分批显现、与显隐同步的变换和重复布局。
轨道属性无法证明解释增益。提示项不改变退出码，原有统计阈值仍可用于测试。
"""

import argparse
import json
import pathlib
import re
import sys
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

from inline_svg import figures_of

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


def appearance_time(animation):
    """Return the first onset of an opacity track that starts hidden."""
    try:
        values = [Decimal(value.strip()) for value in animation.get("values", "").split(";")]
        times = [Decimal(time.strip()) for time in animation.get("keyTimes", "").split(";")]
    except InvalidOperation:
        return None
    if len(values) != len(times) or not all(value.is_finite() for value in values + times):
        return None
    if values[0] != 0:
        return None
    for index, value in enumerate(values[1:], 1):
        if value > 0:
            onset = index if animation.get("calcMode") == "discrete" else index - 1
            return times[onset]
    return None


def change_windows(animation):
    """Continuous changes in normalized time, for comparison within one SVG."""
    if animation.get("calcMode", "linear") not in ("linear", "spline"):
        return set()
    values = animation.get("values", "").split(";")
    try:
        times = [Decimal(t) for t in animation.get("keyTimes", "").split(";")]
    except InvalidOperation:
        return set()
    if len(times) != len(values) or not all(t.is_finite() for t in times):
        return set()
    return {(start, end) for start, end, a, b in zip(times, times[1:], values, values[1:])
            if not constant(a + ";" + b)}


def synchronized_with_fade(motion, parents):
    moving = change_windows(motion)
    if not moving:
        return False
    # Compiled transforms are nested below the cue that controls opacity.
    target = parents[motion]
    while target is not None:
        for fade in target.findall("{*}animate"):
            if (fade.get("attributeName") == "opacity" and
                    fade.get("dur") == motion.get("dur") and
                    fade.get("begin", "0s") == motion.get("begin", "0s") and
                    moving <= change_windows(fade)):
                return True
        target = parents.get(target)
    return False


def moves_only_with_fades(root):
    """Flag a whole figure only when every changing transform follows a fade."""
    motions = [anim for anim in root.findall(".//{*}animateTransform")
               if not constant(anim.get("values"))]
    if not motions:
        return False
    parents = {child: parent for parent in root.iter() for child in parent}
    return all(synchronized_with_fade(anim, parents) for anim in motions)


def classify(svg):
    real, fade = 0, 0
    appearances = set()
    root = ET.fromstring(svg) if isinstance(svg, (str, bytes)) else svg
    for parent in root.iter():
        for animation in parent:
            if animation.tag.rsplit("}", 1)[-1] not in ("animate", "animateTransform"):
                continue
            if constant(animation.get("values")):
                continue
            if animation.get("attributeName") == "opacity":
                fade += 1
                onset = appearance_time(animation)
                if onset is not None:
                    appearances.add((parent, onset))
            else:
                real += 1
    return real, fade, len({parent for parent, _ in appearances}), len({time for _, time in appearances})


# 只比较源文件中可直接核对的图元顺序、位置与形状。文字内容、配色和时码可不同。
GEOMETRY = set("viewBox x y x1 y1 x2 y2 dx dy cx cy r rx ry width height d points transform text-anchor".split())
DRAWING = {"rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "text", "tspan", "use"}


def repeated_layouts(svgs):
    groups = {}
    for number, svg in enumerate(svgs, 1):
        geometry = []
        objects = 0
        for element in svg.iter():
            name = element.tag.rsplit("}", 1)[-1]
            if name in DRAWING:
                objects += 1
            elif name != "svg" and not (name == "g" and "transform" in element.attrib):
                continue
            attributes = tuple(sorted(
                (key, " ".join(value.split()))
                for key, value in element.items() if key in GEOMETRY
            ))
            geometry.append((name, attributes))
        if objects > 1:  # 只有背景板的片段不足以比较构图。
            groups.setdefault(tuple(geometry), []).append(number)
    return [numbers for numbers in groups.values() if len(numbers) > 1]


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
    parser.add_argument("--min-motions", type=int, help="默认 4，少于 4 张时省略此项检查")
    parser.add_argument("--min-styles", type=int, help="默认 2，单图时省略此项检查")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    svgs = []
    for path in expand(args.targets):
        svgs.extend(figures_of(path))
    if not svgs:
        raise SystemExit("没有找到 SVG 图块")

    counts = []
    roots = []
    for number, svg in enumerate(svgs, 1):
        try:
            root = ET.fromstring(svg)
            roots.append(root)
            counts.append(classify(root))
        except ET.ParseError as error:
            parser.error(f"第 {number} 张 SVG XML 解析失败：{error}")
    real = sum(r for r, _, _, _ in counts)
    fade = sum(f for _, f, _, _ in counts)
    pure_fade_indices = [i for i, (r, f, _, _) in enumerate(counts, 1) if r == 0 and f > 0]
    pure = len(pure_fade_indices)
    total = real + fade
    motions, styles = read_plan(pathlib.Path(args.plan) if args.plan else None)
    staged_appearance = [
        {"figure": index, "targets": targets, "onsets": onsets}
        for index, (_, _, targets, onsets) in enumerate(counts, 1)
        if targets >= 3 and onsets >= 3
    ]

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
    for values, label, minimum, default, code in (
        (motions, "主动作", args.min_motions, 4, "TOO_FEW_MOTION_KINDS"),
        (styles, "画法", args.min_styles, 2, "TOO_FEW_STYLES"),
    ):
        if not values:
            notes.append(f"未提供计划或计划里读不到{label}，{label}种数未核")
            continue
        if minimum is None and len(svgs) < default:
            notes.append(f"图数少于 {default}，跳过{label}默认种数检查")
            continue
        threshold = default if minimum is None else minimum
        count = len(set(values.values()))
        if count < threshold:
            problems.append({"code": code, "detail": f"{label} {count} 种，下限 {threshold}"})

    review_hints = []
    if staged_appearance:
        review_hints.append({
            "code": "STAGED_APPEARANCE_REVIEW",
            "figures": staged_appearance,
            "detail": "至少三个对象由隐藏在不同时点显现。按正文顺序回放，核对分批显现是否表达了阅读顺序；计划标签及额外位移不能回答这个问题。",
        })
    synchronized = [{"figure": number} for number, root in enumerate(roots, 1)
                    if moves_only_with_fades(root)]
    if synchronized:
        review_hints.append({
            "code": "TRANSFORMS_DURING_FADE_REVIEW",
            "figures": synchronized,
            "detail": "变换与自身或外层的透明度变化共用时段。定格在内容可读时，核对播放是否只让整块文字和图形进出场。",
        })
    for numbers in repeated_layouts(roots):
        review_hints.append({
            "code": "REUSED_LAYOUT_REVIEW",
            "figures": [{"figure": number} for number in numbers],
            "detail": "图元顺序与几何属性相同。比较这些图的实际动作，核实是否需要共用参照，或只替换了文字和颜色。",
        })
    report = {"summary": summary, "problems": problems, "notes": notes,
              "review_hints": review_hints, "ok": not problems}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f'图 {summary["figures"]} 张  轨道 {total}  非透明度轨道 {real} ({summary["real_share"]:.0%})  '
              f'仅透明度图 {pure}/{summary["figures"]} {pure_fade_indices}')
        print(f'计划标注：主动作 {summary["motion_kinds"]} 种 {sorted(set(motions.values()))}  '
              f'画法 {summary["style_kinds"]} 种 {sorted(set(styles.values()))}')
        status = "MOTION_OK"
        if problems:
            status = "MOTION_WARN" if args.report_only else "MOTION_FAIL"
        elif review_hints:
            status = "MOTION_REVIEW"
        print(status)
        for problem in problems:
            print(f'  {problem["code"]}: {problem["detail"]}')
        for hint in review_hints:
            figures = [item["figure"] for item in hint["figures"]]
            print(f'  画面复核 {hint["code"]} {figures}：{hint["detail"]}')
        for note in notes:
            print(f'  备注: {note}')
    return 0 if (not problems or args.report_only) else 1


if __name__ == "__main__":
    sys.exit(main())
