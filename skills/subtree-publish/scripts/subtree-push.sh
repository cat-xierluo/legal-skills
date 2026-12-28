#!/usr/bin/env bash
# subtree-push.sh — 将 monorepo 中的子目录推送到独立 GitHub 仓库
#
# 用法:
#   bash scripts/subtree-push.sh --auto                # 自动检测最近 commit 涉及的子项目并推送
#   bash scripts/subtree-push.sh <name>                # 推送指定子项目
#   bash scripts/subtree-push.sh <name> --setup        # 首次设置：创建仓库 + 添加 remote + 推送
#   bash scripts/subtree-push.sh <name> --dry-run      # 只显示将要执行的操作

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/subtree-target.sh"
load_subtree_targets "$SCRIPT_DIR/../config/subtree-skills.json"

check_push_target() {
  local url
  url=$(git remote get-url --push --all "$REMOTE_NAME") || return 1
  case "$url" in
    "https://github.com/$FULL_REPO"|"$REPO_URL") return 0 ;;
    "git@github.com:$FULL_REPO"|"git@github.com:$FULL_REPO.git") return 0 ;;
    "ssh://git@github.com/$FULL_REPO"|"ssh://git@github.com/$FULL_REPO.git") return 0 ;;
    *) echo "错误: remote '$REMOTE_NAME' 的推送地址不唯一或与 $FULL_REPO 不符" >&2; return 1 ;;
  esac
}

# 检查是否在 monorepo 根目录
if [ ! -f "${PREFIX}/subtree-publish/SKILL.md" ]; then
  echo "错误: 请在 monorepo 根目录执行此脚本"
  exit 1
fi

# --- 自动检测模式 ---
if [ "${1:-}" = "--auto" ]; then
  if [ "$#" -ne 1 ]; then
    echo "用法: subtree-push.sh --auto" >&2
    exit 1
  fi

  CHANGED_FILES=$(git diff --name-only HEAD~1 HEAD)
  if [ -z "$CHANGED_FILES" ]; then
    echo "没有检测到最近的 commit 变更"
    exit 0
  fi

  PUSHED=0
  NAMES=$(jq -r '.skills[].name' <<< "$TARGETS")
  while IFS= read -r skill_name <&3; do
    [ -n "$skill_name" ] || continue
    SKILL_DIR="${PREFIX}/${skill_name}"

    if [[ $'\n'"$CHANGED_FILES" == *$'\n'"$SKILL_DIR/"* ]]; then
      resolve_subtree_target "$skill_name"
      check_push_target
      echo "检测到 ${skill_name} 有变更，推送到独立仓库..."

      echo "  git subtree push --prefix=${SKILL_DIR} ${REMOTE_NAME} main"
      git subtree push --prefix="$SKILL_DIR" "$REMOTE_NAME" main
      echo "  完成: https://github.com/$FULL_REPO"
      PUSHED=$((PUSHED + 1))
    fi
  done 3<<< "$NAMES"

  if [ "$PUSHED" -eq 0 ]; then
    echo "本次 commit 未涉及任何已注册的 subtree 子项目"
  fi
  exit 0
fi

# --- 单个子项目模式 ---
SKILL_NAME="${1:?用法: subtree-push.sh [--auto|<name>] [--setup|--dry-run]}"
FLAG="${2:-}"

if [ "$#" -gt 2 ] || [[ -n "$FLAG" && "$FLAG" != "--setup" && "$FLAG" != "--dry-run" ]]; then
  echo "用法: subtree-push.sh <name> [--setup|--dry-run]" >&2
  exit 1
fi
resolve_subtree_target "$SKILL_NAME"
SKILL_DIR="${PREFIX}/${SKILL_NAME}"

if [ ! -d "$SKILL_DIR" ]; then
  echo "错误: 子目录不存在: ${SKILL_DIR}"
  exit 1
fi

if [ ! -f "${SKILL_DIR}/SKILL.md" ]; then
  echo "错误: 未找到 ${SKILL_DIR}/SKILL.md"
  exit 1
fi

echo "=== Subtree Publish: ${SKILL_NAME} ==="
echo ""

DESCRIPTION=$(grep -m1 '^description:' "${SKILL_DIR}/SKILL.md" | sed 's/^description: *//' || echo "")

if [ "$FLAG" = "--dry-run" ]; then
  echo "[dry-run] 将要执行的操作:"
  echo "  1. 核对 remote '${REMOTE_NAME}' 的唯一推送目标为 $FULL_REPO（预览尚未核对）"
  echo "  2. 推送: git subtree push --prefix=${SKILL_DIR} ${REMOTE_NAME} main"
  echo ""
  echo "描述: ${DESCRIPTION}"
  exit 0
fi

if [ "$FLAG" = "--setup" ]; then
  REMOTES=$(git remote)
  if [[ $'\n'"$REMOTES"$'\n' != *$'\n'"$REMOTE_NAME"$'\n'* ]]; then
    echo "创建 GitHub 仓库: $FULL_REPO"
    gh repo create "$FULL_REPO" --public ${DESCRIPTION:+--description "$DESCRIPTION"}
    git remote add "$REMOTE_NAME" "$REPO_URL"
  fi
fi
check_push_target

echo ""
echo "推送 subtree: ${SKILL_DIR} -> ${REMOTE_NAME}/main"
git subtree push --prefix="$SKILL_DIR" "$REMOTE_NAME" main

echo ""
echo "=== 完成 ==="
echo "独立仓库: https://github.com/$FULL_REPO"
