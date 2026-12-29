#!/usr/bin/env python3
"""冻结本地发布资产并与远端 JSON 对照，不访问网络。"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys


SHA256 = re.compile(r'^sha256:[0-9a-f]{64}$')


def snapshot(directory, names):
    result = []
    seen = set()
    for name in names:
        if not name or Path(name).name != name or name in seen:
            raise ValueError(f'资产名称无效或重复: {name!r}')
        seen.add(name)
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f'本地资产缺失或不是普通文件: {name}')
        digest = hashlib.sha256()
        size = 0
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                size += len(block)
                digest.update(block)
        result.append({'name': name, 'size': size, 'digest': 'sha256:' + digest.hexdigest()})
    if not result:
        raise ValueError('预期资产清单为空')
    return sorted(result, key=lambda item: item['name'])


def compare(expected, remote, directory):
    if not isinstance(expected, list) or not expected:
        raise ValueError('预期清单必须是非空数组')
    if not all(isinstance(item, dict) and isinstance(item.get('name'), str)
               and type(item.get('size')) is int and item['size'] >= 0
               and isinstance(item.get('digest'), str) and SHA256.fullmatch(item['digest'])
               for item in expected):
        raise ValueError('预期清单缺少有效名称、大小或 SHA-256')
    local = snapshot(directory, [item['name'] for item in expected])
    if local != sorted(expected, key=lambda item: item['name']):
        return 'MISMATCH', ['本地资产自冻结后发生变化']
    if not isinstance(remote, dict) or not isinstance(remote.get('assets'), list):
        raise ValueError('远端响应缺少 assets 数组')
    actual = {}
    for asset in remote['assets']:
        if not isinstance(asset, dict) or not isinstance(asset.get('name'), str) or not asset['name']:
            raise ValueError('远端资产缺少名称')
        if asset['name'] in actual:
            return 'MISMATCH', [f"远端资产名称重复: {asset['name']}"]
        actual[asset['name']] = asset
    by_name = {item['name']: item for item in expected}
    missing = sorted(by_name.keys() - actual.keys())
    extra = sorted(actual.keys() - by_name.keys())
    if missing or extra:
        return 'MISMATCH', [f'缺少: {missing}; 多出: {extra}']
    mismatches, pending = [], []
    for name in sorted(by_name):
        want, got = by_name[name], actual[name]
        size = got.get('size')
        if type(size) is not int or size < 0:
            pending.append(f'{name}: 缺少有效大小')
        elif size != want['size']:
            mismatches.append(f'{name}: 大小不一致')
        digest = got.get('digest')
        if not isinstance(digest, str) or not SHA256.fullmatch(digest):
            pending.append(f'{name}: 缺少可比较的 SHA-256')
        elif digest != want['digest']:
            mismatches.append(f'{name}: SHA-256 不一致')
    if mismatches:
        return 'MISMATCH', mismatches + pending
    if pending:
        return 'NOT_VERIFIED', pending
    return 'VERIFIED', []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    snap = sub.add_parser('snapshot')
    snap.add_argument('--directory', type=Path, required=True)
    snap.add_argument('--names-file', type=Path, required=True)
    check = sub.add_parser('check')
    check.add_argument('--directory', type=Path, required=True)
    check.add_argument('--manifest', type=Path, required=True)
    check.add_argument('--release-json', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == 'snapshot':
            names = args.names_file.read_text(encoding='utf-8').splitlines()
            print(json.dumps(snapshot(args.directory, names), ensure_ascii=False, indent=2))
            return 0
        expected = json.loads(args.manifest.read_text(encoding='utf-8'))
        remote = json.loads(args.release_json.read_text(encoding='utf-8'))
        status, details = compare(expected, remote, args.directory)
        print(status)
        for detail in details:
            print(detail)
        return {'VERIFIED': 0, 'MISMATCH': 1, 'NOT_VERIFIED': 2}[status]
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f'NOT_VERIFIED: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
