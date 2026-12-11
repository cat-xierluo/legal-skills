#!/usr/bin/env python3
"""Regression tests for the local OCR delivery gate."""

import json
import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import fitz

from pdf_runtime import normalize_text_for_keyword


SCRIPT_DIR = Path(__file__).parent


def load_module(module_name: str, filename: str):
    spec = importlib.util.spec_from_file_location(module_name, SCRIPT_DIR / filename)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {filename}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pdf_ocr = load_module("pdf_ocr_entry", "pdf-ocr.py")


def make_pdf(path: Path, page_texts: list[str]) -> Path:
    with fitz.open() as document:
        for text in page_texts:
            page = document.new_page(width=595, height=842)
            if text:
                page.insert_text((72, 100), text, fontsize=12)
        document.save(path)
    return path


def make_args(**overrides) -> SimpleNamespace:
    values = dict(
        input="input.pdf",
        output="output.pdf",
        output_type="pdf",
        language="chi_sim+eng",
        optimize=0,
        skip_big=50.0,
        tesseract_timeout=180,
        mode="skip",
        jobs=None,
        sidecar=None,
        fast_web_view=None,
        preprocessed=False,
        no_rotate_pages=False,
        no_deskew=False,
        no_clean=True,
        deskew_engine="stream",
        local_ocr_pagesegmode=None,
        local_ocr_oem=None,
        quality_min_searchable_ratio=1.0,
        quality_keywords=None,
        quality_min_keyword_hit_rate=1.0,
        quality_report=None,
        quiet=True,
        dry_run=False,
        backend_used=None,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


class BuildOcrmypdfCommandTest(unittest.TestCase):
    def test_stream_engine_does_not_hand_deskew_to_ocrmypdf(self):
        command = pdf_ocr.build_ocrmypdf_command(make_args())

        self.assertNotIn("--deskew", command)
        self.assertIn("--rotate-pages", command)

    def test_ocrmypdf_engine_still_passes_deskew(self):
        command = pdf_ocr.build_ocrmypdf_command(make_args(deskew_engine="ocrmypdf"))

        self.assertIn("--deskew", command)

    def test_tesseract_options_are_forwarded(self):
        command = pdf_ocr.build_ocrmypdf_command(
            make_args(local_ocr_pagesegmode=4, local_ocr_oem=1)
        )

        self.assertIn("--tesseract-pagesegmode", command)
        self.assertIn("4", command)
        self.assertIn("--tesseract-oem", command)
        self.assertIn("1", command)


class KeywordNormalizationTest(unittest.TestCase):
    def test_control_characters_do_not_break_cjk_keywords(self):
        self.assertEqual(
            normalize_text_for_keyword("\x00商\x00标\x00代\x00理"),
            normalize_text_for_keyword("商标代理"),
        )

    def test_quality_keywords_split_on_commas_only(self):
        self.assertEqual(
            pdf_ocr._split_quality_keywords("商标代理合同, Gold Bamboo Capital,"),
            ["商标代理合同", "Gold Bamboo Capital"],
        )


class VerifyOcrOutputTest(unittest.TestCase):
    def test_rejects_page_count_mismatch(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = make_pdf(
                Path(tmpdir) / "in.pdf", ["first page of invoice", "second page of invoice"]
            )
            output = make_pdf(Path(tmpdir) / "out.pdf", ["only one page of invoice"])

            with self.assertRaisesRegex(RuntimeError, "页数校验失败"):
                pdf_ocr.verify_ocr_output(source, output, quiet=True)

    def test_rejects_pages_without_selectable_text(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = make_pdf(
                Path(tmpdir) / "in.pdf", ["first page of invoice", "second page of invoice"]
            )
            output = make_pdf(Path(tmpdir) / "out.pdf", ["first page of invoice", ""])

            with self.assertRaisesRegex(RuntimeError, "文本过少页：2"):
                pdf_ocr.verify_ocr_output(source, output, quiet=True)

    def test_sparse_pages_can_be_allowed_explicitly(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = make_pdf(
                Path(tmpdir) / "in.pdf", ["first page of invoice", "second page of invoice"]
            )
            output = make_pdf(Path(tmpdir) / "out.pdf", ["first page of invoice", ""])

            report = pdf_ocr.verify_ocr_output(
                source, output, min_searchable_ratio=0.5, quiet=True
            )

            self.assertEqual(report["sparse_pages"], [2])
            self.assertEqual(report["searchable_ratio"], 0.5)

    def test_rejects_missing_keyword_and_names_it(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = make_pdf(Path(tmpdir) / "in.pdf", ["Invoice total due"])
            output = make_pdf(Path(tmpdir) / "out.pdf", ["Invoice total due"])

            with self.assertRaisesRegex(RuntimeError, "MissingWord"):
                pdf_ocr.verify_ocr_output(
                    source, output, keywords=["MissingWord"], quiet=True
                )

    def test_writes_audit_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = make_pdf(Path(tmpdir) / "in.pdf", ["Invoice total due"])
            output = make_pdf(Path(tmpdir) / "out.pdf", ["Invoice total due"])
            report_path = Path(tmpdir) / "audit" / "quality.json"

            report = pdf_ocr.verify_ocr_output(
                source,
                output,
                keywords=["Invoice"],
                quality_report=report_path,
                quiet=True,
                extra={"fonts": {"glyphless_fallback": False}},
            )

            saved = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["searchable_ratio"], 1.0)
            self.assertEqual(saved["keyword_hit_rate"], 1.0)
            self.assertFalse(saved["fonts"]["glyphless_fallback"])
            self.assertEqual(report["total_pages"], 1)


class LocalBackendDeliveryTest(unittest.TestCase):
    def test_gate_failure_keeps_existing_output(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = make_pdf(Path(tmpdir) / "in.pdf", ["first page"])
            output = Path(tmpdir) / "out.pdf"
            output.write_bytes(b"previous output")
            args = make_args(
                input=str(source), output=str(output), no_deskew=True
            )

            def fake_run(command, **_kwargs):
                make_pdf(Path(command[-1]), [""])
                return SimpleNamespace(returncode=0)

            with (
                mock.patch.object(pdf_ocr, "ensure_ocrmypdf_available", return_value=True),
                mock.patch.object(pdf_ocr.subprocess, "run", side_effect=fake_run),
            ):
                with self.assertRaisesRegex(RuntimeError, "质量门禁未通过"):
                    pdf_ocr.run_local_ocrmypdf_backend(args)

            self.assertEqual(output.read_bytes(), b"previous output")
            self.assertEqual(
                [path.name for path in Path(tmpdir).glob(".pdf-ocr-*")],
                [],
            )

    def test_gate_pass_replaces_output_and_reports_fonts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = make_pdf(Path(tmpdir) / "in.pdf", ["Invoice total due"])
            output = Path(tmpdir) / "out.pdf"
            args = make_args(
                input=str(source), output=str(output), no_deskew=True
            )

            def fake_run(command, **_kwargs):
                make_pdf(Path(command[-1]), ["Invoice total due"])
                return SimpleNamespace(returncode=0)

            with (
                mock.patch.object(pdf_ocr, "ensure_ocrmypdf_available", return_value=True),
                mock.patch.object(pdf_ocr.subprocess, "run", side_effect=fake_run),
            ):
                pdf_ocr.run_local_ocrmypdf_backend(args)

            self.assertTrue(output.is_file())
            self.assertEqual(args.backend_used, "local_ocrmypdf")
            self.assertEqual(args.quality_report_data["searchable_ratio"], 1.0)
            self.assertIn("fonts", args.quality_report_data)


class RapidocrDeskewTest(unittest.TestCase):
    def test_scan_deskews_before_ocr_on_both_entry_routes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = make_pdf(Path(tmpdir) / "in.pdf", [""])
            output = Path(tmpdir) / "out.pdf"
            deskew_report = {"pages": [{"action": "content_stream_rotated"}]}

            def fake_deskew(input_path, deskew_path, **_kwargs):
                self.assertEqual(Path(input_path), source)
                shutil.copy2(input_path, deskew_path)
                return deskew_report

            def fake_backend(received_args, *, ocr_input, quality_verifier, **_kwargs):
                self.assertEqual(Path(received_args.input), source)
                self.assertNotEqual(ocr_input, source)
                self.assertTrue(ocr_input.is_file())
                self.assertEqual(quality_verifier.keywords["extra"]["deskew_pages"], deskew_report)
                received_args.backend_used = "rapidocr_local"

            for backend in ("auto", "rapidocr_local"):
                with (
                    self.subTest(backend=backend),
                    mock.patch("pdf_ocr_rapid_local.is_rapidocr_available", return_value=True),
                    mock.patch(
                        "pdf_stream_deskew.deskew_pdf_content_streams", side_effect=fake_deskew
                    ) as deskew_mock,
                    mock.patch(
                        "pdf_ocr_rapid_local.run_rapidocr_local_backend", side_effect=fake_backend
                    ) as backend_mock,
                ):
                    pdf_ocr.run_ocr(
                        input=str(source), output=str(output), backend=backend,
                        quiet=True, no_env_file=True, local_only=True,
                    )
                    deskew_mock.assert_called_once()
                    backend_mock.assert_called_once()
                    self.assertFalse(backend_mock.call_args.kwargs["ocr_input"].exists())

    def test_deskew_respects_bypass_modes_and_existing_text(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            scan = make_pdf(Path(tmpdir) / "scan.pdf", [""])
            digital = make_pdf(Path(tmpdir) / "digital.pdf", ["Original text layer"])
            cases = (
                (scan, {"no_deskew": True}),
                (scan, {"preprocessed": True}),
                (scan, {"dry_run": True}),
                (scan, {"mode": "redo"}),
                (scan, {"deskew_engine": "ocrmypdf"}),
                (digital, {}),
            )

            for source, options in cases:
                with (
                    self.subTest(source=source.name, options=options),
                    mock.patch("pdf_stream_deskew.deskew_pdf_content_streams") as deskew_mock,
                    mock.patch("pdf_ocr_rapid_local.run_rapidocr_local_backend") as backend_mock,
                ):
                    pdf_ocr.run_ocr(
                        input=str(source), output=str(Path(tmpdir) / "out.pdf"),
                        backend="rapidocr_local", quiet=True, no_env_file=True, **options,
                    )
                    deskew_mock.assert_not_called()
                    backend_mock.assert_called_once()
                    self.assertNotIn("ocr_input", backend_mock.call_args.kwargs)


class RapidLocalBackendDeliveryTest(unittest.TestCase):
    """RapidOCR 本地后端与 ocrmypdf 路径执行同一套交付门禁。"""

    def _run_backend(self, args, output_text, *, rows_detected=True):
        rapid = load_module("pdf_ocr_rapid_local_under_test", "pdf_ocr_rapid_local.py")

        def fake_insert_text_blocks(page, font, rows, **_kwargs):
            return 1

        detected_rows = [[[[0, 0], [10, 0], [10, 10], [0, 10]], ("Invoice", 0.99)]] if rows_detected else []

        class FakePage:
            rotation = 0
            rect = SimpleNamespace(width=595.0, height=842.0)

            def get_pixmap(self, **_kwargs):
                return SimpleNamespace(
                    width=8,
                    height=8,
                    n=3,
                    samples=b"\x00" * (8 * 8 * 3),
                )

        class FakeDoc:
            def __init__(self):
                self.pages = [FakePage()]

            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                return False

            def __len__(self):
                return 1

            def __getitem__(self, index):
                return self.pages[index]

            def __iter__(self):
                return iter(self.pages)

            def close(self):
                pass

            def subset_fonts(self):
                pass

            def save(self, path, **_kwargs):
                make_pdf(Path(path), [output_text])

        with (
            mock.patch.object(rapid, "ensure_rapidocr_available", return_value=True),
            mock.patch.object(
                rapid, "build_rapid_engine", return_value=lambda *_a, **_k: [[]]
            ),
            mock.patch.object(
                rapid, "parse_rapidocr_result", return_value=detected_rows
            ),
            mock.patch.object(rapid, "page_has_text_layer", return_value=False),
            mock.patch.object(rapid, "_insert_text_blocks", side_effect=fake_insert_text_blocks),
        ):
            real_open = fitz.open

            def selective_open(path=None, *open_args, **open_kwargs):
                # The backend reads the source through this stub; the gate
                # re-opens the generated output and needs the real reader.
                if path is not None and str(path) == str(args.input):
                    return FakeDoc()
                return real_open(path, *open_args, **open_kwargs)

            with mock.patch.object(fitz, "open", new=selective_open):
                rapid.run_rapidocr_local_backend(
                    args,
                    quality_verifier=pdf_ocr.verify_ocr_output,
                )

    def test_gate_failure_blocks_output_and_leaves_no_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = make_pdf(Path(tmpdir) / "in.pdf", ["Invoice total due"])
            output = Path(tmpdir) / "out.pdf"
            report_path = Path(tmpdir) / "quality.json"
            args = make_args(
                input=str(source),
                output=str(output),
                quality_keywords="MissingWord",
                quality_report=str(report_path),
            )

            with self.assertRaisesRegex(RuntimeError, "MissingWord"):
                self._run_backend(args, "Invoice total due")

            self.assertFalse(output.exists())

    def test_gate_pass_writes_output_and_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = make_pdf(Path(tmpdir) / "in.pdf", ["Invoice total due"])
            output = Path(tmpdir) / "out.pdf"
            report_path = Path(tmpdir) / "quality.json"
            args = make_args(
                input=str(source),
                output=str(output),
                quality_keywords="Invoice",
                quality_report=str(report_path),
            )

            self._run_backend(args, "Invoice total due")

            self.assertTrue(output.is_file())
            saved = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["keyword_hit_rate"], 1.0)
            self.assertEqual(saved["searchable_ratio"], 1.0)

    def test_gate_runs_even_when_no_text_layer_is_inserted(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = make_pdf(Path(tmpdir) / "in.pdf", ["Invoice total due"])
            output = Path(tmpdir) / "out.pdf"
            args = make_args(
                input=str(source),
                output=str(output),
                quality_keywords="MissingWord",
            )

            with self.assertRaisesRegex(RuntimeError, "MissingWord"):
                self._run_backend(args, "", rows_detected=False)

            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
