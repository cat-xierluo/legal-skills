#!/usr/bin/env python3
"""把规范多卡 HTML 导出为面向普通用户的静态卡片交付包。"""

from __future__ import annotations

import argparse
import hashlib
import html as html_lib
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

from html_safety import HtmlSafetyError, validate_card_html
from card_evidence import REQUIRED_FILES, evidence_errors


CANVASES = {
    "3:4": {"width": 1080, "height": 1440, "ratio": "3:4"},
    "9:16": {"width": 1080, "height": 1920, "ratio": "9:16"},
}
PNG_SCALE = 2
ALLOWED_ROLES = {
    "cover", "context", "ledger", "workflow", "comparison",
    "evidence", "quote", "closing",
}
SKELETON_ROLES = {
    "accent-cover": {"cover"},
    "editorial-hybrid": {"context", "comparison"},
    "tall-ledger": {"ledger"},
    "vertical-pipeline": {"workflow"},
    "split-comparison": {"comparison"},
    "evidence-feature": {"evidence"},
    "pull-quote": {"quote"},
    "takeaway-ledger": {"closing"},
}
ALLOWED_DENSITIES = {"big-character", "balanced", "saturated", "layered"}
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


class DeliveryError(RuntimeError):
    pass


def visible_text(source: str) -> str:
    source = re.sub(r"<!--.*?-->", " ", source, flags=re.S)
    source = re.sub(r"<(script|style)\b.*?</\1>", " ", source, flags=re.I | re.S)
    source = re.sub(r"<[^>]+>", " ", source)
    return html_lib.unescape(re.sub(r"\s+", " ", source))


def validate_visible_text_escapes(source: str) -> None:
    if r"\n" in visible_text(source):
        raise DeliveryError("HTML 正文含字面 \\n 转义符；多行标题请使用 <br>。")


def tag_attribute(tag: str, name: str) -> str | None:
    match = re.search(rf"\b{re.escape(name)}=[\"']([^\"']*)[\"']", tag, flags=re.I)
    if not match:
        return None
    return html_lib.unescape(match.group(1)).strip()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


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


def parse_cards(html_text: str) -> list[dict[str, object]]:
    tags = re.findall(r"<(?:section|article|div)\b[^>]*>", html_text, flags=re.I)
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
            raise DeliveryError(
                "每张 .vc-card 都必须包含 data-vc-card、data-vc-role、"
                "data-vc-skeleton、data-vc-density、data-vc-publisher-name "
                "和 data-vc-publisher-tag。"
            )
        cards.append({
            "index": int(index_match.group(1)),
            "role": role_match.group(1),
            "skeleton": skeleton_match.group(1),
            "density": density_match.group(1),
            "publisher_name": publisher_name,
            "publisher_tag": publisher_tag,
        })

    if not 4 <= len(cards) <= 10:
        raise DeliveryError(f"小红书卡组应为 4–10 页，当前识别到 {len(cards)} 页。")
    expected = list(range(1, len(cards) + 1))
    actual = [int(card["index"]) for card in cards]
    if actual != expected:
        raise DeliveryError(f"data-vc-card 必须从 1 连续递增，当前为 {actual}。")
    roles = [str(card["role"]) for card in cards]
    unknown = sorted(set(roles) - ALLOWED_ROLES)
    if unknown:
        raise DeliveryError(f"存在未支持的页面角色：{', '.join(unknown)}。")
    if roles[0] != "cover" or roles[-1] != "closing":
        raise DeliveryError("第 1 页必须是 cover，最后一页必须是 closing。")
    if len(roles[1:-1]) < 2:
        raise DeliveryError("卡组至少需要两个内容页。")
    for card in cards:
        role = str(card["role"])
        skeleton = str(card["skeleton"])
        density = str(card["density"])
        if skeleton not in SKELETON_ROLES:
            raise DeliveryError(f"存在未支持的页面骨架：{skeleton}。")
        if role not in SKELETON_ROLES[skeleton]:
            raise DeliveryError(f"页面角色 {role} 不能使用骨架 {skeleton}。")
        if density not in ALLOWED_DENSITIES:
            raise DeliveryError(f"存在未支持的密度策略：{density}。")
    return cards


def safe_topic(value: str) -> str:
    value = re.sub(r"[\\/:*?\"<>|\x00-\x1f]", "-", value.strip())
    value = re.sub(r"\s+", "-", value)
    value = re.sub(r"-+", "-", value).strip("-.")
    return (value or "未命名主题")[:48]


