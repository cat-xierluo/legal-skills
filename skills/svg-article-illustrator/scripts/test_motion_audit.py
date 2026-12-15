"""motion_audit 的正反例。"""

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest


SCRIPT = pathlib.Path(__file__).with_name("motion_audit.py")

SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 450">
<rect width="800" height="450" fill="#F4F1EA"/>
<g>{anim}</g>
</svg>"""

FADE = '<animate attributeName="opacity" values="0;1;0" keyTimes="0;.5;1" dur="4.8s"/>'
MOVE = ('<animateTransform attributeName="transform" type="translate" values="0 0;100 0;0 0" '
        'keyTimes="0;.5;1" dur="4.8s"/>')


def write(directory, name, anims):
    path = pathlib.Path(directory) / name
    path.write_text(SVG.format(anim="".join(anims)), encoding="utf-8")
    return path


def write_plan(directory, rows):
    path = pathlib.Path(directory) / "plan.md"
    body = "# 计划\n\n| # | 位置 | 任务 | 主动作 | 结果 |\n|---|---|---|---|---|\n"
    body += "".join(f"| {number} | 段 | 任务 | {motion} | 结果 |\n" for number, motion in rows)
    path.write_text(body, encoding="utf-8")
    return path


class MotionAuditTests(unittest.TestCase):
    def run_audit(self, *paths, plan=None, extra=()):
        args = [sys.executable, str(SCRIPT), "--json", *extra, *map(str, paths)]
        if plan:
            args += ["--plan", str(plan)]
        result = subprocess.run(args, capture_output=True, text=True)
        return result, json.loads(result.stdout) if result.stdout.strip().startswith("{") else None

    def test_varied_set_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [write(tmp, "a.svg", [FADE, MOVE]), write(tmp, "b.svg", [MOVE, MOVE]),
                     write(tmp, "c.svg", [FADE]), write(tmp, "d.svg", [FADE, MOVE])]
            plan = write_plan(tmp, [("01", "交接"), ("02", "分流"), ("03", "累积"), ("04", "替换")])
            result, report = self.run_audit(*paths, plan=plan)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(report["ok"])

    def test_pure_fade_heavy_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [write(tmp, f"{i}.svg", [FADE, FADE]) for i in range(4)]
            paths.append(write(tmp, "4.svg", [FADE, MOVE]))
            result, report = self.run_audit(*paths)
            self.assertNotEqual(result.returncode, 0)
            codes = {p["code"] for p in report["problems"]}
            self.assertIn("TOO_FEW_REAL_MOTION", codes)
            self.assertIn("TOO_MANY_PURE_FADE", codes)
            self.assertEqual(report["summary"]["pure_fade_indices"], [1, 2, 3, 4])

    def test_short_set_respects_explicit_minimum(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [write(tmp, f"{i}.svg", [MOVE]) for i in range(3)]
            plan = write_plan(tmp, [(1, "分流"), (2, "替换"), (3, "累积")])
            result, report = self.run_audit(*paths, plan=plan)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(report["summary"]["motion_kinds"], 3)
            result, report = self.run_audit(*paths, plan=plan, extra=("--min-motions", "4"))
            self.assertEqual(result.returncode, 1)
            self.assertEqual(report["problems"][0]["code"], "TOO_FEW_MOTION_KINDS")

    def test_single_motion_kind_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [write(tmp, f"{i}.svg", [FADE, MOVE]) for i in range(4)]
            plan = write_plan(tmp, [(f"0{i}", "交接") for i in range(4)])
            result, report = self.run_audit(*paths, plan=plan)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("TOO_FEW_MOTION_KINDS", {p["code"] for p in report["problems"]})

    def test_xml_attributes_and_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            hidden = f"<!-- {MOVE} -->"
            single_quoted = FADE.replace('"', "'")
            still = MOVE.replace("100 0", "0e0 0").replace('"', "'")
            path = write(tmp, "input.svg", [hidden, single_quoted, still])
            _, report = self.run_audit(path, extra=("--report-only",))
            self.assertEqual(report["summary"]["real"], 0)
            self.assertEqual(report["summary"]["fade"], 1)
            self.assertEqual(report["summary"]["pure_fade_indices"], [1])

    def test_markdown_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = write(tmp, "a.svg", [FADE, MOVE])
            md = pathlib.Path(tmp) / "article.md"
            md.write_text("# 标题\n\n" + a.read_text(), encoding="utf-8")
            result, report = self.run_audit(md)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(report["summary"]["figures"], 1)

    def test_markdown_nested_svg_keeps_outer_figure(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = pathlib.Path(tmp) / "article.md"
            svg = SVG.format(anim="<svg>" + FADE + "</svg><!-- </svg> -->" + MOVE)
            md.write_text("# 标题\n\n" + svg + "\n\n" + SVG.format(anim=FADE), encoding="utf-8")
            result, report = self.run_audit(md, extra=("--report-only",))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(report["summary"]["figures"], 2)
            self.assertEqual(report["summary"]["real"], 1)
            self.assertEqual(report["summary"]["fade"], 2)
            self.assertEqual(report["summary"]["pure_fade_indices"], [2])

    def test_constant_transform_is_not_real_motion(self):
        with tempfile.TemporaryDirectory() as tmp:
            still = ('<animateTransform attributeName="transform" type="translate" values="0 0;0.0,0;0e0 0" '
                     'keyTimes="0;.5;1" dur="4.8s"/>')
            paths = [write(tmp, f"{i}.svg", [FADE, still]) for i in range(4)]
            result, report = self.run_audit(*paths)
            self.assertEqual(report["summary"]["real"], 0)
            self.assertEqual(report["summary"]["pure_fade_figures"], 4)
            self.assertIn("TOO_MANY_PURE_FADE", {p["code"] for p in report["problems"]})

    def test_plan_parsing_handles_escapes_and_mixed_cells(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = pathlib.Path(tmp) / "plan.md"
            plan.write_text(
                "# 计划\n\n| # | 阅读任务 | 画法 | 主动作 |\n|---|---|---|---|\n"
                "| 1 | 交接与界面节选 | 时间轴 \\| 数据条 | 交接 / 分流 |\n"
                "| 02 | 替换与结构示意 | 界面节选、时间轴 | 累积 |\n", encoding="utf-8")
            import importlib.util
            spec = importlib.util.spec_from_file_location("motion_audit", SCRIPT)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            motions, styles = module.read_plan(plan)
            self.assertEqual(motions, {"01": "交接", "02": "累积"})
            self.assertEqual(styles, {"01": "时间轴", "02": "界面节选"})

    def test_share_is_compared_before_rounding(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 11 真动作 / 56 轨道 = 19.64%，展示时会四舍五入成 20%，但必须判失败。
            paths = [write(tmp, f"a{i}.svg", [FADE, MOVE]) for i in range(11)]
            paths += [write(tmp, f"b{i}.svg", [FADE]) for i in range(34)]
            result, report = self.run_audit(*paths)
            self.assertEqual(report["summary"]["real"], 11)
            self.assertIn("TOO_FEW_REAL_MOTION", {p["code"] for p in report["problems"]})

    def test_report_only_never_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [write(tmp, f"{i}.svg", [FADE, FADE]) for i in range(4)]
            result, report = self.run_audit(*paths, extra=("--report-only",))
            self.assertEqual(result.returncode, 0)
            self.assertFalse(report["ok"])

    def test_staged_appearance_reported_even_with_transform_and_distinct_plan_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            appearances = (
                '<animate attributeName="opacity" values="0;0;1;1" '
                f'keyTimes="0;{start};{end};1" dur="4.8s" calcMode="{mode}"/>'
                for start, end, mode in ((".1", ".3", "linear"), (".3", ".5", "linear"),
                                         (".5", ".7", "discrete"))
            )
            svg = SVG.format(anim=MOVE + "".join(f"<g>{a}</g>" for a in appearances))
            paths = []
            for index in range(4):
                path = pathlib.Path(tmp) / f"{index}.svg"
                path.write_text(svg, encoding="utf-8")
                paths.append(path)
            plan = write_plan(tmp, [(1, "交接"), (2, "分流"), (3, "累积"), (4, "替换")])
            result, report = self.run_audit(*paths, plan=plan)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(report["ok"])
            self.assertEqual(report["summary"]["motion_kinds"], 4)
            hint, = report["review_hints"]
            self.assertEqual(hint["code"], "STAGED_APPEARANCE_REVIEW")
            self.assertEqual(hint["figures"],
                             [{"figure": i, "targets": 3, "onsets": 3} for i in range(1, 5)])
            plain = subprocess.run(
                [sys.executable, str(SCRIPT), "--report-only", "--plan", str(plan), *map(str, paths)],
                capture_output=True, text=True,
            )
            self.assertEqual(plain.returncode, 0, plain.stderr)
            self.assertIn("MOTION_REVIEW", plain.stdout.splitlines())
            self.assertNotIn("MOTION_OK", plain.stdout.splitlines())

    def test_nonadjacent_layout_reuse_prompts_review_without_rejecting_shared_scale(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "article.md"
            original = SVG.format(anim='<circle cx="180" cy="160" r="30" fill="red"/><text x="100" y="50">甲地</text>' + MOVE)
            different = original.replace('cx="180"', 'cx="350"')
            same_layout = original.replace("甲地", "乙地").replace("red", "blue").replace("4.8s", "3s")
            path.write_text("\n".join([original, different, same_layout]), encoding="utf-8")
            result, report = self.run_audit(path)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(report["ok"])
            hint, = report["review_hints"]
            self.assertEqual(hint["code"], "REUSED_LAYOUT_REVIEW")
            self.assertEqual(hint["figures"], [{"figure": 1}, {"figure": 3}])


    def test_transform_hidden_in_entrance_is_reviewed_but_separate_action_is_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            fade = '<animate attributeName="opacity" values="0;1;1;0" keyTimes="0;.2;.8;1" dur="4s"/>'
            move = ('<animateTransform attributeName="transform" type="translate" '
                    'values="0 12;0 0;0 0;0 12" keyTimes="0;0.20;.80;1" dur="4s"/>')
            mark = '<path d="M10 10H200" stroke="black"/>'
            entrance = SVG.format(anim=fade + '<g>' + mark + move + '</g>')
            active = entrance.replace("0 12;0 0;0 0;0 12", "0 12;0 0;50 0;0 12")
            unrelated = SVG.format(anim='<g>' + fade + mark + '</g><g>' + move + mark + '</g>')
            article = pathlib.Path(tmp) / "review.md"
            article.write_text("\n".join((entrance, active, unrelated)), encoding="utf-8")
            result, report = self.run_audit(article)
            self.assertEqual(result.returncode, 0)
            self.assertTrue(report["ok"])
            hints = {h["code"]: h["figures"] for h in report["review_hints"]}
            self.assertEqual(hints["TRANSFORMS_DURING_FADE_REVIEW"], [{"figure": 1}])
            self.assertEqual(hints["REUSED_LAYOUT_REVIEW"], [{"figure": 1}, {"figure": 2}])

    def test_simultaneous_appearance_and_two_state_replacement_are_not_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            simultaneous = "<g>" + FADE + "</g>"
            replacement = (
                '<g><animate attributeName="opacity" values="1;0;0" '
                'keyTimes="0;.5;1" dur="4.8s" calcMode="discrete"/></g>'
                '<g><animate attributeName="opacity" values="0;1;1" '
                'keyTimes="0;.5;1" dur="4.8s" calcMode="discrete"/></g>'
            )
            path = pathlib.Path(tmp) / "compare.svg"
            path.write_text(SVG.format(anim=MOVE + simultaneous * 3 + replacement),
                            encoding="utf-8")
            result, report = self.run_audit(path, extra=("--report-only",))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(report["review_hints"], [])


if __name__ == "__main__":
    unittest.main()
