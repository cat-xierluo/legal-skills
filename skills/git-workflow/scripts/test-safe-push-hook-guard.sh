#!/usr/bin/env bash
# safe-push.sh 的 pre-push 守卫：真实 Git 夹具 + 本地 bare 远端。
# 先以裸 push 证明缺失的 hook 会被 Git 静默跳过，再核对稀疏缺件与非可执行文件被拒、
# 补回目录后门禁实际运行，以及三种不应误拒的形态。只操作临时夹具。
set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SAFE_PUSH="$SCRIPT_DIR/safe-push.sh"

pass=0
fail=0

ok() {
  printf 'PASS: %s\n' "$1"
  pass=$((pass + 1))
}

not_ok() {
  printf 'FAIL: %s\n' "$1" >&2
  fail=$((fail + 1))
}

WORK=$(mktemp -d "${TMPDIR:-/tmp}/git-safe-push-hook.XXXXXX")
trap 'rm -rf "$WORK"' EXIT

# 隔离全局/系统配置，排除本机真实身份与钩子配置干扰
GLOBAL_CFG="$WORK/global-gitconfig"
cat > "$GLOBAL_CFG" <<'EOF'
[user]
	name = cat-xierluo
	email = 66555304+cat-xierluo@users.noreply.github.com
[init]
	defaultBranch = main
EOF
export GIT_CONFIG_GLOBAL="$GLOBAL_CFG"
export GIT_CONFIG_SYSTEM=/dev/null

OUT="$WORK/out.txt"
ERR="$WORK/err.txt"
NAME="cat-xierluo"
EMAIL="66555304+cat-xierluo@users.noreply.github.com"

# 建一个带树内 pre-push 的仓库：main 已推到 bare 远端，feat/hook 领先一个提交。
fixture() {
  local dir="$1"
  git init --bare -q "$dir/remote.git"
  git init -q "$dir/repo"
  git -C "$dir/repo" remote add origin "$dir/remote.git"
  mkdir -p "$dir/repo/scripts/hooks" "$dir/repo/src"
  cat > "$dir/repo/scripts/hooks/pre-push" <<'HOOK'
#!/bin/sh
# 夹具门禁：Git 实际调用本 hook 时在工作树根留痕。
printf 'ran\n' > "$(git rev-parse --show-toplevel)/.hook-ran"
exit 0
HOOK
  chmod +x "$dir/repo/scripts/hooks/pre-push"
  printf 'base\n' > "$dir/repo/src/a.txt"
  git -C "$dir/repo" add -A
  git -C "$dir/repo" commit -qm base
  git -C "$dir/repo" push -q origin main
  git -C "$dir/repo" switch -qc feat/hook
  printf 'change\n' > "$dir/repo/src/b.txt"
  git -C "$dir/repo" add -A
  git -C "$dir/repo" commit -qm change
}

next_commit() {
  local dir="$1" message="$2" file="$3"
  printf '%s\n' "$message" > "$dir/repo/src/$file"
  git -C "$dir/repo" add "src/$file"
  git -C "$dir/repo" commit -qm "$message"
}

push_with_gate() {
  "$SAFE_PUSH" --repo "$1/repo" --base origin/main --remote origin --branch feat/hook \
    --expected-name "$NAME" --expected-email "$EMAIL" >"$OUT" 2>"$ERR"
}

expect_rejected() {
  local name="$1" dir="$2" rc=0 before after
  before=$(git --git-dir="$dir/remote.git" rev-parse -q --verify refs/heads/feat/hook 2>/dev/null || printf none)
  push_with_gate "$dir" || rc=$?
  if [ "$rc" -eq 0 ]; then
    cat "$OUT" "$ERR" >&2
    not_ok "$name (unexpected success)"
    return
  fi
  grep -qF "SAFE_PUSH_HOOK_MISSING" "$OUT" "$ERR" || {
    cat "$OUT" "$ERR" >&2
    not_ok "$name (missing SAFE_PUSH_HOOK_MISSING)"
    return
  }
  after=$(git --git-dir="$dir/remote.git" rev-parse -q --verify refs/heads/feat/hook 2>/dev/null || printf none)
  if [ "$after" != "$before" ]; then not_ok "$name (remote ref changed)"; return; fi
  if [ -e "$dir/repo/.hook-ran" ]; then not_ok "$name (hook ran)"; return; fi
  ok "$name"
}

