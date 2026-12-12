#!/usr/bin/env bash
# safe-push.sh 的 pre-push 守卫：真实 Git 夹具 + 本地 bare 远端。
# 先以裸 push 证明缺失的 hook 会被 Git 静默跳过，再核对缺件与非可执行文件被拒、
# 等价路径写法不绕过、树内目录在推送前被拒、被符号链接替换或重定向的 hook 不放行、
# 内容与推送树不同的 hook 不放行、推送树在 hook 路径上不是普通目录或普通文件时不放行、
# 补回目录后门禁实际运行，以及不应误拒的形态。
# 只操作临时夹具。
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
BRANCH="feat/hook"
PUSH_TIMEOUT=30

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
  git -C "$dir/repo" switch -qc "$BRANCH"
  printf 'change\n' > "$dir/repo/src/b.txt"
  git -C "$dir/repo" add -A
  git -C "$dir/repo" commit -qm change
}

remote_ref() {
  git --git-dir="$1/remote.git" rev-parse -q --verify "refs/heads/$BRANCH" 2>/dev/null || printf none
}

# safe-push 放在独立进程组里运行，超时杀整组。Git 在 hook 路径是目录时可能报错后
# 不退出，这里保证守卫回归时测试自身不会挂住。
push_with_gate() {
  local dir="$1" rc=0 pid watchdog grouped=no
  if command -v perl >/dev/null 2>&1; then
    grouped=yes
    perl -e 'setpgrp(0, 0); exec @ARGV' "$SAFE_PUSH" --repo "$dir/repo" --base origin/main \
      --remote origin --branch "$BRANCH" --expected-name "$NAME" --expected-email "$EMAIL" >"$OUT" 2>"$ERR" &
  else
    "$SAFE_PUSH" --repo "$dir/repo" --base origin/main --remote origin --branch "$BRANCH" \
      --expected-name "$NAME" --expected-email "$EMAIL" >"$OUT" 2>"$ERR" &
  fi
  pid=$!
  (
    sleep "$PUSH_TIMEOUT"
    if [ "$grouped" = yes ]; then kill -KILL -- "-$pid" 2>/dev/null; fi
    kill -KILL "$pid" 2>/dev/null
  ) &
  watchdog=$!
  wait "$pid" || rc=$?
  kill "$watchdog" 2>/dev/null
  wait "$watchdog" 2>/dev/null
  return "$rc"
}

expect_rejected() {
  local name="$1" dir="$2" code="$3" rc=0 before after
  before=$(remote_ref "$dir")
  rm -f "$dir/repo/.hook-ran"
  push_with_gate "$dir" || rc=$?
  if [ "$rc" -eq 0 ]; then
    cat "$OUT" "$ERR" >&2
    not_ok "$name (unexpected success)"
    return
  fi
  if ! grep -qF "$code" "$OUT" "$ERR"; then
    cat "$OUT" "$ERR" >&2
    not_ok "$name (missing $code)"
    return
  fi
  after=$(remote_ref "$dir")
  if [ "$after" != "$before" ]; then not_ok "$name (remote ref changed)"; return; fi
  if [ -e "$dir/repo/.hook-ran" ]; then not_ok "$name (hook ran)"; return; fi
  ok "$name"
}

