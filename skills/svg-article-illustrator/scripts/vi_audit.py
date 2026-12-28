#!/usr/bin/env python3
"""统计同一篇文章配图的 VI 指标并对照上限；超出即失败。

判断的是「族群」而不是色值个数：同一族色的深浅不算换风格。

  python3 scripts/vi_audit.py article.md
  python3 scripts/vi_audit.py figures/ --json

只读输入。硬性门禁是底色族群和逐图主色家族；圆角、线宽、字号以清单形式列出，
供对照配图计划人工核对。胶囊的圆角等于元素高度的一半，原始数值天然会变，
不能直接当作失败条件。
"""

import argparse
import colorsys
import json
import math
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

from inline_svg import figures_of


HEX = re.compile(r"#[0-9A-Fa-f]{6}")


def hsl(color):
    raw = color.lstrip("#")
    r, g, b = (int(raw[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hue, lightness, saturation = colorsys.rgb_to_hls(r, g, b)
    return round(hue * 360, 1), round(saturation, 3), round(lightness, 3)


def hue_family(hue, saturation):
    if saturation < 0.18:
        return "neutral"
    if hue < 70 or hue >= 325:
        return "warm"
    if hue < 195:
        return "green"
    return "blue"


def color_family(color):
    hue, saturation, lightness = hsl(color)
    return hue_family(hue, saturation), lightness


def background_bucket(color):
    """底色按 30° 色相带 + 0.25 明度带归档，深浅相近算同一族。"""
    hue, saturation, lightness = hsl(color)
    if saturation < 0.12:
        return f"neutral/{round(lightness * 4) / 4}"
    return f"{int(hue // 30) * 30}/{round(lightness * 4) / 4}"


def _length(value, extent=None):
    value = value.strip()
    if value.endswith("%") and extent is not None:
        return float(value[:-1]) * extent / 100
    return float(value.removesuffix("px"))


def _canvas_bounds(root):
    if "viewBox" in root.attrib:
        x, y, w, h = map(float, root.get("viewBox").replace(",", " ").split())
    else:
        x, y = 0, 0
        w, h = _length(root.get("width", "")), _length(root.get("height", ""))
    if w <= 0 or h <= 0 or not all(map(math.isfinite, (x, y, w, h))):
        raise ValueError("invalid canvas bounds")
    return x, y, w, h


def canvas_background(svg):
    """只认与画布对齐的独立实色矩形。多个候选不按顺序猜测。"""
    try:
        root = ET.fromstring(svg)
        bounds = _canvas_bounds(root)
    except (ET.ParseError, ValueError):
        return None, "unknown"

    # 不实现 CSS 层叠；任意样式表、外链或处理指令都可能覆盖属性。
    if (re.search(r"<\?xml-stylesheet\b", svg, re.I)
            or any(node.tag.rsplit("}", 1)[-1].lower() in ("style", "link")
                   for node in root.iter() if isinstance(node.tag, str))):
        return None, "unknown"
    candidates = []
    for rect in root:
        if rect.tag.rsplit("}", 1)[-1] != "rect":
            continue
        try:
            box = (
                _length(rect.get("x", "0"), bounds[2]),
                _length(rect.get("y", "0"), bounds[3]),
                _length(rect.get("width", ""), bounds[2]),
                _length(rect.get("height", ""), bounds[3]),
            )
        except ValueError:
            continue
        if all(math.isclose(a, b, abs_tol=1e-9) for a, b in zip(bounds, box)):
            candidates.append(rect)
    if len(candidates) != 1:
        return None, "ambiguous" if candidates else "unknown"
    rect = candidates[0]
    if any(key in rect.attrib for key in ("transform", "style", "class", "clip-path", "mask")):
        return None, "unknown"
    if (rect.get("display") == "none" or rect.get("visibility") in ("hidden", "collapse")
            or any(rect.get(key, "1") not in ("1", "1.0", "100%") for key in ("opacity", "fill-opacity"))):
        return None, "unknown"
    fill = rect.get("fill", "").strip().upper()
    if re.fullmatch(r"#[0-9A-F]{3}", fill):
        fill = "#" + "".join(c * 2 for c in fill[1:])
    if not HEX.fullmatch(fill):
        return None, "unknown"
    return fill, "identified"


def canvas_fill(svg):
    return canvas_background(svg)[0]


def dominant_family(svg):
    """按出现次数估这张图的主色家族。"""
    counts = {}
    for color in HEX.findall(svg):
        family, lightness = color_family(color.upper())
        if family == "neutral" or lightness >= 0.82:
            continue
        counts[family] = counts.get(family, 0) + 1
    if not counts:
        return None
    return max(counts, key=counts.get)


def radius_band(value):
    return "small" if value <= 6 else ("mid" if value <= 14 else "large")


def stroke_band(value):
    return "thin" if value < 2.25 else ("normal" if value <= 3.75 else "heavy")


def font_tier(value):
    return "label" if value <= 27 else ("body" if value <= 31 else ("emph" if value <= 35 else "title"))


def collect(paths):
    figures, backgrounds, dominants = [], [], []
    for path in paths:
        for index, svg in enumerate(figures_of(path), 1):
            label = f"{path.name}#{index}"
            canvas, background_status = canvas_background(svg)
            figures.append({
                "label": label,
                "background_status": background_status,
                "radii": {radius_band(int(v)) for v in re.findall(r'\brx="(\d+)"', svg)},
                "strokes": {stroke_band(float(v)) for v in re.findall(r'stroke-width="([\d.]+)"', svg)},
                "fonts": {font_tier(int(v)) for v in re.findall(r'font-size="(\d+)"', svg)},
            })
            if canvas:
                backgrounds.append({"label": label, "fill": canvas, "bucket": background_bucket(canvas)})
            family = dominant_family(svg)
            if family:
                dominants.append({"label": label, "family": family})
    return figures, backgrounds, dominants


def summarize(figures, backgrounds, dominants):
    buckets = sorted({b["bucket"] for b in backgrounds})
    histogram = {}
    for item in dominants:
        histogram[item["family"]] = histogram.get(item["family"], 0) + 1
    top_share = (max(histogram.values()) / len(dominants)) if dominants else 1.0
    lights = [hsl(b["fill"])[2] for b in backgrounds]
    complete = len(backgrounds) == len(figures)
    spread = round(max(lights) - min(lights), 3) if lights and (complete or len(lights) > 1) else None
    return {
        "figures": len(figures),
        "background_coverage": len(backgrounds),
        "background_unknown": [f["label"] for f in figures if f["background_status"] == "unknown"],
        "background_ambiguous": [f["label"] for f in figures if f["background_status"] == "ambiguous"],
        "background_buckets": buckets,
        "background_families": len(buckets),
        "background_lightness_spread": spread if complete else None,
        "background_observed_spread": spread,
        "dominant_histogram": histogram,
        "dominant_families": len(histogram),
        "dominant_top_share": round(top_share, 2),
        "radius_bands": sorted({v for f in figures for v in f["radii"]}),
        "stroke_bands": sorted({v for f in figures for v in f["strokes"]}),
        "font_tiers": sorted({v for f in figures for v in f["fonts"]}),
    }


def check(summary, limits):
    problems = []
    for key, code, reason in (
        ("background_unknown", "BACKGROUND_UNKNOWN", "未识别"),
        ("background_ambiguous", "BACKGROUND_AMBIGUOUS", "多候选"),
    ):
        if summary[key]:
            problems.append({"code": code, "detail": f'底色{reason}，待核：{", ".join(summary[key])}'})
    if summary["background_families"] > limits["max_background_families"]:
        problems.append({"code": "BACKGROUND_FAMILIES",
                         "detail": f'底色分 {summary["background_families"]} 族 {summary["background_buckets"]}，上限 {limits["max_background_families"]}'})
    spread = summary["background_observed_spread"]
    if spread is not None and spread > limits["max_lightness_spread"]:
        problems.append({"code": "BACKGROUND_LIGHTNESS",
                         "detail": f'已识别底色明度跨度 {spread}，上限 {limits["max_lightness_spread"]}（深浅底混排）'})
    if summary["dominant_families"] > limits["max_dominant_families"]:
        problems.append({"code": "PALETTE_DRIFT",
                         "detail": f'逐图主色跨 {summary["dominant_families"]} 个家族 {summary["dominant_histogram"]}，上限 {limits["max_dominant_families"]}'})
    if summary["dominant_top_share"] < limits["min_dominant_share"]:
        problems.append({"code": "PALETTE_SHARE",
                         "detail": f'主色一致率 {summary["dominant_top_share"]:.0%}，下限 {limits["min_dominant_share"]:.0%}'})
    return problems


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
    parser.add_argument("--max-background-families", type=int, default=2)
    parser.add_argument("--max-dominant-families", type=int, default=2)
    parser.add_argument("--min-dominant-share", type=float, default=0.75)
    parser.add_argument("--max-lightness-spread", type=float, default=0.25)
    parser.add_argument("--max-radii", type=int, default=3)
    parser.add_argument("--max-strokes", type=int, default=3)
    parser.add_argument("--max-fonts", type=int, default=4)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--report-only", action="store_true", help="只报告，不因超限返回非零")
    args = parser.parse_args()

    paths = expand(args.targets)
    figures, backgrounds, dominants = collect(paths)
    if not figures:
        raise SystemExit("没有找到 SVG 图块")
    summary = summarize(figures, backgrounds, dominants)
    limits = {
        "max_background_families": args.max_background_families,
        "max_dominant_families": args.max_dominant_families,
        "min_dominant_share": args.min_dominant_share,
        "max_lightness_spread": args.max_lightness_spread,
        "max_radii": args.max_radii, "max_strokes": args.max_strokes, "max_fonts": args.max_fonts,
    }
    problems = check(summary, limits)
    report = {"summary": summary, "limits": limits, "problems": problems, "ok": not problems}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        spread = summary["background_lightness_spread"]
        print(f'图 {summary["figures"]} 张  底色覆盖 {summary["background_coverage"]}/{summary["figures"]}'
              f'  已识别 {summary["background_families"]} 族  明度跨度 {spread if spread is not None else "待核"}')
        print(f'逐图主色 {summary["dominant_histogram"]}  一致率 {summary["dominant_top_share"]:.0%}')
        print(f'圆角带 {summary["radius_bands"]}  线宽带 {summary["stroke_bands"]}  字号层级 {summary["font_tiers"]}')
        status = "VI_OK"
        if problems:
            status = "VI_WARN" if args.report_only else "VI_FAIL"
        print(status)
        for problem in problems:
            print(f'  {problem["code"]}: {problem["detail"]}')
    return 0 if (not problems or args.report_only) else 1


if __name__ == "__main__":
    sys.exit(main())