expect_allowed() {
  local name="$1" dir="$2" runs_gate="$3" rc=0
  push_with_gate "$dir" || rc=$?
  if [ "$rc" -ne 0 ]; then
    cat "$OUT" "$ERR" >&2
    not_ok "$name (unexpected exit $rc)"
    return
  fi
  grep -qF "SAFE_PUSH_OK" "$OUT" || { cat "$OUT" "$ERR" >&2; not_ok "$name (missing SAFE_PUSH_OK)"; return; }
  if [ "$(git -C "$dir/repo" rev-parse HEAD)" != "$(git --git-dir="$dir/remote.git" rev-parse refs/heads/feat/hook)" ]; then
    not_ok "$name (remote ref differs from verified oid)"
    return
  fi
  if [ "$runs_gate" = yes ]; then
    grep -qF "HOOK_GATE_OK: scripts/hooks/pre-push" "$OUT" || { cat "$OUT" "$ERR" >&2; not_ok "$name (missing HOOK_GATE_OK)"; return; }
    [ -f "$dir/repo/.hook-ran" ] || { not_ok "$name (pre-push did not run)"; return; }
  elif grep -qF "HOOK_GATE_OK" "$OUT"; then
    not_ok "$name (unexpected HOOK_GATE_OK)"
    return
  fi
  ok "$name"
}

# A. 稀疏检出把 core.hooksPath 指向的树内目录排除在外。
sparse="$WORK/sparse"
mkdir -p "$sparse"
fixture "$sparse"
git -C "$sparse/repo" config core.hooksPath scripts/hooks
git -C "$sparse/repo" sparse-checkout set --cone --no-sparse-index -- src
if [ -e "$sparse/repo/scripts/hooks/pre-push" ]; then
  not_ok "fixture: sparse checkout removes the tracked hook from disk"
else
  ok "fixture: sparse checkout removes the tracked hook from disk"
fi

# 守卫所针对的缺口：不经 safe-push 时 push 成功，hook 没有运行。
git -C "$sparse/repo" push -q origin HEAD:refs/heads/feat/unguarded
if git --git-dir="$sparse/remote.git" rev-parse -q --verify refs/heads/feat/unguarded >/dev/null 2>&1 \
  && [ ! -e "$sparse/repo/.hook-ran" ]; then
  ok "without the guard, plain git push succeeds and silently skips the missing hook"
else
  not_ok "without the guard, plain git push succeeds and silently skips the missing hook"
fi

expect_rejected "sparse tree lacking the tracked pre-push is rejected before push" "$sparse"

# B. 把目录加回稀疏检出后，门禁实际运行并推送。
git -C "$sparse/repo" sparse-checkout add scripts/hooks
if [ -x "$sparse/repo/scripts/hooks/pre-push" ]; then
  ok "fixture: adding the directory restores an executable hook"
else
  not_ok "fixture: adding the directory restores an executable hook"
fi
expect_allowed "restored hook directory lets the gate run and the push proceed" "$sparse" yes

# C. 文件在但不可执行：Git 同样静默忽略。
chmod -x "$sparse/repo/scripts/hooks/pre-push"
rm -f "$sparse/repo/.hook-ran"
next_commit "$sparse" later e.txt
expect_rejected "tracked pre-push that is not executable is rejected" "$sparse"

# D. 以下三种形态不属于本守卫，不得误拒。
plain="$WORK/plain"
mkdir -p "$plain"
fixture "$plain"
git -C "$plain/repo" config core.hooksPath .githooks
expect_allowed "hooksPath with no pre-push in the pushed tree is not a false positive" "$plain" no

mkdir -p "$WORK/empty-hooks"
git -C "$plain/repo" config core.hooksPath "$WORK/empty-hooks"
next_commit "$plain" second c.txt
expect_allowed "absolute hooksPath outside the tree follows the repository's own convention" "$plain" no

git -C "$plain/repo" config --unset core.hooksPath
next_commit "$plain" third d.txt
expect_allowed "unset hooksPath is outside this guard" "$plain" no

printf 'SUMMARY: pass=%s fail=%s\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
