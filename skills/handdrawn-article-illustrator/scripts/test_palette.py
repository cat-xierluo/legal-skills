"""Resolve synthetic palette layers and prompt text with all file I/O mocked."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import generate_prompts as prompts


class PaletteTests(unittest.TestCase):
    def row(self, *, theme='', style=None, config=None, colors=None, mode='paper', malformed=False):
        files = {
            'outline': json.dumps({'style': style or {}, 'illustrations': [
                {'concept_en': 'a plain box', 'background_mode': mode}]}),
            'base': json.dumps(config or {}),
        }
        if colors is not None:
            files['packs/sample.json'] = '{' if malformed else json.dumps({'colors': colors})
        argv = ['generate_prompts', '--config', 'base', '--outline', 'outline', '--out', 'out', '--theme', theme]
        with patch.object(prompts, 'THEMES_DIR', Path('packs')), patch.object(sys, 'argv', argv), \
                patch.object(Path, 'exists', lambda p: p.as_posix() in files), \
                patch.object(Path, 'read_text', lambda p, **kw: files[p.as_posix()]), \
                patch.object(Path, 'mkdir'), patch.object(Path, 'write_text') as write:
            prompts.main()
            return json.loads(write.call_args.args[0])[0]

    def test_theme_only(self):
        row = self.row(theme='sample', colors={'accent_name': 'slate', 'accent_color': '#234567'})
        self.assertIn('slate #234567', row['prompt'])
        self.assertTrue(row['palette']['theme_loaded'])
        self.assertEqual(row['palette']['colors']['accent_color']['source'], 'theme.colors')
        self.assertEqual(row['palette']['colors']['paper_surface']['source'], 'fallback')

    def test_theme_choice_is_separate_from_final_fields(self):
        row = self.row(
            theme='sample', style={'theme': 'other', 'accent_color': '#334455', 'paper_background': ''},
            config={'active_theme': 'base', 'overrides': {'accent_color': '#223344', 'ink_color': None,
                                                        'paper_background': '#FFEEDD', 'paper_surface': ' '}},
            colors={'accent_color': '#112233', 'accent_name': 'old-name', 'ink_color': '#151516',
                    'paper_surface': '#EEEEED'},
        )
        palette = row['palette']
        self.assertEqual((palette['requested_theme'], palette['theme_source']), ('sample', '--theme'))
        for key, value, source in (
            ('accent_color', '#334455', 'outline.style'),
            ('paper_background', '#FFEEDD', 'config.overrides'),
            ('paper_surface', '#EEEEED', 'theme.colors'),
            ('ink_color', '#151516', 'theme.colors'),
        ):
            self.assertEqual(palette['colors'][key], {'value': value, 'source': source})
        self.assertEqual(row['accent_color'], row['composition_spec']['accent_color'])
        self.assertIn('#334455', row['prompt'])
        self.assertIn('#FFEEDD', row['prompt'])
        for old in ('old-name', '#112233', '#223344'):
            self.assertNotIn(old, row['prompt'])

    def test_nonempty_override_wins_over_selected_theme(self):
        row = self.row(theme='sample', mode='inverted', colors={'accent_color': '#123456'},
                       config={'overrides': {'accent_color': '#445566', 'accent_name': 'new-name'}},
                       style={'accent_color': '', 'accent_name': None})
        self.assertIn('new-name background (#445566)', row['prompt'])
        self.assertEqual(row['palette']['colors']['accent_color']['source'], 'config.overrides')

    def test_missing_theme_is_flagged_and_individual_overrides_survive(self):
        row = self.row(theme='missing', style={'theme': 'sample', 'paper_background': '#F7F7F7'},
                       colors={'accent_color': '#ABCDEF'})
        palette = row['palette']
        self.assertFalse(palette['theme_loaded'])
        self.assertEqual(palette['requested_theme'], 'missing')
        self.assertEqual(row['accent_color'], prompts.FALLBACK_THEME_COLORS['accent_color'])
        self.assertEqual(palette['colors']['accent_color']['source'], 'fallback')
        self.assertIn('#F7F7F7', row['prompt'])

    def test_theme_name_order_and_invalid_json(self):
        for style, config, source in (
            ({'theme': 'sample'}, {'active_theme': 'other'}, 'outline.style.theme'),
            ({}, {'active_theme': 'sample'}, 'config.active_theme'),
            ({}, {}, 'default'),
        ):
            row = self.row(style=style, config=config, colors={})
            self.assertEqual(row['palette']['theme_source'], source)
        with self.assertRaises(json.JSONDecodeError):
            self.row(theme='sample', colors={}, malformed=True)


if __name__ == '__main__':
    unittest.main()
