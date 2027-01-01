"""核对本地检索复核表的覆盖及记录一致性。"""
import argparse
import csv
import sys
from pathlib import Path


COLUMNS = (
    "编号", "命题及用途", "来源定位", "核验状态", "适用时点",
    "反向检验", "充分性", "可用结论及理由", "缺口与下一步",
)
STATUSES = {"未检索", "已检索未命中", "已检索待校验", "已校准"}
RATINGS = {"充分", "部分充分", "不足"}


def audit(stream, expected=()):
    reader = csv.DictReader(stream, strict=True)
    headers = reader.fieldnames or []
    if len(headers) != len(set(headers)) or not set(COLUMNS).issubset(headers):
        raise ValueError("表头缺失或重复，请核对：" + "、".join(COLUMNS))
    issues = []
    questions = {}
    verified = set()
    for record in reader:
        line = reader.line_num
        if None in record or None in record.values():
            issues.append(f"第 {line} 行列数与表头不符")
            continue
        row = {key: record[key].strip() for key in COLUMNS}
        key = row["编号"]
        status = row["核验状态"]
        rating = row["充分性"]
        if not key or not row["命题及用途"]:
            issues.append(f"第 {line} 行缺编号或命题及用途")
            continue
        first = questions.setdefault(key, row)
        for field in ("命题及用途", "充分性", "可用结论及理由", "缺口与下一步"):
            if row[field] != first[field]:
                issues.append(f"{key} 第 {line} 行的{field}与前行不一致")
        if status not in STATUSES or rating not in RATINGS:
            issues.append(f"{key} 第 {line} 行核验状态或充分性取值有误")
            continue
        if status == "已校准":
            if row["来源定位"] and row["适用时点"]:
                verified.add(key)
            else:
                issues.append(f"{key} 第 {line} 行已校准来源缺定位或适用时点")
        if status == "已检索待校验" and not row["来源定位"]:
            issues.append(f"{key} 第 {line} 行尚未校验的来源缺来源定位")
        if status == "已检索未命中" and not row["来源定位"]:
            issues.append(f"{key} 第 {line} 行未命中须在来源定位栏写检索表达和范围")
        if rating != "充分" and not row["缺口与下一步"]:
            issues.append(f"{key} 第 {line} 行须说明缺口与下一步")
        if rating != "不足" and not row["可用结论及理由"]:
            issues.append(f"{key} 第 {line} 行须说明可用结论及理由")
        if rating == "充分" and not row["反向检验"]:
            issues.append(f"{key} 第 {line} 行缺反向检验说明")
    if not questions:
        issues.append("没有可核对的命题")
    for key in sorted(set(expected) - questions.keys()):
        issues.append(f"原清单中的 {key} 缺少回填")
    for key, question in questions.items():
        if question["充分性"] in {"充分", "部分充分"} and key not in verified:
            issues.append(f"{key} 缺少已校准的支持或反向依据")
    return issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--expect", nargs="+", default=[], help="原清单中的检索编号")
    args = parser.parse_args()
    try:
        with args.csv_file.open(encoding="utf-8-sig", newline="") as stream:
            issues = audit(stream, args.expect)
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))
    if issues:
        print("\n".join(issues), file=sys.stderr)
        return 1
    scope = "表内及指定编号" if args.expect else "仅表内"
    print(f"{scope}的记录一致性检查通过。检索是否充分仍须按用途核实。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
