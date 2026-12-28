#!/usr/bin/env python3
import concurrent.futures
import datetime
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

spec = importlib.util.spec_from_file_location('case_store_review', SCRIPT)
store = importlib.util.module_from_spec(spec)
spec.loader.exec_module(store)

class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture_module.ChangeHearingTests(methodName='runTest')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.f = self.fixture
        self.f.call(self.f.request(basis=None))

    def req(self, **changes):
        task = self.f.data()['任务'][0]
        request = dict(directory=self.f.case.name, expectedRevision=self.f.revision(), changeKey='d'*64,
                       taskId=task['id'], taskFingerprint=store.hearing_task_fingerprint(task), reviewKey='1'*64,
                       decision='keep', note='', confirmed=True)
        return {**request, **changes}

    def call(self, request):
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), 'review-hearing-task', '--root', str(self.f.root)],
                           input=json.dumps(request, ensure_ascii=False), text=True, capture_output=True, timeout=20)
        self.assertEqual(p.stderr if p.returncode == 0 else p.stdout, '')
        return json.loads(p.stdout if p.returncode == 0 else p.stderr)

    def reject(self, request, code):
        before = self.f.ledger.read_bytes()
        self.assertEqual(self.call(request), {'code': code})
        self.assertEqual(before, self.f.ledger.read_bytes())

    def save(self, data):
        self.f.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')

    def test_record_retry_conflict_and_other_rows(self):
        before = self.f.data()
        req = self.req()
        out = self.call(req)
        self.assertEqual(out, {'status':'recorded', **{k:req[k] for k in ('changeKey','taskId','taskFingerprint','reviewKey')}, 'contentRevision':self.f.revision(), 'viewsSynced':True})
        after = self.f.data()
        for k in set(before)-{'开庭与听证','同步','更新历史'}:
            self.assertEqual(before[k], after[k])
        self.assertEqual(before['开庭与听证'][:2] + before['开庭与听证'][3:], after['开庭与听证'][:2] + after['开庭与听证'][3:])
        review = after['开庭与听证'][2]['变更历史'][-1]['taskReviews'][0]
        self.assertEqual(review, {**{k:req[k] for k in ('reviewKey','taskId','taskFingerprint','decision','note')}, 'confirmedBy':'user', 'date':store.TODAY.isoformat(), 'previousRevision':req['expectedRevision'], 'taskAdjustmentKey':None})
        saved = self.f.ledger.read_bytes()
        self.assertEqual(self.call(req), {**out, 'status':'existing'})
        self.assertEqual(saved, self.f.ledger.read_bytes())
        self.reject({**req, 'decision':'needs-adjustment', 'note':'调整'}, 'IMPORT_CONFLICT')

    def test_changed_task_allows_new_confirmation_and_old_retry(self):
        req = self.req()
        self.call(req)
        data = self.f.data()
        data['任务'][0]['名称'] = '另一名称'
        self.save(data)
        self.assertEqual(self.call(req)['status'], 'existing')
        self.reject(self.req(reviewKey='2'*64, taskFingerprint=req['taskFingerprint']), 'REVISION_CONFLICT')
        self.assertEqual(self.call(self.req(reviewKey='2'*64, decision='needs-adjustment', note='需要调整'))['status'], 'recorded')
        self.assertEqual(len(self.f.data()['开庭与听证'][2]['变更历史'][-1]['taskReviews']), 2)

    def test_cancel_and_old_change(self):
        moved = self.f.row('2026-12-29|开庭|2')
        result = self.f.call(self.f.request(action='cancel', locator='2026-12-29|开庭|2', hearing={}, basis=None, key='a'*64))
        self.reject(self.req(), 'HEARING_NOT_WRITABLE')
        self.assertEqual(self.call(self.req(changeKey='a'*64))['status'], 'recorded')

    def test_malformed_json_is_invalid_and_never_writes(self):
        before = self.f.ledger.read_bytes()
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), 'review-hearing-task', '--root', str(self.f.root)],
                           input='{', text=True, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stderr), {'code': 'INVALID_REQUEST'})
        self.assertEqual(before, self.f.ledger.read_bytes())

    def test_validation_and_task_conditions(self):
        self.reject(self.req(changeKey='a'*64), 'HEARING_NOT_FOUND')
        self.reject(self.req(taskId='missing'), 'TASK_NOT_FOUND')
        self.reject(self.req(expectedRevision='0'*64), 'REVISION_CONFLICT')
        self.reject(self.req(confirmed=False), 'INVALID_REQUEST')
        self.reject(self.req(decision='needs-adjustment', note=' '), 'INVALID_REQUEST')
        self.reject(self.req(note='x'*501), 'INVALID_REQUEST')
        data = self.f.data()
        data['任务'][0]['状态'] = 'done'
        self.save(data)
        self.reject(self.req(), 'TASK_NOT_WRITABLE')
        data['任务'][0]['状态'] = 'todo'
        data['任务'].append(dict(data['任务'][0]))
        self.save(data)
        self.reject(self.req(), 'TASK_NOT_WRITABLE')

    def test_concurrent_cas(self):
        requests = [self.req(reviewKey=c*64) for c in ('2','3')]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.call, requests))
        self.assertEqual(sum(r.get('status') == 'recorded' for r in results), 1)
        self.assertEqual(sum(r.get('code') == 'REVISION_CONFLICT' for r in results), 1)

    def test_view_failure_and_recovery(self):
        view = self.f.ledger.with_name('案件视图.md')
        view.write_text('旧视图', encoding='utf-8')
        req = self.req()
        with patch.object(store, 'render_md', side_effect=OSError('synthetic')):
            out = store.import_review_hearing_task(self.f.root, req)
        self.assertFalse(out['viewsSynced'])
        saved = self.f.ledger.read_bytes()
        self.assertTrue(self.call(req)['viewsSynced'])
        self.assertEqual(saved, self.f.ledger.read_bytes())

    def test_unrelated_task_and_invalid_history(self):
        data = self.f.data()
        data['任务'].append({**data['任务'][0], 'id': 'other', '名称': '无关联', '状态': 'in_progress'})
        self.save(data)
        fingerprint = store.hearing_task_fingerprint(data['任务'][1])
        self.assertEqual(self.call(self.req(taskId='other', taskFingerprint=fingerprint))['status'], 'recorded')
        data = self.f.data()
        data['开庭与听证'][2]['变更历史'][-1]['taskReviews'] = 'broken'
        self.save(data)
        self.reject(self.req(reviewKey='9'*64), 'LEDGER_INVALID')

    def test_unsafe_view_retry_does_not_touch_outside(self):
        req = self.req()
        self.call(req)
        view = self.f.ledger.with_name('案件视图.md')
        outside = self.f.root / 'outside'
        outside.write_text('protected')
        view.symlink_to(outside)
        before = self.f.ledger.read_bytes()
        receipt = self.call(req)
        self.assertEqual(receipt['status'], 'existing')
        self.assertFalse(receipt['viewsSynced'])
        self.assertEqual(outside.read_text(), 'protected')
        self.assertEqual(before, self.f.ledger.read_bytes())

    def test_javascript_fingerprint_matches(self):
        task = {'id': '甲', '名称': ' x ', '状态': 'todo', '截止日期': '2026-01-02', '负责人': 12,
                '描述': 'é', '优先级': 'high', 'source': 'user', '导入来源': {'key': 'k', 'sha256': 's', 'page': 2}}
        js = """const {createHash}=require('crypto'); let task=JSON.parse(process.argv[1]);
        let src=task['导入来源'] || {}; let fields=['id','名称','状态','截止日期','负责人','关联文件','描述','优先级','source'];
        let values=[...fields.map(k=>task[k]),src.key,src.path,src.fingerprint,src.sha256].map(v=>typeof v==='string'?v:null);
        values.push(Number.isSafeInteger(src.page)&&src.page>0?src.page:null);
        process.stdout.write(createHash('sha256').update(JSON.stringify(values),'utf8').digest('hex'));"""
        result = subprocess.run(['node', '-e', js, json.dumps(task, ensure_ascii=False)], capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout, store.hearing_task_fingerprint(task))
        task['导入来源']['page'] = 2.0
        task['导入来源']['path'] = 'a.pdf'
        task['导入来源']['fingerprint'] = 'source-fingerprint'
        result = subprocess.run(['node', '-e', js, json.dumps(task, ensure_ascii=False)], capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout, store.hearing_task_fingerprint(task))

    def test_fingerprint_canonical_vector(self):
        task = {'id':'甲', '名称':' x ', '状态':'todo', '截止日期':datetime.date(2026,1,2), '负责人':12,
                '关联文件':None, '描述':'é', '优先级':'high', 'source':'user',
                '导入来源':{'key':'k', 'sha256':'s', 'page':2}}
        values = ['甲',' x ','todo','2026-01-02',None,None,'é','high','user','k',None,None,'s',2]
        expected = hashlib.sha256(json.dumps(values, ensure_ascii=False, separators=(',',':')).encode()).hexdigest()
        self.assertEqual(store.hearing_task_fingerprint(task), expected)
        task['导入来源']['path'] = 'a.pdf'
        first = store.hearing_task_fingerprint(task)
        task['导入来源']['path'] = 'b.pdf'
        self.assertNotEqual(first, store.hearing_task_fingerprint(task))
        del task['导入来源']['path']
        task['导入来源']['page'] = 2.0
        self.assertEqual(store.hearing_task_fingerprint(task), expected)
        for invalid in (True, 0, -1, 2.5, float('nan'), float('inf'), 9007199254740992, '2'):
            task['导入来源']['page'] = invalid
            self.assertEqual(store.hearing_task_fingerprint(task), hashlib.sha256(json.dumps(values[:-1]+[None], ensure_ascii=False, separators=(',',':')).encode()).hexdigest())

if __name__ == '__main__':
    unittest.main()
