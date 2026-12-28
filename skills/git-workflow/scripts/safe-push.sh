#!/usr/bin/env bash
# 身份及隐私门禁绑定 push：核验完整 PR range，只 push 已核验的 immutable OID。

set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO="."
BASE_REF=""
REMOTE="origin"
BRANCH=""
EXPECTED_NAME="${EXPECTED_GIT_NAME:-}"
EXPECTED_EMAIL="${EXPECTED_GIT_EMAIL:-}"

die() {
  local code="$1"
  shift
  printf '%s: %s\n' "$code" "$*" >&2
  exit 1
}

while [ "$#" -gt 0 ]; do
  [ "$#" -ge 2 ] || die "SAFE_PUSH_USAGE" "参数不完整"
  case "$1" in
    --repo) REPO="$2"; shift 2 ;;
    --base) BASE_REF="$2"; shift 2 ;;
    --remote) REMOTE="$2"; shift 2 ;;
    --branch) BRANCH="$2"; shift 2 ;;
    --expected-name) EXPECTED_NAME="$2"; shift 2 ;;
    --expected-email) EXPECTED_EMAIL="$2"; shift 2 ;;
    *) die "SAFE_PUSH_USAGE" "未知或不完整参数：$1" ;;
  esac
done

[ -n "$BASE_REF" ] || die "SAFE_PUSH_BASE_MISSING" "必须显式提供 PR integration base（例如 origin/main）"
[ -n "$EXPECTED_NAME" ] || die "SAFE_PUSH_IDENTITY_MISSING" "必须提供 expected name"
[ -n "$EXPECTED_EMAIL" ] || die "SAFE_PUSH_IDENTITY_MISSING" "必须提供 expected email"
current_branch=$(git --no-replace-objects -C "$REPO" branch --show-current 2>/dev/null) || \
  die "SAFE_PUSH_NOT_REPOSITORY" "无法读取当前分支：$REPO"
[ -n "$current_branch" ] || die "SAFE_PUSH_DETACHED_HEAD" "detached HEAD 不允许 push"
[ -n "$BRANCH" ] || BRANCH="$current_branch"
[ "$BRANCH" = "$current_branch" ] || \
  die "SAFE_PUSH_BRANCH_MISMATCH" "current=$current_branch requested=$BRANCH"
case "$BASE_REF" in
  */*)
    case "$BASE_REF" in
      "$REMOTE"/*) ;;
      *) die "SAFE_PUSH_BASE_REMOTE_MISMATCH" "base=$BASE_REF 必须属于 remote=${REMOTE}（或不写 remote 前缀、留作裸分支名自动规范化为 ${REMOTE}/<branch>）" ;;
    esac
    ;;
  *)
    # 裸分支名（如 --base main）规范化为 "$REMOTE/<branch>"，与白名单
    # spawn-worker 的常见调用一致；后续 base_branch 派生与 fetch 校验沿用
    # 规范化后的值。含 '/' 但前缀不是 $REMOTE 的情形已被上一种 case 拒绝。
    BASE_REF="${REMOTE}/$BASE_REF"
    ;;
esac

base_branch=${BASE_REF#"$REMOTE"/}
git --no-replace-objects -C "$REPO" fetch -- "$REMOTE" "+refs/heads/$base_branch:refs/remotes/$REMOTE/$base_branch" >/dev/null || \
  die "SAFE_PUSH_FETCH_FAILED" "无法刷新 integration base：$BASE_REF"

verified_base=$(git --no-replace-objects -C "$REPO" rev-parse --verify "$BASE_REF^{commit}") || \
  die "SAFE_PUSH_BAD_BASE" "无法解析已刷新的 integration base"
verified_oid=$(git --no-replace-objects -C "$REPO" rev-parse --verify 'HEAD^{commit}') || \
  die "SAFE_PUSH_BAD_HEAD" "无法解析当前 HEAD"
"$SCRIPT_DIR/check-outgoing-identities.sh" \
  --repo "$REPO" --base "$BASE_REF" --head "$verified_oid" --expected-base-oid "$verified_base" \
  --expected-name "$EXPECTED_NAME" --expected-email "$EXPECTED_EMAIL"
privacy_baseline_args=()
if [ "$base_branch" = main ]; then
  privacy_baseline_args=(--baseline-remote "$REMOTE")
fi
python3 "$SCRIPT_DIR/privacy_check.py" --repo "$REPO" range \
  --base-oid "$verified_base" --head-oid "$verified_oid" "${privacy_baseline_args[@]}"
[ "$(git --no-replace-objects -C "$REPO" rev-parse --verify "$BASE_REF^{commit}")" = "$verified_base" ] || \
  die "SAFE_PUSH_BASE_CHANGED" "隐私/身份核验期间 integration base 已变化"
[ "$(git --no-replace-objects -C "$REPO" rev-parse --verify 'HEAD^{commit}')" = "$verified_oid" ] || \
  die "SAFE_PUSH_HEAD_CHANGED" "隐私/身份核验期间 HEAD 已变化；拒绝 push"

# Git 对 core.hooksPath 指向的缺失或不可执行 hook 静默跳过；该路径是目录时 Git
# 报错后可能不退出。稀疏检出把树内 hook 目录排除后，pre-push 的全套测试不会运行，
# push 仍然成功。这里让 Git 解析它实际会执行的 hook 目录，多余斜杠、"."、".." 和
# 指向工作树内的绝对路径因此落到同一位置。推送树在该位置自带 pre-push 时，只放行
# 一种状态：工作树上是同一个位置的普通可执行文件，内容与推送树里的 blob 相同。
# 文件缺失或不可执行、按字面解析的路径执行不到、推送树在字面路径上的某一级不是
# 普通目录或普通文件、文件或所在目录被符号链接替换或重定向、原始字节与推送树 blob
# 检出后应有的字节不同，都在推送前拒绝。未配置 hooksPath 时沿各仓库自己的
# 启用约定。解析后的目录不在当前工作树内时不核对它的内容；但推送树在字面位置自带
# pre-push 时，被重定向到别处的配置同样拒绝。

# 把 hooksPath 按字面折算成以 / 开头的目录：不展开通配符，"." 与空组件忽略，
# ".." 在根目录处截断。
hook_lexical_dir() {
  local rest out part
  case "$1" in
    /*) rest="$1" ;;
    *) rest="$2/$1" ;;
  esac
  out=""
  while [ -n "$rest" ]; do
    part="${rest%%/*}"
    if [ "$part" = "$rest" ]; then rest=""; else rest="${rest#*/}"; fi
    case "$part" in
      ''|.) continue ;;
      ..) out="${out%/*}" ;;
      *) out="$out/$part" ;;
    esac
  done
  printf '%s\n' "${out:-/}"
}

