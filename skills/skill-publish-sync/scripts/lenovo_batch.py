#!/usr/bin/env python3
"""Prepare Lenovo packages and resume only against the latest matching receipt."""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import subprocess
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    import yaml
    if yaml.safe_load('name: probe') != {'name': 'probe'}:
        raise ValueError('YAML 解析结果异常')
except Exception as exc:
    print(f'错误: 当前 python3 的 PyYAML 缺失或不兼容 ({exc})；请在该解释器环境安装兼容版 PyYAML，例如 python3 -m pip install "PyYAML>=6.0"', file=sys.stderr)
    sys.exit(1)

ROOT = Path(__file__).absolute().parents[3]
SCRIPT_DIR = Path(__file__).absolute().parent
class UniqueLoader(yaml.SafeLoader):
    pass


def _unique_mapping(loader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise ValueError(f'YAML 存在重复字段: {key}')
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)
NAME_RE = re.compile(r'[a-z][a-z0-9_-]*\Z')


def read_frontmatter(path: Path) -> dict:
    text = path.read_text(encoding='utf-8')
    match = re.match(r'\A---[ \t]*\r?\n(.*?)^---[ \t]*(?:\r?\n|\Z)', text, re.M | re.S)
    if not match:
        raise ValueError('SKILL.md 缺少有效 frontmatter')
    data = yaml.load(match.group(1), Loader=UniqueLoader)
    if not isinstance(data, dict):
        raise ValueError('frontmatter 必须为对象')
    return data


def load_metadata(path: Path) -> dict:
    data = read_frontmatter(path)
    metadata = data.get('metadata') or {}
    if not isinstance(metadata, dict):
        raise ValueError('metadata 必须为对象')
    top, nested = data.get('version'), metadata.get('version')
    if top is not None and nested is not None and str(top) != str(nested):
        raise ValueError('version 与 metadata.version 冲突')
    version = top if top is not None else nested
    desc = data.get('description')
    if not isinstance(version, str) or not version.strip():
        raise ValueError('version 缺失或不是字符串')
    if not isinstance(desc, str) or not desc.strip():
        raise ValueError('description 缺失或不是字符串')
    return {'version': version, 'description': desc}


def load_allowlist(path: Path) -> dict:
    data = yaml.load(path.read_text(encoding='utf-8'), Loader=UniqueLoader)
    if not isinstance(data, dict) or not data:
        raise ValueError('联想白名单为空或不是映射，停止批量发布')
    for name, config in data.items():
        if not isinstance(name, str) or not NAME_RE.fullmatch(name):
            raise ValueError('白名单含无效技能名')
        if not isinstance(config, dict) or not isinstance(config.get('display_name'), str) or not config['display_name'].strip():
            raise ValueError(f'{name} 缺少 display_name')
        slug = config.get('slug', name)
        if not isinstance(slug, str) or not NAME_RE.fullmatch(slug):
            raise ValueError(f'{name} 的 slug 无效')
    return data


def load_receipts(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records = []
    for line_number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f'续跑回执第 {line_number} 行无效') from exc
        if not isinstance(record, dict):
            raise ValueError(f'续跑回执第 {line_number} 行不是对象')
        records.append(record)
    return records


def latest_candidate(records: list[dict], platform: str, name: str, version: str, digest: str):
    for record in reversed(records):
        if all(record.get(k) == v for k, v in {'platform': platform, 'skill': name,
                                                  'version': version, 'package_sha256': digest}.items()):
            return record
    return None


