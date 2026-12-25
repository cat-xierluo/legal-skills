#!/usr/bin/env python3
"""把 privacy_check 的阻断诊断映射回提交 / 文件 / 行，辅助人工核对、登记占位符例外，
或一次登记一处本人确认例外。

privacy_check / safe-push / safe-pr 的 PRIVACY_REVIEW_REQUIRED 输出只有规则、两个摘要和行号；
本工具在指定范围内逐提交复算 checker 扫描的全部来源（commit message、commit patch、
path: 与 blob:），按 (rule, source_sha256, content_sha256) 精确匹配，把每组命中定位到
提交与文件，并打印命中行中的本机用户名段供人工核对。

用法：
  python3 privacy-map.py [--repo PATH] BASE HEAD [--record --reviewer 名字] [--reason-prefix 前缀] < 诊断文本

- 不联网、不改写历史、不打印黑名单词；定位依据与 privacy-preflight.md「定位来源」一致。
- 来源组的先后是固定约定：按 checker 扫描范围的顺序（逐提交的说明、patch、变更路径与
  blob），同一来源内按 checker 检查规则的顺序；不在范围内的来源组排在最后，按规则顺序和
  两个摘要排。不按摘要排序，因为提交来源的摘要含提交 OID，OID 里带提交时间。同一路径在
  范围内有几版不同内容，就按（来源摘要, 完整内容摘要）各有几组，都能定位与登记。
- --record 仅当规则为 local-user-path 且命中行中的用户名段全部属于占位符白名单时，把
  synthetic 例外写入 Git 公共目录的 privacy-reviewed.json，并复用 checker 的加载校验自检；
  其他规则、非占位符用户名或未能映射的诊断一律转人工并以退出码 2 结束，不静默放行。
- --confirm 一次只登记一处「本人确认」例外（owner-confirmed）：它登记的是本人已就该处命中
  作出明确答复、同意按现状提交发表这一事实，不是对内容性质的判断。写入前核对这一处确实
  在范围内、三项证据齐全、没有登记重复；没有通配、规则级、文件级或一次登记多处的用法。
  --dry-run 只核对并打印将写入的登记，不写文件。

  python3 privacy-map.py [--repo PATH] BASE HEAD --confirm --rule 规则名 \\
    --source-sha256 诊断中的来源摘要 --content-sha256 诊断中的完整内容摘要 \\
    --hit 该规则在这份内容里的命中序号 --reviewer 登记人 --matter 事项 --event 事件号 \\
    --quote-file 存有本人原话的文件 [--dry-run]
"""
import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from privacy_check import (  # noqa: E402
    Checker, OWNER_CONFIRMED, PrivacyError, RULES, digest, visible,
)

DIAGNOSTIC = re.compile(r'rule=(\S+) source_sha256=([0-9a-f]{64}) content_sha256=([0-9a-f]{64}) line=(\d+)')
# Groups that share one source follow the order the checker checks the rules in.
RULE_ORDER = {name: number for number, name in enumerate(RULES)}
# 占位符用户名段：文档示例与合成夹具的常见取值；命中行含任何其他段都转人工。
PLACEHOLDER_SEGMENTS = frozenset({
    'demo', 'example', 'sample', 'test', 'testuser', 'user', 'username', 'someone',
    'alice', 'bob', 'carol', 'dummy', 'placeholder', 'your-path', 'yourpath', 'xxx', '...',
})
LOCAL_USER_PATH = re.compile(r'(?:/(?:Users|home)/([\w.-]+)|[A-Za-z]:[\\/]+Users[\\/]+([\w.-]+))')


def git(repo, *args):
    return subprocess.run(['git', '-C', repo, *args], check=True, capture_output=True).stdout


def is_ancestor(repo, base, head):
    return subprocess.run(['git', '-C', repo, 'merge-base', '--is-ancestor', base, head],
                          capture_output=True).returncode == 0


def source_lines(data, wanted_lines):
    text = data.decode('utf-8', 'replace').split('\n')
    for number in sorted(wanted_lines):
        segment = text[number - 1] if 0 < number <= len(text) else ''
        yield number, segment, [a or b for a, b in LOCAL_USER_PATH.findall(segment)]


class Candidate:
    __slots__ = ('source', 'content', 'commits')

    def __init__(self, source, content):
        self.source = source
        self.content = content
        self.commits = []