expect_allowed() {
  local name="$1" dir="$2" runs_gate="$3" gate_path="${4:-scripts/hooks/pre-push}" rc=0
  rm -f "$dir/repo/.hook-ran"
  push_with_gate "$dir" || rc=$?
  if [ "$rc" -ne 0 ]; then
    cat "$OUT" "$ERR" >&2
    not_ok "$name (unexpected exit $rc)"
    return
  fi
  if ! grep -qF "SAFE_PUSH_OK" "$OUT"; then
    cat "$OUT" "$ERR" >&2
    not_ok "$name (missing SAFE_PUSH_OK)"
    return
  fi
  if [ "$(git -C "$dir/repo" rev-parse HEAD)" != "$(remote_ref "$dir")" ]; then
    not_ok "$name (remote ref differs from verified oid)"
    return
  fi
  if [ "$runs_gate" = yes ]; then
    if ! grep -qF "HOOK_GATE_OK: $gate_path" "$OUT"; then
      cat "$OUT" "$ERR" >&2
      not_ok "$name (missing HOOK_GATE_OK)"
      return
    fi
    if [ ! -f "$dir/repo/.hook-ran" ]; then not_ok "$name (pre-push did not run)"; return; fi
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
git -C "$sparse/repo" sparse-checkout set --cone --no-sparse-index -- src >/dev/null 2>&1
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

expect_rejected "sparse tree lacking the tracked pre-push is rejected before push" "$sparse" SAFE_PUSH_HOOK_MISSING

# B. 把目录加回稀疏检出后，门禁实际运行并推送。
git -C "$sparse/repo" sparse-checkout add scripts/hooks >/dev/null 2>&1
if [ -x "$sparse/repo/scripts/hooks/pre-push" ]; then
  ok "fixture: adding the directory restores an executable hook"
else
  not_ok "fixture: adding the directory restores an executable hook"
fi
expect_allowed "restored hook directory lets the gate run and the push proceed" "$sparse" yes

# C. 文件在但不可执行：Git 同样静默忽略。
chmod -x "$sparse/repo/scripts/hooks/pre-push"
expect_rejected "tracked pre-push that is not executable is rejected" "$sparse" SAFE_PUSH_HOOK_MISSING

# D. 等价写法：多余斜杠、"."、".." 与规范路径是同一个目录，Git 照常执行其中的 hook。
rm -rf "$sparse/repo/scripts/hooks"
top=$(git -C "$sparse/repo" rev-parse --show-toplevel)
spellings=('scripts//hooks' 'scripts/./hooks' 'scripts/hooks/../hooks' './scripts/hooks/')
resolved_ok=yes
for spelling in "${spellings[@]}"; do
  resolved=$(git -C "$sparse/repo" -c core.hooksPath="$spelling" rev-parse --path-format=absolute --git-path hooks 2>/dev/null)
  if [ "$resolved" != "$top/scripts/hooks" ]; then
    resolved_ok=no
    printf 'hooksPath %s resolved to %s\n' "$spelling" "$resolved" >&2
  fi
done
if [ "$resolved_ok" = yes ]; then
  ok "fixture: Git resolves the equivalent hooksPath spellings to the same directory"
else
  not_ok "fixture: Git resolves the equivalent hooksPath spellings to the same directory"
fi
for spelling in "${spellings[@]}"; do
  git -C "$sparse/repo" config core.hooksPath "$spelling"
  expect_rejected "equivalent hooksPath '$spelling' is rejected like the canonical path" "$sparse" SAFE_PUSH_HOOK_MISSING
done

# E. 指向工作树内的绝对路径与相对写法是同一个目录。
git -C "$sparse/repo" config core.hooksPath "$sparse/repo/scripts/hooks"
expect_rejected "absolute hooksPath inside the worktree is rejected" "$sparse" SAFE_PUSH_HOOK_MISSING
git -C "$sparse/repo" checkout -q HEAD -- scripts/hooks
if [ -x "$sparse/repo/scripts/hooks/pre-push" ]; then
  ok "fixture: restoring the files gives an executable hook"
else
  not_ok "fixture: restoring the files gives an executable hook"
fi
expect_allowed "restored directory under an absolute hooksPath lets the gate run" "$sparse" yes

# F. 推送树在同一位置是目录：Git 无法执行，safe-push 须在推送前拒绝。
rm -f "$sparse/repo/scripts/hooks/pre-push"
mkdir -p "$sparse/repo/scripts/hooks/pre-push"
printf 'keep\n' > "$sparse/repo/scripts/hooks/pre-push/keep"
git -C "$sparse/repo" add -A
git -C "$sparse/repo" commit -qm "hook path is a directory"
if [ "$(git -C "$sparse/repo" cat-file -t "HEAD:scripts/hooks/pre-push")" = tree ]; then
  ok "fixture: the pushed tree has a directory at the hook path"
else
  not_ok "fixture: the pushed tree has a directory at the hook path"
fi
expect_rejected "a directory at the hook path in the pushed tree is rejected before push" "$sparse" SAFE_PUSH_HOOK_NOT_A_FILE
rm -rf "$sparse/repo/scripts/hooks/pre-push"
printf '#!/bin/sh\nexit 0\n' > "$sparse/repo/scripts/hooks/pre-push"
chmod +x "$sparse/repo/scripts/hooks/pre-push"
expect_rejected "a directory entry at the hook path is rejected even when the worktree has an executable file" "$sparse" SAFE_PUSH_HOOK_NOT_A_FILE

# F2. 推送树在同一位置是子模块条目，工作树有一个普通可执行文件：该文件不来自推送树。
gitlink="$WORK/gitlink"
mkdir -p "$gitlink"
fixture "$gitlink"
git -C "$gitlink/repo" rm -q --cached scripts/hooks/pre-push
git -C "$gitlink/repo" update-index --add --cacheinfo "160000,$(git -C "$gitlink/repo" rev-parse HEAD),scripts/hooks/pre-push"
git -C "$gitlink/repo" commit -qm "hook path is a gitlink"
# 隐私门禁先于本守卫运行，且拒读带子模块的提交。把该提交放进远端基线，
# 待推范围只含之后的普通提交，才能测到守卫对子模块条目的判断。
git -C "$gitlink/repo" push -q origin HEAD:refs/heads/main
printf 'later\n' > "$gitlink/repo/src/c.txt"
git -C "$gitlink/repo" add src/c.txt
git -C "$gitlink/repo" commit -qm "later change"
if [ "$(git -C "$gitlink/repo" ls-tree HEAD -- scripts/hooks/pre-push | cut -d' ' -f1,2)" = "160000 commit" ]; then
  ok "fixture: the pushed tree has a gitlink at the hook path"
else
  not_ok "fixture: the pushed tree has a gitlink at the hook path"
fi
git -C "$gitlink/repo" config core.hooksPath scripts/hooks
expect_rejected "a gitlink entry at the hook path is rejected even when the worktree has an executable file" "$gitlink" SAFE_PUSH_HOOK_NOT_A_FILE

# G. 以下形态不属于本守卫，不得误拒。
plain="$WORK/plain"
mkdir -p "$plain"
fixture "$plain"
git -C "$plain/repo" config core.hooksPath .githooks
expect_allowed "hooksPath with no pre-push in the pushed tree is not a false positive" "$plain" no

git -C "$plain/repo" config core.hooksPath .
expect_rejected "a hooksPath of exactly . stops before a push Git cannot complete" "$plain" SAFE_PUSH_HOOK_CHECK_FAILED

mkdir -p "$WORK/empty-hooks"
git -C "$plain/repo" config core.hooksPath "$WORK/empty-hooks"
expect_allowed "absolute hooksPath outside the worktree follows the repository's own convention" "$plain" no

git -C "$plain/repo" config --unset core.hooksPath
expect_allowed "unset hooksPath is outside this guard" "$plain" no

# H. hook 目录在工作树上被符号链接重定向到工作树内的另一个目录：Git 执行的是别处的脚本。
redirect="$WORK/redirect"
mkdir -p "$redirect"
fixture "$redirect"
rm -rf "$redirect/repo/scripts/hooks"
mkdir -p "$redirect/repo/other/hooks"
cat > "$redirect/repo/other/hooks/pre-push" <<'HOOK'
#!/bin/sh
printf 'elsewhere\n' > "$(git rev-parse --show-toplevel)/.hook-ran"
exit 0
HOOK
chmod +x "$redirect/repo/other/hooks/pre-push"
ln -s ../other/hooks "$redirect/repo/scripts/hooks"
git -C "$redirect/repo" config core.hooksPath scripts/hooks
expect_rejected "a hook directory redirected by an in-tree symlink is rejected" "$redirect" SAFE_PUSH_HOOK_REPLACED

# I. 被排除的 hook 位置上放一个指向外部脚本的符号链接：Git 执行链接目标。
linked="$WORK/linked"
mkdir -p "$linked"
fixture "$linked"
git -C "$linked/repo" sparse-checkout set --cone --no-sparse-index -- src >/dev/null 2>&1
mkdir -p "$linked/outside" "$linked/repo/scripts/hooks"
cat > "$linked/outside/zero" <<'HOOK'
#!/bin/sh
printf 'outside\n' > "$(git rev-parse --show-toplevel)/.hook-ran"
exit 0
HOOK
chmod +x "$linked/outside/zero"
ln -s "$linked/outside/zero" "$linked/repo/scripts/hooks/pre-push"
git -C "$linked/repo" config core.hooksPath scripts/hooks
expect_rejected "a hook file replaced by a symlink to another script is rejected" "$linked" SAFE_PUSH_HOOK_REPLACED

# J. 推送树把 pre-push 记为符号链接：Git 执行的是链接目标，本守卫只放行普通文件。
tracked="$WORK/tracked"
mkdir -p "$tracked"
fixture "$tracked"
mkdir -p "$tracked/repo/tools"
cat > "$tracked/repo/tools/gate" <<'HOOK'
#!/bin/sh
printf 'ran\n' > "$(git rev-parse --show-toplevel)/.hook-ran"
exit 0
HOOK
chmod +x "$tracked/repo/tools/gate"
rm "$tracked/repo/scripts/hooks/pre-push"
ln -s ../../tools/gate "$tracked/repo/scripts/hooks/pre-push"
git -C "$tracked/repo" add -A
git -C "$tracked/repo" commit -qm "hook is a tracked symlink"
if [ "$(git -C "$tracked/repo" cat-file -p "HEAD:scripts/hooks/pre-push")" = "../../tools/gate" ]; then
  ok "fixture: the pushed tree records the hook as a symlink"
else
  not_ok "fixture: the pushed tree records the hook as a symlink"
fi
git -C "$tracked/repo" config core.hooksPath scripts/hooks
expect_rejected "a tracked symlink hook is rejected even when the on-disk link matches" "$tracked" SAFE_PUSH_HOOK_NOT_A_FILE

# K. 推送树记的是符号链接，工作树上的链接指向另一个脚本：同样拒绝。
printf '#!/bin/sh\nexit 0\n' > "$tracked/repo/tools/other"
chmod +x "$tracked/repo/tools/other"
rm "$tracked/repo/scripts/hooks/pre-push"
ln -s ../../tools/other "$tracked/repo/scripts/hooks/pre-push"
expect_rejected "a tracked symlink hook that points elsewhere on disk is rejected" "$tracked" SAFE_PUSH_HOOK_NOT_A_FILE

# L. 推送树把 hook 目录记为符号链接：Git 执行的是重定向后的目录。
dirlink="$WORK/dirlink"
mkdir -p "$dirlink"
fixture "$dirlink"
mv "$dirlink/repo/scripts/hooks" "$dirlink/repo/real-hooks"
ln -s ../real-hooks "$dirlink/repo/scripts/hooks"
git -C "$dirlink/repo" add -A
git -C "$dirlink/repo" commit -qm "hook directory is a tracked symlink"
if [ "$(git -C "$dirlink/repo" ls-tree HEAD -- scripts/hooks | cut -d' ' -f1)" = 120000 ]; then
  ok "fixture: the pushed tree records the hook directory as a symlink"
else
  not_ok "fixture: the pushed tree records the hook directory as a symlink"
fi
git -C "$dirlink/repo" config core.hooksPath scripts/hooks
expect_rejected "a tracked symlink hook directory is rejected" "$dirlink" SAFE_PUSH_HOOK_REPLACED
rm "$dirlink/repo/scripts/hooks"
mkdir -p "$dirlink/repo/scripts/hooks"
printf '#!/bin/sh\nexit 0\n' > "$dirlink/repo/scripts/hooks/pre-push"
chmod +x "$dirlink/repo/scripts/hooks/pre-push"
expect_rejected "a symlink hook directory in the pushed tree is rejected when the worktree keeps a regular directory" "$dirlink" SAFE_PUSH_HOOK_NOT_A_FILE

# M. 工作树上的 pre-push 被改过内容：Git 执行的不是待推提交里的门禁。
modified="$WORK/modified"
mkdir -p "$modified"
fixture "$modified"
git -C "$modified/repo" config core.hooksPath scripts/hooks
cat > "$modified/repo/scripts/hooks/pre-push" <<'HOOK'
#!/bin/sh
printf 'tampered\n' > "$(git rev-parse --show-toplevel)/.hook-ran"
exit 0
HOOK
chmod +x "$modified/repo/scripts/hooks/pre-push"
expect_rejected "a pre-push whose content differs from the pushed tree is rejected" "$modified" SAFE_PUSH_HOOK_REPLACED
git -C "$modified/repo" checkout -q HEAD -- scripts/hooks/pre-push
expect_allowed "restoring the tracked bytes lets the gate run" "$modified" yes

# N. 绝对路径写法的 hooksPath 遇到被符号链接重定向的目录。夹具目录经系统临时目录
# 的别名访问时，工作树根的物理路径与字面路径不同，结论必须相同。
absredir="$WORK/absredir"
mkdir -p "$absredir"
fixture "$absredir"
rm -rf "$absredir/repo/scripts/hooks"
mkdir -p "$absredir/repo/other/hooks"
cat > "$absredir/repo/other/hooks/pre-push" <<'HOOK'
#!/bin/sh
printf 'elsewhere\n' > "$(git rev-parse --show-toplevel)/.hook-ran"
exit 0
HOOK
chmod +x "$absredir/repo/other/hooks/pre-push"
ln -s ../other/hooks "$absredir/repo/scripts/hooks"
git -C "$absredir/repo" config core.hooksPath "$absredir/repo/scripts/hooks"
expect_rejected "an absolute hooksPath redirected by an in-tree symlink is rejected" "$absredir" SAFE_PUSH_HOOK_REPLACED

# O. hooksPath 里的目录名带通配字符：按字面折算，不展开。
glob="$WORK/glob"
mkdir -p "$glob"
fixture "$glob"
mkdir -p "$glob/repo/data/*"
mv "$glob/repo/scripts/hooks" "$glob/repo/data/*/hooks"
rmdir "$glob/repo/scripts"
git -C "$glob/repo" add -A
git -C "$glob/repo" commit -qm "hook under a directory named with an asterisk"
if [ -x "$glob/repo/data/*/hooks/pre-push" ]; then
  ok "fixture: the hook lives under a literal asterisk directory"
else
  not_ok "fixture: the hook lives under a literal asterisk directory"
fi
git -C "$glob/repo" config core.hooksPath 'data/*/hooks'
expect_allowed "a literal asterisk in hooksPath is not expanded and lets the gate run" "$glob" yes 'data/*/hooks/pre-push'
mkdir -p "$glob/other/hooks"
cat > "$glob/other/hooks/pre-push" <<'HOOK'
#!/bin/sh
printf 'elsewhere\n' > "$(git rev-parse --show-toplevel)/.hook-ran"
exit 0
HOOK
chmod +x "$glob/other/hooks/pre-push"
rm -rf "$glob/repo/data/*/hooks"
ln -s "$glob/other/hooks" "$glob/repo/data/*/hooks"
expect_rejected "a literal asterisk directory replaced by a symlink to outside the worktree is rejected" "$glob" SAFE_PUSH_HOOK_REPLACED
mkdir -p "$glob/repo/other/hooks"
cp "$glob/other/hooks/pre-push" "$glob/repo/other/hooks/pre-push"
rm "$glob/repo/data/*/hooks"
ln -s ../../other/hooks "$glob/repo/data/*/hooks"
expect_rejected "a literal asterisk directory redirected inside the worktree is rejected" "$glob" SAFE_PUSH_HOOK_REPLACED

# P. hooksPath 里的 ".."：foo/../scripts/hooks 就是 scripts/hooks，foo/.. 就是工作树根。
dots="$WORK/dots"
mkdir -p "$dots"
fixture "$dots"
mkdir -p "$dots/repo/foo"
cat > "$dots/repo/pre-push" <<'HOOK'
#!/bin/sh
printf 'root\n' > "$(git rev-parse --show-toplevel)/.hook-ran"
exit 0
HOOK
cat > "$dots/repo/foo/pre-push" <<'HOOK'
#!/bin/sh
printf 'decoy\n' > "$(git rev-parse --show-toplevel)/.hook-ran"
exit 0
HOOK
chmod +x "$dots/repo/pre-push" "$dots/repo/foo/pre-push"
git -C "$dots/repo" add -A
git -C "$dots/repo" commit -qm "root hook and a decoy one level down"
git -C "$dots/repo" config core.hooksPath 'foo/../scripts/hooks'
expect_allowed "a hooksPath that climbs back with .. resolves to the real hook directory" "$dots" yes
git -C "$dots/repo" config core.hooksPath 'foo/..'
expect_allowed "a hooksPath of foo/.. is the worktree root, not foo" "$dots" yes pre-push
if [ "$(cat "$dots/repo/.hook-ran")" = root ]; then
  ok "the root hook ran for foo/.., not the decoy under foo"
else
  not_ok "the root hook ran for foo/.., not the decoy under foo"
fi
git -C "$dots/repo" config core.hooksPath './.'
expect_allowed "a hooksPath of ./. runs the root hook" "$dots" yes pre-push
rm -rf "$dots/repo/foo"
git -C "$dots/repo" config core.hooksPath 'foo/..'
expect_rejected "a relative hooksPath whose intermediate directory is missing is rejected" "$dots" SAFE_PUSH_HOOK_MISSING
git -C "$dots/repo" config core.hooksPath "$dots/repo/nope/.."
expect_rejected "an absolute hooksPath whose intermediate directory is missing is rejected" "$dots" SAFE_PUSH_HOOK_MISSING

# T. hooksPath 写成 ~/hooks：Git 读取配置时展开 ~，字面路径按展开后的结果算。
tilde="$WORK/tilde"
mkdir -p "$tilde"
fixture "$tilde"
mkdir -p "$tilde/repo/hooks"
mv "$tilde/repo/scripts/hooks/pre-push" "$tilde/repo/hooks/pre-push"
rmdir "$tilde/repo/scripts/hooks" "$tilde/repo/scripts"
git -C "$tilde/repo" add -A
git -C "$tilde/repo" commit -qm "hook under a home-relative directory"
git -C "$tilde/repo" config core.hooksPath '~/hooks'
saved_home=$HOME
export HOME="$tilde/repo"
expect_allowed "a hooksPath under ~ is expanded the way Git reads it" "$tilde" yes hooks/pre-push
export HOME="$saved_home"

# Q. 带 clean/smudge 过滤的 hook：推送树的 blob 按本机属性检出后的字节，必须与工作树的原始字节相同。
filtered="$WORK/filtered"
mkdir -p "$filtered"
fixture "$filtered"
git -C "$filtered/repo" config filter.gate.clean 'sed s/WORK/REPO/'
git -C "$filtered/repo" config filter.gate.smudge 'sed s/REPO/WORK/'
printf 'hooks/pre-push filter=gate\n' > "$filtered/repo/scripts/.gitattributes"
cat > "$filtered/repo/scripts/hooks/pre-push" <<'HOOK'
#!/bin/sh
# WORK
printf 'filtered\n' > "$(git rev-parse --show-toplevel)/.hook-ran"
exit 0
HOOK
chmod +x "$filtered/repo/scripts/hooks/pre-push"
git -C "$filtered/repo" add -A
git -C "$filtered/repo" commit -qm "hook behind a round-trip filter"
if git -C "$filtered/repo" cat-file -p HEAD:scripts/hooks/pre-push | grep -q '^# REPO$'; then
  ok "fixture: the pushed blob holds the cleaned content"
else
  not_ok "fixture: the pushed blob holds the cleaned content"
fi
git -C "$filtered/repo" config core.hooksPath scripts/hooks
expect_allowed "a round-trip filtered hook matching the checkout of the pushed blob lets the gate run" "$filtered" yes
rm "$filtered/repo/scripts/.gitattributes"
expect_allowed "the checkout conversion reads the attributes in the pushed tree" "$filtered" yes

# R. 固定输出的 clean 过滤器：任意磁盘脚本都能暂存成推送树里的 blob，Git 执行的却是磁盘字节。
lossy="$WORK/lossy"
mkdir -p "$lossy"
fixture "$lossy"
git -C "$lossy/repo" config filter.collapse.clean 'printf "#!/bin/sh\nexit 0\n"'
printf 'hooks/pre-push filter=collapse\n' > "$lossy/repo/scripts/.gitattributes"
git -C "$lossy/repo" add -A
# 文件本身没改过，强制按新属性重算，避免依赖 Git 对索引时间戳的竞态判断。
git -C "$lossy/repo" add --renormalize scripts/hooks/pre-push
git -C "$lossy/repo" commit -qm "hook behind a fixed-output clean filter"
cat > "$lossy/repo/scripts/hooks/pre-push" <<'HOOK'
#!/bin/sh
printf 'disk\n' > "$(git rev-parse --show-toplevel)/.hook-ran"
exit 0
HOOK
chmod +x "$lossy/repo/scripts/hooks/pre-push"
if [ "$(git -C "$lossy/repo" hash-object --path=scripts/hooks/pre-push "$lossy/repo/scripts/hooks/pre-push")" = "$(git -C "$lossy/repo" rev-parse HEAD:scripts/hooks/pre-push)" ]; then
  ok "fixture: the disk script would stage to the pushed blob"
else
  not_ok "fixture: the disk script would stage to the pushed blob"
fi
git -C "$lossy/repo" config core.hooksPath scripts/hooks
expect_rejected "a fixed-output clean filter cannot pass an arbitrary disk script off as the pushed hook" "$lossy" SAFE_PUSH_HOOK_REPLACED

# S. 本地 info/attributes 覆盖推送树里的属性，挂上能把磁盘内容暂存成推送 blob 的过滤器：结论相同。
override="$WORK/override"
mkdir -p "$override"
fixture "$override"
printf 'hooks/pre-push -filter\n' > "$override/repo/scripts/.gitattributes"
git -C "$override/repo" add -A
git -C "$override/repo" commit -qm "hook opts out of filters in the pushed tree"
git -C "$override/repo" config filter.collapse.clean 'sed "/^# X$/d"'
mkdir -p "$override/repo/.git/info"
printf 'scripts/hooks/pre-push filter=collapse\n' > "$override/repo/.git/info/attributes"
git -C "$override/repo" cat-file -p HEAD:scripts/hooks/pre-push > "$override/repo/scripts/hooks/pre-push"
printf '# X\n' >> "$override/repo/scripts/hooks/pre-push"
chmod +x "$override/repo/scripts/hooks/pre-push"
if [ "$(git -C "$override/repo" hash-object --path=scripts/hooks/pre-push "$override/repo/scripts/hooks/pre-push")" = "$(git -C "$override/repo" rev-parse HEAD:scripts/hooks/pre-push)" ]; then
  ok "fixture: the local attribute lets the disk script stage to the pushed blob"
else
  not_ok "fixture: the local attribute lets the disk script stage to the pushed blob"
fi
git -C "$override/repo" config core.hooksPath scripts/hooks
expect_rejected "a local attribute that only cleans the disk script to the pushed blob is still rejected" "$override" SAFE_PUSH_HOOK_REPLACED

printf 'SUMMARY: pass=%s fail=%s\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
