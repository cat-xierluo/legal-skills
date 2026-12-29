"""在临时脚本中替换系统命令，绝不调用真实日历或提醒事项。"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


HERE = Path(__file__).resolve().parent


class TimeGuardsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        shutil.copy2(HERE / 'parse_time.py', self.root)
        for name in ('create_event.sh', 'create_reminder.sh', 'update_event.sh', 'find_event.sh'):
            source = (HERE / name).read_text(encoding='utf-8')
            (self.root / name).write_text(source.replace('/usr/bin/osascript', '"$TEST_OSASCRIPT"'), encoding='utf-8')
        self.stub = self.root / 'osascript-stub'
        self.stub.write_text('#!/bin/bash\ncat > "$TEST_CAPTURE"\n', encoding='utf-8')
        self.stub.chmod(0o755)
        self.remind = self.root / 'remindctl'
        self.remind.write_text('#!/bin/bash\nprintf "%s\\n" "$@" > "$TEST_CAPTURE"\n', encoding='utf-8')
        self.remind.chmod(0o755)
        self.capture = self.root / 'capture'
        self.env = dict(os.environ, TZ='Etc/GMT-8', PATH=f'{self.root}:/usr/bin:/bin',
                        TEST_OSASCRIPT=str(self.stub), TEST_CAPTURE=str(self.capture))

    def run_script(self, name, *args):
        self.capture.unlink(missing_ok=True)
        return subprocess.run(['bash', str(self.root / name), *args], env=self.env,
                              capture_output=True, text=True)

    def test_event_offsets_and_invalid_do_not_reach_system(self):
        result = self.run_script('create_event.sh', '样例', '模拟日历', '2026-01-01T09:00Z')
        self.assertEqual(result.returncode, 0, result.stderr)
        first = self.capture.read_text()
        self.assertIn('set hours of startDate to 17', first)
        result = self.run_script('create_event.sh', '样例', '模拟日历', '2026-01-01T17:00+08:00')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(first, self.capture.read_text())
        result = self.run_script('create_event.sh', '样例', '模拟日历', '2026-01-01T09:00+08:00')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('set hours of startDate to 9', self.capture.read_text())
        result = self.run_script('create_event.sh', '样例', '模拟日历', 'invalid')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.capture.exists())

    def test_reminder_offsets_and_invalid_do_not_reach_system(self):
        result = self.run_script('create_reminder.sh', '样例', '模拟清单', '2026-01-01T09:00Z')
        self.assertEqual(result.returncode, 0, result.stderr)
        first = self.capture.read_text()
        self.assertIn('2026-01-01 17:00', first)
        result = self.run_script('create_reminder.sh', '样例', '模拟清单', '2026-01-01T17:00+08:00')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(first, self.capture.read_text())
        result = self.run_script('create_reminder.sh', '样例', '模拟清单', '2026-01-01T09:00+08:00')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('2026-01-01 09:00', self.capture.read_text())
        result = self.run_script('create_reminder.sh', '样例', '模拟清单', 'invalid')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.capture.exists())

    def test_update_and_find_reject_invalid_before_system(self):
        cases = [('update_event.sh', ('--calendar', '模拟日历', '--uid', 'fixture', '-', 'invalid')),
                 ('find_event.sh', ('模拟日历', 'invalid'))]
        for name, args in cases:
            with self.subTest(name=name):
                result = self.run_script(name, *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.capture.exists())

    def test_update_and_find_convert_explicit_offsets(self):
        result = self.run_script('update_event.sh', '--calendar', '模拟日历', '--uid',
                                 'fixture', '-', '2026-01-01T09:00Z')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('set hours of sd to 17', self.capture.read_text())
        result = self.run_script('find_event.sh', '模拟日历', '2026-01-01T09:00Z')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('set hours of winStart to 17', self.capture.read_text())

    def test_invalid_offsets_stop_before_system(self):
        for suffix in ('+08:60', '-23:90', '+24:00', '-24:00'):
            with self.subTest(suffix=suffix):
                result = self.run_script('create_event.sh', '样例', '模拟日历', '2026-01-01T09:00' + suffix)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.capture.exists())

    def test_nonexistent_or_ambiguous_system_wall_clock(self):
        self.env['TZ'] = 'America/New_York'
        for value in ('2026-03-08T02:30', '2026-11-01T01:30', '2026-11-01T05:30Z', '2026-11-01T06:30Z'):
            with self.subTest(value=value):
                result = self.run_script('create_reminder.sh', '样例', '模拟清单', value)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.capture.exists())
        result = self.run_script('create_event.sh', '样例', '模拟日历', '2026-03-08T01:30')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('set hours of endDate to 3', self.capture.read_text())

    def test_reminder_fallback_uses_same_converted_components(self):
        self.env['PATH'] = '/usr/bin:/bin'
        result = self.run_script('create_reminder.sh', '样例', '模拟清单', '2026-01-01T09:00Z')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('set hours of d to 17', self.capture.read_text())
        result = self.run_script('create_reminder.sh', '样例', '模拟清单', 'invalid')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.capture.exists())


if __name__ == '__main__':
    unittest.main()
