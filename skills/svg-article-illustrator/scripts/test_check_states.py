"""Exercise state readback on declared fields, including misleading near misses."""
from contextlib import ExitStack, nullcontext, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import check_states
from browser_helpers import browser_available, measurement_page


def field(*ids, **other):
    return {"ids": list(ids), "source": "记录第 2 行", **other}


def step(at, **values):
    return {"at": at, "values": values}


def svg(body):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 180" '
            'style="width:100%;height:auto;display:block">' + body + '</svg>')


def label(key, text, x=20, y=42, extra=""):
    return f'<text id="{key}" x="{x}" y="{y}" font-size="22" {extra}>{text}</text>'


class StateCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.fields = {"code": field("ident"), "value": field("val", row="code")}
        self.checks = [step(0, code="L3", value="已入库")]
        self.good = svg(label("ident", "L3") + label("val", "已入库", 145))

    def run_cli(self, source, paper=None):
        figure, plan, static = [self.root / n for n in ("figure.svg", "plan.json", "paper.svg")]
        figure.write_text(source, encoding="utf-8")
        plan.write_text(json.dumps({"fields": self.fields, "checks": self.checks}), encoding="utf-8")
        argv = ["check_states", str(figure), str(plan)]
        if paper is not None:
            static.write_text(paper, encoding="utf-8")
            argv.extend(["--static", str(static)])
        out = io.StringIO()
        with patch.object(sys, "argv", argv), redirect_stdout(out):
            code = check_states.main()
        report = json.loads(out.getvalue())
        self.assertEqual(figure.read_text(encoding="utf-8"), source)
        self.assertEqual(code, {"MATCH": 0, "MISMATCH": 1, "INVALID": 1, "NOT_VERIFIED": 2}[report["status"]])
        return report


class StateTests(StateCase):
    def test_reject_ambiguous_or_incomplete_plans(self):
        for fields, checks in [
            ({}, []), (self.fields, []),
            ({"code": field("a"), "value": field("a")}, self.checks),
            ({"code": field("a", column="other"), "value": field("b")}, self.checks),
            ({"code": field("a", source=" "), "value": field("b")}, self.checks),
            (self.fields, [step(0, code="L3")]), (self.fields, self.checks * 2),
            (self.fields, [step(t, code="L3", value="已入库") for t in (1, 0)]),
        ]:
            with self.subTest(fields=fields, checks=checks), self.assertRaises(ValueError):
                check_states.read_plan(json.dumps({"fields": fields, "checks": checks}))
        with self.assertRaisesRegex(ValueError, "重复键"):
            check_states.read_plan('{"fields": {}, "fields": {}, "checks": []}')

    def test_validate_input_before_browser(self):
        with patch.object(check_states, "measurement_page") as launch:
            for source in [self.good.replace('id="val"', 'id="absent"'),
                           self.good.replace("L3", "<tspan>L3</tspan>"),
                           self.good.replace("</svg>", '<script/></svg>'),
                           self.good.replace('id="val"', 'id="ident"')]:
                self.assertEqual(self.run_cli(source)["status"], "INVALID")
            for at in (-1, True, .5, float("nan"), float("inf")):
                self.checks[0]["at"] = at
                self.assertEqual(self.run_cli(self.good)["status"], "INVALID")
            launch.assert_not_called()

    def test_unavailable_browser_cannot_approve_a_drawing(self):
        with patch.object(check_states, "measurement_page", side_effect=RuntimeError("offline")):
            report = self.run_cli(self.good)
        self.assertEqual(report["status"], "NOT_VERIFIED")
        self.assertNotIn("frames", report)

    def test_two_visible_alternatives_fail_even_if_words_match(self):
        fields = {"a": field("a0", "a1")}
        labels = [{"id": key, "value": "已收", "inside": True} for key in ["a0", "a1"]]
        self.assertTrue(check_states.compare(fields, {"a": "已收"}, labels, True))
        self.assertFalse(check_states.compare(fields, {"a": "已收"}, labels[:1], True))

    def test_alignment_uses_the_anchor_not_the_length_of_the_status(self):
        # The check mark before a short status shifts its center within the column.
        labels = [{"id": "ref", "value": "A-12", "x": 36, "w": 52, "inside": True},
                  {"id": "state", "value": "已核", "x": 56, "w": 28, "inside": True}]
        fields = {"item": field("ref"), "state": field("state", column="item")}
        values = {"item": "A-12", "state": "已核"}
        self.assertFalse(check_states.compare(fields, values, labels, True))
        labels[1]["x"] = 64
        self.assertTrue(check_states.compare(fields, values, labels, True))


