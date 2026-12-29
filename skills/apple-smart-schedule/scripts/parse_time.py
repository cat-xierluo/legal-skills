#!/usr/bin/env python3
"""将 ISO 时间转换为系统本地时区组件；供各日程入口共用。"""
import re
import sys
from datetime import datetime, timedelta, timezone

PATTERN = re.compile(r'\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?)?')


def parse(value, *, date_hour=0):
    value = value.strip()
    if not PATTERN.fullmatch(value):
        raise ValueError(f'无法解析日期时间: {value}')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if len(value) == 10:
        parsed = parsed.replace(hour=date_hour)
    # 无偏移的输入是本机墙钟时间；有偏移的先换算至本机时区。
    local = parsed.astimezone()
    if parsed.tzinfo is None and local.replace(tzinfo=None) != parsed:
        raise ValueError('该本地时间不存在，请核对夏令时切换')
    return local


def parts(value):
    local = value.astimezone()
    # 两个绝对时刻可能落在同一本机墙钟读数，AppleScript 的日期组件无法表达 fold。
    wall = local.replace(tzinfo=None)
    if wall.replace(fold=0).timestamp() != wall.replace(fold=1).timestamp():
        raise ValueError('本机时钟回拨使此时间有歧义，无法安全传给系统')
    return [local.year, local.month, local.day, local.hour, local.minute, local.second]


def main(args):
    mode = args[0]
    if mode in ('event', 'find'):
        start = parse(args[1])
        if args[2].strip():
            end = parse(args[2])
        elif mode == 'event':
            end = start.astimezone(timezone.utc) + timedelta(minutes=60)
        else:
            # 查找窗口按本地日历跨一天，跨夏令时并非总是 24 小时。
            end = (start.replace(tzinfo=None) + timedelta(days=1)).astimezone()
        if end <= start:
            raise ValueError('结束时间必须晚于开始时间')
        print(*(parts(start) + parts(end)))
    elif mode == 'reminder':
        due = parse(args[1], date_hour=9)
        if due.second:
            raise ValueError('提醒时间只支持整分钟')
        print(*parts(due))
    elif mode == 'update':
        def optional(value):
            return None if value.strip() in ('', '-') else parse(value)
        start, end = optional(args[1]), optional(args[2])
        if start and end and end <= start:
            raise ValueError('结束时间必须晚于开始时间')
        now = datetime.now()
        first = now - timedelta(days=int(args[3]))
        last = now + timedelta(days=int(args[4]))
        print(*(parts(start) if start else [0] * 6), *(parts(end) if end else [0] * 6),
              first.year, first.month, first.day, last.year, last.month, last.day)
    else:
        raise ValueError('未知时间解析模式')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (ValueError, IndexError, OverflowError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)
