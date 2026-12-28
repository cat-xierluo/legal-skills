"""用 shell 函数代替端口探测和 HTTP。输入文件都是合成文本。"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("process.sh").resolve()
ROOT = "http://example.invalid:36677/prefix"
ORIGINAL = "![sample](sample.txt)\n"
GOOD = '{"success":true,"result":["https://example.invalid/item"]}'
MOCK = r"""
lsof() { echo LISTEN; }
open() { exit 93; }
curl() {
    local arg
    for arg in "$@"; do
        case "$arg" in http://*) printf '%s\n' "$arg" >> requests.txt ;; esac
    done
    case " $* " in
        *" POST "*) printf '%s\n%s' "$REPLY_BODY" "$POST_CODE" ;;
        *) printf '%s' "$PROBE_CODE" ;;
    esac
}
source "$1" --in-place --keep-local input.md
"""


class EndpointTests(unittest.TestCase):
    def run_case(self, suffix="", probe="200", post="200", reply=GOOD):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ref = root / "input.md"
            ref.write_text(ORIGINAL, encoding="utf-8")
            (root / "sample.txt").write_text("synthetic text", encoding="utf-8")
            requests = root / "requests.txt"
            requests.touch()
            jq = shutil.which("jq")
            self.assertIsNotNone(jq, "离线解析模拟响应需要 jq")
            env = dict(HOME=tmp, TMPDIR=tmp, PATH=os.pathsep.join([str(Path(jq).parent), os.defpath]),
                       PICLIST_SERVER=ROOT + suffix, MAX_RETRIES="0", UPLOAD_INTERVAL="0",
                       PROBE_CODE=probe, POST_CODE=post, REPLY_BODY=reply)
            result = subprocess.run(["/bin/bash", "-c", MOCK, "test", SCRIPT], cwd=tmp, env=env,
                                    capture_output=True, text=True, timeout=5)
            calls = requests.read_text(encoding="utf-8").splitlines()
            self.assertEqual([ROOT + "/upload"] * len(calls), calls)
            return result, ref.read_text(encoding="utf-8"), len(calls)

    def test_normalized_url_and_success(self):
        for suffix in ("", "/", "/upload", "/upload/"):
            with self.subTest(suffix=suffix):
                result, text, count = self.run_case(suffix)
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual(2, count)
                self.assertEqual("![sample](https://example.invalid/item)\n", text)

    def test_probe_failure(self):
        for code in ("000", "404", "503"):
            with self.subTest(code=code):
                result, text, count = self.run_case(probe=code)
                self.assertNotEqual(0, result.returncode)
                self.assertNotIn("连接成功", result.stdout)
                self.assertEqual((ORIGINAL, 1), (text, count))

    def test_duplicate_path_rejected_before_request(self):
        result, text, count = self.run_case("/upload/upload/")
        self.assertNotEqual(0, result.returncode)
        self.assertEqual((ORIGINAL, 0), (text, count))

    def test_method_not_allowed_defers_to_post(self):
        result, text, count = self.run_case(probe="405")
        self.assertNotIn("连接成功", result.stdout)
        self.assertEqual(2, count)
        self.assertIn("https://example.invalid/item", text)

    def test_invalid_upload_keeps_original(self):
        for code, body in (("404", GOOD), ("200", "not json"), ("200", '{"success":false}'),
                           ("200", '{"success":true,"result":[]}'), ("200", '{"success":true,"result":[""]}')):
            with self.subTest(code=code, body=body):
                result, text, count = self.run_case(post=code, reply=body)
                self.assertIn("Total failed: 1", result.stdout)
                self.assertEqual((ORIGINAL, 2), (text, count))


if __name__ == "__main__":
    unittest.main()
