import contextlib
import importlib.util
import io
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location('tracker', Path(__file__).resolve().parents[1] / 'scripts' / 'star_tracker.py')
tracker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tracker)
INFO = {'name': 'demo', 'full_name': 'sample/demo', 'description': 'basic', 'language': 'Python'}

class SummaryTest(unittest.TestCase):
    def run_summary(self, env, response=None, failure=None, installed=True):
        client = Mock()
        client.chat.completions.create.side_effect = failure
        client.chat.completions.create.return_value = response
        instance = tracker.StarTracker.__new__(tracker.StarTracker)
        instance._client = None
        instance._use_ai = False
        output = io.StringIO()
        with patch.dict(os.environ, env, clear=True), patch.object(tracker, 'HAS_OPENAI', installed), patch.object(tracker, 'OpenAI', return_value=client) as constructor, contextlib.redirect_stdout(output):
            if not env.get('OPENAI_API_KEY'):
                constructor.side_effect = RuntimeError('synthetic secret')
            result = instance.summarize_with_ai(INFO, 'synthetic readme')
        return result, client.chat.completions.create, constructor, output.getvalue()

    @staticmethod
    def response(content, finish_reason='stop', refusal=None):
        return SimpleNamespace(choices=[SimpleNamespace(finish_reason=finish_reason, message=SimpleNamespace(content=content, refusal=refusal))])

    def test_default_and_blank(self):
        for value in (None, '', '   ', ' gpt-6-luna '):
            env = {'OPENAI_API_KEY': 'fake'}
            if value is not None: env['STAR_SUMMARY_MODEL'] = value
            result, call, _, _ = self.run_summary(env, self.response('  摘要  '))
            self.assertEqual(result, '摘要')
            options = call.call_args.kwargs
            self.assertEqual(options['model'], 'gpt-6-luna')
            self.assertEqual(options['reasoning_effort'], 'none')
            self.assertEqual(options['max_completion_tokens'], 1024)
            self.assertNotIn('temperature', options)
            self.assertIn('synthetic readme', options['messages'][0]['content'])

    def test_override(self):
        result, call, _, _ = self.run_summary({'OPENAI_API_KEY':'fake','STAR_SUMMARY_MODEL':' other-model '}, self.response('ok'))
        self.assertEqual(result, 'ok')
        self.assertEqual(call.call_args.kwargs['model'], 'other-model')
        self.assertNotIn('reasoning_effort', call.call_args.kwargs)

    def test_no_key(self):
        result, call, _, output = self.run_summary({})
        call.assert_not_called()
        self.assertIn('basic', result)
        self.assertNotIn('synthetic secret', output)

    def test_failure_and_invalid_response(self):
        for response, failure in [(None, RuntimeError('sensitive payload')), (self.response(None), None), (self.response('  '), None), (SimpleNamespace(choices=[]), None)]:
            result, _, _, output = self.run_summary({'OPENAI_API_KEY':'fake','STAR_SUMMARY_MODEL':'other-model'}, response, failure)
            self.assertIn('basic', result)
            self.assertIn('AI 摘要失败', output)
            self.assertNotIn('sensitive payload', output)
            self.assertNotIn('other-model', output)

    def test_invalid_config_does_not_leak_or_call(self):
        for model in ('sk-fake-secret', 'model\nsecret', os.fsdecode(b'model-secret\xff')):
            result, call, _, output = self.run_summary({'OPENAI_API_KEY':'fake','STAR_SUMMARY_MODEL':model}, self.response('ok'))
            call.assert_not_called()
            self.assertIn('basic', result)
            self.assertNotIn(model, output)

    def test_incomplete_or_refused_text_falls_back(self):
        for reason, refusal in [('length', None), ('content_filter', None), (None, None), ('tool_calls', None), ('stop', 'synthetic refusal')]:
            result, call, _, output = self.run_summary({'OPENAI_API_KEY':'fake'}, self.response('partial sensitive text', reason, refusal))
            call.assert_called_once()
            self.assertIn('basic', result)
            self.assertNotIn('partial sensitive text', result + output)
            self.assertNotIn('synthetic refusal', output)
            self.assertIn('未正常完成或拒绝回答', output)

if __name__ == '__main__': unittest.main()
