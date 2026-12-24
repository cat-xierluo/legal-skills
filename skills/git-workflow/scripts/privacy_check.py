#!/usr/bin/env python3
"""Shared, fail-closed privacy preflight. Python standard library only.

Heuristics flag data for review, not a claim that a case number is confidential.
Reviewed exceptions are local, exact-content-bound, and never directory ignores.
An owner-confirmed exception names one hit and records the owner's answer about it.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


class PrivacyError(Exception):
    """Safe diagnostic: never include input values or subprocess stderr."""


RULES = {
    'mobile': re.compile(r'(?<![A-Za-z0-9])1[3-9]\d{9}(?![A-Za-z0-9])'),
    'identity-number': re.compile(r'(?<![A-Za-z0-9])\d{17}[\dXx](?![A-Za-z0-9])'),
    'landline': re.compile(r'(?<!\d)0\d{2,3}-\d{7,8}(?!\d)'),
    'local-user-path': re.compile(r'(?:/(?:Users|home)/[\w.-]+|[A-Za-z]:\\Users\\[\w.-]+)'),
    'case-number': re.compile(r'[（(]\d{4}[）)][^\s（）()]{0,12}(?:民初|刑初|行初|民终|刑终|行终|民申|执(?:恢|保|异)?|破)\d+号'),
    'private-key': re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
}
REVIEW_FORMATS = {
    '.pdf', '.doc', '.docx', '.odt', '.xls', '.xlsx', '.ods', '.ppt', '.pptx', '.odp',
    '.png', '.jpg', '.jpeg', '.gif', '.webp', '.tiff', '.bmp', '.svg', '.heic',
    '.zip', '.gz', '.7z', '.rar', '.tar', '.mp3', '.wav', '.mp4', '.mov', '.mkv',
}
OID = re.compile(r'^(?:[0-9a-f]{40}|[0-9a-f]{64})$')
RECORD_KEYS = {'rule', 'source_sha256', 'content_sha256', 'kind', 'reason', 'reviewed_by', 'evidence'}
# An owner-confirmed record registers the owner's explicit answer about one hit. It is not a
# finding that the hit is or is not personal data; the verbatim answer is kept as evidence.
OWNER_CONFIRMED = 'owner-confirmed'
OWNER_KEYS = RECORD_KEYS | {'hit'}
OWNER_EVIDENCE_KEYS = ('matter', 'event', 'quote')


def digest(text):
    try:
        return hashlib.sha256(text.encode('utf-8')).hexdigest()
    except UnicodeError:
        raise PrivacyError('PRIVACY_UNREADABLE_CONTENT: 文本或路径编码不可读') from None


def read_text(path):
    try:
        return Path(path).read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        raise PrivacyError('PRIVACY_READ_FAILED: 无法完整读取 UTF-8 输入') from None


def owner_record_problem(item):
    """Why an owner-confirmed record cannot be used, or None. Never echoes a record value."""
    if set(item) != OWNER_KEYS:
        return '字段不完整或多出字段'
    if item['rule'] not in RULES:
        return 'rule 必须是六种文本规则之一；local-denylist 与 binary-content 不能用本人确认放行'
    # type() instead of isinstance(): a JSON true/false is not a hit number.
    if type(item['hit']) is not int or item['hit'] < 1:
        return 'hit 必须是从 1 开始的整数'
    for key in ('source_sha256', 'content_sha256'):
        if not isinstance(item[key], str) or not re.fullmatch(r'[0-9a-f]{64}', item[key]):
            return key + ' 必须是 64 位小写十六进制摘要'
    if any(not isinstance(item[key], str) or not item[key].strip() for key in ('reason', 'reviewed_by')):
        return 'reason、reviewed_by 必须是非空文本'
    evidence = item['evidence']
    if not isinstance(evidence, dict):
        return 'evidence 必须是含 matter、event、quote 三项的对象'
    missing = [key for key in OWNER_EVIDENCE_KEYS if key not in evidence]
    if missing:
        return 'evidence 缺少 ' + '、'.join(missing)
    if set(evidence) != set(OWNER_EVIDENCE_KEYS):
        return 'evidence 含 matter、event、quote 之外的字段'
    for key in OWNER_EVIDENCE_KEYS:
        if not isinstance(evidence[key], str):
            return 'evidence 的 ' + key + ' 必须是文本'
        if not evidence[key].strip() or not visible(evidence[key]):
            return 'evidence 的 ' + key + ' 只有空白或不可见字符'
    return None


def visible(value):
    """At least one character that is neither whitespace nor a format control (e.g. U+200B)."""
    return any(ch.isprintable() and not ch.isspace() for ch in value)


def oneline(value):
    return ' '.join(value.split())


def ordered(findings):
    """Findings in the order the scan met them, each listed once.

    That order is fixed for a given range. Sorting by digest is not: a commit's source
    digest contains its OID, and an OID contains the commit time.
    """
    seen, unique = set(), []
    for finding in findings:
        if finding not in seen:
            seen.add(finding)
            unique.append(finding)
    return unique


def invalid_record(number, problem):
    """Reject one owner-confirmed record by position and requirement; never by value."""
    return PrivacyError(f'PRIVACY_POLICY_INVALID: 精确审查记录格式无效（第 {number} 条 owner-confirmed：{problem}）')


def audit_report(checker):
    """Read-only view of the local registry: every record and where this scan used it."""
    findings = ordered(checker.findings)
    unused = [number for number, count in enumerate(checker.used) if not count]
    lines = [f'PRIVACY_EXCEPTION_AUDIT: 登记 {len(checker.exceptions)} 条，本次用到 {len(checker.exceptions) - len(unused)} 条，'
             f'未用到 {len(unused)} 条；仍待核对 {len(findings)} 处']
    for number, item in enumerate(checker.exceptions):
        owner = item['kind'] == OWNER_CONFIRMED
        count = checker.used[number]
        where = sorted(checker.used_lines[number])
        text = (f'#{number + 1} kind={item["kind"]} rule={item["rule"]} source_sha256={item["source_sha256"]} '
                f'content_sha256={item["content_sha256"]}')
        if owner:
            text += f' hit={item["hit"]}'
        text += f' reviewed_by={oneline(item["reviewed_by"])} used={count}'
        if not count:
            text += ' 未用到'
        if where:
            text += ' lines=' + ','.join(map(str, where))
        if owner:
            evidence = item['evidence']
            text += (f' matter={oneline(evidence["matter"])} event={oneline(evidence["event"])}'
                     '（原话见登记文件）')
            if not count:
                text += ' <- 过期登记：本次范围没有它绑定的一处命中；若范围无误应撤销'
        lines.append(text)
    if findings:
        lines.append('仍待核对（与门禁诊断同格式，未输出原文）：')
        for rule, source_hash, text_hash, line in findings:
            lines.append(f'rule={rule} source_sha256={source_hash} content_sha256={text_hash} line={line}')
    return lines


class Checker:
    def __init__(self, repo='.'):
        self.repo = str(repo)
        self.findings = []
        self.git('rev-parse', '--is-inside-work-tree')
        common = Path(os.fsdecode(self.git('rev-parse', '--git-common-dir')).strip())
        if not common.is_absolute():
            common = Path(self.repo) / common
        self.common = common.resolve()
        self.exceptions = self.load_exceptions()
        # Every record is bound by (rule, source digest, content digest). Existing kinds exempt
        # the whole source content (whole); an owner-confirmed record names one hit (placed).
        # used / used_lines record where a scan relied on a record, for the read-only audit.
        self.whole, self.placed = {}, {}
        self.used, self.used_lines = [], []
        for number, item in enumerate(self.exceptions):
            binding = (item['rule'], item['source_sha256'], item['content_sha256'])
            self.used.append(0)
            self.used_lines.append(set())
            if item['kind'] == OWNER_CONFIRMED:
                self.placed[binding + (item['hit'],)] = number
            else:
                self.whole.setdefault(binding, []).append(number)
        self.denylist = []
        root = Path(os.fsdecode(self.git('rev-parse', '--show-toplevel')).strip())
        for path in (self.common / 'privacy-denylist', root / '.githooks/local-denylist'):
            if path.exists():
                # Legacy blacklist must remain untracked; never echo its words.
                if path == root / '.githooks/local-denylist' and self.git('ls-files', '--', '.githooks/local-denylist').strip():
                    raise PrivacyError('PRIVACY_LOCAL_POLICY_TRACKED: 本地黑名单不得入库')
                self.denylist.extend(line.strip() for line in read_text(path).splitlines()
                                     if line.strip() and not line.lstrip().startswith('#'))

    def git(self, *args, input=None, env=None, allow_exit_one=False):
        try:
            result = subprocess.run(['git', '--no-replace-objects', '-C', self.repo, *args],
                                    input=input, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    env=env, check=False)
            if result.returncode and not (allow_exit_one and result.returncode == 1):
                raise subprocess.CalledProcessError(result.returncode, result.args)
            return result.stdout
        except (OSError, subprocess.CalledProcessError):
            raise PrivacyError('PRIVACY_GIT_READ_FAILED: Git 操作失败，未完成检查') from None

    def load_exceptions(self):
        path = self.common / 'privacy-reviewed.json'
        if not path.exists():
            return []
        try:
            data = json.loads(read_text(path))
            if not isinstance(data, list):
                raise ValueError
            for number, item in enumerate(data, 1):
                if isinstance(item, dict) and item.get('kind') == OWNER_CONFIRMED:
                    # This kind has its own fields and requirements; a defect is reported by
                    # record position so the registrar can find it. The check fails closed.
                    problem = owner_record_problem(item)
                    if problem:
                        raise invalid_record(number, problem)
                    continue
                if not isinstance(item, dict) or set(item) != RECORD_KEYS:
                    raise ValueError
                if item['rule'] not in {*RULES, 'binary-content'} or item['kind'] not in ('synthetic', 'public-judgment', 'reviewed-binary'):
                    raise ValueError
                if (item['rule'] == 'binary-content') != (item['kind'] == 'reviewed-binary'):
                    raise ValueError
                if item['kind'] == 'reviewed-binary' and not re.fullmatch(r'sha256:[0-9a-f]{64}', item['evidence']):
                    raise ValueError
                if item['kind'] == 'public-judgment' and (
                    item['rule'] != 'case-number' or not item['evidence'].startswith('https://')
                ):
                    raise ValueError
                if any(not isinstance(v, str) or not v.strip() for v in item.values()):
                    raise ValueError
                for key in ('source_sha256', 'content_sha256'):
                    if not re.fullmatch(r'[0-9a-f]{64}', item[key]):
                        raise ValueError
            # No two records may exempt the same hit: neither two owner-confirmed records
            # naming one hit, nor an owner-confirmed record beneath one that already exempts
            # the whole source content.
            whole = {(item['rule'], item['source_sha256'], item['content_sha256'])
                     for item in data if item['kind'] != OWNER_CONFIRMED}
            named = set()
            for number, item in enumerate(data, 1):
                binding = (item['rule'], item['source_sha256'], item['content_sha256'])
                if item['kind'] != OWNER_CONFIRMED:
                    continue
                if binding in whole:
                    raise invalid_record(number, '同一来源内容已有整条放行的登记')
                if binding + (item['hit'],) in named:
                    raise invalid_record(number, '与另一条登记指向同一处命中')
                named.add(binding + (item['hit'],))
            return data
        except (ValueError, TypeError, AttributeError):
            raise PrivacyError('PRIVACY_POLICY_INVALID: 精确审查记录格式无效') from None

    def scan_text(self, text, source):
        source_hash, text_hash = digest(source), digest(text)
        for rule, pattern in [*RULES.items(), *(
            ('local-denylist', re.compile(re.escape(word))) for word in self.denylist
        )]:
            matches = list(pattern.finditer(text))
            if not matches:
                continue
            binding = (rule, source_hash, text_hash)
            # The existing kinds exempt every hit of this rule in this exact source content.
            reviewed = self.whole.get(binding)
            if reviewed:
                for number in reviewed:
                    self.used[number] += 1
                continue
            for hit, match in enumerate(matches, 1):
                line = text.count('\n', 0, match.start()) + 1
                # An owner-confirmed record exempts only the single hit it names.
                number = self.placed.get(binding + (hit,))
                if number is not None:
                    self.used[number] += 1
                    self.used_lines[number].add(line)
                    continue
                self.findings.append((rule, source_hash, text_hash, line))

    def scan_bytes(self, data, source):
        try:
            # A printable PDF/SVG/container is not a reviewed text document.
            opaque_file = source.startswith('blob:') and Path(source[5:]).suffix.lower() in REVIEW_FORMATS
            opaque_magic = data.startswith((b'%PDF-', b'PK\x03\x04', b'\x89PNG', b'\xff\xd8', b'GIF87a', b'GIF89a'))
            if opaque_file or opaque_magic:
                raise UnicodeError
            text = data.decode('utf-8')
            if '\0' in text:
                raise UnicodeError
        except UnicodeError:
            source_hash = digest(source)
            content_hash = hashlib.sha256(data).hexdigest()
            reviewed = [number for number, item in enumerate(self.exceptions)
                        if item['rule'] == 'binary-content' and item['source_sha256'] == source_hash
                        and item['content_sha256'] == content_hash]
            if not reviewed:
                self.findings.append(('binary-content', source_hash, content_hash, 0))
            for number in reviewed:
                self.used[number] += 1
            return
        self.scan_text(text, source)

    def scan_patch(self, data, source, *, allow_baseline_case_removal=False):
        # Scan original bytes first: preserve review hashes and all other rules.
        first = len(self.findings)
        self.scan_bytes(data, source)
        try:
            text = data.decode('utf-8')
        except UnicodeError:
            return
        if '\0' in text:
            return
        removed = set()
        pending = set()
        remaining = None
        hunk = re.compile(r'^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@(?:.*)$')
        for number, line in enumerate(text.split('\n'), 1):
            match = hunk.match(line)
            if match:
                remaining = [int(n) if n is not None else 1 for n in match.groups()]
                pending = set()
                continue
            if remaining is None:
                continue
            if line.startswith('\\ No newline at end of file'):
                continue
            if line.startswith('-'):
                remaining[0] -= 1
                pending.add(number)
            elif line.startswith('+'):
                remaining[1] -= 1
            elif line.startswith(' '):
                remaining[0] -= 1
                remaining[1] -= 1
            else:
                remaining = None
                pending = set()
                continue
            if min(remaining) < 0:
                remaining = None
                pending = set()
            elif remaining == [0, 0]:
                removed.update(pending)
                remaining = None
                pending = set()
        # Only complete Git hunks qualify. Headers, context and added lines do not.
        self.findings[first:] = [finding for finding in self.findings[first:]
                                 if not (finding[3] in removed and (finding[0] == 'local-user-path' or
                                         (allow_baseline_case_removal and finding[0] == 'case-number')))]

    def scan_tree_changes(self, tree, paths):
        seen = set()
        for path in sorted(set(paths)):
            if path == '.githooks/local-denylist':
                raise PrivacyError('PRIVACY_LOCAL_POLICY_TRACKED: 本地黑名单不得出现在待发布变更')
            self.scan_text(path, 'path:' + path)
            # A deleted symlink can now name a directory. Inspect its actual blobs.
            entries = self.git('ls-tree', '-r', '-z', tree, '--', path).split(b'\0')
            for entry in filter(None, entries):
                meta, entry_path = entry.split(b'\t', 1)
                mode, kind, oid = meta.split()
                if kind != b'blob':
                    raise PrivacyError('PRIVACY_UNREADABLE_CONTENT: 子模块不能按文本检查')
                actual_path = os.fsdecode(entry_path)
                if actual_path in seen:
                    continue
                seen.add(actual_path)
                if actual_path == '.githooks/local-denylist':
                    raise PrivacyError('PRIVACY_LOCAL_POLICY_TRACKED: 本地黑名单不得出现在待发布变更')
                if actual_path != path:
                    self.scan_text(actual_path, 'path:' + actual_path)
                self.scan_bytes(self.git('cat-file', 'blob', oid.decode('ascii')), 'blob:' + actual_path)

    def scan_staged(self):
        tree = self.git('write-tree').decode('ascii').strip()
        paths = [os.fsdecode(p) for p in self.git('diff', '--cached', '--name-only', '-z', '--no-renames').split(b'\0') if p]
        self.scan_tree_changes(tree, paths)
        self.scan_patch(self.git('diff', '--cached', '--no-ext-diff', '--no-textconv',
                                 '--no-renames', '--full-index', '--binary'), 'staged-patch')
        return tree

    def require_complete_history(self):
        if self.git('rev-parse', '--is-shallow-repository').strip() != b'false':
            raise PrivacyError('PRIVACY_HISTORY_INCOMPLETE: 浅克隆不能证明完整历史')
        grafts = Path(os.fsdecode(self.git('rev-parse', '--git-path', 'info/grafts')).strip())
        if not grafts.is_absolute():
            grafts = Path(self.repo) / grafts
        if grafts.exists() and grafts.stat().st_size:
            raise PrivacyError('PRIVACY_HISTORY_INCOMPLETE: 拒绝 graft 改写历史视图')

    def scan_range(self, base, head, *, baseline_remote=None):
        # Only immutable OIDs: callers resolve/fetch their actual integration base.
        if not OID.fullmatch(base) or not OID.fullmatch(head):
            raise PrivacyError('PRIVACY_RANGE_INVALID: 范围必须使用完整不可变 OID')
        self.require_complete_history()
        self.git('cat-file', '-e', base + '^{commit}')
        self.git('cat-file', '-e', head + '^{commit}')
        self.git('merge-base', '--is-ancestor', base, head)
        allow_case_cleanup = False
        if baseline_remote is not None:
            if not isinstance(baseline_remote, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+', baseline_remote) or baseline_remote.startswith('-') or baseline_remote in ('.', '..'):
                raise PrivacyError('PRIVACY_BASE_REMOTE_INVALID: 无效的主干远端')
            # An explicitly requested cleanup must be anchored in the remote main,
            # not a caller-selected feature commit or a stale local tracking ref.
            configured = self.git('remote').decode('utf-8').splitlines()
            if baseline_remote not in configured:
                raise PrivacyError('PRIVACY_BASE_REMOTE_INVALID: 必须为已配置的远端名')
            advertised = self.git('ls-remote', '--exit-code', '--refs', baseline_remote, 'refs/heads/main').decode('ascii').split()
            if len(advertised) != 2 or advertised[1] != 'refs/heads/main' or not OID.fullmatch(advertised[0]):
                raise PrivacyError('PRIVACY_MAIN_UNKNOWN: 无法核验远端主干')
            self.git('merge-base', '--is-ancestor', base, advertised[0])
            allow_case_cleanup = True
        commits = self.git('rev-list', '--reverse', base + '..' + head).decode('ascii').splitlines()
        if not commits:
            raise PrivacyError('PRIVACY_EMPTY_RANGE: 待发布范围为空')
        # Fail if any object in the range is unavailable, not only net-diff blobs.
        self.git('rev-list', '--objects', '--missing=error', base + '..' + head)
        for oid in commits:
            if not OID.fullmatch(oid):
                raise PrivacyError('PRIVACY_RANGE_INVALID: 无效提交列表')
            self.scan_bytes(self.git('show', '-s', '--format=%B', oid), 'commit:' + oid + ':message')
            # Only a direct, single-parent delta from the verified integration base
            # can remove a baseline case number. Later or merge deltas remain strict.
            parents = self.git('show', '-s', '--format=%P', oid).decode('ascii').split()
            self.scan_patch(self.git('show', '--format=', '--root', '-m', '--no-ext-diff',
                                     '--no-textconv', '--no-renames', '--full-index', '--binary', oid),
                            'commit:' + oid + ':patch',
                            allow_baseline_case_removal=allow_case_cleanup and parents == [base])
            paths = [os.fsdecode(p) for p in self.git('diff-tree', '--root', '-m', '-r',
                     '--no-commit-id', '--name-only', '--no-renames', '-z', oid).split(b'\0') if p]
            self.scan_tree_changes(oid, paths)
        return len(commits)

    def finish(self):
        if self.findings:
            lines = ['PRIVACY_REVIEW_REQUIRED: 检测到待核对内容；未输出原文']
            for rule, source_hash, text_hash, line in ordered(self.findings):
                lines.append(f'rule={rule} source_sha256={source_hash} content_sha256={text_hash} line={line}')
            raise PrivacyError('\n'.join(lines))

    def scan(self, scope, args):
        """One of the three gate scopes: staged, text --file, range --base-oid --head-oid."""
        if scope == 'staged':
            self.scan_staged()
        elif scope == 'text':
            self.scan_text(read_text(args.file), args.source)
        else:
            self.scan_range(args.base_oid, args.head_oid, baseline_remote=args.baseline_remote)


def add_scopes(sub):
    sub.add_parser('staged')
    text = sub.add_parser('text')
    text.add_argument('--file', required=True)
    text.add_argument('--source', default='commit-message')
    outgoing = sub.add_parser('range')
    outgoing.add_argument('--base-oid', required=True)
    outgoing.add_argument('--head-oid', required=True)
    outgoing.add_argument('--baseline-remote', help='仅用于核验远端 main 中既存案号的删除')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', default='.')
    sub = parser.add_subparsers(dest='mode', required=True)
    add_scopes(sub)
    # The audit takes the same scopes and runs the same scan as the gate, then reports the
    # local registry instead of raising on findings. It never changes the registry.
    audit = sub.add_parser('audit', help='只读：列出本地例外登记及每条在给定范围内是否用到')
    add_scopes(audit.add_subparsers(dest='scope', required=True))
    args = parser.parse_args()
    try:
        checker = Checker(args.repo)
        if args.mode == 'audit':
            checker.scan(args.scope, args)
            print('\n'.join(audit_report(checker)))
            return 0
        checker.scan(args.mode, args)
        checker.finish()
        print('PRIVACY_OK')
        return 0
    except PrivacyError as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
