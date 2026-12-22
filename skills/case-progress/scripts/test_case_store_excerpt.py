#!/usr/bin/env python3
import concurrent.futures
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import unittest
from unittest.mock import patch
import yaml
import test_case_store_change_hearing as fixture_module

SCRIPT = fixture_module.SCRIPT
spec = importlib.util.spec_from_file_location('case_store_excerpt', SCRIPT)
store = importlib.util.module_from_spec(spec)
spec.loader.exec_module(store)


class ExcerptTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture_module.ChangeHearingTests(methodName='runTest')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.note_file = self.f.case / "03 - 证据/合同.md"
        self.note_file.parent.mkdir(parents=True)
        self.note_file.write_text("# 合同\n\n甲方于 2026 年 3 月 1 日签字。\n", encoding="utf-8")
        self.note_sha = hashlib.sha256(self.note_file.read_bytes()).hexdigest()

    def save(self, data):
        self.f.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')

    def data(self):
        return self.f.data()

    def call(self, command, req):
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), command, '--root', str(self.f.root)],
                           input=json.dumps(req, ensure_ascii=False), text=True, capture_output=True, timeout=20)
        self.assertEqual(p.stderr if p.returncode == 0 else p.stdout, '')
        return json.loads(p.stdout if p.returncode == 0 else p.stderr)

    def reject(self, command, req, code):
        before = self.f.ledger.read_bytes()
        self.assertEqual(self.call(command, req), {'code': code})
        self.assertEqual(self.f.ledger.read_bytes(), before)

    def source(self, **kw):
        return {'relativePath': '08 - 法院送达/传票.pdf', 'sha256': self.f.basis_sha, 'page': 1,
                'offset': 12, 'textSha256': 'e' * 64, **kw}

    def save_req(self, **kw):
        return {**dict(directory=self.f.case.name, expectedRevision=self.f.revision(), excerptKey='a' * 64,
                       quote='定于二〇二六年十二月二十二日九时在本院第三法庭开庭', source=self.source(), confirmed=True), **kw}

    def save_excerpt(self, **kw):
        return self.call('save-excerpt', self.save_req(**kw))

    def note_req(self, **kw):
        return {**dict(directory=self.f.case.name, expectedRevision=self.f.revision(), excerptId='excerpt_001',
                       noteKey='b' * 64, note='核对开庭时间与传票一致', confirmed=True), **kw}

    def test_save_with_source_writes_only_excerpt_section(self):
        before = self.data()
        result = self.save_excerpt()
        self.assertEqual(result['status'], 'created')
        self.assertEqual(result['excerptId'], 'excerpt_001')
        self.assertTrue(result['viewsSynced'])
        data = self.data()
        row = data['摘录笔记'][0]
        self.assertEqual(row, {'id': 'excerpt_001', '引句': self.save_req()['quote'],
                               '来源': {'path': '08 - 法院送达/传票.pdf', 'sha256': self.f.basis_sha, 'page': 1,
                                       'offset': 12, 'textSha256': 'e' * 64},
                               '笔记': [], 'source': 'user', '创建日期': store.TODAY.isoformat(),
                               '导入来源': {'key': 'a' * 64, 'fingerprint': row['导入来源']['fingerprint']}})
        self.assertEqual(result['contentRevision'], self.f.revision())
        for key in ('任务', '法定期限', '案件时间线', '开庭与听证', '证据索引'):
            self.assertEqual(data.get(key), before.get(key))
        self.assertEqual(data['更新历史'][-1]['动作'], '确认保存摘录')
        self.assertEqual(data['更新历史'][-1]['细节'], 'excerpt_001')

    def test_show_and_views_include_excerpts(self):
        self.save_excerpt()
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), '--root', str(self.f.root), 'show', self.f.case_id],
                           capture_output=True, text=True, timeout=20)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)['摘录笔记'][0]['id'], 'excerpt_001')
        self.assertEqual(self.call('note-excerpt', self.note_req())['status'], 'created')
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), '--root', str(self.f.root), 'render', self.f.case_id],
                           capture_output=True, text=True, timeout=20)
        self.assertEqual(p.returncode, 0, p.stderr)
        md = (self.f.ledger.parent / '案件视图.md').read_text(encoding='utf-8')
        html = (self.f.ledger.parent / '案件视图.html').read_text(encoding='utf-8')
        self.assertIn('## 摘录笔记', md)
        self.assertIn('| excerpt_001 | 定于二〇二六年十二月二十二日九时在本院第三法庭开庭 | 08 - 法院送达/传票.pdf · 第 1 页 | 1 条 |', md)
        self.assertIn('<h3>摘录笔记</h3>', html)
        self.assertIn('excerpt_001', html)

    def test_manual_claim_without_source_is_source_pending(self):
        result = self.save_excerpt(source=None, quote='对方曾口头承诺延期')
        self.assertEqual(result['status'], 'created')
        row = self.data()['摘录笔记'][0]
        self.assertIsNone(row['来源'])
        md = store.render_md(self.data(), self.f.case_id)
        self.assertIn('来源待补', md)

    def test_non_pdf_source_may_omit_page_but_pdf_requires_it(self):
        text_source = {'relativePath': '03 - 证据/合同.md', 'sha256': self.note_sha, 'page': None,
                       'offset': None, 'textSha256': None}
        self.assertEqual(self.save_excerpt(source=text_source, excerptKey='c' * 64)['status'], 'created')
        self.assertEqual(self.data()['摘录笔记'][0]['来源'], {'path': '03 - 证据/合同.md', 'sha256': self.note_sha,
                                                       'page': None, 'offset': None, 'textSha256': None})
        self.reject('save-excerpt', self.save_req(excerptKey='d' * 64, source=self.source(page=None)), 'INVALID_REQUEST')
        self.reject('save-excerpt', self.save_req(excerptKey='d' * 64, source=self.source(page=0)), 'INVALID_REQUEST')
        self.reject('save-excerpt', self.save_req(excerptKey='d' * 64, source=self.source(page='1')), 'INVALID_REQUEST')

    def test_quote_and_note_text_limits(self):
        for bad in ('', '  带前导空格', '带尾随空格 ', '带\x00控制符', 'x' * 2001, 5, None):
            self.reject('save-excerpt', self.save_req(excerptKey='d' * 64, quote=bad), 'INVALID_REQUEST')
        self.assertEqual(self.save_excerpt(quote='多行\n引句\t可含换行与制表')['status'], 'created')
        for bad in ('', ' 笔记', '笔记 ', 'x' * 2001, None):
            self.reject('note-excerpt', self.note_req(note=bad), 'INVALID_REQUEST')
        self.assertEqual(self.call('note-excerpt', self.note_req(note='第一行\n第二行'))['status'], 'created')

    def test_source_shape_and_path_safety(self):
        base = self.save_req(excerptKey='d' * 64)
        for bad in ({**self.source(), 'extra': 1}, {k: v for k, v in self.source().items() if k != 'sha256'},
                    self.source(offset=None), self.source(textSha256=None), self.source(offset=-1),
                    self.source(offset='12'), self.source(textSha256='xyz'), self.source(sha256='abc'), 'path'):
            self.reject('save-excerpt', {**base, 'source': bad}, 'INVALID_REQUEST')
        for bad_path in ('/etc/passwd', '../outside.pdf', '08 - 法院送达/../传票.pdf', '08 - 法院送达\\传票.pdf', ''):
            self.reject('save-excerpt', {**base, 'source': self.source(relativePath=bad_path)}, 'INVALID_REQUEST')
        self.reject('save-excerpt', {**base, 'source': self.source(relativePath='missing.pdf')}, 'UNSAFE_PATH')
        self.reject('save-excerpt', {**base, 'source': self.source(relativePath='00 - 📅 日程管理/case.yaml',
                                                                  sha256=hashlib.sha256(self.f.ledger.read_bytes()).hexdigest())}, 'UNSAFE_PATH')
        self.reject('save-excerpt', {**base, 'source': self.source(sha256='0' * 64)}, 'SOURCE_CHANGED')
        self.assertNotIn('摘录笔记', self.data())

    def test_source_replaced_inside_lock_is_refused(self):
        with patch.object(store, 'import_file_hash', side_effect=[self.f.basis_sha, '0' * 64]):
            with self.assertRaises(store.ImportErrorCode) as caught:
                store.import_save_excerpt(self.f.root, self.save_req())
        self.assertEqual(caught.exception.code, 'SOURCE_CHANGED')
        self.assertNotIn('摘录笔记', self.data())

    def test_request_contract(self):
        base = self.save_req()
        for bad in ({**base, 'confirmed': False}, {k: v for k, v in base.items() if k != 'confirmed'},
                    {**base, 'extra': 1}, {**base, 'excerptKey': 'short'}, {**base, 'excerptKey': 5}):
            self.reject('save-excerpt', bad, 'INVALID_REQUEST')
        for raw in ('{', '[]', '{"directory":"' + self.f.case.name + '","directory":"x"}'):
            p = subprocess.run([sys.executable, '-B', str(SCRIPT), 'save-excerpt', '--root', str(self.f.root)],
                               input=raw, text=True, capture_output=True, timeout=20)
            self.assertEqual((p.returncode, json.loads(p.stderr)), (1, {'code': 'INVALID_REQUEST'}))
            self.assertEqual(p.stdout, '')
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), 'save-excerpt', '--root', str(self.f.root)],
                           input='x' * 65537, text=True, capture_output=True, timeout=20)
        self.assertEqual(json.loads(p.stderr), {'code': 'INVALID_REQUEST'})

    def test_idempotent_retry_and_duplicate_detection(self):
        first = self.save_excerpt()
        before = self.f.ledger.read_bytes()
        again = self.save_excerpt()
        self.assertEqual(again, {'status': 'existing', 'excerptId': 'excerpt_001',
                                 'contentRevision': first['contentRevision'], 'viewsSynced': True})
        self.assertEqual(self.f.ledger.read_bytes(), before)
        self.reject('save-excerpt', self.save_req(quote='另一句引句'), 'IMPORT_CONFLICT')
        self.reject('save-excerpt', self.save_req(excerptKey='f' * 64), 'DUPLICATE_CANDIDATE')
        second = self.save_excerpt(excerptKey='f' * 64, source=self.source(offset=40))
        self.assertEqual(second['excerptId'], 'excerpt_002')
        manual = self.save_excerpt(excerptKey='9' * 64, source=None, quote='手工主张')
        self.assertEqual(manual['excerptId'], 'excerpt_003')
        self.reject('save-excerpt', self.save_req(excerptKey='8' * 64, source=None, quote='手工主张'), 'DUPLICATE_CANDIDATE')

    def test_revision_and_closed_guards(self):
        self.reject('save-excerpt', self.save_req(expectedRevision='0' * 64), 'REVISION_CONFLICT')
        self.reject('save-excerpt', self.save_req(expectedRevision='short'), 'INVALID_REQUEST')
        data = self.data()
        data['案件基本信息']['生命周期状态'] = '已结案'
        self.save(data)
        self.reject('save-excerpt', self.save_req(), 'CASE_CLOSED')
        data['案件基本信息']['生命周期状态'] = '进行中'
        self.save(data)
        self.assertEqual(self.save_excerpt()['status'], 'created')
        data = self.data()
        data['案件基本信息']['生命周期状态'] = '已结案'
        self.save(data)
        self.assertEqual(self.save_excerpt()['status'], 'existing')
        self.reject('note-excerpt', self.note_req(), 'CASE_CLOSED')

    def test_ids_follow_max_and_old_volume_needs_no_migration(self):
        self.assertNotIn('摘录笔记', self.data())
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), '--root', str(self.f.root), 'validate', self.f.case_id],
                           capture_output=True, text=True, timeout=20)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertEqual(self.save_excerpt()['excerptId'], 'excerpt_001')
        data = self.data()
        data['摘录笔记'][0]['id'] = 'excerpt_007'
        self.save(data)
        self.assertEqual(self.save_excerpt(excerptKey='f' * 64, source=self.source(offset=40))['excerptId'], 'excerpt_008')
        self.assertEqual(store._base_v4('260101', '260101 合成案', None)['摘录笔记'], [])

    def test_set_fields_cannot_create_section_on_fresh_volume(self):
        self.assertNotIn('摘录笔记', self.data())
        row = {'id': 'excerpt_001', '引句': 'AI 自行写入的摘录',
               '来源': {'path': '08 - 法院送达/传票.pdf', 'sha256': '0' * 64, 'page': 1, 'offset': None, 'textSha256': None},
               '笔记': [], 'source': 'user', '创建日期': '2026-12-22',
               '导入来源': {'key': 'a' * 64, 'fingerprint': 'b' * 64}}
        for payload in (json.dumps({'摘录笔记': [row]}), json.dumps({'摘录笔记': []})):
            before = self.f.ledger.read_bytes()
            p = subprocess.run([sys.executable, '-B', str(SCRIPT), '--root', str(self.f.root), 'set-fields',
                                self.f.case_id, payload, '--actor', 'ai'], capture_output=True, text=True, timeout=20)
            self.assertNotEqual(p.returncode, 0)
            self.assertEqual(self.f.ledger.read_bytes(), before)
        self.assertEqual(self.save_excerpt()['status'], 'created')

    def test_malformed_ledger_section_refuses_write(self):
        # A non-list section or non-dict rows block the write; an extra field on an
        # existing row does not (validate_data does not reject unknown keys).
        row = {'id': 'excerpt_001', '引句': 'x', '来源': None, '笔记': [], 'source': 'user',
               '创建日期': '2026-12-22', '导入来源': {'key': 'a' * 64, 'fingerprint': 'b' * 64}}
        for bad, expected in (({'id': 'excerpt_001'}, 'LEDGER_INVALID'), ([dict(row, extra=1)], 'excerpt_002'),
                              ('not-a-list', 'LEDGER_INVALID')):
            data = self.data()
            data['摘录笔记'] = bad
            self.save(data)
            result = self.save_excerpt(excerptKey='d' * 64)
            self.assertEqual(result.get('code', result.get('excerptId')), expected)

    def test_validate_reports_broken_rows(self):
        good = {'id': 'excerpt_001', '引句': 'x', '来源': None, '笔记': [], 'source': 'user',
                '创建日期': '2026-12-22', '导入来源': {'key': 'a' * 64, 'fingerprint': 'b' * 64}}
        note = {'key': 'c' * 64, '日期': '2026-12-22', '内容': 'n'}
        variants = [[good, good], [dict(good, id='x1')], [dict(good, 引句=' ')], [dict(good, 来源={'path': 'a.pdf'})],
                    [{k: v for k, v in good.items() if k != '来源'}], [dict(good, source='bogus')],
                    [{k: v for k, v in good.items() if k != 'source'}],
                    [dict(good, 笔记={'key': 'c' * 64})], [dict(good, 笔记=['n'])],
                    [dict(good, 笔记=[note]), dict(good, id='excerpt_002', 笔记=[dict(note, 内容='m')])],
                    [dict(good, 笔记=[dict(note, 日期='2026年12月22日')])],
                    [dict(good, 导入来源={'key': 'a' * 64})], [dict(good, 创建日期='2026年12月22日')], ['row']]
        for rows in variants:
            data = self.data()
            data['摘录笔记'] = rows
            self.assertTrue(store.validate_data(data, self.f.case_id)[0], rows)
        data = self.data()
        data['摘录笔记'] = [good]
        self.assertEqual(store.validate_data(data, self.f.case_id)[0], [])

    def test_source_path_with_control_character_or_table_pipe(self):
        self.reject('save-excerpt', self.save_req(source=self.source(relativePath='08 - 法院送达/传\n票.pdf')),
                    'INVALID_REQUEST')
        piped = self.f.case / '03 - 证据/合同|甲乙.md'
        piped.write_text('x', encoding='utf-8')
        piped_sha = hashlib.sha256(piped.read_bytes()).hexdigest()
        source = {'relativePath': '03 - 证据/合同|甲乙.md', 'sha256': piped_sha, 'page': None, 'offset': None, 'textSha256': None}
        self.assertEqual(self.save_excerpt(excerptKey='e' * 64, source=source, quote='带竖线的路径')['status'], 'created')
        md = store.render_md(self.data(), self.f.case_id)
        self.assertIn('| 03 - 证据/合同\\|甲乙.md | 0 条 |', md)
        html = store.render_html(self.data(), self.f.case_id)
        self.assertIn('03 - 证据/合同|甲乙.md', html)

    def test_symlink_source_is_refused(self):
        link = self.f.case / '03 - 证据/传票链接.pdf'
        link.symlink_to(self.f.basis_file)
        self.reject('save-excerpt', self.save_req(source=self.source(relativePath='03 - 证据/传票链接.pdf')), 'UNSAFE_PATH')

    def test_existing_branch_on_broken_row_reports_ledger_invalid(self):
        row = {'引句': self.save_req()['quote'], '来源': None, '笔记': [], 'source': 'user',
               '创建日期': '2026-12-22', '导入来源': {'key': 'a' * 64, 'fingerprint': 'c' * 64}}
        data = self.data()
        data['摘录笔记'] = [row]
        self.save(data)
        self.reject('save-excerpt', self.save_req(), 'LEDGER_INVALID')
        data = self.data()
        data['摘录笔记'] = [dict(row, id='excerpt_001')]
        self.save(data)
        self.call('note-excerpt', self.note_req(noteKey='d' * 64))
        data = self.data()
        del data['摘录笔记'][0]['id']
        self.save(data)
        self.reject('note-excerpt', self.note_req(noteKey='d' * 64), 'LEDGER_INVALID')

    def test_note_existing_on_closed_case(self):
        self.save_excerpt()
        self.call('note-excerpt', self.note_req())
        data = self.data()
        data['案件基本信息']['生命周期状态'] = '已结案'
        self.save(data)
        self.assertEqual(self.call('note-excerpt', self.note_req())['status'], 'existing')
        self.assertEqual(len(self.data()['摘录笔记'][0]['笔记']), 1)

    def test_set_fields_cannot_replace_excerpts(self):
        self.save_excerpt()
        before = self.f.ledger.read_bytes()
        payload = json.dumps({'摘录笔记': []})
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), '--root', str(self.f.root), 'set-fields',
                            self.f.case_id, payload, '--actor', 'user'], capture_output=True, text=True, timeout=20)
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(self.f.ledger.read_bytes(), before)

    def test_note_appends_and_keeps_everything_else(self):
        self.save_excerpt()
        self.save_excerpt(excerptKey='f' * 64, source=self.source(offset=40))
        before = self.data()
        result = self.call('note-excerpt', self.note_req())
        self.assertEqual(result['status'], 'created')
        self.assertEqual(result['excerptId'], 'excerpt_001')
        self.assertEqual(result['contentRevision'], self.f.revision())
        data = self.data()
        self.assertEqual(data['摘录笔记'][0]['笔记'], [{'key': 'b' * 64, '日期': store.TODAY.isoformat(), '内容': '核对开庭时间与传票一致'}])
        self.assertEqual(data['摘录笔记'][1], before['摘录笔记'][1])
        stripped = copy.deepcopy(data['摘录笔记'][0])
        stripped['笔记'] = []
        self.assertEqual(stripped, before['摘录笔记'][0])
        for key in ('任务', '法定期限', '案件时间线', '开庭与听证'):
            self.assertEqual(data.get(key), before.get(key))
        self.assertEqual(data['更新历史'][-1]['动作'], '确认追加摘录笔记')
        third = self.call('note-excerpt', self.note_req(noteKey='c' * 64, note='第二条'))
        self.assertEqual(third['status'], 'created')
        self.assertEqual(len(self.data()['摘录笔记'][0]['笔记']), 2)

    def test_note_retry_conflicts_and_missing_excerpt(self):
        self.save_excerpt()
        first = self.call('note-excerpt', self.note_req())
        before = self.f.ledger.read_bytes()
        self.assertEqual(self.call('note-excerpt', self.note_req()),
                         {'status': 'existing', 'excerptId': 'excerpt_001', 'noteKey': 'b' * 64,
                          'contentRevision': first['contentRevision'], 'viewsSynced': True})
        self.assertEqual(self.f.ledger.read_bytes(), before)
        self.reject('note-excerpt', self.note_req(note='改过的笔记'), 'IMPORT_CONFLICT')
        self.save_excerpt(excerptKey='f' * 64, source=self.source(offset=40))
        self.reject('note-excerpt', self.note_req(excerptId='excerpt_002'), 'IMPORT_CONFLICT')
        self.reject('note-excerpt', self.note_req(noteKey='c' * 64, excerptId='excerpt_404'), 'EXCERPT_NOT_FOUND')
        self.reject('note-excerpt', self.note_req(noteKey='c' * 64, excerptId='task_001'), 'INVALID_REQUEST')
        self.reject('note-excerpt', self.note_req(noteKey='c' * 64, expectedRevision='0' * 64), 'REVISION_CONFLICT')
        for bad in ({**self.note_req(), 'confirmed': False}, {k: v for k, v in self.note_req().items() if k != 'note'},
                    {**self.note_req(), 'extra': 1}):
            self.reject('note-excerpt', bad, 'INVALID_REQUEST')
        self.assertEqual(len(self.data()['摘录笔记'][0]['笔记']), 1)

    def test_duplicate_note_key_in_ledger_blocks_further_writes(self):
        self.save_excerpt()
        self.call('note-excerpt', self.note_req())
        data = self.data()
        data['摘录笔记'][0]['笔记'].append(copy.deepcopy(data['摘录笔记'][0]['笔记'][0]))
        self.save(data)
        self.reject('note-excerpt', self.note_req(noteKey='c' * 64), 'LEDGER_INVALID')

    def test_concurrent_saves_with_same_revision_admit_exactly_one(self):
        requests = [self.save_req(excerptKey=char * 64, source=self.source(offset=index))
                    for index, char in enumerate('12345678', start=20)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda req: self.call('save-excerpt', req), requests))
        self.assertEqual(sorted(r.get('status', r.get('code')) for r in results),
                         ['REVISION_CONFLICT'] * 7 + ['created'])
        data = self.data()
        self.assertEqual([row['id'] for row in data['摘录笔记']], ['excerpt_001'])
        self.assertEqual(sum(1 for row in data['更新历史'] if row['动作'] == '确认保存摘录'), 1)
        # Sequential retries after re-reading the revision still allocate distinct ids.
        for index in range(2, 5):
            result = self.save_excerpt(excerptKey=chr(ord('a') + index) * 64, source=self.source(offset=index))
            self.assertEqual(result.get('status'), 'created', result)
            self.assertEqual(result['excerptId'], f'excerpt_{index:03d}')


if __name__ == '__main__':
    unittest.main()
