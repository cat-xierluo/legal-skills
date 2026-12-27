"""只替换命令边界；不读取系统日志、不连接打印服务。"""
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import printer_doctor as cli

DETAIL = "demo-report.txt owner=demo-operator printer.internal.example 192.0.2.8"


class SummaryTest(unittest.TestCase):
    def invoke(self, outcome, n=25):
        with patch.object(cli, "run", side_effect=[outcome]) as run, \
             patch.object(cli.platform, "system", return_value="Darwin"), \
             patch.object(sys, "argv", ["doctor", "logs", "--lines", str(n)]), \
             patch.object(sys, "stdout", new_callable=io.StringIO) as out, \
             patch.object(sys, "stderr", new_callable=io.StringIO) as err:
            try:
                code = cli.main()
            except SystemExit as exc:
                code = exc.code
            self.assertEqual(run.call_count, int(1 <= n <= 100))
            text = out.getvalue() + err.getvalue()
            for value in DETAIL.split():
                self.assertNotIn(value.split("=")[-1], text)
            return code, text

    def test_diagnosis(self):
        code, text = self.invoke({"code": 0, "output": f"media-empty {DETAIL}\n{DETAIL} Filter failed"})
        self.assertEqual(code, 0)
        self.assertIn("缺纸", text)
        self.assertIn("过滤器失败", text)

    def test_unclassified_line_does_not_change_summary(self):
        base = self.invoke({"code": 0, "output": "缺纸 缺纸\n卡纸"})
        mixed = self.invoke({"code": 0, "output": f"缺纸 缺纸\n{DETAIL}\n卡纸"})
        self.assertEqual(mixed, base)
        self.assertEqual(base[0], 0)
        self.assertIn("缺纸或需要装纸：1", base[1].splitlines())
        self.assertIn("卡纸：1", base[1].splitlines())

    def test_unknown_is_not_all_clear(self):
        unknown = self.invoke({"code": 0, "output": DETAIL})
        self.assertIn("未识别", unknown[1])
        self.assertEqual(unknown, self.invoke({"code": 0, "output": ""}))

    def test_failure_and_timeout(self):
        for outcome in ({"code": 1, "output": DETAIL},
                        {"code": 124, "output": DETAIL, "timed_out": True}, OSError(DETAIL)):
            self.assertEqual(self.invoke(outcome)[0], 2)

    def test_limits(self):
        for n in (0, 1, 100, 101):
            self.assertEqual(self.invoke({"code": 0, "output": ""}, n)[0], 0 if n in (1, 100) else 2)


if __name__ == "__main__":
    unittest.main()
