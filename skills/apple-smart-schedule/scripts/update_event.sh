#!/usr/bin/env bash
# apple-smart-schedule / update_event.sh
# 修改 macOS「日历」App 中**已有**的事件 —— create_event.sh 只能新建，改已有的用它。
# 经 iCloud 自动同步到 iPhone/iPad。【仅 macOS】
#
# 用法:
#   update_event.sh --calendar "<日历名>" --uid|--title "<定位值>" ["<新标题>"] ["<开始>"] ["<结束>"] ["<地点>"] ["<备注>"]
#
#   · 定位值后的五个字段传 "-" 表示「不改这一项」
#   · 开始/结束可只改其一，另一个填 "-"
#   · 须指定唯一日历。--uid 精确匹配，--title 按标题包含匹配，不自动切换
#   · 匹配到多个事件时**拒绝修改**并返回候选清单（防止误改同名事件）
#   · 时间接受 ISO 8601 或 "YYYY-MM-DD HH:mm[:ss]"
#
# 搜索窗口（性能关键：不加窗口会全量遍历日历，事件多时极慢）：
#   默认只在 [今天-7天, 今天+400天] 内查找，可用环境变量覆盖：
#     BACK_DAYS=30 AHEAD_DAYS=800 update_event.sh --calendar "工作" --title "关键词" ...
#
# 返回: OK_UPDATED <标题> <开始> → <结束> | NOT_FOUND | MULTI_MATCH:<数量> + 候选清单
set -euo pipefail

if [[ $# -lt 4 || $# -gt 9 || $1 != --calendar || ! $2 =~ [^[:space:]] ||
      $2 == [Aa][Ll][Ll] || ( $3 != --uid && $3 != --title ) || ! $4 =~ [^[:space:]] ]]; then
  echo '用法: update_event.sh --calendar <具体日历名> --uid|--title <定位值> [新标题] [开始] [结束] [地点] [备注]' >&2
  exit 2
fi
CAL="$2"; MODE="${3#--}"
shift 3
KEY="$1"
TITLE="${2:-}"; START="${3:-}"; END="${4:-}"; LOC="${5:-}"; NOTES="${6:-}"
BACK_DAYS="${BACK_DAYS:-7}"; AHEAD_DAYS="${AHEAD_DAYS:-400}"

# 是否修改该项（空或 "-" 表示不改）
START_SET=1; END_SET=1; TITLE_SET=1; LOC_SET=1; NOTES_SET=1
[ -z "$START" ] || [ "$START" = "-" ] && START_SET=0 || true
[ -z "$END" ]   || [ "$END"   = "-" ] && END_SET=0   || true
[ -z "$TITLE" ] || [ "$TITLE" = "-" ] && TITLE_SET=0 || true
[ -z "$LOC" ]   || [ "$LOC"   = "-" ] && LOC_SET=0   || true
[ -z "$NOTES" ] || [ "$NOTES" = "-" ] && NOTES_SET=0 || true

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPONENTS=$(python3 "$SCRIPT_DIR/parse_time.py" update "$START" "$END" "$BACK_DAYS" "$AHEAD_DAYS")
read -r SY SM SD SH SMI SS EY EM ED EH EMI ES D1Y D1M D1D D2Y D2M D2D <<< "$COMPONENTS"

