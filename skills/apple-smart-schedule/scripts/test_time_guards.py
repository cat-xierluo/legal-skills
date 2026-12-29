"""在临时脚本中替换系统命令，绝不调用真实日历或提醒事项。"""
import os
import re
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

    def test_update_interval_with_inert_applescript_event(self):
        # 执行实际生成的更新片段，但用纯 AppleScript 变量取代 Calendar 和事件。
        # 替身每次写入都检查中间区间，并记录字段写入顺序。
        cases = [
            ('-', '2026-01-01T11:00', '-', 'ERROR|', ''),
            ('-', '2026-01-01T12:00', '-', 'ERROR|', ''),
            ('-', '-', '2026-01-01T10:00', 'ERROR|', ''),
            ('-', '-', '2026-01-01T09:00', 'ERROR|', ''),
            ('-', '2026-01-01T10:30', '-', 'OK|S', 'S'),
            ('-', '-', '2026-01-01T10:30', 'OK|E', 'E'),
            ('-', '2026-01-01T12:00', '2026-01-01T13:00', 'OK|ES', 'ES'),
            ('-', '2026-01-01T08:00', '2026-01-01T09:00', 'OK|SE', 'SE'),
            ('-', '2026-01-01T10:30', '2026-01-01T12:00', 'OK|SE', 'SE'),
            ('new title', '-', '-', 'OK|T', 'T'),
            ('new title', '2026-01-01T12:00', '-', 'ERROR|', ''),
            ('invalid-original', '2026-01-01T12:00', '2026-01-01T13:00', 'ERROR||INVALID_EXISTING_EVENT_INTERVAL', ''),
        ]
        for title, start, end, expected, _ in cases:
            with self.subTest(title=title, start=start, end=end):
                result = self.run_script('update_event.sh', '--calendar', '模拟日历',
                                         '--uid', 'fixture', title, start, end)
                self.assertEqual(result.returncode, 0, result.stderr)
                generated = self.capture.read_text()
                block = generated.split('    -- 在写入任何字段前', 1)[1].split('    return "OK_UPDATED ', 1)[0]
                block = '-- 在写入任何字段前' + block
                block = block.replace('set oldStart to start date of e', 'set oldStart to fakeStart')
                block = block.replace('set oldEnd to end date of e', 'set oldEnd to fakeEnd')
                # 当前沙箱的 osascript 无法加载 Standard Additions 的 current date；
                # 把组件构造替换成可比较的整数，保留实际校验和写入分支。
                for flag, var in (('startSet', 'sd'), ('endSet', 'ed')):
                    pattern = rf'    if {flag} is 1 then\n      set {var} to current date\n(.*?)    end if'
                    match = re.search(pattern, block, re.S)
                    self.assertIsNotNone(match)
                    values = dict(re.findall(r'set (year|month|day|hours|minutes|seconds) of ' + var + r' to (\d+)', match.group(1)))
                    number = int(values['year'] + ''.join(values[k].zfill(2) for k in ('month', 'day', 'hours', 'minutes', 'seconds')))
                    block = block[:match.start()] + f'    if {flag} is 1 then set {var} to {number}\n' + block[match.end():]
                block = block.replace('set start date of e to sd',
                    'if sd is greater than or equal to fakeEnd then error "BAD_INTERMEDIATE"\n'
                    '      set fakeStart to sd\n      set writes to writes & "S"')
                block = block.replace('set end date of e to ed',
                    'if ed is less than or equal to fakeStart then error "BAD_INTERMEDIATE"\n'
                    '      set fakeEnd to ed\n      set writes to writes & "E"')
                # 单行 if 的替换需要一个完整语句块，否则只有第一条受条件控制。
                block = block.replace('if startSet is 1 then if sd', 'if startSet is 1 then\n      if sd')
                block = block.replace('set writes to writes & "S"\n      if endSet', 'set writes to writes & "S"\n      end if\n      if endSet')
                block = block.replace('if endSet is 1 then if ed', 'if endSet is 1 then\n      if ed')
                block = block.replace('set writes to writes & "E"\n    end if', 'set writes to writes & "E"\n      end if\n    end if')
                block = block.replace('if titleSet is 1 then set summary of e to titleStr', 'if titleSet is 1 then set writes to writes & "T"')
                block = block.replace('if locSet   is 1 then set location of e to locStr', 'if locSet is 1 then set writes to writes & "L"')
                block = block.replace('if notesSet is 1 then set description of e to notesStr', 'if notesSet is 1 then set writes to writes & "N"')
                prelude = '''set fakeStart to 20260101100000
set fakeEnd to 20260101110000
set writes to ""
'''
                if title == 'invalid-original':
                    prelude = prelude.replace('20260101110000', '20260101090000')
                flags = '\n'.join(line for line in generated.splitlines()
                                  if line.strip().startswith(('set titleSet to', 'set startSet to',
                                      'set endSet to', 'set locSet to', 'set notesSet to')))
                program = prelude + flags + '\ntry\n' + block + '\nreturn "OK|" & writes\non error errMsg\nreturn "ERROR|" & writes & "|" & errMsg\nend try\n'
                executed = subprocess.run(['/usr/bin/osascript', '-'], input=program,
                                          env=self.env, capture_output=True, text=True)
                self.assertEqual(executed.returncode, 0, executed.stderr)
                self.assertTrue(executed.stdout.strip().startswith(expected), executed.stdout)
                if expected == 'ERROR|':
                    self.assertIn('ERROR||INVALID_EVENT_INTERVAL', executed.stdout)

    def test_update_propagates_system_failure(self):
        self.stub.write_text('#!/bin/bash\ncat >/dev/null\necho synthetic-failure >&2\nexit 47\n')
        result = self.run_script('update_event.sh', '--calendar', '模拟日历', '--uid', 'fixture', 'title')
        self.assertEqual(result.returncode, 47)
        self.assertIn('synthetic-failure', result.stderr)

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
