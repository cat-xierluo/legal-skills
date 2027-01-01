#!/usr/bin/env python3
"""
发票 PDF 批量文本提取。

用 pdftotext (poppler) 提取文本层，逐文件分隔输出，供 AI 解析字段。
仅负责"提取文本"，字段解析由 AI 完成（发票格式多样，正则易碎）。
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path


def extract_one(pdf_path: Path) -> str:
    """提取单个 PDF 的文本层，返回纯文本。"""
    result = subprocess.run(
        ["pdftotext", "-layout", str(pdf_path), "-"],
        capture_output=True,
        text=True,
    )
    result.check_returncode()
    return result.stdout


def collect_pdfs(inputs):
    """清点明确输入；按规范路径去重，不以漏项后的局部成功代表完整。"""
    pdfs = {}
    issues = []

    def add_pdf(path):
        try:
            if not path.is_file():
                issues.append((path, "不是可用的 PDF 文件"))
                return
            identity = path.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            issues.append((path, f"无法核对 PDF 路径：{type(exc).__name__}"))
            return
        # Keep one representative of the same path without deduplicating by
        # filename or content (different source files may have equal bytes).
        pdfs.setdefault(identity, path)

    for inp in inputs:
        p = Path(inp)
        try:
            p = p.expanduser()
            if p.is_dir():
                children = sorted(child for child in p.iterdir()
                                  if child.suffix.lower() == ".pdf" and not child.is_dir())
                if not children:
                    issues.append((p, "目录一级未找到 PDF 文件"))
                for child in children:
                    add_pdf(child)
            elif p.suffix.lower() == ".pdf":
                add_pdf(p)
            else:
                issues.append((p, "输入不是 PDF 文件或目录"))
        except (OSError, RuntimeError) as exc:
            issues.append((p, f"无法清点输入：{type(exc).__name__}"))
    return sorted(pdfs.values()), issues


def main():
    parser = argparse.ArgumentParser(
        description="批量提取发票 PDF 文本（pdftotext 封装）"
    )
    parser.add_argument(
        "inputs",
        nargs="+",
        help="PDF 文件路径或目录（可多个）",
    )
    args = parser.parse_args()

    if not shutil.which("pdftotext"):
        print("❌ 缺少依赖: pdftotext (poppler)")
        print("   macOS:   brew install poppler")
        print("   Linux:   sudo apt-get install poppler-utils")
        print("   或改用 legal-ocr / pdf skill 做 OCR")
        raise SystemExit(1)

    pdfs, input_issues = collect_pdfs(args.inputs)
    if input_issues:
        print(f"输入清点未完成 {len(input_issues)} 项：", file=sys.stderr)
        for path, reason in input_issues:
            print(f"- {path}：{reason}", file=sys.stderr)
    if not pdfs:
        print("未找到 PDF 文件。")
        raise SystemExit(1)

    failed = []
    for i, pdf in enumerate(pdfs, 1):
        print(f"========== [{i}/{len(pdfs)}] {pdf.name} ==========")
        try:
            text = extract_one(pdf)
        except (subprocess.CalledProcessError, OSError, UnicodeError) as exc:
            reason = f"退出码 {exc.returncode}" if isinstance(exc, subprocess.CalledProcessError) else type(exc).__name__
            print(f"[提取失败：{reason}，请核对文件后重试]\n")
            failed.append(pdf)
            continue
        if text.strip():
            print(text)
        else:
            print("[无文本层，疑似扫描件，请改用 legal-ocr / pdf skill 做 OCR]")
        print()
    if failed:
        print(f"提取失败 {len(failed)}/{len(pdfs)}：", file=sys.stderr)
        for pdf in failed:
            print(f"- {pdf}", file=sys.stderr)
    return 1 if failed or input_issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
