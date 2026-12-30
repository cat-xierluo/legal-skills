"""Build observation points, never expected answers, from a validated SVG."""

import math
import xml.etree.ElementTree as ET

from svg_motion import ANIM, ID, require, tag


def process_steps(xml, checks):
    """Each independent observation holds until the next one. Probe both sides.

    SVG seeks use floats. An exact seek to a decimal switch can still show the
    previous state. Sample inside each interval, not on its shared boundary.
    """
    tracks = [e for e in ET.fromstring(xml).iter() if tag(e) in ANIM]
    require(tracks and checks[0]["at"] == 0, "--process 需要动态图和从 0 秒开始的连续观察")
    # The SVG profile guarantees a common duration, start and repeat policy.
    duration = float(tracks[0].get("dur")[:-1])
    loop = tracks[0].get("repeatCount") == "indefinite"
    require(checks[-1]["at"] <= duration and (not loop or checks[-1]["at"] < duration),
            "循环的预期只写一轮，复位点沿用初始读数")
    cuts = {s["at"] for s in checks}
    for node in tracks:
        cuts.update(round(float(t) * duration, 10) for t in node.get("keyTimes").split(";"))
    cuts = sorted(cuts)
    steps = []
    i = 0
    for a, b in zip(cuts, cuts[1:]):
        if b - a < .00001:
            raise RuntimeError("变化过密，浏览器不能可靠区分相邻时刻")
        if i + 1 < len(checks) and a >= checks[i + 1]["at"]:
            i += 1
        # Include even a very short recovery between two correct endpoints.
        times = {(a + b) / 2}
        for margin in (.001, .02):
            delta = min(margin, (b - a) / 4)
            times.update((a + delta, b - delta))
        steps.extend(dict(checks[i], at=t) for t in sorted(times))
    # When a trace starts at zero its painted length can still be zero
    # on the opening frame. The first interior probes must see that trace.
    steps.insert(0, dict(checks[0], opening=True))
    if loop:
        # Probe the first frame, both sides of the seam and the second cycle.
        steps += [dict(s, at=duration + s["at"]) for s in steps]
    else:
        steps.append(dict(checks[-1], at=duration))
    return steps


def validate_bindings(plan, used):
    """Link endpoints refer to evidence fields, not their current display order."""
    fields = plan["fields"]
    for name, field in fields.items():
        if "backing" in field:
            ids = field["backing"]
            require(isinstance(ids, list) and ids, f"{name} 需要至少一个底色矩形或组")
            for key in ids:
                require(isinstance(key, str) and ID.fullmatch(key) and key not in used, f"{name} 底色 id 无效或重复")
                used.add(key)
    if "relations" not in plan:
        return
    spec = plan["relations"]
    require(isinstance(spec, dict) and {"anchors", "source", "gap"} <= spec.keys()
            <= {"anchors", "source", "gap", "group"}, "relations 需要 anchors、source、gap，可选 group")
    require(isinstance(spec["source"], str) and spec["source"].strip(), "relations 需要独立的关系依据")
    gap = spec["gap"]
    require(type(gap) in (int, float) and math.isfinite(gap) and gap >= 0, "gap 应为非负图内距离")
    anchors = spec["anchors"]
    require(isinstance(anchors, list) and len(anchors) >= 2 and
            all(isinstance(a, str) and a in fields for a in anchors) and len(set(anchors)) == len(anchors),
            "anchors 需要至少两个不重复的已声明字段")
    if "group" in spec:
        require(isinstance(spec["group"], str) and ID.fullmatch(spec["group"]) and spec["group"] not in used,
                "group 需要独立的连线组 id")
    for step in plan["checks"]:
        pairs = []
        for key in ("pairs", "drawing"):
            edges = step.get(key, [])
            require(isinstance(edges, list), f"{key} 应为有向字段对的列表")
            for edge in edges:
                require(isinstance(edge, list) and len(edge) == 2 and edge[0] != edge[1]
                        and all(a in anchors for a in edge) and edge not in pairs,
                        f"{step['at']:g}s 未知、重复或自连的字段对 {edge!r}")
                pairs.append(edge)
        step["relations"] = spec


def bindings(fields, checks):
    info = {}
    if "relations" in checks[0]:
        info["relations"] = checks[0]["relations"]
        info["anchors"] = [fields[a]["ids"] for a in info["relations"]["anchors"]]
    backing = [{"name": n, "ids": f["ids"], "markers": f["backing"]}
               for n, f in fields.items() if "backing" in f]
    if backing:
        info["backing"] = backing
    return info


def compare_bindings(fields, step, frame):
    errors = []
    for item in frame.get("backing", []):
        if not item["bound"]:
            name = item["name"]
            errors.append({"field": name, "source": fields[name]["source"],
                           "reason": "可见底色不唯一或未覆盖对应文字", "observed": item})
    if "relations" in step:
        spec = step["relations"]
        for partial, key in [(False, "pairs"), (True, "drawing")]:
            rows = [r for r in frame["paths"] if r["partial"] == partial]
            observed = [r["pair"] for r in rows if r["pair"]]
            expected = step.get(key, [])
            if partial and step.get("opening"):
                expected = [pair for pair in expected if pair in observed]
            if (sorted(observed) != sorted(expected) or
                    any(not r["pair"] or r["crossed"] or r["outside"] for r in rows)):
                errors.append({"field": key, "source": spec["source"], "expected": step.get(key, []),
                               "observed": rows, "reason": "连线缺失、多出、落点不明、穿过其他候选或越界"})
    return errors
