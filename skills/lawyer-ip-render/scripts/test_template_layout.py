#!/usr/bin/env python3
"""用真实浏览器验证模板布局审计的正常与故障路径。"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from verify_card_delivery import CANVASES, dump_dom, find_browser, parse_audit  # noqa: E402


def audit_source(source: str, ratio: str) -> list[str]:
    browser = find_browser()
    if browser is None:
        raise RuntimeError("找不到 Chrome、Chromium 或 Edge。")
    errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="lawyer-card-layout-") as temp_dir:
        html_path = Path(temp_dir) / "candidate.html"
        html_path.write_text(source, encoding="utf-8")
        for index in range(1, 5):
            audit = parse_audit(dump_dom(browser, html_path, index, CANVASES[ratio]))
            if not audit.get("ok"):
                errors.extend(str(item) for item in audit.get("errors", []))
    return sorted(set(errors))


def template_source() -> str:
    return (SCRIPT_DIR.parent / "assets" / "xhs-card-template.html").read_text(encoding="utf-8")


def run_positive() -> int:
    failures = []
    for ratio in CANVASES:
        failures.extend(f"{ratio}: {item}" for item in audit_source(template_source(), ratio))
    if failures:
        print("CARD_LAYOUT_POSITIVE_FAILED", file=sys.stderr)
        for item in failures:
            print(f"- {item}", file=sys.stderr)
        return 1
    print("CARD_LAYOUT_POSITIVE_VERIFIED")
    return 0


def run_missing_support_fault() -> int:
    faulty = template_source().replace(
        'data-vc-module-weight="support"',
        'data-vc-module-weight="broken"',
        1,
    )
    errors = audit_source(faulty, "3:4")
    if any("缺少support模块" in item for item in errors):
        print("CARD_LAYOUT_FAULT_BLOCKED missing_support")
        return 3
    print("CARD_LAYOUT_FAULT_ESCAPED missing_support", file=sys.stderr)
    return 1


def run_skeleton_repeat_fault() -> int:
    faulty = re.sub(r'data-vc-skeleton="[a-z-]+"', 'data-vc-skeleton="accent-cover"', template_source())
    errors = audit_source(faulty, "3:4")
    if any("页面骨架" in item or "连续使用相同骨架" in item for item in errors):
        print("CARD_LAYOUT_FAULT_BLOCKED skeleton_repeat")
        return 3
    print("CARD_LAYOUT_FAULT_ESCAPED skeleton_repeat", file=sys.stderr)
    return 1


def run_internal_fill_fault() -> int:
    faulty = template_source().replace(" data-vc-fill-segment", "")
    errors = audit_source(faulty, "9:16")
    if any("大模块内部有效填充" in item for item in errors):
        print("CARD_LAYOUT_FAULT_BLOCKED internal_fill")
        return 3
    print("CARD_LAYOUT_FAULT_ESCAPED internal_fill", file=sys.stderr)
    return 1


def run_missing_identity_fault() -> int:
    faulty = template_source().replace(" data-vc-publisher-name", " data-vc-publisher-name-broken", 2)
    errors = audit_source(faulty, "3:4")
    if any("可见律师姓名" in item or "律师姓名不在页脚" in item for item in errors):
        print("CARD_LAYOUT_FAULT_BLOCKED missing_identity")
        return 3
    print("CARD_LAYOUT_FAULT_ESCAPED missing_identity", file=sys.stderr)
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case",
        choices=("positive", "missing-support", "skeleton-repeat", "internal-fill", "missing-identity"),
        default="positive",
    )
    args = parser.parse_args()
    try:
        return {
            "positive": run_positive,
            "missing-support": run_missing_support_fault,
            "skeleton-repeat": run_skeleton_repeat_fault,
            "internal-fill": run_internal_fill_fault,
            "missing-identity": run_missing_identity_fault,
        }[args.case]()
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"CARD_LAYOUT_BROWSER_UNAVAILABLE: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
