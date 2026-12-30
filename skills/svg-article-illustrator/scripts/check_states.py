#!/usr/bin/env python3
"""Compare a delivered SVG with independently recorded states and relations."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

from browser_helpers import measurement_page
from state_probes import bindings, compare_bindings, process_steps, validate_bindings
from svg_motion import ANIM, ID, checked, require, tag


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, f"预期表有重复键 {key!r}")
        obj[key] = value
    return obj


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def read_plan(data):
    plan = json.loads(data, object_pairs_hook=unique_object)
    require(isinstance(plan, dict) and {"fields", "checks"} <= plan.keys() <= {"fields", "checks", "relations"}, "需要 fields 和 checks")
    fields, checks = plan["fields"], plan["checks"]
    require(isinstance(fields, dict) and fields, "fields 不能为空")
    used = set()
    for name, field in fields.items():
        require(nonempty(name) and isinstance(field, dict) and
                set(field) <= {"ids", "source", "row", "column", "backing"}, f"无效字段 {name!r}")
        ids = field.get("ids")
        require(nonempty(field.get("source")), f"{name} 缺少核对依据 source")
        require(isinstance(ids, list) and ids, f"{name} 缺少文字 id")
        for key in ids:
            require(nonempty(key) and ID.fullmatch(key) and key not in used, f"{name} 无效或重复 id {key!r}")
            used.add(key)
        for axis in ("row", "column"):
            if axis in field:
                ref = field[axis]
                require(nonempty(ref) and ref != name and ref in fields, f"{name} 的 {axis} 参照无效")
    require(isinstance(checks, list) and checks, "checks 不能为空")
    required = {"at", "values"}
    if "relations" in plan:
        required.add("pairs")
    permitted = required | ({"drawing"} if "relations" in plan else set())
    previous = -1
    for step in checks:
        require(isinstance(step, dict) and required <= step.keys() <= permitted,
                "每项检查需要 at 和 values，核连线时逐项提供 pairs，可选 drawing")
        at, values = step["at"], step["values"]
        require(type(at) in (int, float) and math.isfinite(at) and at >= 0 and at > previous,
                "at 应为递增的非负秒数")
        previous = at
        require(isinstance(values, dict) and values.keys() == fields.keys() and
                all(nonempty(value) for value in values.values()), f"{at:g}s 须逐项给出文字，包括未变项")
    validate_bindings(plan, used)
    return fields, checks


def prepare(data, fields, checks, paper=False):
    root = checked(data.decode("utf-8"), allow_static=True)
    animations = [node for node in root.iter() if tag(node) in ANIM]
    if paper:
        require(not animations, "静态对照稿仍含动效")
    elif animations:
        duration = max(float(node.get("dur")[:-1]) for node in animations)
        require(checks[-1]["at"] <= duration, "核对时点超过动画时长")
    else:
        require(checks[-1]["at"] == 0, "静态原图只核对 0 秒")
    nodes = {e.get("id"): e for e in root.iter() if e.get("id")}
    for name, field in fields.items():
        found = [key for key in field["ids"] if key in nodes]
        require(found and (paper or found == field["ids"]), f"{name} 缺少指定的文字 id")
        for key in found:
            node = nodes[key]
            require(tag(node) == "text" and all(tag(c) in ANIM for c in node),
                    f"{key} 需要独立的纯文字 text")
        if "backing" in field:
            markers = [nodes[i] for i in field["backing"] if i in nodes]
            require(markers and (paper or len(markers) == len(field["backing"])), f"{name} 缺少底色")
            for marker in markers:
                require(tag(marker) == "rect" or (tag(marker) == "g" and
                        sum(tag(e) == "rect" for e in marker.iter()) == 1), f"{name} 底色需要单个矩形")
    group = checks[0].get("relations", {}).get("group")
    if group:
        require(group in nodes and tag(nodes[group]) == "g" and
                all(tag(e) in {"g", "path", "line", "polyline", "title", "desc"} | ANIM
                    for e in nodes[group].iter()), "group 需要只含独立线条的 g")
    if paper:
        require(not checks[-1].get("drawing"), "纸稿对应的末次记录不能仍在描线")
    return ET.tostring(root, encoding="unicode")


# Parse the validated XML as SVG, never interpolate source or selectors into JS.
MOUNT = """([xml, width]) => {
  const doc = new DOMParser().parseFromString(xml, 'image/svg+xml');
  const svg = document.importNode(doc.documentElement, true);
  document.body.replaceChildren(svg);
  svg.style.width = width + 'px';
  svg.style.height = 'auto';
  svg.pauseAnimations();
}"""

READ = """async ([time, ids, spec]) => {
  const svg = document.body.firstElementChild;
  // setCurrentTime takes a float. Rounding 1.3 down can seek to the
  // preceding discrete state. Use the first representable float >= time.
  const seek = new Float32Array([time]);
  if (seek[0] < time) new Uint32Array(seek.buffer)[0] += 1;
  svg.setCurrentTime(seek[0]);
  await measureSvgLayout(svg);
  const box = svg.getBoundingClientRect();
  const labels = [];
  for (const key of ids) {
    const el = document.getElementById(key);
    if (!el || el.closest('defs,clipPath,marker,mask,symbol')) continue;
    const r = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    // Browsers serialize transparent sRGB fills as rgba(r, g, b, 0).
    const rgba = style.fill.match(/^rgba[(].*, *([0-9.]+)[)]$/);
    const opacity = svgElementOpacity(el, svg) ?? 0;
    const alpha = opacity * Number(style.fillOpacity) * (rgba ? Number(rgba[1]) : 1);
    if (alpha<=0.05 || r.width<=0 || r.height<=0 || style.fill==='none') continue;
    const inside = r.left>=box.left-.5 && r.right<=box.right+.5 &&
                   r.top>=box.top-.5 && r.bottom<=box.bottom+.5;
    labels.push({id:key, value:el.textContent.trim().replace(/[ \\n\\r\\t]+/g,' '), inside,
      x:r.left+r.width/2, y:r.top+r.height/2, w:r.width, h:r.height});
  }
  return {width:box.width, time:svg.getCurrentTime(), labels,
          ...(spec ? measureBindings(svg, labels, spec) : {})};
}"""


def compare(fields, values, labels, alignment):
    """Check text first. Row/column references apply to the chosen result only."""
    errors, visible = [], {}
    lookup = {label["id"]: label for label in labels}
    for name, field in fields.items():
        matches = [lookup[key] for key in field["ids"] if key in lookup]
        if len(matches) != 1 or matches[0]["value"] != values[name] or not matches[0]["inside"]:
            errors.append({"field": name, "source": field["source"], "expected": values[name],
                           "observed": matches, "reason": "文字、可见数量或画布边界不符"})
        else:
            visible[name] = matches[0]
    if alignment:
        for name, a in visible.items():
            for axis, center, size in (("row", "y", "h"), ("column", "x", "w")):
                ref = fields[name].get(axis)
                if ref in visible:
                    b = visible[ref]
                    if abs(a[center] - b[center]) > b[size] / 2:
                        errors.append({"field": name, "source": fields[name]["source"], "reference": ref,
                                       "reason": f"{axis} 对齐不符", "centers": [a[center], b[center]]})
    return errors


def measure(page, fields, checks, documents, *, process=False):
    ids = [key for field in fields.values() for key in field["ids"]]
    frames = []
    page.add_script_tag(path=Path(__file__).with_name("measure_layout.js"))
    spec = bindings(fields, checks)
    if spec:
        page.add_script_tag(path=Path(__file__).with_name("measure_bindings.js"))
    figure_steps = process_steps(documents["figure"], checks) if process else checks
    for kind, xml in documents.items():
        steps = figure_steps if kind == "figure" else [dict(checks[-1], at=0)]
        for width in (375, 800):
            page.evaluate(MOUNT, [xml, width])
            for step in steps:
                at = step["at"]
                result = page.evaluate(READ, [at, ids, spec or None])
                if "unverified" in result:
                    raise RuntimeError(result["unverified"])
                if abs(result["width"] - width) > 0.5 or abs(result["time"] - at) > 0.001:
                    raise RuntimeError(f"无法定位 {kind} {width}px {at:g}s")
                result["kind"] = kind
                result["errors"] = compare(fields, step["values"], result["labels"], process or at == steps[-1]["at"])
                if spec:
                    result["errors"].extend(compare_bindings(fields, step, result))
                frames.append(result)
    return frames


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("figure", type=Path, help="待交付的 SVG")
    parser.add_argument("plan", type=Path, help="据原材料独立编写的预期表 JSON")
    parser.add_argument("--static", type=Path, help="与最后一次取样对读的静态 SVG")
    parser.add_argument("--process", action="store_true", help="以连续区间核查实际动画的变化前后与区间内部")
    args = parser.parse_args()
    report = {"scope": "指定时点的文字、数量、画布边界和声明的对齐关系，未判断来源真伪或完整视觉效果"}
    try:
        inputs = {"figure": args.figure.read_bytes(), "plan": args.plan.read_bytes()}
        if args.static:
            inputs["static"] = args.static.read_bytes()
        report["sha256"] = {name: hashlib.sha256(data).hexdigest() for name, data in inputs.items()}
        fields, checks = read_plan(inputs["plan"])
        if args.process or bindings(fields, checks):
            report["mode"] = "intervals" if args.process else "points"
            report["scope"] = ("实测取样的文字、声明的对齐、底色矩形与候选线条。"
                               "未验证来源、遮挡、未采样瞬间或其他宿主。")
        documents = {k: prepare(data, fields, checks, k == "static")
                     for k, data in inputs.items() if k != "plan"}
        with measurement_page() as (page, version):
            report["browser"] = version
            report["frames"] = measure(page, fields, checks, documents, process=args.process)
        report["status"] = "MISMATCH" if any(f["errors"] for f in report["frames"]) else "MATCH"
    except RuntimeError as exc:
        report.update(status="NOT_VERIFIED", reason=str(exc))
    except (OSError, ValueError, TypeError, OverflowError, RecursionError) as exc:
        report.update(status="INVALID", reason=str(exc))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return {"MATCH": 0, "MISMATCH": 1, "INVALID": 1, "NOT_VERIFIED": 2}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
