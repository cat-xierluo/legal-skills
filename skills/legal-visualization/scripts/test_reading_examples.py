"""Evidence boundaries in the editable reading examples. No renderer required."""
import json
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

EXAMPLES = Path(__file__).resolve().parents[1] / "assets/examples/reading"


def tracks(name):
    data = json.loads((EXAMPLES / f"{name}.timeline.json").read_text(encoding="utf-8"))
    svg = ET.parse(EXAMPLES / f"{name}.skeleton.svg")
    cues = {e.get("data-cue") for e in svg.iter()}
    frames = {t["target"]: t["keyframes"] for t in data["tracks"]}
    if not frames.keys() <= cues:
        raise ValueError(f"Unbound tracks in {name}: {frames.keys() - cues}")
    return frames


def labels(name):
    root = ET.parse(EXAMPLES / f"{name}.static.svg")
    return " ".join("".join(e.itertext()) for e in root.findall(".//{*}text"))


class LegalReadingTest(unittest.TestCase):
    def test_records_are_indexed_without_inferring_acceptance(self):
        self.assertIn("B 未列明", labels("area-records/gap"))
        self.assertIn("未列明不等于未验收", labels("area-records/gap"))
        self.assertIn("B 第 19 页", labels("area-records/listed"))
        self.assertIn("核对原件", labels("area-records/listed"))
        self.assertFalse(list((EXAMPLES / "area-records").glob("*.timeline.json")))

    def test_receipt_is_not_verification(self):
        partial, received, checked = (tracks(f"material-handoff/{s}")
                                      for s in ("partial", "received", "checked"))
        self.assertIn("form0", partial)
        self.assertNotIn("form1", partial)
        self.assertIn("form1", received)
        for pending in (partial, received):
            self.assertTrue({"mark0", "mark1"}.isdisjoint(pending))
        for i in (0, 1):
            self.assertLess(checked[f"form{i}"][-2][0], checked[f"mark{i}"][1][0])
            self.assertLess(checked[f"mark{i}"][-2][0], checked["phase"][1][0])
        self.assertIn("初评尚未交付", labels("material-handoff/checked"))

    def test_same_condition_can_have_different_effects_on_the_start_date(self):
        for state, days in (("later", 4), ("together", 0)):
            with self.subTest(state=state):
                edit = tracks(f"clause-insert/{state}")
                self.assertLess(edit["tail"][-2][0], edit["addition"][1][0])
                name = f"payment-start/{state}"
                phases = tracks(name)
                self.assertEqual("distance" in phases, bool(days))
                svg = ET.parse(EXAMPLES / f"{name}.skeleton.svg")
                intervals = []
                for cue in ("initial", "revised"):
                    d = svg.find(f".//*[@data-cue='{cue}']").get("d")
                    x, end = map(float, re.fullmatch(r"M([\d.]+) [\d.]+H([\d.]+)", d).groups())
                    intervals.append((x, end - x))
                (a, length), (b, revised) = intervals
                self.assertGreater(length, 0)
                self.assertEqual(length, revised)
                self.assertAlmostEqual((b - a) / length, days / 10)

    def test_equal_amounts_cannot_identify_a_transaction(self):
        self.assertIn("fold", tracks("payment-merge/matched"))
        self.assertIn("bridge", tracks("payment-align/matched"))
        self.assertNotIn("fold", tracks("payment-merge/missing-id"))
        self.assertFalse((EXAMPLES / "payment-align/missing-id.timeline.json").exists())
        for layout in ("payment-align", "payment-merge"):
            self.assertIn("去重合计 待核", labels(f"{layout}/missing-id"))
