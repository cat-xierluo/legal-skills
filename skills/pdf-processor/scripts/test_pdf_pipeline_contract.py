#!/usr/bin/env python3
"""Entry-point contract tests for the PDF OCR pipeline."""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import fitz
from PIL import Image, ImageDraw

from pdf_config import ConfigError, OcrConfig


SCRIPT_DIR = Path(__file__).parent


def load_pdf_ocr_module():
    spec = importlib.util.spec_from_file_location(
        "pdf_ocr_contract", SCRIPT_DIR / "pdf_ocr.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load pdf_ocr.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_digital_pdf(path: Path) -> None:
    with fitz.open() as document:
        page = document.new_page(width=595, height=842)
        page.insert_text((72, 100), "SERVICE AGREEMENT", fontsize=14)
        document.save(path)


def make_skewed_scan_pdf(path: Path) -> None:
    image = Image.new("RGB", (1200, 1600), "white")
    draw = ImageDraw.Draw(image)
    draw.text((120, 160), "SERVICE AGREEMENT", fill="black")
    draw.text((120, 240), "Contract terms and payment", fill="black")
    image = image.rotate(1.5, resample=Image.BICUBIC, expand=True, fillcolor="white")
    with tempfile.TemporaryDirectory() as image_dir:
        image_path = Path(image_dir) / "page.png"
        image.save(image_path)
        with fitz.open() as document:
            page = document.new_page(width=595, height=842)
            page.insert_image(page.rect, filename=str(image_path))
            document.save(path)


def run_cli(script: str, source: Path, output: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            script,
            "-i",
            str(source),
            "-o",
            str(output),
            "--local-only",
            "--no-env-file",
            *extra,
        ],
        cwd=SCRIPT_DIR,
        capture_output=True,
        text=True,
        timeout=120,
    )


class OcrConfigTest(unittest.TestCase):
    def test_unknown_field_fails_closed(self):
        with self.assertRaisesRegex(ConfigError, "未知 OCR 配置项: typo"):
            OcrConfig.from_kwargs(
                {"input": "in.pdf", "output": "out.pdf", "typo": True}
            )

    def test_namespace_copies_matching_fields_and_overrides(self):
        from types import SimpleNamespace

        namespace = SimpleNamespace(
            backend="rapidocr_local",
            mode="skip",
            language="chi_sim+eng",
            quiet=True,
            dpi=200,
        )
        config = OcrConfig.from_namespace(
            namespace,
            overrides={"input": "in.pdf", "output": "out.pdf", "preprocessed": True},
        )
        self.assertEqual(config.backend, "rapidocr_local")
        self.assertEqual(config.language, "chi_sim+eng")
        self.assertTrue(config.preprocessed)
        self.assertFalse(hasattr(config, "dpi"))

    def test_runtime_fields_are_declared(self):
        field_names = {field.name for field in dataclasses.fields(OcrConfig)}
        for name in ("external_api_order", "quality_report_data", "backend_used"):
            self.assertIn(name, field_names)

    def test_cli_defaults_match_config_defaults(self):
        pdf_ocr = load_pdf_ocr_module()
        parser = pdf_ocr.build_parser()
        args = parser.parse_args(["-i", "in.pdf", "-o", "out.pdf"])
        config = OcrConfig(input="in.pdf", output="out.pdf")
        cases = {
            "backend": "backend",
            "mode": "mode",
            "language": "language",
            "output_type": "output_type",
            "optimize": "optimize",
            "skip_big": "skip_big",
            "tesseract_timeout": "tesseract_timeout",
            "preprocessed": "preprocessed",
            "no_deskew": "no_deskew",
            "deskew_engine": "deskew_engine",
            "quality_min_searchable_ratio": "quality_min_searchable_ratio",
            "quality_min_keyword_hit_rate": "quality_min_keyword_hit_rate",
            "quiet": "quiet",
            "dry_run": "dry_run",
            "local_only": "local_only",
            "paddle_model": "paddle_model",
            "paddle_api_timeout": "paddle_api_timeout",
            "paddle_api_retries": "paddle_api_retries",
            "paddle_api_protocol": "paddle_api_protocol",
            "mineru_api_timeout": "mineru_api_timeout",
            "mineru_poll_interval": "mineru_poll_interval",
            "mineru_poll_timeout": "mineru_poll_timeout",
            "mineru_model_version": "mineru_model_version",
            "mineru_language": "mineru_language",
            "rapid_dpi": "rapid_dpi",
            "rapid_min_score": "rapid_min_score",
            "rapid_skip_text_min_chars": "rapid_skip_text_min_chars",
        }
        for field in cases.values():
            self.assertEqual(
                getattr(args, field),
                getattr(config, field),
                f"CLI default differs from OcrConfig for {field}",
            )


class QualityReportTest(unittest.TestCase):
    def test_report_has_schema_version(self):
        from pdf_quality import QualityGate

        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "in.pdf"
            output = Path(tmpdir) / "out.pdf"
            report_path = Path(tmpdir) / "report.json"
            make_digital_pdf(source)
            make_digital_pdf(output)
            report = QualityGate(quality_report=report_path, quiet=True).verify(
                source, output
            )
            self.assertEqual(report.schema_version, 1)
            saved = json.loads(report_path.read_text())
            self.assertEqual(saved["schema_version"], 1)
            self.assertEqual(saved["input_page_count"], 1)


def local_ocr_available() -> bool:
    try:
        import rapidocr  # noqa: F401

        return True
    except Exception:
        pass
    return shutil.which("ocrmypdf") is not None


@unittest.skipUnless(local_ocr_available(), "需要本地 RapidOCR 或 ocrmypdf")
class EntryDeskewContractTest(unittest.TestCase):
    def test_both_entries_deskew_scanned_pdf(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "skewed.pdf"
            make_skewed_scan_pdf(source)
            for script in ("pdf-ocr.py", "pdf-preprocess-ocr.py"):
                with self.subTest(script=script):
                    output = Path(tmpdir) / f"{script}.out.pdf"
                    run = run_cli(script, source, output)
                    self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                    self.assertIn("[原图倾斜矫正]", run.stdout)
                    self.assertTrue(output.is_file())
                    with fitz.open(output) as document:
                        self.assertGreater(len(document[0].get_text().strip()), 0)

    def test_both_entries_preserve_digital_pdf_without_deskew(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "digital.pdf"
            make_digital_pdf(source)
            for script in ("pdf-ocr.py", "pdf-preprocess-ocr.py"):
                with self.subTest(script=script):
                    output = Path(tmpdir) / f"{script}.out.pdf"
                    run = run_cli(script, source, output)
                    self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                    self.assertNotIn("[原图倾斜矫正]", run.stdout)
                    with fitz.open(output) as document:
                        self.assertIn("SERVICE AGREEMENT", document[0].get_text())


if __name__ == "__main__":
    unittest.main()
