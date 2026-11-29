#!/usr/bin/env python3
"""统计同一篇文章配图的动效多样性并对照下限；不足即失败。

  python3 scripts/motion_audit.py article.md
  python3 scripts/motion_audit.py figures/ --json

只读输入。统计真动作占比、纯淡入淡出的图占比、主动作种数与画法种数。
主动作与画法无法从 SVG 可靠推断，需要计划文件提供；未提供时只报告可推断的两项。
"""

import argparse
import json
import pathlib
import re
import sys


SVG = re.compile(r"<svg\b.*?</svg>", re.S)
ANIM = re.compile(r"<(animate|animateTransform)\b([^>]*)>")


def figures_of(path):
    text = path.read_text(encoding="utf-8")
    return [text] if path.suffix.lower() == ".svg" else SVG.findall(text)


def constant(attrs):
    """整条轨道取值不变的不算动作。"""
    values = re.search(r'values="([^"]+)"', attrs)
    if not values:
        return False
    parts = [part.strip() for part in values[1].split(";")]
    return len(set(parts)) == 1


def classify(svg):
    real, fade = 0, 0
    for tag, attrs in ANIM.findall(svg):
        if constant(attrs):
            continue
        name = re.search(r'attributeName="([^"]+)"', attrs)
        if name and name[1] == "opacity":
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
    """从配图计划里读每张图的主动作与画法。单元格内可含多个词，图号归一为两位。"""
    if not plan_path:
        return {}, {}
    motions, styles = {}, {}
    text = plan_path.read_text(encoding="utf-8").replace("\\|", "\u0001")
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [cell.strip().replace("\u0001", "|") for cell in line.strip().strip("|").split("|")]
        if not cells or not re.fullmatch(r"\d+", cells[0]):
            continue
        number = cells[0].zfill(2)
        for cell in cells[1:]:
            # 按单元格里的出现位置取最先的词，多个词时结果稳定。
            hits = sorted((cell.find(word), word) for word in MOTION_WORDS if word in cell)
            if hits:
                motions.setdefault(number, hits[0][1])
                continue
            hits = sorted((cell.find(word), word) for word in STYLE_WORDS if word in cell)
            if hits:
                styles.setdefault(number, hits[0][1])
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

    real = fade = pure = 0
    for svg in svgs:
        r, f = classify(svg)
        real += r
        fade += f
        if r == 0 and f > 0:
            pure += 1
    total = real + fade
    motions, styles = read_plan(pathlib.Path(args.plan) if args.plan else None)

    summary = {
        "figures": len(svgs),
        "tracks": total,
        "real": real,
        "fade": fade,
        "real_share": round(real / total, 2) if total else 0,
        "pure_fade_figures": pure,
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
                         "detail": f'真动作 {real}/{total}，占 {real_share:.1%}，下限 {args.min_real:.0%}'})
    if pure_share > args.max_pure_fade:
        problems.append({"code": "TOO_MANY_PURE_FADE",
                         "detail": f'纯淡入图 {pure}/{len(svgs)}，占 {pure_share:.1%}，上限 {args.max_pure_fade:.0%}'})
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
        print(f'图 {summary["figures"]} 张  轨道 {total}  真动作 {real} ({summary["real_share"]:.0%})  '
              f'纯淡入图 {pure}/{summary["figures"]}')
        print(f'主动作 {summary["motion_kinds"]} 种 {sorted(set(motions.values()))}  '
              f'画法 {summary["style_kinds"]} 种 {sorted(set(styles.values()))}')
        print("MOTION_OK" if not problems else "MOTION_FAIL")
        for problem in problems:
            print(f'  {problem["code"]}: {problem["detail"]}')
        for note in notes:
            print(f'  备注: {note}')
    return 0 if (not problems or args.report_only) else 1


if __name__ == "__main__":
    sys.exit(main())
