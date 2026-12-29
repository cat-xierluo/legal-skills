#!/usr/bin/env python3
"""Compile one drawing and read its actual key states in an isolated browser."""

import argparse
import hashlib
import json
import re
import math
import sys
import tempfile
from pathlib import Path

from svg_motion import (ANIM, URL, XLINK, Invalid, ancestors, compile_svg, load_plan,
                        parse_svg, preview, publish_svg, tag, validate, visible_content)


# data-cue can mark a fixed reference as well as a target. Keeping their coordinate
# system common makes displacements and alignment comparable at both viewport sizes.
READ_FRAME = """async (svg, time) => {
  svg.pauseAnimations();
  svg.setCurrentTime(time);
  const layout = await measureSvgLayout(svg);
  const screenToCanvas = svg.getScreenCTM().inverse();
  const cues = [];
  for (const target of svg.querySelectorAll('[data-cue]')) {
    if (target.closest('defs,clipPath,marker,mask,symbol')) continue;
    const rect = target.getBoundingClientRect();
    const start = new DOMPoint(rect.left, rect.top).matrixTransform(screenToCanvas);
    const end = new DOMPoint(rect.right, rect.bottom).matrixTransform(screenToCanvas);
    let opacity = 1;
    for (let node = target; node !== svg.parentElement; node = node.parentElement) {
      const css = getComputedStyle(node);
      if (css.display === 'none' || css.visibility !== 'visible') opacity = 0;
      opacity *= Number(css.opacity);
    }
    const layer = target.querySelector(':scope > [data-motion-layer="translate"]');
    // Only translate a world-space deficit back to the track for unscaled axes.
    let translate;
    if (layer) {
      const world = screenToCanvas.multiply(target.getScreenCTM());
      if (Math.abs(world.a-1)+Math.abs(world.b)+Math.abs(world.c)+Math.abs(world.d-1)<0.00001) {
        const delta = screenToCanvas.multiply(layer.getScreenCTM());
        translate = [delta.e-world.e, delta.f-world.f].map(x=>+x.toFixed(2));
      }
    }
    cues.push({name:target.getAttribute('data-cue'), translate,
      clipped:!!target.closest('[clip-path],[mask]'),
      bounds:[start.x, start.y, end.x-start.x, end.y-start.y].map(x=>+x.toFixed(2)),
      opacity:+opacity.toFixed(3)});
  }
  const vb = svg.viewBox.baseVal;
  for (const cue of cues) {
    const [x,y,w,h] = cue.bounds;
    if (cue.opacity <= 0.001 || (w === 0 && h === 0)) continue;
    if (x+w < vb.x || y+h < vb.y || x > vb.x+vb.width || y > vb.y+vb.height) {
      layout.errors.push({kind:'cue-outside-canvas',id:cue.name});
    } else if (!cue.clipped && (x < vb.x-0.5 || y < vb.y-0.5 ||
                x+w > vb.x+vb.width+0.5 || y+h > vb.y+vb.height+0.5)) {
      layout.errors.push({kind:'cue-crosses-edge',id:cue.name});
    }
  }
  // A large group's empty space is harmless. Look for actual foreground
  // hits over text, not intersection between every pair of bounding boxes.
  const visible = new Set(cues.filter(c=>c.opacity>0.05).map(c=>c.name));
  const active = new Set(layout.items.map(item=>item.id));
  const nodes = [...svg.querySelectorAll('text,[data-layout-id]')];
  nodes.forEach((label,i)=>{
    if (label.localName!=='text') return;
    const id = label.getAttribute('data-layout-id') || label.id || 'text-'+i;
    if (!active.has(id)) return;
    const r = label.getBoundingClientRect();
    const count = Math.min(24, Math.max(3, Math.ceil(r.width/7)));
    for (let k=0;k<count;k++) {
      const x=r.left+r.width*(k+0.5)/count, y=r.top+r.height*0.5;
      const hit=document.elementFromPoint(x,y);
      if (!hit || !svg.contains(hit) || label.contains(hit) || hit.closest('text')) continue;
      const obj=hit.closest('[data-cue]');
      if (!obj || obj.contains(label)) continue;
      const name=obj.getAttribute('data-cue');
      if (visible.has(name) && getComputedStyle(hit).opacity>0.05) {
        layout.errors.push({kind:'cue-over-label',a:id,b:name});
        break;
      }
    }
  });
  return {time: layout.time, width: layout.width, cues,
    errors: layout.errors, warnings: layout.warnings};
}"""


