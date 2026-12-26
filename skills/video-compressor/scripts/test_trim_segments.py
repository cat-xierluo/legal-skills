"""仅校验时间区间，不探测硬件或调用 FFmpeg。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trim_silences import Segment, select_segments


class TrimSegmentsTests(unittest.TestCase):
    def test_short_overlap(self):
        self.assertEqual([], select_segments([Segment(0, 130)], [Segment(125, 255)], "both"))

    def test_exact_default(self):
        self.assertEqual([Segment(10, 130)], select_segments([Segment(0, 130)], [Segment(10, 140)], "both"))

    def test_merge_before_threshold(self):
        self.assertEqual([Segment(0, 120)], select_segments(
            [Segment(0, 120)], [Segment(60, 120), Segment(0, 60)], "both"
        ))

    def test_custom_minimum_and_disjoint(self):
        self.assertEqual([Segment(125, 130)], select_segments(
            [Segment(0, 130)], [Segment(125, 255)], "both", 5
        ))
        self.assertEqual([], select_segments([Segment(0, 130)], [Segment(130, 260)], "both", 0))

    def test_single_modes(self):
        silent, static = [Segment(0, 130)], [Segment(125, 255)]
        self.assertEqual(silent, select_segments(silent, static, "silence"))
        self.assertEqual(static, select_segments(silent, static, "static"))


if __name__ == "__main__":
    unittest.main()
