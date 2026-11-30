#!/usr/bin/env python3
"""按连续页段把一份 PDF 拆分为多份独立文件，保留原始页面内容。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    import fitz
except ImportError as error:
    raise SystemExit(
        "缺少依赖 PyMuPDF，请先安装：pip install pymupdf\n"
        f"原始错误: {error}"
    ) from error


def parse_ranges(raw: str, total_pages: int) -> list[tuple[int, int]]:
    """Parse ``1-1,2-4`` into inclusive ranges that must cover every page once."""
    ranges: list[tuple[int, int]] = []
    for token in raw.split(","):
        token = token.strip()
        if not token:
            continue
        try:
            start_text, _, end_text = token.partition("-")
            start = int(start_text)
            end = int(end_text) if end_text else start
        except ValueError as error:
            raise ValueError(f"页段格式错误: {token}；应形如 1-1,2-4,5-7") from error
        if start < 1 or end < start or end > total_pages:
            raise ValueError(f"页段超出范围: {token}；文档共 {total_pages} 页")
        ranges.append((start, end))
    if not ranges:
        raise ValueError("至少需要一个页段")
    covered = [page for start, end in ranges for page in range(start, end + 1)]
    if sorted(covered) != list(range(1, total_pages + 1)):
        raise ValueError("页段必须完整覆盖文档且不重叠")
    return ranges


def unique_output_path(directory: Path, stem: str) -> Path:
    """Return a free path, adding ``_1``/``_2`` instead of overwriting a file."""
    candidate = directory / f"{stem}.pdf"
    suffix = 1
    while candidate.exists():
        candidate = directory / f"{stem}_{suffix}.pdf"
        suffix += 1
    return candidate


def split_pdf(
    input_path: str | Path,
    output_dir: str | Path,
    ranges: str,
    names: list[str] | None = None,
) -> list[Path]:
    """Split ``input_path`` into one PDF per range and return the written files."""
    source = Path(input_path)
    directory = Path(output_dir)
    labels = [name.strip() for name in (names or []) if name.strip()]

    with fitz.open(source) as document:
        parsed = parse_ranges(ranges, len(document))
        if labels and len(labels) != len(parsed):
            raise ValueError("--names 数量必须与页段数量一致")

        directory.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []
        for index, (start, end) in enumerate(parsed, start=1):
            stem = labels[index - 1] if labels else f"{source.stem}_p{start}-{end}"
            target = unique_output_path(directory, stem)
            with fitz.open() as part:
                part.insert_pdf(document, from_page=start - 1, to_page=end - 1)
                part.set_metadata(
                    {
                        "title": stem,
                        "producer": document.metadata.get("producer", ""),
                    }
                )
                part.save(target, garbage=3)
            written.append(target)
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description="按连续页段拆分 PDF，不修改原文件")
    parser.add_argument("--input", "-i", required=True, help="输入 PDF")
    parser.add_argument("--output-dir", "-o", required=True, help="输出目录")
    parser.add_argument("--ranges", required=True, help="连续页段，如 1-1,2-4,5-7")
    parser.add_argument("--names", help="各段文件名，逗号分隔，不含扩展名")
    args = parser.parse_args()

    names = [name.strip() for name in (args.names or "").split(",") if name.strip()]
    try:
        written = split_pdf(args.input, args.output_dir, args.ranges, names)
    except Exception as error:
        print(f"拆分失败: {error}", file=sys.stderr)
        return 1

    for target in written:
        with fitz.open(target) as part:
            print(f"已生成 {target}（{len(part)} 页）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
