"""合成书稿提取冲突及无覆盖回归。"""
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from extract_svgs import extract, extract_many


def figure(text, number, title='示意'):
    return f'<svg><text>{text}</text></svg>\n**图 {number}：{title}**\n\n'


class ExtractionTest(unittest.TestCase):
    def test_same_chapter_duplicate_does_not_create_or_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            chapter = root / 'ch.md'
            chapter.write_text(figure('甲', '1-1') + figure('乙', '1-1'), encoding='utf-8')
            out = root / 'out'
            with self.assertRaisesRegex(ValueError, '图号') as ctx:
                extract(chapter, out)
            self.assertIn('ch.md:1', str(ctx.exception))
            self.assertIn('ch.md:4', str(ctx.exception))
            self.assertFalse(out.exists())

    def test_multiple_chapters_duplicate_number_different_titles(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first, second = root / 'one.md', root / 'two.md'
            first.write_text(figure('甲', '1-1', '甲标题'), encoding='utf-8')
            second.write_text(figure('乙', '1-1', '乙标题'), encoding='utf-8')
            with self.assertRaises(ValueError) as ctx:
                extract_many([first, second], root / 'out')
            self.assertIn('one.md:1', str(ctx.exception))
            self.assertIn('two.md:1', str(ctx.exception))
            self.assertFalse((root / 'out').exists())

    def test_cli_cross_chapter_same_caption_preserves_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first, second = root / 'one.md', root / 'two.md'
            first.write_text(figure('甲', '1-1'), encoding='utf-8')
            second.write_text(figure('乙', '1-1'), encoding='utf-8')
            out = root / 'out'
            out.mkdir()
            untouched = out / 'existing.svg'
            untouched.write_text('keep', encoding='utf-8')
            result = subprocess.run(
                [sys.executable, '-B', str(Path(__file__).resolve().parents[1] / 'extract_svgs.py'),
                 str(first), str(second), '--output', str(out)],
                text=True, capture_output=True, check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('one.md:1', result.stderr)
            self.assertIn('two.md:1', result.stderr)
            self.assertEqual(list(out.iterdir()), [untouched])
            self.assertEqual(untouched.read_text(encoding='utf-8'), 'keep')

    def test_sequential_runs_reject_same_number_with_new_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first, second = root / 'one.md', root / 'two.md'
            first.write_text(figure('甲', '1-1', '甲标题'), encoding='utf-8')
            second.write_text(figure('乙', '1-1', '乙标题'), encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()):
                paths = extract(first, root / 'out')
            with self.assertRaisesRegex(ValueError, '已有输出'):
                extract(second, root / 'out')
            self.assertIn('甲', Path(paths[0]).read_text(encoding='utf-8'))

    def test_unlabelled_figures_with_same_stem_collide_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'a').mkdir()
            (root / 'b').mkdir()
            first, second = root / 'a' / 'same.md', root / 'b' / 'same.md'
            first.write_text('<svg><text>甲</text></svg>', encoding='utf-8')
            second.write_text('<svg><text>乙</text></svg>', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '输出路径冲突'):
                extract_many([first, second], root / 'out')
            self.assertFalse((root / 'out').exists())

    def test_unique_figures_and_existing_output_are_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first, second = root / 'one.md', root / 'two.md'
            first.write_text(figure('甲', '1-1'), encoding='utf-8')
            second.write_text(figure('乙', '2-1'), encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()):
                paths = extract_many([first, second], root / 'out')
            self.assertEqual(len(set(paths)), 2)
            self.assertIn('甲', Path(paths[0]).read_text(encoding='utf-8'))
            self.assertIn('乙', Path(paths[1]).read_text(encoding='utf-8'))
            with self.assertRaises(ValueError):
                extract_many([first, second], root / 'out')
            self.assertIn('甲', Path(paths[0]).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
