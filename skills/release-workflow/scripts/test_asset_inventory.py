"""离线核验资产身份；gh 与构建产物均使用临时替身。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


class InventoryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.scripts = self.root / 'skills' / 'release-workflow' / 'scripts'
        self.scripts.mkdir(parents=True)
        for name in ('asset_inventory.py', 'release-monorepo.sh'):
            shutil.copy2(HERE / name, self.scripts / name)
        self.assets = self.root / 'assets'
        self.assets.mkdir()
        (self.assets / 'a.zip').write_bytes(b'AAAA')
        (self.assets / 'b.zip').write_bytes(b'BBBBB')
        self.names = self.root / 'names.txt'
        self.names.write_text('a.zip\nb.zip\n', encoding='utf-8')
        self.manifest = self.root / 'manifest.json'
        result = subprocess.run([sys.executable, '-B', str(self.scripts / 'asset_inventory.py'),
                                 'snapshot', '--directory', str(self.assets), '--names-file', str(self.names)],
                                capture_output=True, text=True, check=True)
        self.manifest.write_text(result.stdout, encoding='utf-8')
        self.expected = json.loads(result.stdout)
        self.remote = self.root / 'release.json'
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        gh = self.bin / 'gh'
        gh.write_text('#!/bin/bash\ncat "$RELEASE_FIXTURE"\n', encoding='utf-8')
        gh.chmod(0o755)

    def check(self, assets):
        self.remote.write_text(json.dumps({'assets': assets}), encoding='utf-8')
        env = dict(os.environ, PATH=f'{self.bin}:/usr/bin:/bin', RELEASE_FIXTURE=str(self.remote),
                   PYTHONDONTWRITEBYTECODE='1')
        command = 'source "$1"; verify_release_assets test-tag "$2" "$3"'
        return subprocess.run(['bash', '-c', command, 'fixture', str(self.scripts / 'release-monorepo.sh'),
                               str(self.manifest), str(self.assets)], env=env, capture_output=True, text=True)

    def test_order_independent_and_swapped_asset_fails(self):
        result = self.check(list(reversed(self.expected)))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('VERIFIED', result.stdout)
        changed = [self.expected[0], dict(self.expected[1], name='c.zip')]
        result = self.check(changed)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('MISMATCH', result.stdout)
        self.assertIn('b.zip', result.stdout)
        self.assertIn('c.zip', result.stdout)

    def test_size_digest_missing_and_duplicates(self):
        cases = [
            ([self.expected[0], dict(self.expected[1], size=6)], 'MISMATCH', 1),
            ([self.expected[0], dict(self.expected[1], digest='sha256:' + '0' * 64)], 'MISMATCH', 1),
            ([self.expected[0], dict(self.expected[1], digest=None)], 'NOT_VERIFIED', 2),
            ([self.expected[0], {k: v for k, v in self.expected[1].items() if k != 'size'}], 'NOT_VERIFIED', 2),
            ([self.expected[0], self.expected[0]], 'MISMATCH', 1),
        ]
        for assets, status, code in cases:
            with self.subTest(status=status, assets=assets):
                result = self.check(assets)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                self.assertIn(status, result.stdout)

    def test_local_asset_changed_after_freeze_fails(self):
        (self.assets / 'a.zip').write_bytes(b'DDDD')
        result = self.check(self.expected)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('本地资产自冻结后发生变化', result.stdout)

    def test_remote_fetch_failure_is_not_verified(self):
        gh = self.bin / 'gh'
        gh.write_text('#!/bin/bash\nexit 1\n', encoding='utf-8')
        gh.chmod(0o755)
        result = self.check(self.expected)
        self.assertEqual(result.returncode, 2)
        self.assertIn('NOT_VERIFIED', result.stderr)

    def test_malformed_remote_response_is_not_verified(self):
        gh = self.bin / 'gh'
        gh.write_text('#!/bin/bash\nprintf "not-json"\n', encoding='utf-8')
        gh.chmod(0o755)
        result = self.check(self.expected)
        self.assertEqual(result.returncode, 2)
        self.assertIn('NOT_VERIFIED', result.stderr)

    def test_snapshot_rejects_duplicate_and_outside_paths(self):
        for contents in ('a.zip\na.zip\n', '../outside.zip\n', ''):
            with self.subTest(contents=contents):
                self.names.write_text(contents, encoding='utf-8')
                result = subprocess.run([sys.executable, '-B', str(self.scripts / 'asset_inventory.py'),
                                         'snapshot', '--directory', str(self.assets),
                                         '--names-file', str(self.names)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn('NOT_VERIFIED', result.stderr)


if __name__ == '__main__':
    unittest.main()
