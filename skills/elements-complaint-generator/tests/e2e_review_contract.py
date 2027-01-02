"""Test-only checks for the fixed synthetic 05 review and 06/24 original rows.

The fallback extractor is deliberately incomplete. A reviewed fixture is not
an automatic review mechanism for a new complaint or a real matter.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
from pathlib import Path

from lxml import etree

FIXTURES = Path(__file__).resolve().parent / "fixtures"
REVIEW_FIXTURES = Path(__file__).resolve().parent / "review-fixtures"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
PATENT_PUNITIVE_CHECK = "第2题惩罚性赔偿原两段包含框、基数100000、倍数1与未选不包含框"
PATENT_ECONOMIC_CHECK = "第2题原答格经济损失300000元及有/无原选项"
SALE_PRICE_CHECK = "第1题给付价款（元）：原答格500000 元（人民币，下同；如外币需特别注明）"
RAW_PROPERTY = {"勾选": "有财产", "汽车": {"归属": "被告"}, "存款": {"归属": "原告"}}
REVIEW_PATHS = {
    ("诉讼请求", "夫妻共同财产", "房屋"): "warning",
    ("诉讼请求", "子女直接抚养"): "warning",
    ("诉讼请求", "子女抚养费"): "warning",
    ("诉讼请求", "探望权"): "warning",
    ("诉讼请求", "夫妻共同债务"): "silent-gap",
    ("诉讼请求", "是否主张诉讼费用"): "silent-gap",
    ("对纠纷解决方式的意愿", "是否了解调解"): "silent-gap",
    ("对纠纷解决方式的意愿", "是否考虑先行调解"): "silent-gap",
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def reviewed_fixture(raw: dict, log: str, source_bytes: bytes, delta: dict) -> dict:
    """Only apply the committed review of the exact synthetic fixture."""
    require(delta.get("fixture_only") is True and
            delta.get("source_fixture") == "05-divorce-complaint.md" and
            hashlib.sha256(source_bytes).hexdigest() == delta.get("source_sha256"),
            "05 合成源稿已改变，禁止复用旧复核。")
    require(raw.get("case_type") == "05-divorce" and raw.get("case_name") == "05-divorce-complaint" and
            Path(raw.get("source_md", "")).name == delta["source_fixture"],
            "05 原始抽取并非指定合成源稿。")
    source = source_bytes.decode("utf-8")
    request = raw.get("elements", {}).get("诉讼请求")
    require(request == {"夫妻共同财产": RAW_PROPERTY} and
            raw.get("elements", {}).get("对纠纷解决方式的意愿") == {},
            "05 原始抽取发生变化；确认已识别及留空的要素，不得静默覆盖。")
    entries = delta["reviewed_fields"]
    require(len(entries) == len(REVIEW_PATHS) and
            {tuple(entry["path"]) for entry in entries} == set(REVIEW_PATHS),
            "05 合成复核路径不全或重复。")
    warned = set(re.findall(r"(?m)^⚠️ (.+?) 存在否定、不明确或冲突记载，未填写肯定要素，须回源稿待核。$", log))
    expected_warned = {"夫妻共同财产.房屋.归属", "子女直接抚养", "子女抚养费", "探望权"}
    require(warned == expected_warned, "05 原始抽取待核提示范围变化，须重新核对合成复核。")
    reviewed = copy.deepcopy(raw)
    target = reviewed["elements"]
    for entry in entries:
        path = tuple(entry["path"])
        name = ".".join(path[1:])
        status = REVIEW_PATHS[path]
        require(entry["raw_review"] == status and bool(entry["source_quote"]) and
                entry["source_quote"] in source,
                f"05 复核缺少原句或覆盖状态不一致：{name}")
        warning_name = f"{name}.归属" if path == ("诉讼请求", "夫妻共同财产", "房屋") else name
        warning = f"{warning_name} 存在否定、不明确或冲突记载，未填写肯定要素，须回源稿待核。"
        require((warning in log) == (status == "warning"),
                f"05 原始抽取待核提示与预期不符：{name}")
        parent = target
        for segment in path[:-1]:
            parent = parent[segment]
        require(path[-1] not in parent, f"05 不得覆盖原始抽取值：{name}")
        parent[path[-1]] = copy.deepcopy(entry["value"])
    return reviewed


def sale_price_answer_ok(root: etree._Element) -> bool:
    """Require the exact monetary text in the unique original question row."""
    text = lambda node: "".join(t.text or "" for t in node.iter(W + "t"))
    normal = lambda value: re.sub(r"\s+", "", value)
    rows = []
    for row in root.iter(W + "tr"):
        cells = row.findall(W + "tc")
        if len(cells) == 2 and normal(text(cells[0])) == normal("1. 给付价款（元）"):
            rows.append(cells[1])
    if len(rows) != 1:
        return False
    answer = rows[0].findall(W + "p")
    return (len(answer) == 1
            and re.sub(r"\s+", " ", text(answer[0])).strip()
            == "500000 元（人民币，下同；如外币需特别注明）")


def patent_loss_answer(root: etree._Element):
    """Sample-specific unique original patent question and direct answer paragraphs."""
    text = lambda node: "".join(t.text or "" for t in node.iter(W + "t"))
    rows = []
    for row in root.iter(W + "tr"):
        cells = row.findall(W + "tc")
        if len(cells) == 2 and re.sub(r"\s+", "", text(cells[0])) == "2.赔偿经济损失":
            rows.append(cells[1])
    if len(rows) != 1:
        return None
    answer = rows[0].findall(W + "p")
    return [text(p) for p in answer] if len(answer) == 4 else None


def patent_punitive_answer_ok(root: etree._Element) -> bool:
    answer = patent_loss_answer(root)
    return bool(answer and
                answer[1] == "是否包含惩罚性赔偿：包含☑    计算方法：基数 100000 元  ×（1+ 1"
                and answer[2] == "） 不包含□")


def patent_economic_answer_ok(root: etree._Element) -> bool:
    answer = patent_loss_answer(root)
    return bool(answer and answer[0] == "有☑    经济损失 300000 元" and answer[3] == "无□")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    args = parser.parse_args()
    evidence = args.evidence_dir
    raw = json.loads((evidence / "05-e2e-raw-elements.json").read_text(encoding="utf-8"))
    log = (evidence / "05-extract.log").read_text(encoding="utf-8")
    source = (FIXTURES / "05-divorce-complaint.md").read_bytes()
    delta = json.loads((REVIEW_FIXTURES / "05-divorce-reviewed-delta.json").read_text(encoding="utf-8"))
    result = reviewed_fixture(raw, log, source, delta)
    # Exclusive create: do not silently reuse a previous review file.
    with (evidence / "05-e2e-reviewed-elements.json").open("x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False, indent=2)
    print("[e2e] 05 原始抽取：4 个字段待核警告，4 个无警告覆盖缺口；保持未填写及明确的汽车/存款归属。")
    print("[e2e] 05 合成固定稿的 8 项人工复核示例已单独记录；生产稿仍须律师复核，未提高抽取覆盖。")


if __name__ == "__main__":
    main()
