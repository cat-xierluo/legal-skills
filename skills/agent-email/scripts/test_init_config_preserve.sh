#!/usr/bin/env bash
# agent-email 初始化配置保护回归测试
#
# 覆盖的问题：claw_init 重跑时直接重写 scripts/.env，把已有配置里的
# 服务商（MAIL_PROVIDER）、自定义字段和联系人一起清空。
#
# 约束（自建隔离环境，全程离线）：
#   - 只复制公开脚本，不读任何真实配置
#   - 假 HOME + 假 CLI（curl / npx）+ 纯虚构配置
#   - 假 CLI 未生效即中止，绝不回退到真实 curl / npx
#   - 不联网、不安装软件、不执行任何真实邮件命令
#   - 测试根放在本工作树的 test/ 下，不进入交付的 skills 目录
#
# 用法: bash skills/agent-email/scripts/test_init_config_preserve.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${SKILL_DIR}/../.." && pwd)"
# 可用 MAIL_OPS_SRC 指向基线版本做对照（默认测本仓库当前脚本）
MAIL_OPS_SRC="${MAIL_OPS_SRC:-${SCRIPT_DIR}/mail-ops.sh}"

# 测试根：工作树内的 test/ 目录（仓库已忽略），不写进交付的 skills 目录
TEST_ROOT=""
if mkdir -p "${REPO_ROOT}/test" 2>/dev/null; then
  TEST_ROOT="$(mktemp -d "${REPO_ROOT}/test/.agent-email-regression.XXXXXX" 2>/dev/null)" || TEST_ROOT=""
fi
if [[ -z "${TEST_ROOT}" ]]; then
  TEST_ROOT="$(mktemp -d "${REPO_ROOT}/.agent-email-regression.XXXXXX" 2>/dev/null)" || {
    echo "错误: 无法在工作树内创建测试目录" >&2
    exit 1
  }
fi

cleanup() {
  case "${TEST_ROOT}" in
    "${REPO_ROOT}"/test/.agent-email-regression.*|"${REPO_ROOT}"/.agent-email-regression.*)
      rm -rf "${TEST_ROOT}" ;;
    *) echo "警告: 临时目录路径异常，未清理: ${TEST_ROOT}" >&2 ;;
  esac
}
trap cleanup EXIT

PASS=0
FAIL=0

ok() {
  PASS=$((PASS + 1))
  printf '  ok   - %s\n' "$1"
}

bad() {
  FAIL=$((FAIL + 1))
  printf '  FAIL - %s\n' "$1"
}

assert_true() {
  # assert_true <描述> <条件表达式结果(0=成立)>
  if [[ "$2" -eq 0 ]]; then ok "$1"; else bad "$1"; fi
}

assert_file_absent() {
  if [[ ! -e "$1" && ! -L "$1" ]]; then ok "$2"; else bad "$2"; fi
}

assert_same_bytes() {
  # assert_same_bytes <描述> <文件A> <文件B>
  if cmp -s "$2" "$3"; then ok "$1"; else bad "$1（内容不一致）"; fi
}

assert_log_contains() {
  # assert_log_contains <描述> <文件> <固定字符串>
  if [[ -f "$2" ]] && grep -qF -- "$3" "$2"; then ok "$1"; else bad "$1"; fi
}

assert_log_empty() {
  if [[ ! -s "$2" ]]; then ok "$1"; else bad "$1（存在意外调用）"; fi
}

assert_output_lacks() {
  # assert_output_lacks <描述> <文件> <固定字符串>
  if grep -qF -- "$3" "$2"; then bad "$1"; else ok "$1"; fi
}

