#!/usr/bin/env python3
import concurrent.futures
import copy
import importlib.util
import json
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch
import yaml
import test_case_store_change_hearing as fixture_module

SCRIPT = fixture_module.SCRIPT
spec = importlib.util.spec_from_file_location('case_store_adjust', SCRIPT)
store = importlib.util.module_from_spec(spec)
spec.loader.exec_module(store)

class AdjustmentTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture_module.ChangeHearingTests(methodName='runTest')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def save(self, data):
        self.f.ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')

    def req(self, **kw):
        task = self.f.data()['任务'][0]
        return {**dict(directory=self.f.case.name, expectedRevision=self.f.revision(), taskId=task['id'],
                       taskFingerprint=store.hearing_task_fingerprint(task), adjustmentKey='a'*64,
                       fields={'deadline': '2027-01-02'}, note='', hearingReview=None, confirmed=True), **kw}

    def call(self, req):
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), 'update-task-details', '--root', str(self.f.root)],
                           input=json.dumps(req, ensure_ascii=False), text=True, capture_output=True, timeout=20)
        self.assertEqual(p.stderr if p.returncode == 0 else p.stdout, '')
        return json.loads(p.stdout if p.returncode == 0 else p.stderr)

    def reject(self, req, code):
        before = self.f.ledger.read_bytes()
        self.assertEqual(self.call(req), {'code': code})
        self.assertEqual(self.f.ledger.read_bytes(), before)

    def review(self, key='1'*64, decision='needs-adjustment'):
        task = self.f.data()['任务'][0]
        req = dict(directory=self.f.case.name, expectedRevision=self.f.revision(), changeKey='d'*64,
                   taskId=task['id'], taskFingerprint=store.hearing_task_fingerprint(task), reviewKey=key,
                   decision=decision, note='复核', confirmed=True)
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), 'review-hearing-task', '--root', str(self.f.root)],
                           input=json.dumps(req, ensure_ascii=False), text=True, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, 0, p.stderr)
        return {'changeKey':'d'*64, 'reviewKey':key}

    def test_single_fields_clear_and_legacy_month(self):
        data = self.f.data()
        data['任务'][0]['截止日期'] = '2026-12'
        self.save(data)
        before = self.f.data()
        req = self.req(fields={'owner':'新负责人'})
        result = self.call(req)
        self.assertEqual(result['status'], 'changed')
        task = self.f.data()['任务'][0]
        self.assertEqual(task['截止日期'], '2026-12')
        self.assertEqual(task['负责人'], '新负责人')
        entry = task['调整历史'][0]
        self.assertEqual(entry['previous'], {'deadline':'2026-12', 'owner':'杨律师'})
        self.assertEqual(entry['next'], {'deadline':'2026-12', 'owner':'新负责人'})
        self.assertEqual(result['resultingFingerprint'], store.hearing_task_fingerprint(task))
        for section in ('法定期限','案件时间线','开庭与听证'):
            self.assertEqual(before[section], self.f.data()[section])
        out = self.call(self.req(fields={'deadline':None}, adjustmentKey='b'*64))
        self.assertEqual(out['status'], 'changed')
        out = self.call(self.req(fields={'owner':None}, adjustmentKey='c'*64))
        self.assertEqual(out['status'], 'changed')
        self.assertIsNone(self.f.data()['任务'][0]['负责人'])
        self.assertIsNone(self.f.data()['任务'][0]['截止日期'])
        self.assertEqual(self.f.data()['任务'][0]['状态'], 'todo')
        out = self.call(self.req(fields={'deadline':'2027-02-28'}, adjustmentKey='d'*64))
        self.assertEqual(out['status'], 'changed')

    def test_invalid_noop_and_state(self):
        for fields in ({}, {'status':'done'}, {'deadline':'2027-02-29'}, {'deadline':'2027-2-01'},
                       {'owner':''}, {'owner':' x'}, {'owner':'a\u007fb'}, {'owner':'x'*81}, {'deadline':'2026-12-21'}):
            self.reject(self.req(fields=fields), 'INVALID_REQUEST')
        for kw in ({'confirmed':False}, {'note':'x'*501}, {'taskFingerprint':'f'}, {'hearingReview':{}}, {'extra':1}):
            self.reject(self.req(**kw), 'INVALID_REQUEST')
        self.reject(self.req(taskId='absent'), 'TASK_NOT_FOUND')
        self.reject(self.req(expectedRevision='0'*64), 'REVISION_CONFLICT')
        self.reject(self.req(taskFingerprint='0'*64), 'REVISION_CONFLICT')
        data = self.f.data(); data['任务'][0]['状态'] = 'done'; self.save(data)
        self.reject(self.req(), 'TASK_NOT_WRITABLE')
        data['任务'][0]['状态'] = 'todo'; data['任务'].append(copy.deepcopy(data['任务'][0])); self.save(data)
        self.reject(self.req(), 'TASK_NOT_WRITABLE')
        data['任务'].pop(); data['案件基本信息']['生命周期状态'] = '已结案'; self.save(data)
        self.reject(self.req(), 'CASE_CLOSED')

    def test_idempotent_retry_conflicts_and_view_recovery(self):
        view = self.f.ledger.with_name('案件视图.md'); view.write_text('旧', encoding='utf-8')
        req = self.req()
        with patch.object(store, 'render_md', side_effect=OSError('synthetic')):
            result = store.import_update_task_details(self.f.root, req)
        self.assertEqual(result['status'], 'changed'); self.assertFalse(result['viewsSynced'])
        raw = self.f.ledger.read_bytes()
        retry = self.call(req)
        self.assertEqual(retry['status'], 'existing'); self.assertTrue(retry['viewsSynced'])
        self.assertEqual(raw, self.f.ledger.read_bytes())
        for change in ({'taskId':'other'}, {'fields':{'owner':'B'}}, {'note':'other'},
                       {'taskFingerprint':'b'*64}, {'hearingReview':{'changeKey':'b'*64,'reviewKey':'c'*64}}):
            self.reject({**req, **change}, 'IMPORT_CONFLICT')
        view.unlink(); outside = self.f.root/'outside'; outside.write_text('safe'); view.symlink_to(outside)
        self.assertFalse(self.call(req)['viewsSynced']); self.assertEqual(outside.read_text(), 'safe')

    def test_concurrent_cas(self):
        reqs = [self.req(adjustmentKey=k*64) for k in ('b','c')]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.call, reqs))
        self.assertEqual(sum(r.get('status') == 'changed' for r in results), 1)
        self.assertEqual(sum(r.get('code') == 'REVISION_CONFLICT' for r in results), 1)

    def test_hearing_review_latest_and_fingerprint(self):
        self.f.call(self.f.request(basis=None))
        relation = self.review()
        req = self.req(hearingReview=relation)
        self.assertEqual(self.call(req)['status'], 'changed')
        self.assertEqual(self.call(req)['status'], 'existing')
        self.reject(self.req(adjustmentKey='b'*64, hearingReview=relation, fields={'owner':'B'}), 'HEARING_NOT_WRITABLE')
        rel2 = self.review(key='2'*64)
        self.review(key='3'*64, decision='keep')
        self.reject(self.req(adjustmentKey='b'*64, hearingReview=rel2, fields={'owner':'B'}), 'HEARING_NOT_WRITABLE')
        self.f.call(self.f.request(action='cancel', locator='2026-12-29|开庭|2', hearing={}, basis=None, key='e'*64))
        self.reject(self.req(adjustmentKey='b'*64, hearingReview=relation, fields={'owner':'B'}), 'HEARING_NOT_WRITABLE')

    def test_legacy_status_and_set_fields_return_to_previous_values_do_not_revive_review(self):
        self.f.call(self.f.request(basis=None))
        relation = self.review()
        old = self.req()
        task_id = old['taskId']
        for status in ('in_progress', 'todo'):
            process = subprocess.run([sys.executable, '-B', str(SCRIPT), '--root', str(self.f.root),
                'set-status', self.f.case_id, task_id, status, '--actor', 'user'], capture_output=True, text=True, timeout=20)
            self.assertEqual(process.returncode, 0, process.stderr)
        self.assertNotEqual(self.req()['taskFingerprint'], old['taskFingerprint'])
        self.reject(self.req(hearingReview=relation), 'HEARING_NOT_WRITABLE')
        relation = self.review(key='2'*64)
        before = self.req()
        original = self.f.data()['任务'][0]['负责人']
        for owner in ('临时承办', original):
            data = self.f.data()
            data['任务'][0]['负责人'] = owner
            payload = json.dumps({'任务': data['任务']}, ensure_ascii=False, default=str)
            process = subprocess.run([sys.executable, '-B', str(SCRIPT), '--root', str(self.f.root),
                'set-fields', self.f.case_id, payload, '--actor', 'user'], capture_output=True, text=True, timeout=20)
            self.assertEqual(process.returncode, 0, process.stderr)
        self.assertNotEqual(self.req()['taskFingerprint'], before['taskFingerprint'])
        self.reject(self.req(hearingReview=relation), 'HEARING_NOT_WRITABLE')

    def test_duplicate_adjustment_sequence_refuses_new_write(self):
        self.assertEqual(self.call(self.req())['status'], 'changed')
        data = self.f.data()
        data['任务'][0]['调整历史'].append(copy.deepcopy(data['任务'][0]['调整历史'][0]))
        self.save(data)
        self.reject(self.req(adjustmentKey='b'*64, fields={'owner':'B'}), 'LEDGER_INVALID')

    def test_restored_fields_cannot_reactivate_prior_hearing_review(self):
        self.f.call(self.f.request(basis=None))
        relation = self.review()
        original = self.f.data()['任务'][0]['截止日期']
        original = original.isoformat() if hasattr(original, 'isoformat') else original
        first = self.req(hearingReview=relation, fields={'deadline':'2027-01-02'})
        self.assertEqual(self.call(first)['status'], 'changed')
        self.assertEqual(self.call(self.req(adjustmentKey='b'*64, fields={'deadline':original}))['status'], 'changed')
        self.assertNotEqual(self.req()['taskFingerprint'], first['taskFingerprint'])
        self.reject(self.req(adjustmentKey='c'*64, hearingReview=relation, fields={'owner':'B'}), 'HEARING_NOT_WRITABLE')
        latest = self.review(key='2'*64)
        record = self.f.data()['开庭与听证'][2]['变更历史'][-1]['taskReviews'][-1]
        self.assertEqual(record['taskAdjustmentKey'], 'b'*64)
        self.assertEqual(self.call(self.req(adjustmentKey='c'*64, hearingReview=latest, fields={'owner':'B'}))['status'], 'changed')
        self.assertEqual(self.call(first)['status'], 'existing')

    def test_two_cases_and_set_fields_protection(self):
        other = self.f.root/'261208-B 合成二案'
        shutil.copytree(self.f.case, other)
        ledger = other/'00 - 📅 日程管理/case.yaml'
        data = yaml.safe_load(ledger.read_text()); data['meta']['案件短码']='261208-B'
        ledger.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False))
        raw = ledger.read_bytes()
        self.assertEqual(self.call(self.req())['status'], 'changed')
        self.assertEqual(raw, ledger.read_bytes())
        task = self.f.data()['任务'][0]
        result = subprocess.run([sys.executable, '-B', str(SCRIPT), '--root', str(self.f.root), 'set-fields',
                                 self.f.case_id, json.dumps({'任务':[task]}, ensure_ascii=False), '--actor','user'],
                                text=True, capture_output=True, timeout=20)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.f.data()['任务'][0]['调整历史'][0]['adjustmentKey'], 'a'*64)
        result = subprocess.run([sys.executable, '-B', str(SCRIPT), '--root', str(self.f.root), 'set-status',
                                 self.f.case_id, task['id'], 'in_progress', '--actor','user'], text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.f.data()['任务'][0]['调整历史'][0]['adjustmentKey'], 'a'*64)

    def test_same_key_concurrent_and_later_completion(self):
        req = self.req()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.call, [req, req]))
        self.assertEqual(sorted(r['status'] for r in results), ['changed', 'existing'])
        self.assertEqual(len(self.f.data()['任务'][0]['调整历史']), 1)
        complete = {'directory':self.f.case.name, 'expectedRevision':self.f.revision(), 'taskId':req['taskId'], 'confirmed':True}
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), 'complete-task', '--root', str(self.f.root)],
                           input=json.dumps(complete, ensure_ascii=False), text=True, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.f.data()['任务'][0]['状态'], 'done')
        self.assertEqual(self.f.data()['任务'][0]['调整历史'][0]['adjustmentKey'], req['adjustmentKey'])
        self.assertEqual(self.call(req)['status'], 'existing')

    def test_review_duplicate_key_and_cancellation(self):
        self.f.call(self.f.request(basis=None))
        rel = self.review()
        data = self.f.data()
        entry = data['开庭与听证'][2]['变更历史'][-1]
        entry['taskReviews'].append(copy.deepcopy(entry['taskReviews'][0]))
        self.save(data)
        self.reject(self.req(hearingReview=rel), 'IMPORT_CONFLICT')
        entry['taskReviews'].pop(); self.save(data)
        self.f.call(self.f.request(action='cancel', locator='2026-12-29|开庭|2', hearing={}, basis=None, key='e'*64))
        task = self.f.data()['任务'][0]
        review = dict(directory=self.f.case.name, expectedRevision=self.f.revision(), changeKey='e'*64,
                      taskId=task['id'], taskFingerprint=store.hearing_task_fingerprint(task), reviewKey='4'*64,
                      decision='needs-adjustment', note='复核', confirmed=True)
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), 'review-hearing-task', '--root', str(self.f.root)],
                           input=json.dumps(review, ensure_ascii=False), text=True, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.call(self.req(hearingReview={'changeKey':'e'*64, 'reviewKey':'4'*64}))['status'], 'changed')

    def test_preserve_other_row_missing_fields_and_bad_history(self):
        data = self.f.data()
        del data['任务'][0]['负责人']
        data['任务'].append({**data['任务'][0], 'id':'other', '名称':'另一待办'})
        self.save(data)
        other = copy.deepcopy(self.f.data()['任务'][1])
        self.assertEqual(self.call(self.req())['status'], 'changed')
        task, second = self.f.data()['任务']
        self.assertNotIn('负责人', task)
        self.assertEqual(task['调整历史'][0]['previous']['owner'], None)
        self.assertEqual(second, other)
        data = self.f.data(); data['任务'][1]['调整历史'] = 'bad'; self.save(data)
        self.reject(self.req(adjustmentKey='b'*64, fields={'owner':'新负责人'}), 'LEDGER_INVALID')

    def test_malformed_input_never_writes(self):
        before = self.f.ledger.read_bytes()
        for raw in ('{', '{"directory":"a","directory":"b"}', 'x'*65537):
            p = subprocess.run([sys.executable, '-B', str(SCRIPT), 'update-task-details', '--root', str(self.f.root)],
                               input=raw, text=True, capture_output=True, timeout=20)
            self.assertEqual(p.returncode, 1)
            self.assertEqual(json.loads(p.stderr), {'code':'INVALID_REQUEST'})
            self.assertEqual(before, self.f.ledger.read_bytes())


if __name__ == '__main__':
    unittest.main()
