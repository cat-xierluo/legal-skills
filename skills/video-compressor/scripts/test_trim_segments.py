"""仅校验时间区间，不探测硬件或调用 FFmpeg。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trim_silences import Segment, merge_segments, select_segments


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

    def test_decimal_overlap_at_minimum(self):
        for start, end, minimum in ((5.2, 8.2, 3), (5.123456, 8.123456, 3), (0.4, 0.7, 0.3)):
            with self.subTest(start=start, end=end, minimum=minimum):
                self.assertEqual([Segment(start, end)], select_segments(
                    [Segment(0, end)], [Segment(start, 10)], "both", minimum
                ))

    def test_decimal_overlap_default(self):
        for end, keep in ((128.199, False), (128.2, True), (128.201, True)):
            with self.subTest(end=end):
                expected = [Segment(8.2, end)] if keep else []
                self.assertEqual(expected, select_segments(
                    [Segment(0, end)], [Segment(8.2, 140)], "both"
                ))

    def test_single_modes_decimal_boundary(self):
        for mode in ("silence", "static"):
            for start, end, keep in (
                (5.2, 8.2, True),
                (5.2, 8.199999999999998, False),
                (1e-16, 3.0, False),  # 浮点相减会舍入到 3.0
            ):
                with self.subTest(mode=mode, start=start, end=end):
                    segments = [Segment(start, end)]
                    silent, static = (segments, []) if mode == "silence" else ([], segments)
                    expected = [Segment(start, end)] if keep else []
                    self.assertEqual(expected, select_segments(silent, static, mode, 3))

    def test_decimal_boundary_after_merge(self):
        for second_start, end, keep in ((6.7, 8.2, True), (6.701, 8.2, False), (6.7, 8.199, False)):
            with self.subTest(second_start=second_start, end=end):
                silent = [Segment(second_start, 10), Segment(0, 6.2)]
                expected = [Segment(5.2, end)] if keep else []
                self.assertEqual(expected, select_segments(silent, [Segment(5.2, end)], "both", 3))

    def test_half_second_gap_after_translation(self):
        self.assertEqual([Segment(80.2, 200.2)], select_segments(
            [Segment(0, 127.5), Segment(128, 260)], [Segment(80.2, 200.2)], "both"
        ))
        for start, merge in ((128.019999, True), (128.02, True), (128.020001, False)):
            with self.subTest(start=start):
                expected = [Segment(80.22, 200.22)] if merge else []
                self.assertEqual(expected, select_segments(
                    [Segment(0.02, 127.52), Segment(start, 260.02)], [Segment(80.22, 200.22)], "both"
                ))

    def test_gap_just_over_half_second(self):
        for start, merge in ((8.001, True), (8.001000000000001, False), (8.001000000000003, False)):
            with self.subTest(start=start):
                expected = [Segment(5.2, 8.2)] if merge else []
                self.assertEqual(expected, select_segments(
                    [Segment(0, 7.501), Segment(start, 12)], [Segment(5.2, 8.2)], "both", 3
                ))

    def test_custom_decimal_gap(self):
        for end, start, merge in ((0.7, 0.8, True), (0.2, 0.30000000000000004, False)):
            with self.subTest(end=end, start=start):
                expected = [Segment(0, 1)] if merge else [Segment(0, end), Segment(start, 1)]
                self.assertEqual(expected, merge_segments([Segment(0, end), Segment(start, 1)], gap=0.1))


if __name__ == "__main__":
    unittest.main()