def check_fixed(compiled, names):
    """Reject SMIL tracks affecting a named reference in this compiled scene."""
    if not names:
        return
    root = parse_svg(compiled)
    parents = {child: node for node in root.iter() for child in node}
    cues = {e.get("data-cue"): e for e in root.iter() if e.get("data-cue")}
    ids = {e.get("id"): e for e in root.iter() if e.get("id")}

    def references(item):
        # The compiler has already validated local hrefs and paint/clip URLs.
        for key, value in item.attrib.items():
            if key in ("href", f"{{{XLINK}}}href"):
                yield ids[value[1:]]
            elif key in ("fill", "stroke", "style", "clip-path", "mask",
                         "marker-start", "marker-mid", "marker-end"):
                for match in URL.finditer(value):
                    yield ids[match.group(2)[1:]]

    for name in names:
        node = cues.get(name)
        if node is None or not visible_content(node) or any(
                tag(a) in {"defs", "clipPath", "mask", "marker", "symbol"}
                for a in ancestors(node, parents)):
            raise ValueError(f"--fixed 找不到画面中的参照 {name}，请核对 data-cue")

        # A transform track can live in a compiler-created wrapper. Walk the
        # enclosing path, but never include animations on unrelated siblings.
        path = list(ancestors(node, parents))
        pending = [node]
        for parent in path[1:]:
            pending.extend(c for c in parent if tag(c) in ANIM)
            pending.extend(references(parent))
        seen = set()
        while pending:
            item = pending.pop()
            if item in seen:
                continue
            seen.add(item)
            if tag(item) in ANIM:
                target = next((a.get("data-cue") for a in ancestors(item, parents)
                               if a.get("data-cue")), name)
                raise ValueError(f"--fixed 参照 {name} 受 {target} 的 "
                                 f"{item.get('attributeName')} 轨道影响，请把变化移到独立对象")
            pending.extend(item)
            pending.extend(references(item))


def check_fixed_frames(report):
    """Use measured cue boxes and opacity to flag missing or hidden references."""
    names = report.get("fixed_cues")
    if not names:
        return
    for frame in report["frames"]:
        cues = {item["name"]: item for item in frame["cues"]}
        for name in dict.fromkeys(names):
            cue = cues.get(name)
            # A horizontal or vertical line can have one zero dimension.
            if not cue or cue["opacity"] <= 0.001 or not any(cue["bounds"][2:]):
                frame["errors"].append({"kind": "fixed-cue-hidden", "id": name})


def check_counts(source, expected):
    """Check explicitly numbered instances. Stable names make omissions visible."""
    if not expected:
        return
    def drawn(node):
        if tag(node) in {'defs', 'clipPath', 'mask', 'marker', 'symbol'}:
            return
        if node.get('data-cue') and visible_content(node):
            yield node.get('data-cue')
        for child in node:
            yield from drawn(child)

    cues = set(drawn(parse_svg(source)))
    for spec in expected:
        name, sep, count = spec.rpartition('=')
        if not name or not sep or not count.isdecimal() or int(count) < 1:
            raise ValueError("--count 应为 组名=原文总数，如 item=2")
        pattern = re.compile(re.escape(name) + r"-([1-9][0-9]*)")
        numbers = sorted(int(match[1]) for cue in cues if (match := pattern.fullmatch(cue)))
        if not numbers:
            prefixes = sorted({cue.rsplit("-", 1)[0] for cue in cues if re.search(r".+-[1-9][0-9]*$", cue)})
            if prefixes:
                raise ValueError(f"未找到编号组 {name}，图中已有 {prefixes[:8]}。若前缀填错，"
                                 "请用实际前缀和原文总数重跑 --count，无需改画或重命名。")
        if len(numbers) != int(count) or any(n != i for i, n in enumerate(numbers, 1)):
            raise ValueError(f"{name} 应从 1 连续编号到 {count}，实际编号 {numbers}。核对原文和 data-cue。")