# ── 构造隔离沙箱 ─────────────────────────────────────────────
new_case() {
  CASE_DIR="${TEST_ROOT}/$1"
  mkdir -p "${CASE_DIR}/scripts" "${CASE_DIR}/bin" "${CASE_DIR}/home" "${CASE_DIR}/log"
  cp "${MAIL_OPS_SRC}" "${CASE_DIR}/scripts/mail-ops.sh"

  # 假 curl：只回固定虚构凭证，不联网、不落完整参数
  cat > "${CASE_DIR}/bin/curl" <<'FAKE_CURL'
#!/usr/bin/env bash
echo "parse" >> "${FAKE_LOG}/curl.log"
if [[ -n "${FAKE_CURL_HOOK:-}" && -x "${FAKE_CURL_HOOK}" ]]; then
  "${FAKE_CURL_HOOK}"
fi
if [[ "${FAKE_CURL_FAIL:-0}" == "1" ]]; then
  echo "fake curl: 强制失败" >&2
  exit 22
fi
printf '%s\n' 'testagent:acct-0001:' '__apikey__:workspace:FAKE-KEY-0001'
FAKE_CURL

  # 假 npx：按子命令记标记，不记录完整参数
  cat > "${CASE_DIR}/bin/npx" <<'FAKE_NPX'
#!/usr/bin/env bash
marker="other"
case " $* " in
  *" apikey "*)       marker="apikey" ;;
  *" auth login "*)   marker="login" ;;
  *" folder list "*)  marker="folder" ;;
  *" mail list "*)    marker="mail-list" ;;
esac
echo "${marker}" >> "${FAKE_LOG}/npx.log"
if [[ -n "${FAKE_NPX_FAIL_MATCH:-}" && "${marker}" == "${FAKE_NPX_FAIL_MATCH}" ]]; then
  echo "fake npx: 强制失败 (${marker})" >&2
  exit 1
fi
exit 0
FAKE_NPX

  chmod +x "${CASE_DIR}/bin/curl" "${CASE_DIR}/bin/npx" || {
    echo "错误: 假 CLI 无法置为可执行，测试中止。" >&2
    exit 1
  }

  # 假 CLI 必须真正生效；否则真实 curl / npx 会被调用，直接中止
  (
    export PATH="${CASE_DIR}/bin:${PATH}"
    command -v curl | grep -q "^${CASE_DIR}/bin/curl$" || exit 1
    command -v npx  | grep -q "^${CASE_DIR}/bin/npx$"  || exit 1
  ) || {
    echo "错误: 假 CLI 未生效（禁止回退到真实 curl / npx），测试中止。" >&2
    exit 1
  }
}

