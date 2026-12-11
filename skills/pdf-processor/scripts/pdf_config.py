#!/usr/bin/env python3
"""OCR 配置对象：把入口参数收拢到一处，拒绝未知字段。"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from collections.abc import Callable
from typing import Any

from pdf_runtime import (
    DEFAULT_ENV_FILE_PATH,
    DEFAULT_MINERU_API_BASE_ENV,
    DEFAULT_MINERU_API_TOKEN_ENV,
    DEFAULT_MINERU_USER_TOKEN_ENV,
    DEFAULT_PADDLE_API_ENDPOINT_ENV,
    DEFAULT_PADDLE_API_KEY_ENV,
)


class ConfigError(ValueError):
    """配置字段或取值不合法。"""


@dataclass(frozen=True)
class OcrContext:
    """入口注入给后端的运行时依赖，避免后端反向导入入口。"""

    fallback_backend: Callable[[OcrConfig], None] | None = None
    quality_verifier: Callable[..., dict] | None = None


BACKENDS = ("auto", "rapidocr_local", "local_ocrmypdf", "paddle_api", "mineru_api")
MODES = ("skip", "redo", "force")
DESKEW_ENGINES = ("stream", "ocrmypdf")


@dataclass
class OcrConfig:
    """一次 OCR 请求的完整输入。

    运行时输出 `backend_used` 允许后端回写；其余字段在构造后不应被业务代码修改。
    """

    input: str
    output: str
    backend: str = "auto"
    mode: str = "skip"
    language: str = "chi_sim+eng"
    output_type: str = "pdf"
    optimize: int = 0
    skip_big: float = 50.0
    tesseract_timeout: int = 180
    jobs: int | None = None
    sidecar: str | None = None
    fast_web_view: float | None = None
    preprocessed: bool = False
    no_rotate_pages: bool = False
    no_deskew: bool = False
    no_clean: bool = False
    deskew_engine: str = "stream"
    local_ocr_pagesegmode: int | None = None
    local_ocr_oem: int | None = None
    quality_min_searchable_ratio: float = 1.0
    quality_keywords: str | None = None
    quality_min_keyword_hit_rate: float = 1.0
    quality_report: str | None = None
    quiet: bool = False
    dry_run: bool = False
    env_file: str = DEFAULT_ENV_FILE_PATH
    no_env_file: bool = False
    api_order: str | None = None
    external_api_order: list[str] | None = None
    local_only: bool = False
    allow_external_upload: bool = False
    archive_results: bool = False
    no_archive: bool = True
    paddle_model: str = "PP-OCRv6"
    paddle_api_endpoint: str | None = None
    paddle_api_endpoint_env: str = DEFAULT_PADDLE_API_ENDPOINT_ENV
    paddle_api_key_env: str = DEFAULT_PADDLE_API_KEY_ENV
    paddle_api_timeout: int = 180
    paddle_api_retries: int = 1
    paddle_api_extra_json: str | None = None
    paddle_api_protocol: str = "auto"
    no_paddle_fallback_local: bool = False
    no_photo_correct: bool = False
    paddle_vl_layout_detection: bool = True
    paddle_vl_no_layout_detection: bool = False
    paddle_vl_chart_recognition: bool = False
    paddle_vl_doc_orientation: bool = False
    paddle_vl_doc_unwarping: bool = False
    paddle_vl_layout_shape_mode: str = "rect"
    ocr_dump: str | None = None
    dump_and_pdf: bool = False
    ocr_resume: str | None = None
    corrections_file: str | None = None
    actualtext: bool = True
    no_actualtext: bool = False
    layout_dump: str | None = None
    clean_text_output: str | None = None
    mineru_api_base: str | None = None
    mineru_api_base_env: str = DEFAULT_MINERU_API_BASE_ENV
    mineru_api_token_env: str = DEFAULT_MINERU_API_TOKEN_ENV
    mineru_user_token_env: str = DEFAULT_MINERU_USER_TOKEN_ENV
    mineru_api_timeout: int = 180
    mineru_poll_interval: int = 2
    mineru_poll_timeout: int = 1800
    mineru_model_version: str = ""
    mineru_language: str = ""
    mineru_enable_formula: bool = False
    mineru_enable_table: bool = False
    mineru_api_extra_json: str | None = None
    paddle_lang: str = ""
    paddle_profile: str = "auto"
    paddle_long_doc_pages: int = 60
    paddle_dpi: int = 300
    paddle_det_limit_side_len: int = 1536
    paddle_det_model_name: str = ""
    paddle_rec_model_name: str = ""
    paddle_min_score: float = 0.5
    paddle_skip_text_min_chars: int = 1
    paddle_textline_orientation: bool = False
    paddle_use_gpu: bool = False
    no_paddle_cjk_space_normalize: bool = False
    keep_paddle_model_source_check: bool = False
    paddle_model_source: str | None = None
    paddle_dpi_user_set: bool = False
    paddle_det_limit_user_set: bool = False
    rapid_dpi: int = 300
    rapid_min_score: float = 0.5
    rapid_skip_text_min_chars: int = 1
    original_input: str | None = None
    preprocess_meta: dict[str, Any] | None = None
    backend_used: str | None = None
    quality_report_data: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.backend not in BACKENDS:
            raise ConfigError(
                f"未知 OCR 后端: {self.backend}；可选值: {', '.join(BACKENDS)}"
            )
        if self.mode not in MODES:
            raise ConfigError(f"未知 OCR 模式: {self.mode}；可选值: {', '.join(MODES)}")
        if self.deskew_engine not in DESKEW_ENGINES:
            raise ConfigError(
                f"未知纠偏实现: {self.deskew_engine}；可选值: {', '.join(DESKEW_ENGINES)}"
            )
        if not self.input or not self.output:
            raise ConfigError("input 和 output 不能为空")

    @classmethod
    def from_kwargs(cls, kwargs: dict[str, Any]) -> "OcrConfig":
        field_names = {field.name for field in dataclasses.fields(cls)}
        unknown = sorted(set(kwargs) - field_names)
        if unknown:
            raise ConfigError(f"未知 OCR 配置项: {', '.join(unknown)}")
        values = dict(kwargs)
        values.setdefault("no_archive", not bool(values.get("archive_results", False)))
        values.setdefault("paddle_dpi_user_set", "paddle_dpi" in kwargs)
        values.setdefault(
            "paddle_det_limit_user_set", "paddle_det_limit_side_len" in kwargs
        )
        return cls(**values)

    @classmethod
    def from_namespace(
        cls, namespace: Any, overrides: dict[str, Any] | None = None
    ) -> "OcrConfig":
        field_names = {field.name for field in dataclasses.fields(cls)}
        values = {
            name: getattr(namespace, name)
            for name in field_names
            if hasattr(namespace, name)
        }
        values.update(overrides or {})
        return cls.from_kwargs(values)
