"""Check the reading order as well as the final frame of editable examples."""
import json
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

from svg_motion import compile_svg, publish_svg

EXAMPLES = Path(__file__).resolve().parents[1] / "assets/examples/reading"


def plan(name):
    return json.loads((EXAMPLES / f"{name}.timeline.json").read_text(encoding="utf-8"))


def frames(name):
    return {t["target"]: t["keyframes"] for t in plan(name)["tracks"]}


class ReadingExamplesTest(unittest.TestCase):
    def test_each_example_compiles_and_keeps_a_separate_print_copy(self):
        for name in ("page-window/overlap", "page-window/separate", "review-page/discussion",
                     "review-page/opened", "review-line/comment", "review-line/wording"):
            with self.subTest(name=name):
                source = (EXAMPLES / f"{name}.skeleton.svg").read_text(encoding="utf-8")
                motion = ET.fromstring(publish_svg(compile_svg(source, plan(name))))
                self.assertIsNotNone(motion.find(".//{*}animate"))
                still = ET.parse(EXAMPLES / f"{name}.static.svg").getroot()
                self.assertEqual(still.get("viewBox"), motion.get("viewBox"))
                self.assertFalse(any(e.tag.startswith("{http://www.w3.org/2000/svg}animate")
                                     for e in still.iter()))

    def test_only_the_overlapping_group_reaches_back(self):
        back = frames("page-window/overlap")
        apart = frames("page-window/separate")
        self.assertGreater(back["edge"][1][1][0], back["edge"][2][1][0])
        self.assertLess(back["edge"][2][0], back["joint"][1][0])
        self.assertIn("split", apart)
        self.assertTrue({"joint", "edge", "reunited"}.isdisjoint(apart))

    def test_release_precedes_switch_and_open_files_need_no_click(self):
        page = frames("review-page/discussion")
        self.assertEqual(page["control"][-2][1], [0, 0])
        switch = page["changes"][1][0]
        self.assertLessEqual(page["control"][-2][0], switch)
        self.assertEqual(page["conversation"][1], [switch, 0])
        self.assertLess(switch, page["deleted"][1][0])
        opened = frames("review-page/opened")
        self.assertTrue({"pointer", "control", "changes"}.isdisjoint(opened))
        for reading in (page, opened):
            self.assertLess(reading["deleted"][1][0], reading["inserted"][1][0])

    def test_tab_counts_remain_readable_at_phone_width(self):
        for path in (EXAMPLES / "review-page").glob("*.svg"):
            with self.subTest(path=path.name):
                root = ET.parse(path).getroot()
                scale = 375 / float(root.get("viewBox").split()[2])
                counts = [e for e in root.findall(".//{*}text") if e.text == "1"]
                self.assertEqual(len(counts), 2)
                self.assertTrue(all(float(e.get("font-size")) * scale >= 12 for e in counts))

    def test_two_reading_directions_in_the_same_diff(self):
        for start, order in (("comment", ["question", "old", "new"]),
                             ("wording", ["old", "new", "question"])):
            times = frames(f"review-line/{start}")
            self.assertEqual(sorted(order, key=lambda k: times[k][1][0]), order)
