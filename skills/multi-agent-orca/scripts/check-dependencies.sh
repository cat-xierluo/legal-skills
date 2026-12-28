#!/usr/bin/env bash
# check-dependencies.sh — report local dependencies for multi-agent orchestration.

set -euo pipefail

CHECK_BACKENDS=()
CHECK_GH=0
CHECK_TERMINAL_SPLIT=0
STRICT=0
PRINT_BUNDLE_PATH_BACKEND=""

usage() {
  cat >&2 <<'USAGE'
Usage:
  check-dependencies.sh [options]

Options:
  --backend NAME             Check backend CLI: claude-code | claude-oauth | codex | opencode |
                             codebuddy | qoder-cn | qwenwork-cn | minimax-code | zcode-cli | zcode | custom
                             Repeat for multiple backends.
                             opencode/custom are historical diagnostics only and cannot
                             be dispatched by spawn-worker.sh.
  --check-gh                 Check GitHub CLI for PR/mergeability workflows.
  --check-terminal-split     Check terminal split helper dependencies for current terminal.
  --strict                   Exit non-zero on WARN as well as MISSING.
  --print-bundle-path NAME    Print the .app bundle binary path for the given backend
                             and exit. Use to get the absolute path when 'which codebuddy'
                             returns not found. Supports: codebuddy | qoder-cn | zcode
                             (zcode prints the node script path; run it via PATH symlink
                             or the zcode-worker-driver.py wrapper).
                             Example: --print-bundle-path codebuddy

Default checks core script dependencies only. The script does not install tools,
start workers, write files, or change configuration.
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --backend)
      CHECK_BACKENDS+=("$2")
      shift 2
      ;;
    --check-gh)
      CHECK_GH=1
      shift
      ;;
    --check-terminal-split)
      CHECK_TERMINAL_SPLIT=1
      shift
      ;;
    --strict)
      STRICT=1
      shift
      ;;
    --print-bundle-path)
      PRINT_BUNDLE_PATH_BACKEND="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage
      exit 64
      ;;
  esac
done

# --print-bundle-path: quick path lookup for headless CLI workers
if [ -n "$PRINT_BUNDLE_PATH_BACKEND" ]; then
  case "$PRINT_BUNDLE_PATH_BACKEND" in
    codebuddy)
      BIN="/Applications/WorkBuddy.app/Contents/Resources/app.asar.unpacked/cli/bin/codebuddy"
      if [ -x "$BIN" ]; then
        printf '%s\n' "$BIN"
        exit 0
      else
        echo "ERROR: codebuddy binary not found at $BIN" >&2
        exit 1
      fi
      ;;
    qoder-cn|zcode-cli|minimax-code)
      case "$PRINT_BUNDLE_PATH_BACKEND" in
        qoder-cn) cli_name=qoderclicn ;;
        zcode-cli) cli_name=zcode ;;
        minimax-code) cli_name=mcode ;;
      esac
      BIN=$(command -v "$cli_name" || true)
      if [ -n "$BIN" ] && [ -x "$BIN" ] && python3 "$SCRIPT_DIR/validate-worker-command.py" \
          --backend "$PRINT_BUNDLE_PATH_BACKEND" --command "\"$BIN\"" \
          --trusted-claude-wrapper "$SCRIPT_DIR/claude-provider-env.sh" >/dev/null; then
        printf '%s\n' "$BIN"
        exit 0
      fi
      echo "ERROR: verified $cli_name not found on PATH; see references/26-optional-cli-backends.md" >&2
      exit 1
      ;;
    qwenwork-cn)
      BIN="/Applications/QwenWorkCN.app/Contents/Resources/bin/qoderclicn"
      [ -x "$BIN" ] || { echo "ERROR: QwenWorkCN bundled coding CLI missing" >&2; exit 1; }
      printf '%s\n' "$BIN"
      exit 0
      ;;
    zcode)
      BIN="/Applications/ZCode.app/Contents/Resources/glm/zcode.cjs"
      if [ -f "$BIN" ]; then
        printf '%s\n' "$BIN"
        exit 0
      else
        echo "ERROR: zcode.cjs not found at $BIN (install the ZCode desktop app first)" >&2
        exit 1
      fi
      ;;
    *)
      echo "ERROR: --print-bundle-path supports codebuddy, qoder-cn, qwenwork-cn, minimax-code, zcode-cli or zcode, got: $PRINT_BUNDLE_PATH_BACKEND" >&2
      exit 64
      ;;
  esac
fi

missing=0
warn=0

report_ok() {
  printf 'DEPENDENCY_OK: %s%s\n' "$1" "${2:+ ($2)}"
}

report_warn() {
  printf 'DEPENDENCY_WARN: %s%s\n' "$1" "${2:+ ($2)}"
  warn=1
}

report_missing() {
  printf 'DEPENDENCY_MISSING: %s%s\n' "$1" "${2:+ ($2)}"
  missing=1
}

