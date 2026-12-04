#!/usr/bin/env python3
"""无需浏览器的最小契约正反例。"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from export_card_delivery import (  # noqa: E402
    DeliveryError,
    PNG_SCALE,
    load_manifest,
    parse_cards,
    validate_handoff,
    validate_publisher_profile,
    validate_visible_text_escapes,
)
from html_safety import validate_card_html  # noqa: E402


def expect_blocked(action, label: str) -> None:
    try:
        action()
    except DeliveryError:
        return
    raise AssertionError(f"反例未被阻断：{label}")


def approved_manifest(ratio: str = "3:4") -> dict:
    canvases = {
        "3:4": {"width": 1080, "height": 1440, "ratio": "3:4"},
        "9:16": {"width": 1080, "height": 1920, "ratio": "9:16"},
        "16:9": {"width": 1080, "height": 1920, "ratio": "16:9"},
    }
    return {
        "status": "master_approved",
        "publisher_profile": {
            "display_name": "张明律师",
            "professional_tag": "企业合规",
            "share_scope": "external",
        },
        "approvals": {
            "master_approved": True,
            "publisher_identity_approved": True,
            "publish_approved": False,
            "review_record": "律师复核记录.md",
        },
        "render_handoff": {
            "ready": True,
            "canvas": canvases[ratio],
            "card_count": 4,
            "roles": ["cover", "context", "ledger", "closing"],
            "layout_plan": [
                {"index": 1, "role": "cover", "skeleton": "accent-cover", "density": "big-character", "lower_fill": "bottom-judgment"},
                {"index": 2, "role": "context", "skeleton": "editorial-hybrid", "density": "layered", "lower_fill": "feature-stack"},
                {"index": 3, "role": "ledger", "skeleton": "tall-ledger", "density": "saturated", "lower_fill": "tall-ledger"},
                {"index": 4, "role": "closing", "skeleton": "takeaway-ledger", "density": "balanced", "lower_fill": "takeaway-stack"},
            ],
            "html_required": True,
            "png_required": True,
        },
    }


def load_template_cards() -> list[dict[str, str]]:
    skill_root = SCRIPT_DIR.parent
    template = (skill_root / "assets" / "xhs-card-template.html").read_text(encoding="utf-8")
    template = template.replace("律师姓名", "张明律师").replace("专业标签", "企业合规")
    cards = parse_cards(template)
    assert [card["role"] for card in cards] == ["cover", "context", "ledger", "closing"]
    return cards


def run_positive() -> int:
    cards = load_template_cards()
    template = (SCRIPT_DIR.parent / "assets" / "xhs-card-template.html").read_text(encoding="utf-8")
    validate_card_html(template)
    validate_visible_text_escapes(template)
    assert PNG_SCALE == 2
    profile_3_4 = validate_handoff(approved_manifest("3:4"), cards)
    profile_9_16 = validate_handoff(approved_manifest("9:16"), cards)
    validate_publisher_profile(approved_manifest("3:4"), cards)
    assert (profile_3_4["width"], profile_3_4["height"]) == (1080, 1440)
    assert (profile_9_16["width"], profile_9_16["height"]) == (1080, 1920)
    print("CARD_CONTRACT_POSITIVE_VERIFIED")
    return 0


def run_handoff_mismatch_fault() -> int:
    cards = load_template_cards()
    mismatch = approved_manifest()
    mismatch["render_handoff"]["card_count"] = 5
    try:
        validate_handoff(mismatch, cards)
    except DeliveryError as exc:
        print(f"CARD_CONTRACT_FAULT_BLOCKED handoff_mismatch: {exc}")
        return 3
    print("CARD_CONTRACT_FAULT_ESCAPED handoff_mismatch", file=sys.stderr)
    return 1


def run_needs_review_fault() -> int:
    needs_review = approved_manifest()
    needs_review["status"] = "needs_review"
    needs_review["render_handoff"]["ready"] = False
    with tempfile.TemporaryDirectory(prefix="lawyer-card-contract-") as temp_dir:
        manifest_path = Path(temp_dir) / "manifest.json"
        manifest_path.write_text(json.dumps(needs_review), encoding="utf-8")
        try:
            load_manifest(manifest_path)
        except DeliveryError as exc:
            print(f"CARD_CONTRACT_FAULT_BLOCKED needs_review: {exc}")
            return 3
    print("CARD_CONTRACT_FAULT_ESCAPED needs_review", file=sys.stderr)
    return 1


def run_landscape_ratio_fault() -> int:
    cards = load_template_cards()
    try:
        validate_handoff(approved_manifest("16:9"), cards)
    except DeliveryError as exc:
        print(f"CARD_CONTRACT_FAULT_BLOCKED landscape_ratio: {exc}")
        return 3
    print("CARD_CONTRACT_FAULT_ESCAPED landscape_ratio", file=sys.stderr)
    return 1


def run_layout_mismatch_fault() -> int:
    cards = load_template_cards()
    mismatch = approved_manifest()
    mismatch["render_handoff"]["layout_plan"][1]["skeleton"] = "tall-ledger"
    try:
        validate_handoff(mismatch, cards)
    except DeliveryError as exc:
        print(f"CARD_CONTRACT_FAULT_BLOCKED layout_mismatch: {exc}")
        return 3
    print("CARD_CONTRACT_FAULT_ESCAPED layout_mismatch", file=sys.stderr)
    return 1


def run_identity_unapproved_fault() -> int:
    cards = load_template_cards()
    manifest = approved_manifest()
    manifest["approvals"]["publisher_identity_approved"] = False
    try:
        validate_publisher_profile(manifest, cards)
    except DeliveryError as exc:
        print(f"CARD_CONTRACT_FAULT_BLOCKED identity_unapproved: {exc}")
        return 3
    print("CARD_CONTRACT_FAULT_ESCAPED identity_unapproved", file=sys.stderr)
    return 1


def run_identity_drift_fault() -> int:
    cards = load_template_cards()
    cards[2]["publisher_tag"] = "争议解决"
    try:
        validate_publisher_profile(approved_manifest(), cards)
    except DeliveryError as exc:
        print(f"CARD_CONTRACT_FAULT_BLOCKED identity_drift: {exc}")
        return 3
    print("CARD_CONTRACT_FAULT_ESCAPED identity_drift", file=sys.stderr)
    return 1


def run_identity_placeholder_fault() -> int:
    cards = load_template_cards()
    manifest = approved_manifest()
    manifest["publisher_profile"]["display_name"] = "某某律师"
    for card in cards:
        card["publisher_name"] = "某某律师"
    try:
        validate_publisher_profile(manifest, cards)
    except DeliveryError as exc:
        print(f"CARD_CONTRACT_FAULT_BLOCKED identity_placeholder: {exc}")
        return 3
    print("CARD_CONTRACT_FAULT_ESCAPED identity_placeholder", file=sys.stderr)
    return 1


def run_identity_contact_fault() -> int:
    cards = load_template_cards()
    manifest = approved_manifest()
    manifest["publisher_profile"]["professional_tag"] = "企业合规 微信abc123"
    for card in cards:
        card["publisher_tag"] = "企业合规 微信abc123"
    try:
        validate_publisher_profile(manifest, cards)
    except DeliveryError as exc:
        print(f"CARD_CONTRACT_FAULT_BLOCKED identity_contact: {exc}")
        return 3
    print("CARD_CONTRACT_FAULT_ESCAPED identity_contact", file=sys.stderr)
    return 1


def run_literal_newline_fault() -> int:
    try:
        validate_visible_text_escapes("<html><body><h1>第一行\\n第二行</h1></body></html>")
    except DeliveryError as exc:
        print(f"CARD_CONTRACT_FAULT_BLOCKED literal_newline: {exc}")
        return 3
    print("CARD_CONTRACT_FAULT_ESCAPED literal_newline", file=sys.stderr)
    return 1


def run_all() -> int:
    cards = load_template_cards()
    approved = approved_manifest()
    validate_handoff(approved, cards)
    validate_publisher_profile(approved, cards)

    mismatch = json.loads(json.dumps(approved))
    mismatch["render_handoff"]["card_count"] = 5
    expect_blocked(lambda: validate_handoff(mismatch, cards), "handoff 页数漂移")
    expect_blocked(
        lambda: validate_handoff(approved_manifest("16:9"), cards),
        "把横屏 16:9 误写为竖屏比例",
    )
    layout_mismatch = approved_manifest()
    layout_mismatch["render_handoff"]["layout_plan"][1]["density"] = "balanced"
    expect_blocked(lambda: validate_handoff(layout_mismatch, cards), "布局计划与 HTML 漂移")
    identity_unapproved = approved_manifest()
    identity_unapproved["approvals"]["publisher_identity_approved"] = False
    expect_blocked(
        lambda: validate_publisher_profile(identity_unapproved, cards),
        "对外身份未经律师批准",
    )
    identity_drift = approved_manifest()
    drifted_cards = json.loads(json.dumps(cards))
    drifted_cards[0]["publisher_name"] = "其他律师"
    expect_blocked(
        lambda: validate_publisher_profile(identity_drift, drifted_cards),
        "HTML 逐页身份与 manifest 漂移",
    )
    identity_placeholder = approved_manifest()
    identity_placeholder["publisher_profile"]["professional_tag"] = "专业标签"
    expect_blocked(
        lambda: validate_publisher_profile(identity_placeholder, cards),
        "发布身份仍为占位符",
    )
    identity_contact = approved_manifest()
    identity_contact["publisher_profile"]["display_name"] = "张明律师" + "138" + "00138000"
    expect_blocked(
        lambda: validate_publisher_profile(identity_contact, cards),
        "发布身份混入联系方式",
    )
    expect_blocked(
        lambda: validate_visible_text_escapes("<p>第一行\\n第二行</p>"),
        "HTML 正文残留字面换行转义符",
    )
    assert PNG_SCALE == 2

    with tempfile.TemporaryDirectory(prefix="lawyer-card-contract-") as temp_dir:
        manifest_path = Path(temp_dir) / "manifest.json"
        needs_review = json.loads(json.dumps(approved))
        needs_review["status"] = "needs_review"
        needs_review["render_handoff"]["ready"] = False
        manifest_path.write_text(json.dumps(needs_review), encoding="utf-8")
        expect_blocked(lambda: load_manifest(manifest_path), "未经律师母版复核")

    print("CARD_CONTRACT_SELF_TEST_VERIFIED")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case",
        choices=(
            "all",
            "positive",
            "handoff-mismatch",
            "needs-review",
            "landscape-ratio",
            "layout-mismatch",
            "identity-unapproved",
            "identity-drift",
            "identity-placeholder",
            "identity-contact",
            "literal-newline",
        ),
        default="all",
    )
    args = parser.parse_args()
    handlers = {
        "all": run_all,
        "positive": run_positive,
        "handoff-mismatch": run_handoff_mismatch_fault,
        "needs-review": run_needs_review_fault,
        "landscape-ratio": run_landscape_ratio_fault,
        "layout-mismatch": run_layout_mismatch_fault,
        "identity-unapproved": run_identity_unapproved_fault,
        "identity-drift": run_identity_drift_fault,
        "identity-placeholder": run_identity_placeholder_fault,
        "identity-contact": run_identity_contact_fault,
        "literal-newline": run_literal_newline_fault,
    }
    return handlers[args.case]()


if __name__ == "__main__":
    raise SystemExit(main())
