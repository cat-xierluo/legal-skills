import json
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET

from scripts.render_litigation_svg import REGISTRY, render


class LitigationSvgTest(unittest.TestCase):
    def setUp(self):
        self.registry = json.loads(REGISTRY.read_text())
        self.examples = Path(__file__).resolve().parents[1] / "assets/examples/litigation"

    def load(self, name, **options):
        data = json.loads((self.examples / f"{name}.json").read_text())
        return ET.fromstring(render(data, self.registry, **options))

    def test_embedding_omits_only_the_visible_title_and_space(self):
        embedded = self.load("relationship", embedded=True)
        standalone = self.load("relationship")
        title = standalone.find("{*}title").text
        self.assertEqual(embedded.find("{*}title").text, title)
        self.assertEqual([n.text for n in standalone.findall(".//{*}text")][1:],
                         [n.text for n in embedded.findall(".//{*}text")])
        self.assertLess(int(embedded.get("height")), int(standalone.get("height")))

    def test_print_preserves_routes_status_and_labels(self):
        color = self.load("relationship")
        mono = self.load("relationship", monochrome=True)
        for tag, keys in [("path", ("d", "stroke-dasharray")), ("rect", ("x", "y", "width", "height")),
                          ("text", ("x", "y", "font-size", "font-weight"))]:
            def layout(svg):
                return [(node.text, *(node.get(k) for k in keys)) for node in svg.findall(f".//{{*}}{tag}")]
            self.assertEqual(layout(color), layout(mono))
        self.assertIn("一方主张", "".join(mono.itertext()))
        self.assertTrue(mono.findall(".//*[@stroke-dasharray]"))
        self.assertTrue(all(value.lower() in {"#111111", "#ffffff", "none"}
                            for node in mono.iter() for key, value in node.attrib.items()
                            if key in {"fill", "stroke"}))

    def test_legacy_animation_request_preserves_parallel_reading(self):
        plain = self.load("strategy")
        legacy = self.load("strategy", animate=True)
        self.assertEqual(ET.tostring(plain), ET.tostring(legacy))
        self.assertEqual(len(plain.findall(".//*[@data-role='branch']")), 2)

    def test_screen_changes_canvas_without_changing_facts(self):
        for name in ("relationship", "strategy"):
            screen = self.load(name, screen=True, embedded=True)
            paper = self.load(name, embedded=True)
            mono = self.load(name, screen=True, embedded=True, monochrome=True)
            self.assertEqual(screen.find("{*}rect").get("fill"), "#F3F4F4")
            self.assertEqual(paper.find("{*}rect").get("fill"), "#FFFFFF")
            self.assertEqual(mono.find("{*}rect").get("fill"), "#FFFFFF")
            self.assertEqual(list(screen.itertext()), list(paper.itertext()))
            self.assertEqual(list(screen.itertext()), list(mono.itertext()))

    def test_fixed_layout_rejects_overflow_at_rendered_size(self):
        data = json.loads((self.examples / "relationship.json").read_text())
        data["title"] = "W" * 30
        with self.assertRaisesRegex(ValueError, "title"):
            render(data, self.registry)
        embedded = ET.fromstring(render(data, self.registry, embedded=True))
        self.assertEqual(embedded.find("{*}title").text, data["title"])
        data["branches"][0]["relation"] = "一" * 13
        with self.assertRaisesRegex(ValueError, "relation"):
            render(data, self.registry, embedded=True)
