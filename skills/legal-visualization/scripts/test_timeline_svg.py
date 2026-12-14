import json
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET

from scripts.render_timeline_svg import REGISTRY, TimelineError, render


class TimelineSvgTest(unittest.TestCase):
    def setUp(self):
        self.registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
        self.examples = Path(__file__).resolve().parents[1] / "assets/examples/litigation"

    def load(self, name):
        return json.loads((self.examples / f"{name}.json").read_text(encoding="utf-8"))

    def svg(self, name, **options):
        return ET.fromstring(render(self.load(name), self.registry, **options))

    def test_same_input_renders_identically(self):
        first = render(self.load("timeline-dated"), self.registry)
        second = render(self.load("timeline-dated"), self.registry)
        self.assertEqual(first, second)

    def test_dated_events_are_date_ordered_and_spaced(self):
        svg = self.svg("timeline-dated")
        circles = [float(node.get("cx")) for node in svg.findall(".//{*}circle")]
        self.assertEqual(circles, sorted(circles))
        self.assertTrue(all(b - a > 1 for a, b in zip(circles, circles[1:])))

    def test_event_cards_do_not_overlap(self):
        svg = self.svg("timeline-dated")
        cards = [
            (
                float(node.get("x")),
                float(node.get("y")),
                float(node.get("x")) + float(node.get("width")),
                float(node.get("y")) + float(node.get("height")),
            )
            for node in svg.findall(".//{*}g[@data-role='event']/{*}rect")
        ]
        self.assertEqual(len(cards), 5)
        for index, first in enumerate(cards):
            for second in cards[index + 1 :]:
                separated = (
                    first[2] <= second[0]
                    or second[2] <= first[0]
                    or first[3] <= second[1]
                    or second[3] <= first[1]
                )
                self.assertTrue(separated, f"卡片重叠：{first} / {second}")

    def test_emphasis_is_used_once(self):
        svg = self.svg("timeline-dated")
        accent = self.registry["visual_language"]["color"]["accent"]
        emphasized = [
            node
            for node in svg.iter()
            if node.get("fill") == accent or node.get("stroke") == accent
        ]
        self.assertTrue(emphasized)
        event_groups = [
            group
            for group in svg.findall(".//{*}g[@data-role='event']")
            if any(node.get("fill") == accent for node in group.iter())
        ]
        self.assertEqual(len(event_groups), 1)
        self.assertEqual(event_groups[0].get("data-id"), "E2")

    def test_verbatim_labels_survive(self):
        text = "".join(self.svg("timeline-dated").itertext())
        for event in self.load("timeline-dated")["events"]:
            self.assertIn(event["date_text"], text)
            self.assertIn(event["text"], text)

    def test_gantt_bars_are_date_proportional(self):
        svg = self.svg("timeline-gantt")
        bars = {
            group.get("data-id"): float(group.find("{*}rect").get("width"))
            for group in svg.findall(".//{*}g[@data-role='period']")
        }
        self.assertAlmostEqual(bars["P2"] / bars["P1"], 366 / 184, places=2)
        self.assertAlmostEqual(bars["P3"] / bars["P1"], 92 / 184, places=2)

    def test_monochrome_keeps_geometry(self):
        color = self.svg("timeline-gantt")
        mono = self.svg("timeline-gantt", monochrome=True)
        for tag, keys in [
            ("rect", ("x", "y", "width", "height", "rx")),
            ("path", ("d", "stroke-dasharray")),
            ("text", ("x", "y", "font-size", "font-weight", "text-anchor")),
        ]:
            def layout(svg):
                return [(node.text, *(node.get(key) for key in keys)) for node in svg.findall(f".//{{*}}{tag}")]

            self.assertEqual(layout(color), layout(mono))
        self.assertTrue(
            all(
                value.lower() in {"#111111", "#ffffff", "none"}
                for node in mono.iter()
                for key, value in node.attrib.items()
                if key in {"fill", "stroke"}
            )
        )

    def test_invalid_inputs_are_rejected(self):
        with self.assertRaises(TimelineError):
            render({"type": "timeline", "mode": "dated", "title": "缺日期", "events": [{"id": "E1", "text": "无日期"}]}, self.registry)
        with self.assertRaises(TimelineError):
            render({"type": "timeline", "mode": "dated", "title": "错强调", "emphasis": "NOPE",
                    "events": [{"id": "E1", "date": "2024-01-01", "text": "事件"}]}, self.registry)
        with self.assertRaises(TimelineError):
            render({"type": "timeline", "mode": "dated", "title": "混期间", "events": [
                {"id": "E1", "date": "2024-01-01", "text": "事件"}],
                "periods": [{"id": "P1", "start": "2024-01-01", "end": "2024-02-01", "label": "期间"}]}, self.registry)
        with self.assertRaises(TimelineError):
            render({"type": "timeline", "mode": "gantt", "title": "空期间", "periods": []}, self.registry)


if __name__ == "__main__":
    unittest.main()