def check_instances(report):
    """Flag identical occupied boxes within a declared count, not generic overlap."""
    prefixes = {spec.rsplit("=", 1)[0] for spec in report.get("count_checks", [])}
    if not prefixes:
        return
    for frame in report["frames"]:
        positions = {}
        for cue in frame["cues"]:
            group, _, number = cue["name"].rpartition("-")
            if group not in prefixes or not number.isdecimal() or cue["opacity"] <= 0.05:
                continue
            bounds = cue["bounds"]
            if bounds[2] <= 0 or bounds[3] <= 0:
                continue
            positions.setdefault((group, tuple(bounds)), []).append(cue["name"])
        for (_, bounds), names in positions.items():
            if len(names) > 1:
                frame["errors"].append({"kind":"coincident-items", "id":" / ".join(names),
                                        "bounds":list(bounds)})


def review_times(duration, requested, tracks=None):
    shots = requested if requested is not None else action_times(duration, tracks or [])
    if any(not math.isfinite(t) or t < 0 or t >= duration for t in shots):
        raise ValueError("取帧秒数应从 0 开始，小于本图周期")
    return sorted({0, *shots})


def action_times(duration, tracks, limit=16):
    """Select a bounded set of changing, held and switched states from tracks."""
    candidates = []
    latest = 0
    for track in tracks:
        frames = track["keyframes"]
        discrete = track.get("calcMode") == "discrete"
        for index in range(1, len(frames)):
            start, previous = frames[index - 1]
            end, current = frames[index]
            if previous == current:
                continue
            if discrete:
                if end < duration:
                    margin = min(0.02, (end - start) / 4, (duration - end) / 4)
                    candidates.extend([(6, end - margin), (6, end + margin)])
                    latest = max(latest, end)
                continue
            latest = max(latest, end)
            candidates.append((3, (start + end) / 2))
            if index + 1 < len(frames) and frames[index + 1][1] == current:
                hold_end = frames[index + 1][0]
                if hold_end < duration:
                    candidates.append((5, (end + hold_end) / 2))
    if latest < duration:
        candidates.append((7, (latest + duration) / 2))
    else:
        candidates.append((7, duration - 0.05))
    selected = [0.0]
    for _, moment in sorted(candidates, key=lambda item: (-item[0], item[1])):
        if 0 < moment < duration and all(abs(moment - shot) >= 0.025 for shot in selected):
            selected.append(moment)
            if len(selected) >= limit:
                break
    return sorted(selected)


def inspect(folder, html, duration, times):
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError as exc:
        raise RuntimeError("缺少 Python Playwright，请用本机浏览器打开 preview.html 复查") from exc

    frames = []
    try:
        with sync_playwright() as driver:
            engine = driver.chromium
            options = {"headless": True, "chromium_sandbox": True}
            if not Path(engine.executable_path).is_file():
                options["channel"] = "chrome"
            browser = engine.launch(**options)
            try:
                page = browser.new_page(viewport={"width": 920, "height": 1400})
                page.route("**/*", lambda route: route.abort())
                page.set_content(html)
                page.bring_to_front()
                svg = page.locator("#stage > svg")
                for width in (375, 800):
                    page.locator("select#width").select_option(str(width))
                    for at in sorted({*times, duration - 0.05, duration, duration + 0.05}):
                        row = svg.evaluate(READ_FRAME, at)
                        if abs(row["width"] - width) > 0.5 or abs(row["time"] - at) > 0.01:
                            raise RuntimeError(f"未能定位到 {width}px、{at:g} 秒")
                        if at in times:
                            row["image"] = f"{width}-{times.index(at):02}.png"
                            svg.screenshot(path=folder / row["image"])
                        frames.append(row)
                return {"browser": browser.version, "frames": frames}
            finally:
                browser.close()
    except Error as exc:
        raise RuntimeError(str(exc).splitlines()[0]) from exc


def source_hints(source):
    """Match the preview's text and layout ids to a short piece of source text."""
    root = parse_svg(source)
    labels = {}
    nodes = (n for n in root.iter() if n is not root and
             (tag(n) == "text" or "data-layout-id" in n.attrib))
    for i, node in enumerate(nodes):
        if tag(node) == "text":
            key = node.get("data-layout-id") or node.get("id") or f"text-{i}"
            labels[key] = " ".join("".join(node.itertext()).split())[:16]
    return labels, [float(n) for n in root.get("viewBox", "").replace(",", " ").split()]


