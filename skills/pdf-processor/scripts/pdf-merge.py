#!/usr/bin/env python3
"""
PDF 合并工具 - 支持添加页码序号

功能:
1. 合并多个 PDF 文件
2. 可选添加页码序号（每个文件编号 1、2、3...）
3. 支持自定义页码位置和样式

页码添加逻辑复用 pdf-add-page-numbers.py
"""

import sys
import argparse
import os
import tempfile
from pathlib import Path
import importlib.util

try:
    import fitz  # PyMuPDF
    from pypdf import PdfWriter
except ImportError as e:
    print(f"错误: 缺少必需的依赖 - {e}")
    print("\n请运行以下命令安装:")
    print("  pip install pymupdf pypdf")
    sys.exit(1)

# 导入页码添加模块
script_dir = Path(__file__).parent
spec = importlib.util.spec_from_file_location("pdf_add_page_numbers",
                                              script_dir / "pdf-add-page-numbers.py")
pdf_add_page_numbers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pdf_add_page_numbers)

add_page_numbers_external = pdf_add_page_numbers.add_page_numbers


def read_pdf_page_count(path):
    """Count a requested readable PDF; reject any skipped/empty input."""
    path = Path(path)
    if path.suffix.lower() != ".pdf" or not path.is_file():
        raise ValueError(f"输入不是已存在的 PDF 文件: {path}")
    with fitz.open(path) as doc:
        if not doc.is_pdf or doc.needs_pass or len(doc) == 0:
            raise ValueError(f"输入不是可读、非空 PDF，须先确认处理方式: {path}")
        return len(doc)


def publish_unique_pdf(temporary, requested):
    """Publish the completed file exclusively under the first available name."""
    index = 0
    while True:
        target = requested if index == 0 else requested.with_name(
            f"{requested.stem}_{index}{requested.suffix}"
        )
        try:
            # Avoid following existing or broken symlinks and avoid a race
            # between probing the filename and publishing a complete PDF.
            os.link(temporary, target)
            return target
        except FileExistsError:
            index += 1


def merge_pdfs_with_numbering(input_files, output_file, add_numbers=True, position='bottom-right',
                               font_size=10, per_file_numbering=True):
    """
    合并多个 PDF 文件，并可选添加页码

    Args:
        input_files: 输入 PDF 文件列表
        output_file: 请求的输出 PDF 路径（重名自动编号，返回实际路径）
        add_numbers: 是否添加页码
        position: 页码位置
        font_size: 字体大小
        per_file_numbering: True=每个文件独立编号(1,2,3...); False=全局连续编号
    """
    print("=" * 60)
    print("PDF 合并工具")
    print("=" * 60)

    # Every requested attachment must participate. An unreadable/missing
    # input must stop the whole merge instead of silently producing a partial one.
    valid_files = [str(Path(file_path).expanduser()) for file_path in input_files]
    if not valid_files:
        raise ValueError("至少需要一个输入 PDF")
    requested = Path(output_file).expanduser()
    if requested.suffix.lower() != ".pdf":
        raise ValueError("输出文件扩展名须为 .pdf")
    requested = requested.parent.resolve() / requested.name
    page_counts = [read_pdf_page_count(file_path) for file_path in valid_files]

    print(f"\n准备合并 {len(valid_files)} 个文件:")
    for i, file_path in enumerate(valid_files, 1):
        print(f"  {i}. {Path(file_path).name}")

    # 如果需要添加页码，先处理每个文件
    if add_numbers:
        print(f"\n{'=' * 60}")
        print(f"步骤 1/2: 为每个文件添加页码序号")
        print(f"{'=' * 60}")

        temp_dir_handle = tempfile.TemporaryDirectory(prefix="pdf_merge_")
        temp_dir = Path(temp_dir_handle.name)
        temp_files = []
        cumulative_pages = 0

        try:
            for i, file_path in enumerate(valid_files, 1):
                page_count = page_counts[i - 1]

                temp_file = temp_dir / f"numbered_{i}.pdf"

                if per_file_numbering:
                    print(f"文件 {i}/{len(valid_files)}: {Path(file_path).name} ({page_count} 页) - 编号 1~{page_count}")
                    add_page_numbers_external(file_path, str(temp_file), position=position,
                                             font_size=font_size, start_num=1)
                else:
                    # 全局连续编号
                    start_num = cumulative_pages + 1
                    end_num = start_num + page_count - 1
                    print(f"文件 {i}/{len(valid_files)}: {Path(file_path).name} ({page_count} 页) - 编号 {start_num}~{end_num}")
                    add_page_numbers_external(file_path, str(temp_file), position=position,
                                             font_size=font_size, start_num=start_num)

                if read_pdf_page_count(temp_file) != page_count:
                    raise ValueError(f"编号后的 PDF 页数与输入不一致: {Path(file_path).name}")
                temp_files.append(str(temp_file))
                cumulative_pages += page_count
        except Exception:
            temp_dir_handle.cleanup()
            raise

        # 使用添加了页码的临时文件进行合并
        files_to_merge = temp_files
    else:
        files_to_merge = valid_files

    # 合并 PDF
    print(f"\n{'=' * 60}")
    print(f"步骤 {'2/2' if add_numbers else '1/1'}: 合并 PDF 文件")
    print(f"{'=' * 60}")

    writer = PdfWriter()

    try:
        for i, file_path in enumerate(files_to_merge, 1):
            print(f"添加文件 {i}/{len(files_to_merge)}: {Path(valid_files[i-1]).name}")
            previous_pages = len(writer.pages)
            writer.append(file_path)
            if len(writer.pages) - previous_pages != page_counts[i - 1]:
                raise ValueError(f"合并追加页数与输入不一致: {Path(valid_files[i-1]).name}")

        # Serialize to a unique temporary file on the same filesystem. A
        # failed write or page-count check must never overwrite any material.
        requested.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".pdf-merge-", suffix=".pdf", dir=requested.parent)
        temporary = Path(temp_name)
        try:
            with os.fdopen(fd, "wb") as output_stream:
                writer.write(output_stream)
                output_stream.flush()
                os.fsync(output_stream.fileno())
            total_pages = read_pdf_page_count(temporary)
            if total_pages != sum(page_counts):
                raise ValueError(f"合并后页数 {total_pages} 与输入总页数 {sum(page_counts)} 不一致")
            output_file = publish_unique_pdf(temporary, requested)
        finally:
            temporary.unlink(missing_ok=True)
    finally:
        writer.close()
        if add_numbers:
            temp_dir_handle.cleanup()

    print(f"\n{'=' * 60}")
    print("合并完成!")
    print(f"{'=' * 60}")
    print(f"文件数量: {len(valid_files)}")
    print(f"总页数: {total_pages}")
    if add_numbers:
        numbering_mode = "每个文件独立编号 (1, 2, 3...)" if per_file_numbering else "全局连续编号"
        print(f"页码模式: {numbering_mode}")
        print(f"页码位置: {position}")
    print(f"输出文件: {output_file}")
    print(f"{'=' * 60}")
    return output_file


