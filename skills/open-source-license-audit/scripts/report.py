"""Render reviewed findings to a new Markdown report after verifying local inputs."""
import argparse
from datetime import date
import html
import json
from pathlib import Path
import re
import sys
import zipfile
import zlib

# -I excludes the working directory. Only import the helper beside this script.
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
from inventory import inventory

STATES = ("明确缺项", "证据不足", "已核满足", "本次未触发")
PRIORITIES = ("暂缓", "补正后复验", "跟踪", "无需整改")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def text(obj, field):
    value = obj.get(field)
    require(isinstance(value, str) and value.strip() and value.strip() not in
            {"TODO", "待填", "...", "同上", "未填"}, f"请填写 {field}")
    return value.strip()


def safe(value):
    value = html.escape(" ".join(str(value).split()), quote=False)
    return re.sub(r"([\\`*_{}\[\]|])", r"\\\1", value)


def read_json(path):
    obj = json.loads(path.read_bytes())
    require(isinstance(obj, dict), "JSON 顶层需要对象")
    return obj


def validate(notes, record):
    for field in ("项目", "版本", "用途", "范围", "未核", "摘要"):
        text(notes, field)
    date.fromisoformat(text(notes, "日期"))
    for side, field in (("source", "源码摘要"), ("delivery", "交付摘要")):
        expected = record[side]["snapshot"] if record[side] else "无"
        require(text(notes, field) == expected, f"{field}与清单不符，请复核取证版本")
    rows = notes.get("事项")
    require(isinstance(rows, list) and rows, "事项需要非空数组")
    indexed = {side: {f["path"]: f for f in record[side]["files"]}
               for side in ("source", "delivery") if record[side]}
    seen = set()
    for i, row in enumerate(rows, 1):
        try:
            require(isinstance(row, dict), "应为对象")
            key = text(row, "编号")
            require(re.fullmatch(r"[A-Z][A-Z0-9]*-[0-9]+", key) and key not in seen, "编号格式错误或重复")
            seen.add(key)
            for field in ("模块", "组件", "事实", "条款", "影响", "状态", "处置"):
                text(row, field)
            require(row["状态"] in STATES and row["处置"] in PRIORITIES, "状态或处置不在规定范围")
            if row["状态"] in STATES[:2]:
                require(row["处置"] != "无需整改", "缺口必须有处置")
            if row["处置"] != "无需整改":
                for field in ("责任", "时点", "整改", "复验"):
                    text(row, field)
            evidence = row.get("证据")
            require(isinstance(evidence, list) and evidence, "至少提供一个已核文件位置")
            for ref in evidence:
                require(isinstance(ref, list) and len(ref) == 3 and
                        all(isinstance(s, str) and s.strip() for s in ref),
                        "证据格式为 [来源, 相对路径, 行号或定位]")
                side, path, loc = ref
                require(side in indexed and path in indexed[side], f"清单中不存在 {side} 的 {path}")
                require(loc not in {"TODO", "待填", "..."}, "请核实证据位置")
            if "基线" in notes:
                require(text(row, "变化") in ("新增", "遗留", "已复验", "待复验"), "请填写版本变化")
                text(row, "对照")
                if row["变化"] == "已复验":
                    require(row["状态"] in STATES[2:], "未解决的事项不能标记已复验")
                    text(row, "复验记录")
            else:
                require(not any(k in row for k in ("变化", "对照", "复验记录")), "版本对照缺少基线")
        except ValueError as exc:
            raise ValueError(f"事项 {i}：{exc}") from exc
    if "基线" in notes:
        text(notes, "基线")
    return rows


