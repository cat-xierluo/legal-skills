#!/usr/bin/env python3
"""Isolated integration regressions. Every identifier is generated synthetic data."""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import hashlib
import shutil

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
from privacy_check import Checker, PrivacyError, digest
BATCH = SCRIPTS.parents[1] / 'git-batch-commit/scripts/interactive_commit.py'
CASE = '(' + '2099' + ')' + '示例法院' + '民初' + '7654321' + '号'
PHONE = '1' + '38' + '0000' + '0000'
# Identifier-shaped value and the texts holding it are assembled at run time, so this
# source never contains a literal that matches a rule.
ID_NUMBER = '0' * 18
ONE = 'source https://example.invalid/item/' + ID_NUMBER + '\n'
TWO = 'first ' + ID_NUMBER + '\nsecond ' + ID_NUMBER + '\n'
DIAGNOSTIC = re.compile(r'rule=(\S+) source_sha256=([0-9a-f]{64}) content_sha256=([0-9a-f]{64}) line=(\d+)')
ENV = dict(os.environ, GIT_AUTHOR_NAME='Privacy Test', GIT_AUTHOR_EMAIL='privacy@example.invalid',
           GIT_COMMITTER_NAME='Privacy Test', GIT_COMMITTER_EMAIL='privacy@example.invalid',
           GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')


class PrivacyIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='privacy-tests-')
        self.root = Path(self.tmp.name)
        self.repo = self.root / 'repo'
        self.remote = self.root / 'remote.git'
        self.cmd('git', 'init', '--bare', str(self.remote), cwd=self.root)
        self.cmd('git', 'init', '-b', 'main', str(self.repo), cwd=self.root)
        self.git('remote', 'add', 'origin', str(self.remote))
        self.write('base.txt', 'base\n')
        self.commit('base')
        self.git('push', '-u', 'origin', 'main')
        self.base = self.git('rev-parse', 'HEAD').stdout.strip()
        self.git('switch', '-c', 'feat/privacy')

    def tearDown(self):
        self.tmp.cleanup()

    def cmd(self, *args, cwd=None, check=True, env=None):
        return subprocess.run(args, cwd=cwd or self.repo, env=env or ENV,
                              capture_output=True, text=True, check=check)

    def git(self, *args, **kwargs):
        return self.cmd('git', *args, **kwargs)

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def commit(self, message):
        self.git('add', '-A')
        self.git('commit', '-m', message)
        return self.git('rev-parse', 'HEAD').stdout.strip()

    def outgoing(self, *, baseline_remote=None):
        checker = Checker(self.repo)
        checker.scan_range(self.base, self.git('rev-parse', 'HEAD').stdout.strip(),
                           baseline_remote=baseline_remote)
        checker.finish()

    def batch(self, *args):
        return self.cmd(sys.executable, str(BATCH), *args, check=False)

    def assert_private_failure(self, result, marker=CASE):
        self.assertNotEqual(0, result.returncode)
        self.assertNotIn(marker, result.stdout + result.stderr)

    def existing_baseline(self, name, text):
        self.write(name, text)
        self.base = self.commit('existing baseline')
        self.git('push', 'origin', self.base + ':refs/heads/main')

    def staged(self):
        self.git('add', '-A')
        checker = Checker(self.repo)
        checker.scan_staged()
        checker.finish()

    def test_cleanup_existing_user_path_passes_staged_and_range(self):
        old = os.path.join(os.sep, 'Users', 'fixture-user', 'project')
        self.existing_baseline('install.md', old + '\n')
        self.write('install.md', '$HOME/project\n')
        self.staged()
        self.commit('make installation portable')
        self.outgoing()

    def test_deleted_user_path_file_passes(self):
        self.existing_baseline('old.md', os.path.join(os.sep, 'home', 'fixture-user', 'project'))
        (self.repo / 'old.md').unlink()
        self.staged()
        self.commit('remove obsolete instruction')
        self.outgoing()

    def test_new_user_path_still_blocks(self):
        self.write('install.md', os.path.join(os.sep, 'Users', 'fixture-user', 'project'))
        with self.assertRaisesRegex(PrivacyError, 'local-user-path'):
            self.staged()
        self.commit('add instruction')
        with self.assertRaisesRegex(PrivacyError, 'local-user-path'):
            self.outgoing()

    def test_user_path_added_then_removed_still_blocks_history(self):
        self.write('install.md', os.path.join(os.sep, 'Users', 'fixture-user', 'project'))
        self.commit('add instruction')
        self.write('install.md', '$HOME/project')
        self.commit('portable instruction')
        with self.assertRaisesRegex(PrivacyError, 'local-user-path'):
            self.outgoing()

    def test_user_path_context_and_message_still_block(self):
        old = os.path.join(os.sep, 'Users', 'fixture-user', 'project')
        self.existing_baseline('install.md', old + '\noriginal\n')
        self.write('install.md', old + '\nupdated\n')
        with self.assertRaisesRegex(PrivacyError, 'local-user-path'):
            self.staged()
        checker = Checker(self.repo)
        checker.scan_text(old, 'commit-message')
        with self.assertRaisesRegex(PrivacyError, 'local-user-path'):
            checker.finish()

    def test_deleted_other_sensitive_rules_still_block(self):
        private_key = '-----BEGIN ' + 'PRIVATE KEY-----'
        for value, rule in ((PHONE, 'mobile'), (private_key, 'private-key')):
            with self.subTest(rule=rule):
                self.existing_baseline('old.md', value)
                (self.repo / 'old.md').unlink()
                with self.assertRaisesRegex(PrivacyError, rule):
                    self.staged()
                self.commit('remove old material')
                with self.assertRaisesRegex(PrivacyError, rule):
                    self.outgoing()

    def test_verified_base_case_redaction_only_passes_range(self):
        self.existing_baseline('source.json', CASE + '\nkeep\n')
        self.write('source.json', 'redacted-source\nkeep\n')
        with self.assertRaisesRegex(PrivacyError, 'case-number'):
            self.staged()
        self.commit('redact baseline identifier')
        with self.assertRaisesRegex(PrivacyError, 'case-number'):
            self.outgoing()
        self.outgoing(baseline_remote='origin')

    def test_case_number_added_then_removed_still_blocks(self):
        self.write('source.json', CASE)
        self.commit('add identifier')
        self.write('source.json', 'redacted')
        self.commit('remove identifier')
        with self.assertRaisesRegex(PrivacyError, 'case-number'):
            self.outgoing(baseline_remote='origin')
        false_base = self.git('rev-parse', 'HEAD^').stdout.strip()
        checker = Checker(self.repo)
        with self.assertRaises(PrivacyError):
            checker.scan_range(false_base, self.git('rev-parse', 'HEAD').stdout.strip(), baseline_remote='origin')
        self.git('branch', '-f', 'main', false_base)
        for invalid in ('.', '..', 'unconfigured'):
            with self.subTest(remote=invalid), self.assertRaisesRegex(PrivacyError, 'PRIVACY_BASE_REMOTE_INVALID'):
                Checker(self.repo).scan_range(false_base, self.git('rev-parse', 'HEAD').stdout.strip(), baseline_remote=invalid)

    def test_baseline_case_number_moved_or_retained_still_blocks(self):
        self.existing_baseline('source.json', CASE + '\nkeep')
        self.write('source.json', 'redacted')
        self.write('other.json', CASE)
        self.commit('move identifier')
        with self.assertRaisesRegex(PrivacyError, 'case-number'):
            self.outgoing(baseline_remote='origin')

    def test_baseline_case_redaction_message_still_blocks(self):
        self.existing_baseline('source.json', CASE)
        self.write('source.json', 'redacted')
        self.commit('remove ' + CASE)
        with self.assertRaisesRegex(PrivacyError, 'case-number'):
            self.outgoing(baseline_remote='origin')

    def test_later_case_redaction_remains_strict(self):
        self.existing_baseline('source.json', CASE)
        self.write('base.txt', 'unrelated')
        self.commit('unrelated change')
        self.write('source.json', 'redacted')
        self.commit('redact after another change')
        with self.assertRaisesRegex(PrivacyError, 'case-number'):
            self.outgoing(baseline_remote='origin')

    def link_conversion(self, content='portable content\n'):
        (self.repo / 'suite').symlink_to('shared')
        self.base = self.commit('existing link')
        self.git('push', 'origin', self.base + ':refs/heads/main')
        (self.repo / 'suite').unlink()
        self.write('suite/sub/instruction.md', content)

    def test_link_to_directory_passes_staged_and_range(self):
        self.link_conversion()
        self.staged()
        self.commit('move skill into suite')
        self.outgoing()

    def test_link_to_directory_checks_descendant_content(self):
        self.link_conversion(CASE)
        with self.assertRaisesRegex(PrivacyError, 'case-number'):
            self.staged()
        self.commit('move skill into suite')
        with self.assertRaisesRegex(PrivacyError, 'case-number'):
            self.outgoing()

    def test_gitlink_still_fails_closed(self):
        self.git('update-index', '--add', '--cacheinfo', '160000,' + self.base + ',module')
        checker = Checker(self.repo)
        with self.assertRaisesRegex(PrivacyError, 'UNREADABLE_CONTENT'):
            checker.scan_staged()

    def test_safe_push_cleanup_and_link_conversion_reaches_remote(self):
        (self.repo / 'suite').symlink_to('shared')
        old = os.path.join(os.sep, 'Users', 'fixture-user', 'project')
        self.existing_baseline('install.md', old)
        (self.repo / 'suite').unlink()
        self.write('suite/sub/instruction.md', 'portable content')
        self.write('install.md', '$HOME/project')
        head = self.commit('portable suite installation')
        result = self.cmd('bash', str(SCRIPTS / 'safe-push.sh'), '--base', 'main',
                          '--expected-name', 'Privacy Test', '--expected-email', 'privacy@example.invalid', check=False)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(head, self.git('ls-remote', 'origin', 'refs/heads/feat/privacy').stdout.split()[0])

    def test_patch_headers_and_incomplete_hunks_still_block_paths(self):
        old = os.path.join(os.sep, 'Users', 'fixture-user', 'project')
        for data in ('--- a/' + old + '\n+++ b/file\n',
                     '@@ -1,2 +1,1 @@\n-' + old + '\n+portable\n'):
            with self.subTest(data=data):
                checker = Checker(self.repo)
                checker.scan_patch(data.encode(), 'staged-patch')
                with self.assertRaisesRegex(PrivacyError, 'local-user-path'):
                    checker.finish()

    def test_message_only_leak_is_blocked(self):
        self.git('commit', '--allow-empty', '-m', 'docs: normal\n\n' + CASE)
        with self.assertRaisesRegex(PrivacyError, 'case-number') as error:
            self.outgoing()
        self.assertNotIn(CASE, str(error.exception))

    def test_intermediate_content_deleted_later_still_blocks(self):
        self.write('note.txt', CASE)
        self.commit('add sample')
        (self.repo / 'note.txt').unlink()
        self.commit('remove sample')
        self.assertEqual('', self.git('diff', self.base, 'HEAD').stdout)
        with self.assertRaisesRegex(PrivacyError, 'case-number'):
            self.outgoing()

    def test_mobile_and_local_denylist_diagnostics_are_redacted(self):
        (self.repo / '.git/privacy-denylist').write_text('private synthetic client\n')
        checker = Checker(self.repo)
        checker.scan_text(PHONE + ' private synthetic client', 'message')
        with self.assertRaises(PrivacyError) as error:
            checker.finish()
        self.assertNotIn(PHONE, str(error.exception))
        self.assertNotIn('private synthetic client', str(error.exception))

    def test_known_pr_and_issue_numbers_pass(self):
        self.write('note.md', '# ordinary PR #227\nRefs #13\n(2026)苏XXXX民初XXXX号\n')
        self.commit('fix(git-workflow): normal (#227)\n\nRefs #13')
        self.outgoing()

    def test_all_groups_preflight_before_first_commit_with_yes(self):
        self.write('a.json', '{"ordinary": true}')
        self.write('z.md', '# ' + CASE)
        self.git('add', '-A')
        snapshot = self.git('write-tree').stdout
        result = self.batch('--yes')
        self.assert_private_failure(result)
        self.assertEqual(self.base, self.git('rev-parse', 'HEAD').stdout.strip())
        self.assertEqual(snapshot, self.git('write-tree').stdout)

    def test_local_ref_in_final_message_is_blocked_with_yes(self):
        self.write('normal.txt', 'normal')
        self.git('add', '-A')
        result = self.batch('--yes', '--local-ref', CASE)
        self.assert_private_failure(result)
        self.assertEqual(self.base, self.git('rev-parse', 'HEAD').stdout.strip())

    def test_dry_run_does_not_echo_generated_sensitive_message(self):
        self.write('note.md', '# ' + CASE)
        self.git('add', '-A')
        self.assert_private_failure(self.batch('--dry-run'))

    def test_partially_staged_snapshot_and_index_are_preserved(self):
        self.write('normal.txt', 'approved staged bytes\n')
        self.git('add', 'normal.txt')
        snapshot = self.git('write-tree').stdout
        self.write('normal.txt', 'unstaged ' + CASE)
        result = self.batch('--yes', '--issue', '227')
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual('approved staged bytes\n', self.git('show', 'HEAD:normal.txt').stdout)
        self.assertEqual(snapshot, self.git('write-tree').stdout)
        self.assertEqual('unstaged ' + CASE, (self.repo / 'normal.txt').read_text())
        self.assertIn('(#227)', self.git('show', '-s', '--format=%B').stdout)

    def test_multiple_groups_and_deletion_keep_exact_tree(self):
        self.write('a.json', '{"ok": true}\n')
        self.write('b.md', '# Clean\n')
        (self.repo / 'base.txt').unlink()
        self.git('add', '-A')
        snapshot = self.git('write-tree').stdout.strip()
        result = self.batch('--yes')
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(snapshot, self.git('rev-parse', 'HEAD^{tree}').stdout.strip())
        self.assertEqual('', self.git('diff', '--cached').stdout)
        self.assertGreater(int(self.git('rev-list', '--count', self.base + '..HEAD').stdout), 1)

    def test_shallow_missing_empty_and_nonancestor_ranges_fail(self):
        checker = Checker(self.repo)
        with self.assertRaises(PrivacyError):
            checker.scan_range(self.base, '0' * 40)
        with self.assertRaisesRegex(PrivacyError, 'EMPTY_RANGE'):
            checker.scan_range(self.base, self.base)
        self.write('clean.txt', 'clean')
        head = self.commit('clean')
        with self.assertRaises(PrivacyError):
            checker.scan_range(head, self.base)
        (self.repo / '.git/shallow').write_text(head + '\n')
        with self.assertRaisesRegex(PrivacyError, 'HISTORY_INCOMPLETE'):
            checker.scan_range(self.base, head)

    def test_missing_blob_fails_closed(self):
        self.write('clean.txt', 'unique clean body')
        self.commit('clean')
        oid = self.git('rev-parse', 'HEAD:clean.txt').stdout.strip()
        (self.repo / '.git/objects' / oid[:2] / oid[2:]).unlink()
        with self.assertRaisesRegex(PrivacyError, 'GIT_READ_FAILED'):
            self.outgoing()

    def test_binary_staged_content_fails_closed(self):
        (self.repo / 'data.bin').write_bytes(b'\0' + CASE.encode())
        self.git('add', '-A')
        checker = Checker(self.repo)
        checker.scan_staged()
        with self.assertRaisesRegex(PrivacyError, 'binary-content'):
            checker.finish()

    def test_printable_pdf_still_requires_format_review(self):
        checker = Checker(self.repo)
        checker.scan_bytes(b'%PDF-1.4\nprintable container', 'blob:sample.pdf')
        with self.assertRaisesRegex(PrivacyError, 'binary-content'):
            checker.finish()

    def test_versioned_commit_msg_hook_blocks_final_text(self):
        target = self.repo / 'skills/git-workflow/scripts'
        target.mkdir(parents=True)
        shutil.copyfile(SCRIPTS / 'privacy_check.py', target / 'privacy_check.py')
        message = self.root / 'COMMIT_EDITMSG'
        message.write_text('docs: clean\n\n' + CASE)
        hook = SCRIPTS.parents[2] / '.githooks/commit-msg'
        result = self.cmd('bash', str(hook), str(message), check=False)
        self.assert_private_failure(result)
        self.assertIn('case-number', result.stderr)

    def approve(self, kind='synthetic', source='sample', text=CASE, rule='case-number'):
        entry = dict(rule=rule, source_sha256=digest(source), content_sha256=digest(text),
                     kind=kind, reason='Reviewed artificial test fixture', reviewed_by='test reviewer',
                     evidence='https://example.invalid/synthetic-public-judgment-fixture' if kind == 'public-judgment' else 'generated test fixture')
        (self.repo / '.git/privacy-reviewed.json').write_text(json.dumps([entry]))

    def test_synthetic_exact_review_and_changed_text_block(self):
        self.approve()
        checker = Checker(self.repo)
        checker.scan_text(CASE, 'sample')
        checker.finish()
        checker.scan_text(CASE + ' changed', 'sample')
        with self.assertRaisesRegex(PrivacyError, 'REVIEW_REQUIRED'):
            checker.finish()

    def test_public_judgment_exact_review_no_directory_or_other_rule_bypass(self):
        self.approve('public-judgment')
        checker = Checker(self.repo)
        checker.scan_text(CASE, 'sample')
        checker.finish()
        checker.scan_text(CASE, 'another-file')
        checker.scan_text(PHONE, 'sample')
        with self.assertRaisesRegex(PrivacyError, 'mobile'):
            checker.finish()

    def test_invalid_public_waiver_and_unreadable_policy_fail(self):
        self.approve('public-judgment', rule='mobile')
        with self.assertRaisesRegex(PrivacyError, 'POLICY_INVALID'):
            Checker(self.repo)
        (self.repo / '.git/privacy-reviewed.json').write_text('{bad json')
        with self.assertRaisesRegex(PrivacyError, 'POLICY_INVALID'):
            Checker(self.repo)

    def test_safe_push_blocks_early_leak_without_remote_write(self):
        self.write('note.txt', CASE)
        self.commit('sample')
        self.write('note.txt', 'clean')
        self.commit('clean')
        result = self.cmd('bash', str(SCRIPTS / 'safe-push.sh'), '--base', 'main',
                          '--expected-name', 'Privacy Test', '--expected-email', 'privacy@example.invalid', check=False)
        self.assert_private_failure(result)
        self.assertEqual('', self.git('ls-remote', 'origin', 'refs/heads/feat/privacy').stdout)

    def test_binary_review_is_exact_and_requires_review_artifact(self):
        content = b'\0' + b'synthetic-image-fixture'
        entry = dict(rule='binary-content', source_sha256=digest('blob:sample.bin'),
                     content_sha256=hashlib.sha256(content).hexdigest(), kind='reviewed-binary',
                     reason='Rendered and reviewed synthetic fixture', reviewed_by='test reviewer',
                     evidence='sha256:' + digest('independent rendered inspection artifact'))
        (self.repo / '.git/privacy-reviewed.json').write_text(json.dumps([entry]))
        checker = Checker(self.repo)
        checker.scan_bytes(content, 'blob:sample.bin')
        checker.finish()
        checker.scan_bytes(content + b'changed', 'blob:sample.bin')
        with self.assertRaisesRegex(PrivacyError, 'binary-content'):
            checker.finish()
        entry['evidence'] = 'did not inspect'
        (self.repo / '.git/privacy-reviewed.json').write_text(json.dumps([entry]))
        with self.assertRaisesRegex(PrivacyError, 'POLICY_INVALID'):
            Checker(self.repo)

    # owner-confirmed exception: one record exempts one hit of one rule in one source.

    def policy(self, *entries):
        (self.repo / '.git/privacy-reviewed.json').write_text(json.dumps(list(entries), ensure_ascii=False))

    def confirm(self, source='sample', text=ONE, rule='identity-number', hit=1, **changes):
        entry = dict(rule=rule, source_sha256=digest(source), content_sha256=digest(text), hit=hit,
                     kind='owner-confirmed', reason='Registers the synthetic owner answer, not a judgement',
                     reviewed_by='test registrar', evidence=dict(matter='synthetic matter', event='synthetic-event-7',
                                                                 quote='synthetic answer words'))
        entry.update(changes)
        return entry

    def checker_cli(self, *args):
        return self.cmd(sys.executable, str(SCRIPTS / 'privacy_check.py'), '--repo', str(self.repo), *args, check=False)

    def test_owner_confirmed_registered_hit_passes_and_unregistered_hit_blocks(self):
        checker = Checker(self.repo)
        checker.scan_text(ONE, 'sample')
        with self.assertRaisesRegex(PrivacyError, 'rule=identity-number'):
            checker.finish()
        self.policy(self.confirm())
        checker = Checker(self.repo)
        checker.scan_text(ONE, 'sample')
        checker.finish()

    def test_owner_confirmed_unbound_record_still_blocks(self):
        for case, changes, text, source in (('content changed', {}, ONE + 'changed\n', 'sample'),
                                            ('source changed', {}, ONE, 'another-file'),
                                            ('rule mismatch', dict(rule='mobile'), ONE, 'sample')):
            with self.subTest(case=case):
                self.policy(self.confirm(**changes))
                checker = Checker(self.repo)
                checker.scan_text(text, source)
                with self.assertRaisesRegex(PrivacyError, 'REVIEW_REQUIRED') as error:
                    checker.finish()
                self.assertIn('rule=identity-number', str(error.exception))

    def test_owner_confirmed_exempts_exactly_one_hit(self):
        same_line = 'both ' + ID_NUMBER + ' and ' + ID_NUMBER + '\n'
        for case, text, remaining in (('two lines', TWO, [2]), ('one line', same_line, [1])):
            with self.subTest(case=case):
                self.policy(self.confirm(text=text))
                checker = Checker(self.repo)
                checker.scan_text(text, 'sample')
                with self.assertRaises(PrivacyError):
                    checker.finish()
                self.assertEqual([('identity-number', line) for line in remaining],
                                 [(finding[0], finding[3]) for finding in checker.findings])
        self.policy(self.confirm(text=TWO), self.confirm(text=TWO, hit=2))
        checker = Checker(self.repo)
        checker.scan_text(TWO, 'sample')
        checker.finish()

    def test_owner_confirmed_cannot_exempt_other_rules_or_the_denylist(self):
        (self.repo / '.git/privacy-denylist').write_text('private synthetic client\n')
        text = ONE.rstrip('\n') + ' ' + PHONE + ' private synthetic client\n'
        self.policy(self.confirm(text=text))
        checker = Checker(self.repo)
        checker.scan_text(text, 'sample')
        with self.assertRaises(PrivacyError) as error:
            checker.finish()
        self.assertEqual({'mobile', 'local-denylist'}, {finding[0] for finding in checker.findings})
        self.assertNotIn('private synthetic client', str(error.exception))
        for rule in ('local-denylist', 'binary-content', 'unknown-rule'):
            with self.subTest(rule=rule), self.assertRaisesRegex(PrivacyError, 'POLICY_INVALID'):
                self.policy(self.confirm(text=text, rule=rule))
                Checker(self.repo)

    def test_owner_confirmed_requires_matter_event_and_verbatim_quote(self):
        full = dict(matter='synthetic matter', event='synthetic-event-7', quote='synthetic answer words')

        def without(key):
            return {name: value for name, value in full.items() if name != key}
        for case, evidence in (('no matter', without('matter')), ('no event', without('event')),
                               ('no quote', without('quote')), ('blank quote', dict(full, quote=' \t\n')),
                               ('blank matter', dict(full, matter=' ')), ('blank event', dict(full, event='')),
                               ('zero-width quote', dict(full, quote='\u200b\u200d\ufeff')),
                               ('zero-width matter', dict(full, matter='\u200b')),
                               ('zero-width event', dict(full, event='\u200b\u2060')),
                               ('extra field', dict(full, note='x')), ('not an object', 'synthetic answer words'),
                               ('quote not text', dict(full, quote=7))):
            with self.subTest(case=case):
                self.policy(self.confirm(evidence=evidence))
                with self.assertRaisesRegex(PrivacyError, 'POLICY_INVALID'):
                    Checker(self.repo)
                # Fail closed end to end: the gate neither passes nor treats the record as absent.
                sample = self.root / 'sample.txt'
                sample.write_text(ONE)
                result = self.checker_cli('text', '--file', str(sample), '--source', 'sample')
                self.assertEqual(1, result.returncode)
                self.assertIn('PRIVACY_POLICY_INVALID', result.stderr)
                self.assertNotIn('PRIVACY_OK', result.stdout)
                self.assertNotIn('REVIEW_REQUIRED', result.stderr)
                self.assertNotIn('synthetic answer words', result.stderr)
                audit = self.checker_cli('audit', 'text', '--file', str(sample), '--source', 'sample')
                self.assertEqual(1, audit.returncode)
                self.assertIn('PRIVACY_POLICY_INVALID', audit.stderr)

    def test_owner_confirmed_malformed_record_is_invalid(self):
        missing_hit = self.confirm()
        del missing_hit['hit']
        wrong_digest = self.confirm()
        wrong_digest['source_sha256'] = '0' * 63
        for case, entry in (('hit zero', self.confirm(hit=0)), ('hit negative', self.confirm(hit=-2)),
                            ('hit text', self.confirm(hit='1')), ('hit bool', self.confirm(hit=True)),
                            ('hit float', self.confirm(hit=1.0)), ('hit missing', missing_hit),
                            ('extra field', dict(self.confirm(), extra='x')),
                            ('digest shape', wrong_digest), ('blank reason', self.confirm(reason=' ')),
                            ('blank reviewer', self.confirm(reviewed_by=''))):
            with self.subTest(case=case), self.assertRaisesRegex(PrivacyError, 'POLICY_INVALID'):
                self.policy(entry)
                Checker(self.repo)
        self.policy(self.confirm(hit=0))
        with self.assertRaisesRegex(PrivacyError, '第 1 条 owner-confirmed：hit'):
            Checker(self.repo)

    def test_owner_confirmed_duplicate_records_are_invalid(self):
        synthetic = dict(rule='identity-number', source_sha256=digest('sample'), content_sha256=digest(TWO),
                         kind='synthetic', reason='Reviewed artificial test fixture', reviewed_by='test reviewer',
                         evidence='generated test fixture')
        self.policy(self.confirm(text=TWO), self.confirm(text=TWO, hit=2))
        Checker(self.repo)
        for case, entries in (('same hit twice', [self.confirm(text=TWO), self.confirm(text=TWO)]),
                              ('under a whole-content record', [synthetic, self.confirm(text=TWO)])):
            with self.subTest(case=case), self.assertRaisesRegex(PrivacyError, 'POLICY_INVALID'):
                self.policy(*entries)
                Checker(self.repo)

    def test_owner_confirmed_audit_reports_use_and_stale_records(self):
        registry = self.repo / '.git/privacy-reviewed.json'
        self.policy(self.confirm(text=TWO), self.confirm(source='blob:gone.md', hit=3))
        before = registry.read_bytes()
        sample = self.root / 'sample.txt'
        sample.write_text(TWO)
        audit = self.checker_cli('audit', 'text', '--file', str(sample), '--source', 'sample')
        self.assertEqual(0, audit.returncode, audit.stderr)
        lines = audit.stdout.splitlines()
        self.assertRegex(lines[0], r'^PRIVACY_EXCEPTION_AUDIT: 登记 2 条，本次用到 1 条，未用到 1 条；仍待核对 1 处$')
        self.assertRegex(lines[1], r'^#1 kind=owner-confirmed rule=identity-number .* hit=1 .* used=1 lines=1 '
                                  r'matter=synthetic matter event=synthetic-event-7（原话见登记文件）$')
        self.assertRegex(lines[2], r'^#2 kind=owner-confirmed .* hit=3 .* used=0 未用到 .* <- 过期登记')
        self.assertRegex(lines[-1], r'^rule=identity-number .* line=2$')
        self.assertNotIn('synthetic answer words', audit.stdout)
        self.assertEqual(before, registry.read_bytes())

    def test_owner_confirmed_audit_staged_scope_reports_the_remaining_hits(self):
        self.write('note.md', TWO)
        self.git('add', '-A')
        self.policy(self.confirm(source='blob:note.md', text=TWO))
        result = self.checker_cli('audit', 'staged')
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertRegex(result.stdout.splitlines()[0], r'登记 1 条，本次用到 1 条，未用到 0 条；仍待核对 3 处$')
        self.assertIn('used=1 lines=1', result.stdout)

    def test_owner_confirmed_range_needs_one_record_per_source(self):
        self.write('note.md', ONE)
        head = self.commit('add synthetic identifier-shaped string')

        def gate():
            result = self.checker_cli('range', '--base-oid', self.base, '--head-oid', head)
            return result, DIAGNOSTIC.findall(result.stderr)
        patch_source = digest('commit:' + head + ':patch')
        result, groups = gate()
        self.assertEqual(1, result.returncode)
        # The same text is scanned twice: as the file's blob and inside the commit's patch.
        self.assertEqual({digest('blob:note.md'), patch_source}, {group[1] for group in groups})
        blob = self.confirm(source='blob:note.md')
        self.policy(blob)
        result, groups = gate()
        self.assertEqual(1, result.returncode)
        self.assertEqual([patch_source], [group[1] for group in groups])
        self.policy(blob, self.confirm(source='commit:' + head + ':patch', hit=1,
                                       **{'content_sha256': groups[0][2]}))
        result, groups = gate()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual('PRIVACY_OK\n', result.stdout)
        audit = self.checker_cli('audit', 'range', '--base-oid', self.base, '--head-oid', head)
        self.assertEqual(0, audit.returncode, audit.stderr)
        self.assertRegex(audit.stdout.splitlines()[0], r'登记 2 条，本次用到 2 条，未用到 0 条；仍待核对 0 处$')
        self.assertIn('used=1 lines=1', audit.stdout)

    def test_owner_confirmed_revoked_record_blocks_again(self):
        registry = self.repo / '.git/privacy-reviewed.json'
        for case in ('entry removed', 'file deleted'):
            with self.subTest(case=case):
                self.policy(self.confirm())
                checker = Checker(self.repo)
                checker.scan_text(ONE, 'sample')
                checker.finish()
                if case == 'entry removed':
                    self.policy()
                else:
                    registry.unlink()
                checker = Checker(self.repo)
                checker.scan_text(ONE, 'sample')
                with self.assertRaisesRegex(PrivacyError, 'REVIEW_REQUIRED'):
                    checker.finish()

    def test_existing_kinds_keep_whole_content_exemption_and_appear_in_the_audit(self):
        text = CASE + ' ' + CASE
        # An existing kind still exempts every hit of its rule in the bound source content.
        synthetic = dict(rule='case-number', source_sha256=digest('sample'), content_sha256=digest(text),
                         kind='synthetic', reason='Reviewed artificial test fixture', reviewed_by='test reviewer',
                         evidence='generated test fixture')
        self.policy(synthetic, self.confirm())
        checker = Checker(self.repo)
        checker.scan_text(text, 'sample')
        checker.finish()
        self.assertEqual([], checker.findings)
        sample = self.root / 'sample.txt'
        sample.write_text(text)
        audit = self.checker_cli('audit', 'text', '--file', str(sample), '--source', 'sample')
        self.assertEqual(0, audit.returncode, audit.stderr)
        lines = audit.stdout.splitlines()
        self.assertRegex(lines[0], r'登记 2 条，本次用到 1 条，未用到 1 条；仍待核对 0 处$')
        self.assertRegex(lines[1], r'^#1 kind=synthetic rule=case-number .* used=1$')
        self.assertRegex(lines[2], r'^#2 kind=owner-confirmed .* used=0 未用到 .* <- 过期登记')

    def test_later_generated_message_failure_creates_no_earlier_commit(self):
        self.write('a.json', '{"clean": true}')
        self.write('z.md', '# Clean')
        self.git('add', '-A')
        runner = self.root / 'runner.py'
        runner.write_text('import sys\nfrom unittest.mock import patch\n'
                          + f'sys.path.insert(0, {str(BATCH.parent)!r})\n'
                          + 'import interactive_commit as batch\n'
                          + 'def messages(groups):\n'
                          + f' return {{key: "docs: clean\\n\\n" + ({CASE!r} if index else "clean") for index,key in enumerate(sorted(groups))}}\n'
                          + 'with patch.object(batch, "generate_commit_messages", messages):\n'
                          + ' sys.exit(batch.batch_commit(skip_confirm=True))\n')
        result = self.cmd(sys.executable, str(runner), check=False)
        self.assert_private_failure(result)
        self.assertIn('case-number', result.stderr)
        self.assertEqual(self.base, self.git('rev-parse', 'HEAD').stdout.strip())

    def test_hook_message_mutation_stops_batch_without_publishing(self):
        self.write('a.json', '{"clean": true}')
        self.write('z.md', '# Clean')
        self.git('add', '-A')
        snapshot = self.git('write-tree').stdout
        hook = self.repo / '.git/hooks/commit-msg'
        hook.write_text('#!/bin/sh\nprintf "\\nchanged by fixture hook\\n" >> "$1"\n')
        hook.chmod(0o755)
        result = self.batch('--yes')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('PRIVACY_COMMIT_CHANGED', result.stderr)
        self.assertEqual('1', self.git('rev-list', '--count', self.base + '..HEAD').stdout.strip())
        self.assertEqual(snapshot, self.git('write-tree').stdout)
        self.assertEqual('', self.git('ls-remote', 'origin', 'refs/heads/feat/privacy').stdout)

    def test_head_race_during_privacy_check_never_pushes(self):
        self.write('one.txt', 'clean one')
        first = self.commit('first')
        self.write('two.txt', 'clean two')
        second = self.commit('second')
        self.git('update-ref', 'refs/heads/feat/privacy', first)
        binary = self.root / 'bin'
        binary.mkdir()
        real_git = shutil.which('git')
        fake = binary / 'git'
        fake.write_text('#!' + sys.executable + '\nimport subprocess,sys\n'
                        + f'real={real_git!r}\n'
                        + 'if "--format=%B" in sys.argv:\n'
                        + f' subprocess.run([real,"-C",{str(self.repo)!r},"update-ref","refs/heads/feat/privacy",{second!r}], check=True)\n'
                        + 'sys.exit(subprocess.run([real,*sys.argv[1:]]).returncode)\n')
        fake.chmod(0o755)
        env = dict(ENV, PATH=str(binary) + os.pathsep + ENV['PATH'])
        result = self.cmd('bash', str(SCRIPTS / 'safe-push.sh'), '--base', 'main',
                          '--expected-name', 'Privacy Test', '--expected-email', 'privacy@example.invalid',
                          env=env, check=False)
        self.assertNotEqual(0, result.returncode)
        self.assertIn('SAFE_PUSH_HEAD_CHANGED', result.stderr)
        self.assertEqual('', self.git('ls-remote', 'origin', 'refs/heads/feat/privacy').stdout)

    def fake_gh(self, metadata, race_ref=None, race_oid=None):
        binary = self.root / 'bin'
        binary.mkdir()
        data = self.root / 'metadata.json'
        data.write_text(json.dumps(metadata))
        log = self.root / 'gh-log.jsonl'
        fake = binary / 'gh'
        fake.write_text('#!' + sys.executable + '\nimport json,sys\nfrom pathlib import Path\n'
                        + f'log=Path({str(log)!r})\n'
                        + 'with log.open("a") as f: f.write(json.dumps(sys.argv[1:])+"\\n")\n'
                        + 'if sys.argv[1:3] == ["pr", "view"]:\n'
                        + f' print(Path({str(data)!r}).read_text())\n'
                        + 'elif sys.argv[1:3] == ["pr", "create"]: print("https://github.com/example/example/pull/1")\n')
        fake.chmod(0o755)
        # Local transport stays isolated; advertise a GitHub URL to the target parser.
        git_stub = binary / 'git'
        git_stub.write_text('#!' + sys.executable + '\nimport json,subprocess,sys\nfrom pathlib import Path\n'
                            + f'with Path({str(self.root / "git-log.jsonl")!r}).open("a") as log: log.write(json.dumps(sys.argv[1:])+"\\n")\n'
                            + 'if sys.argv[-3:] == ["remote","get-url","origin"]:\n'
                            + ' print("git@github.com:example/example.git")\n'
                            + 'else:\n'
                            + f' counter={str(self.root / "base-reads")!r}\n'
                            + f' race_ref={race_ref!r}\n'
                            + f' race_oid={race_oid!r}\n'
                            + ' if race_ref and sys.argv[-1:] == [race_ref] and "ls-remote" in sys.argv:\n'
                            + '  path=Path(counter)\n'
                            + '  if path.exists():\n'
                            + f'   subprocess.run([{shutil.which("git")!r}, "--git-dir", {str(self.remote)!r}, "update-ref", race_ref, race_oid], check=True)\n'
                            + '  path.write_text("seen")\n'
                            + f' sys.exit(subprocess.run([{shutil.which("git")!r},*sys.argv[1:]]).returncode)\n')
        git_stub.chmod(0o755)
        return dict(ENV, PATH=str(binary) + os.pathsep + ENV['PATH']), log

    def safe_pr(self, mode, title='fix(git-workflow): clean (#227)', body='Clean summary\n', pr_body='Clean PR',
                diverged=False, prior_leak=False, race=None, graft=False):
        if prior_leak:
            self.write('sensitive.txt', CASE)
            self.commit('add synthetic sensitive material')
            (self.repo / 'sensitive.txt').unlink()
            self.commit('remove synthetic sensitive material')
        self.write('clean.txt', 'clean')
        head = self.commit('clean')
        self.git('push', 'origin', 'HEAD:refs/heads/feat/privacy', 'HEAD:refs/pull/227/head')
        if diverged:
            self.git('switch', '-c', 'fixture-main', self.base)
            self.write('base-advance.txt', 'independent base change')
            advanced = self.commit('advance base')
            self.git('push', 'origin', advanced + ':refs/heads/main')
        if graft:
            grafts = self.repo / '.git/info/grafts'
            grafts.write_text(head + '\n')
        title_file, body_file = self.root / 'title', self.root / 'body'
        title_file.write_text(title)
        body_file.write_text(body)
        race_ref = {'base': 'refs/heads/main', 'head': 'refs/pull/227/head'}.get(race)
        race_oid = head if race == 'base' else self.base if race == 'head' else None
        env, log = self.fake_gh(dict(headRefOid=head, baseRefName='main', title=title, body=body if mode == 'create' else pr_body, state='OPEN', isDraft=False), race_ref, race_oid)
        extra = ['--base', 'main', '--head', 'feat/privacy'] if mode == 'create' else ['--number', '227']
        result = self.cmd(sys.executable, str(SCRIPTS / 'safe-pr.py'), mode, '--expected-head', head,
                          '--title-file', str(title_file), '--body-file', str(body_file), *extra, env=env, check=False)
        calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        return result, calls, head

    def test_github_target_normalizes_https_and_ssh_without_credentials(self):
        spec = importlib.util.spec_from_file_location('safe_pr_fixture', SCRIPTS / 'safe-pr.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for remote in ('https://github.com/example/example.git',
                       'https://fixture-user:fixture-password@github.com/example/example.git',
                       'git@github.com:example/example.git',
                       'ssh://git@github.com/example/example.git'):
            with self.subTest(remote=remote):
                self.assertEqual('github.com/example/example', module.github_target(remote))
        with self.assertRaises(PrivacyError):
            module.github_target('/local/path')

    def test_pr_body_blocks_creation(self):
        result, calls, _ = self.safe_pr('create', body='Summary ' + CASE)
        self.assert_private_failure(result)
        self.assertFalse(any(call[:2] == ['pr', 'create'] for call in calls))

    def test_pr_title_blocks_creation(self):
        result, calls, _ = self.safe_pr('create', title=CASE)
        self.assert_private_failure(result)
        self.assertFalse(any(call[:2] == ['pr', 'create'] for call in calls))

    def test_squash_final_body_blocks_merge(self):
        result, calls, _ = self.safe_pr('squash', body=CASE)
        self.assert_private_failure(result)
        self.assertFalse(any(call[:2] == ['pr', 'merge'] for call in calls))

    def test_existing_pr_body_blocks_squash(self):
        result, calls, _ = self.safe_pr('squash', pr_body=CASE)
        self.assert_private_failure(result)
        self.assertFalse(any(call[:2] == ['pr', 'merge'] for call in calls))

    def test_clean_creation_sends_exact_text_and_draft(self):
        result, calls, _ = self.safe_pr('create')
        self.assertEqual(0, result.returncode, result.stderr)
        create = next(call for call in calls if call[:2] == ['pr', 'create'])
        self.assertIn('--draft', create)
        self.assertEqual('github.com/example/example', create[create.index('--repo') + 1])
        self.assertEqual('Clean summary\n', create[create.index('--body') + 1])

    def test_clean_squash_binds_head_and_exact_body(self):
        result, calls, head = self.safe_pr('squash')
        self.assertEqual(0, result.returncode, result.stderr)
        merge = next(call for call in calls if call[:2] == ['pr', 'merge'])
        self.assertEqual(head, merge[merge.index('--match-head-commit') + 1])
        self.assertEqual('Clean summary\n', merge[merge.index('--body') + 1])

    def test_squash_accepts_diverged_base_with_complete_pr_history(self):
        result, calls, head = self.safe_pr('squash', diverged=True)
        self.assertEqual(0, result.returncode, result.stderr)
        merge = next(call for call in calls if call[:2] == ['pr', 'merge'])
        self.assertEqual(head, merge[merge.index('--match-head-commit') + 1])

    def test_squash_diverged_base_blocks_earlier_removed_sensitive_content(self):
        result, calls, _ = self.safe_pr('squash', diverged=True, prior_leak=True)
        self.assert_private_failure(result)
        self.assertIn('case-number', result.stderr)
        self.assertFalse(any(call[:2] == ['pr', 'merge'] for call in calls))

    def test_squash_rejects_base_change_before_merge(self):
        result, calls, _ = self.safe_pr('squash', diverged=True, race='base')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('SAFE_PR_REMOTE_CHANGED', result.stderr)
        self.assertFalse(any(call[:2] == ['pr', 'merge'] for call in calls))

    def test_squash_merge_base_rejects_disconnected_and_criss_cross_history(self):
        spec = importlib.util.spec_from_file_location('safe_pr_fixture', SCRIPTS / 'safe-pr.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        tree = self.git('rev-parse', 'HEAD^{tree}').stdout.strip()
        def make_commit(message, *parents):
            args = ['commit-tree', tree]
            for parent in parents:
                args.extend(['-p', parent])
            return self.git(*args, '-m', message).stdout.strip()
        first = make_commit('first', self.base)
        second = make_commit('second', self.base)
        left = make_commit('left merge', first, second)
        right = make_commit('right merge', second, first)
        isolated = make_commit('isolated')
        checker = Checker(self.repo)
        disconnected = self.git('merge-base', '--all', first, isolated, check=False)
        self.assertEqual(1, disconnected.returncode)
        self.assertEqual('', disconnected.stdout)
        for base, head, error in ((left, right, 'SAFE_PR_MULTIPLE_MERGE_BASES'),
                                  (first, isolated, 'SAFE_PR_NO_MERGE_BASE')):
            with self.subTest(base=base, head=head):
                with self.assertRaisesRegex(PrivacyError, error):
                    module.pr_merge_base(checker, base, head)

    def test_create_accepts_diverged_base_with_exact_draft_text(self):
        result, calls, _ = self.safe_pr('create', diverged=True)
        self.assertEqual(0, result.returncode, result.stderr)
        create = next(call for call in calls if call[:2] == ['pr', 'create'])
        self.assertIn('--draft', create)
        self.assertEqual('main', create[create.index('--base') + 1])
        self.assertEqual('feat/privacy', create[create.index('--head') + 1])
        self.assertEqual('fix(git-workflow): clean (#227)', create[create.index('--title') + 1])
        self.assertEqual('Clean summary\n', create[create.index('--body') + 1])

    def test_squash_rejects_graft_without_merge(self):
        result, calls, _ = self.safe_pr('squash', graft=True)
        self.assertNotEqual(0, result.returncode)
        self.assertIn('PRIVACY_HISTORY_INCOMPLETE', result.stderr)
        self.assertFalse(any(call[:2] == ['pr', 'merge'] for call in calls))

    def test_squash_rejects_head_change_before_merge(self):
        result, calls, _ = self.safe_pr('squash', diverged=True, race='head')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('SAFE_PR_REMOTE_CHANGED', result.stderr)
        self.assertFalse(any(call[:2] == ['pr', 'merge'] for call in calls))

    def test_squash_checks_only_range_objects(self):
        result, _, _ = self.safe_pr('squash', diverged=True)
        self.assertEqual(0, result.returncode, result.stderr)
        calls = [json.loads(line) for line in (self.root / 'git-log.jsonl').read_text().splitlines()]
        object_checks = [call for call in calls if 'rev-list' in call and '--objects' in call and '--missing=error' in call]
        self.assertTrue(object_checks)
        for call in object_checks:
            self.assertTrue(any('..' in arg for arg in call))


if __name__ == '__main__':
    unittest.main()
