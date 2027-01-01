"""离线核对 Google Patents 查询及下载回执的真实进程状态，不加载其他平台。"""

import shlex
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


SCRIPTS = Path(__file__).resolve().parents[1]
DIRECT = (sys.executable, "-BS", "platforms/google_patents.py")
CLI = (sys.executable, "-BS", "cli.py", "google")
WRAPPER = ("/bin/bash", "patent-download.sh", "google")
SUCCESS, EMPTY, ERROR = "CN000000001A", "CN000000002A", "CN000000003A"
SDK = """
from types import SimpleNamespace

class PatentDownloader:
    def get_patent_info(self, number):
        print("query", number)
        if number == "CN000000002A":
            return None
        if number == "CN000000003A":
            raise TimeoutError()
        return SimpleNamespace(title="模拟标题", assignee="模拟单位", publication_date=None, abstract="示例")
"""


DOWNLOAD_SDK = r"""
import os
from pathlib import Path

class PatentDownloader:
    def get_patent_info(self, number):
        return object()

    def download_patent(self, number, output_dir):
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        target = out / (number + ".pdf")
        if number == "CN000000002S":
            return True  # reports success without writing a file
        if number == "CN000000003S":
            (out / "CN000000007U.pdf").write_bytes(b"%PDF-1.7\nother")
            return True
        if number == "CN000000004S":
            target.write_bytes(b"<html>not a PDF</html>")
            return True
        if number == "CN000000005S":
            target.write_bytes(b"%PDF-1.7\npartial")
            return False
        if number == "CN000000006S":
            (out / "different.pdf").write_bytes(b"%PDF-1.7\nother")
            target.symlink_to(out.resolve() / "different.pdf")
            return True
        target.write_bytes(b"%PDF-1.7\n" + number.encode("ascii"))
        os.utime(target, (100, 100))
        return True
"""


class GoogleQueryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "platforms").mkdir()
        for name in ("cli.py", "platforms/google_patents.py", "patent-download.sh"):
            source = (SCRIPTS / name).read_text(encoding="utf-8")
            (self.root / name).write_text(source, encoding="utf-8")
        self.sdk = self.root / "patent_downloader.py"
        self.sdk.write_text(SDK, encoding="utf-8")

        # 包装脚本只能运行隔离的解释器和本地替身，任何安装尝试都使测试失败。
        self._command("dirname", "echo .")
        blocked = "echo unexpected > blocked-command\nexit 98"
        self._command(
            "python3",
            f'case "$1" in cli.py|download.py) exec {shlex.quote(sys.executable)} -BS "$@";; esac\n' + blocked,
        )
        for name in ("pip", "pip3", "playwright"):
            self._command(name, blocked)

    def _command(self, name, body):
        path = self.root / name
        path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
        path.chmod(0o700)

    def _run(self, entry, *args):
        env = {key: str(self.root) for key in ("HOME", "TMPDIR", "PATH", "PYTHONPATH")}
        result = subprocess.run(
            [*entry, *args], cwd=self.root, env=env, capture_output=True,
            text=True, encoding="utf-8", timeout=10,
        )
        self.assertFalse((self.root / "blocked-command").exists(), "出现计划外命令或安装尝试")
        self.assertNotIn("Traceback", result.stderr)
        return result

    def test_missing_package(self):
        self.sdk.write_text("raise ModuleNotFoundError('patent_downloader')\n", encoding="utf-8")
        for entry in (DIRECT, CLI, WRAPPER):
            for mode in (("--info",), ()):
                with self.subTest(entry=entry[2], mode=mode):
                    result = self._run(entry, SUCCESS, *mode)
                    self.assertEqual(1, result.returncode)
                    self.assertIn("pip install patent-downloader", result.stderr)

    def test_success_empty_and_exception(self):
        for entry in (DIRECT, CLI, WRAPPER):
            for number, status, message in (
                (SUCCESS, 0, "模拟标题"), (EMPTY, 1, "未找到"), (ERROR, 1, "查询失败"),
            ):
                with self.subTest(entry=entry[2], number=number):
                    result = self._run(entry, number, "--info")
                    self.assertEqual(status, result.returncode, result.stderr)
                    self.assertIn(message, result.stdout + result.stderr)
                    self.assertEqual(1, result.stdout.count("query " + number))
                    if number == ERROR:
                        self.assertNotIn("未找到", result.stdout)

    def test_missing_number(self):
        for entry in (CLI, WRAPPER):
            with self.subTest(entry=entry[2]):
                result = self._run(entry, "--info")
                self.assertEqual(2, result.returncode)
                self.assertNotIn("query ", result.stdout)

    def test_partial_failure_keeps_processing(self):
        for entry in (CLI, WRAPPER):
            with self.subTest(entry=entry[2]):
                result = self._run(entry, ERROR, SUCCESS, "--info")
                self.assertEqual(1, result.returncode)
                self.assertIn("查询失败", result.stderr)
                self.assertIn("模拟标题", result.stdout)

    def test_wrapper_preserves_legacy_route_and_status(self):
        (self.root / "download.py").write_text("raise SystemExit(7)\n", encoding="utf-8")
        result = self._run(WRAPPER[:2], SUCCESS)
        self.assertEqual(7, result.returncode)


    def _output(self):
        self.sdk.write_text(DOWNLOAD_SDK, encoding="utf-8")
        out = self.root / "output"
        out.mkdir(exist_ok=True)
        return out

    def test_download_reports_exact_artifact_even_with_newer_unrelated_pdf(self):
        import os
        target = "CN000000001S"
        for entry in (DIRECT, CLI, WRAPPER):
            with self.subTest(entry=entry[2]):
                out = self._output()
                other = out / "CN000000007U.pdf"
                other.write_bytes(b"%PDF-1.7\nother")
                os.utime(other, (200, 200))
                result = self._run(entry, target, "-o", str(out))
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertIn("下载成功: " + str(out / (target + ".pdf")), result.stdout)
                self.assertNotIn("下载成功: " + str(other), result.stdout)
                self.assertEqual(b"%PDF-1.7\n" + target.encode(), (out / (target + ".pdf")).read_bytes())
                self.assertEqual(b"%PDF-1.7\nother", other.read_bytes())

    def test_success_but_no_target_fails_without_claiming_existing_file(self):
        number = "CN000000002S"
        for entry in (DIRECT, CLI, WRAPPER):
            for existing in (False, True):
                with self.subTest(entry=entry[2], existing=existing):
                    out = self._output()
                    target = out / (number + ".pdf")
                    target.unlink(missing_ok=True)
                    if existing:
                        target.write_bytes(b"%PDF-1.7\nstale")
                    result = self._run(entry, number, "-o", str(out))
                    self.assertEqual(1, result.returncode, result.stdout + result.stderr)
                    self.assertNotIn("下载成功", result.stdout)
                    self.assertNotIn("下载完成", result.stdout)
                    if existing:
                        self.assertEqual(b"%PDF-1.7\nstale", target.read_bytes())
                    else:
                        self.assertFalse(target.exists())

    def test_unexpected_artifact_does_not_escape_single_download(self):
        out = self._output()
        other = out / "CN000000007U.pdf"
        other.write_bytes(b"%PDF-1.7\nprior")
        result = self._run(DIRECT, "CN000000003S", "-o", str(out))
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertEqual(b"%PDF-1.7\nprior", other.read_bytes())
        self.assertEqual([other], list(out.iterdir()))

    def test_invalid_partial_or_symlink_does_not_replace_old_target(self):
        for number in ("CN000000004S", "CN000000005S", "CN000000006S"):
            with self.subTest(number=number):
                out = self._output()
                target = out / (number + ".pdf")
                target.write_bytes(b"%PDF-1.7\nprior")
                result = self._run(DIRECT, number, "-o", str(out))
                self.assertEqual(1, result.returncode, result.stdout)
                self.assertFalse(target.is_symlink())
                self.assertEqual(b"%PDF-1.7\nprior", target.read_bytes())
                self.assertFalse((out / "different.pdf").exists())

    def test_mixed_batch_retry_preserves_version_suffix_and_failure(self):
        for entry in (CLI, WRAPPER):
            with self.subTest(entry=entry[2]):
                out = self._output()
                result = self._run(entry, "CN000000002S", "CN000000008S1", "-o", str(out))
                self.assertEqual(1, result.returncode, result.stdout)
                self.assertFalse((out / "CN000000002S.pdf").exists())
                self.assertEqual(b"%PDF-1.7\nCN000000008S1", (out / "CN000000008S1.pdf").read_bytes())
                self.assertFalse((out / "CN000000008S.pdf").exists())
                self.assertIn("下载成功: " + str(out / "CN000000008S1.pdf"), result.stdout)


if __name__ == "__main__":
    unittest.main()
