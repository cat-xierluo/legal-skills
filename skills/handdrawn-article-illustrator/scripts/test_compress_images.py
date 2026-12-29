"""仅使用临时合成字节和 ImageMagick 替身。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import compress_images


class NonPngCompressionTest(unittest.TestCase):
    def run_case(self, original_size, sizes, expected_size, expected_byte):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'test.jpg'
            image.write_bytes(b'O' * original_size)
            candidates = []
            def fake_command(command):
                quality = int(command[command.index('-quality') + 1])
                target = Path(command[-1])
                candidates.append(target)
                target.write_bytes(bytes([quality]) * sizes[quality])
            with patch.object(compress_images, 'require_tool', return_value='magick-stub'), \
                    patch.object(compress_images.subprocess, 'check_call', side_effect=fake_command):
                before, after = compress_images.compress_non_png(
                    image, target_kb=50, max_kb=500, allow_resize=False
                )
            self.assertEqual(len(candidates), len(set(candidates)))
            self.assertEqual((before, after), (original_size, expected_size))
            self.assertEqual(image.stat().st_size, after)
            self.assertEqual(image.read_bytes(), expected_byte * expected_size)

    def test_original_is_smallest(self):
        self.run_case(168061, {82: 180000, 74: 181000, 66: 182000, 58: 183000, 50: 184000}, 168061, b'O')

    def test_first_candidate_remains_smallest(self):
        self.run_case(200000, {82: 100000, 74: 110000, 66: 120000, 58: 130000, 50: 140000}, 100000, bytes([82]))

    def test_already_under_target_does_not_increase_size(self):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'small.webp'
            image.write_bytes(b'O' * 30000)
            def fake_command(command):
                Path(command[-1]).write_bytes(b'C' * 40000)
            with patch.object(compress_images, 'require_tool', return_value='magick-stub'), \
                    patch.object(compress_images.subprocess, 'check_call', side_effect=fake_command):
                sizes = compress_images.compress_non_png(image, target_kb=50, max_kb=500, allow_resize=False)
            self.assertEqual(sizes, (30000, 30000))
            self.assertEqual(image.read_bytes(), b'O' * 30000)

    def test_resize_path_returns_actual_written_size(self):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'large.jpg'
            image.write_bytes(b'O' * 700000)
            def fake_command(command):
                size = 450000 if '-resize' in command else 600000
                Path(command[-1]).write_bytes(b'C' * size)
            with patch.object(compress_images, 'require_tool', return_value='magick-stub'), \
                    patch.object(compress_images.subprocess, 'check_call', side_effect=fake_command):
                sizes = compress_images.compress_non_png(image, target_kb=50, max_kb=500, allow_resize=True)
            self.assertEqual(sizes, (700000, 450000))
            self.assertEqual(image.stat().st_size, sizes[1])


if __name__ == '__main__':
    unittest.main()