@contextlib.contextmanager
def batch_locks(receipt_path: Path, prepared_root: Path):
    """Serialize cooperating batches sharing a staging root or receipt inode."""
    root = prepared_root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError('准备根目录不是目录')
    # Resolve only the parent so O_NOFOLLOW can protect the receipt itself.
    receipt_path = receipt_path.parent.resolve(strict=True) / receipt_path.name
    if receipt_path.is_symlink():
        raise ValueError('回执不得为符号链接')
    receipt_fd = stage_fd = None
    try:
        nofollow = getattr(os, 'O_NOFOLLOW', 0)
        stage_fd = os.open(root / '.lenovo-batch.lock', os.O_RDWR | os.O_CREAT | nofollow, 0o600)
        if not stat.S_ISREG(os.fstat(stage_fd).st_mode):
            raise ValueError('准备目录锁不是普通文件')
        fcntl.flock(stage_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        receipt_fd = os.open(receipt_path, os.O_RDWR | os.O_CREAT | os.O_APPEND | nofollow, 0o600)
        if not stat.S_ISREG(os.fstat(receipt_fd).st_mode):
            raise ValueError('回执不是普通文件')
        fcntl.flock(receipt_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Persist the name even when the receipt file was just created.
        parent_fd = os.open(receipt_path.parent, os.O_RDONLY)
        try:
            os.fsync(parent_fd)
        finally:
            os.close(parent_fd)
        yield receipt_fd, receipt_path
    finally:
        for fd in (receipt_fd, stage_fd):
            if fd is not None:
                os.close(fd)


def ensure_receipt_identity(fd: int, path: Path) -> None:
    current, opened = path.stat(), os.fstat(fd)
    if (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino):
        raise ValueError('回执文件已被替换，停止上传并重新核对')


def append_receipt(fd: int, path: Path, record: dict) -> None:
    ensure_receipt_identity(fd, path)
    encoded = (json.dumps(record, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')
    view = memoryview(encoded)
    while view:
        count = os.write(fd, view)
        if count <= 0:
            raise OSError('回执写入不完整')
        view = view[count:]
    os.fsync(fd)
    ensure_receipt_identity(fd, path)


def package_config(name: str, config: dict, metadata: dict, existing=None) -> dict:
    if existing is None:
        existing = {}
    if not isinstance(existing, dict):
        raise ValueError('现有 .skill-config.json 必须为对象')
    ignores = existing.get('ignore', [])
    if not isinstance(ignores, list) or any(not isinstance(item, str) for item in ignores):
        raise ValueError('现有 .skill-config.json 的 ignore 必须为字符串数组')
    merged_ignores = list(dict.fromkeys([*ignores, 'archive/**', '*.log', '.DS_Store']))
    return {**existing, 'name': name, 'displayName': config['display_name'],
            'description': metadata['description'], 'version': metadata['version'],
            'slug': config.get('slug', name), 'ignore': merged_ignores}


def push_package(cli: list[str], package: Path, version: str, helper: str | None, expect_bin: str = "expect", timeout: int = 150):
    script = None
    if helper:
        cmd = [helper, str(package), version]
    else:
        # Tcl arguments are passed separately, not interpolated into the script.
        script = r'''set timeout 120
set n [expr {[llength $argv]-2}]
set cli [lrange $argv 0 [expr {$n-1}]]
set zip [lindex $argv $n]
set ver [lindex $argv [expr {$n+1}]]
spawn {*}$cli push --zipAbsPath $zip
expect {
  -re {Update Notes} { send -- "v$ver: 批量同步到联想开放平台\r" }
  timeout { exit 124 }
  eof { exit 125 }
}
expect {
  -re {continue.*\?} { send -- "y\r" }
  timeout { exit 124 }
  eof { exit 125 }
}
expect {
  eof {}
  timeout { exit 124 }
}
set result [wait]
exit [lindex $result 3]'''
        cmd = [expect_bin, '-f', '-', '--', *cli, str(package), version]
    try:
        result = subprocess.run(cmd, input=script, text=True, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return 'indeterminate', None
    match = re.search(r'appId:\s*([0-9]+)', result.stdout + '\n' + result.stderr)
    if result.returncode == 0 and match:
        return 'success', match.group(1)
    # After invoking a remote push, a lost receipt or failure may mean it landed.
    return 'indeterminate', None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='按候选包摘要续跑联想批量发布')
    parser.add_argument('--skills-root', type=Path, default=ROOT)
    parser.add_argument('--allowlist', type=Path, default=SCRIPT_DIR.parent / 'config/allowlist-lenovo.yaml')
    parser.add_argument('--results-file', type=Path, default=Path('/tmp/lenovo-batch-results.jsonl'))
    parser.add_argument('--prepare-script', type=Path, default=SCRIPT_DIR / 'prepare-publish.sh')
    parser.add_argument('--prepared-root', type=Path, default=Path('/tmp'))
    parser.add_argument('--cli', help='显式指定 CLI 可执行文件')
    parser.add_argument('--push-helper', help='显式指定 push 适配程序')
    args = parser.parse_args(argv)
    if args.prepared_root != Path('/tmp') and args.prepare_script == SCRIPT_DIR / 'prepare-publish.sh':
        parser.error('默认 prepare-publish.sh 固定输出到 /tmp')
    try:
        allowlist = load_allowlist(args.allowlist)
        with batch_locks(args.results_file, args.prepared_root) as (receipt_fd, receipt_path):
            records = load_receipts(receipt_path)
            ensure_receipt_identity(receipt_fd, receipt_path)
            return run_batch(args, allowlist, records, receipt_fd, receipt_path)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f'批量准备失败或资源被占用: {exc}', file=sys.stderr)
        return 2


def run_batch(args, allowlist, records, receipt_fd: int, receipt_path: Path) -> int:
    cli = [args.cli] if args.cli else ['npx', '-y', '@lenovo-open/skill-cli']
    total = len(allowlist)
    success = skipped = failed = 0
    print(f'=== 批量上传 {total} 个 skill 到联想开放平台 ===')
    for name, config in allowlist.items():
        record = {'platform': 'lenovo', 'skill': name, 'version': None, 'package_sha256': None,
                  'time': datetime.now(timezone.utc).isoformat(timespec='seconds')}
        push_started = False
        try:
            source = args.skills_root / 'skills' / name
            metadata = load_metadata(source / 'SKILL.md')
            record['version'] = metadata['version']
            env = {**os.environ, 'SKILL_PUBLISH_BATCH_PREPARED_ROOT': str(args.prepared_root),
                   'SKILL_PUBLISH_BATCH_DISPLAY_NAME': config['display_name'],
                   'SKILL_PUBLISH_BATCH_SLUG': config.get('slug', name)}
            prepared = subprocess.run(['bash', str(args.prepare_script), '--platform', 'lenovo', str(source)],
                                      capture_output=True, text=True, env=env)
            if prepared.returncode != 0:
                raise ValueError('prepare 失败')
            stage = args.prepared_root / f'lenovo-publish-{name}'
            stage_md = stage / 'SKILL.md'
            if not stage_md.is_file():
                raise ValueError('准备目录缺少 SKILL.md')
            stage_metadata = load_metadata(stage_md)
            if stage_metadata != metadata:
                raise ValueError('准备副本版本或描述与来源不一致')
            stage_frontmatter = read_frontmatter(stage_md)
            if (stage_frontmatter.get('displayName') != config['display_name']
                    or stage_frontmatter.get('slug') != config.get('slug', name)):
                raise ValueError('准备副本发布身份与白名单不一致')
            config_file = stage / '.skill-config.json'
            existing_config = json.loads(config_file.read_text(encoding='utf-8')) if config_file.exists() else None
            config_file.write_text(json.dumps(package_config(name, config, metadata, existing_config), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            dist = stage / 'dist'
            if dist.exists() and any(dist.glob('*.zip')):
                raise ValueError('准备目录含旧 zip，拒绝误传')
            package = subprocess.run([*cli, 'package'], cwd=stage, capture_output=True, text=True)
            if package.returncode:
                raise ValueError('package 失败')
            packages = sorted(dist.glob('*.zip')) if dist.is_dir() else []
            if len(packages) != 1 or not packages[0].is_file():
                raise ValueError('打包结果不存在或不唯一')
            zip_file = packages[0]
            digest = hashlib.sha256(zip_file.read_bytes()).hexdigest()
            record['package_sha256'] = digest
            previous = latest_candidate(records, 'lenovo', name, metadata['version'], digest)
            if (previous and previous.get('status') == 'success'
                    and isinstance(previous.get('app_id'), str)
                    and previous['app_id'].isdigit()):
                skipped += 1
                print(f'{name}: 跳过同一候选（已有成功回执）')
                continue
            if previous and previous.get('status') not in ('failed',):
                failed += 1
                print(f'{name}: 上次上传结果不明，需先核对原回执', file=sys.stderr)
                continue
            if hashlib.sha256(zip_file.read_bytes()).hexdigest() != digest:
                raise ValueError('上传前包摘要已变化')
            # Persist uncertainty before starting any external side effect. A crash
            # or lost response must not trigger an automatic second submission.
            intent = {**record, 'status': 'indeterminate'}
            append_receipt(receipt_fd, receipt_path, intent)
            records.append(intent)
            ensure_receipt_identity(receipt_fd, receipt_path)
            if hashlib.sha256(zip_file.read_bytes()).hexdigest() != digest:
                raise ValueError('回执落盘后包摘要已变化，停止上传')
            push_started = True
            state, app_id = push_package(cli, zip_file, metadata['version'], args.push_helper)
            record['status'] = state
            if app_id:
                record['app_id'] = app_id
            append_receipt(receipt_fd, receipt_path, record)
            records.append(record)
            if state == 'success':
                success += 1
                print(f'{name}: 成功 {metadata["version"]}')
            else:
                failed += 1
                print(f'{name}: 上传结果不明，需核对原回执', file=sys.stderr)
        except (OSError, ValueError, yaml.YAMLError, subprocess.SubprocessError) as exc:
            if not push_started:
                record['status'] = 'failed'
                try:
                    append_receipt(receipt_fd, receipt_path, record)
                    records.append(record)
                except OSError as receipt_error:
                    print(f'回执写入失败: {receipt_error}', file=sys.stderr)
            else:
                print('上传结果不明，保留待核回执', file=sys.stderr)
            failed += 1
            print(f'{name}: 失败 {exc}', file=sys.stderr)
    print(f'批量汇总 total={total} success={success} skipped={skipped} failed={failed}')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
