#!/usr/bin/env python3
"""独立检查律师内容卡片的真实 HTML、浏览器布局与最终 PNG。"""

from __future__ import annotations

import argparse
import hashlib
import html as html_lib
import json
import re
import shutil
import struct
import subprocess
import sys
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode

from html_safety import validate_card_html
from card_evidence import REQUIRED_FILES, evidence_errors


CANVASES = {
    "3:4": {"width": 1080, "height": 1440, "ratio": "3:4"},
    "9:16": {"width": 1080, "height": 1920, "ratio": "9:16"},
}
# 发布画面可见文字的禁止模式：内部编号/绝对路径/完整 URL 之外，
# 另含站外引流检测（微信号/手机号/扫码/公众号引导）——小红书对发布图站外引流限流。
FORBIDDEN_TEXT_PATTERNS = {
    "内部主张编号": r"\bC-\d{3,}\b",
    "内部决策/任务编号": r"\b(?:DEC|TASK|H)[-‑]?\d{2,}\b",
    "macOS 绝对路径": r"/Users/[^\s<]+",
    "Linux 绝对路径": r"/(?:home|root)/[^\s<]+",
    "完整 URL": r"https?://[^\s<]+",
    "微信号": r"(?:微信|weixin|wx|vx|威信)[号:：\s]*[a-zA-Z][a-zA-Z0-9_-]{5,}",
    "手机号": r"(?<!\d)1[3-9]\d{9}(?!\d)",
    "站外引流提示": r"(?:扫码|二维码|关注公众号|添加微信|加微信|私信回复|领取资料|资料包)",
}
LITERAL_NEWLINE_PATTERN = r"\\n"
ALLOWED_LOWER_FILLS = {
    "bottom-judgment", "feature-stack", "tall-ledger",
    "caption-band", "takeaway-stack", "source-cta",
}
PLACEHOLDER_IDENTITY = re.compile(
    r"^(?:律师姓名|姓名|某某律师|XX律师|xx律师|示例律师|待补充|你的名字|Your Name|专业标签|标签)$",
    flags=re.I,
)
CONTACT_IN_TAG = re.compile(
    r"(?:https?://|www\.|1[3-9]\d{9}|微信|wechat|\bvx\b|公众号[:：]|@[^\s]+)",
    flags=re.I,
)
ABSOLUTE_CLAIM_IN_TAG = re.compile(
    r"(?:全国第一|行业第一|最专业|最好|顶级|必胜|包赢|胜诉专家|100[%％])",
    flags=re.I,
)


def tag_attribute(tag: str, name: str) -> str | None:
    match = re.search(rf"\b{re.escape(name)}=[\"']([^\"']*)[\"']", tag, flags=re.I)
    if not match:
        return None
    return html_lib.unescape(match.group(1)).strip()


def parse_html_cards(source: str) -> list[dict[str, object]]:
    tags = re.findall(r"<(?:section|article|div)\b[^>]*>", source, flags=re.I)
    cards = []
    for tag in tags:
        class_match = re.search(r"\bclass=[\"']([^\"']*)[\"']", tag, flags=re.I)
        if not class_match or "vc-card" not in class_match.group(1).split():
            continue
        index_match = re.search(r"\bdata-vc-card=[\"'](\d+)[\"']", tag, flags=re.I)
        role_match = re.search(r"\bdata-vc-role=[\"']([a-z-]+)[\"']", tag, flags=re.I)
        skeleton_match = re.search(r"\bdata-vc-skeleton=[\"']([a-z-]+)[\"']", tag, flags=re.I)
        density_match = re.search(r"\bdata-vc-density=[\"']([a-z-]+)[\"']", tag, flags=re.I)
        publisher_name = tag_attribute(tag, "data-vc-publisher-name")
        publisher_tag = tag_attribute(tag, "data-vc-publisher-tag")
        if (
            not index_match
            or not role_match
            or not skeleton_match
            or not density_match
            or publisher_name is None
            or publisher_tag is None
        ):
            raise ValueError("HTML 中存在缺少页码、角色、骨架、密度策略或发布身份的 .vc-card。")
        cards.append({
            "index": int(index_match.group(1)),
            "role": role_match.group(1),
            "skeleton": skeleton_match.group(1),
            "density": density_match.group(1),
            "publisher_name": publisher_name,
            "publisher_tag": publisher_tag,
        })
    return cards


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def approval_errors(manifest: dict) -> list[str]:
    """Recheck current approval signals; truthy strings are not approvals."""
    errors = []
    status = manifest.get("status")
    if not isinstance(status, str) or status not in {"master_approved", "publish_approved"}:
        errors.append("manifest.status 必须为 master_approved 或 publish_approved。")
    approvals = manifest.get("approvals")
    handoff = manifest.get("render_handoff")
    if not isinstance(approvals, dict):
        errors.append("manifest.approvals 必须是对象。")
    elif approvals.get("master_approved") is not True:
        errors.append("manifest.approvals.master_approved 必须为 true。")
    if not isinstance(handoff, dict):
        errors.append("manifest.render_handoff 必须是对象。")
    elif handoff.get("ready") is not True:
        errors.append("manifest.render_handoff.ready 必须为 true。")
    return errors