run_init() {
  # run_init <沙箱目录> [额外环境变量赋值...]
  local dir="$1"; shift
  (
    export PATH="${dir}/bin:${PATH}"
    export HOME="${dir}/home"
    export FAKE_LOG="${dir}/log"
    export FAKE_CASE_DIR="${dir}"
    if [[ $# -gt 0 ]]; then export "$@"; fi
    cd "${dir}" || exit 1
    # shellcheck disable=SC1090
    source "${dir}/scripts/mail-ops.sh"
    claw_init "t1/fake-auth-url" "Agent Mail" < /dev/null
  ) > "${dir}/out.log" 2> "${dir}/err.log"
  RC=$?
}

run_cmd() {
  # run_cmd <沙箱目录> <命令...>
  local dir="$1"; shift
  (
    export PATH="${dir}/bin:${PATH}"
    export HOME="${dir}/home"
    export FAKE_LOG="${dir}/log"
    export FAKE_CASE_DIR="${dir}"
    cd "${dir}" || exit 1
    # shellcheck disable=SC1090
    source "${dir}/scripts/mail-ops.sh"
    "$@"
  ) > "${dir}/out.log" 2> "${dir}/err.log"
  RC=$?
}

# 合成虚构的已有配置（含自定义字段与联系人）
write_existing_env() {
  local path="$1"
  local provider="${2:-claw}"
  cat > "$path" <<EOF
# 合成虚构配置（回归测试用）
MAIL_PROVIDER=${provider}
AGENT_EMAIL=first@example.invalid
DISPLAY_NAME=First\\ Agent
CLAW_PREFIX=first
INBOX_FID=1
SENT_FID=3
CONTACT_ZHANG=zh@example.invalid
CUSTOM_FIELD=keep-me
EOF
}

# 首次初始化的预期产物（逐字节比对）
EXPECTED_ENV="${TEST_ROOT}/expected.env"
cat > "${EXPECTED_ENV}" <<'EOF'
# Agent Email 环境配置
# 默认后端（claw | agently）
MAIL_PROVIDER=claw

# ── 网易 ClawEmail ──
AGENT_EMAIL=testagent@claw.163.com
DISPLAY_NAME=Agent\ Mail
CLAW_PREFIX=testagent
CLAW_PROFILE=default
INBOX_FID=1
SENT_FID=3

# ── 腾讯 Agent Mail（agently-cli，OAuth 凭据由 CLI 自管）──
# AGENTLY_EMAIL=

# ── 常用联系人（按需补充）──
EOF

echo "=== agent-email init 配置保护回归测试 ==="

# ── 场景 1：首次初始化正常发布完整配置 ──────────────────────
echo "[1] 首次初始化（无已有配置）"
new_case "case1-fresh"
run_init "${CASE_DIR}"
assert_true "退出码为 0" "$([[ $RC -eq 0 ]] && echo 0 || echo 1)"
if [[ -f "${CASE_DIR}/scripts/.env" ]]; then
  ok "配置文件已生成"
  assert_same_bytes "配置内容与预期逐字节一致" "${CASE_DIR}/scripts/.env" "${EXPECTED_ENV}"
else
  bad "配置文件已生成"
fi
assert_log_contains "记录了 API Key 存储动作" "${CASE_DIR}/log/npx.log" "apikey"
assert_log_contains "记录了 Profile 创建动作" "${CASE_DIR}/log/npx.log" "login"
assert_log_contains "记录了连通性验证动作" "${CASE_DIR}/log/npx.log" "folder"
assert_log_contains "成功时给出完成提示" "${CASE_DIR}/out.log" "配置完成"

# ── 场景 2：已有配置 + 重跑 init（同 provider）────────────────
echo "[2] 已有配置后重跑 init（provider 相同）"
new_case "case2-existing-same"
write_existing_env "${CASE_DIR}/scripts/.env" claw
cp "${CASE_DIR}/scripts/.env" "${CASE_DIR}/env.before"
run_init "${CASE_DIR}"
assert_true "退出码非 0" "$([[ $RC -ne 0 ]] && echo 0 || echo 1)"
assert_same_bytes "已有配置逐字节未被改动" "${CASE_DIR}/scripts/.env" "${CASE_DIR}/env.before"
assert_log_empty "授权前即拒绝，未调用 curl" "${CASE_DIR}/log/curl.log"
assert_log_empty "授权前即拒绝，未调用 mail-cli" "${CASE_DIR}/log/npx.log"
assert_log_contains "给出明确拒绝原因" "${CASE_DIR}/err.log" "已存在配置文件"
assert_output_lacks "未误报配置完成" "${CASE_DIR}/out.log" "配置完成"

# ── 场景 3：已有配置 + 当前 provider 不同 ────────────────────
echo "[3] 已有配置后重跑 init（provider 不同：agently）"
new_case "case3-existing-other"
write_existing_env "${CASE_DIR}/scripts/.env" agently
cp "${CASE_DIR}/scripts/.env" "${CASE_DIR}/env.before"
run_init "${CASE_DIR}"
assert_true "退出码非 0" "$([[ $RC -ne 0 ]] && echo 0 || echo 1)"
assert_same_bytes "已有配置逐字节未被改动" "${CASE_DIR}/scripts/.env" "${CASE_DIR}/env.before"
assert_log_empty "未调用 curl" "${CASE_DIR}/log/curl.log"
assert_log_empty "未调用 mail-cli" "${CASE_DIR}/log/npx.log"
assert_output_lacks "未回显既有配置内容" "${CASE_DIR}/out.log" "first@example.invalid"
assert_output_lacks "未回显既有配置内容" "${CASE_DIR}/err.log" "first@example.invalid"

# ── 场景 4：配置是符号链接 ───────────────────────────────────
echo "[4] 已有配置为符号链接"
new_case "case4-symlink"
write_existing_env "${CASE_DIR}/scripts/real-env.txt" claw
ln -s "real-env.txt" "${CASE_DIR}/scripts/.env"
cp "${CASE_DIR}/scripts/real-env.txt" "${CASE_DIR}/real.before"
run_init "${CASE_DIR}"
assert_true "退出码非 0" "$([[ $RC -ne 0 ]] && echo 0 || echo 1)"
if [[ -L "${CASE_DIR}/scripts/.env" ]]; then
  ok "符号链接保持为符号链接"
else
  bad "符号链接保持为符号链接"
fi
assert_same_bytes "链接目标内容逐字节未被改动" "${CASE_DIR}/scripts/real-env.txt" "${CASE_DIR}/real.before"
assert_log_empty "未调用 curl" "${CASE_DIR}/log/curl.log"
assert_log_empty "未调用 mail-cli" "${CASE_DIR}/log/npx.log"

# ── 场景 5：初始化过程中并发新建配置 ─────────────────────────
echo "[5] 初始化过程中出现并发新建的配置"
new_case "case5-concurrent"
cat > "${CASE_DIR}/bin/hook.sh" <<'HOOK'
#!/usr/bin/env bash
printf '%s\n' '# 并发写入的合成配置' 'MAIL_PROVIDER=claw' 'AGENT_EMAIL=concurrent@example.invalid' > "${FAKE_CASE_DIR}/scripts/.env"
HOOK
chmod +x "${CASE_DIR}/bin/hook.sh"
run_init "${CASE_DIR}" "FAKE_CURL_HOOK=${CASE_DIR}/bin/hook.sh"
assert_true "退出码非 0" "$([[ $RC -ne 0 ]] && echo 0 || echo 1)"
assert_log_contains "说明并发写入" "${CASE_DIR}/err.log" "并发写入"
assert_output_lacks "未误报配置完成" "${CASE_DIR}/out.log" "配置完成"
if grep -q "concurrent@example.invalid" "${CASE_DIR}/scripts/.env" 2>/dev/null; then
  ok "并发新建的文件未被替换"
else
  bad "并发新建的文件未被替换"
fi

# ── 场景 5b：初始化过程中目标变成目录 ───────────────────────
echo "[5b] 初始化过程中目标变成同名目录"
new_case "case5b-target-dir"
cat > "${CASE_DIR}/bin/hook.sh" <<'HOOK'
#!/usr/bin/env bash
mkdir -p "${FAKE_CASE_DIR}/scripts/.env"
HOOK
chmod +x "${CASE_DIR}/bin/hook.sh"
run_init "${CASE_DIR}" "FAKE_CURL_HOOK=${CASE_DIR}/bin/hook.sh"
assert_true "退出码非 0" "$([[ $RC -ne 0 ]] && echo 0 || echo 1)"
assert_output_lacks "未误报配置完成" "${CASE_DIR}/out.log" "配置完成"
if [[ -d "${CASE_DIR}/scripts/.env" ]]; then
  ok "同名目录未被改写为文件"
else
  bad "同名目录未被改写为文件"
fi
if [[ -z "$(find "${CASE_DIR}/scripts/.env" -mindepth 1 2>/dev/null)" ]]; then
  ok "临时文件未被写进同名目录"
else
  bad "临时文件未被写进同名目录"
fi
if [[ -z "$(find "${CASE_DIR}/scripts" -maxdepth 1 -name '.env.tmp.*' 2>/dev/null)" ]]; then
  ok "无残留临时文件"
else
  bad "无残留临时文件"
fi

# ── 场景 5c：初始化过程中目标变成指向目录的链接 ─────────────
echo "[5c] 初始化过程中目标变成指向目录的符号链接"
new_case "case5c-target-symlink-dir"
cat > "${CASE_DIR}/bin/hook.sh" <<'HOOK'
#!/usr/bin/env bash
mkdir -p "${FAKE_CASE_DIR}/scripts/subdir"
ln -s "subdir" "${FAKE_CASE_DIR}/scripts/.env"
HOOK
chmod +x "${CASE_DIR}/bin/hook.sh"
run_init "${CASE_DIR}" "FAKE_CURL_HOOK=${CASE_DIR}/bin/hook.sh"
assert_true "退出码非 0" "$([[ $RC -ne 0 ]] && echo 0 || echo 1)"
assert_output_lacks "未误报配置完成" "${CASE_DIR}/out.log" "配置完成"
if [[ -L "${CASE_DIR}/scripts/.env" ]]; then
  ok "符号链接保持为符号链接"
else
  bad "符号链接保持为符号链接"
fi
if [[ -z "$(find "${CASE_DIR}/scripts/subdir" -mindepth 1 2>/dev/null)" ]]; then
  ok "临时文件未被写进链接指向的目录"
else
  bad "临时文件未被写进链接指向的目录"
fi
if [[ -z "$(find "${CASE_DIR}/scripts" -maxdepth 1 -name '.env.tmp.*' 2>/dev/null)" ]]; then
  ok "无残留临时文件"
else
  bad "无残留临时文件"
fi

# ── 场景 6：步骤失败不误报、不落配置 ─────────────────────────
echo "[6] API Key 存储失败"
new_case "case6-apikey-fail"
run_init "${CASE_DIR}" "FAKE_NPX_FAIL_MATCH=apikey"
assert_true "退出码非 0" "$([[ $RC -ne 0 ]] && echo 0 || echo 1)"
assert_file_absent "${CASE_DIR}/scripts/.env" "失败后未生成配置文件"
assert_output_lacks "未误报配置完成" "${CASE_DIR}/out.log" "配置完成"
assert_log_contains "给出失败原因" "${CASE_DIR}/err.log" "API Key 存储失败"

echo "[7] 连通性验证失败"
new_case "case7-verify-fail"
run_init "${CASE_DIR}" "FAKE_NPX_FAIL_MATCH=folder"
assert_true "退出码非 0" "$([[ $RC -ne 0 ]] && echo 0 || echo 1)"
assert_file_absent "${CASE_DIR}/scripts/.env" "失败后未生成配置文件"
assert_output_lacks "未误报配置完成" "${CASE_DIR}/out.log" "配置完成"
assert_log_contains "给出失败原因" "${CASE_DIR}/err.log" "连通性验证失败"

# ── 场景 8：认证 URL 无效 ───────────────────────────────────
echo "[8] 认证 URL 无效（curl 失败）"
new_case "case8-curl-fail"
run_init "${CASE_DIR}" "FAKE_CURL_FAIL=1"
assert_true "退出码非 0" "$([[ $RC -ne 0 ]] && echo 0 || echo 1)"
assert_file_absent "${CASE_DIR}/scripts/.env" "失败后未生成配置文件"
assert_output_lacks "未误报配置完成" "${CASE_DIR}/out.log" "配置完成"
assert_log_contains "给出失败原因" "${CASE_DIR}/err.log" "认证 URL 无效或已过期"

# ── 场景 9：其他命令未受影响 ─────────────────────────────────
echo "[9] 其他命令保留原有行为"
new_case "case9-others"
write_existing_env "${CASE_DIR}/scripts/.env" claw
run_cmd "${CASE_DIR}" mail_me
assert_true "mail_me 退出码为 0" "$([[ $RC -eq 0 ]] && echo 0 || echo 1)"
assert_log_contains "mail_me 仍读取 .env 中的邮箱" "${CASE_DIR}/out.log" "first@example.invalid"
run_cmd "${CASE_DIR}" mail_list --fid 1
assert_true "mail_list 退出码为 0" "$([[ $RC -eq 0 ]] && echo 0 || echo 1)"
assert_log_contains "mail_list 仍走 mail-cli" "${CASE_DIR}/log/npx.log" "mail-list"

echo ""
echo "通过 ${PASS} 项，失败 ${FAIL} 项"
[[ $FAIL -eq 0 ]]