# 字面目录落在当前工作树内时，输出它相对工作树根的路径。走到工作树根之前逐级取
# 磁盘上的物理路径，经别名访问工作树根时结论相同；工作树根之后保持字面。不落在
# 当前工作树内时不输出。
hook_dir_in_worktree() {
  local rest="$1" reached=no walked="" rel="" comp resolved
  while [ -n "$rest" ]; do
    comp="${rest%%/*}"
    if [ "$comp" = "$rest" ]; then rest=""; else rest="${rest#*/}"; fi
    [ -n "$comp" ] || continue
    if [ "$reached" = yes ]; then
      rel="${rel:+$rel/}$comp"
      continue
    fi
    walked="$walked/$comp"
    if resolved=$(cd -P "$walked" 2>/dev/null && pwd -P); then walked="$resolved"; fi
    if [ "$walked" = "$top" ]; then
      reached=yes
      rel=""
    fi
  done
  [ "$reached" = yes ] || return 0
  printf '%s\n' "$rel"
}

# 把推送树在该路径上的条目读进 entry_record（"<mode> <type> <oid>\t<路径>"）；
# 该路径上没有条目时置空，Git 读不出来时返回非零。
read_tree_entry() {
  entry_record=$(git --no-replace-objects -C "$REPO" ls-tree --full-tree "$verified_oid" -- ":(literal)$1" 2>/dev/null)
}

# 工作树内的字面 hook 目录中，某一级在工作树上是符号链接、推送树在同一位置又有
# 条目时，Git 执行的不是推送树里的 hook。
verify_hook_dir_not_redirected() {
  local rest="$1" rel="" comp entry_mode entry_type
  [ -n "$rest" ] || return 0
  while [ -n "$rest" ]; do
    comp="${rest%%/*}"
    if [ "$comp" = "$rest" ]; then rest=""; else rest="${rest#*/}"; fi
    rel="${rel:+$rel/}$comp"
    if [ -L "$top/$rel" ]; then
      read_tree_entry "$rel" || \
        die "SAFE_PUSH_HOOK_CHECK_FAILED" "无法读取推送树在 ${rel} 的条目，未核 pre-push 是否被重定向"
      if [ -n "$entry_record" ]; then
        read -r entry_mode entry_type _ <<<"$entry_record"
        if [ "$entry_mode" = 120000 ]; then
          die "SAFE_PUSH_HOOK_REPLACED" "core.hooksPath 指向 ${hooks_path}，工作树的 ${rel} 是符号链接，推送树在同一位置记的也是符号链接；这里只放行普通目录里的普通文件。把 ${rel} 改为普通目录后重新提交。"
        fi
        die "SAFE_PUSH_HOOK_REPLACED" "core.hooksPath 指向 ${hooks_path}，工作树的 ${rel} 是符号链接，推送树在同一位置是 ${entry_mode} ${entry_type}；Git 执行的不是树里的 pre-push。把 ${rel} 恢复为检出的普通目录后重试。"
      fi
    fi
  done
}

