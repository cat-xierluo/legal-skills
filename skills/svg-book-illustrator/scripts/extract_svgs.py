#!/usr/bin/env python3
"""从 Markdown 文件中提取内联 SVG 并保存为独立文件。

用法：
    python extract_svgs.py <markdown_file> [<markdown_file> ...] [--output <output_dir>]

示例：
    python extract_svgs.py manuscript/方法篇/ch06.md --output manuscript/方法篇/figures/
"""
import argparse
import re
import sys
from pathlib import Path


SVG_OPEN = re.compile(r'<svg\b[^>]*>')
SVG_CLOSE = re.compile(r'</svg>')
FIG_CAPTION = re.compile(r'^\*\*图\s+(\d+)-(\d+)[:：]\s*(.+?)\*\*')
PLACEHOLDER = re.compile(r'\[\[FIG:(\d+):([^\]]+)\]\]')


def find_svgs(content):
    """找到所有 <svg>...</svg> 块及其起止位置。"""
    blocks = []
    pos = 0
    while True:
        m_open = SVG_OPEN.search(content, pos)
        if not m_open:
            break
        m_close = SVG_CLOSE.search(content, m_open.end())
        if not m_close:
            break
        end = m_close.end()
        blocks.append((m_open.start(), end, content[m_open.start():end]))
        pos = end
    return blocks


def find_caption(content, svg_end):
    """找到 SVG 块紧随的图注行，返回 (章节号, 序号, 标题) 或 None。"""
    after = content[svg_end:].lstrip('\n')
    first_line = after.split('\n', 1)[0].strip()
    m = FIG_CAPTION.match(first_line)
    if m:
        return m.group(1), m.group(2), m.group(3)
    return None


def slugify(text, max_len=40):
    text = re.sub(r'[\\/:*?"<>|#\s]+', '-', text.strip())
    text = re.sub(r'-{2,}', '-', text)
    text = text.strip('-')
    return text[:max_len]


def extract_many(source_paths, output_dir, dry_run=False):
    """先对全部输入检查图号与目标路径，再创建任何输出。"""
    output = Path(output_dir)
    planned = []
    numbers = {}
    paths = {}
    if output.exists() and not output.is_dir():
        raise ValueError(f'输出路径不是目录: {output}')
    if output.is_dir():
        for existing in output.iterdir():
            paths[existing.name.casefold()] = f'已有输出 {existing}'
            match = re.fullmatch(r'ch(\d+)-fig(\d+)-.*\.svg', existing.name, re.I)
            if match:
                numbers[(int(match.group(1)), int(match.group(2)))] = f'已有输出 {existing}'
    for source_path in source_paths:
        source = Path(source_path)
        content = source.read_text(encoding='utf-8')
        for idx, (start, end, svg_code) in enumerate(find_svgs(content), 1):
            location = f'{source}:{content.count(chr(10), 0, start) + 1}'
            cap = find_caption(content, end)
            if cap:
                ch, num, title = cap
                key = (int(ch), int(num))
                if key in numbers:
                    raise ValueError(f'图号 {ch}-{num} 冲突: {numbers[key]} 与 {location}')
                numbers[key] = location
                filename = f'ch{ch}-fig{num}-{slugify(title)}.svg'
            else:
                filename = f'{source.stem}-fig{idx:02d}.svg'
            path_key = filename.casefold()
            if path_key in paths:
                raise ValueError(f'输出路径冲突 {filename}: {paths[path_key]} 与 {location}')
            paths[path_key] = location
            planned.append((output / filename, svg_code, location))
    if not planned:
        print('未找到 SVG 块。')
        return []
    if not dry_run:
        output.mkdir(parents=True, exist_ok=True)
    results = []
    for out_path, svg_code, location in planned:
        if dry_run:
            print(f'  {location} → {out_path} ({len(svg_code)} chars)')
        else:
            with out_path.open('x', encoding='utf-8') as f:
                f.write(svg_code + '\n')
            print(f'  ✓ {out_path}')
        results.append(str(out_path))
    return results


def extract(source_path, output_dir, dry_run=False):
    return extract_many([source_path], output_dir, dry_run)


def main():
    parser = argparse.ArgumentParser(description='从 Markdown 提取 SVG 到独立文件')
    parser.add_argument('source', nargs='+', help='全书 Markdown 文件路径，可指定多个')
    parser.add_argument('--output', '-o', default='.', help='输出目录（默认当前目录）')
    parser.add_argument('--dry-run', action='store_true', help='只显示将提取的文件，不实际写入')
    args = parser.parse_args()

    try:
        results = extract_many(args.source, args.output, args.dry_run)
    except (OSError, ValueError) as exc:
        print(f'提取失败: {exc}', file=sys.stderr)
        sys.exit(1)
    print(f'\n共提取 {len(results)} 个 SVG 文件到 {args.output}/')


if __name__ == '__main__':
    main()
