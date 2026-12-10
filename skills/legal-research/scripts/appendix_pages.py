#!/usr/bin/env python3
"""Plan continuous appendix pages and check the standard court PDF references."""
import argparse
import re
from itertools import accumulate
from pathlib import Path

from pypdf import PdfReader


def ranges(files):
    lengths = [len(PdfReader(path).pages) for path in files]
    if any(length == 0 for length in lengths):
        raise ValueError("附件 PDF 为空")
    ends = list(accumulate(lengths))
    return [(order, start + 1, end)
            for order, (start, end) in enumerate(zip([0, *ends[:-1]], ends), 1)]


def reference(order, start, end):
    page = str(start) if start == end else f"{start}—{end}"
    return f"附件{order}第{page}页"


def verify(path, body_pages, expected, files):
    doc = PdfReader(path)
    if len(doc.pages) != body_pages + expected[-1][2]:
        raise ValueError("合并页数与报告页数及附件计划不符")
    body = "".join("".join(page.extract_text().split()) for page in doc.pages[:body_pages])
    pattern = r"附件(\d+)第(\d+)(?:[—–-](\d+))?页"
    cited = {(int(n), int(a), int(b or a)) for n, a, b in re.findall(pattern, body)}
    if cited != set(expected):
        needed = "、".join(reference(*row) for row in expected)
        raise ValueError(f"正文引用与计划不一致，核对 {needed}")
    pages_to_review = []
    for (order, start, end), original in zip(expected, files, strict=True):
        source = PdfReader(original)
        for offset, printed_page in enumerate(range(start, end + 1)):
            page = doc.pages[body_pages + printed_page - 1]
            text = page.extract_text().strip()
            header = f"附件{order}第{printed_page}页"
            header_pattern = rf"附\s*件\s*{order}\s*第\s*{printed_page}\s*页"
            first = re.match(header_pattern, text)
            last = re.search(rf"{header_pattern}$", text)
            if not first and not last:
                raise ValueError(f"合并件物理第{body_pages + printed_page}页未提取到页眉 {header}")
            original_text = source.pages[offset].extract_text().strip()
            if not original_text:
                pages_to_review.append(header)
                continue
            if first and text[first.end():].strip() == original_text:
                continue
            if last and text[:last.start()].strip() == original_text:
                continue
            raise ValueError(f"{header}的可提取正文与对应文件不符")
    if pages_to_review:
        raise ValueError(f"原页无可提取文字，须逐页目视核对：{'、'.join(pages_to_review)}")
    print(f"页码、页眉及可提取文字核对通过，报告 {body_pages} 页，附件连续 {expected[-1][2]} 页")


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("页数必须是正整数")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="列出附件册页码")
    check = commands.add_parser("verify", help="核对成品 PDF 引用及页眉文本")
    check.add_argument("--report-pages", type=positive_int, required=True)
    check.add_argument("combined", type=Path)
    for command in (plan, check):
        command.add_argument("attachments", type=Path, nargs="+")
    args = parser.parse_args()
    expected = ranges(args.attachments)
    if args.command == "plan":
        for row, path in zip(expected, args.attachments, strict=True):
            print(f"{reference(*row)}\t{path.name}")
    else:
        verify(args.combined, args.report_pages, expected, args.attachments)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