def find_browser(explicit: str | None = None) -> Path | None:
    candidates = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    candidates.extend(
        Path(item)
        for item in (
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        )
    )
    for candidate in candidates:
        if candidate.is_file() and candidate.stat().st_mode & 0o111:
            return candidate.resolve()
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
        found = shutil.which(name)
        if found:
            return Path(found).resolve()
    return None


def png_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as handle:
        header = handle.read(24)
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError("不是有效 PNG")
    return struct.unpack(">II", header[16:24])


def visible_text(source: str) -> str:
    source = re.sub(r"<!--.*?-->", " ", source, flags=re.S)
    source = re.sub(r"<(script|style)\b.*?</\1>", " ", source, flags=re.I | re.S)
    source = re.sub(r"<[^>]+>", " ", source)
    return html_lib.unescape(re.sub(r"\s+", " ", source))


class _ReferralText(HTMLParser):
    """仅为固定引流短语合并行内文字，保留段落、卡片和表格单元格边界。"""

    inline = {"span", "strong", "b", "em", "i", "u", "s", "small", "sub", "sup",
              "mark", "abbr", "bdi", "cite", "q", "a", "code", "br", "wbr"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag not in self.inline:
            self.parts.append("\n")
        if tag in {"script", "style"}:
            self.hidden = True

    def handle_endtag(self, tag):
        if tag not in self.inline:
            self.parts.append("\n")
        if tag in {"script", "style"}:
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(re.sub(r"\s+", "", data))


def forbidden_text_labels(source: str) -> list[str]:
    text = visible_text(source)
    labels = [label for label, pattern in FORBIDDEN_TEXT_PATTERNS.items()
              if re.search(pattern, text, flags=re.I)]
    label = "站外引流提示"
    if label not in labels:
        parser = _ReferralText()
        parser.feed(source)
        parser.close()
        if re.search(FORBIDDEN_TEXT_PATTERNS[label], "".join(parser.parts)):
            labels.append(label)
    return labels


def resolve_canvas(rendering: dict) -> dict[str, object]:
    canvas = rendering.get("canvas") or {}
    ratio = canvas.get("ratio")
    if not ratio:
        ratio = next(
            (
                name
                for name, profile in CANVASES.items()
                if canvas.get("width") == profile["width"]
                and canvas.get("height") == profile["height"]
            ),
            None,
        )
    if ratio not in CANVASES:
        raise ValueError("rendering.canvas 只支持 3:4 或 9:16 两种竖屏比例。")
    profile = CANVASES[str(ratio)]
    if canvas.get("width") != profile["width"] or canvas.get("height") != profile["height"]:
        raise ValueError(f"{ratio} 画布必须是 {profile['width']}×{profile['height']}。")
    return dict(profile)


def dump_dom(
    browser: Path,
    html_path: Path,
    index: int,
    profile: dict[str, object],
) -> str:
    query = urlencode({"vc-card": index, "vc-ratio": profile["ratio"]})
    command = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-sync",
        "--disable-background-networking",
        "--disable-component-update",
        "--disable-default-apps",
        "--host-resolver-rules=MAP * ~NOTFOUND",
        "--proxy-server=http://127.0.0.1:9",
        "--proxy-bypass-list=<-loopback>",
        "--disable-breakpad",
        "--disable-crash-reporter",
        "--password-store=basic",
        "--use-mock-keychain",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=1600",
        "--force-device-scale-factor=1",
        f"--window-size={profile['width']},{profile['height']}",
        "--dump-dom",
        f"{html_path.as_uri()}?{query}",
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=45, check=False)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "未知浏览器错误").strip().splitlines()[-1]
        raise RuntimeError(detail)
    return result.stdout


