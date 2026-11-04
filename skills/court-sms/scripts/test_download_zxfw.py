"""Synthetic tests for the ZXFW helper; no court platform or case is accessed."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import download_zxfw as helper


class UrlParameterTests(unittest.TestCase):
    def test_spa_fragment_query_is_supported(self):
        url = "https://alias.example/zxfw/#/pagesAjkj/app/wssd/index?qdbh=Q&sdbh=S&sdsin=T"
        self.assertEqual(helper.extract_url_params(url), {"qdbh": "Q", "sdbh": "S", "sdsin": "T"})

    def test_missing_param_is_listed(self):
        with self.assertRaises(ValueError) as ctx:
            helper.extract_url_params("https://zxfw.court.gov.cn/zxfw/?qdbh=Q&sdbh=S")
        self.assertEqual(str(ctx.exception), "missing_url_params:sdsin")


class ApiRetryTests(unittest.TestCase):
    def test_transient_failure_retries_then_succeeds(self):
        delays = []
        data = [{"c_wsmc": "传票", "wjlj": "https://oss.example/a.pdf"}]
        with mock.patch.object(
            helper, "request_json", side_effect=[helper.TransientDownloadError("timeout"), {"code": 200, "data": data}]
        ):
            result = helper.fetch_documents(
                {"qdbh": "Q", "sdbh": "S", "sdsin": "T"}, attempts=3, sleeper=delays.append
            )
        self.assertEqual(result, (data, 2))
        self.assertEqual(delays, [3.0])

    def test_business_error_is_not_retried(self):
        response = {"code": 500, "msg": "invalid signature", "data": []}
        with mock.patch.object(helper, "request_json", return_value=response) as request:
            with self.assertRaises(helper.PermanentApiError):
                helper.fetch_documents({"qdbh": "Q", "sdbh": "S", "sdsin": "T"}, attempts=3)
        request.assert_called_once()


class RunTests(unittest.TestCase):
    @staticmethod
    def fake_documents():
        return [
            {"c_wsmc": "传票", "wjlj": "https://signed.example/1?token=secret", "c_wjgs": "pdf", "c_fymc": "测试法院"},
            {"c_wsmc": "传票", "wjlj": "https://signed.example/2?token=secret", "c_wjgs": "pdf"},
        ]

    def test_download_and_manifest_do_not_keep_signed_urls(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            with mock.patch.object(helper, "fetch_documents", return_value=(self.fake_documents(), 1)) as fetch, \
                    mock.patch.object(helper, "download_file") as download:
                download.side_effect = lambda url, destination, **kwargs: destination.write_bytes(b"%PDF-demo")
                manifest = helper.run(
                    "https://x/zxfw/#/i?qdbh=Q&sdbh=S&sdsin=T", output, fetcher=fetch, downloader=download
                )
            self.assertEqual(manifest["status"], "confirmed")
            self.assertEqual(len(manifest["documents"]), 2)
            self.assertEqual([p.name for p in sorted(output.glob("*.pdf"))], ["传票.pdf", "传票_2.pdf"])
            manifest_text = (output / "download-manifest.json").read_text(encoding="utf-8")
            self.assertNotIn("signed.example", manifest_text)
            self.assertNotIn("token=secret", manifest_text)
            fetch.assert_called_once()
            self.assertEqual(download.call_count, 2)

    def test_transport_exhaustion_is_reported_without_retrying_business_answers(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            error = helper.TransientDownloadError("attempts_exhausted:timeout")
            fetch = mock.Mock(side_effect=error)
            manifest = helper.run("https://x/zxfw/#/i?qdbh=Q&sdbh=S&sdsin=T", output, fetcher=fetch)
            self.assertEqual(manifest["status"], "error")
            self.assertEqual(manifest["reason"], "TransientDownloadError")

    def test_cli_rejects_missing_parameters_without_network_access(self):
        script = Path(__file__).with_name("download_zxfw.py")
        with tempfile.TemporaryDirectory() as temporary:
            process = subprocess.run(
                [sys.executable, str(script), "--url", "https://x/zxfw/?qdbh=Q&sdbh=S",
                 "--output", temporary],
                capture_output=True, text=True, env={"PYTHONDONTWRITEBYTECODE": "1"},
            )
            self.assertEqual(process.returncode, 2)
            self.assertEqual(json.loads(process.stdout)["reason"], "missing_url_params:sdsin")

    def test_partial_failure_retains_successful_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            def download(url, destination, **kwargs):
                if "2" in url:
                    raise helper.TransientDownloadError("attempts_exhausted:timeout")
            fetch = mock.Mock(return_value=(self.fake_documents(), 1))
            manifest = helper.run(
                "https://x/zxfw/#/i?qdbh=Q&sdbh=S&sdsin=T", output, fetcher=fetch,
                downloader=mock.Mock(side_effect=download)
            )
            self.assertEqual(manifest["status"], "partial")
            self.assertEqual(len(manifest["documents"]), 1)
            self.assertEqual(manifest["failures"][0]["reason"], "TransientDownloadError")
            self.assertTrue(json.loads((output / "download-manifest.json").read_text(encoding="utf-8"))["failures"])


if __name__ == "__main__":
    unittest.main()