def outside_note(frame, key, canvas):
    """Return a measured edge deficit in canvas units, not a local transform."""
    cue = next((c for c in frame.get("cues", []) if c["name"] == key), None)
    if not cue or len(canvas) != 4:
        return ""
    x, y, w, h = cue["bounds"]
    left, top, width, height = canvas
    if w > width or h > height:
        return f"{key} 比画布大，请调整占用范围或说明裁切意图。"
    deficits = [("右", left-x), ("左", x+w-left-width), ("下", top-y), ("上", y+h-top-height)]
    shifts = [f"向{d}至少 {math.ceil(n)}" for d, n in deficits if n > 0]
    if not shifts:
        return ""
    note = f"{key} 在 {frame['time']:.2f}s 需" + "、".join(shifts) + " 才能完整入画。"
    if cue.get("translate"):
        dx, dy = cue["translate"]
        for axis, value, low, high in (("x", dx, left-x, left+width-x-w),
                                        ("y", dy, top-y, top+height-y-h)):
            if low <= 0 <= high:
                continue
            start, end = math.ceil(value + low), math.floor(value + high)
            if start <= end:
                note += f" 此帧 {axis} 平移值 {value:g}，其他位置不动时可取 [{start}, {end}]，给描边留余量。"
    return note


def repair_note(report, source=None):
    """Give the artist one actionable example of each observed issue."""
    hints, canvas = source_hints(source) if source else ({}, [])

    def identify(key):
        text = hints.get(key.split("::run-")[0])
        return f"{key}「{text}」" if text else key

    groups = {}
    for frame in report["frames"]:
        for issue in frame["errors"]:
            key = issue["kind"]
            label = (identify(issue["id"]) if issue.get("id") else
                     " / ".join(identify(issue[k]) for k in ("a", "b") if issue.get(k)))
            groups.setdefault(key, {}).setdefault(label, (frame, issue))
    if not groups:
        return ""
    lines = ["请按原文修正图稿，保留正确的关系与数量。下列秒数是每类问题的首次样例。"]
    for kind, entries in groups.items():
        (frame, issue) = next(iter(entries.values()))
        labels = ", ".join(list(entries)[:8])
        lines.append(f"{frame['width']}px {frame['time']:.2f}s  {kind}  {labels}")
        if kind in {"cue-outside-canvas", "cue-crosses-edge"} and canvas:
            lines.append("以下是画布坐标中的缺口。先修最外层，共同位移只改一次，勿逐层叠加。")
            for sample, error in list(entries.values())[:4]:
                note = outside_note(sample, error["id"], canvas)
                if note:
                    lines.append(note)
        if kind == "coincident-items":
            lines.append(f"这些编号的包围盒完全重合 {issue['bounds']}。若需逐件辨认，请给每件分配不同的起点，"
                         "间距大于物件宽度或高度。用各自起点减落点求偏移，检查顺序。若有意重合，核对含义。")
        if kind == "small-text":
            if "fontPx" in issue:
                lines.append(f"首例实测 {issue['fontPx']:.1f} CSS px。")
            lines.append(f"最小字号要求为 {issue.get('minimum', 12):g} CSS px。"
                         "画布宽 800、手机宽 375 时，正常缩放的文字可用 28–34。删重复标签，给剩下的文字腾出空间。")
    if {"cue-outside-canvas", "cue-crosses-edge", "outside-viewport"} & groups.keys():
        lines.extend(["核对首帧、途中和停留位置。若出界只涉及一段平移，优先将这段的端点和停留值改到所给范围内。",
                      "若父子位移叠加导致出界，保留主要动作，把一起动的对象放在同一组。"
                      "子物件去掉独立位移。只让父组从小偏移移至 [0,0] 并停留。"])
    if "fixed-cue-hidden" in groups:
        lines.append("固定参照在抽帧中缺失、透明或没有尺寸。检查标记对象与外层的显示状态和尺寸。")
    if "cue-over-label" in groups:
        lines.append("标签中线有其他前景图形，检查字是否被遮。将标签移出运动经过的区域，或删去重复标注。")
    if "overlap-candidate" in groups:
        lines.append("打开对应时刻，拉开两行的基线。删掉复述画面动作的字和它的轨道。若有意叠放，核实前后层次。")
    lines.append("复看实物与参照的接触位置和移动方向。重新编译并在新目录复测，未解决处保留原始证据。")
    return "\n".join(lines) + "\n"


