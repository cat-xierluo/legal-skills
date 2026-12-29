"""仅使用临时脚本和本地发送器替身。"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class SendGuardTest(unittest.TestCase):
    def test_claw_rejects_unsupported_before_sender(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / 'mail-ops.sh'
            shutil.copy2(Path(__file__).with_name('mail-ops.sh'), script)
            marker = root / 'sender-called'
            env = dict(os.environ, MAIL_PROVIDER='claw', AGENT_EMAIL='', DISPLAY_NAME='', MARKER=str(marker))
            shell = 'source "$1"; shift; _claw_cli() { printf "%s\\n" "$@" > "$MARKER"; }; mail_send "$@"'
            base = ['--to', 'fixture@example.invalid', '--subject', '样例', '--body', '正文']
            for option in ('--cc', '--bcc', '--attachment', '--unknown', '--cc=fixture'):
                args = [option] if '=' in option else [option, 'fixture']
                result = subprocess.run(['bash', '-c', shell, 'test', str(script), *base, *args],
                                        env=env, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0, option)
                self.assertIn(option.split('=')[0], result.stderr)
                self.assertFalse(marker.exists())
            result = subprocess.run(['bash', '-c', shell, 'test', str(script), *base,
                                     '--cc', 'fixture', '--attachment', 'fixture'],
                                    env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('--cc', result.stderr)
            self.assertIn('--attachment', result.stderr)
            self.assertFalse(marker.exists())
            result = subprocess.run(['bash', '-c', shell, 'test', str(script), *base],
                                    env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(marker.read_text().splitlines(), ['compose', 'send', *base])


if __name__ == '__main__':
    unittest.main()