def main():
    parser = argparse.ArgumentParser(
        description='PDF 合并工具 - 支持添加页码序号',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 基本合并（不添加页码）
  python pdf-merge.py -i file1.pdf file2.pdf file3.pdf -o merged.pdf

  # 合并并添加页码（每个文件独立编号：1,2,3...）
  python pdf-merge.py -i file1.pdf file2.pdf file3.pdf -o merged.pdf --add-numbers

  # 合并并添加页码（全局连续编号）
  python pdf-merge.py -i file1.pdf file2.pdf -o merged.pdf --add-numbers --continuous

  # 自定义页码位置
  python pdf-merge.py -i file1.pdf file2.pdf -o merged.pdf --add-numbers --position bottom-center

  # 自定义字体大小
  python pdf-merge.py -i file1.pdf file2.pdf -o merged.pdf --add-numbers --font-size 12

页码位置选项:
  - bottom-right   (右下角，默认)
  - bottom-center  (底部居中)
  - bottom-left    (左下角)
  - top-right      (右上角)
  - top-center     (顶部居中)
  - top-left       (左上角)
        """
    )

    parser.add_argument('--input', '-i', nargs='+', required=True,
                        help='输入 PDF 文件列表（用空格分隔）')
    parser.add_argument('--output', '-o', required=True,
                        help='输出 PDF 文件（重名自动加序号）')
    parser.add_argument('--add-numbers', action='store_true',
                        help='添加页码序号')
    parser.add_argument('--continuous', action='store_true',
                        help='使用全局连续编号（默认每个文件独立编号）')
    parser.add_argument('--position', default='bottom-right',
                        choices=['bottom-right', 'bottom-center', 'bottom-left',
                                'top-right', 'top-center', 'top-left'],
                        help='页码位置（默认: bottom-right）')
    parser.add_argument('--font-size', type=int, default=10,
                        help='页码字体大小（默认: 10）')

    args = parser.parse_args()

    try:
        merge_pdfs_with_numbering(
            args.input,
            args.output,
            add_numbers=args.add_numbers,
            position=args.position,
            font_size=args.font_size,
            per_file_numbering=not args.continuous
        )
    except Exception as e:
        print(f"\n错误: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
