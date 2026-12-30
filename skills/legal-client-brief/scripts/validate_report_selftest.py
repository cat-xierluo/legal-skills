#!/usr/bin/env python3
"""报告门禁的正例、失败例与窗口逃逸例。"""

from __future__ import annotations

import shlex
import tempfile
from pathlib import Path

from validate_report import validate


REPORT_OK = """# 行业报告 · 人工智能
本报告不构成针对具体事项的法律意见。
## 一、执行摘要
判断。[P1] https://www.cac.gov.cn/a
## 二、研究边界与方法
方法。
## 三、行业结构与市场
结构。[P3] https://www.caict.ac.cn/b
## 四、竞争格局与代表企业
企业。
## 五、政策监管与区域
政策。
## 六、法律风险与争议
风险。
## 七、服务机会与行动建议
建议。
## 八、附录与信源
信源。
"""

BRIEF_OK = """# 客户简报
> DRAFT
## 一、编辑说明与适用范围
本简报不构成针对具体事项的法律意见。
## 二、本期一句话
有一项变化。
## 三、重点变化
### 01
- 发生日期：2026-08-28
- 相对上期的新变化：新增正式规则。
- 证据：https://www.cac.gov.cn/a
## 四、客户相关性
影响上线流程。
## 五、行动建议
核对流程。
## 六、案例观察
本期未收录可核验案例。
## 七、信源与核验
https://www.cac.gov.cn/a
"""


def brief_example_window() -> tuple[str, str]:
    """只取正文校验命令的窗口，不执行文档，也不读取示例指向的文件。"""
    doc = (Path(__file__).resolve().parents[1] / "SKILL.md").read_text(encoding="utf-8")
    for line in doc.replace("\\\n", "").splitlines():
        if not line.lstrip().startswith("python3 scripts/validate_report.py "):
            continue
        args = shlex.split(line, comments=True)[2:]
        options = dict(zip(args[::2], args[1::2]))
        start, end = options.get("--period-start"), options.get("--period-end")
        if options.get("--kind") == "brief" and start and end:
            return start, end
        break  # 后续命令不能补足这条正文命令缺少的参数。
    raise ValueError("SKILL.md 的 validate_report.py --kind brief 示例须同时传入 --period-start 和 --period-end")


def main() -> int:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        whitelist = root / "whitelist.txt"
        whitelist.write_text("cac.gov.cn\n", encoding="utf-8")
        report = root / "行业报告.md"
        report.write_text(REPORT_OK, encoding="utf-8")
        brief = root / "客户简报_weekly_2026-08-30_DRAFT.md"
        brief.write_text(BRIEF_OK, encoding="utf-8")

        cases = [
            ("正式报告正例", validate(report, "report"), True, None),
            ("客户简报正例", validate(brief, "brief", whitelist, "2026-08-24", "2026-08-30"), True, None),
        ]
        bad_report = root / "行业报告_坏.md"
        bad_report.write_text(REPORT_OK.replace("判断。", "{待填}"), encoding="utf-8")
        cases.append(("占位符反例", validate(bad_report, "report"), False, "REPORT-PLACEHOLDERS"))
        bad_brief = root / "客户简报_daily_2026-08-30_DRAFT.md"
        bad_brief.write_text(BRIEF_OK.replace("2026-08-28", "2026-07-01"), encoding="utf-8")
        cases.append(("窗口逃逸反例", validate(bad_brief, "brief", whitelist, "2026-08-24", "2026-08-30"), False, "BRIEF-WINDOW"))
        rejected = root / "客户简报_event_2026-08-30_DRAFT.md"
        rejected.write_text(BRIEF_OK.replace("cac.gov.cn", "example.com"), encoding="utf-8")
        cases.append(("白名单反例", validate(rejected, "brief", whitelist, "2026-08-24", "2026-08-30"), False, "BRIEF-WHITELIST"))

        try:
            start, end = brief_example_window()
        except (OSError, ValueError) as exc:
            print(f"[FAIL] 正文示例: {exc}")
            return 1
        example = root / "客户简报_示例_weekly_2027-03-07_DRAFT.md"
        for label, day, inside in (
            ("窗口内", "2027-03-03", True),
            ("起日", "2027-03-01", True),
            ("止日", "2027-03-07", True),
            ("提前一天", "2027-02-28", False),
            ("延后一天", "2027-03-08", False),
        ):
            example.write_text(BRIEF_OK.replace("2026-08-28", day), encoding="utf-8")
            result = validate(example, "brief", whitelist, start, end)
            cases.append((f"正文示例{label} {day}", result, inside, None if inside else "BRIEF-WINDOW"))

        # 仅比较结构与证据字段，不把合成案号当成真实案件。
        no_case = "本期未收录可核验案例。"
        good_case = """### 软件名争议：（2024）示例行再1号
- 审理法院：虚构法院
- 裁判日期：2026-08-27
- 核验日期：2026-08-28
- 核验链接：https://www.cac.gov.cn/a"""
        incomplete = "### 软件名争议\n仅见报道，无案号与核验材料。"
        for label, body, expected in (
            ("独立无案例声明", no_case, True),
            ("声明与模板注释", "<!-- 无案例时删除示例 -->\n" + no_case, True),
            ("完整证据字段案例", good_case, True),
            ("多个完整案例", good_case + "\n" + good_case, True),
            ("无案例声明后混入未核验案例", no_case + "\n" + incomplete, False),
            ("未核验案例后混入声明", incomplete + "\n" + no_case, False),
            ("声明与完整案例冲突", no_case + "\n" + good_case, False),
            ("声明后附加未核验叙述", no_case + "仍称某公司被法院处罚。", False),
            ("同一行声明叙述后接完整案例", no_case + "仍有未经核验的案例叙述。\n" + good_case, False),
            ("首标题前叙述后接完整案例", "未经核验的叙述。\n" + good_case, False),
            ("声明嵌入案例标题", good_case.replace("### 软件名争议", "### 本期未收录可核验案例"), False),
            ("单独未核验案例", incomplete, False),
            ("只留案例标题", "", False),
            ("只留模板注释", "<!-- 待核 -->", False),
        ):
            example.write_text(BRIEF_OK.replace(no_case, body), encoding="utf-8")
            result = validate(example, "brief", whitelist, "2026-08-24", "2026-08-30")
            cases.append((label, result, expected, None if expected else "BRIEF-CASE"))
        example.write_text(BRIEF_OK.replace(no_case + "\n", ""), encoding="utf-8")
        cases.append(("案例节无正文直接接下一节", validate(example, "brief", whitelist, "2026-08-24", "2026-08-30"), False, "BRIEF-CASE"))
        example.write_text(BRIEF_OK.replace("## 六、案例观察", "## 六、案例观察 本期未收录可核验案例"), encoding="utf-8")
        cases.append(("声明嵌入章节标题", validate(example, "brief", whitelist, "2026-08-24", "2026-08-30"), False, "BRIEF-CASE"))

        failed = False
        for name, result, expected_pass, expected_id in cases:
            ids = {item["id"] for item in result.get("findings", [])}
            ok = (result.get("status") == "PASS") == expected_pass and (expected_id is None or expected_id in ids)
            print(f"[{'PASS' if ok else 'FAIL'}] {name}: {result.get('status')} {sorted(ids)}")
            failed = failed or not ok
        return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