def parse_audit(dom: str) -> dict:
    match = re.search(
        r"<script\b[^>]*id=[\"']vc-audit-result[\"'][^>]*>(.*?)</script>",
        dom,
        flags=re.I | re.S,
    )
    if not match or not match.group(1).strip():
        raise ValueError("HTML 没有产生 vc-audit-result；请保留模板内置审计脚本。")
    return json.loads(html_lib.unescape(match.group(1).strip()))


def write_report(path: Path, passed: bool, checks: list[str], errors: list[str]) -> None:
    lines = [
        "# 视觉质检报告",
        "",
        f"- 生成时间：{datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"- 机械检查结论：{'通过' if passed else '未通过'}",
        "- 人工结论：待律师确认法律内容、整体审美、图片版权和发布效果",
        "",
        "## 已执行检查",
        "",
    ]
    lines.extend(f"- {item}" for item in checks)
    lines.extend(["", "## 阻塞项", ""])
    lines.extend(["- 无"] if not errors else [f"- {item}" for item in errors])
    lines.extend(["", "> 机械检查通过不等于已经批准发布。", ""])
    path.write_text("\n".join(lines), encoding="utf-8")


def open_folder(path: Path) -> None:
    if sys.platform == "darwin" and shutil.which("open"):
        subprocess.Popen(["open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="独立验证律师内容静态卡片交付包。")
    parser.add_argument("task_dir", help="export_card_delivery.py 生成的任务目录")
    parser.add_argument("--chrome-bin", help="显式指定 Chrome/Chromium/Edge 可执行文件")
    parser.add_argument("--no-open", action="store_true", help="验证成功后不自动打开目录")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    task_dir = Path(args.task_dir).expanduser().resolve()
    html_path = task_dir / "00-整套卡片预览.html"
    manifest_path = task_dir / "03-生成记录" / "卡片_manifest.json"
    report_path = task_dir / "03-生成记录" / "视觉质检报告.md"
    checks: list[str] = []
    errors: list[str] = []

    try:
        if not task_dir.is_dir():
            raise ValueError(f"任务目录不存在：{task_dir}")
        if not html_path.is_file():
            raise ValueError("缺少 00-整套卡片预览.html。")
        if not manifest_path.is_file():
            raise ValueError("缺少 03-生成记录/卡片_manifest.json。")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("manifest 必须是 JSON 对象。")
        errors.extend(approval_errors(manifest))
        rendering = manifest.get("rendering") or {}
        review_dir = task_dir / "02-卡片文案与审核"
        issues = evidence_errors(manifest, {name: review_dir / name for name in REQUIRED_FILES})
        errors.extend(issues)
        handoff_evidence = (manifest.get("render_handoff") or {}).get("evidence") if isinstance(manifest.get("render_handoff"), dict) else None
        if rendering.get("master_version") != manifest.get("master_version"):
            errors.append("rendering.master_version 与当前母版版本不一致。")
        if not isinstance(handoff_evidence, dict) or rendering.get("evidence") != handoff_evidence:
            errors.append("rendering.evidence 与当前交接证据不一致。")
        if not issues and rendering.get("evidence") == handoff_evidence:
            checks.append("三项本地支持材料及版本、内容摘要与渲染快照一致")
        profile = resolve_canvas(rendering)
        raw_png_scale = rendering.get("png_scale", 1)
        try:
            png_scale = int(raw_png_scale)
        except (TypeError, ValueError):
            errors.append(f"rendering.png_scale 非法：{raw_png_scale!r}（只支持 1 或 2）。")
            png_scale = 1
        if png_scale not in (1, 2):
            errors.append(f"rendering.png_scale 非法：{png_scale}（只支持 1 或 2）。")
            png_scale = 1
        expected_png = (profile["width"] * png_scale, profile["height"] * png_scale)
        cards = rendering.get("cards") or []
        if not cards:
            errors.append("manifest 没有卡片记录。")
        expected_html_hash = (rendering.get("html") or {}).get("sha256")
        actual_html_hash = sha256_file(html_path)
        if expected_html_hash != actual_html_hash:
            errors.append("HTML 已变化或 manifest 陈旧，请重新导出。")
        else:
            checks.append("HTML 哈希与当前 manifest 一致")

        source = html_path.read_text(encoding="utf-8")
        validate_card_html(source)
        ratio_match = re.search(
            r"<html\b[^>]*\bdata-vc-default-ratio=[\"']([^\"']+)[\"']",
            source,
            flags=re.I,
        )
        if not ratio_match or ratio_match.group(1) != profile["ratio"]:
            errors.append("HTML 默认预览比例与 rendering.canvas 不一致。")
        else:
            checks.append(f"HTML 默认预览比例为 {profile['ratio']}")
        html_cards = parse_html_cards(source)
        manifest_cards = [{
            "index": int(card.get("index", 0)),
            "role": str(card.get("role", "")),
            "skeleton": str(card.get("skeleton", "")),
            "density": str(card.get("density", "")),
            "publisher_name": str(card.get("publisher_name", "")),
            "publisher_tag": str(card.get("publisher_tag", "")),
        } for card in cards]
        if html_cards != manifest_cards:
            errors.append("HTML 的页数、页码、角色、骨架、密度或发布身份与 manifest 不一致。")
        else:
            checks.append("HTML 页码、角色、骨架、密度和发布身份与 manifest 一致")

        publisher_profile = manifest.get("publisher_profile") or {}
        rendering_profile = rendering.get("publisher_profile") or {}
        expected_name = publisher_profile.get("display_name")
        expected_tag = publisher_profile.get("professional_tag")
        share_scope = publisher_profile.get("share_scope")
        identity_fields_valid = (
            isinstance(expected_name, str)
            and isinstance(expected_tag, str)
            and 2 <= len(expected_name) <= 24
            and 2 <= len(expected_tag) <= 24
            and not re.search(r"[\x00-\x1f<>]", expected_name)
            and not re.search(r"[\x00-\x1f<>]", expected_tag)
            and share_scope in {"external", "internal"}
        )
        if not identity_fields_valid:
            errors.append("publisher_profile 的姓名、专业标签或分享范围无效。")
        elif PLACEHOLDER_IDENTITY.fullmatch(expected_name) or PLACEHOLDER_IDENTITY.fullmatch(expected_tag):
            errors.append("publisher_profile 仍含姓名或专业标签占位符。")
        elif CONTACT_IN_TAG.search(expected_name) or CONTACT_IN_TAG.search(expected_tag):
            errors.append("publisher_profile 含电话、微信、网址或账号信息。")
        elif ABSOLUTE_CLAIM_IN_TAG.search(expected_tag):
            errors.append("professional_tag 含绝对化宣传或结果承诺。")
        elif rendering_profile != publisher_profile:
            errors.append("rendering.publisher_profile 与顶层 publisher_profile 不一致。")
        elif any(
            card.get("publisher_name") != expected_name or card.get("publisher_tag") != expected_tag
            for card in html_cards
        ):
            errors.append("至少一页 HTML 根节点的发布身份与 publisher_profile 不一致。")
        elif share_scope == "external" and (
            not isinstance(manifest.get("approvals"), dict)
            or manifest["approvals"].get("publisher_identity_approved") is not True
        ):
            errors.append("对外稿缺少律师的 publisher_identity_approved=true。")
        else:
            checks.append(f"发布身份为“{expected_name} / {expected_tag}”，且审核信号有效")
        handoff = manifest.get("render_handoff")
        if not isinstance(handoff, dict):
            handoff = {}  # Already recorded as a blocking approval error above.
        canvas = handoff.get("canvas") or {}
        layout_plan = handoff.get("layout_plan") or []
        normalized_plan = [{
            "index": item.get("index"),
            "role": item.get("role"),
            "skeleton": item.get("skeleton"),
            "density": item.get("density"),
        } for item in layout_plan if isinstance(item, dict)]
        html_layout_cards = [{
            "index": card["index"],
            "role": card["role"],
            "skeleton": card["skeleton"],
            "density": card["density"],
        } for card in html_cards]
        if (
            handoff.get("card_count") != len(html_cards)
            or handoff.get("roles") != [str(card["role"]) for card in html_cards]
            or normalized_plan != html_layout_cards
            or any(
                not isinstance(item, dict) or item.get("lower_fill") not in ALLOWED_LOWER_FILLS
                for item in layout_plan
            )
            or canvas.get("ratio") != profile["ratio"]
            or canvas.get("width") != profile["width"]
            or canvas.get("height") != profile["height"]
        ):
            errors.append("render_handoff 的画布、页序或逐页布局计划与最终 HTML 不一致。")
        else:
            checks.append("renderer handoff 与最终 HTML 及逐页布局计划一致")
        text = visible_text(source)
        if re.search(LITERAL_NEWLINE_PATTERN, text):
            errors.append("发布画面可见文字包含字面 \\n 转义符；多行标题应使用 <br>。")
        for label in forbidden_text_labels(source):
            errors.append(f"发布画面可见文字包含{label}。")
        if not any("发布画面可见文字" in item for item in errors):
            checks.append("发布画面未显示内部编号、绝对路径、完整 URL 或站外引流要素")

        png_dir = task_dir / "01-可直接发布PNG"
        actual_pngs = sorted(png_dir.glob("xhs-*.png")) if png_dir.is_dir() else []
        if len(actual_pngs) != len(cards):
            errors.append(f"PNG 数量 {len(actual_pngs)} 与 manifest 页数 {len(cards)} 不一致。")

        expected_names = []
        for card in cards:
            index = int(card.get("index", 0))
            role = str(card.get("role", ""))
            expected_name = f"xhs-{index:02d}-{role}.png"
            expected_names.append(expected_name)
            path = png_dir / expected_name
            if not path.is_file():
                errors.append(f"缺少第 {index} 页 PNG：{expected_name}")
                continue
            try:
                size = png_size(path)
            except ValueError as exc:
                errors.append(f"{expected_name}：{exc}")
                continue
            if size != expected_png:
                errors.append(
                    f"{expected_name} 尺寸为 {size[0]}×{size[1]}，"
                    f"应为 {expected_png[0]}×{expected_png[1]}"
                    f"（逻辑画布 {profile['width']}×{profile['height']} × png_scale {png_scale}）。"
                )
            if path.stat().st_size < 10_000:
                errors.append(f"{expected_name} 文件异常小，可能是空白或导出失败。")
            expected_hash = card.get("sha256")
            if expected_hash != sha256_file(path):
                errors.append(f"{expected_name} 哈希与 manifest 不一致。")
        if [path.name for path in actual_pngs] != expected_names:
            errors.append("PNG 文件名或页序与 manifest 不一致。")
        if not any("PNG" in item or "xhs-" in item for item in errors):
            checks.append(f"{len(cards)} 张 PNG 页序、尺寸、体积和哈希一致")

        browser = find_browser(args.chrome_bin)
        browser_metrics: list[dict] = []
        if browser is None:
            errors.append("找不到 Chrome、Chromium 或 Edge，无法执行真实渲染审计。")
        else:
            for card in cards:
                index = int(card["index"])
                try:
                    audit = parse_audit(dump_dom(browser, html_path, index, profile))
                except (RuntimeError, ValueError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
                    errors.append(f"第 {index} 页浏览器审计失败：{exc}")
                    continue
                if not audit.get("ok"):
                    detail = "；".join(str(item) for item in audit.get("errors", [])) or "未知布局错误"
                    errors.append(f"第 {index} 页布局未通过：{detail}")
                audit_canvas = audit.get("canvas") or {}
                if (
                    audit.get("ratio") != profile["ratio"]
                    or audit_canvas.get("width") != profile["width"]
                    or audit_canvas.get("height") != profile["height"]
                ):
                    errors.append(f"第 {index} 页浏览器审计画布与 manifest 不一致。")
                browser_metrics.extend(audit.get("densityMetrics") or [])
            if not any("浏览器审计" in item or "布局未通过" in item for item in errors):
                active = [float(item.get("activeRatio", 0)) for item in browser_metrics]
                minimum = min(active) if active else 0
                checks.append(
                    "真实浏览器检查未发现越界、溢出、分区重叠、模块层级缺失或连续低填充；"
                    f"最低活跃构图 {minimum:.1%}"
                )
                checks.append("真实浏览器确认每页页眉专业标签与页脚律师姓名可见且一致")

        passed = not errors
        rendering["status"] = "verified_needs_publish_approval" if passed else "verification_failed"
        rendering["verified_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        rendering["verification_errors"] = errors
        manifest["rendering"] = rendering
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        write_report(report_path, passed, checks, errors)

        if not passed:
            print("卡片交付未通过独立验证：", file=sys.stderr)
            for item in errors:
                print(f"- {item}", file=sys.stderr)
            return 3
        if not args.no_open:
            open_folder(task_dir)
        print(f"卡片交付机械检查通过，仍需律师确认后发布：{task_dir}")
        print("CARD_DELIVERY_VERIFIED")
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"验证未完成：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
