#!/bin/bash
# 联想批量上传入口；准备、版本与包摘要检查由 Python 负责。
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
exec python3 "$SCRIPT_DIR/lenovo_batch.py" "$@"
