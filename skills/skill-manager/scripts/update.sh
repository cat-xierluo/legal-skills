#!/bin/bash

# Skill & Command Manager - Update Script
# 只更新保留 .git 目录的独立克隆，静态副本不自动覆盖
# 注意：符号链接的 skills/commands 会自动与源同步，无需更新

ITEM_NAME="$1"
ORIGINAL_PWD="$PWD"
# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MANAGER_DIR="$(dirname "$SCRIPT_DIR")"
TARGET_HELPER="$SCRIPT_DIR/target.sh"

# 更新记录函数
record_update() {
    local record_script="$SCRIPT_DIR/record.py"
    if ! command -v python3 >/dev/null || [ ! -f "$record_script" ] ||
       ! python3 "$record_script" update "$1" --from "$2" --to "$3" 2>/dev/null; then
        echo "  ⚠️ Git 已更新，但登记未完成，请核对注册表" >&2
    fi
}

if [ -f "$TARGET_HELPER" ]; then
    # shellcheck source=target.sh
    source "$TARGET_HELPER"
else
    echo "❌ 错误: 找不到目标目录识别模块: $TARGET_HELPER"
    exit 1
fi

SCRIPT_AGENT_DIR="$(find_agent_config_dir "$MANAGER_DIR" "$PWD/.claude")"
AGENT_DIR="$(find_agent_config_dir "$ORIGINAL_PWD" "$SCRIPT_AGENT_DIR")"
SKILLS_DIR="$AGENT_DIR/skills"

if [ ! -d "$SKILLS_DIR" ]; then
    echo "❌ 错误: $SKILLS_DIR 目录不存在"
    exit 1
fi

# 只读开头的版本字段，避免把正文示例当作版本。兼容系统 awk。
read_version() {
    [ -f SKILL.md ] || return 0
    awk '
        NR == 1 && /^---[[:space:]]*$/ { header = 1; next }
        /^---[[:space:]]*$/ || (!header && NR > 1) { exit }
        /^[[:space:]]*version:[[:space:]]*/ {
            sub(/^[[:space:]]*version:[[:space:]]*/, "")
            sub(/[[:space:]]+#.*/, "")
            sub(/[[:space:]]+$/, "")
            if (/^"[^"]+"$/ || /^\047[^\047]+\047$/) $0 = substr($0, 2, length($0)-2)
            if (/^[0-9]+([.][0-9]+)*([-+][[:alnum:].+-]+)?$/) print
            exit
        }
    ' SKILL.md
}

# 每项独立切换目录，失败状态直接交给单项或批量入口。
update_skill() (
    local skill_path="$1" skill_name
    local old_version new_version local_rev remote_rev updated_rev
    skill_name=$(basename "$skill_path")
    echo "▶ 更新: $skill_name"
    cd "$skill_path" || return 1

    old_version=$(read_version)
    if ! git fetch -q origin 2>/dev/null; then
        echo "  ❌ 无法获取更新 (fetch)" >&2
        return 1
    fi
    if ! local_rev=$(git rev-parse HEAD 2>/dev/null) || [ -z "$local_rev" ] ||
       ! remote_rev=$(git rev-parse '@{u}' 2>/dev/null) || [ -z "$remote_rev" ]; then
        echo "  ❌ 无法确认本地或上游提交，请检查跟踪分支" >&2
        return 1
    fi
    if [ "$local_rev" = "$remote_rev" ]; then
        echo "  ○ 已是最新"
        return 0
    fi
    if ! git pull -q; then
        echo "  ❌ 拉取失败 (pull)，请检查仓库状态，未登记更新" >&2
        return 1
    fi
    if ! updated_rev=$(git rev-parse HEAD 2>/dev/null) || [ -z "$updated_rev" ] ||
       [ "$updated_rev" = "$local_rev" ]; then
        echo "  ❌ 未确认本地提交发生变化，请核对仓库，未登记更新" >&2
        return 1
    fi

    new_version=$(read_version)
    echo "  ✓ 已更新 (${old_version:-未知} → ${new_version:-未知})"
    record_update "$skill_name" "$old_version" "$new_version"
)

if [ -z "$ITEM_NAME" ]; then
    # 更新所有 git 克隆的 skills
    echo "🔄 更新所有 Git 克隆的 skills..."
    echo ""
    echo "跳过符号链接和无 .git 目录的静态副本"
    echo ""

    count=0
    failed=0
    for item in "$SKILLS_DIR"/*; do
        if [ ! -L "$item" ] && [ -d "$item/.git" ]; then
            count=$((count + 1))
            update_skill "$item" || failed=$((failed + 1))
        fi
    done

    if [ "$failed" -gt 0 ]; then
        echo "❌ 共检查 $count 个 skills，$failed 个失败" >&2
        exit 1
    elif [ "$count" -eq 0 ]; then
        echo "没有可更新的 Git 克隆"
    else
        echo "✓ 更新完成，共检查 $count 个 skills"
    fi
else
    # 更新指定 skill
    case "$ITEM_NAME" in
        .|..|*/*) echo "❌ 请提供 Skill 名称，不要传路径" >&2; exit 1 ;;
    esac
    TARGET_PATH="$SKILLS_DIR/$ITEM_NAME"

    if [ ! -e "$TARGET_PATH" ]; then
        echo "❌ 错误: Skill '$ITEM_NAME' 不存在"
        exit 1
    fi

    if [ -L "$TARGET_PATH" ]; then
        echo "ℹ '$ITEM_NAME' 是符号链接，会自动与源同步，无需手动更新"
        echo "   指向: $(readlink "$TARGET_PATH")"
        exit 0
    fi

    if [ ! -d "$TARGET_PATH/.git" ]; then
        echo "❌ 错误: '$ITEM_NAME' 没有 .git 目录，无法拉取，不会覆盖静态副本"
        exit 1
    fi

    update_skill "$TARGET_PATH" || exit 1
    echo "✓ 更新完成"
fi
