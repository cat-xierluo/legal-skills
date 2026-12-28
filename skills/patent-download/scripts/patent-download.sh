#!/bin/bash
# 专利下载工具 Wrapper
#
# 分流逻辑：
#   - 第一个参数是 google → 走 cli.py 统一入口（推荐，免费免登录）
#   - 其他参数（含空）   → 走 download.py 旧入口（epub 专利公布公告系统专用）
#
# 说明：cli.py 已是多平台统一入口，本 wrapper 主要为保留"非 google 默认走 epub
# 老脚本"的历史行为。新用法建议直接 python cli.py <平台> <专利号>。

# 只转发参数和退出状态，依赖由使用者按需安装。
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1
if [ "$1" = "google" ]; then
    exec python3 cli.py "$@"
fi
exec python3 download.py "$@"
