#!/usr/bin/env python3
import concurrent.futures
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import unittest
import yaml
import test_case_store_excerpt as fixture_module

SCRIPT = fixture_module.SCRIPT
spec = importlib.util.spec_from_file_location('case_store_facts', SCRIPT)
store = importlib.util.module_from_spec(spec)
spec.loader.exec_module(store)


class FactLinkTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture_module.ExcerptTests(methodName='runTest')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    @property
    def root(self):
        return self.f.f.root

    @property
    def case(self):
        return self.f.f.case

    @property
    def case_id(self):
        return self.f.f.case_id

    @property
    def ledger(self):
        return self.f.f.ledger

    def revision(self):
        return self.f.f.revision()

    def save(self, data):
        self.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')

    def data(self):
        return self.f.data()

    def call(self, command, req):
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), command, '--root', str(self.root)],
                           input=json.dumps(req, ensure_ascii=False), text=True, capture_output=True, timeout=20)
        self.assertEqual(p.stderr if p.returncode == 0 else p.stdout, '')
        return json.loads(p.stdout if p.returncode == 0 else p.stderr)

    def reject(self, command, req, code):
        before = self.ledger.read_bytes()
        self.assertEqual(self.call(command, req), {'code': code})
        self.assertEqual(self.ledger.read_bytes(), before)

    def two_excerpts(self):
        self.assertEqual(self.f.save_excerpt()['excerptId'], 'excerpt_001')
        manual = self.f.save_req(excerptKey='c' * 64, source=None, quote='手工主张引句')
        self.assertEqual(self.f.call('save-excerpt', manual)['excerptId'], 'excerpt_002')

    def fact_req(self, **kw):
        return {**dict(directory=self.case.name, expectedRevision=self.revision(), factKey='a' * 64,
                       claim='合成甲公司为原告', excerpts=['excerpt_001', 'excerpt_002'], confirmed=True), **kw}

    def link_req(self, **kw):
        return {**dict(directory=self.case.name, expectedRevision=self.revision(), factId='fact_001',
                       excerptId='excerpt_002', linkKey='b' * 64, confirmed=True), **kw}

    def task_req(self, **kw):
        return {**dict(directory=self.case.name, expectedRevision=self.revision(), taskKey='d' * 64,
                       excerptId='excerpt_001', title='核对原告主体', owner=None, deadline=None, confirmed=True), **kw}

    def test_save_fact_links_existing_excerpts_only_touches_fact_section(self):
        self.two_excerpts()
        before = self.data()
        result = self.call('save-fact', self.fact_req())
        self.assertEqual(result['status'], 'created')
        self.assertEqual(result['factId'], 'fact_001')
        self.assertTrue(result['viewsSynced'])
        self.assertEqual(result['contentRevision'], self.revision())
        data = self.data()
        row = data['事实主张'][0]
        self.assertEqual(row, {'id': 'fact_001', '主张': '合成甲公司为原告', '关联摘录': ['excerpt_001', 'excerpt_002'],
                               '关联历史': [{'key': store._fact_link_key('a' * 64, 'excerpt_001'), 'excerptId': 'excerpt_001',
                                         '日期': store.TODAY.isoformat()},
                                        {'key': store._fact_link_key('a' * 64, 'excerpt_002'), 'excerptId': 'excerpt_002',
                                         '日期': store.TODAY.isoformat()}],
                               'source': 'user', '创建日期': store.TODAY.isoformat(),
                               '导入来源': {'key': 'a' * 64, 'fingerprint': row['导入来源']['fingerprint']}})
        for key in ('任务', '法定期限', '案件时间线', '开庭与听证', '证据索引', '摘录笔记'):
            self.assertEqual(data.get(key), before.get(key), key)
        self.assertEqual(data['更新历史'][-1]['动作'], '确认保存事实主张')
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), '--root', str(self.root), 'show', self.case_id],
                           capture_output=True, text=True, timeout=20)
        self.assertEqual(json.loads(p.stdout)['事实主张'][0]['id'], 'fact_001')
        md = store.render_md(data, self.case_id)
        self.assertIn('## 事实主张', md)
        self.assertIn('| fact_001 | 合成甲公司为原告 | excerpt_001、excerpt_002 |', md)
        self.assertIn('<h3>事实主张</h3>', store.render_html(data, self.case_id))

    def test_save_fact_retry_conflicts_and_validation(self):
        self.two_excerpts()
        first = self.call('save-fact', self.fact_req())
        before = self.ledger.read_bytes()
        self.assertEqual(self.call('save-fact', self.fact_req()),
                         {'status': 'existing', 'factId': 'fact_001', 'contentRevision': first['contentRevision'], 'viewsSynced': True})
        self.assertEqual(self.ledger.read_bytes(), before)
        self.reject('save-fact', self.fact_req(claim='另一条主张'), 'IMPORT_CONFLICT')
        self.reject('save-fact', self.fact_req(factKey='e' * 64), 'DUPLICATE_CANDIDATE')
        second = self.call('save-fact', self.fact_req(factKey='e' * 64, excerpts=['excerpt_001']))
        self.assertEqual(second['factId'], 'fact_002')
        for bad, code in ((self.fact_req(excerpts=['excerpt_404'], factKey='f' * 64), 'EXCERPT_NOT_FOUND'),
                          (self.fact_req(excerpts=[], factKey='f' * 64), 'INVALID_REQUEST'),
                          (self.fact_req(excerpts=['excerpt_001', 'excerpt_001'], factKey='f' * 64), 'INVALID_REQUEST'),
                          (self.fact_req(excerpts='excerpt_001', factKey='f' * 64), 'INVALID_REQUEST'),
                          (self.fact_req(claim=' 主张', factKey='f' * 64), 'INVALID_REQUEST'),
                          (self.fact_req(confirmed=False, factKey='f' * 64), 'INVALID_REQUEST'),
                          (self.fact_req(expectedRevision='0' * 64, factKey='f' * 64), 'REVISION_CONFLICT'),
                          ({k: v for k, v in self.fact_req(factKey='f' * 64).items() if k != 'claim'}, 'INVALID_REQUEST')):
            self.reject('save-fact', bad, code)
        self.assertEqual(len(self.data()['事实主张']), 2)

    def test_save_fact_closed_case(self):
        self.two_excerpts()
        data = self.data()
        data['案件基本信息']['生命周期状态'] = '已结案'
        self.save(data)
        self.reject('save-fact', self.fact_req(), 'CASE_CLOSED')
        data['案件基本信息']['生命周期状态'] = '进行中'
        self.save(data)
        self.assertEqual(self.call('save-fact', self.fact_req())['status'], 'created')

    def test_link_fact_appends_and_is_idempotent(self):
        self.two_excerpts()
        initial_req = self.fact_req(excerpts=['excerpt_001'])
        self.call('save-fact', initial_req)
        self.call('save-fact', self.fact_req(factKey='e' * 64, claim='另一条主张', excerpts=['excerpt_002']))
        before = self.data()
        result = self.call('link-fact', self.link_req())
        self.assertEqual(result['status'], 'created')
        self.assertEqual(result['linkKey'], 'b' * 64)
        data = self.data()
        fact = data['事实主张'][0]
        self.assertEqual(fact['关联摘录'], ['excerpt_001', 'excerpt_002'])
        self.assertEqual(fact['关联历史'][-1], {'key': 'b' * 64, 'excerptId': 'excerpt_002', '日期': store.TODAY.isoformat()})
        self.assertEqual(fact['主张'], before['事实主张'][0]['主张'])
        self.assertEqual(data['事实主张'][1], before['事实主张'][1])
        # Extending the links preserves the original confirmed save fingerprint.
        self.assertEqual(fact['导入来源']['fingerprint'], before['事实主张'][0]['导入来源']['fingerprint'])
        saved = self.ledger.read_bytes()
        self.assertEqual(self.call('save-fact', initial_req),
                         {'status': 'existing', 'factId': 'fact_001', 'contentRevision': result['contentRevision'], 'viewsSynced': True})
        self.assertEqual(self.ledger.read_bytes(), saved)
        self.reject('save-fact', dict(initial_req, excerpts=['excerpt_001', 'excerpt_002']), 'IMPORT_CONFLICT')
        self.reject('save-fact', self.fact_req(factKey='f' * 64, claim='合成甲公司为原告', excerpts=['excerpt_001', 'excerpt_002'],
                                               expectedRevision=result['contentRevision']), 'DUPLICATE_CANDIDATE')
        for key in ('任务', '摘录笔记', '开庭与听证'):
            self.assertEqual(data.get(key), before.get(key))
        raw = self.ledger.read_bytes()
        self.assertEqual(self.call('link-fact', self.link_req(expectedRevision=result['contentRevision'])),
                         {'status': 'existing', 'factId': 'fact_001', 'linkKey': 'b' * 64,
                          'contentRevision': result['contentRevision'], 'viewsSynced': True})
        self.assertEqual(self.ledger.read_bytes(), raw)
        already = self.call('link-fact', self.link_req(linkKey='c' * 64, expectedRevision=result['contentRevision']))
        self.assertEqual(already, {'status': 'existing', 'factId': 'fact_001', 'linkKey': 'b' * 64, 'alreadyLinked': True,
                                   'contentRevision': result['contentRevision'], 'viewsSynced': True})
        self.assertEqual(self.ledger.read_bytes(), raw)
        rev = result['contentRevision']
        self.reject('link-fact', self.link_req(linkKey='b' * 64, factId='fact_002', expectedRevision=rev), 'IMPORT_CONFLICT')
        self.reject('link-fact', self.link_req(linkKey='d' * 64, factId='fact_404', expectedRevision=rev), 'FACT_NOT_FOUND')
        self.reject('link-fact', self.link_req(linkKey='d' * 64, excerptId='excerpt_404', expectedRevision=rev), 'EXCERPT_NOT_FOUND')
        self.reject('link-fact', self.link_req(linkKey='d' * 64, factId='task_001', expectedRevision=rev), 'INVALID_REQUEST')
        self.reject('link-fact', self.link_req(linkKey='d' * 64, confirmed=False, expectedRevision=rev), 'INVALID_REQUEST')
        self.reject('link-fact', self.link_req(linkKey='d' * 64, factId='fact_002', excerptId='excerpt_001', expectedRevision='0' * 64), 'REVISION_CONFLICT')
        data = self.data()
        data['案件基本信息']['生命周期状态'] = '已结案'
        self.save(data)
        self.reject('link-fact', self.link_req(linkKey='d' * 64, factId='fact_002', excerptId='excerpt_001'), 'CASE_CLOSED')
        closed_existing = self.call('link-fact', self.link_req(linkKey='b' * 64, factId='fact_001', excerptId='excerpt_002'))
        self.assertEqual(closed_existing['status'], 'existing')
        self.assertEqual(closed_existing['linkKey'], 'b' * 64)
        raw = self.ledger.read_bytes()
        self.assertEqual(self.call('link-fact', self.link_req(linkKey='e' * 64, factId='fact_001', excerptId='excerpt_002'))['status'], 'existing')
        self.assertEqual(self.ledger.read_bytes(), raw)
        self.assertEqual(self.call('save-fact', initial_req)['status'], 'existing')
        self.assertEqual(self.ledger.read_bytes(), raw)

    def test_add_excerpt_task_with_source(self):
        self.two_excerpts()
        before = self.data()
        result = self.call('add-excerpt-task', self.task_req(title='核对原告主体', owner='合成承办', deadline='2027-01-20'))
        self.assertEqual(result['status'], 'created')
        self.assertEqual(result['taskId'], 'task_002')
        data = self.data()
        task = data['任务'][1]
        self.assertEqual(task['名称'], '核对原告主体')
        self.assertEqual(task['状态'], 'todo')
        self.assertEqual(task['负责人'], '合成承办')
        self.assertEqual(task['截止日期'], '2027-01-20')
        self.assertEqual(task['关联摘录'], 'excerpt_001')
        self.assertEqual(task['关联文件'], '08 - 法院送达/传票.pdf')
        self.assertEqual(task['导入来源']['excerptId'], 'excerpt_001')
        self.assertEqual(task['导入来源']['path'], '08 - 法院送达/传票.pdf')
        self.assertEqual(task['导入来源']['sha256'], self.f.f.basis_sha)
        self.assertEqual(task['导入来源']['page'], 1)
        self.assertEqual(task['导入来源']['key'], 'd' * 64)
        self.assertEqual(task['source'], 'user')
        self.assertEqual(data['任务'][0], before['任务'][0])
        for key in ('法定期限', '案件时间线', '开庭与听证', '摘录笔记'):
            self.assertEqual(data.get(key), before.get(key))
        self.assertEqual(data['更新历史'][-1]['动作'], '确认从摘录登记待办')
        raw = self.ledger.read_bytes()
        self.assertEqual(self.call('add-excerpt-task', self.task_req(title='核对原告主体', owner='合成承办', deadline='2027-01-20',
                                                                    expectedRevision=result['contentRevision'])),
                         {'status': 'existing', 'taskId': 'task_002', 'contentRevision': result['contentRevision'], 'viewsSynced': True})
        self.assertEqual(self.ledger.read_bytes(), raw)
        self.reject('add-excerpt-task', self.task_req(title='改过的标题', expectedRevision=result['contentRevision']), 'IMPORT_CONFLICT')
        self.reject('add-excerpt-task', self.task_req(taskKey='e' * 64, title='核对原告主体', owner='合成承办', deadline='2027-01-20',
                                                       expectedRevision=result['contentRevision']), 'DUPLICATE_CANDIDATE')
        other = self.call('add-excerpt-task', self.task_req(taskKey='e' * 64, title='另一条待办', excerptId='excerpt_002',
                                                            expectedRevision=result['contentRevision']))
        self.assertEqual(other['taskId'], 'task_003')
        self.assertIsNone(self.data()['任务'][2]['关联文件'])
        self.assertNotIn('path', self.data()['任务'][2]['导入来源'])

    def test_add_excerpt_task_refuses_changed_source_and_bad_requests(self):
        self.two_excerpts()
        self.f.f.basis_file.write_bytes(b'%PDF-1.4 replaced')
        self.reject('add-excerpt-task', self.task_req(), 'SOURCE_CHANGED')
        self.f.f.basis_file.write_bytes(self.f.f.basis_bytes)
        for bad, code in ((self.task_req(title=' 标题'), 'INVALID_REQUEST'), (self.task_req(title=''), 'INVALID_REQUEST'),
                          (self.task_req(deadline='2027-02-30'), 'INVALID_REQUEST'), (self.task_req(deadline='2027-01'), 'INVALID_REQUEST'),
                          (self.task_req(excerptId='excerpt_404'), 'EXCERPT_NOT_FOUND'),
                          (self.task_req(confirmed=False), 'INVALID_REQUEST'),
                          ({k: v for k, v in self.task_req().items() if k != 'owner'}, 'INVALID_REQUEST')):
            self.reject('add-excerpt-task', bad, code)
        self.assertEqual(len(self.data()['任务']), 1)
        data = self.data()
        data['案件基本信息']['生命周期状态'] = '已结案'
        self.save(data)
        self.reject('add-excerpt-task', self.task_req(), 'CASE_CLOSED')

    def test_set_fields_cannot_write_facts_and_old_volume_validates(self):
        self.assertNotIn('事实主张', self.data())
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), '--root', str(self.root), 'validate', self.case_id],
                           capture_output=True, text=True, timeout=20)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        before = self.ledger.read_bytes()
        for payload in ({"事实主张": []}, {"事实主张": [{"id": "fact_001", "主张": "x", "关联摘录": [], "关联历史": [],
                                                     "source": "user", "创建日期": "2026-12-23",
                                                     "导入来源": {"key": "a" * 64, "fingerprint": "b" * 64}}]}):
            p = subprocess.run([sys.executable, '-B', str(SCRIPT), '--root', str(self.root), 'set-fields',
                                self.case_id, json.dumps(payload, ensure_ascii=False), '--actor', 'user'],
                               capture_output=True, text=True, timeout=20)
            self.assertNotEqual(p.returncode, 0)
            self.assertEqual(self.ledger.read_bytes(), before)

    def test_validate_facts_reports_broken_rows(self):
        self.two_excerpts()
        good = {'id': 'fact_001', '主张': 'x', '关联摘录': ['excerpt_001'],
                '关联历史': [{'key': 'c' * 64, 'excerptId': 'excerpt_001', '日期': '2026-12-23'}],
                'source': 'user', '创建日期': '2026-12-23', '导入来源': {'key': 'a' * 64, 'fingerprint': 'b' * 64}}
        variants = ['bad', [good, good], [dict(good, id='x1')], [dict(good, 主张=' ')], [dict(good, 关联摘录=['excerpt_001', 'excerpt_001'])],
                    [dict(good, 关联摘录=['task_001'])], [dict(good, 关联摘录=['excerpt_002'])],
                    [dict(good, 关联历史=[])], [dict(good, 关联历史=[{'key': 'c' * 64, 'excerptId': 'excerpt_002', '日期': '2026-12-23'}])],
                    [dict(good, 关联历史=[dict(good['关联历史'][0], key='short')])],
                    [dict(good, source='bogus')], [dict(good, 导入来源={'key': 'a' * 64})],
                    [dict(good, 创建日期='2026年12月23日')], ['row'],
                    [dict(good, id='fact_002'), dict(good, id='fact_003')]]
        for rows in variants:
            data = self.data()
            data['事实主张'] = rows
            self.assertTrue(store.validate_data(data, self.case_id)[0], rows)
        data = self.data()
        data['事实主张'] = [good]
        self.assertEqual(store.validate_data(data, self.case_id)[0], [])
        self.assertEqual(store._base_v4('260101', '260101 合成案', None)['事实主张'], [])

    def test_fingerprint_ignores_excerpt_order(self):
        self.two_excerpts()
        first = self.call('save-fact', self.fact_req())
        raw = self.ledger.read_bytes()
        reordered = self.fact_req(excerpts=['excerpt_002', 'excerpt_001'])
        self.assertEqual(self.call('save-fact', reordered),
                         {'status': 'existing', 'factId': 'fact_001', 'contentRevision': first['contentRevision'], 'viewsSynced': True})
        self.assertEqual(self.ledger.read_bytes(), raw)
        self.reject('save-fact', self.fact_req(factKey='e' * 64, excerpts=['excerpt_002', 'excerpt_001']), 'DUPLICATE_CANDIDATE')
        self.assertEqual(self.data()['事实主张'][0]['关联摘录'], ['excerpt_001', 'excerpt_002'])
        errs = []
        store.validate_facts(self.data(), errs)
        self.assertEqual(errs, [])

    def test_reordered_links_do_not_freeze_the_ledger(self):
        self.two_excerpts()
        self.call('save-fact', self.fact_req())
        data = self.data()
        data['事实主张'][0]['关联摘录'] = ['excerpt_002', 'excerpt_001']
        self.save(data)
        self.assertEqual(store.validate_data(data, self.case_id)[0], [])
        self.assertEqual(self.call('save-fact', self.fact_req(factKey='e' * 64, claim='另一条主张', excerpts=['excerpt_001']))['status'], 'created')

    def test_dangling_reference_warns_without_blocking(self):
        self.two_excerpts()
        self.call('save-fact', self.fact_req())
        data = self.data()
        data['事实主张'][0]['关联摘录'] = ['excerpt_999']
        data['事实主张'][0]['关联历史'] = [{'key': 'c' * 64, 'excerptId': 'excerpt_999', '日期': '2026-12-23'}]
        self.save(data)
        errors, warns = store.validate_data(self.data(), self.case_id)
        self.assertEqual(errors, [])
        self.assertTrue(any('不存在的摘录' in warn for warn in warns), warns)
        self.assertEqual(self.call('save-fact', self.fact_req(factKey='e' * 64, claim='另一条主张', excerpts=['excerpt_001']))['status'], 'created')

    def test_add_excerpt_task_missing_original_and_no_task_version(self):
        self.two_excerpts()
        self.f.f.basis_file.unlink()
        self.reject('add-excerpt-task', self.task_req(), 'SOURCE_CHANGED')
        self.f.f.basis_file.write_bytes(self.f.f.basis_bytes)
        result = self.call('add-excerpt-task', self.task_req())
        task = self.data()['任务'][1]
        self.assertEqual(task['id'], result['taskId'])
        self.assertNotIn('任务版本', task)

    def test_concurrent_same_revision_admits_exactly_one(self):
        self.two_excerpts()
        requests = [self.fact_req(factKey=char * 64, claim=f'合成主张 {index}')
                    for index, char in enumerate('12345678', start=30)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda req: self.call('save-fact', req), requests))
        self.assertEqual(sorted(r.get('status', r.get('code')) for r in results), ['REVISION_CONFLICT'] * 7 + ['created'])
        self.assertEqual([row['id'] for row in self.data()['事实主张']], ['fact_001'])


if __name__ == '__main__':
    unittest.main()