def visual_check(report):
    """Summarize the measured states; no inferred semantic pass or failure."""
    rows = ["交付前先遮住结论文字。按原文逐项看首帧、变化、结果，核对图形本身。"]
    for frame in report["frames"]:
        if frame["width"] != 375 or "image" not in frame:
            continue
        cues = [f"{c['name']} {c['bounds']}" for c in frame.get("cues", []) if c["opacity"] > 0.05]
        if cues:
            rows.append(f"{frame['time']:.2f}s 可见候选 [左,上,宽,高]  " + " · ".join(cues[:10]))
    rows.extend(["找出原文中变化前后相反的两个状态。哪两处轮廓或端点让人一眼分清？"
                 "按实际路径核接触、分离、越界或包含。差异太小就重排位置，不能只靠标签说明。",
                 "逐一比对运动停下和结果文字出现的秒数。动作尚未完成时，不要提前宣布结果。"
                 "移走遮挡主体的标注，检查复位。包围盒不能证明路径已经对齐。"])
    return "\n".join(rows) + "\n"


def summarize(report):
    for frame in report["frames"]:
        if frame["width"] == 375 and "image" in frame:
            print(f"{frame['time']:.2f}s  {frame['image']}")
            for cue in frame["cues"]:
                print(f"  {cue['name']}  {cue['bounds']}  透明度 {cue['opacity']}")
    if not report["loop"]:
        print("单次播放，结束后停在末帧。需要循环时改用 loop=true，复查复位。")
    for warning in report["validation"]["warnings"]:
        print("留意", warning)
    if report.get("repair_note"):
        print(report["repair_note"], end="")
    warnings = {warning["kind"] for frame in report["frames"] for warning in frame["warnings"]}
    if warnings:
        print("检查范围提示", ", ".join(sorted(warnings)))
    print("看图请读 visual-check.txt。请核对初态、途中、停留与复位，结论文字须和画面同步。")
    return "REVIEW" if report.get("repair_note") else "MEASURED"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skeleton", type=Path)
    parser.add_argument("timeline", type=Path)
    parser.add_argument("-o", "--output-dir", type=Path, required=True, help="新建试画目录")
    parser.add_argument("--count", action="append", metavar="NAME=N", help="核对 data-cue 的连续编号")
    parser.add_argument("--fixed", action="append", metavar="NAME",
                        help="本段中不应受轨道影响的 data-cue，可重复")
    parser.add_argument("--at", type=float, nargs="+", help="另选途中和停留秒数，自动包含首帧")
    args = parser.parse_args()
    try:
        plan = load_plan(args.timeline)
        compiled = compile_svg(args.skeleton.read_text(encoding="utf-8"), plan)
        check_counts(compiled, args.count)
        check_fixed(compiled, args.fixed)
        final = publish_svg(compiled)
        html = preview(compiled)
        duration = plan["duration"]
        times = review_times(duration, args.at, plan["tracks"])
        out = args.output_dir
        if out.exists():
            raise FileExistsError(f"目录已存在，请为新一轮使用新目录：{out}")
        out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out.parent) as temp:
            stage = Path(temp) / "result"
            stage.mkdir()
            (stage / "figure.svg").write_bytes(final.encode())
            (stage / "preview.html").write_bytes(html.encode())
            report = {"loop": plan.get("loop", True), "count_checks": args.count or [],
                      "fixed_cues": args.fixed or [],
                      "svg_sha256": hashlib.sha256(final.encode()).hexdigest(),
                      "compiled_sha256": hashlib.sha256(compiled.encode()).hexdigest(),
                      "validation": validate(final)}
            try:
                report.update(inspect(stage, html, duration, times))
                check_instances(report)
                check_fixed_frames(report)
                (stage / "visual-check.txt").write_text(visual_check(report), encoding="utf-8")
                report["repair_note"] = repair_note(report, compiled)
                if report["repair_note"]:
                    (stage / "review.txt").write_text(report["repair_note"], encoding="utf-8")
                status = summarize(report)
            except RuntimeError as exc:
                status = "NOT_VERIFIED"
                report["reason"] = str(exc)
                print("浏览器未完成实测", exc, file=sys.stderr)
            report["status"] = status
            (stage / "frames.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            if out.exists():
                raise FileExistsError(out)
            stage.rename(out)
        print(status, out)
        return 0 if status == "MEASURED" else 2
    except (OSError, ValueError, TypeError, Invalid, OverflowError, RecursionError) as exc:
        print("试画失败", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
