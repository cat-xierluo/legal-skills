import contextlib
import hashlib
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

    def test_model_equal_to_configured_credential_is_rejected(self):
        """模型取值等于已配置凭据（含等价格式）时拒绝发送，且零请求。"""
        secret = 'ProxyKey-ZZ1299'
        for env_name in ('OPENAI_API_KEY', 'GITHUB_PAT', 'MY_SERVICE_TOKEN'):
            # 等价格式：原值、大小写变体、首尾空白（读取时已 strip）
            for model in (secret, secret.lower(), secret.upper(), ' ' + secret, secret + '\n'):
                env = {'OPENAI_API_KEY': 'fake', env_name: secret, 'STAR_SUMMARY_MODEL': model}
                result, call, _, output = self.run_summary(env, self.response('ok'))
                call.assert_not_called()
                self.assertIn('basic', result)
                self.assertNotIn('ok', result)
                self.assertIn('AI 摘要失败', output)
                self.assertIn('凭据', output)
                # 日志既不回显凭据，也不泄露其短哈希
                self.assertNotIn(secret, output)
                self.assertNotIn(secret.lower(), output)
                self.assertNotIn(hashlib.sha256(secret.encode('ascii')).hexdigest()[:12], output)
            # 带引号的等价格式格式非法，同样零请求
            for model in ('"' + secret + '"', "'" + secret + "'"):
                env = {'OPENAI_API_KEY': 'fake', env_name: secret, 'STAR_SUMMARY_MODEL': model}
                result, call, _, output = self.run_summary(env, self.response('ok'))
                call.assert_not_called()
                self.assertIn('basic', result)
                self.assertNotIn(secret, output)

    def test_model_equal_to_tracker_github_token_is_rejected(self):
        """实例自身配置的 GitHub 凭据同样参与等值拒绝。"""
        secret = 'ghp_ExampleToken123'
        client = Mock()
        instance = tracker.StarTracker.__new__(tracker.StarTracker)
        instance._client = None
        instance._use_ai = False
        instance.github_token = secret
        output = io.StringIO()
        env = {'OPENAI_API_KEY': 'fake', 'STAR_SUMMARY_MODEL': secret}
        with patch.dict(os.environ, env, clear=True), patch.object(tracker, 'HAS_OPENAI', True), \
                patch.object(tracker, 'OpenAI', return_value=client), contextlib.redirect_stdout(output):
            result = instance.summarize_with_ai(INFO, 'synthetic readme')
        client.chat.completions.create.assert_not_called()
        self.assertIn('basic', result)
        self.assertNotIn(secret, output.getvalue())

    def test_non_credential_env_value_is_not_treated_as_credential(self):
        """非凭据语义的同名环境变量不参与等值拒绝（边界：只比对密钥类变量）。"""
        env = {'OPENAI_API_KEY': 'fake', 'HOME': 'plainmodel', 'STAR_SUMMARY_MODEL': 'plainmodel'}
        result, call, _, _ = self.run_summary(env, self.response('ok'))
        call.assert_called_once()
        self.assertEqual(result, 'ok')

    def test_success_and_fallback_logs_do_not_echo_credentials(self):
        """模拟客户端成功与降级两条路径的日志都不回显密钥。"""
        secret = 'sk-LiveSecret000111'
        env = {'OPENAI_API_KEY': secret, 'STAR_SUMMARY_MODEL': 'other-model'}
        result, call, _, output = self.run_summary(env, self.response('  摘要正文  '))
        self.assertEqual(result, '摘要正文')
        call.assert_called_once()
        self.assertNotIn(secret, output)

        env = {'OPENAI_API_KEY': secret, 'STAR_SUMMARY_MODEL': 'other-model'}
        result, call, _, output = self.run_summary(env, None, RuntimeError('boom ' + secret))
        self.assertIn('basic', result)
        self.assertNotIn(secret, output)
        self.assertNotIn('boom', output)

    def test_default_model_and_params_are_documented_as_unverified(self):
        """默认模型与参数组合只做离线断言，文档须显式标注未在目标服务验证。"""
        self.assertEqual(tracker.DEFAULT_SUMMARY_MODEL, 'gpt-6-luna')
        self.assertEqual(tracker.DEFAULT_MAX_COMPLETION_TOKENS, 1024)
        skill_doc = (Path(__file__).resolve().parents[1] / 'SKILL.md').read_text(encoding='utf-8')
        self.assertIn('NOT_VERIFIED', skill_doc)
        self.assertIn('gpt-6-luna', skill_doc)

if __name__ == '__main__': unittest.main()
