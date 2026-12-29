"""CLI result semantics exercised against a local fake CLI only."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).with_name('sync_skills.py')


class ConflictModes(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.fake = self.root / 'fake-cli'
        self.fake.write_text('''#!/bin/sh
case "$*" in
  *"workspace list"*) printf '%s\\n' '{"ok":true}'; exit 0;;
  *"skill import"*) printf '%s\\n' "$FAKE_RESPONSE"; exit "${FAKE_CODE:-0}";;
esac
exit 9
''')
        self.fake.chmod(0o700)
        self.manifest = self.root / 'manifest.json'

    def run_case(self, mode, strategy, response, code):
        self.manifest.write_text(json.dumps({'skills': [{'name': 'sample', 'source': 'github',
                                  'url': 'https://example.invalid/sample', 'on_conflict': strategy}]}))
        env = {'PATH': os.environ.get('PATH', ''), 'FAKE_RESPONSE': json.dumps(response), 'FAKE_CODE': str(code),
               'HOME': str(self.root), 'TMPDIR': str(self.root), 'PYTHONDONTWRITEBYTECODE': '1'}
        return subprocess.run([sys.executable, str(SCRIPT), '--manifest', str(self.manifest),
                               '--mode', mode, '--multica-bin', str(self.fake)],
                              capture_output=True, text=True, env=env, timeout=10)

    def test_init_update_and_plan(self):
        cases = [('init', 'fail', {'status': 'conflict'}, 1, 0, 'conflict(existed): 1', 'failed: 0'),
                 ('update', 'fail', {'status': 'conflict'}, 1, 1, 'conflict(existed): 0', 'failed: 1'),
                 ('update', 'skip', {'status': 'skipped'}, 0, 0, 'policy 1', 'failed: 0'),
                 ('update', 'overwrite', {'status': 'failed', 'existing_skill': {'can_overwrite': False}}, 1, 1, 'failed: 1', 'imported: 0'),
                 ('update', 'overwrite', {'status': 'updated'}, 0, 0, 'updated 1', 'failed: 0'),
                 ('plan', 'fail', {'status': 'conflict'}, 1, 0, '[dry-run]', 'failed: 0')]
        for mode, strategy, response, cli_code, expected, *messages in cases:
            with self.subTest(mode=mode, strategy=strategy, response=response):
                result = self.run_case(mode, strategy, response, cli_code)
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                for message in messages:
                    self.assertIn(message, result.stdout)

    def test_each_mode_conflict_skip_permission_and_update(self):
        signals = [('fail', {'status': 'conflict'}, 1),
                   ('skip', {'status': 'skipped'}, 0),
                   ('overwrite', {'status': 'failed', 'reason': 'permission denied'}, 1),
                   ('overwrite', {'status': 'updated'}, 0)]
        for mode in ('init', 'update', 'plan'):
            for policy, response, cli_code in signals:
                with self.subTest(mode=mode, policy=policy, status=response['status']):
                    result = self.run_case(mode, policy, response, cli_code)
                    expected = 0 if mode == 'plan' else (0 if response['status'] in ('skipped', 'updated') or (mode == 'init' and response['status'] == 'conflict') else 1)
                    self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                    self.assertIn(f'failed: {1 if expected else 0}', result.stdout)
                    if mode == 'plan':
                        self.assertIn('imported: 0 (created 0, updated 0)', result.stdout)

    def test_legacy_conflicts_and_failure_codes(self):
        for mode, strategy, expected in [('init', 'fail', 0), ('update', 'skip', 0), ('update', 'fail', 1)]:
            with self.subTest(mode=mode, strategy=strategy):
                result = self.run_case(mode, strategy, 'already exists', 1)
                self.assertEqual(result.returncode, expected)
        result = self.run_case('update', 'overwrite', {'status': 'updated'}, 1)
        self.assertEqual(result.returncode, 1)


if __name__ == '__main__':
    unittest.main()
