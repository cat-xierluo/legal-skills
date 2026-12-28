#!/usr/bin/env bash
# 共用同一份已校验的清单快照，避免各入口独立推断仓库。

load_subtree_targets() {
  local file="$1"
  if [ ! -f "$file" ] || ! command -v jq >/dev/null; then
    echo "错误: 请检查 config/subtree-skills.json 和 jq 是否可用" >&2
    return 1
  fi
  TARGETS=$(jq -ces '
    def valid_name:
      type == "string" and test("\\A[A-Za-z0-9_.][A-Za-z0-9_.-]*\\z") and . != "." and . != "..";
    if length != 1 or (.[0] | type) != "object" then error("需要唯一的配置对象") else .[0] end
    | if (.org | type) != "string" or (.org | test("\\A[A-Za-z0-9][A-Za-z0-9-]*\\z") | not)
      then error("缺少有效的 org") else . end
    | if has("prefix") then . else .prefix = "skills" end
    | if (.prefix | type) != "string" or .prefix == "" or (.prefix | split("/") | all(valid_name) | not)
      then error("prefix 必须是相对目录") else . end
    | if (.skills | type) != "array" then error("skills 必须是数组") else . end
    | .skills |= map(
        if (.name | valid_name | not) then error("无效的子项目名称") else . end
        | if has("repo") then . else .repo = (.name + ".skill") end
        | if has("remote") then . else .remote = (.name + "-standalone") end
        | if (.repo | valid_name) and (.remote | valid_name) then {name, repo, remote}
          else error("无效的 repo 或 remote") end)
    | if (.skills | unique_by(.name) | length) != (.skills | length)
      then error("skills 中的 name 重复") else {org, prefix, skills} end
  ' "$file") || return 1
  PREFIX=$(jq -er '.prefix' <<< "$TARGETS") || return 1
  ORG=$(jq -er '.org' <<< "$TARGETS") || return 1
}

resolve_subtree_target() {
  local target
  target=$(jq -er --arg name "$1" '
    .skills[] | select(.name == $name) | [.repo, .remote] | @tsv
  ' <<< "$TARGETS") || {
    echo "错误: 无法解析子项目，请核对清单中的 name" >&2
    return 1
  }
  IFS=$'\t' read -r REPO_NAME REMOTE_NAME <<< "$target"
  FULL_REPO="$ORG/$REPO_NAME"
  REPO_URL="https://github.com/$FULL_REPO.git"
}
