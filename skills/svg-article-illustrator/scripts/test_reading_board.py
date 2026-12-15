"""Offline checks for preparing separate review rounds."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from browser_helpers import browser_available
import reading_board as rb
from svg_motion import compile_svg, load_plan

STATIC = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><text x="2" y="20">n</text></svg>'


class ReadingBoardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = Path(tmp.name) / 'out'
        self.source = Path(tmp.name) / 'secret-title.svg'
        self.source.write_text(STATIC, encoding='utf-8')

    def run_cli(self, *args):
        with patch.object(sys, 'argv', ['board', '-o', str(self.target), str(self.source), *args]), \
                redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            return rb.main()

    def test_unsafe_or_malformed_input_stops_before_browser(self):
        with patch.object(rb, 'render') as render:
            for s in ['<svg/>', STATIC.replace('100 100','100 0'),
                      STATIC.replace('</svg>','<script>window.bad=1</script></svg>')]:
                self.source.write_text(s, encoding='utf-8')
                self.assertEqual(self.run_cli(), 1)
            render.assert_not_called()
        self.assertFalse(self.target.exists())

    def test_no_browser_is_not_a_success(self):
        with patch.object(rb, 'render', side_effect=ImportError()):
            self.assertEqual(self.run_cli(), 2)
        self.assertFalse(self.target.exists())

    def test_invalid_phases_do_not_overwrite(self):
        for times in [['nan'], ['1'], ['0.7', '0.7'], ['0.9', '0.1']]:
            self.assertEqual(self.run_cli('--phases', *times), 1)
        self.target.mkdir()
        self.assertEqual(self.run_cli(), 1)
        self.assertFalse(list(self.target.iterdir()))

    def test_manifest_preserves_order_without_telling_reader_the_title(self):
        second = self.source.with_name('another.svg')
        second.write_text(STATIC.replace('>n<','>x<'), encoding='utf-8')
        with patch.object(rb, 'render') as action:
            self.assertEqual(self.run_cli(str(second)), 0)
            self.assertEqual(action.call_args.args[2], [0])
        raw = (self.target/'index.json').read_text(encoding='utf-8')
        self.assertNotIn('secret-title', raw)
        self.assertEqual([r['sha256'] for r in json.loads(raw)['rows']],
                         [rb.prepare(f)['sha256'] for f in (self.source, second)])

    def test_dynamic_board_uses_each_clips_own_clock(self):
        asset = Path(__file__).resolve().parents[1]/'assets'
        config = load_plan(asset/'demo.timeline.json')
        svg = compile_svg((asset/'demo.skeleton.svg').read_text(encoding='utf-8'), config)
        self.source.write_text(svg, encoding='utf-8')
        with patch.object(rb, 'render') as action:
            self.assertEqual(self.run_cli(), 0)
            self.assertEqual(action.call_args.args[2], [0, .43, .84])
            self.assertEqual(action.call_args.args[0][0]['duration'], config['duration'])


class ReadingBoardBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not browser_available():
            raise unittest.SkipTest('本机无可用浏览器，实拍回归标为 NOT_VERIFIED')

    def test_layout_renders_shape_and_full_rounds(self):
        asset = Path(__file__).resolve().parents[1] / 'assets' / 'visual-baseline-review.svg'
        self.assertIn('<text', asset.read_text(encoding='utf-8'))
        rows = [rb.prepare(asset)]
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'board'
            dest.mkdir()
            rb.render(rows, dest, [0, .5], 375)
            for mode in ('shape', 'full'):
                image = dest / mode / '01.png'
                self.assertTrue(image.is_file(), mode)
                self.assertGreater(image.stat().st_size, 1000, mode)
            self.assertNotEqual((dest/'shape'/'01.png').read_bytes(),
                                (dest/'full'/'01.png').read_bytes())


if __name__ == '__main__':
    unittest.main()