def render(notes, record):
    rows = validate(notes, record)
    actions = sorted((r for r in rows if r["处置"] != "无需整改"),
                     key=lambda r: PRIORITIES.index(r["处置"]))
    decision = {"暂缓": "建议暂缓相关交付", "补正后复验": "补正并复验后再决定",
                "跟踪": "仍有事项需要跟踪"}.get(actions[0]["处置"] if actions else "",
                                             "已核事项未见阻断")
    if not record["delivery"]:
        decision = "源码预审 · " + decision
    lines = [f"# {safe(notes['项目'])} · 开源许可证审计报告", "",
             f"**{safe(notes['版本'])}**　·　{notes['日期']}　·　{safe(notes['用途'])}", "",
             f"## 一、{decision}", "", safe(notes["摘要"]), "",
             "　".join(f"{state} **{sum(r['状态'] == state for r in rows)}**" for state in STATES), "",
             "## 二、审计范围与限制", "", safe(notes["范围"]), ""]
    for side, title in (("source", "源码"), ("delivery", "交付物")):
        part = record[side]
        if not part:
            lines.append("- **NOT_VERIFIED**　未提供交付物，只能作源码预审。")
            continue
        lines.append(f"- {title}记录 {len(part['files'])} 个文件，跳过 {len(part['skipped'])} 项。"
                     f"清单摘要 `{part['snapshot']}`")
    if record.get("zip_sha256"):
        lines.append(f"- 交付 ZIP SHA-256 `{record['zip_sha256']}`")
    lines.extend(["", "**未核范围**　" + safe(notes["未核"]), ""])
    if "基线" in notes:
        lines.extend(["### 版本对照", "", safe(notes["基线"]), "",
                      "| 编号 | 模块 | 变化 | 前后依据 | 本次复验记录 |",
                      "|---|---|---|---|---|"])
        for r in rows:
            values = [r["编号"], r["模块"], r["变化"], r["对照"], r.get("复验记录", "—")]
            lines.append("| " + " | ".join(map(safe, values)) + " |")
        lines.append("")
    lines.extend(["## 三、按模块列示审计发现", ""])
    groups = {}
    for r in rows:
        groups.setdefault(r["模块"], []).append(r)
    for module, items in groups.items():
        lines.extend(["### " + safe(module), ""])
        for r in items:
            lines.extend([f"#### {r['编号']}　{safe(r['组件'])} · {r['状态']}", "",
                          f"**处置**　{r['处置']}", ""])
            for field in ("事实", "条款", "影响"):
                lines.extend([f"**{field}**　{safe(r[field])}", ""])
            for side, path, loc in r["证据"]:
                source = "源码" if side == "source" else "交付物"
                lines.append(f"- {source} · {safe(path)} · {safe(loc)}")
            lines.append("")
    lines.extend(["## 四、整改与复验清单", ""])
    if actions:
        lines.extend(["| 编号 | 模块 | 处置 | 责任角色 | 完成时点 | 整改动作 | 复验标准与材料 |",
                      "|---|---|---|---|---|---|---|"])
        for r in actions:
            lines.append("| " + " | ".join(safe(r[k]) for k in
                         ("编号", "模块", "处置", "责任", "时点", "整改", "复验")) + " |")
    else:
        lines.append("已核事项没有待整改项。未核范围仍需单独判断。")
    lines.extend(["", "本意见仅涉及上述用途、版本与已核材料。文件清单一致不能证明授权或义务已履行。", ""])
    return "\n".join(lines)


def draft(current):
    row = {key: "" for key in ("编号", "模块", "组件", "事实", "条款", "影响", "状态",
                                "处置", "责任", "时点", "整改", "复验")}
    row["证据"] = []
    return {"项目": "", "版本": "", "日期": date.today().isoformat(), "用途": "",
            "源码摘要": current["source"]["snapshot"],
            "交付摘要": current["delivery"]["snapshot"] if current["delivery"] else "无",
            "范围": "", "未核": "", "摘要": "", "事项": [row]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("source", type=Path)
    parser.add_argument("--delivery", type=Path)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--notes", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--init", action="store_true", help="create a blank findings form bound to these inputs")
    mode.add_argument("--out", type=Path, help="new Markdown report path")
    args = parser.parse_args()
    try:
        output_path = args.notes if args.init else args.out
        require(args.notes.suffix.lower() == ".json", "底稿需使用 .json")
        if not args.init:
            require(args.out.suffix.lower() == ".md", "输出需使用 .md")
        for root in (args.source, args.delivery):
            if root and output_path.resolve().is_relative_to(root.resolve()):
                raise ValueError("报告必须保存在被审目录外")
        current = inventory(args.source, args.delivery)
        if current != read_json(args.inventory):
            print("原件与清单不一致，请另存清单并重核受影响事项。", file=sys.stderr)
            return 1
        if args.init:
            with args.notes.open("x", encoding="utf-8") as output:
                json.dump(draft(current), output, ensure_ascii=False, indent=2)
                output.write("\n")
            print("底稿已创建。按 references/report.md 填写，再把 --init 换成 --out 和报告文件名。")
            return 0
        report = render(read_json(args.notes), current)
        with args.out.open("x", encoding="utf-8") as output:
            output.write(report)
        print("已生成报告，请复核模块归属、原文位置、条款及整改可行性。")
        return 0
    except FileExistsError:
        print("输出文件已存在，请使用新文件名。", file=sys.stderr)
    except (ValueError, OSError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error, OverflowError) as err:
        print(f"报告未生成，请检查输入。{err}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
