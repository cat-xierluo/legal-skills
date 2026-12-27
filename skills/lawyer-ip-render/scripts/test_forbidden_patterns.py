#!/usr/bin/env python3
"""发布画面禁止模式的最小正反例：内部编号/路径/URL 之外的站外引流检测。"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from verify_card_delivery import LITERAL_NEWLINE_PATTERN, forbidden_text_labels  # noqa: E402


def run() -> int:
    failures = 0

    benign = [
        "你的 AI 产品不只归一部规范管",
        "《生成式人工智能服务管理暂行办法》第三条",
        "咨询请通过平台私信功能,本文不构成法律意见",
        "2026 年 8 月 16 日实施",
        "编号 2026-08-16-001 号文",
        "<span>咨询请通过平台</span><strong>私信功能</strong>",
        "<p>请按编号领取</p><p>资料应归档</p>",
        "<p>资料</p><p><bdi>包</bdi></p>",
        "<p>资料</p><p><cite>包</cite></p>",
        "<p><cite>资<bdi>料</bdi></cite></p><p>包</p>",
        "<section>如何领取</section><section>资料清单</section>",
        '<section class="vc-card"><bdi>资料</bdi></section><section class="vc-card"><cite>包</cite></section>',
        "<td>领取</td><td>资料</td>",
        "<td><cite>资料</cite></td><td><bdi>包</bdi></td>",
        "<span>领取，</span>资料待核",
        "<p><cite>资料</cite>，<bdi>包</bdi></p>",
        "<style>/* 领取资料 */</style><script>/* 关注公众号 */</script>",
        "图表编号 2026 <span>08</span> 16",
    ]
    for sample in benign:
        found = forbidden_text_labels(sample)
        if found:
            print(f"[FAIL] 误报: {sample!r} 命中 {found}")
            failures += 1

    leaky = [
        ("内部主张编号", "本案对应 C-012 主张"),
        ("内部决策/任务编号", "详见 DEC-047 的取舍"),
        ("内部决策/任务编号", "TASK-12 已完成"),
        ("macOS 绝对路径", "源文件在 " + "/Us" + "ers/lawyer/docs/合同.docx"),
        ("完整 URL", "详见 https://example.com/a"),
        ("微信号", "加我微信 example123"),
        ("微信号", "vx: lawyer_88"),
        ("手机号", "联系电话 " + "138" + "12345678"),
        ("站外引流提示", "扫码关注公众号领取资料"),
        ("站外引流提示", "添加微信领取合规资料包"),
        ("站外引流提示", "<span>领取</span><b>资料</b>"),
        ("站外引流提示", "<p>资料 <bdi>包</bdi></p>"),
        ("站外引流提示", "<p>资料 <cite>包</cite></p>"),
        ("站外引流提示", "<p><cite>资<bdi>料</bdi></cite>包</p>"),
        ("站外引流提示", "关<em>注</em>公&nbsp;众 号"),
        ("站外引流提示", "私信<br>回复"),
        ("站外引流提示", "添<strong>加<span>微</span></strong>信"),
        ("站外引流提示", "二&#x7ef4;<wbr>码"),
    ]
    for expect_label, sample in leaky:
        found = forbidden_text_labels(sample)
        if expect_label not in found:
            print(f"[FAIL] 漏检: {sample!r} 期望命中 {expect_label},实际 {found}")
            failures += 1

    if not re.search(LITERAL_NEWLINE_PATTERN, r"第一行\n第二行"):
        print("[FAIL] 漏检: 字面 \\n 转义符")
        failures += 1
    if re.search(LITERAL_NEWLINE_PATTERN, "第一行\n第二行"):
        print("[FAIL] 误报: 真实换行")
        failures += 1

    if failures == 0:
        print("forbidden-pattern 正反例全部通过")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(run())