# 推送树在字面 hook 路径上没有 pre-push 时，逐级看它的上级目录：某一级在推送树里
# 存在却不是普通目录（符号链接、文件、子模块），工作树里的 hook 就不来自推送树。
verify_hook_path_in_tree() {
  local rest rel="" comp path_mode path_type
  rest="${1%/*}"
  [ "$rest" != "$1" ] || return 0
  while [ -n "$rest" ]; do
    comp="${rest%%/*}"
    if [ "$comp" = "$rest" ]; then rest=""; else rest="${rest#*/}"; fi
    rel="${rel:+$rel/}$comp"
    read_tree_entry "$rel" || \
      die "SAFE_PUSH_HOOK_CHECK_FAILED" "无法读取推送树在 ${rel} 的条目，未核 pre-push 是否来自推送树"
    [ -n "$entry_record" ] || return 0
    read -r path_mode path_type _ <<<"$entry_record"
    if [ "$path_mode" != 040000 ]; then
      die "SAFE_PUSH_HOOK_NOT_A_FILE" "推送树把 ${rel} 记为 ${path_mode} ${path_type}，不是普通目录；工作树里的 ${1} 不来自推送树，不作为门禁放行。把 ${rel} 改为普通目录、${1} 记为普通文件后重新提交。"
    fi
  done
}