def collect_sources(repo, base, head):
    """按 checker 的 scan_range 语义枚举范围内每个提交的全部来源（message / patch / path / blob）。

    同一来源字符串（例如同一路径的 blob）在范围内有几份不同内容，就各是一个候选，键是
    （来源摘要, 完整内容摘要）；顺序按这对摘要在扫描中第一次出现的位置。
    """
    commits = git(repo, 'rev-list', '--reverse', f'{base}..{head}').decode().split()
    subjects = {oid: git(repo, 'log', '-1', '--format=%s', oid).decode().strip() for oid in commits}
    candidates = {}

    def add(source, content, oid):
        key = (digest(source), hashlib.sha256(content).hexdigest())
        candidate = candidates.get(key)
        if candidate is None:
            candidate = candidates[key] = Candidate(source, content)
        candidate.commits.append(f'{oid[:7]} {subjects[oid]}')

    for oid in commits:
        add('commit:' + oid + ':message', git(repo, 'show', '-s', '--format=%B', oid), oid)
        add('commit:' + oid + ':patch',
            git(repo, 'show', '--format=', '--root', '-m', '--no-ext-diff', '--no-textconv',
                '--no-renames', '--full-index', '--binary', oid), oid)
        raw_paths = git(repo, 'diff-tree', '--root', '-m', '-r', '--no-commit-id', '--name-only',
                        '--no-renames', '-z', oid).split(b'\0')
        for raw_path in sorted(set(p for p in raw_paths if p)):
            path = raw_path.decode('utf-8', 'surrogateescape')
            add('path:' + path, raw_path, oid)
            for entry in filter(None, git(repo, 'ls-tree', '-r', '-z', oid, '--', path).split(b'\0')):
                meta, entry_path = entry.split(b'\t', 1)
                _mode, kind, blob = meta.split()
                if kind != b'blob':
                    continue
                actual = entry_path.decode('utf-8', 'surrogateescape')
                add('blob:' + actual, git(repo, 'cat-file', 'blob', blob.decode('ascii')), oid)
    return candidates


def record_exceptions(repo, recordable, reviewer, reason_prefix):
    common = Path(git(repo, 'rev-parse', '--git-common-dir').decode().strip() or '.')
    if not common.is_absolute():
        common = Path(repo) / common
    path = common / 'privacy-reviewed.json'
    existing = json.loads(path.read_text()) if path.exists() else []
    # Only whole-content records mean a group is already covered; an owner-confirmed record
    # names one hit and cannot stand in for a synthetic record on the same binding.
    have = {(item['rule'], item['source_sha256'], item['content_sha256']) for item in existing
            if item['kind'] != OWNER_CONFIRMED}
    confirmed = {(item['rule'], item['source_sha256'], item['content_sha256']) for item in existing
                 if item['kind'] == OWNER_CONFIRMED}
    added = 0
    for group in recordable:
        key = (group['rule'], group['source_sha256'], group['content_sha256'])
        if key in confirmed:
            raise SystemExit('PRIVACY_MAP_RECORD_CONFLICT: 同一来源内容已有本人确认登记，'
                             '整条放行的 synthetic 登记与它冲突；未写入')
        if key in have:
            continue
        existing.append({
            'rule': group['rule'],
            'source_sha256': group['source_sha256'],
            'content_sha256': group['content_sha256'],
            'kind': 'synthetic',
            'reason': f'{reason_prefix}{group["source"]}（提交 {"; ".join(group["commits"])}）第 '
                      f'{group["lines"]} 行仅含占位符用户名段 {group["segments"]}（文档示例 / 合成夹具），'
                      '非真实本机目录；来源与内容摘要按诊断精确绑定并逐行核对。',
            'reviewed_by': reviewer,
            'evidence': f'git show {group["commits"][0].split()[0]} -- 相关路径；'
                        'privacy-map.py 按 (rule, source, content) 摘要匹配定位',
        })
        added += 1
    path.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + '\n')
    # 复用 checker 的加载校验，确保写出的记录可被门禁接受。
    try:
        Checker(repo).load_exceptions()
    except PrivacyError as error:
        raise SystemExit(f'PRIVACY_MAP_RECORD_INVALID: 登记文件未通过 checker 校验：{error}')
    return path, added, len(existing)


OWNER_REASON = ('本人已就该处命中作出明确答复，同意按现状提交发表；'
                '此条登记的是答复本身，不是对内容性质的判断')