def ensure_outside_skill(path: Path) -> None:
    skill_root = Path(__file__).resolve().parent.parent
    try:
        path.resolve().relative_to(skill_root)
    except ValueError:
        return
    raise DeliveryError("输出目录不能位于 Skill 安装目录中，请改用项目目录或桌面。")


def resolve_task_dir(args: argparse.Namespace) -> Path:
    if args.output_dir:
        task_dir = Path(args.output_dir).expanduser().resolve()
    else:
        if args.project_dir:
            project_dir = Path(args.project_dir).expanduser().resolve()
            if not project_dir.is_dir():
                raise DeliveryError(f"项目目录不存在：{project_dir}")
            base = project_dir / "律师IP内容产出"
        else:
            desktop = Path.home() / "Desktop"
            if not desktop.is_dir():
                raise DeliveryError("未找到桌面目录，请显式提供 --output-dir。")
            base = desktop / "律师IP内容产出"
        stamp = datetime.now().strftime("%Y%m%d-%H%M")
        task_dir = (base / f"{stamp}-{safe_topic(args.topic)}").resolve()

    ensure_outside_skill(task_dir)
    if task_dir.exists() and any(task_dir.iterdir()):
        raise DeliveryError(f"为避免覆盖已有文件，目标目录必须为空：{task_dir}")
    return task_dir