verify_push_hook() {
  local hooks_path hook_dir top tree_path entry_record tab lexical written
  local entry_mode entry_type entry_rest entry_oid hook_file disk_oid literal_hook expected_oid expanded_hooks_path
  hooks_path=$(git --no-replace-objects -C "$REPO" config --get core.hooksPath || true)
  [ -n "$hooks_path" ] || return 0
  hook_dir=$(git --no-replace-objects -C "$REPO" rev-parse --path-format=absolute --git-path hooks 2>/dev/null) || \
    die "SAFE_PUSH_HOOK_CHECK_FAILED" "无法解析 core.hooksPath（需要 Git 2.31 及以上）；未核 pre-push 是否会运行"
  top=$(git --no-replace-objects -C "$REPO" rev-parse --show-toplevel) || \
    die "SAFE_PUSH_HOOK_CHECK_FAILED" "无法定位工作树根目录，未核 pre-push 是否会运行"
  # Git 2.48.1 对恰好写成 . 的 hooksPath 报 cannot run pre-push 后不退出。
  [ "$hooks_path" != "." ] || \
    die "SAFE_PUSH_HOOK_CHECK_FAILED" "core.hooksPath=. 时 Git 执行不到根目录的 hook（Git 2.48.1 实测报 cannot run pre-push 后不退出）；请写成 ./. 或带目录名的相对路径"
  # Git 读取 core.hooksPath 时会展开 ~，字面路径按同样的展开结果算。
  expanded_hooks_path=$(git --no-replace-objects -C "$REPO" config --type=path --get core.hooksPath 2>/dev/null) || \
    expanded_hooks_path="$hooks_path"
  hook_dir=${hook_dir%/}
  tree_path=""
  case "$hook_dir" in
    "$top") tree_path=pre-push ;;
    "$top"/*) tree_path="${hook_dir#"$top"/}/pre-push" ;;
  esac
  # Git 按字面逐级解析 hooksPath，中间目录不存在就静默跳过。
  case "$expanded_hooks_path" in
    /*) literal_hook="$expanded_hooks_path/pre-push" ;;
    *) literal_hook="$top/$expanded_hooks_path/pre-push" ;;
  esac
  lexical=$(hook_lexical_dir "$expanded_hooks_path" "$top")
  written=$(hook_dir_in_worktree "$lexical" "$top")
  if [ -n "$written" ]; then
    verify_hook_dir_not_redirected "$written" "$top"
    if [ -z "$tree_path" ]; then
      # Git 把目录解析到了工作树外。推送树在字面位置自带 pre-push 时，树里的门禁不会运行。
      read_tree_entry "$written/pre-push" || \
        die "SAFE_PUSH_HOOK_CHECK_FAILED" "无法读取推送树在 ${written}/pre-push 的条目，未核 pre-push 是否被重定向"
      if [ -n "$entry_record" ]; then
        die "SAFE_PUSH_HOOK_REPLACED" "core.hooksPath 指向 ${hooks_path}，Git 却解析到工作树外的 ${hook_dir}；推送树在 ${written} 自带 pre-push，树里的门禁不会运行。把 ${written} 恢复为检出的普通目录后重试。"
      fi
      return 0
    fi
  fi
  # 推送树的位置不在当前工作树内，或字面位置不落在这里：门禁另有来源。
  [ -n "$tree_path" ] || return 0
  read_tree_entry "$tree_path" || \
    die "SAFE_PUSH_HOOK_CHECK_FAILED" "无法读取推送树在 ${tree_path} 的条目，未核 pre-push 是否会运行"
  # 推送树在该位置不带 pre-push：门禁另有来源。字面路径上的某一级在推送树里
  # 不是普通目录时，工作树里的 hook 不来自推送树，仍不放行。
  if [ -z "$entry_record" ]; then
    verify_hook_path_in_tree "$tree_path"
    return 0
  fi
  tab=$(printf '\t')
  read -r entry_mode entry_type entry_rest <<<"$entry_record"
  IFS="$tab" read -r entry_oid _ <<<"$entry_rest"
  hook_file="$hook_dir/pre-push"
  if [ "$entry_type" != blob ] || [ "$entry_mode" = 120000 ]; then
    die "SAFE_PUSH_HOOK_NOT_A_FILE" "推送树的 ${tree_path} 是 ${entry_mode} ${entry_type}，不是普通文件，Git 执行的不是树里的内容；这里只放行普通文件。把它改为普通文件后重新提交。"
  fi
  # -f 与 -x 会跟随符号链接，而 Git 执行的是链接目标。
  if [ -L "$hook_file" ]; then
    die "SAFE_PUSH_HOOK_REPLACED" "工作树的 ${tree_path} 是符号链接，Git 执行的是链接目标而不是推送树里的文件。把它恢复为检出的普通文件后重试。"
  fi
  if [ ! -f "$hook_file" ] || [ ! -x "$hook_file" ] || [ ! -x "$literal_hook" ]; then
    die "SAFE_PUSH_HOOK_MISSING" "推送树自带 ${tree_path}，Git 却执行不到它：按字面解析 core.hooksPath=${hooks_path} 得到 ${literal_hook}，该位置没有可执行文件（路径里的每一级目录都必须真实存在），或工作树缺该文件、该文件不可执行。Git 会静默跳过，pre-push 门禁不会运行。把 ${tree_path%/pre-push} 加入稀疏检出（git sparse-checkout add ${tree_path%/pre-push}）或修正该路径后重试。"
  fi
  # 把推送树里的 blob 按本机属性做一次检出转换，工作树文件的原始字节必须与它相同。
  # 只比较磁盘内容经 clean 过滤后的对象号不够：固定输出的过滤器能让任意脚本通过。
  expected_oid=$(GIT_ATTR_SOURCE="$verified_oid" git --no-replace-objects -C "$top" cat-file --filters --path="$tree_path" "$entry_oid" 2>/dev/null | git --no-replace-objects hash-object --no-filters --stdin) || \
    die "SAFE_PUSH_HOOK_CHECK_FAILED" "无法换算推送树 ${tree_path} 检出后的内容，未核 Git 会执行的 pre-push"
  disk_oid=$(git --no-replace-objects hash-object --no-filters "$hook_file" 2>/dev/null) || \
    die "SAFE_PUSH_HOOK_CHECK_FAILED" "无法计算工作树 ${tree_path} 的内容指纹，未核 Git 会执行的 pre-push"
  if [ "$disk_oid" != "$expected_oid" ]; then
    die "SAFE_PUSH_HOOK_REPLACED" "工作树的 ${tree_path} 与推送树里的 pre-push 检出后应有的字节不同（工作树 ${disk_oid}，推送树检出后 ${expected_oid}），Git 执行的不是待推提交里的门禁。还原该文件或提交改动后重试。"
  fi
  printf 'HOOK_GATE_OK: %s\n' "$tree_path"
}

verify_push_hook
git --no-replace-objects -C "$REPO" push -- "$REMOTE" "$verified_oid:refs/heads/$BRANCH"
printf 'SAFE_PUSH_OK: remote=%s branch=%s oid=%s base=%s\n' \
  "$REMOTE" "$BRANCH" "$verified_oid" "$BASE_REF"
