"""Fail closed for page selection unsupported by the MinerU light route.

All clients, credentials, quotas and backend responses are fake; no network.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch
import contextlib
import io
import sys
import unittest

import httpx
import pypdfium2 as pdfium

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import convert
import mineru_ocr
import router
from common import build_source_info
from base import ConvertOptions


class MineruPageScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.pdf = self.folder / "synthetic.pdf"
        document = pdfium.PdfDocument.new()
        try:
            for _ in range(3):
                page = document.new_page(100, 100)
                page.close()
            document.save(str(self.pdf))
        finally:
            document.close()
        self.source = build_source_info(str(self.pdf), page_count=3)
        self.remote = build_source_info("https://example.invalid/synthetic.pdf")
        self.client = MagicMock()
        self.client.__enter__.return_value = self.client
        self.client.post.return_value = httpx.Response(200, json={
            "code": 0, "data": {"task_id": "synthetic", "file_url": "https://example.invalid/upload"}
        })
        # Local mock stops after observing the supplied bytes, never actually uploads.
        self.client.put.return_value = httpx.Response(400)
        self.client.get.side_effect = AssertionError("fake client must not poll")

    def backend(self, env=None, token=""):
        with patch.object(mineru_ocr, "resolve_mineru_token", return_value=token):
            return mineru_ocr.MinerUBackend(env or {})

    def test_light_local_explicit_scope_fails_before_any_client_call(self):
        backend = self.backend()
        with patch.object(backend, "_check_daily_limit") as quota, \
                patch.object(backend, "_client", return_value=self.client) as client:
            with self.assertRaisesRegex(ValueError, "不支持指定页码"):
                backend.convert(self.source, ConvertOptions(pages="2"), self.folder, self.folder)
            quota.assert_not_called()
            client.assert_not_called()
        self.client.post.assert_not_called()
        self.client.put.assert_not_called()

    def test_light_configured_scope_and_remote_scope_also_fail_early(self):
        for env, options, source in [
            ({"MINERU_PAGE_RANGES": "2"}, ConvertOptions(), self.source),
            ({}, ConvertOptions(pages="2"), self.remote),
            ({}, ConvertOptions(pages=""), self.source),
            ({"MINERU_PAGE_RANGES": "2"}, ConvertOptions(pages=" "), self.source),
        ]:
            with self.subTest(env=env, remote=source.is_url):
                backend = self.backend(env)
                with patch.object(backend, "_check_daily_limit") as quota, \
                        patch.object(backend, "_client", return_value=self.client) as client, \
                        patch.object(mineru_ocr.time, "sleep", side_effect=AssertionError("no polling")):
                    with self.assertRaisesRegex(ValueError, "不支持指定页码"):
                        backend.convert(source, options, self.folder, self.folder)
                    quota.assert_not_called()
                    client.assert_not_called()

    def test_cli_light_scope_returns_failure_and_does_not_create_output(self):
        output = self.folder / "selected.md"
        with patch.object(convert, "load_env", return_value={}), \
                patch.object(router, "resolve_mineru_token", return_value=""), \
                patch.object(mineru_ocr, "resolve_mineru_token", return_value=""), \
                patch.object(mineru_ocr.MinerUBackend, "_check_daily_limit"), \
                patch.object(mineru_ocr.MinerUBackend, "_client", return_value=self.client) as client, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as stderr:
            status = convert.main([str(self.pdf), "--backend", "mineru", "--text-layer", "never",
                                   "--pages", "2", "--no-archive", "--output", str(output)])
        self.assertEqual(status, 1)
        self.assertIn("不支持指定页码", stderr.getvalue())
        self.assertFalse(output.exists())
        client.assert_not_called()

    def test_auto_local_failure_cannot_fall_back_to_full_file_upload(self):
        output = self.folder / "selected.md"
        with patch.object(convert, "load_env", return_value={}), \
                patch.object(router, "resolve_mineru_token", return_value=""), \
                patch.object(router, "is_rapid_available", return_value=True), \
                patch.object(mineru_ocr, "resolve_mineru_token", return_value=""), \
                patch.object(convert.RapidOCRBackend, "convert", side_effect=RuntimeError("synthetic local failure")), \
                patch.object(mineru_ocr.MinerUBackend, "_check_daily_limit"), \
                patch.object(mineru_ocr.MinerUBackend, "_client", return_value=self.client) as client, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as stderr:
            status = convert.main([str(self.pdf), "--backend", "auto", "--text-layer", "never",
                                   "--pages", "2", "--no-archive", "--output", str(output)])
        self.assertEqual(status, 1)
        self.assertIn("synthetic local failure", stderr.getvalue())
        self.assertIn("不支持指定页码", stderr.getvalue())
        self.assertFalse(output.exists())
        client.assert_not_called()

    def test_normal_full_document_light_dispatch_is_unchanged(self):
        for source, method in [(self.source, "_convert_local_with_light"),
                               (self.remote, "_convert_remote_with_light")]:
            with self.subTest(remote=source.is_url):
                backend = self.backend()
                expected = object()
                with patch.object(backend, "_check_daily_limit") as quota, \
                        patch.object(backend, method, return_value=expected) as normal:
                    self.assertIs(backend.convert(source, ConvertOptions(), self.folder, self.folder), expected)
                    quota.assert_called_once()
                    normal.assert_called_once_with(source, self.folder, self.folder)

    def test_token_page_dispatch_preserves_supported_scope(self):
        for source, method in [(self.source, "_convert_local_with_token"),
                               (self.remote, "_convert_remote_with_token")]:
            with self.subTest(remote=source.is_url):
                backend = self.backend(token="synthetic")
                options = ConvertOptions(pages="2")
                expected = object()
                with patch.object(backend, "_check_daily_limit") as quota, \
                        patch.object(backend, method, return_value=expected) as normal:
                    self.assertIs(backend.convert(source, options, self.folder, self.folder), expected)
                    quota.assert_called_once()
                    normal.assert_called_once_with(source, options, self.folder, self.folder)


if __name__ == "__main__":
    unittest.main()
