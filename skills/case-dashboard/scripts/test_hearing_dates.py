"""Synthetic regression tests; no calendar, network or real case data."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import dashboard_server as server


class HearingAndDateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        context = patch.multiple(server, ROOT=self.root, _CASE_CACHE=None,
                                 _CACHE_TS=0, _CACHE_DAY=None)
        context.start()
        self.addCleanup(context.stop)
        self.case_dir = self.root / '260101 合成卷'
        self.path = self.case_dir / '00 - 📅 日程管理' / 'case.yaml'
        self.path.parent.mkdir(parents=True)

    def write(self, text):
        self.path.write_text(text, encoding='utf-8')
        server.get_all_cases(force=True)

    def request(self, path):
        handler = server.Handler.__new__(server.Handler)
        handler.path = path
        handler._send = Mock()
        handler.do_GET()
        handler._send.assert_called_once()
        return handler._send.call_args.args

    def test_runtime_error_does_not_return_empty_focus(self):
        self.path.write_text('meta: {}\n', encoding='utf-8')
        with patch.object(server.yaml, 'safe_load', side_effect=AttributeError('private detail')):
            for endpoint in ('/api/v1/focus', '/api/v1/cases', '/api/v1/case/260101'):
                status, body = self.request(endpoint)
                self.assertEqual(status, 503)
                self.assertIn('PyYAML', body['error'])
                self.assertNotIn('private detail', body['error'])
        self.assertIsNone(server._CASE_CACHE)
        self.assertEqual(self.request('/api/v1/cases')[0], 200)
        self.assertEqual(len(server.get_all_cases()), 1)

    def test_broken_yaml_never_silently_excludes_one_case(self):
        self.write('meta: {}\n')
        second = self.root / '260102 另一卷' / self.path.parent.name / self.path.name
        second.parent.mkdir(parents=True)
        second.write_text('meta: [confidential\n', encoding='utf-8')
        server.invalidate_case_cache()
        status, data = self.request('/api/v1/focus')
        self.assertEqual(status, 422)
        self.assertIn('260102', data['error'])
        self.assertNotIn('confidential', data['error'])
        self.assertIsNone(server._CASE_CACHE)
        second.write_text('meta: {}\n', encoding='utf-8')
        self.assertEqual(len(server.get_all_cases()), 2)

    def test_index_failure_stops_before_calendar_or_server(self):
        self.path.write_text('meta: {}\n', encoding='utf-8')
        with patch.object(server, 'load_case', side_effect=RuntimeError('private detail')), \
             patch.object(server, 'find_case_store', return_value=None), \
             patch.object(server.sys, 'argv', ['dashboard', '--root', str(self.root)]), \
             patch.object(server.sys, 'stderr') as errors, \
             patch.object(server.threading, 'Thread') as thread, \
             patch.object(server, 'ThreadingHTTPServer') as http:
            with self.assertRaises(SystemExit) as caught:
                server.main()
            self.assertEqual(caught.exception.code, 1)
            self.assertIn('260101', str(errors.write.call_args_list))
            self.assertNotIn('private detail', str(errors.write.call_args_list))
            thread.assert_not_called()
            http.assert_not_called()

    def test_hearing_status_views_and_history(self):
        day = (dt.date.today() + dt.timedelta(days=3)).isoformat()
        self.write(f'''meta: {{模板版本: "4.0", 案件短码: "260101"}}
开庭与听证:
  - 日期: {day}
    类型: 开庭
    事项: 改期后
    状态: todo
    来源文件: 新通知.pdf
    变更历史:
      - action: reschedule
        previous: {{日期: 2026-01-01, 来源文件: 原通知.pdf}}
  - {{日期: {day}, 类型: 开庭, 事项: 另排, 状态: todo}}
  - {{日期: {day}, 类型: 开庭, 事项: 取消, 状态: cancelled}}
  - {{日期: {day}, 类型: 开庭, 事项: 已进行, 状态: done}}
''')
        self.assertEqual([h['subject'] for h in server.build_focus()['hearings_upcoming']], ['改期后', '另排'])
        self.assertEqual(server.build_cases()[0]['next_hearing']['status'], 'todo')
        detail = server.build_case('260101')
        self.assertEqual(detail['hearings'][0]['history'][0]['previous']['来源文件'], '原通知.pdf')
        with patch.object(server, 'fetch_apple_events', return_value=([], None, False)):
            events = server.build_calendar()['days'][day]
        self.assertEqual([e['status'] for e in events], ['todo', 'todo', 'cancelled', 'done'])
        self.assertEqual(next(e for e in events if e['status'] == 'cancelled')['date'], day)

    def test_midnight_cache_and_boundaries_across_all_views(self):
        date_cls = dt.date
        class Clock(date_cls):
            current = date_cls(2026, 12, 29)
            @classmethod
            def today(cls):
                return cls.current
        self.path.write_text('''meta: {模板版本: "4.0", 案件短码: "260101"}
法定期限:
  - {名称: 期限, 截止日期: "2027-01-06", 状态: todo}
''', encoding='utf-8')
        with patch.object(server.datetime, 'date', Clock), patch.object(server, 'fetch_apple_events', return_value=([], None, False)):
            for day, remaining, level in [(date_cls(2026,12,29), 8, 'yellow'),
                                           (date_cls(2026,12,30), 7, 'red'),
                                           (date_cls(2027,1,6), 0, 'red'),
                                           (date_cls(2027,1,7), -1, 'red')]:
                Clock.current = day
                overview = server.build_overview()
                deadline = overview['deadlines'][0]
                self.assertEqual((overview['today'], deadline['days_left'], deadline['level']), (day.isoformat(), remaining, level))
                self.assertEqual(server.build_cases()[0]['nearest_deadline']['days_left'], remaining)
                self.assertEqual(server.build_case('260101')['deadlines'][0]['days_left'], remaining)
                self.assertEqual(server.build_calendar()['days']['2027-01-06'][0]['days_left'], remaining)
                self.assertEqual(bool(server.build_focus()['red_deadlines']), level == 'red')

    def test_write_receipt_survives_invalid_unrelated_ledger(self):
        self.path.write_text('meta: {模板版本: "4.0", 案件短码: "260101"}\n法定期限: [{截止日期: "2026-02-30"}]\n', encoding='utf-8')
        handler = server.Handler.__new__(server.Handler)
        handler.path = '/api/v1/task/toggle'
        handler._read_body = lambda: {'case_id': '260102', 'source_ref': {'kind': 'case_store'}, 'target_status': 'done'}
        handler._send = Mock()
        with patch.object(server, 'toggle_task', return_value=(True, 'ok')):
            handler.do_POST()
        self.assertEqual(handler._send.call_args.args[0], 200)
        self.assertTrue(handler._send.call_args.args[1]['ok'])

    def test_quoted_and_plain_dates_json_and_invalid_error(self):
        template = '''meta: {{模板版本: "4.0", 案件短码: "260101"}}
法定期限: [{{名称: 期限, 截止日期: {value}, 状态: todo}}]
开庭与听证: [{{日期: {value}, 状态: todo, 事项: 测试}}]
审级记录: [{{立案日期: {value}}}]
'''
        day = (dt.date.today() + dt.timedelta(days=3)).isoformat()
        values = []
        for value in (day, f'"{day}"'):
            self.write(template.format(value=value))
            status, case = self.request('/api/v1/case/260101')
            self.assertEqual(status, 200)
            json.dumps(case, ensure_ascii=False)
            values.append((case['deadlines'], case['hearings'], case['instants']))
        self.assertEqual(values[0], values[1])
        self.path.write_text(template.format(value='"2026-02-30"'), encoding='utf-8')
        server._CASE_CACHE = None
        for endpoint in ('/api/v1/case/260101', '/api/v1/focus', '/api/v1/cases', '/api/v1/overview', '/api/v1/calendar'):
            status, body = self.request(endpoint)
            self.assertEqual(status, 422)
            self.assertIn('有效日期', body['error'])
        self.path.write_text(template.format(value='2026-02-30'), encoding='utf-8')
        self.assertEqual(self.request('/api/v1/case/260101')[0], 422)


if __name__ == '__main__':
    unittest.main()
