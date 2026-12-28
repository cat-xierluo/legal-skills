"""离线核对 Google Patents 查询的实际进程退出码，不加载其他平台。"""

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


if __name__ == "__main__":
    unittest.main()