# 文本只作为参数传入，避免日历名、定位值和备注改变脚本语义。
/usr/bin/osascript - "$CAL" "$MODE" "$KEY" "$TITLE" "$LOC" "$NOTES" <<APPLESCRIPT
on run argv
  set {calName, modeStr, keyStr, titleStr, locStr, notesStr} to argv
  set titleSet to $TITLE_SET
  set startSet to $START_SET
  set endSet to $END_SET
  set locSet to $LOC_SET
  set notesSet to $NOTES_SET

  -- 搜索窗口：不加窗口会全量遍历日历，事件多时慢到不可用
  set d1 to current date
  set day of d1 to 1
  set year of d1 to $D1Y
  set month of d1 to $D1M
  set day of d1 to $D1D
  set hours of d1 to 0
  set minutes of d1 to 0
  set seconds of d1 to 0

  set d2 to current date
  set day of d2 to 1
  set year of d2 to $D2Y
  set month of d2 to $D2M
  set day of d2 to $D2D
  set hours of d2 to 23
  set minutes of d2 to 59
  set seconds of d2 to 59

  tell application "Calendar"
    -- 先确认唯一的具名日历。任何查询异常都向调用者传播，不能使用部分结果。
    set calList to (every calendar whose name is calName)
    if (count of calList) is not 1 then error "CALENDAR_NOT_UNIQUE_OR_MISSING"
    set c to item 1 of calList
    considering case
      if (name of c) is not calName then error "CALENDAR_NAME_MISMATCH"
    end considering
    if (writable of c) is not true then error "CALENDAR_READ_ONLY"
    if modeStr is "uid" then
      set matchEvents to (every event of c whose uid is keyStr and start date is greater than or equal to d1 and start date is less than or equal to d2)
    else if modeStr is "title" then
      set matchEvents to (every event of c whose summary contains keyStr and start date is greater than or equal to d1 and start date is less than or equal to d2)
    else
      error "INVALID_MATCH_MODE"
    end if

    if (count of matchEvents) is 0 then return "NOT_FOUND"

    if (count of matchEvents) > 1 then
      set msg to "MULTI_MATCH:" & (count of matchEvents) & " 个事件匹配「" & keyStr & "」，已拒绝修改。请用 UID 精确指定，候选："
      repeat with e in matchEvents
        set msg to msg & linefeed & "  - " & (summary of e) & "  " & ((start date of e) as string) & "  UID=" & (uid of e)
      end repeat
      return msg
    end if

    set e to item 1 of matchEvents
    if modeStr is "uid" then
      considering case
        if (uid of e) is not keyStr then error "UID_MISMATCH"
      end considering
    end if

    -- 在写入任何字段前，用原值和传入值共同确定最终区间。
    set oldStart to start date of e
    set oldEnd to end date of e
    if oldEnd is less than or equal to oldStart then error "INVALID_EXISTING_EVENT_INTERVAL"
    set sd to oldStart
    set ed to oldEnd
    -- ⚠️ 组件顺序：先 day=1，再 year/month/day，最后 hours/minutes/seconds（避免月份溢出）
    -- ⚠️ 禁止用减法跨天：要「9 日 17:00」就直接设 day=9, hours=17；
    --    写成 day=9, hours=0 再减 7 小时会跨天回退成 8 日 17:00，把两天行程压进一天。
    if startSet is 1 then
      set sd to current date
      set day of sd to 1
      set year of sd to $SY
      set month of sd to $SM
      set day of sd to $SD
      set hours of sd to $SH
      set minutes of sd to $SMI
      set seconds of sd to $SS
    end if

    if endSet is 1 then
      set ed to current date
      set day of ed to 1
      set year of ed to $EY
      set month of ed to $EM
      set day of ed to $ED
      set hours of ed to $EH
      set minutes of ed to $EMI
      set seconds of ed to $ES
    end if

    if ed is less than or equal to sd then error "INVALID_EVENT_INTERVAL: 结束时间必须晚于开始时间"

    -- 若新开始不早于旧结束，必须先扩展结束；否则先写开始。
    -- 两端的目标都已验证，任何一步出错立即向调用者传播。
    if startSet is 1 and endSet is 1 and sd is greater than or equal to oldEnd then
      set end date of e to ed
      set start date of e to sd
    else
      if startSet is 1 then set start date of e to sd
      if endSet is 1 then set end date of e to ed
    end if

    if titleSet is 1 then set summary of e to titleStr
    if locSet   is 1 then set location of e to locStr
    if notesSet is 1 then set description of e to notesStr

    return "OK_UPDATED " & (summary of e) & "  " & ((start date of e) as string) & "  →  " & ((end date of e) as string)
  end tell
end run
APPLESCRIPT
