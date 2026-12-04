"""Insert or bind selected figures and captions in a Word copy."""

import argparse
import math
from pathlib import Path
import sys


def find_caption(document, caption):
    matches = [paragraph for paragraph in document.paragraphs if paragraph.text.strip() == caption]
    if len(matches) != 1:
        raise ValueError(f"题注须唯一：{caption}")
    return matches[0]


def has_inline_image(element):
    return element is not None and element.tag.endswith("}p") and bool(element.xpath(".//wp:inline//pic:pic"))


def keep_pair(picture, note):
    picture.paragraph_format.keep_with_next = True
    note.paragraph_format.keep_with_next = False
    note.paragraph_format.keep_together = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--caption", action="append", default=[], help="绑定已有图的准确题注文本")
    parser.add_argument("--insert", nargs=2, action="append", default=[], metavar=("CAPTION", "PNG_OR_JPEG"))
    parser.add_argument("--width-mm", type=float, default=160, help="新插图宽度，须符合正文可用宽度")
    args = parser.parse_args()
    try:
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.image.exceptions import UnrecognizedImageError
        from docx.opc.exceptions import PackageNotFoundError
        from docx.shared import Mm
        from docx.text.paragraph import Paragraph
    except ImportError:
        print("缺少 python-docx。请在现有文档环境安装后重试。", file=sys.stderr)
        return 1
    try:
        if args.input.resolve() == args.output.resolve() or args.output.suffix.lower() != ".docx":
            raise ValueError("请指定独立的 .docx 输出路径")
        requested = [*args.caption, *(caption for caption, _ in args.insert)]
        if not requested or len(set(requested)) != len(requested):
            raise ValueError("至少指定一条题注，每条只指定一次")
        if not math.isfinite(args.width_mm) or args.width_mm <= 0:
            raise ValueError("插图宽度须为正数")
        document = Document(args.input)
        for caption in args.caption:
            note = find_caption(document, caption)
            preceding = note._p.getprevious()
            if not has_inline_image(preceding):
                raise ValueError(f"题注前未找到独立的嵌入型图片：{caption}")
            picture = Paragraph(preceding, note._parent)
            if picture.text.strip():
                raise ValueError(f"图片与文字须分段：{caption}")
            keep_pair(picture, note)
        for caption, source in args.insert:
            note = find_caption(document, caption)
            if has_inline_image(note._p.getprevious()):
                raise ValueError(f"题注前已有图片，请改用 --caption：{caption}")
            if Path(source).suffix.lower() not in {".png", ".jpeg", ".jpg"}:
                raise ValueError(f"请传入 PNG 或 JPEG：{source}")
            picture = note.insert_paragraph_before()
            picture.alignment = WD_ALIGN_PARAGRAPH.CENTER
            picture.add_run().add_picture(source, width=Mm(args.width_mm))
            note.alignment = WD_ALIGN_PARAGRAPH.CENTER
            note.paragraph_format.first_line_indent = Mm(0)
            keep_pair(picture, note)
        document.save(args.output)
    except (ValueError, OSError, PackageNotFoundError, UnrecognizedImageError) as error:
        print(f"图注分页适配失败：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