def hit_positions(content, rule):
    """1-based ordinal and line of each match of one checker rule in a source's bytes."""
    if rule not in RULES:
        return []
    try:
        text = content.decode('utf-8')
    except UnicodeError:
        return []
    return [(number, text.count('\n', 0, match.start()) + 1)
            for number, match in enumerate(RULES[rule].finditer(text), 1)]


def resolve_range(repo, base, head):
    base = git(repo, 'rev-parse', '--verify', f'{base}^{{commit}}').decode().strip()
    head = git(repo, 'rev-parse', '--verify', f'{head}^{{commit}}').decode().strip()
    if not is_ancestor(repo, base, head):
        return None
    return base, head


def write_registry(path, data):
    """Replace the registry in one step; the bytes before the replace stay intact on failure."""
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix='.privacy-reviewed.', suffix='.tmp')
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            if path.exists():
                os.fchmod(descriptor, stat.S_IMODE(path.stat().st_mode))
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(descriptor)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def confirm_owner_exception(repo, base, head, args):
    """Register one owner-confirmed hit. Returns the exit code; writes only after every check."""
    try:
        # Read as bytes: the answer is kept exactly as written, with no line-ending conversion.
        quote = Path(args.quote_file).read_bytes().decode('utf-8')
    except (OSError, UnicodeError):
        print('PRIVACY_MAP_CONFIRM_REJECTED: 原话文件无法按 UTF-8 完整读取；未写入')
        return 2
    if not quote.strip() or not visible(quote):
        print('PRIVACY_MAP_CONFIRM_REJECTED: 原话只有空白或不可见字符，不能登记；未写入')
        return 2
    if not visible(args.matter) or not visible(args.event):
        print('PRIVACY_MAP_CONFIRM_REJECTED: 事项或事件号只有空白或不可见字符，不能登记；未写入')
        return 2
    Checker(repo)  # An already invalid registry is reported as is, never repaired here.
    if args.rule not in RULES:
        print(f'PRIVACY_MAP_CONFIRM_REJECTED: 规则 {args.rule} 不能用本人确认放行'
              '（local-denylist 与 binary-content 不可例外）；未写入')
        return 2
    candidate = collect_sources(repo, base, head).get((args.source_sha256, args.content_sha256))
    if candidate is None:
        print('PRIVACY_MAP_CONFIRM_REJECTED: 这对来源摘要与完整内容摘要不是范围内任何提交的'
              'message / patch / path / blob 来源；未写入')
        return 2
    try:
        text = candidate.content.decode('utf-8')
    except UnicodeError:
        text = ''
    # Same rule patterns and the same scan order as the checker, so ordinal N is its Nth hit.
    matches = [] if '\0' in text else list(RULES[args.rule].finditer(text))
    if not 1 <= args.hit <= len(matches):
        print(f'PRIVACY_MAP_CONFIRM_REJECTED: 来源 {candidate.source} 中 {args.rule} 共 {len(matches)} 处命中，'
              f'没有第 {args.hit} 处；未写入')
        return 2
    entry = {
        'rule': args.rule,
        'source_sha256': args.source_sha256,
        'content_sha256': args.content_sha256,
        'hit': args.hit,
        'kind': OWNER_CONFIRMED,
        'reason': OWNER_REASON,
        'reviewed_by': args.reviewer.strip(),
        'evidence': {'matter': args.matter.strip(), 'event': args.event.strip(), 'quote': quote},
    }
    binding = (entry['rule'], entry['source_sha256'], entry['content_sha256'])
    line = text.count('\n', 0, matches[args.hit - 1].start()) + 1
    located = (f'来源={candidate.source}  提交={"; ".join(candidate.commits)}  '
               f'hit={args.hit}/{len(matches)}  line={line}')
    # Read the registry again right before writing, so nothing registered meanwhile is lost.
    path = Path(git(repo, 'rev-parse', '--git-common-dir').decode().strip() or '.')
    if not path.is_absolute():
        path = Path(repo) / path
    path = (path / 'privacy-reviewed.json').resolve()
    previous = path.read_bytes() if path.exists() else None
    try:
        data = json.loads(previous.decode('utf-8')) if previous is not None else []
    except ValueError:
        data = None
    if not isinstance(data, list):
        print('PRIVACY_MAP_CONFIRM_REJECTED: 登记文件在核对之后发生了变化或无法读取；未写入，请重新运行')
        return 2
    for number, item in enumerate(data, 1):
        if (item['rule'], item['source_sha256'], item['content_sha256']) != binding:
            continue
        # Another owner-confirmed record for a different hit of this source is fine.
        if item['kind'] != OWNER_CONFIRMED:
            print(f'PRIVACY_MAP_CONFIRM_REJECTED: 第 {number} 条登记已整条放行这份来源内容；未写入')
            return 2
        if item['hit'] == args.hit:
            print(f'PRIVACY_MAP_CONFIRM_REJECTED: 第 {number} 条登记已指向同一处命中；未写入')
            return 2
    if args.dry_run:
        print('只读预演：核对通过，未写入。正式登记时追加的这一条是：')
        print(json.dumps(entry, ensure_ascii=False, indent=2))
        print('定位：' + located)
        return 0
    data.append(entry)
    try:
        write_registry(path, data)
    except OSError as error:
        print(f'PRIVACY_MAP_CONFIRM_WRITE_FAILED: 登记文件未能写入，原文件未变（{type(error).__name__}）；未登记')
        return 1
    try:
        Checker(repo).load_exceptions()
    except PrivacyError as error:
        if previous is None:
            path.unlink()
        else:
            path.write_bytes(previous)
        print(f'PRIVACY_MAP_CONFIRM_INVALID: 写入后未通过 checker 加载校验，已恢复登记文件原状：{error}')
        return 1
    print(f'已登记 1 条 owner-confirmed 例外到 {path}（现共 {len(data)} 条，已通过 checker 加载校验）')
    print('定位：' + located)
    print('下一步：运行 privacy_check.py audit 回读，确认只放行了这一处。')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--repo', default='.')
    parser.add_argument('base')
    parser.add_argument('head')
    parser.add_argument('--record', action='store_true', help='把全占位符 local-user-path 命中登记为 synthetic 例外')
    parser.add_argument('--reason-prefix', default='')
    parser.add_argument('--reviewer')
    confirm = parser.add_argument_group('--confirm', '一次登记一处本人确认例外（owner-confirmed）')
    confirm.add_argument('--confirm', action='store_true', help='登记一处本人确认例外；一次调用只登记一处')
    confirm.add_argument('--dry-run', action='store_true', help='只核对并打印将写入的登记，不写文件')
    confirm.add_argument('--rule', help='诊断中的规则名')
    confirm.add_argument('--source-sha256', help='诊断中的 64 位 source_sha256')
    confirm.add_argument('--content-sha256', help='诊断中的 64 位 content_sha256')
    confirm.add_argument('--hit', type=int, help='该规则在这份内容里的命中序号（从 1 起），取映射输出的 hit= 序号')
    confirm.add_argument('--matter', help='本人答复所在的事项')
    confirm.add_argument('--event', help='本人答复的事件号')
    confirm.add_argument('--quote-file', help='存有本人原话的 UTF-8 文件，内容逐字保存')
    args = parser.parse_args()
    if args.record and not (args.reviewer or '').strip():
        parser.error('--record 需要同时提供 --reviewer（审查记录的 reviewed_by 字段）')
    confirm_only = [args.dry_run] + [value for value in (args.rule, args.source_sha256, args.content_sha256, args.hit,
                                                        args.matter, args.event, args.quote_file)
                                      if value is not None]
    if args.confirm:
        if args.record:
            parser.error('--record 与 --confirm 不能同时使用')
        required = {'--rule': args.rule, '--source-sha256': args.source_sha256,
                    '--content-sha256': args.content_sha256, '--reviewer': args.reviewer,
                    '--matter': args.matter, '--event': args.event, '--quote-file': args.quote_file}
        missing = [flag for flag, value in required.items() if value is None or not value.strip()]
        if args.hit is None:
            missing.append('--hit')
        if missing:
            parser.error('--confirm 需要同时提供 ' + '、'.join(missing))
        resolved = resolve_range(args.repo, args.base, args.head)
        if resolved is None:
            print('PRIVACY_MAP_RANGE_INVALID: base 不是 head 的祖先')
            return 2
        try:
            return confirm_owner_exception(args.repo, *resolved, args)
        except PrivacyError as error:
            print(str(error))
            return 1
    elif any(confirm_only):
        # Without --confirm these would be ignored; a --dry-run that is ignored writes for real.
        parser.error('--dry-run、--rule、--source-sha256、--content-sha256、--hit、--matter、--event、'
                     '--quote-file 只与 --confirm 连用')

    groups = {}
    for line in sys.stdin:
        match = DIAGNOSTIC.search(line)
        if match:
            rule, source_sha, content_sha, number = match.groups()
            groups.setdefault((rule, source_sha, content_sha), set()).add(int(number))
    if not groups:
        print('未从标准输入解析到任何诊断行（期望 PRIVACY_REVIEW_REQUIRED 下的 rule=... 行）')
        return 2

    resolved = resolve_range(args.repo, args.base, args.head)
    if resolved is None:
        print('PRIVACY_MAP_RANGE_INVALID: base 不是 head 的祖先')
        return 2
    base, head = resolved

    candidates = collect_sources(args.repo, base, head)
    # The group order is a fixed contract: the order the checker scans the range's sources,
    # which is the order collect_sources records them in (one candidate per source and content),
    # then every group not in the range. Sorting by digest would not be fixed: a commit's source
    # digest holds its OID.
    scan_position = {key: number for number, key in enumerate(candidates)}

    def group_key(item):
        (rule, source_sha, content_sha), _ = item
        position = scan_position.get((source_sha, content_sha))
        return (position is None, position or 0, RULE_ORDER.get(rule, len(RULES)), source_sha, content_sha)
    existing = None
    recordable, manual = [], []
    for (rule, source_sha, content_sha), lines in sorted(groups.items(), key=group_key):
        print(f'== rule={rule} src={source_sha[:12]}… cnt={content_sha[:12]}… lines={sorted(lines)}')
        candidate = candidates.get((source_sha, content_sha))
        if candidate is None:
            print('   !! 这对来源摘要与完整内容摘要没有出现在范围内任何提交的 message / patch / path / blob 来源里'
                  '（可能是 PR 标题正文、批处理 / 钩子说明或暂存 patch）→ 人工')
            manual.append((rule, 'unmapped'))
            continue
        print(f'   来源={candidate.source}  提交={candidate.commits}')
        positions = hit_positions(candidate.content, rule)
        if positions:
            print('   命中序号（登记本人确认例外时 --hit 取此序号）：'
                  + ' '.join(f'hit={number}(L{line})' for number, line in positions))
        segments = set()
        for number, segment, found in source_lines(candidate.content, lines):
            segments.update(found)
            print(f'   L{number}: 用户名段={found or "—"}  | {segment.strip()[:110]}')
        if rule != 'local-user-path':
            print('   → 非 local-user-path 规则，占位符白名单不适用 → 人工')
            manual.append((rule, candidate.source))
        elif segments and segments <= PLACEHOLDER_SEGMENTS:
            if existing is None:
                try:
                    existing = Checker(args.repo).exceptions
                except PrivacyError as error:
                    print(str(error))
                    return 1
            binding = (rule, source_sha, content_sha)
            if any(item['kind'] == OWNER_CONFIRMED and
                   (item['rule'], item['source_sha256'], item['content_sha256']) == binding for item in existing):
                # A whole-content synthetic record may not sit under an owner-confirmed record.
                print(f'   → 同一来源内容已有本人确认登记，整条放行的 synthetic 与它冲突 {sorted(segments)} → 人工')
                manual.append((rule, candidate.source))
            else:
                print(f'   → 全部占位符 ✓ {sorted(segments)}')
                recordable.append({'rule': rule, 'source_sha256': source_sha, 'content_sha256': content_sha,
                                   'source': candidate.source, 'commits': candidate.commits,
                                   'lines': sorted(lines), 'segments': sorted(segments)})
        else:
            print(f'   → 含非占位符用户名段 {sorted(segments) or "（未解析出段）"} → 人工')
            manual.append((rule, candidate.source))

    if args.record and recordable:
        path, added, total = record_exceptions(args.repo, recordable, args.reviewer.strip(), args.reason_prefix)
        print(f'\n已写入 {added} 条例外到 {path}（现共 {total} 条，已通过 checker 加载校验）')
    elif recordable:
        print(f'\n{len(recordable)} 组可登记（加 --record --reviewer 写入 privacy-reviewed.json）')
    if manual:
        print(f'\n!! {len(manual)} 组需人工处理：{manual}')
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
