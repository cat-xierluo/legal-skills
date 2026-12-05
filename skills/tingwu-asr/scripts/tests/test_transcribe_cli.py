"""transcribe.py 的 CLI 合同回归：JSON 输出通道与失败退出码。

云端客户端用离线替身替换，不发起网络请求；音频用最小合法 WAV。
"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

import transcribe  # noqa: E402


class OfflineClient:
    failing = False
    init_fails = False

    def __init__(self, cookie_path=None):
        if self.init_fails:
            raise FileNotFoundError("Cookie 文件不存在: synthetic")

    def generate_put_link(self, path, **params):
        if self.failing:
            raise RuntimeError("synthetic provider unavailable")
        return {"transId": Path(path).stem}

    def upload_to_oss(self, *args):
        return None

    def sync_put_link(self, *args):
        return None

    def transcribe(self, file_path, lang="cn", role_split_num=2, poll_interval=10, poll_timeout=1800):
        print("[1/5] 获取上传凭证（离线替身）...")
        if self.failing:
            raise RuntimeError("synthetic provider unavailable")
        return {
            "trans_id": Path(file_path).stem,
            "task_info": {"status": "completed"},
            "result": self.get_trans_result(Path(file_path).stem),
            "duration": 1,
            "word_count": 6,
        }

    def poll_until_done(self, *args, **kwargs):
        return {"status": "completed"}

    def get_trans_result(self, task):
        return {
            "duration": 1,
            "wordCount": 6,
            "result": {"pg": [{"ui": "1", "sc": [{"bt": 0, "tc": "合成听写内容"}]}]},
        }


def make_wav(path: Path) -> Path:
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        stream.writeframes(b"\x00\x00" * 8000)
    return path


class TranscribeCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.media = [make_wav(self.root / f"sample-{index}.wav") for index in (1, 2)]

    def run_cli(self, *arguments, failing=False, init_fails=False):
        stdout, stderr = io.StringIO(), io.StringIO()
        OfflineClient.failing = failing
        OfflineClient.init_fails = init_fails
        with patch.object(transcribe, "TingwuClient", OfflineClient), \
             patch.object(sys, "argv", ["transcribe.py", *map(str, arguments)]), \
             contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr), \
             patch("requests.sessions.Session.request", side_effect=AssertionError("offline test")):
            try:
                transcribe.main()
                code = 0
            except SystemExit as exc:
                code = exc.code
        return code, stdout.getvalue(), stderr.getvalue()

    def test_json_single_file_is_one_parseable_document_without_logs(self):
        code, stdout, stderr = self.run_cli(self.media[0], "--json", "--force", "--no-archive", "--no-lab", "--no-summary")
        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertEqual([item["status"] for item in payload], ["completed"])
        self.assertEqual(payload[0]["result"]["result"]["result"]["pg"][0]["sc"][0]["tc"], "合成听写内容")
        self.assertIn("[1/5]", stderr)
        self.assertNotIn("[1/5]", stdout)

    def test_json_batch_is_one_parseable_array(self):
        code, stdout, stderr = self.run_cli(*self.media, "--json", "--force", "--no-archive", "--no-lab", "--no-summary")
        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertEqual(sorted(item["file"] for item in payload), ["sample-1.wav", "sample-2.wav"])
        self.assertEqual({item["status"] for item in payload}, {"completed"})
        self.assertIn("并行转录完成: 2/2 成功", stderr)
        self.assertNotIn("并行转录完成", stdout)

    def test_json_batch_all_failed_exits_nonzero_and_reports_each_file(self):
        code, stdout, stderr = self.run_cli(*self.media, "--json", "--force", "--no-archive", "--no-lab", "--no-summary", failing=True)
        self.assertEqual(code, 1, stderr)
        payload = json.loads(stdout)
        self.assertEqual([item["status"] for item in payload], ["failed", "failed"])
        self.assertTrue(all("synthetic provider unavailable" in item["error"] for item in payload))
        self.assertFalse(list(self.root.glob("*.md")))

    def test_json_single_file_failure_is_recorded_and_exits_nonzero(self):
        code, stdout, stderr = self.run_cli(self.media[0], "--json", "--force", "--no-archive", "--no-lab", "--no-summary", failing=True)
        self.assertEqual(code, 1, stderr)
        payload = json.loads(stdout)
        self.assertEqual(payload, [{"file": "sample-1.wav", "status": "failed",
                                    "error": "synthetic provider unavailable"}])
        self.assertNotIn("Traceback", stderr)

    def test_plain_single_file_failure_exits_nonzero_without_traceback(self):
        code, stdout, stderr = self.run_cli(self.media[0], "--force", "--no-archive", "--no-lab", "--no-summary", failing=True)
        self.assertEqual(code, 1)
        self.assertIn("失败: sample-1.wav - synthetic provider unavailable", stdout)
        self.assertNotIn("Traceback", stderr)

    def test_json_client_init_failure_leaves_stdout_empty_and_reports_on_stderr(self):
        code, stdout, stderr = self.run_cli(self.media[0], "--json", init_fails=True)
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("Cookie 文件不存在: synthetic", stderr)

    def test_json_and_check_auth_are_mutually_exclusive(self):
        code, stdout, stderr = self.run_cli(self.media[0], "--json", "--check-auth")
        self.assertEqual(code, 2)
        self.assertIn("not allowed with", stderr)

    def test_plain_batch_all_failed_exits_nonzero(self):
        code, stdout, stderr = self.run_cli(*self.media, "--force", "--no-archive", "--no-lab", "--no-summary", failing=True)
        self.assertEqual(code, 1)
        self.assertIn("并行转录完成: 0/2 成功", stdout)

    def test_json_mixed_batch_records_missing_input_and_exits_nonzero(self):
        missing = self.root / "missing.wav"
        code, stdout, stderr = self.run_cli(missing, self.media[0], "--json", "--force", "--no-archive", "--no-lab", "--no-summary")
        self.assertEqual(code, 1, stderr)
        by_file = {item["file"]: item for item in json.loads(stdout)}
        self.assertEqual(by_file["missing.wav"]["status"], "failed")
        self.assertIn("文件不存在", by_file["missing.wav"]["error"])
        self.assertEqual(by_file["sample-1.wav"]["status"], "completed")

    def test_plain_mixed_batch_with_missing_input_exits_nonzero(self):
        code, stdout, stderr = self.run_cli(self.root / "missing.wav", self.media[0], "--force", "--no-archive", "--no-lab", "--no-summary")
        self.assertEqual(code, 1)
        self.assertIn("文件不存在", stdout)
        self.assertTrue(self.media[0].with_suffix(".md").exists())

    def test_json_all_inputs_missing_reports_each_and_exits_nonzero(self):
        code, stdout, stderr = self.run_cli(self.root / "a.wav", self.root / "b.wav", "--json", "--force")
        self.assertEqual(code, 1, stderr)
        payload = json.loads(stdout)
        self.assertEqual(sorted(item["file"] for item in payload), ["a.wav", "b.wav"])
        self.assertEqual({item["status"] for item in payload}, {"failed"})

    def test_json_url_download_failure_is_recorded_per_input(self):
        url = "https://example.invalid/episode/1"
        with patch.object(transcribe, "_download_url", side_effect=RuntimeError("yt-dlp 下载失败: synthetic")):
            code, stdout, stderr = self.run_cli(url, self.media[0], "--json", "--force", "--no-archive", "--no-lab", "--no-summary")
        self.assertEqual(code, 1, stderr)
        by_file = {item["file"]: item for item in json.loads(stdout)}
        self.assertEqual(by_file[url]["status"], "failed")
        self.assertIn("yt-dlp 下载失败", by_file[url]["error"])
        self.assertEqual(by_file["sample-1.wav"]["status"], "completed")

    def test_plain_single_file_still_writes_markdown(self):
        code, stdout, stderr = self.run_cli(self.media[0], "--force", "--no-archive", "--no-lab", "--no-summary")
        self.assertEqual(code, 0, stderr)
        text = self.media[0].with_suffix(".md").read_text(encoding="utf-8")
        self.assertIn("00:00", text)
        self.assertIn("合成听写内容", text)


if __name__ == "__main__":
    unittest.main()
