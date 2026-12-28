"""Exercise only synthetic files under a fresh temporary directory."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import format_legal_cases as formatter


class OutputPreservationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / '原稿.md'
        self.output = self.root / '整理稿.md'
        self.source.write_text('案例一\n虚构清点案\n基本案情\n蓝盒２只,绿盒３只。', encoding='utf-8')
        self.raw = self.source.read_bytes()

    def run_cli(self, target, source=None):
        result = subprocess.run(
            [sys.executable, '-IB', str(SCRIPTS / 'format_legal_cases.py'),
             str(source or self.source), str(target), '虚构法院', '虚构来源', '清点记录'],
            cwd=self.root, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(self.source.read_bytes(), self.raw)
        return result

    def assert_refused(self, target):
        before = target.lstat()
        previous = os.readlink(target) if target.is_symlink() else target.read_bytes()
        result = self.run_cli(target)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('Formatted:', result.stdout)
        self.assertIn('已存在', result.stderr)
        self.assertTrue(os.path.samestat(before, target.lstat()))
        current = os.readlink(target) if target.is_symlink() else target.read_bytes()
        self.assertEqual(current, previous)
        self.assertEqual(set(self.root.iterdir()), {self.source, target})

    def test_new_nested_output_and_retry(self):
        target = self.root / '新 目录' / '整理稿.md'
        result = self.run_cli(target)
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = formatter.format_text(self.raw.decode(), '虚构法院', '虚构来源', '清点记录')
        self.assertIn('蓝盒2只，绿盒3只。', expected)
        self.assertEqual(target.read_text(encoding='utf-8'), expected)
        previous = target.read_bytes()
        self.assertNotEqual(self.run_cli(target).returncode, 0)
        self.assertEqual(target.read_bytes(), previous)
        self.assertEqual(list(target.parent.iterdir()), [target])

    def test_explicit_same_file(self):
        self.assert_refused(self.source)

    def test_symlink_to_source(self):
        self.output.symlink_to(self.source.name)
        self.assert_refused(self.output)

    def test_hardlink_to_source(self):
        os.link(self.source, self.output)
        self.assert_refused(self.output)

    def test_dangling_symlink(self):
        self.output.symlink_to('尚未生成.md')
        self.assert_refused(self.output)
        self.assertFalse(self.output.exists())

    def test_independent_old_output(self):
        self.output.write_text('旧稿含有人工批注', encoding='utf-8')
        self.assert_refused(self.output)

    def test_missing_input_leaves_old_output_alone(self):
        self.output.write_text('留存', encoding='utf-8')
        result = self.run_cli(self.output, self.root / '缺失.md')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('Formatted:', result.stdout)
        self.assertEqual(self.output.read_bytes(), '留存'.encode())
        self.assertEqual(set(self.root.iterdir()), {self.output, self.source})

    def test_two_cli_writers_publish_only_one_result(self):
        other = self.root / '另一原稿.md'
        other.write_text('案例二\n虚构交接案\n基本案情\n白盒８只。', encoding='utf-8')
        sources = [self.source, other]
        originals = [p.read_bytes() for p in sources]
        with ThreadPoolExecutor(max_workers=2) as workers:
            jobs = [workers.submit(self.run_cli, self.output, p) for p in sources]
            results = [job.result() for job in jobs]
        winners = [i for i, result in enumerate(results) if result.returncode == 0]
        self.assertEqual(len(winners), 1)
        winner = winners[0]
        self.assertIn('已存在', results[1 - winner].stderr)
        content = formatter.format_text(originals[winner].decode(), '虚构法院', '虚构来源', '清点记录')
        self.assertEqual(self.output.read_text(encoding='utf-8'), content)
        self.assertEqual([p.read_bytes() for p in sources], originals)
        self.assertEqual(set(self.root.iterdir()), {self.source, other, self.output})

    def test_sync_failure_leaves_no_output(self):
        with patch.object(formatter.os, 'fsync', side_effect=OSError('模拟写盘失败')):
            with self.assertRaises(OSError):
                formatter._write_new_output(self.output, '整理稿')
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_competing_writer_wins_at_publish(self):
        link = os.link

        def publish(temp, target):
            self.assertFalse(os.path.lexists(target))
            self.assertEqual(Path(temp).read_text(encoding='utf-8'), '完整整理稿')
            with open(target, 'x', encoding='utf-8') as other:
                other.write('并发保留稿')
            return link(temp, target)

        with patch.object(formatter.os, 'link', side_effect=publish):
            with self.assertRaises(FileExistsError):
                formatter._write_new_output(self.output, '完整整理稿')
        self.assertEqual(self.output.read_bytes(), '并发保留稿'.encode())
        self.assertEqual(set(self.root.iterdir()), {self.source, self.output})

    def test_partial_write_interrupted(self):
        create = tempfile.NamedTemporaryFile

        def interrupted_file(*args, **kwargs):
            stream = create(*args, **kwargs)
            write = stream.write

            def interrupted(text):
                write(text[:2])
                stream.flush()
                self.assertFalse(os.path.lexists(self.output))
                raise KeyboardInterrupt

            stream.write = interrupted
            return stream

        with patch.object(formatter.tempfile, 'NamedTemporaryFile', side_effect=interrupted_file):
            with self.assertRaises(KeyboardInterrupt):
                formatter._write_new_output(self.output, '完整整理稿')
        self.assertEqual(self.source.read_bytes(), self.raw)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_cleanup_error_does_not_turn_published_file_into_failure(self):
        errors = io.StringIO()
        with patch.object(formatter.os, 'unlink', side_effect=PermissionError('模拟清理失败')):
            with redirect_stderr(errors):
                formatter._write_new_output(self.output, '完整整理稿')
                # A second publication must still report the original conflict.
                with self.assertRaises(FileExistsError):
                    formatter._write_new_output(self.output, "另一次整理稿")
        self.assertEqual(errors.getvalue().count("临时稿清理失败"), 2)
        self.assertEqual(self.output.read_text(encoding='utf-8'), '完整整理稿')
        self.assertEqual(self.source.read_bytes(), self.raw)

    def test_publish_error_leaves_no_output(self):
        with patch.object(formatter.os, 'link', side_effect=OSError('模拟不支持硬链接')):
            with self.assertRaises(OSError):
                formatter._write_new_output(self.output, '整理稿')
        self.assertEqual(list(self.root.iterdir()), [self.source])


if __name__ == '__main__':
    unittest.main()