def load_manifest(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DeliveryError(f"找不到 manifest：{path}") from exc
    except json.JSONDecodeError as exc:
        raise DeliveryError(f"manifest 不是合法 JSON：{exc}") from exc
    if not isinstance(payload, dict):
        raise DeliveryError("manifest 必须是 JSON 对象。")
    status = payload.get("status")
    if not isinstance(status, str):
        raise DeliveryError("manifest.status 必须是字符串。")
    if status not in {"master_approved", "publish_approved"}:
        raise DeliveryError(
            f"manifest.status 当前为 {status!r}；正式 PNG 仅接受 master_approved 或 publish_approved。"
        )
    approvals = payload.get("approvals")
    handoff = payload.get("render_handoff")
    if not isinstance(approvals, dict) or not isinstance(handoff, dict):
        raise DeliveryError("manifest.approvals 与 render_handoff 必须是对象。")
    if approvals.get("master_approved") is not True:
        raise DeliveryError("manifest.approvals.master_approved 不是 true；请先完成律师母版复核。")
    if handoff.get("ready") is not True:
        raise DeliveryError("manifest.render_handoff.ready 不是 true；请先由 Draft 准备视觉交接。")
    return payload


def validate_publisher_profile(
    manifest: dict,
    cards: list[dict[str, object]],
) -> dict[str, str]:
    raw = manifest.get("publisher_profile")
    if not isinstance(raw, dict):
        raise DeliveryError("manifest 缺少 publisher_profile 发布身份档案。")
    display_name = raw.get("display_name")
    professional_tag = raw.get("professional_tag")
    share_scope = raw.get("share_scope")
    for label, value in (("display_name", display_name), ("professional_tag", professional_tag)):
        if not isinstance(value, str) or not value.strip():
            raise DeliveryError(f"publisher_profile.{label} 必须是非空字符串。")
        if value != value.strip() or re.search(r"\s{2,}", value):
            raise DeliveryError(f"publisher_profile.{label} 含首尾或连续多余空白，请先由上游确认。")
        if re.search(r"[\x00-\x1f<>]", value):
            raise DeliveryError(f"publisher_profile.{label} 含控制字符或 HTML 边界字符。")
        if not 2 <= len(value) <= 24:
            raise DeliveryError(f"publisher_profile.{label} 必须为 2–24 个字符。")
        if PLACEHOLDER_IDENTITY.fullmatch(value):
            raise DeliveryError(f"publisher_profile.{label} 仍是占位符，不得正式渲染。")
    if share_scope not in {"external", "internal"}:
        raise DeliveryError("publisher_profile.share_scope 只接受 external 或 internal。")
    if CONTACT_IN_TAG.search(str(display_name)) or CONTACT_IN_TAG.search(str(professional_tag)):
        raise DeliveryError("publisher_profile 不得包含电话、微信、网址或账号信息。")
    if ABSOLUTE_CLAIM_IN_TAG.search(str(professional_tag)):
        raise DeliveryError("professional_tag 不得包含绝对化宣传或结果承诺。")
    approvals = manifest.get("approvals")
    if share_scope == "external" and (
        not isinstance(approvals, dict)
        or approvals.get("publisher_identity_approved") is not True
    ):
        raise DeliveryError(
            "对外稿 manifest.approvals.publisher_identity_approved 不是 true；"
            "请先由律师确认姓名与专业标签。"
        )
    for card in cards:
        index = card["index"]
        if card.get("publisher_name") != display_name:
            raise DeliveryError(f"第 {index} 页 data-vc-publisher-name 与 manifest 不一致。")
        if card.get("publisher_tag") != professional_tag:
            raise DeliveryError(f"第 {index} 页 data-vc-publisher-tag 与 manifest 不一致。")
    return {
        "display_name": str(display_name),
        "professional_tag": str(professional_tag),
        "share_scope": str(share_scope),
    }


def resolve_canvas(manifest: dict, requested_ratio: str | None = None) -> dict[str, object]:
    handoff = manifest.get("render_handoff") or {}
    canvas = handoff.get("canvas") or {}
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
    if ratio == "16:9":
        raise DeliveryError("16:9 是横屏比例；竖屏长卡请在 render_handoff 中使用 9:16。")
    if ratio not in CANVASES:
        raise DeliveryError("render_handoff.canvas 只支持 3:4 或 9:16 两种竖屏比例。")
    if requested_ratio and requested_ratio != ratio:
        raise DeliveryError(
            f"--ratio={requested_ratio} 与 render_handoff.canvas.ratio={ratio} 不一致。"
        )
    profile = CANVASES[str(ratio)]
    if canvas.get("width") != profile["width"] or canvas.get("height") != profile["height"]:
        raise DeliveryError(
            f"{ratio} 画布必须是 {profile['width']}×{profile['height']}。"
        )
    return dict(profile)


def validate_handoff(
    manifest: dict,
    cards: list[dict[str, object]],
    requested_ratio: str | None = None,
) -> dict[str, object]:
    handoff = manifest.get("render_handoff") or {}
    profile = resolve_canvas(manifest, requested_ratio)
    roles = [str(card["role"]) for card in cards]
    if handoff.get("card_count") != len(cards):
        raise DeliveryError("render_handoff.card_count 与 HTML 页数不一致。")
    if handoff.get("roles") != roles:
        raise DeliveryError("render_handoff.roles 与 HTML 页面角色或顺序不一致。")
    if handoff.get("html_required") is not True or handoff.get("png_required") is not True:
        raise DeliveryError("render_handoff 必须明确 html_required=true 且 png_required=true。")
    layout_plan = handoff.get("layout_plan")
    if not isinstance(layout_plan, list) or len(layout_plan) != len(cards):
        raise DeliveryError("render_handoff.layout_plan 必须逐页提交且与 HTML 页数一致。")
    normalized_plan: list[dict[str, object]] = []
    for position, entry in enumerate(layout_plan, start=1):
        if not isinstance(entry, dict):
            raise DeliveryError(f"layout_plan 第 {position} 项必须是对象。")
        normalized = {
            "index": entry.get("index"),
            "role": entry.get("role"),
            "skeleton": entry.get("skeleton"),
            "density": entry.get("density"),
            "lower_fill": entry.get("lower_fill"),
        }
        if normalized["lower_fill"] not in ALLOWED_LOWER_FILLS:
            raise DeliveryError(f"layout_plan 第 {position} 页 lower_fill 不受支持。")
        card = cards[position - 1]
        if any(normalized[key] != card[key] for key in ("index", "role", "skeleton", "density")):
            raise DeliveryError(f"layout_plan 第 {position} 页与 HTML 的页码、角色、骨架或密度不一致。")
        normalized_plan.append(normalized)
    skeletons = [str(item["skeleton"]) for item in normalized_plan]
    if len(set(skeletons)) < min(3, len(skeletons)):
        raise DeliveryError("4–10 页卡组至少需要 3 种不同页面骨架。")
    if any(current == previous for previous, current in zip(skeletons, skeletons[1:])):
        raise DeliveryError("同一页面骨架不得连续出现。")
    if any(skeletons.count(item) > 2 for item in set(skeletons)):
        raise DeliveryError("同一页面骨架在整套中最多使用两次。")
    return profile


def set_default_ratio(html_text: str, ratio: str) -> str:
    html_match = re.search(r"<html\b[^>]*>", html_text, flags=re.I)
    if not html_match:
        raise DeliveryError("HTML 缺少根 <html> 标签。")
    tag = html_match.group(0)
    if re.search(r"\bdata-vc-default-ratio=[\"'][^\"']*[\"']", tag, flags=re.I):
        updated = re.sub(
            r"\bdata-vc-default-ratio=[\"'][^\"']*[\"']",
            f'data-vc-default-ratio="{ratio}"',
            tag,
            count=1,
            flags=re.I,
        )
    else:
        updated = tag[:-1] + f' data-vc-default-ratio="{ratio}">'
    return html_text[: html_match.start()] + updated + html_text[html_match.end() :]


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def export_png(
    browser: Path,
    html_path: Path,
    output: Path,
    index: int,
    wait_ms: int,
    profile: dict[str, object],
    png_scale: int = PNG_SCALE,
) -> None:
    query = urlencode({"vc-card": index, "vc-ratio": profile["ratio"]})
    url = f"{html_path.as_uri()}?{query}"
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
        "--password-store=basic",
        "--use-mock-keychain",
        "--run-all-compositor-stages-before-draw",
        f"--virtual-time-budget={wait_ms}",
        f"--force-device-scale-factor={png_scale}",
        f"--window-size={profile['width']},{profile['height']}",
        f"--screenshot={output}",
        url,
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=45, check=False)
    if result.returncode != 0 or not output.is_file():
        detail = (result.stderr or result.stdout or "未知浏览器错误").strip().splitlines()[-1]
        raise DeliveryError(f"第 {index} 页 PNG 导出失败：{detail}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="导出律师内容静态卡片交付包。")
    parser.add_argument("--html", required=True, help="规范多卡 HTML 的绝对或相对路径")
    parser.add_argument("--manifest", required=True, help="已审核卡片_manifest.json")
    parser.add_argument("--topic", required=True, help="用于任务目录名的主题")
    parser.add_argument("--project-dir", help="当前项目目录；提供时优先输出到项目内")
    parser.add_argument("--output-dir", help="显式指定本次任务目录，优先级最高")
    parser.add_argument(
        "--ratio",
        choices=tuple(CANVASES),
        help="显式确认竖屏比例；支持 3:4 或 9:16，且必须与 manifest 一致",
    )
    parser.add_argument("--supporting", action="append", default=[], help="复制到审核目录的支持文件，可重复")
    parser.add_argument("--chrome-bin", help="显式指定 Chrome/Chromium/Edge 可执行文件")
    parser.add_argument("--wait-ms", type=int, default=1200, help="每页截图等待毫秒数，默认 1200")
    parser.add_argument(
        "--png-scale",
        type=int,
        choices=(1, 2),
        default=PNG_SCALE,
        help="PNG 物理分辨率倍率：2=高清默认，1=旧 1080 基准",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.wait_ms < 0:
            raise DeliveryError("--wait-ms 不能为负数。")
        source_html = Path(args.html).expanduser().resolve()
        source_manifest = Path(args.manifest).expanduser().resolve()
        if not source_html.is_file():
            raise DeliveryError(f"找不到 HTML：{source_html}")
        html_text = source_html.read_text(encoding="utf-8")
        try:
            validate_card_html(html_text)
        except HtmlSafetyError as exc:
            raise DeliveryError(f"HTML 主动内容检查失败：{exc}") from exc
        validate_visible_text_escapes(html_text)
        cards = parse_cards(html_text)
        manifest = load_manifest(source_manifest)
        publisher_profile = validate_publisher_profile(manifest, cards)
        profile = validate_handoff(manifest, cards, args.ratio)
        layout_by_index = {
            int(item["index"]): item
            for item in (manifest.get("render_handoff") or {}).get("layout_plan", [])
        }
        supporting_sources: list[Path] = []
        copied_names: set[str] = set()
        for raw in args.supporting:
            source = Path(raw).expanduser().absolute()
            if not source.is_file():
                raise DeliveryError(f"支持文件不存在：{source}")
            if source.name in copied_names:
                raise DeliveryError(f"支持文件重名，不能安全复制：{source.name}")
            copied_names.add(source.name)
            supporting_sources.append(source)
        evidence_files = {source.name: source for source in supporting_sources}
        issues = evidence_errors(manifest, evidence_files)
        if issues:
            raise DeliveryError("\n".join(issues))
        task_dir = resolve_task_dir(args)

        png_dir = task_dir / "01-可直接发布PNG"
        review_dir = task_dir / "02-卡片文案与审核"
        record_dir = task_dir / "03-生成记录"
        for directory in (png_dir, review_dir, record_dir):
            directory.mkdir(parents=True, exist_ok=True)

        canonical_html = task_dir / "00-整套卡片预览.html"
        canonical_html.write_text(
            set_default_ratio(html_text, str(profile["ratio"])),
            encoding="utf-8",
        )

        for source in supporting_sources:
            shutil.copy2(source, review_dir / source.name)

        # Check the actual copies before invoking any browser.
        issues = evidence_errors(manifest, {name: review_dir / name for name in REQUIRED_FILES})
        if issues:
            raise DeliveryError("\n".join(issues))
        browser = find_browser(args.chrome_bin)
        delivery_manifest = dict(manifest)
        delivery_manifest["render_handoff"] = dict(manifest.get("render_handoff") or {})
        delivery_manifest["render_handoff"]["canvas"] = dict(profile)
        delivery_manifest["rendering"] = {
            "schema_version": 3,
            "master_version": manifest["master_version"],
            "evidence": json.loads(json.dumps(manifest["render_handoff"]["evidence"])),
            "status": "rendered_needs_verification",
            "canvas": profile,
            "png_scale": args.png_scale,
            "publisher_profile": publisher_profile,
            "html": {
                "path": "00-整套卡片预览.html",
                "sha256": sha256_file(canonical_html),
            },
            "cards": [],
            "browser": str(browser) if browser else None,
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        manifest_path = record_dir / "卡片_manifest.json"
        write_json(manifest_path, delivery_manifest)

        if browser is None:
            delivery_manifest["rendering"]["status"] = "rendering_failed"
            delivery_manifest["rendering"]["error"] = "未找到 Chrome、Chromium 或 Edge；HTML 已保留，PNG 尚未生成。"
            write_json(manifest_path, delivery_manifest)
            raise DeliveryError("未找到 Chrome、Chromium 或 Edge；HTML 已保留，但尚未生成正式 PNG。")

        try:
            for card in cards:
                index = int(card["index"])
                role = str(card["role"])
                output = png_dir / f"xhs-{index:02d}-{role}.png"
                export_png(
                    browser,
                    canonical_html,
                    output,
                    index,
                    args.wait_ms,
                    profile,
                    args.png_scale,
                )
                delivery_manifest["rendering"]["cards"].append(
                    {
                        "index": index,
                        "role": role,
                        "skeleton": str(card["skeleton"]),
                        "density": str(card["density"]),
                        "publisher_name": str(card["publisher_name"]),
                        "publisher_tag": str(card["publisher_tag"]),
                        "lower_fill": str(layout_by_index[index]["lower_fill"]),
                        "path": f"01-可直接发布PNG/{output.name}",
                        "sha256": sha256_file(output),
                    }
                )
                write_json(manifest_path, delivery_manifest)
        except (DeliveryError, subprocess.TimeoutExpired) as exc:
            message = str(exc) if isinstance(exc, DeliveryError) else "浏览器截图超时"
            delivery_manifest["rendering"]["status"] = "rendering_failed"
            delivery_manifest["rendering"]["error"] = message
            write_json(manifest_path, delivery_manifest)
            raise DeliveryError(message) from exc

        help_text = (
            "使用说明\n\n"
            "1. 先双击“00-整套卡片预览.html”查看整套卡片。\n"
            "2. “01-可直接发布PNG”保存逐页图片。\n"
            "3. PNG 在发布前仍需律师人工确认内容、来源、保密和表达边界。\n"
            "4. 确认每页页眉专业标签和页脚律师姓名属于本次发布主体。\n"
            "5. 修改 HTML、母版或发布身份后，旧 PNG 自动失效，请重新导出并验证。\n"
        )
        (task_dir / "使用说明.txt").write_text(help_text, encoding="utf-8")
        print(f"已生成 HTML 和 {len(cards)} 张 PNG，尚待独立验证：{task_dir}")
        print(json.dumps({"task_dir": str(task_dir), "status": "rendered_needs_verification"}, ensure_ascii=False))
        return 0
    except DeliveryError as exc:
        print(f"导出未完成：{exc}", file=sys.stderr)
        return 3
    except subprocess.TimeoutExpired:
        print("导出未完成：浏览器截图超时，请检查 HTML 是否包含长期运行的脚本。", file=sys.stderr)
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
