"""只用合成响应检查认领提示，离线运行，不启动服务或读写转录文件。"""

import importlib.util
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import ModuleType
from unittest.mock import patch


script = Path(__file__).resolve().parents[1] / "scripts" / "auto_transcribe.py"
spec = importlib.util.spec_from_file_location("auto_transcribe", script)
cli = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, requests=ModuleType("requests")):
    spec.loader.exec_module(cli)

VECTOR = [1.0] + [0.0] * 191


def hints(statuses, embeddings):
    result = {
        "speaker_states": {label: {"status": state} for label, state in statuses.items()},
        "speaker_embeddings": embeddings,
    }
    return "\n".join(cli.claim_hint(result, "offline"))


class ClaimHintTests(unittest.TestCase):
    def test_mixed_labels(self):
        text = hints({"S01": "unknown", "S02": "insufficient_audio",
                      "S03": "extraction_failed"}, {"S01": VECTOR})
        self.assertEqual(text.count("speaker_registry.py claim"), 1)
        self.assertIn("--label S01 --server offline", text)
        self.assertRegex(text, r"S01.*认领")
        self.assertRegex(text, r"S02.*仅.*本稿")
        self.assertRegex(text, r"S03.*重试")
        self.assertIn("同意长期注册", text)
        self.assertNotIn(json.dumps(VECTOR), text)

    def test_failure_only(self):
        text = hints({"S01": "extraction_failed"}, {})
        self.assertIn("重试", text)
        self.assertNotRegex(text, r"认领|注册|claim")

    def test_ineligible_status_even_with_vector(self):
        for state in ("insufficient_audio", "extraction_failed", "matched", "disabled"):
            with self.subTest(state=state):
                text = hints({"S01": state}, {"S01": VECTOR})
                self.assertNotRegex(text, r"认领|注册|claim")
                if state in ("matched", "disabled"):
                    self.assertEqual(text, "")

    def test_missing_or_empty_own_vector(self):
        for embeddings in ({"S02": VECTOR}, {"S01": []}, {"S01": None}, {"S01": "bad"}):
            with self.subTest(labels=list(embeddings)):
                text = hints({"S01": "unknown"}, embeddings)
                self.assertIn("S01", text)
                self.assertNotRegex(text, r"认领|注册|claim")

    def test_only_unknown_with_own_vector(self):
        text = hints({"S01": "unknown", "S02": "unknown", "S03": "unknown"},
                     {"S01": VECTOR, "S03": VECTOR})
        self.assertEqual(text.count("speaker_registry.py claim"), 2)
        self.assertIn("--label S01 ", text)
        self.assertIn("--label S03 ", text)
        self.assertNotIn("--label S02 ", text)

    def test_no_states(self):
        self.assertEqual(cli.claim_hint({}, "offline"), [])
        self.assertEqual(hints({}, {"S01": VECTOR}), "")

    def render_cli(self, result, *options):
        argv = ["auto_transcribe.py", "synthetic.txt", "--no-slides", "--no-summary",
                "--api", "offline", *options]
        output = io.StringIO()
        with patch.object(sys, "argv", argv), patch.object(cli, "_JSON_MODE", [False]), \
             patch.object(cli, "check_server", return_value=True), \
             patch.object(cli, "start_server", side_effect=AssertionError), \
             patch.object(cli, "transcribe", return_value=result), redirect_stdout(output):
            cli.main()
        return output.getvalue()

    def test_human_mode_does_not_offer_failed_label(self):
        result = {"speaker_states": {"S01": {"status": "extraction_failed"},
                                     "S02": {"status": "unknown"}},
                  "speaker_embeddings": {"S01": VECTOR, "S02": VECTOR}}
        text = self.render_cli(result)
        self.assertRegex(text, r"S01.*重试")
        self.assertEqual(text.count("speaker_registry.py claim"), 1)
        self.assertIn("--label S02 --server offline", text)
        self.assertNotIn(json.dumps(VECTOR), text)

    def test_json_mode_keeps_response_without_hints(self):
        result = {"speaker_states": {"S01": {"status": "unknown"}},
                  "speaker_embeddings": {"S01": VECTOR}}
        self.assertEqual(json.loads(self.render_cli(result, "--json")), result)


if __name__ == "__main__":
    unittest.main()
