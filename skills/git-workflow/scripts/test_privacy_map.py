#!/usr/bin/env python3
"""privacy-map.py 的隔离集成回归：真实临时 Git 仓库 + 真实 privacy_check 诊断 → 映射与登记。

全部敏感样本均为运行时拼接构造的合成数据，源码中不出现可直接匹配的字面量。
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

CHECKER = SCRIPTS / 'privacy_check.py'
MAPPER = SCRIPTS / 'privacy-map.py'
SEG = '/Use' + 'rs/'  # 拼接构造，避免本文件自身命中 local-user-path
# 证件号形态的合成值与含它的文本都在运行时拼接，源码里不出现能直接命中规则的字面量。
NUMBER = '0' * 18
TWO = 'first ' + NUMBER + '\nsecond ' + NUMBER + '\n'
DRAFT = 'intro\n' + TWO
DIAGNOSTIC = re.compile(r'rule=(\S+) source_sha256=([0-9a-f]{64}) content_sha256=([0-9a-f]{64}) line=(\d+)')
ENV = dict(os.environ, GIT_AUTHOR_NAME='Privacy Map Test', GIT_AUTHOR_EMAIL='map@example.invalid',
           GIT_COMMITTER_NAME='Privacy Map Test', GIT_COMMITTER_EMAIL='map@example.invalid',
           GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')


def run(*args, **kwargs):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True,
                          env=ENV, **kwargs)


class PrivacyMapIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='privacy-map-tests-')
        self.repo = Path(self.tmp.name) / 'repo'
        self.repo.mkdir()
        subprocess.run(['git', '-C', self.repo, 'init', '-q'], check=True,
                       env=ENV, capture_output=True)

    def commit(self, message, *files):
        for path, content in files:
            target = self.repo / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
        subprocess.run(['git', '-C', self.repo, 'add', '-A'], check=True, env=ENV, capture_output=True)
        command = ['git', '-C', self.repo, 'commit', '-q', '-m', message]
        if not files:
            command.append('--allow-empty')
        subprocess.run(command, check=True, env=ENV, capture_output=True)
        return subprocess.run(['git', '-C', self.repo, 'rev-parse', 'HEAD'], check=True,
                              env=ENV, capture_output=True, text=True).stdout.strip()

    def diagnostics(self, base, head):
        result = run(CHECKER, '--repo', self.repo, 'range', '--base-oid', base, '--head-oid', head)
        return result

    def test_maps_blob_patch_and_message_sources_and_flags_real_usernames(self):
        demo = SEG + 'de' + 'mo'
        real = SEG + 'con' + 'fidential'
        base = self.commit('base', ('docs/fixture.md', 'first\nsecond\nthird\nfourth\nfifth\n'))
        # B：改动相邻行，使 patch 上下文带上既有占位符行；blob 同时含占位符。
        head_b = self.commit('edit tail', ('docs/fixture.md', f'first\nsecond {demo}/k.png\nthird\nfourth\nFIFTH\n'))
        # C：新增含真实用户名段的文件。
        head_c = self.commit('add real', ('docs/real.md', f'# note\n{real}/secret.png\n'))
        # D：提交说明本身含占位符路径 → message 来源。
        head_d = self.commit(f'docs: see {demo}/guide.md')

        result = self.diagnostics(base, head_d)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('PRIVACY_REVIEW_REQUIRED', result.stderr)

        mapped = subprocess.run([sys.executable, str(MAPPER), '--repo', self.repo, base, head_d],
                                input=result.stderr, capture_output=True, text=True, env=ENV)
        out = mapped.stdout
        self.assertEqual(mapped.returncode, 2, out + mapped.stderr)
        self.assertIn('blob:docs/fixture.md', out)
        self.assertIn(':patch', out)
        self.assertIn(':message', out)
        self.assertIn('de' + 'mo', out)
        self.assertIn('blob:docs/real.md', out)
        self.assertIn('含非占位符用户名段', out)
        self.assertIn('con' + 'fidential', out)
        # 只映射不登记：不得写任何例外文件。
        self.assertFalse((self.repo / '.git' / 'privacy-reviewed.json').exists())

    def test_record_writes_loader_valid_exceptions_and_clears_the_gate(self):
        demo = SEG + 'your' + '-path'
        base = self.commit('base', ('docs/sample.md', 'one\ntwo\n'))
        head = self.commit('mention', ('docs/sample.md', f'one\ntwo {demo}/img.png\n'))

        blocked = self.diagnostics(base, head)
        self.assertEqual(blocked.returncode, 1)

        recorded = subprocess.run(
            [sys.executable, str(MAPPER), '--repo', self.repo, base, head,
             '--record', '--reviewer', 'Privacy Map Test', '--reason-prefix', '回归测试：'],
            input=blocked.stderr, capture_output=True, text=True, env=ENV)
        self.assertEqual(recorded.returncode, 0,
                         f'checker stderr:\n{blocked.stderr}\n{recorded.stdout}{recorded.stderr}')
        self.assertIn('已通过 checker 加载校验', recorded.stdout)

        cleared = self.diagnostics(base, head)
        self.assertEqual(cleared.returncode, 0, cleared.stderr + cleared.stdout)
        self.assertIn('PRIVACY_OK', cleared.stdout)

    def test_record_requires_reviewer_and_rejects_empty_input(self):
        demo = SEG + 'de' + 'mo'
        base = self.commit('base', ('docs/x.md', 'x\n'))
        head = self.commit('hit', ('docs/x.md', f'x {demo}/a.png\n'))
        blocked = self.diagnostics(base, head)
        missing = subprocess.run([sys.executable, str(MAPPER), '--repo', self.repo, base, head,
                                  '--record'], input=blocked.stderr, capture_output=True, text=True, env=ENV)
        self.assertEqual(missing.returncode, 2)
        empty = subprocess.run([sys.executable, str(MAPPER), '--repo', self.repo, base, head],
                               input='', capture_output=True, text=True, env=ENV)
        self.assertEqual(empty.returncode, 2)

    # --confirm：一次只登记一处本人确认例外（owner-confirmed）。

    def draft_with_two_hits(self):
        """A range whose only change adds two identifier-shaped strings; also the confirm arguments."""
        self.addCleanup(self.tmp.cleanup)
        base = self.commit('base', ('docs/draft.md', 'intro\n'))
        head = self.commit('add two synthetic identifier-shaped strings', ('docs/draft.md', DRAFT))
        self.quote = Path(self.tmp.name) / 'answer.txt'
        self.quote.write_text('合成样例：同意按现状提交。')
        self.blob_source = hashlib.sha256(b'blob:docs/draft.md').hexdigest()
        self.blob_content = hashlib.sha256(DRAFT.encode('utf-8')).hexdigest()
        return base, head

    # 输出顺序是固定约定：不随提交时间（它进到提交 OID 和来源摘要里）或 PYTHONHASHSEED 变化。

    def dated_draft(self, name, stamp):
        """draft_with_two_hits 的那个两提交仓库，两个提交的日期都固定为 stamp。"""
        repo = Path(self.tmp.name) / name
        repo.mkdir()
        subprocess.run(['git', '-C', str(repo), 'init', '-q'], check=True, env=ENV, capture_output=True)
        dated = dict(ENV, GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp)
        (repo / 'docs').mkdir()
        for text in ('intro\n', DRAFT):
            (repo / 'docs/draft.md').write_text(text)
            subprocess.run(['git', '-C', str(repo), 'add', '-A'], check=True, env=ENV, capture_output=True)
            subprocess.run(['git', '-C', str(repo), 'commit', '-q', '-m', 'draft'], check=True, env=dated, capture_output=True)
        rev = subprocess.run(['git', '-C', str(repo), 'rev-parse', 'HEAD', 'HEAD~1'], check=True, env=ENV,
                             capture_output=True, text=True).stdout.split()
        return repo, rev[1], rev[0]

    def scan_under_seed(self, repo, base, head, seed, diagnostics=None):
        """门禁诊断、audit 和映射输出，各在一个设了 PYTHONHASHSEED 的子进程里跑。"""
        env = dict(ENV, PYTHONHASHSEED=str(seed))

        def under_seed(*command, **options):
            return subprocess.run([sys.executable, *map(str, command)], capture_output=True, text=True, env=env, **options)
        checker = under_seed(CHECKER, '--repo', repo, 'range', '--base-oid', base, '--head-oid', head)
        audit = under_seed(CHECKER, '--repo', repo, 'audit', 'range', '--base-oid', base, '--head-oid', head)
        mapper = under_seed(MAPPER, '--repo', repo, base, head,
                            input=checker.stderr if diagnostics is None else diagnostics)
        return checker, audit, mapper

    def dated_repos_with_both_digest_orders(self):
        """同样内容的两个仓库，提交来源的摘要一个排在文件来源之前，一个排在之后。"""
        blob_source = hashlib.sha256(b'blob:docs/draft.md').hexdigest()
        both = {}
        for year in range(2001, 2033):
            stamp = f'{year}-01-01T00:00:00Z'
            repo, base, head = self.dated_draft(f'dated-{year}', stamp)
            patch_first = hashlib.sha256(f'commit:{head}:patch'.encode()).hexdigest() < blob_source
            both.setdefault(patch_first, (stamp, repo, base, head))
            if len(both) == 2:
                break
        self.assertEqual({True, False}, set(both), '固定的提交日期必须让摘要顺序两种各出现一次')
        return both

    def test_output_order_is_fixed_across_hash_seeds_and_commit_digests(self):
        self.addCleanup(self.tmp.cleanup)
        for patch_first, (stamp, repo, base, head) in self.dated_repos_with_both_digest_orders().items():
            runs = [self.scan_under_seed(repo, base, head, seed) for seed in (0, 1, 2)]
            with self.subTest(commit_date=stamp, patch_digest_first=patch_first):
                self.assertEqual([(1, 0, 2)] * 3, [(c.returncode, a.returncode, m.returncode) for c, a, m in runs])
                # 同一范围换三个哈希种子，三份输出各自逐字相同。
                self.assertEqual(1, len({checker.stderr for checker, _, _ in runs}))
                self.assertEqual(1, len({audit.stdout for _, audit, _ in runs}))
                self.assertEqual(1, len({mapper.stdout for _, _, mapper in runs}))
                output = runs[0][2].stdout.splitlines()
                self.assertEqual(['   命中序号（登记本人确认例外时 --hit 取此序号）：hit=1(L7) hit=2(L8)',
                                  '   命中序号（登记本人确认例外时 --hit 取此序号）：hit=1(L2) hit=2(L3)'],
                                 [line for line in output if line.startswith('   命中序号')])
                self.assertEqual([f'commit:{head}:patch', 'blob:docs/draft.md'],
                                 [line.split()[0][3:] for line in output if line.startswith('   来源=')])
                # 门禁诊断和 audit 的「仍待核对」是同一扫描顺序：先这笔提交的 patch（第 7、8 行），再文件（第 2、3 行）。
                self.assertEqual(['7', '8', '2', '3'], [number for *_, number in DIAGNOSTIC.findall(runs[0][0].stderr)])
                self.assertEqual(['7', '8', '2', '3'], [number for *_, number in DIAGNOSTIC.findall(runs[0][1].stdout)])

    def test_mapper_group_order_follows_rule_order_then_unmapped_sources(self):
        self.addCleanup(self.tmp.cleanup)
        stamp, repo, base, head = self.dated_repos_with_both_digest_orders()[True]
        blob_source = hashlib.sha256(b'blob:docs/draft.md').hexdigest()
        blob_content = hashlib.sha256(DRAFT.encode('utf-8')).hexdigest()
        unmapped = 'f' * 64
        # 真实诊断之外再给两组：同一文件来源上的一条 mobile 命中，和一个不在范围内的来源。
        diagnostics = self.scan_under_seed(repo, base, head, 0)[0].stderr + (
            f'rule=mobile source_sha256={blob_source} content_sha256={blob_content} line=2\n'
            f'rule=identity-number source_sha256={unmapped} content_sha256={"e" * 64} line=1\n')
        mapper = self.scan_under_seed(repo, base, head, 0, diagnostics)[2]
        groups = [(line.split()[1][5:], line.split()[2][4:16]) for line in mapper.stdout.splitlines() if line.startswith('== rule=')]
        self.assertEqual([('identity-number', hashlib.sha256(f'commit:{head}:patch'.encode()).hexdigest()[:12]),
                          ('mobile', blob_source[:12]), ('identity-number', blob_source[:12]),
                          ('identity-number', unmapped[:12])], groups)
        self.assertIn('L2:', mapper.stdout.split('== rule=mobile')[1].split('== rule=')[0])
        self.assertIn('没有出现在范围内任何提交', mapper.stdout.split('== rule=')[4])
        self.assertEqual(2, mapper.returncode)

    def confirm(self, base, head, *extra):
        return run(MAPPER, '--repo', self.repo, base, head, '--confirm', '--rule', 'identity-number',
                   '--source-sha256', self.blob_source, '--content-sha256', self.blob_content,
                   '--reviewer', 'Privacy Map Test', '--matter', '合成事项', '--event', 'synthetic-event-1',
                   '--quote-file', self.quote, *extra)

    def test_confirm_registers_exactly_one_hit_and_leaves_the_rest_blocked(self):
        base, head = self.draft_with_two_hits()
        registry = self.repo / '.git' / 'privacy-reviewed.json'
        blocked = self.diagnostics(base, head)
        self.assertEqual(4, len(DIAGNOSTIC.findall(blocked.stderr)))  # blob 两处 + patch 两处
        mapped = run(MAPPER, '--repo', self.repo, base, head, input=blocked.stderr)
        ordinal_lines = [line for line in mapped.stdout.splitlines() if line.startswith('   命中序号')]
        self.assertEqual(['   命中序号（登记本人确认例外时 --hit 取此序号）：hit=1(L7) hit=2(L8)',
                          '   命中序号（登记本人确认例外时 --hit 取此序号）：hit=1(L2) hit=2(L3)'], ordinal_lines)

        preview = self.confirm(base, head, '--hit', '1', '--dry-run')
        self.assertEqual(0, preview.returncode, preview.stdout + preview.stderr)
        self.assertIn('只读预演', preview.stdout)
        self.assertIn('"hit": 1', preview.stdout)
        self.assertFalse(registry.exists())

        written = self.confirm(base, head, '--hit', '1')
        self.assertEqual(0, written.returncode, written.stdout + written.stderr)
        self.assertIn('已通过 checker 加载校验', written.stdout)
        saved = json.loads(registry.read_text(encoding='utf-8'))
        self.assertEqual(['owner-confirmed'], [item['kind'] for item in saved])
        self.assertEqual(1, saved[0]['hit'])
        self.assertEqual({'matter': '合成事项', 'event': 'synthetic-event-1', 'quote': '合成样例：同意按现状提交。'},
                         saved[0]['evidence'])

        # Only that one hit is released: the file's second hit and both patch hits remain.
        again = self.diagnostics(base, head)
        self.assertEqual(1, again.returncode)
        remaining = DIAGNOSTIC.findall(again.stderr)
        self.assertEqual(3, len(remaining))
        self.assertEqual(['3'], [line for rule, source, content, line in remaining if source == self.blob_source])
        report = run(CHECKER, '--repo', self.repo, 'audit', 'range', '--base-oid', base, '--head-oid', head)
        self.assertEqual(0, report.returncode, report.stdout + report.stderr)
        self.assertIn('登记 1 条，本次用到 1 条，未用到 0 条；仍待核对 3 处', report.stdout)
        self.assertIn('hit=1', report.stdout)
        self.assertIn('used=1 lines=2', report.stdout)
        self.assertNotIn('合成样例：同意按现状提交。', report.stdout)

        # The second hit of the same source is a second record; then only the patch hits remain.
        second = self.confirm(base, head, '--hit', '2')
        self.assertEqual(0, second.returncode, second.stdout + second.stderr)
        self.assertEqual(2, len(json.loads(registry.read_text(encoding='utf-8'))))
        finally_blocked = DIAGNOSTIC.findall(self.diagnostics(base, head).stderr)
        self.assertEqual(1, len({group[1] for group in finally_blocked}))
        self.assertNotIn(self.blob_source, {group[1] for group in finally_blocked})

    def test_confirm_rejects_incomplete_or_impossible_registrations_without_writing(self):
        base, head = self.draft_with_two_hits()
        registry = self.repo / '.git' / 'privacy-reviewed.json'
        blank = Path(self.tmp.name) / 'blank.txt'
        blank.write_text(' \n')
        zero = Path(self.tmp.name) / 'zero-width.txt'
        zero.write_text('\u200b\u200d\ufeff')
        common = ['--confirm', '--rule', 'identity-number', '--source-sha256', self.blob_source,
                  '--content-sha256', self.blob_content, '--reviewer', 'Privacy Map Test', '--quote-file', self.quote]
        evidence = ['--matter', '合成事项', '--event', 'synthetic-event-1']
        hit_one = [*common, '--hit', '1']
        for case, args in (('missing --matter', [*common, '--hit', '1', '--event', 'synthetic-event-1']),
                           ('missing --quote-file', [*common[:9], '--hit', '1', *evidence]),
                           ('blank matter', [*common, '--hit', '1', '--matter', ' ', '--event', 'synthetic-event-1']),
                           ('zero-width matter', [*common, '--hit', '1', '--matter', '\u200b', '--event', 'synthetic-event-1']),
                           ('unknown digests', [*hit_one, *evidence, '--source-sha256', 'f' * 64]),
                           ('no such hit', [*common, '--hit', '3', *evidence]),
                           ('hit zero', [*common, '--hit', '0', *evidence]),
                           ('blank quote', [*common[:9], '--quote-file', blank, '--hit', '1', *evidence]),
                           ('zero-width quote', [*common[:9], '--quote-file', zero, '--hit', '1', *evidence]),
                           ('denylist rule', [*hit_one, *evidence, '--rule', 'local-denylist'])):
            with self.subTest(case=case):
                result = run(MAPPER, '--repo', self.repo, base, head, *args)
                self.assertEqual(2, result.returncode, result.stdout + result.stderr)
                self.assertFalse(registry.exists())
        # --record 与 --confirm 是两个入口；会被静默忽略的 --dry-run 一律拒绝。
        for case, args in (('record and confirm', ['--record', '--confirm', '--hit', '1', *evidence]),
                           ('dry-run alone', ['--dry-run'])):
            with self.subTest(case=case):
                self.assertEqual(2, run(MAPPER, '--repo', self.repo, base, head, *args).returncode)
        reversed_range = run(MAPPER, '--repo', self.repo, head, base, '--confirm', '--rule', 'identity-number',
                             '--source-sha256', self.blob_source, '--content-sha256', self.blob_content,
                             '--hit', '1', '--reviewer', 'Privacy Map Test', *evidence, '--quote-file', self.quote)
        self.assertEqual(2, reversed_range.returncode, reversed_range.stdout + reversed_range.stderr)
        self.assertFalse(registry.exists())
        # 同一处命中第二次登记被拒，已写入的内容不变。
        self.assertEqual(0, self.confirm(base, head, '--hit', '1').returncode)
        before = registry.read_bytes()
        duplicate = self.confirm(base, head, '--hit', '1')
        self.assertEqual(2, duplicate.returncode, duplicate.stdout + duplicate.stderr)
        self.assertIn('已指向同一处命中', duplicate.stdout)
        self.assertEqual(before, registry.read_bytes())

    def test_confirm_reports_an_invalid_registry_and_leaves_it_untouched(self):
        base, head = self.draft_with_two_hits()
        registry = self.repo / '.git' / 'privacy-reviewed.json'
        elsewhere = dict(rule='identity-number', source_sha256='a' * 64, content_sha256='b' * 64, hit=1,
                         kind='owner-confirmed', reason='synthetic reason', reviewed_by='other registrar',
                         evidence=dict(matter='synthetic matter', event='synthetic-event-2', quote=' \n'))
        for case, record in (('incomplete record', dict(kind='owner-confirmed')), ('blank quote elsewhere', elsewhere)):
            with self.subTest(case=case):
                registry.write_text(json.dumps([record], ensure_ascii=False))
                before = registry.read_bytes()
                result = self.confirm(base, head, '--hit', '1')
                self.assertEqual(1, result.returncode, result.stdout + result.stderr)
                self.assertIn('PRIVACY_POLICY_INVALID', result.stdout + result.stderr)
                self.assertEqual(before, registry.read_bytes())

    def test_confirm_registers_both_versions_of_one_path(self):
        self.addCleanup(self.tmp.cleanup)
        first_line, second_line = 'one ' + NUMBER + '\n', 'two ' + NUMBER + '\n'
        base = self.commit('base', ('docs/a.md', 'intro\n'))
        self.commit('add one hit', ('docs/a.md', 'intro\n' + first_line))
        head = self.commit('add a second hit', ('docs/a.md', 'intro\n' + first_line + second_line))
        blob = hashlib.sha256(b'blob:docs/a.md').hexdigest()
        first = hashlib.sha256(('intro\n' + first_line).encode('utf-8')).hexdigest()
        second = hashlib.sha256(('intro\n' + first_line + second_line).encode('utf-8')).hexdigest()
        quote = Path(self.tmp.name) / 'answer.txt'
        quote.write_text('合成样例：同意按现状提交。')

        def scan():
            checker = self.diagnostics(base, head)
            mapper = run(MAPPER, '--repo', self.repo, base, head, input=checker.stderr)
            return checker, mapper, DIAGNOSTIC.findall(checker.stderr)

        def confirm(version, hit):
            return run(MAPPER, '--repo', self.repo, base, head, '--confirm', '--rule', 'identity-number',
                       '--source-sha256', blob, '--content-sha256', version, '--hit', hit,
                       '--reviewer', 'Privacy Map Test', '--matter', '合成事项', '--event', 'synthetic-event-1',
                       '--quote-file', quote)

        checker, mapper, groups = scan()
        self.assertEqual(1, checker.returncode)
        self.assertEqual({first, second}, {content for rule, source, content, line in groups if source == blob})
        # 同一路径的两版内容都在映射里定位得到：旧版 1 处（第 2 行），新版 2 处（第 2、3 行）。
        self.assertNotIn('没有出现在范围内', mapper.stdout)
        self.assertIn(f'cnt={first[:12]}… lines=[2]', mapper.stdout)
        self.assertIn(f'cnt={second[:12]}… lines=[2, 3]', mapper.stdout)
        self.assertEqual(0, confirm(first, 1).returncode)
        # 登记旧版不放行新版：新版两处都还在拦。
        checker, mapper, groups = scan()
        self.assertEqual(['2', '3'], [line for rule, source, content, line in groups if content == second])
        self.assertNotIn(first, {content for _, _, content, _ in groups})
        confirmed = confirm(second, 2)
        self.assertEqual(0, confirmed.returncode, confirmed.stdout + confirmed.stderr)
        # 登记新版的第 2 处也不放行新版的第 1 处；两版都不存在的摘要仍被拒绝。
        checker, mapper, groups = scan()
        self.assertEqual(['2'], [line for rule, source, content, line in groups if content == second])
        self.assertEqual(2, confirm('e' * 64, 1).returncode)
        audit = run(CHECKER, '--repo', self.repo, 'audit', 'range', '--base-oid', base, '--head-oid', head)
        self.assertEqual(0, audit.returncode, audit.stdout + audit.stderr)
        self.assertIn('登记 2 条，本次用到 2 条，未用到 0 条', audit.stdout)
        entries = [line for line in audit.stdout.splitlines() if line.startswith('#')]
        self.assertRegex(entries[0], rf'^#1 kind=owner-confirmed rule=identity-number source_sha256={blob} '
                                     rf'content_sha256={first} hit=1 .* used=1 lines=2 ')
        self.assertRegex(entries[1], rf'^#2 kind=owner-confirmed .* content_sha256={second} hit=2 .* used=1 lines=3 ')

    def test_record_reports_owner_confirmed_conflict_instead_of_skipping(self):
        self.addCleanup(self.tmp.cleanup)
        demo = SEG + 'de' + 'mo'
        content = f'a {demo}/one.png\nb {demo}/two.png\n'
        base = self.commit('base', ('docs/x.md', 'intro\n'))
        head = self.commit('add two placeholder paths', ('docs/x.md', content))
        blob = hashlib.sha256(b'blob:docs/x.md').hexdigest()
        blob_content = hashlib.sha256(content.encode('utf-8')).hexdigest()
        registry = self.repo / '.git' / 'privacy-reviewed.json'
        registry.write_text(json.dumps([dict(
            rule='local-user-path', source_sha256=blob, content_sha256=blob_content, hit=1,
            kind='owner-confirmed', reason='synthetic reason', reviewed_by='other registrar',
            evidence=dict(matter='synthetic matter', event='synthetic-event-3', quote='synthetic words'))], ensure_ascii=False))
        blocked = self.diagnostics(base, head)
        recorded = run(MAPPER, '--repo', self.repo, base, head, '--record', '--reviewer', 'Privacy Map Test',
                       input=blocked.stderr)
        self.assertEqual(2, recorded.returncode, recorded.stdout + recorded.stderr)
        self.assertIn('同一来源内容已有本人确认登记', recorded.stdout)
        self.assertIn('需人工处理', recorded.stdout)
        saved = json.loads(registry.read_text(encoding='utf-8'))
        self.assertEqual(['owner-confirmed', 'synthetic'], [item['kind'] for item in saved])
        self.assertEqual({hashlib.sha256(f'commit:{head}:patch'.encode()).hexdigest()},
                         {item['source_sha256'] for item in saved if item['kind'] == 'synthetic'})
        self.assertNotIn(blob_content, {item['content_sha256'] for item in saved if item['kind'] == 'synthetic'})
        remaining = DIAGNOSTIC.findall(self.diagnostics(base, head).stderr)
        self.assertEqual(['2'], [line for rule, source, content_, line in remaining if content_ == blob_content])
        quote = Path(self.tmp.name) / 'answer.txt'
        quote.write_text('合成样例：同意按现状提交。')
        cleared = run(MAPPER, '--repo', self.repo, base, head, '--confirm', '--rule', 'local-user-path',
                      '--source-sha256', blob, '--content-sha256', blob_content, '--hit', '2',
                      '--reviewer', 'Privacy Map Test', '--matter', '合成事项', '--event', 'synthetic-event-1',
                      '--quote-file', quote)
        self.assertEqual(0, cleared.returncode, cleared.stdout + cleared.stderr)
        gate = self.diagnostics(base, head)
        self.assertEqual(0, gate.returncode, gate.stdout + gate.stderr)
        self.assertIn('PRIVACY_OK', gate.stdout)


if __name__ == '__main__':
    unittest.main()