check_cmd() {
  local cmd="$1"
  local why="${2:-}"
  if command -v "$cmd" >/dev/null 2>&1; then
    local path
    path=$(command -v "$cmd")
    report_ok "$cmd" "$path${why:+; $why}"
  else
    report_missing "$cmd" "$why"
  fi
}

check_optional_cmd() {
  local cmd="$1"
  local why="${2:-}"
  if command -v "$cmd" >/dev/null 2>&1; then
    local path
    path=$(command -v "$cmd")
    report_ok "$cmd" "$path${why:+; $why}"
  else
    report_warn "$cmd" "$why"
  fi
}

# check_app_bundle_binary — 多源检测: PATH + 已知 .app bundle 绝对路径
# 用法: check_app_bundle_binary <cmd> <bundle_path_1> [bundle_path_2 ...]
# 行为:
#   - cmd 在 PATH 中 → 静默(前置 check_optional_cmd 已 OK, 不重复)
#   - cmd 不在 PATH 但在某个 bundle 中 → WARN, 列出路径, 建议 spawn 直接传绝对路径
#   - cmd 既不在 PATH 也不在 bundle → WARN, 报告缺失；不把验证升级成安装授权
# 解决 false-negative: 桌面端已装但没建 symlink 时 `which codebuddy` 报 not found
check_app_bundle_binary() {
  local cmd="$1"
  shift
  local bundle_paths=("$@")
  local found_in_bundle=""

  if command -v "$cmd" >/dev/null 2>&1; then
    return 0  # 已 PATH 内, 不重复报告
  fi

  for bundle_path in "${bundle_paths[@]}"; do
    if [ -x "$bundle_path" ]; then
      found_in_bundle="$bundle_path"
      break
    fi
  done

  if [ -n "$found_in_bundle" ]; then
    report_warn "$cmd" "PATH 无 symlink; 但 $found_in_bundle 存在。请用 spawn-worker.sh --command 直接传绝对路径；不要为消除 WARN 自行创建全局 symlink"
  else
    report_warn "$cmd" "PATH 与已知 .app bundle 均未找到；请报告 BLOCKED 或改用已存在 backend，未经用户明确授权不得安装桌面端/CLI"
  fi
}

check_bash_version() {
  local major="${BASH_VERSINFO[0]:-0}"
  if [ "$major" -ge 4 ]; then
    report_ok "bash>=4" "current=$BASH_VERSION"
  else
    report_missing "bash>=4" "current=${BASH_VERSION:-unknown}; orca-supervised-protocol.sh and pm-monitor.sh require bash 4+"
  fi
}

echo "DEPENDENCY_CHECK: core"
check_cmd bash "scripts use bash"
check_bash_version
check_cmd git "worktree, branch, commit and diff checks"
check_cmd jq "STATUS/METADATA JSON parsing and rendering"
check_cmd python3 "dependency install guard and optional scope guard"
check_cmd awk "worktree lookup and lint checks"
check_cmd sed "timestamp cleanup and pane filtering"
check_cmd find "progress signal checks"
check_cmd date "stale and timestamp checks"
check_cmd mktemp "smoke tests and temporary files"

if command -v stat >/dev/null 2>&1; then
  report_ok "stat" "$(command -v stat)"
else
  report_missing "stat" "mtime checks"
fi

check_optional_cmd tmux "required for spawn-worker.sh and tmux diagnostics"

if [ "$CHECK_GH" -eq 1 ]; then
  echo "DEPENDENCY_CHECK: github"
  check_optional_cmd gh "PR and mergeability checks; run gh auth status separately if needed"
fi

