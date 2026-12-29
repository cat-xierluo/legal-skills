"""Local handoff evidence checks; hashes attest consistency, not legal approval."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

COPY = '卡片文案与排版.md'
LEDGER = '主张台账.json'
REVIEW = '律师复核记录.md'
REQUIRED_FILES = (COPY, LEDGER, REVIEW)
HASH_RE = re.compile(r'[0-9a-f]{64}\Z')
VERSION_RE = re.compile(r'v[1-9][0-9]*\Z')


def evidence_errors(manifest: dict, files: dict[str, Path]) -> list[str]:
    errors = []
    version = manifest.get('master_version')
    if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
        errors.append('manifest.master_version 缺失或无效（应为 v1 等版本）。')
    handoff = manifest.get('render_handoff')
    evidence = handoff.get('evidence') if isinstance(handoff, dict) else None
    if not isinstance(evidence, dict):
        errors.append('render_handoff.evidence 缺失或无效。')
        evidence = {}
    if evidence.get('master_version') != version or not isinstance(version, str):
        errors.append('render_handoff.evidence.master_version 与母版版本不一致。')
    hashes = evidence.get('files')
    if not isinstance(hashes, dict):
        errors.append('render_handoff.evidence.files 缺失或无效。')
        hashes = {}
    approvals = manifest.get('approvals')
    if not isinstance(approvals, dict) or approvals.get('review_record') != REVIEW:
        errors.append('approvals.review_record 必须指向律师复核记录.md。')

    for name in REQUIRED_FILES:
        expected = hashes.get(name)
        if not isinstance(expected, str) or not HASH_RE.fullmatch(expected):
            errors.append(f'{name} 缺少有效的交接 SHA-256。')
        path = files.get(name)
        if path is None or path.is_symlink() or not path.is_file():
            errors.append(f'缺少或不允许符号链接的必需材料：{name}。')
            continue
        try:
            data = path.read_bytes()
            text = data.decode('utf-8')
        except (OSError, UnicodeError):
            errors.append(f'{name} 无法读取为 UTF-8。')
            continue
        if not text.strip():
            errors.append(f'{name} 为空。')
            continue
        if hashlib.sha256(data).hexdigest() != expected:
            errors.append(f'{name} 的内容摘要与交接记录不一致。')
        if name == LEDGER:
            try:
                ledger = json.loads(text)
            except (ValueError, TypeError):
                errors.append(f'{name} 不是有效 JSON。')
                continue
            if not isinstance(ledger, dict):
                errors.append(f'{name} 必须为包含 master_version 和 claims 的对象。')
                continue
            actual_version = ledger.get('master_version')
            claims = ledger.get('claims')
            if not isinstance(claims, list) or not claims or any(
                not isinstance(claim, dict)
                or not isinstance(claim.get('id'), str)
                or not re.fullmatch(r'C-[0-9]{3,}', claim['id'])
                or not isinstance(claim.get('claim'), str)
                or not claim['claim'].strip()
                for claim in claims
            ):
                errors.append(f'{name} 的 claims 须为非空数组，每项含有效 id 与主张文本。')
            elif len({item['id'] for item in claims}) != len(claims):
                errors.append(f'{name} 的主张 id 重复。')
        else:
            def unique_header(field):
                values = re.findall(rf'^[ \t]*{field}[ \t]*:([^\n]*)$', text, flags=re.M)
                return values[0].strip() if len(values) == 1 else None

            actual_version = unique_header("master_version")
            body = re.sub(r'^[ \t]*(?:master_version|master_approved)[ \t]*:[^\n]*$', '', text, flags=re.M).strip()
            if not body.strip(' -\r\n\t'):
                errors.append(f'{name} 缺少正文。')
            if name == REVIEW and unique_header('master_approved') != 'true':
                errors.append(f'{name} 须有唯一的 master_approved: true 复核标记。')
        if actual_version != version or not isinstance(version, str):
            errors.append(f'{name} 的 master_version 缺失、重复或与母版版本不一致。')
    return errors


def prepare_evidence(folder: Path, version: str) -> dict:
    """Generate only the evidence object, never approval or readiness flags."""
    files = {name: folder / name for name in REQUIRED_FILES}
    hashes = {}
    for name, path in files.items():
        if folder.is_symlink() or path.is_symlink() or not path.is_file():
            raise ValueError(f'缺少或不允许符号链接的必需材料：{name}')
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    evidence = {'master_version': version, 'files': hashes}
    manifest = {'master_version': version, 'approvals': {'review_record': REVIEW},
                'render_handoff': {'evidence': evidence}}
    errors = evidence_errors(manifest, files)
    if errors:
        raise ValueError('；'.join(errors))
    return evidence


if __name__ == '__main__':
    import argparse

    cli = argparse.ArgumentParser(description='仅输出交接依据，不修改清单、签核或发布状态')
    cli.add_argument('--folder', type=Path, required=True, help='三份已核材料所在的本地目录')
    cli.add_argument('--master-version', required=True, help='已完成复核的母版版本，如 v1')
    args = cli.parse_args()
    try:
        print(json.dumps(prepare_evidence(args.folder, args.master_version), ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        cli.error(str(exc))
