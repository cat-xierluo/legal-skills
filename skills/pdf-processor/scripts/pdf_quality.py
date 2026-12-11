#!/usr/bin/env python3
"""OCR 交付质量门禁：提取、关键词校验和结构化验收报告。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from pdf_runtime import normalize_text_for_keyword


REPORT_SCHEMA_VERSION = 1


def keyword_matches_text(keyword: str, text: str) -> bool:
    """判断关键词是否出现在 OCR 文本中。"""
    normalized_keyword = normalize_text_for_keyword(keyword)
    return bool(normalized_keyword) and normalized_keyword in normalize_text_for_keyword(text)


def extract_pdf_text(pdf_path: Path) -> tuple[list[str], str]:
    """提取每页文本和全文。"""
    try:
        import fitz
    except ImportError:
        fitz = None

    if fitz is not None:
        # PyMuPDF decodes Identity-H CJK layers without the leading NUL that some
        # pypdf versions emit, so keyword checks see the real characters.
        with fitz.open(str(pdf_path)) as document:
            pages = [page.get_text("text") or "" for page in document]
    else:
        import pypdf

        reader = pypdf.PdfReader(str(pdf_path))
        pages = [page.extract_text() or "" for page in reader.pages]
    return pages, "\n".join(pages)


def get_pdf_page_count(pdf_path: Path) -> int:
    """只读取页数，不对 OCR 前文件做无意义的全文提取。"""
    import pypdf

    return len(pypdf.PdfReader(str(pdf_path)).pages)


def searchable_chars(text: str) -> int:
    """Count characters that a reader could actually select, ignoring layout whitespace."""
    return len(re.sub(r"\s+", "", text or ""))


@dataclass(frozen=True)
class QualityReport:
    """一次 OCR 交付的可序列化验收结果。"""

    input_pdf: str
    output_pdf: str
    input_page_count: int
    total_pages: int
    searchable_pages: int
    sparse_pages: tuple[int, ...]
    searchable_ratio: float
    keyword_total: int
    keyword_hit_rate: float | None
    keyword_hits: tuple[dict, ...]
    runtime_sec: float | None
    schema_version: int = REPORT_SCHEMA_VERSION
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        data = {
            "schema_version": self.schema_version,
            "input_pdf": self.input_pdf,
            "output_pdf": self.output_pdf,
            "input_page_count": self.input_page_count,
            "total_pages": self.total_pages,
            "searchable_pages": self.searchable_pages,
            "sparse_pages": list(self.sparse_pages),
            "searchable_ratio": self.searchable_ratio,
            "keyword_total": self.keyword_total,
            "keyword_hit_rate": self.keyword_hit_rate,
            "keyword_hits": list(self.keyword_hits),
            "runtime_sec": self.runtime_sec,
        }
        data.update(self.extra)
        return data


class QualityGate:
    """对生成的双层 PDF 做页数、可检索性和关键词验收。"""

    def __init__(
        self,
        *,
        min_searchable_ratio: float = 1.0,
        keywords=(),
        min_keyword_hit_rate: float = 1.0,
        quality_report: str | Path | None = None,
        quiet: bool = False,
    ):
        self.min_searchable_ratio = min_searchable_ratio
        self.keywords = tuple(keywords or ())
        self.min_keyword_hit_rate = min_keyword_hit_rate
        self.quality_report = quality_report
        self.quiet = quiet

    def verify(
        self,
        input_pdf,
        output_pdf,
        *,
        runtime_sec: float | None = None,
        reported_output_path=None,
        extra: dict | None = None,
    ) -> QualityReport:
        source_path, output_path = Path(input_pdf), Path(output_pdf)
        if not output_path.is_file() or output_path.stat().st_size == 0:
            raise RuntimeError("本地 OCR 未生成有效的输出 PDF")

        expected_pages = get_pdf_page_count(source_path)
        try:
            pages, full_text = extract_pdf_text(output_path)
        except Exception as error:
            raise RuntimeError(f"OCR 输出无法读取，原输出未替换：{error}") from error
        if expected_pages != len(pages) or not pages:
            raise RuntimeError(
                f"OCR 页数校验失败：输入 {expected_pages} 页，输出 {len(pages)} 页"
            )

        sparse_pages = tuple(
            index + 1
            for index, text in enumerate(pages)
            if searchable_chars(text) < 10
        )
        searchable_ratio = (len(pages) - len(sparse_pages)) / len(pages)
        if searchable_ratio < self.min_searchable_ratio:
            raise RuntimeError(
                "本地 OCR 质量门禁未通过："
                f"可检索页 {searchable_ratio:.2%}，低于 {self.min_searchable_ratio:.2%}；"
                f"文本过少页：{','.join(map(str, sparse_pages))}。"
                "原件已保留，请复查这些页面或调整 OCR 参数后重试。"
            )

        unique_keywords = list(dict.fromkeys(k for k in self.keywords if k))
        keyword_hits = tuple(
            {"keyword": keyword, "hit": keyword_matches_text(keyword, full_text)}
            for keyword in unique_keywords
        )
        keyword_hit_rate = (
            sum(hit["hit"] for hit in keyword_hits) / len(keyword_hits)
            if keyword_hits
            else None
        )
        if keyword_hit_rate is not None and keyword_hit_rate < self.min_keyword_hit_rate:
            missed = [hit["keyword"] for hit in keyword_hits if not hit["hit"]]
            raise RuntimeError(
                "本地 OCR 质量门禁未通过："
                f"关键词命中率 {keyword_hit_rate:.2%}，低于 {self.min_keyword_hit_rate:.2%}；"
                f"未命中：{'、'.join(missed)}。"
            )

        report = QualityReport(
            input_pdf=str(source_path),
            output_pdf=str(reported_output_path or output_path),
            input_page_count=expected_pages,
            total_pages=len(pages),
            searchable_pages=len(pages) - len(sparse_pages),
            sparse_pages=sparse_pages,
            searchable_ratio=searchable_ratio,
            keyword_total=len(keyword_hits),
            keyword_hit_rate=keyword_hit_rate,
            keyword_hits=keyword_hits,
            runtime_sec=runtime_sec,
            extra=dict(extra or {}),
        )
        if self.quality_report:
            report_path = Path(self.quality_report)
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(
                json.dumps(report.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        if not self.quiet:
            print("\nOCR 质量门禁:")
            print(f"  页数: {len(pages)}/{expected_pages}")
            print(
                f"  可检索页: {len(pages) - len(sparse_pages)}/{len(pages)} "
                f"({searchable_ratio:.2%})"
            )
            if keyword_hit_rate is not None:
                print(f"  关键词命中: {keyword_hit_rate:.2%}")
            if self.quality_report:
                print(f"  验收记录: {self.quality_report}")
        return report


def verify_ocr_output(
    input_pdf,
    output_pdf,
    *,
    min_searchable_ratio=1.0,
    keywords=(),
    min_keyword_hit_rate=1.0,
    quality_report=None,
    runtime_sec=None,
    quiet=False,
    reported_output_path=None,
    extra=None,
) -> dict:
    """兼容旧回调：返回可序列化报告。"""
    gate = QualityGate(
        min_searchable_ratio=min_searchable_ratio,
        keywords=keywords,
        min_keyword_hit_rate=min_keyword_hit_rate,
        quality_report=quality_report,
        quiet=quiet,
    )
    return gate.verify(
        input_pdf,
        output_pdf,
        runtime_sec=runtime_sec,
        reported_output_path=reported_output_path,
        extra=extra,
    ).to_dict()
