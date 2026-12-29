"""Offline metadata and CLI resume tests using local fake executables."""
import json
import os
from pathlib import Path
import subprocess
import shutil
import time
from unittest.mock import patch
import sys
import tempfile
import unittest

import yaml
import lenovo_batch as batch


class LenovoBatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.skills = self.root / 'project' / 'skills' / 'sample'
        self.skills.mkdir(parents=True)
        self.source = self.skills / 'SKILL.md'
        self.source.write_text('---\nname: sample\ndescription: 合成描述\nversion: "1.0.0"\n---\n正文\n')
        self.allowlist = self.root / 'allow.yaml'
        self.allowlist.write_text('sample:\n  display_name: "合成展示"\n')
        self.results = self.root / 'results.jsonl'
        self.stage_root = self.root / 'staging'; self.stage_root.mkdir()
        self.pushes = self.root / 'pushes.txt'
        self.prepare = self.root / 'prepare.sh'
        self.prepare.write_text('''#!/bin/sh
set -e
src="$3"
name=$(basename "$src")
dst="$SKILL_PUBLISH_BATCH_PREPARED_ROOT/lenovo-publish-$name"
rm -rf "$dst"
mkdir -p "$dst"
cp "$src/SKILL.md" "$dst/SKILL.md"
python3 - "$dst/SKILL.md" <<'INJECT'
import json, os, pathlib, sys
p = pathlib.Path(sys.argv[1])
s = p.read_text()
key = 'slug: ' + json.dumps(os.environ['SKILL_PUBLISH_BATCH_SLUG'], ensure_ascii=False)
name = 'displayName: ' + json.dumps(os.environ['SKILL_PUBLISH_BATCH_DISPLAY_NAME'], ensure_ascii=False)
pos = s.find('---', 3)
p.write_text(s[:pos] + key + '\\n' + name + '\\n' + s[pos:])
INJECT
''')
        self.cli = self.root / 'fake-cli'
        self.cli.write_text('''#!/usr/bin/env python3
import os, pathlib, sys, zipfile
if sys.argv[1:] != ['package']:
    sys.exit(9)
pathlib.Path('dist').mkdir(exist_ok=True)
with zipfile.ZipFile('dist/candidate.zip', 'w') as archive:
    for name in ('SKILL.md', '.skill-config.json'):
        info = zipfile.ZipInfo(name, (int(os.environ.get('TEST_ZIP_YEAR', '2024')), 1, 1, 0, 0, 0))
        archive.writestr(info, pathlib.Path(name).read_bytes())
''')
        self.cli.chmod(0o700)
        self.helper = self.root / 'fake-push'
        self.helper.write_text('''#!/bin/sh
printf 'push\\n' >> "$TEST_PUSHES"
printf 'appId: 12345\\n'
''')
        self.helper.chmod(0o700)

    def run_batch(self):
        env = {'PATH': os.environ.get('PATH', ''), 'PYTHONPATH': os.environ.get('PYTHONPATH', ''), 'TEST_PUSHES': str(self.pushes), 'PYTHONDONTWRITEBYTECODE': '1',
               'TMPDIR': str(self.root), 'HOME': str(self.root), 'TEST_ZIP_YEAR': str(getattr(self, 'zip_year', 2024))}
        return subprocess.run(['bash', str(Path(batch.__file__).with_name('push-lenovo-batch.sh')), '--skills-root', str(self.root / 'project'),
                               '--allowlist', str(self.allowlist), '--results-file', str(self.results),
                               '--prepared-root', str(self.stage_root), '--prepare-script', str(self.prepare),
                               '--cli', str(self.cli), '--push-helper', str(self.helper)],
                              capture_output=True, text=True, env=env, timeout=10)

    def test_resume_tracks_exact_candidate_and_latest_receipt(self):
        first = self.run_batch()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn('success=1 skipped=0 failed=0', first.stdout)
        retry = self.run_batch()
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertIn('success=0 skipped=1 failed=0', retry.stdout)
        self.assertEqual(self.pushes.read_text().count('push'), 1)
        self.source.write_text(self.source.read_text().replace('1.0.0', '1.1.0'))
        self.assertIn('success=1', self.run_batch().stdout)
        self.source.write_text(self.source.read_text().replace('正文', '新正文'))
        self.assertIn('success=1', self.run_batch().stdout)
        self.assertEqual(self.pushes.read_text().count('push'), 3)
        records = batch.load_receipts(self.results)
        latest = records[-1]
        self.assertEqual(latest['status'], 'success')
        # An older failure followed by success must resolve to the later success.
        with self.results.open('a') as f:
            f.write(json.dumps({**latest, 'status': 'failed'}) + '\n')
            f.write(json.dumps({**latest, 'status': 'success'}) + '\n')
        self.assertIn('skipped=1', self.run_batch().stdout)
        self.assertEqual(self.pushes.read_text().count('push'), 3)
        # An uncertain most recent push must stop rather than duplicate it.
        with self.results.open('a') as f:
            f.write(json.dumps({**latest, 'status': 'indeterminate'}) + '\n')
        result = self.run_batch()
        self.assertEqual(result.returncode, 1)
        self.assertIn('failed=1', result.stdout)
        self.assertEqual(self.pushes.read_text().count('push'), 3)
        # A claimed success without a concrete receipt is not an effective success.
        with self.results.open('a') as f:
            f.write(json.dumps({k: v for k, v in latest.items() if k != 'app_id'}) + '\n')
        self.assertEqual(self.run_batch().returncode, 1)
        self.assertEqual(self.pushes.read_text().count('push'), 3)

    def test_push_unknown_and_package_error_exit_nonzero(self):
        self.helper.write_text("#!/bin/sh\nprintf 'push\\n' >> \"$TEST_PUSHES\"\nprintf 'appId: 12345\\n'\nexit 3\n")
        result = self.run_batch()
        self.assertEqual(result.returncode, 1)
        self.assertIn('failed=1', result.stdout)
        self.assertEqual(batch.load_receipts(self.results)[-1]['status'], 'indeterminate')
        self.assertEqual(self.pushes.read_text().count('push'), 1)
        self.assertEqual(self.run_batch().returncode, 1)
        self.assertEqual(self.pushes.read_text().count('push'), 1)
        self.results.unlink()
        self.cli.write_text('#!/bin/sh\nexit 3\n')
        result = self.run_batch()
        self.assertEqual(result.returncode, 1)
        self.assertIn('failed=1', result.stdout)
        self.assertEqual(batch.load_receipts(self.results)[-1]['status'], 'failed')

    def test_empty_or_invalid_list_stops_before_prepare(self):
        for value in ('{}\n', 'sample:\n  display_name: ""\n'):
            with self.subTest(value=value):
                self.allowlist.write_text(value)
                result = self.run_batch()
                self.assertEqual(result.returncode, 2)
                self.assertFalse(self.pushes.exists())
                self.assertFalse(self.results.exists())

    def test_metadata_yaml_quotes_multiline_conflict(self):
        self.source.write_text('---\nname: sample\ndescription: |\n  第一行 "引号"\n  第二行\\\\路径\nmetadata:\n  version: "1.2.3"\n---\n正文\n')
        metadata = batch.load_metadata(self.source)
        self.assertEqual(metadata['version'], '1.2.3')
        config = batch.package_config('sample', {'display_name': '展示 "引号"'}, metadata, {'ignore': ['private/**'], 'extra': 'kept'})
        self.assertIn('private/**', config['ignore'])
        self.assertEqual(config['extra'], 'kept')
        with self.assertRaises(ValueError):
            batch.package_config('sample', {'display_name': '展示'}, metadata, {'ignore': 'bad'})
        self.assertEqual(json.loads(json.dumps(config, ensure_ascii=False)), config)
        self.assertEqual(metadata['description'], '第一行 "引号"\n第二行\\\\路径\n')
        self.source.write_text('---\nname: sample\ndescription: 测试\nversion: "1.0.0"\nmetadata:\n  version: "2.0.0"\n---\n')
        with self.assertRaisesRegex(ValueError, '冲突'):
            batch.load_metadata(self.source)

    def test_interactive_push_adapter_with_local_fake_cli(self):
        expect = shutil.which('expect', path=os.defpath)
        if not expect:
            self.skipTest('系统未提供 expect')
        spaced = self.root / 'folder with spaces'; spaced.mkdir()
        fake = spaced / 'interactive cli'
        package = spaced / 'fixture with spaces.zip'
        package.write_bytes(b'synthetic')
        capture = self.root / 'captured'
        fake.write_text("#!/bin/sh\n[ \"$#\" -eq 3 ] && [ \"$1\" = push ] && [ \"$2\" = --zipAbsPath ] && [ \"$3\" = \"$EXPECTED_ZIP\" ] || exit 19\nprintf 'Update Notes >'\nread note\nprintf 'continue?'\nread answer\nprintf '%s\\n%s\\n' \"$note\" \"$answer\" > \"$CAPTURE\"\nprintf 'appId: 12345\\n'\nexit 0\n")
        fake.chmod(0o700)
        with patch.dict(os.environ, {'EXPECTED_ZIP': str(package), 'CAPTURE': str(capture)}):
            status, app_id = batch.push_package([str(fake)], package, '1.0.0', None, expect_bin=expect, timeout=5)
            self.assertEqual((status, app_id), ('success', '12345'))
            lines = capture.read_text().splitlines()
            self.assertTrue(lines[0].startswith('v1.0.0:'))
            self.assertEqual(lines[1], 'y')
            fake.write_text(fake.read_text().replace('exit 0', 'exit 7'))
            status, app_id = batch.push_package([str(fake)], package, '1.0.0', None, expect_bin=expect, timeout=5)
            self.assertEqual((status, app_id), ('indeterminate', None))

    def test_git_tracked_skill_metadata_roundtrip_with_sparse_checkout(self):
        repo = Path(batch.__file__).absolute().parents[3]
        listed = subprocess.run(['git', 'ls-tree', '-rz', '--name-only', 'HEAD', '--', 'skills'],
                                cwd=repo, check=True, capture_output=True).stdout
        paths = [path.decode() for path in listed.split(b'\0') if path and
                 len(Path(path.decode()).parts) == 3 and path.decode().endswith('/SKILL.md')]
        self.assertTrue(paths, '未发现已跟踪的 Skill 入口')
        for entry in paths:
            with self.subTest(entry=entry):
                text = subprocess.run(['git', 'show', f'HEAD:{entry}'], cwd=repo,
                                      check=True, capture_output=True, text=True).stdout
                original = yaml.safe_load(text.split('---', 2)[1])
                version = original.get('version') or (original.get('metadata') or {}).get('version')
                self.source.write_text(text, encoding='utf-8')
                metadata = batch.load_metadata(self.source)
                config = batch.package_config('sample', {'display_name': '合成展示'}, metadata)
                roundtrip = json.loads(json.dumps(config, ensure_ascii=False))
                self.assertTrue(roundtrip['version'])
                self.assertEqual(roundtrip['version'], version)
                self.assertEqual(roundtrip['description'], original['description'])

    def _command_and_env(self, results=None, stage=None):
        env = {'PATH': os.environ.get('PATH', ''), 'PYTHONPATH': os.environ.get('PYTHONPATH', ''),
               'TEST_PUSHES': str(self.pushes), 'TEST_STARTED': str(self.root / 'started'),
               'TEST_RELEASE': str(self.root / 'release'), 'PYTHONDONTWRITEBYTECODE': '1',
               'TMPDIR': str(self.root), 'HOME': str(self.root)}
        args = ['bash', str(Path(batch.__file__).with_name('push-lenovo-batch.sh')),
                '--skills-root', str(self.root / 'project'), '--allowlist', str(self.allowlist),
                '--results-file', str(results or self.results), '--prepared-root', str(stage or self.stage_root),
                '--prepare-script', str(self.prepare), '--cli', str(self.cli), '--push-helper', str(self.helper)]
        return args, env

    def test_receipt_link_is_not_followed(self):
        target = self.root / 'existing-receipt'
        target.write_bytes(b'original')
        self.results.symlink_to(target)
        with self.assertRaisesRegex(ValueError, '符号链接'):
            with batch.batch_locks(self.results, self.root):
                self.fail('不应锁定链接目标')
        self.assertEqual(target.read_bytes(), b'original')

    def test_concurrent_batches_sharing_receipts_or_stage_are_blocked(self):
        for conflict in ('receipt', 'receipt-hardlink', 'stage'):
            with self.subTest(conflict=conflict):
                self.helper.write_text("#!/bin/sh\nprintf 'push\\n' >> \"$TEST_PUSHES\"\ntouch \"$TEST_STARTED\"\nwhile [ ! -f \"$TEST_RELEASE\" ]; do sleep 0.05; done\nprintf 'appId: 12345\\n'\n")
                self.helper.chmod(0o700)
                for path in (self.root / 'started', self.root / 'release', self.pushes, self.results):
                    path.unlink(missing_ok=True)
                args, env = self._command_and_env()
                proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
                try:
                    deadline = time.monotonic() + 15
                    while not (self.root / 'started').exists() and time.monotonic() < deadline:
                        if proc.poll() is not None:
                            self.fail(f'首个任务提前退出: {proc.communicate()}')
                        time.sleep(0.05)
                    self.assertTrue((self.root / 'started').exists())
                    other_stage = self.root / 'other stage'; other_stage.mkdir(exist_ok=True)
                    other_results = self.root / 'other-results.jsonl'
                    if conflict == 'receipt-hardlink':
                        other_results.unlink(missing_ok=True)
                        os.link(self.results, other_results)
                    other_args, other_env = self._command_and_env(
                        results=self.results if conflict == 'receipt' else other_results,
                        stage=other_stage if conflict != 'stage' else self.stage_root)
                    other = subprocess.run(other_args, capture_output=True, text=True, env=other_env, timeout=10)
                    self.assertEqual(other.returncode, 2, other.stdout + other.stderr)
                    self.assertIn('资源被占用', other.stderr)
                    self.assertEqual(self.pushes.read_text().count('push'), 1)
                finally:
                    (self.root / 'release').touch()
                    stdout, stderr = proc.communicate(timeout=10)
                self.assertEqual(proc.returncode, 0, stdout + stderr)

    def test_identical_contents_with_different_zip_bytes_are_not_skipped(self):
        import zipfile
        self.zip_year = 2024
        self.assertEqual(self.run_batch().returncode, 0)
        first = (self.stage_root / 'lenovo-publish-sample/dist/candidate.zip').read_bytes()
        self.zip_year = 2025
        second_result = self.run_batch()
        self.assertEqual(second_result.returncode, 0, second_result.stderr)
        self.assertIn('success=1 skipped=0', second_result.stdout)
        second = (self.stage_root / 'lenovo-publish-sample/dist/candidate.zip').read_bytes()
        self.assertNotEqual(first, second)
        import io
        with zipfile.ZipFile(io.BytesIO(first)) as a, zipfile.ZipFile(io.BytesIO(second)) as b:
            self.assertEqual({n: a.read(n) for n in a.namelist()}, {n: b.read(n) for n in b.namelist()})
        self.assertEqual(self.pushes.read_text().count('push'), 2)

    def test_pending_receipt_is_synced_before_push(self):
        args, env = self._command_and_env()
        actual_fsync = os.fsync
        synced = []
        def observe_fsync(fd):
            import stat
            if stat.S_ISREG(os.fstat(fd).st_mode):
                synced.append((os.fstat(fd).st_dev, os.fstat(fd).st_ino))
            return actual_fsync(fd)
        def fake_push(*unused):
            st = self.results.stat()
            self.assertIn((st.st_dev, st.st_ino), synced)
            self.assertEqual(batch.load_receipts(self.results)[-1]['status'], 'indeterminate')
            return 'success', '12345'
        with patch.dict(os.environ, env, clear=True), patch.object(batch.os, 'fsync', side_effect=observe_fsync), \
             patch.object(batch, 'push_package', side_effect=fake_push):
            result = batch.main(args[2:])
        self.assertEqual(result, 0)
        self.assertEqual(batch.load_receipts(self.results)[-1]['status'], 'success')

    def test_candidate_changed_after_pending_receipt_is_not_uploaded(self):
        args, env = self._command_and_env()
        real_append = batch.append_receipt
        def tamper_after_intent(fd, path, record):
            real_append(fd, path, record)
            if record['status'] == 'indeterminate':
                (self.stage_root / 'lenovo-publish-sample/dist/candidate.zip').write_bytes(b'altered')
        with patch.dict(os.environ, env, clear=True), patch.object(batch, 'append_receipt', side_effect=tamper_after_intent), \
             patch.object(batch, 'push_package') as push:
            result = batch.main(args[2:])
        self.assertNotEqual(result, 0)
        push.assert_not_called()
        self.assertEqual(batch.load_receipts(self.results)[-1]['status'], 'failed')

    def test_failed_receipt_fsync_prevents_push(self):
        args, env = self._command_and_env()
        real_fsync = os.fsync
        def fail_receipt(fd):
            import stat
            if stat.S_ISREG(os.fstat(fd).st_mode):
                raise OSError('synthetic receipt fsync error')
            return real_fsync(fd)
        with patch.dict(os.environ, env), patch.object(batch.os, 'fsync', side_effect=fail_receipt):
            result = batch.main(args[2:])
        self.assertNotEqual(result, 0)
        self.assertFalse(self.pushes.exists())


if __name__ == '__main__':
    unittest.main()
