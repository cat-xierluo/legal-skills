"""Local synthetic media and fake process tests; never uses devices or network."""
import json
import os
import subprocess
import tempfile
import time
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import trim_silences as trim


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def make_audio(self, name, sources):
        out = self.root / name
        cmd = [trim.find_ffmpeg('ffmpeg'), '-v', 'error', '-n']
        for source in sources:
            cmd += ['-f', 'lavfi', '-i', source]
        if len(sources) > 1:
            labels = ''.join(f'[{i}:a]' for i in range(len(sources)))
            cmd += ['-filter_complex', f'{labels}concat=n={len(sources)}:v=0:a=1[a]', '-map', '[a]']
        subprocess.run(cmd + [str(out)], check=True, capture_output=True)
        return out

    def test_silence_voice_and_brief_speech(self):
        silence = 'anullsrc=r=8000:cl=mono:d=125'
        voice = 'sine=frequency=1000:sample_rate=8000:duration=125'
        silent = self.make_audio('silent.wav', [silence])
        speech = self.make_audio('speech.wav', [voice])
        interrupted = self.make_audio('interrupted.wav', [silence,
            'sine=frequency=1000:sample_rate=8000:duration=0.3', silence])
        self.assertEqual(len(trim.detect_silent_segments(silent, -30, 120)), 1)
        self.assertEqual(trim.detect_silent_segments(speech, -30, 120), [])
        parts = trim.detect_silent_segments(interrupted, -30, 120)
        self.assertEqual(len(parts), 2)
        for mode in ('both', 'silence'):
            selected = trim.select_segments(parts, [trim.Segment(0, 251)], mode)
            self.assertEqual(len(selected), 2)
            self.assertLess(selected[0].end, selected[1].start)

    def test_decode_failure_is_distinct(self):
        bad = self.root / 'bad.wav'
        bad.write_bytes(b'invalid audio')
        with self.assertRaisesRegex(RuntimeError, '静音检测失败'):
            trim.detect_silent_segments(bad, -30, 120)

    def test_start_failure_has_explicit_status(self):
        with patch.object(trim.tempfile, 'tempdir', str(self.root)), patch.object(trim.subprocess, 'Popen', side_effect=OSError('fake launch failure')):
            result = trim.start_background(['-i', 'synthetic.mp4'])
        self.assertEqual(result['status'], 'start_failed')
        self.assertEqual(result['exit_code'], 1)
        self.assertEqual(json.loads((Path(result['job_dir']) / 'status.json').read_text())['status'], 'start_failed')

    def test_delayed_worker_success_then_failure(self):
        job = self.root / 'job'
        job.mkdir()
        started, finish = threading.Event(), threading.Event()
        output = self.root / 'result.mp4'
        def work():
            started.set()
            self.assertTrue(finish.wait(5))
            output.write_bytes(b'fake encoded data')
            return {'output': str(output), 'report': 'test-report'}
        worker = threading.Thread(target=trim.execute_worker, args=(job, work))
        worker.start()
        self.assertTrue(started.wait(5))
        self.assertEqual(json.loads((job / 'status.json').read_text())['status'], 'running')
        self.assertFalse(output.exists())
        finish.set()
        worker.join(5)
        self.assertFalse(worker.is_alive())
        state = json.loads((job / 'status.json').read_text())
        self.assertEqual((state['status'], state['exit_code']), ('completed', 0))
        self.assertEqual(state['output'], str(output))
        def fail():
            raise RuntimeError('编码失败，退出码 8')
        self.assertEqual(trim.execute_worker(job, fail), 1)
        state = json.loads((job / 'status.json').read_text())
        self.assertEqual((state['status'], state['exit_code']), ('failed', 1))
        self.assertIn('编码失败', state['error'])

    def test_real_detached_cli_success_and_encode_failure(self):
        cli = Path(trim.__file__).absolute()
        ffmpeg = trim.find_ffmpeg('ffmpeg')
        video = self.root / 'demo.mp4'
        subprocess.run([ffmpeg, '-v', 'error', '-n', '-f', 'lavfi', '-i',
                        'color=c=black:s=64x64:r=2:d=2', '-f', 'lavfi', '-i',
                        'sine=frequency=1000:sample_rate=8000:duration=2',
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(video)],
                       check=True, capture_output=True)
        original = video.read_bytes()
        old_output = self.root / 'demo_trimmed.mp4'
        old_output.write_bytes(b'pre-existing')
        env = {**os.environ, 'TMPDIR': str(self.root), 'PYTHONDONTWRITEBYTECODE': '1'}
        def launch(source):
            result = subprocess.run([sys.executable, str(cli), '-i', str(source), '--detach',
                                     '--mode', 'silence', '--min-duration', '1', '--codec', 'x264'],
                                    capture_output=True, text=True, env=env, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            info = json.loads(result.stdout.strip().splitlines()[-1])
            self.assertEqual(info['status'], 'started')
            self.assertGreater(info['pid'], 0)
            self.assertTrue(Path(info['log']).exists())
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                check = subprocess.run([sys.executable, str(cli), '--job-status', info['job_dir']],
                                       capture_output=True, text=True, env=env, timeout=5)
                state = json.loads(check.stdout)
                if state['status'] in ('completed', 'failed'):
                    return check, state
                time.sleep(0.1)
            self.fail('background task did not finish')
        check, state = launch(video)
        self.assertEqual((check.returncode, state['status']), (0, 'completed'), state)
        self.assertTrue(Path(state['output']).is_file())
        self.assertTrue(Path(state['report']).is_file())
        self.assertEqual(old_output.read_bytes(), b'pre-existing')
        self.assertEqual(video.read_bytes(), original)
        video_cut = self.root / 'with-gap.mp4'
        subprocess.run([ffmpeg, '-v', 'error', '-n', '-f', 'lavfi', '-i',
                        'color=c=black:s=64x64:r=2:d=4', '-f', 'lavfi', '-i',
                        'anullsrc=r=8000:cl=mono:d=2', '-f', 'lavfi', '-i',
                        'sine=frequency=1000:sample_rate=8000:duration=2',
                        '-filter_complex', '[1:a][2:a]concat=n=2:v=0:a=1[a]',
                        '-map', '0:v', '-map', '[a]', '-c:v', 'libx264',
                        '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(video_cut)],
                       check=True, capture_output=True)
        check, state = launch(video_cut)
        self.assertEqual((check.returncode, state['status']), (0, 'completed'), state)
        report = json.loads(Path(state['report']).read_text())
        self.assertEqual(len(report['removed_segments']), 1)
        self.assertEqual(len(list(Path(state['clips_dir']).glob('*.mp4'))), 1)
        final = Path(state['output'])
        clip = next(Path(state['clips_dir']).glob('*.mp4'))
        for item in (final, clip):
            probe = subprocess.run([trim.find_ffmpeg('ffprobe'), '-v', 'error', '-show_entries',
                                    'format=duration', '-of', 'default=nw=1:nk=1', str(item)],
                                   capture_output=True, text=True, check=True)
            self.assertGreater(float(probe.stdout.strip()), 0)
        audio = self.make_audio('no-video.wav', ['anullsrc=r=8000:cl=mono:d=2',
            'sine=frequency=1000:sample_rate=8000:duration=2'])
        check, state = launch(audio)
        self.assertNotEqual(check.returncode, 0)
        self.assertEqual(state['status'], 'failed')
        self.assertIn('剪切失败', state['error'])
        self.assertFalse((self.root / 'no-video_trimmed.mp4').exists())

    def test_encoding_failure_checked_even_without_cuts(self):
        result = subprocess.CompletedProcess([], 7, '', 'synthetic error')
        with patch.object(trim.subprocess, 'run', return_value=result), patch.object(trim, '_save_failure_log', return_value=self.root / 'error.log'):
            ok, message = trim.cut_segments(self.root / 'input.mp4', [], self.root / 'output.mp4', [])
        self.assertFalse(ok)
        self.assertIn('编码失败', message)
        self.assertFalse((self.root / 'output.mp4').exists())


if __name__ == '__main__':
    unittest.main()
