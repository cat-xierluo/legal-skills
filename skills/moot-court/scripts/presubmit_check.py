#!/usr/bin/env python3
"""入卷前机械预检：私有材料泄露与未核验法条编号。

只做可重复的字符串与集合比对，不判断证明力、不评价观点强弱、
不判断法条是否真的适用。语义判定仍由主控与独立复核承担。
"""
import argparse
import json
import re
import sys
from pathlib import Path

PRIVATE_ID = "MC-PRIVATE-ID"
PRIVATE_TEXT = "MC-PRIVATE-TEXT"
LAW_UNCITED = "MC-LAW-UNCITED"

# 只认「第X条」与「第X条第Y款」。「第X项」在正文里常指列表、问题或段落编号，
# 误报远多于收益，故不纳入。
LAW_ARTICLE = re.compile(
    r"第[零一二三四五六七八九十百千0-9]{1,6}条(?:第[零一二三四五六七八九十百千0-9]{1,6}款)?")
MIN_SHINGLE = 10


def fail(message):
    print(json.dumps({"error": message}, ensure_ascii=False))
    raise SystemExit(2)


def read_json(path, label):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        fail(f"{label}无法读取完整 JSON：{path}（{type(exc).__name__}）")


def split_visibility(documents):
    public, private = [], []
    for doc in documents:
        audience = doc.get("visible_to") or []
        (public if audience == ["all"] else private).append(doc)
    return public, private


def public_text(public_docs):
    return "\n".join(doc.get("text", "") for doc in public_docs)


def private_texts(private_docs, public_blob):
    """返回私有材料的紧凑正文，剔除与公开材料重合的段落。"""
    texts = []
    for doc in private_docs:
        text = re.sub(r"\s+", "", doc.get("text", ""))
        if text and text not in public_blob:
            texts.append(text)
    return texts


def find_private_ids(body, private_docs):
    hits = []
    for doc in private_docs:
        for key in ("id", "title"):
            token = doc.get(key)
            if token and token in body:
                hits.append({"doc_id": doc.get("id"), "matched": key, "value": token})
    return hits


def longest_common(body, text):
    """朴素最长公共子串；私有材料与单份发言均较短，平方复杂度可接受。"""
    best, best_end = 0, 0
    previous = [0] * (len(text) + 1)
    for i in range(1, len(body) + 1):
        current = [0] * (len(text) + 1)
        char = body[i - 1]
        for j in range(1, len(text) + 1):
            if char == text[j - 1]:
                current[j] = previous[j - 1] + 1
                if current[j] > best:
                    best, best_end = current[j], i
        previous = current
    return body[best_end - best:best_end] if best >= MIN_SHINGLE else ""


def find_private_text(body, texts, limit=3):
    """贪心取最长的若干段私有原文命中，避免重叠片段刷屏。"""
    compact = re.sub(r"\s+", "", body)
    found = []
    for text in texts:
        remaining_text, remaining_body = text, compact
        while len(found) < limit:
            match = longest_common(remaining_body, remaining_text)
            if not match:
                break
            found.append(match)
            remaining_text = remaining_text.replace(match, "\n", 1)
            remaining_body = remaining_body.replace(match, "\n", 1)
    return found


def find_unverified_law(body, public_blob):
    compact_public = re.sub(r"\s+", "", public_blob)
    hits = []
    for match in LAW_ARTICLE.finditer(re.sub(r"\s+", "", body)):
        token = match.group(0)
        if token not in compact_public:
            hits.append(token)
    return sorted(set(hits))


def main():
    parser = argparse.ArgumentParser(
        description="入卷前机械预检：私有材料泄露与未核验法条编号（不判断法律语义）")
    parser.add_argument("--packet", required=True, help="dispatch 返回的 packet JSON")
    parser.add_argument("--submission", required=True, help="角色提交稿 JSON")
    parser.add_argument("--json", action="store_true", help="只输出 JSON")
    args = parser.parse_args()

    packet = read_json(args.packet, "packet")
    submission = read_json(args.submission, "submission")
    if not isinstance(packet, dict) or "documents" not in packet:
        fail("packet 缺少 documents 字段")
    body = submission.get("body") or ""
    if not isinstance(body, str) or not body.strip():
        fail("submission.body 必须是非空文本")

    public_docs, private_docs = split_visibility(packet["documents"])
    public_blob = public_text(public_docs)
    findings = []

    for hit in find_private_ids(body, private_docs):
        findings.append({
            "rule": PRIVATE_ID,
            "severity": "block",
            "detail": f"公开发言出现私有材料标识 {hit['value']}（{hit['doc_id']}.{hit['matched']}）",
        })
    for phrase in find_private_text(body, private_texts(private_docs, public_blob)):
        findings.append({
            "rule": PRIVATE_TEXT,
            "severity": "block",
            "detail": f"公开发言含私有材料原文片段：{phrase}",
        })
    for token in find_unverified_law(body, public_blob):
        findings.append({
            "rule": LAW_UNCITED,
            "severity": "warn",
            "detail": f"法条编号「{token}」未见于任何公开材料，案卷内没有可核验的法源原文",
        })

    blocked = [f for f in findings if f["severity"] == "block"]
    result = {
        "ok": not blocked,
        "blocked": len(blocked),
        "warnings": len(findings) - len(blocked),
        "findings": findings,
        "note": "仅机械比对；不判断证明力、法条适用或观点强弱。",
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for finding in findings:
            mark = "阻断" if finding["severity"] == "block" else "提示"
            print(f"[{mark}] {finding['rule']}：{finding['detail']}")
        print("通过：未发现阻断项" if not blocked else f"未通过：{len(blocked)} 项阻断")
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
