"""Small counterexamples that keep the original text (and often the last frame)."""
from contextlib import ExitStack
import json
import unittest

from browser_helpers import browser_available, measurement_page
import check_states as cs
from state_probes import process_steps
from test_check_states import field, label, step, svg


def animation(times, values, *, repeat="1", attr="opacity", mode="discrete"):
    return (f'<animate attributeName="{attr}" dur="4s" begin="0s" fill="freeze" '
            f'repeatCount="{repeat}" calcMode="{mode}" keyTimes="{times}" values="{values}"/>')


def decode(plan):
    return cs.read_plan(json.dumps(plan, ensure_ascii=False))


def records(words, pairs):
    return {"fields": {key: field(key) for key in words},
            "relations": {"anchors": list(words), "source": "独立记录的对应范围", "gap": 20},
            "checks": [{"at": 0, "values": words, "pairs": pairs}]}


def edge(d, extra="", children=""):
    return f'<path d="{d}" fill="none" stroke="#234" stroke-width="2" {extra}>{children}</path>'


class InputTests(unittest.TestCase):
    def test_closed_set_includes_explicit_absence(self):
        plan = records({"x": "X", "y": "Y"}, [])
        decode(plan)
        for invalid in (None, [["x", "z"]], [["x", "x"]], [["x", "y"]] * 2):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                decode(dict(plan, checks=[dict(plan["checks"][0], pairs=invalid)]))
        for bad in ({"anchors": ["x", "x"]}, {"source": ""}, {"gap": -2},
                    {"gap": True}, {"gap": float("nan")}, {"group": "x"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                decode(dict(plan, relations=dict(plan["relations"], **bad)))
        del plan["checks"][0]["pairs"]
        with self.assertRaises(ValueError):
            decode(plan)

    def test_unbound_backing_or_path_group_is_invalid(self):
        plan = records({"x": "X", "y": "Y"}, [])
        plan["relations"]["group"] = "edges"
        text = label("x", "X") + label("y", "Y", 150)
        for body in ("", '<g id="edges"><rect width="22" height="22"/></g>'):
            with self.assertRaises(ValueError):
                cs.prepare(svg(body + text).encode(), *decode(plan))
        plan = {"fields": {"x": field("x", backing=["mark"])}, "checks": [step(0, x="X")]}
        with self.assertRaises(ValueError):
            cs.prepare(svg(text).encode(), *decode(plan))

    def test_interval_mode_cannot_infer_initial_or_static_state(self):
        source = svg(label("s", "X" + animation("0;1", "0;1")))
        for doc, checks in [(source, [step(.2, s="X")]), (svg(label("s", "X")), [step(0, s="X")])]:
            with self.assertRaises(ValueError):
                process_steps(doc, checks)


class ProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not browser_available():
            raise unittest.SkipTest("需要本机 Chromium")
        stack = ExitStack()
        cls.addClassCleanup(stack.close)
        cls.page, _ = stack.enter_context(measurement_page())

    def measure(self, plan, source, *, process=False, paper=None):
        fields, checks = decode(plan)
        documents = {"figure": cs.prepare(source.encode(), fields, checks)}
        if paper is not None:
            documents["static"] = cs.prepare(paper.encode(), fields, checks, True)
        return cs.measure(self.page, fields, checks, documents, process=process)

    def good(self, *args, **kwargs):
        frames = self.measure(*args, **kwargs)
        self.assertTrue(frames)
        self.assertFalse([f for f in frames if f["errors"]][:1])
        return frames

    def bad(self, *args, **kwargs):
        errors = [f for f in self.measure(*args, **kwargs) if f["errors"]]
        self.assertEqual({f["width"] for f in errors}, {375, 800})
        return errors

    def ledger(self, line, plan=None):
        words = {"ref": "Q-71", "a": "Q-17", "b": "Q-71"}
        text = "".join(label(k, v, 78, y, 'text-anchor="end"') for (k, v), y in zip(words.items(), (34, 91, 148)))
        return plan or records(words, [["ref", "b"]]), svg(text + line)

    def test_wrong_endpoint_with_exactly_the_same_words(self):
        self.good(*self.ledger(edge("M89 26H140V140H89")))
        errors = self.bad(*self.ledger(edge("M89 26H140V83H89")))
        self.assertEqual(errors[0]["paths"][0]["pair"], ["ref", "a"])

    def test_correct_endpoints_but_crossing_a_competing_label(self):
        self.good(*self.ledger(edge("M89 26H140V140H89")))
        errors = self.bad(*self.ledger(edge("M89 26H140V83H44V105H140V140H89")))
        self.assertEqual(errors[0]["paths"][0]["crossed"], ["a"])

    def test_extra_anonymous_line_when_no_target_is_supported(self):
        plan, empty = self.ledger("")
        plan["checks"][0].update(values={"ref": "无号", "a": "Q-17", "b": "Q-71"}, pairs=[])
        empty = empty.replace("Q-71", "无号", 1)
        self.good(plan, empty)
        self.bad(plan, empty.replace("</svg>", edge("M89 26H140V140H89") + "</svg>"))

    def transcript(self, missing):
        words = {"q": "缺音" if missing else "何时", "a": "今日", "r": "何地", "b": "待定"}
        pairs = [["r", "b"]] if missing else [["q", "a"], ["r", "b"]]
        text = "".join(label(k, v, 80, 34 + i*40) for i, (k, v) in enumerate(words.items()))
        return records(words, pairs), text + edge("M69 106H51V146H69")

    def test_reply_assigned_to_next_question(self):
        plan, body = self.transcript(False)
        self.good(plan, svg(body + edge("M69 26H51V66H69")))
        self.bad(plan, svg(body + edge("M69 66H51V106H69")))

    def test_missing_question_does_not_cancel_other_pair(self):
        plan, body = self.transcript(True)
        self.good(plan, svg(body))
        self.bad(plan, svg(body + edge("M69 26H51V66H69")))
        self.bad(plan, svg(body.split("<path")[0]))

    def test_short_reversal_missed_by_point_checks(self):
        plan = {"fields": {"remote": field("shown", "early")},
                "checks": [step(t, remote="原值") for t in (0, 2.5, 3.5)]}
        def scene(mid):
            a = animation("0;0.6625;0.7125;1", "1;0;1;1")
            b = animation("0;0.6625;0.7125;1", "0;1;0;0")
            return svg(label("shown", "原值" + a) + label("early", mid + b))
        self.good(plan, scene("变更"))
        self.good(plan, scene("原值"), process=True)
        errors = self.bad(plan, scene("变更"), process=True)
        self.assertTrue(all(2.65 <= f["time"] < 2.85 for f in errors))
        self.assertTrue(any(abs(f["time"] - 2.75) < .001 for f in errors))

    def test_selected_text_and_background_disagree(self):
        plan = {"fields": {"tool": field("sel", backing=["pick"])}, "checks": [step(0, tool="校对")]}
        def scene(x):
            return svg(f'<g id="pick"><rect fill="#efe" x="{x}" y="10" width="120" height="50"/>'
                       + label("sel", "校对", 226) + label("other", "查找", 50) + "</g>")
        self.good(plan, scene(201))
        self.bad(plan, scene(20))
        errors = self.bad(plan, scene(201), paper=scene(20))
        self.assertTrue(all(f["kind"] == "static" for f in errors))

    def test_decimal_seek_does_not_land_in_previous_state(self):
        plan = {"fields": {"v": field("off", "on")},
                "checks": [step(1.299, v="关"), step(1.3, v="开"), step(2.799, v="开"), step(2.8, v="关")]}
        def scene(time):
            times = f"0;{time};.7;1"
            return svg(label("off", "关" + animation(times, "1;0;1;1"))
                       + label("on", "开" + animation(times, "0;1;0;0")))
        self.good(plan, scene(".325"))
        self.bad(plan, scene(".32501"))

    def test_trace_starts_at_zero_but_cannot_stay_invisible(self):
        plan, _ = self.ledger("")
        last = plan["checks"][0]
        plan["checks"] = [dict(last, pairs=[], drawing=last["pairs"]), dict(last, at=2)]
        def scene(delay):
            attr = 'pathLength="100" stroke-dasharray="100 100" stroke-dashoffset="100"'
            anim = animation("0;.5;1" if not delay else "0;.05;.5;1",
                             "100;0;0" if not delay else "100;100;0;0",
                             attr="stroke-dashoffset", mode="linear")
            return self.ledger(edge("M89 26H140V140H89", attr, anim))[1]
        self.good(plan, scene(False), process=True)
        self.bad(plan, scene(True), process=True)

    def test_two_cycles_and_simultaneous_changes(self):
        plan = {"fields": {"x": field("l", "r"), "y": field("p", "q")},
                "checks": [step(0, x="甲", y="左"), step(2.1, x="乙", y="右")]}
        def scene(fraction):
            def word(key, value, old, t, y):
                return label(key, value + animation(f"0;{t};1", "1;0;0" if old else "0;1;1",
                                                    repeat="indefinite"), y=y)
            return svg(word("l", "甲", True, .525, 48) + word("r", "乙", False, .525, 48)
                       + word("p", "左", True, fraction, 108) + word("q", "右", False, fraction, 108))
        frames = self.good(plan, scene(.525), process=True)
        self.assertTrue(any(f["time"] > 7.9 for f in frames))
        errors = self.bad(plan, scene(.52), process=True)
        self.assertEqual({int(f["time"] // 4) for f in errors}, {0, 1})

    def test_reveal_is_distinct_from_arrival_and_paper(self):
        plan, source = self.ledger("")
        last = plan["checks"][0]
        plan["checks"] = [dict(last, pairs=[]), dict(last, at=1, pairs=[], drawing=last["pairs"]),
                          dict(last, at=3)]
        attr = 'pathLength="100" stroke-dasharray="100 100" stroke-dashoffset="100"'
        trace = animation("0;.25;.75;1", "100;100;0;0", attr="stroke-dashoffset", mode="linear")
        lane = "M89 26H140V140H89"
        source = source.replace("</svg>", edge(lane, attr, trace) + "</svg>")
        paper = self.ledger(edge(lane))[1]
        self.good(plan, source, process=True, paper=paper)
        self.bad(plan, source.replace(";.75;", ";.70;"), process=True)
        errors = self.bad(plan, source, process=True, paper=paper.replace("V140", "V83"))
        self.assertTrue(all(f["kind"] == "static" for f in errors))

    def test_transformed_paths_direction_duplicate_and_dangling(self):
        plan, _ = self.ledger("")
        plan["relations"]["group"] = "wires"
        def render(d):
            return self.ledger('<g id="wires" transform="translate(20 0)">' + d + '</g>')[1]
        line = '<polyline fill="none" stroke="#333" points="69,26 120,26 120,140 69,140"/>'
        self.good(plan, render(line))
        self.bad(plan, render(line * 2))
        self.bad(plan, render(edge("M69 140H120V26H69")))
        self.bad(plan, render(line + '<line x1="27" y1="96" x2="200" y2="105" stroke="#333"/>'))

    def test_dangling_is_not_proof_of_no_relation(self):
        plan, base = self.ledger("")
        plan["checks"][0]["pairs"] = []
        self.good(plan, base)
        loose = base.replace("</svg>", edge("M89 26H270V75") + "</svg>")
        with self.assertRaisesRegex(RuntimeError, "一端"):
            self.measure(plan, loose)

    def test_reused_line_cannot_pass_as_an_empty_relation(self):
        plan, empty = self.ledger("")
        plan["checks"][0]["pairs"] = []
        defs = ('<defs><g id="links">' + edge("M89 26H140V140H89") +
                '</g><rect id="badge" x="270" y="74" width="40" height="20"/></defs>')
        def render(extra):
            return empty.replace("</svg>", defs + extra + "</svg>")
        self.good(plan, render('<use href="#badge"/>'))
        self.good(plan, render('<use href="#links" display="none"/>'))
        self.good(plan, render('<use href="#links" opacity="0"/>'))
        with self.assertRaisesRegex(RuntimeError, "use"):
            self.measure(plan, render('<defs><use id="copy" href="#links"/></defs><use href="#copy"/>'))
        with self.assertRaisesRegex(RuntimeError, "use"):
            self.measure(plan, render('<use href="#links"/>'))
        with self.assertRaisesRegex(RuntimeError, "use"):
            self.measure(plan, render('<use href="#ref" x="165"/>'))

    def test_marker_direction_cannot_be_certified_from_traversal_order(self):
        marker = ('<defs><marker id="arr" orient="auto"><path d="M9 0L0 5L9 10Z"/>'
                  '</marker></defs>')
        plan, source = self.ledger(marker + edge("M89 26H140V140H89", 'marker-start="url(#arr)"'))
        with self.assertRaisesRegex(RuntimeError, "箭头"):
            self.measure(plan, source)

    def test_rotated_thin_backing_does_not_cover_selected_word(self):
        plan = {"fields": {"tool": field("sel", backing=["mark"])}, "checks": [step(0, tool="校对")]}
        tilt = '<rect id="mark" x="30" y="73" width="180" height="14" transform="rotate(40 120 80)"/>'
        text = label("sel", "校对", 100, 88)
        self.bad(plan, svg(tilt + text))
        self.good(plan, svg(tilt.replace('y="73"', 'y="22"').replace('height="14"', 'height="116"') + text))


if __name__ == "__main__":
    unittest.main()