# Bash < 4.4 with nounset treats an empty array as unbound.
for backend in ${CHECK_BACKENDS[@]+"${CHECK_BACKENDS[@]}"}; do
  case "$backend" in
    claude-code|claude-oauth)
      echo "DEPENDENCY_CHECK: backend=$backend"
      check_optional_cmd claude "Claude Code worker backend"
      ;;
    codex)
      echo "DEPENDENCY_CHECK: backend=codex"
      check_optional_cmd codex "Codex worker backend"
      ;;
    opencode)
      echo "DEPENDENCY_CHECK: backend=opencode"
      check_optional_cmd opencode "OpenCode worker backend"
      ;;
    codebuddy)
      echo "DEPENDENCY_CHECK: backend=codebuddy"
      check_optional_cmd codebuddy "CodeBuddy worker backend"
      check_app_bundle_binary codebuddy \
        "/Applications/WorkBuddy.app/Contents/Resources/app.asar.unpacked/cli/bin/codebuddy"
      ;;
    qoder-cn|qoderclicn)
      echo "DEPENDENCY_CHECK: backend=qoder-cn"
      qoder_bin=$(command -v qoderclicn || true)
      if [ -n "$qoder_bin" ] && [ -x "$qoder_bin" ] && python3 "$SCRIPT_DIR/validate-worker-command.py" \
          --backend qoder-cn --command "\"$qoder_bin\"" \
          --trusted-claude-wrapper "$SCRIPT_DIR/claude-provider-env.sh" >/dev/null; then
        report_ok "qoderclicn" "$qoder_bin (standalone Qoder CN)"
      else
        report_missing "qoderclicn" "standalone Qoder CN CLI required; retired QoderWork links and QwenWork bundles are not this backend"
      fi
      ;;
    minimax-code|mcode)
      echo "DEPENDENCY_CHECK: backend=minimax-code"
      check_optional_cmd mcode "MiniMax Code CLI; see references/26-optional-cli-backends.md"
      ;;
    zcode-cli)
      echo "DEPENDENCY_CHECK: backend=zcode-cli"
      check_optional_cmd zcode "Standalone ZCode CLI with TUI; check --help before dispatch"
      ;;
    qwenwork-cn)
      echo "DEPENDENCY_CHECK: backend=qwenwork-cn"
      check_app_bundle_binary qoderclicn "/Applications/QwenWorkCN.app/Contents/Resources/bin/qoderclicn"
      report_warn "qwenwork-auth" "dedicated --config-dir and its login must be verified explicitly; native qwenwork tools are a separate office capability entry"
      ;;
    qoderwork|qoderwork-cn)
      report_missing "retired-backend" "QoderWork is removed; use standalone qoder-cn"
      ;;
    zcode)
      echo "DEPENDENCY_CHECK: backend=zcode"
      check_optional_cmd zcode "ZCode worker backend (PATH symlink to the app bundle)"
      # zcode.cjs 是 node 脚本(非原生二进制)，不能假设 +x；-f 判定即可。
      zcode_bundle="/Applications/ZCode.app/Contents/Resources/glm/zcode.cjs"
      if [ ! -x "$(command -v zcode 2>/dev/null || true)" ] && [ ! -f "$zcode_bundle" ]; then
        report_missing "zcode-bundle" \
          "$zcode_bundle not found; install the ZCode desktop app, then symlink: ln -s '$zcode_bundle' ~/.local/bin/zcode"
      elif [ -f "$zcode_bundle" ] && ! command -v zcode >/dev/null 2>&1; then
        report_warn "zcode-bundle" \
          "bundle present but not on PATH; symlink recommended: ln -s '$zcode_bundle' ~/.local/bin/zcode"
      fi
      # zcode 特有：headless 会话需要 ~/.zcode/cli/config.json 带 model+provider。
      # 缺失时给出修复指引而不是让 worker 起来就 prompt_failed。
      zcode_cli_config="$HOME/.zcode/cli/config.json"
      if [ -f "$zcode_cli_config" ]; then
        if python3 - "$zcode_cli_config" <<'PYEOF' 2>/dev/null
import json, sys
cfg = json.load(open(sys.argv[1]))
sys.exit(0 if (cfg.get("model") and cfg.get("provider")) else 1)
PYEOF
        then
          report_ok "zcode-model-config" "$zcode_cli_config has model+provider"
        else
          report_warn "zcode-model-config" \
            "$zcode_cli_config lacks model/provider keys; see references/09-zcode-cli-worker.md §2 (GUI login then mirror provider entry)"
        fi
      else
        report_warn "zcode-model-config" \
          "$zcode_cli_config missing; log in via ZCode desktop app then mirror provider entry (references/09-zcode-cli-worker.md §2)"
      fi
      ;;
    custom)
      echo "DEPENDENCY_CHECK: backend=custom"
      report_ok "custom" "PM must provide --command"
      ;;
    *)
      report_warn "backend=$backend" "unknown backend; no CLI check available"
      ;;
  esac
done

if [ "$CHECK_TERMINAL_SPLIT" -eq 1 ]; then
  echo "DEPENDENCY_CHECK: terminal-split"
  terminal="${TERMINAL_OVERRIDE:-${TERM_PROGRAM:-unknown}}"
  report_ok "terminal-detected" "$terminal"
  case "$terminal" in
    iTerm.app|iterm2|WarpTerminal|warp|ghostty|Ghostty|Apple_Terminal|terminal_app|Zed|zed)
      check_optional_cmd osascript "macOS GUI terminal automation"
      check_optional_cmd pbpaste "clipboard restore for GUI terminal fallback"
      check_optional_cmd pbcopy "clipboard restore for GUI terminal fallback"
      check_optional_cmd swift "mouse click fallback for some GUI terminals"
      ;;
    xterm-kitty|kitty)
      check_optional_cmd kitty "Kitty remote control API"
      ;;
    WezTerm|wezterm)
      check_optional_cmd wezterm "WezTerm CLI"
      ;;
    *)
      report_warn "terminal-split" "unknown terminal; set TERMINAL_OVERRIDE if needed"
      ;;
  esac
fi

if [ "$missing" -eq 0 ] && { [ "$warn" -eq 0 ] || [ "$STRICT" -eq 0 ]; }; then
  echo "DEPENDENCY_CHECK_OK"
  exit 0
fi

if [ "$missing" -ne 0 ]; then
  echo "DEPENDENCY_CHECK_FAILED"
  exit 1
fi

echo "DEPENDENCY_CHECK_WARNINGS"
exit 2
