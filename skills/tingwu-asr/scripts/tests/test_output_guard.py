"""两条收尾路径的离线合成数据回归。"""
import contextlib
from datetime import datetime
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import poll_tasks
import transcribe
import format_output


class Client:
    def submit_transcribe(self, path, lang, role_split_num):
        return {'trans_id': 'synthetic', 'file_name': Path(path).name,
                'lang': lang, 'role_split_num': role_split_num}
    def get_trans_result(self, _):
        return {'result': {'pg': [{'ui': '1', 'sc': [{'bt': 0, 'tc': '合成文字'}]}]}}
    def transcribe(self, *_args, **_kwargs):
        return {'trans_id': 'synthetic', 'result': self.get_trans_result('synthetic')}
    def get_lab_info(self, _):
        return {}


class OutputGuardTest(unittest.TestCase):
    def test_sync_and_poll_preserve_existing_and_honor_explicit_new_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / 'audio.wav'
            media.write_bytes(b'synthetic')
            original = media.with_suffix('.md')
            original.write_bytes(b'hand-edited\x00data')
            args = SimpleNamespace(speakers=2, poll_interval=1, poll_timeout=1, json=False,
                                   ppt=False, output=None, no_lab=True, no_archive=True, no_summary=True)
            task = {'trans_id': 'synthetic', 'file_name': 'audio.wav', 'file_path': str(media),
                    'output_path': str(original), 'no_lab': True, 'no_archive': True, 'no_summary': True}
            with patch('requests.sessions.Session.request', side_effect=AssertionError('offline')), contextlib.redirect_stdout(io.StringIO()):
                sync = transcribe._transcribe_one(Client(), media, args, 'cn')
                poll = poll_tasks.finish_task(Client(), task)
                args.output = str(root / 'specified.md')
                specified = transcribe._transcribe_one(Client(), media, args, 'cn')
                task['output_path'] = str(root / 'specified-poll.md')
                task['output_path_explicit'] = True
                specified_poll = poll_tasks.finish_task(Client(), task)
            self.assertEqual(original.read_bytes(), b'hand-edited\x00data')
            paths = [Path(sync['output_paths'][0]), Path(poll['output_path']),
                     Path(specified['output_paths'][0]), Path(specified_poll['output_path'])]
            self.assertEqual(len(set(paths)), 4)
            for path in paths:
                self.assertIn('合成文字', path.read_text(encoding='utf-8'))
            with self.assertRaises(FileExistsError):
                transcribe._transcribe_one(Client(), media, args, 'cn', verbose=False)
            self.assertIn('合成文字', paths[2].read_text(encoding='utf-8'))
            with self.assertRaises(FileExistsError):
                poll_tasks.finish_task(Client(), task)
            self.assertIn('合成文字', paths[3].read_text(encoding='utf-8'))

    def test_summary_is_not_written_back_by_either_finish_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / 'audio.wav'
            media.write_bytes(b'synthetic')
            args = SimpleNamespace(speakers=2, poll_interval=1, poll_timeout=1, json=False,
                                   ppt=False, output=None, no_lab=True, no_archive=True, no_summary=False)
            task = {'trans_id': 'synthetic', 'file_name': media.name, 'file_path': str(media),
                    'no_lab': True, 'no_archive': True, 'no_summary': False}
            with patch.object(transcribe.subprocess, 'run', side_effect=AssertionError('回写不应执行')), \
                    contextlib.redirect_stdout(io.StringIO()):
                first = transcribe._transcribe_one(Client(), media, args, 'cn')
                second = poll_tasks.finish_task(Client(), task)
            self.assertNotEqual(first['output_paths'][0], second['output_path'])

    def test_recovery_collision_does_not_submit_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / 'audio.wav'
            media.write_bytes(b'synthetic')
            target = root / 'manual.md'
            target.write_bytes(b'original')
            args = SimpleNamespace(paths=[str(media)], batch=False, force=False, speakers=2,
                                   poll_interval=1, poll_timeout=1, json=False, ppt=False,
                                   output=str(target), no_lab=True, no_archive=True, no_summary=True)
            duplicate = {'status': 'completed', 'trans_id': 'synthetic', 'role_split_num': 2,
                         'result': {'output_path': str(root / 'missing.md')}}
            with patch.object(transcribe, '_load_task_history', return_value=[duplicate]), \
                    patch.object(transcribe, '_find_duplicate', return_value=duplicate), \
                    patch.object(Client, 'transcribe', side_effect=AssertionError('不得重新提交')), \
                    contextlib.redirect_stdout(io.StringIO()):
                outcome = transcribe._run(Client(), args, 'cn')
            self.assertEqual(outcome[0]['status'], 'failed')
            self.assertEqual(target.read_bytes(), b'original')

    def test_archive_name_collision_preserves_both(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = datetime(2026, 1, 1, 12, 0, 0)
            with patch.object(format_output, 'datetime') as clock:
                clock.now.return_value = now
                first, _ = format_output.save_archive(root / 'audio.wav', '甲', 'one', {}, root / 'archive')
                second, _ = format_output.save_archive(root / 'audio.wav', '乙', 'two', {}, root / 'archive')
            self.assertNotEqual(first, second)
            self.assertEqual(first.read_text(), '甲')
            self.assertEqual(second.read_text(), '乙')

    def test_async_registration_preserves_explicit_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'config').mkdir()
            media = root / 'audio.wav'
            media.write_bytes(b'synthetic')
            destination = root / 'new.md'
            args = SimpleNamespace(speakers=2, output=str(destination), ppt=False,
                                   no_lab=True, no_archive=True, no_summary=True)
            with patch.object(transcribe, 'SKILL_ROOT', root), contextlib.redirect_stdout(io.StringIO()):
                transcribe._submit_async(Client(), media, args, 'cn')
            tasks = json.loads((root / 'config' / 'pending_tasks.json').read_text(encoding='utf-8'))
            self.assertEqual(tasks[0]['output_path'], str(destination.resolve()))
            self.assertIs(tasks[0]['output_path_explicit'], True)

    def test_lab_is_merged_before_exclusive_write_in_both_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / 'audio.wav'
            media.write_bytes(b'synthetic')
            original = media.with_suffix('.md')
            original.write_text('人工稿', encoding='utf-8')
            args = SimpleNamespace(speakers=2, poll_interval=1, poll_timeout=1, json=False,
                                   ppt=False, output=None, no_lab=False, no_archive=True, no_summary=True)
            task = {'trans_id': 'synthetic', 'file_name': media.name, 'file_path': str(media),
                    'no_lab': False, 'no_archive': True, 'no_summary': True}
            with patch.object(transcribe, 'lab_to_markdown', return_value='\n合成分析'), \
                    patch.object(poll_tasks, 'lab_to_markdown', return_value='\n合成分析'), \
                    contextlib.redirect_stdout(io.StringIO()):
                sync = transcribe._transcribe_one(Client(), media, args, 'cn')
                poll = poll_tasks.finish_task(Client(), task)
            self.assertEqual(original.read_text(encoding='utf-8'), '人工稿')
            for path in (sync['output_paths'][0], poll['output_path']):
                self.assertIn('合成分析', Path(path).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
