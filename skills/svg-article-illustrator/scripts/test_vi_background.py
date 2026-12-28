"""In-memory canvas attributes only. No artwork or browser required."""

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import vi_audit as vi


def canvas(*rects, size='viewBox="0 0 640 360"'):
    return f'<canvas {size}>' + ''.join(f'<rect {attrs}/>' for attrs in rects) + '</canvas>'


class BackgroundTests(unittest.TestCase):
    def report(self, blocks, *options):
        with patch.object(vi, 'expand', return_value=[Path('sample.md')]), \
                patch.object(vi, 'figures_of', return_value=blocks), \
                patch.object(sys, 'argv', ['vi_audit', 'sample.md', *options]), \
                redirect_stdout(io.StringIO()) as out:
            code = vi.main()
        return code, out.getvalue()

    def test_reordered_attributes_defaults_and_short_hex(self):
        for block in (
            canvas('x="0" y="0" width="640" height="360" fill="#AABBCC"'),
            canvas('fill="#abc" height="360" width="640"'),
            canvas('width="100%" fill="#abc" height="100%"', size='width="640px" height="360px"'),
            canvas('x="-8" y="4" width="640" height="360" fill="#abc"', size='viewBox="-8,4,640,360"'),
        ):
            self.assertEqual(vi.canvas_fill(block), '#AABBCC')
        code, output = self.report([block], '--json')
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)['summary']['background_lightness_spread'], 0)

    def test_no_guess_for_unknown_canvas_or_paint(self):
        rect = 'width="640" height="360" fill="#fff"'
        blocks = [
            canvas(rect, size=''), canvas(rect, size='viewBox="2 0 640 360"'),
            canvas('width="640" height="40" fill="#fff"'),
            canvas('width="640" height="360" fill="url(#paint)"'),
            canvas(rect + ' opacity="0"'), canvas(rect + ' transform="translate(4)"'),
            canvas(rect + ' style="fill:none"'), 'not xml',
        ]
        code, output = self.report(blocks, '--json')
        self.assertEqual(code, 1)
        summary = json.loads(output)['summary']
        self.assertEqual(summary['background_coverage'], 0)
        self.assertEqual(len(summary['background_unknown']), len(blocks))
        self.assertIsNone(summary['background_lightness_spread'])

    def test_stylesheets_cannot_be_mistaken_for_presentation_fill(self):
        rect = '<rect width="640" height="360" fill="#fff"/>'
        plain = '<svg viewBox="0 0 640 360">' + rect + '</svg>'
        styled = '<svg viewBox="0 0 640 360"><style>rect { fill: #000 }</style>' + rect + '</svg>'
        linked = '<svg viewBox="0 0 640 360"><link href="theme.css"/>' + rect + '</svg>'
        self.assertEqual(vi.canvas_background(plain), ('#FFFFFF', 'identified'))
        for svg in (styled, linked, '<?xml-stylesheet href="theme.css"?>' + plain):
            self.assertEqual(vi.canvas_background(svg), (None, 'unknown'))
        code, output = self.report([styled], '--json')
        self.assertEqual(code, 1)
        self.assertIn('BACKGROUND_UNKNOWN', {p['code'] for p in json.loads(output)['problems']})

    def test_ambiguous_and_missing_do_not_hide_observed_drift(self):
        dark = 'width="640" height="360" fill="#000"'
        light = 'width="640" height="360" fill="#fff"'
        blocks = [canvas(dark), canvas(light), canvas(light, dark), canvas()]
        code, output = self.report(blocks, '--json', '--report-only')
        self.assertEqual(code, 0)
        report = json.loads(output)
        self.assertFalse(report['ok'])
        self.assertEqual(report['summary']['background_coverage'], 2)
        self.assertIsNone(report['summary']['background_lightness_spread'])
        self.assertEqual(report['summary']['background_ambiguous'], ['sample.md#3'])
        self.assertEqual(report['summary']['background_unknown'], ['sample.md#4'])
        self.assertIn('BACKGROUND_LIGHTNESS', {item['code'] for item in report['problems']})
        code, output = self.report([canvas(light, light)], '--report-only')
        self.assertEqual(code, 0)
        for text in ('VI_WARN', '底色覆盖 0/1', '明度跨度 待核', '多候选', 'sample.md#1'):
            self.assertIn(text, output)


if __name__ == '__main__':
    unittest.main()