class RenderedStateTests(StateCase):
    @classmethod
    def setUpClass(cls):
        if not browser_available():
            raise unittest.SkipTest("需要本机 Chromium")
        # Reuse one offline browser. Every measurement mounts the actual SVG afresh.
        stack = ExitStack()
        cls.addClassCleanup(stack.close)
        live = stack.enter_context(measurement_page())
        stack.enter_context(patch.object(check_states, "measurement_page", return_value=nullcontext(live)))

    def test_rendered_order_does_not_assign_the_result(self):
        self.fields.update(code2=field("other", column="code"), value2=field("result", row="code2"))
        self.checks[0]["values"].update(code2="L9", value2="待核")

        def pair(top, bottom, a="已入库", b="待核"):
            return svg(label("result", b, 145, bottom) + label("ident", "L3") +
                       label("other", "L9", 20, 120) + label("val", a, 145, top))

        self.assertEqual(self.run_cli(pair(44, 120))["status"], "MATCH")
        for source in (pair(120, 42), pair(42, 120, "待核", "已入库")):
            result = self.run_cli(source, paper=source)
            self.assertEqual(result["status"], "MISMATCH")
            for f in result["frames"]:
                self.assertEqual({e["field"] for e in f["errors"]}, {"value", "value2"})

    def test_hidden_or_outside_text_is_not_a_visible_value(self):
        for extra in ('opacity="0"', 'style="visibility:hidden"', 'fill="rgba(14,20,30,0)"',
                      'transform="translate(440 0)"'):
            source = svg(label("ident", "L3") + f'<g {extra}>' + label("val", "已入库", 145) + '</g>')
            self.assertEqual(self.run_cli(source)["status"], "MISMATCH")

    def test_visibility_override_is_visible_but_cannot_override_display_or_opacity(self):
        self.fields = {"status": field("restored")}
        self.checks = [step(0, status="待核")]
        restored = label("restored", "待核", y=120, extra='visibility="visible"')

        def nested(attr):
            return f'<g {attr}>{restored}</g>'

        hidden = nested('visibility="hidden"')
        self.assertEqual(self.run_cli(svg(hidden))["status"], "MATCH")
        self.fields = {"status": field("front", "restored")}
        self.checks = [step(0, status="已收件")]
        front = label("front", "已收件")
        result = self.run_cli(svg(front + hidden))
        self.assertEqual(result["status"], "MISMATCH")
        self.assertEqual([(f["width"], len(f["labels"])) for f in result["frames"]],
                         [(375, 2), (800, 2)])
        for attr in ('display="none"', 'opacity="0"'):
            self.assertEqual(self.run_cli(svg(front + nested(attr)))["status"], "MATCH")

    def test_failed_write_with_identical_first_and_last_frames(self):
        self.fields = {"target": field("unchanged", "early")}
        self.checks = [step(t, target="公开") for t in (0, 2, 4)]

        def state(key, text, values):
            anim = ('<animate attributeName="opacity" begin="0s" dur="4s" repeatCount="1" '
                    'fill="freeze" calcMode="discrete" keyTimes="0;0.25;0.75;1" '
                    f'values="{values}"/>')
            return label(key, text + anim)

        source = svg(state("unchanged", "公开", "1;0;1;1") + state("early", "私密", "0;1;0;0"))
        paper = svg(label("unchanged", "公开"))
        report = self.run_cli(source, paper)
        self.assertEqual(report["status"], "MISMATCH", report.get("reason"))
        self.assertEqual([(f["width"], f["time"]) for f in report["frames"] if f["errors"]],
                         [(375, 2), (800, 2)])
        self.checks[1]["values"]["target"] = "私密"
        self.assertEqual(self.run_cli(source, paper)["status"], "MATCH")
        self.assertEqual(self.run_cli(source, source)["status"], "INVALID")
        result = self.run_cli(source, paper.replace("公开", "私密"))
        self.assertEqual([f["kind"] for f in result["frames"] if f["errors"]], ["static", "static"])
        self.assertNotEqual(result["sha256"]["static"], report["sha256"]["static"])


if __name__ == "__main__":
    unittest.main()
