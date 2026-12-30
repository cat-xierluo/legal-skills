"""Synthetic tests for offline reference coverage; no actual contract or legal judgment."""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import unittest
import sys
import shutil
import subprocess
from datetime import date

SKILL_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
from reference_legal_source_inventory import inventory, read_rows  # noqa: E402
sys.path.pop(0)


HEADER = "| 风险名称 | 风险等级 | 风险后果 | 判别标准 | 推荐措辞 | 风险示例 | 法律依据 | 整改建议 | 相关条款 |\n|---|---|---|---|---|---|---|---|---|\n"


def row(name, basis):
    return f"| {name} | P1 | 后果 | 标准 | 措辞 | 示例 | {basis} | 整改 | 条款 |"


class SourceInventoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.file = self.root / "contract-types/demo/sample.md"
        self.file.parent.mkdir(parents=True)
        self.page = self.root / "sources.md"
        self.page.write_text("合成来源页，已核限定条文", encoding="utf-8")
        self.a = row("人工核验", "合成法第1条")
        self.b = row("仅精确条号", "合成法第2条")
        self.c = row("缺失引用", "待核验")
        self.file.write_text(HEADER + "\n".join((self.a, self.b, self.c)), encoding="utf-8")
        self.data = {
            "schema_version": 1,
            "documents": {"sources.md": hashlib.sha256(self.page.read_bytes()).hexdigest()},
            "bindings": [{
                "file": "contract-types/demo/sample.md", "risk": "人工核验",
                "source_doc": "sources.md",
                "row_sha256": hashlib.sha256(self.a.encode()).hexdigest(),
                "checked_on": "2026-12-30", "verified_scope": "合成法第1条",
                "limitations": "仅演示", "historical": True,
            }],
        }
        self.save()

    def save(self):
        (self.root / "legal-source-audit-index.json").write_text(
            json.dumps(self.data), encoding="utf-8")

    def test_binding_not_regexp_proves_review(self):
        result = inventory(self.root)
        self.assertEqual(result["risk_rows"], 3)
        self.assertEqual(result["status_counts"], {"已核原文": 1, "待核验": 1, "引用缺失": 1})
        self.assertEqual(result["history_note_count"], 1)
        self.assertEqual(result["rows"][0]["verified_scope"], "合成法第1条")
        self.assertNotIn("verified_scope", result["rows"][1])

    def test_changed_row_or_source_requires_recheck(self):
        self.file.write_text(HEADER + "\n".join((self.a.replace("措辞", "更新措辞"), self.b, self.c)), encoding="utf-8")
        result = inventory(self.root)
        self.assertEqual(result["status_counts"]["已核原文"], 0)
        self.file.write_text(HEADER + "\n".join((self.a, self.b, self.c)), encoding="utf-8")
        self.page.write_text("来源页已更新", encoding="utf-8")
        self.assertEqual(inventory(self.root)["status_counts"]["已核原文"], 0)

    def test_partial_pending_and_removed_binding_not_promoted(self):
        self.data["bindings"][0]["partial_pending"] = True
        self.save()
        result = inventory(self.root)
        self.assertEqual(result["status_counts"]["已核原文"], 0)
        self.assertEqual(result["rows"][0]["verified_scope"], "合成法第1条")
        self.file.write_text(HEADER + "\n".join((self.b, self.c)), encoding="utf-8")
        self.assertEqual(inventory(self.root)["unmatched_bindings"], [["contract-types/demo/sample.md", "人工核验"]])

    def test_future_effective_stays_pending_and_hash_bound(self):
        # Effective date is relative to the recorded check, not wall clock.
        self.data["bindings"][0].update(checked_on="2020-01-01",
                                        future_effective_on="2021-01-01",
                                        partial_pending=True)
        self.save()
        result = inventory(self.root)
        self.assertEqual(result["future_effective_note_count"], 1)
        self.assertEqual(result["rows"][0]["status"], "待核验")
        self.assertEqual(result["rows"][0]["future_effective_on"], "2021-01-01")
        self.assertEqual(result["rows"][0]["future_source_status"], "查验时已公布、尚未施行；到期人工复核")
        self.page.write_text("来源已更改", encoding="utf-8")
        result = inventory(self.root)
        self.assertEqual(result["future_effective_note_count"], 0)
        self.assertNotIn("future_effective_on", result["rows"][0])

    def test_future_effective_requires_later_date_and_pending(self):
        item = self.data["bindings"][0]
        for future_on, pending in (("2026-12-30", True), ("2026-12-29", True),
                                   ("2027-01-01", False), ("not-a-date", True)):
            item.update(future_effective_on=future_on, partial_pending=pending)
            self.save()
            with self.subTest(future_on=future_on), self.assertRaises(ValueError):
                inventory(self.root)

    def test_malformed_or_duplicate_row_is_not_silently_ignored(self):
        for text in (self.a + "\n" + self.a, self.a.rsplit("|", 2)[0] + "|"):
            self.file.write_text(HEADER + text, encoding="utf-8")
            with self.assertRaises(ValueError):
                read_rows(self.root)

    def test_unknown_empty_level_missing_columns_and_other_table(self):
        for bad in (self.a.replace("P1", "P3"), self.a.replace("P1", ""), "| 名称 | |", self.a.rsplit("|", 2)[0] + "|"):
            self.file.write_text(HEADER + bad, encoding="utf-8")
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                read_rows(self.root)
        self.file.write_text(HEADER.replace("风险等级 | ", "") + self.a, encoding="utf-8")
        with self.assertRaises(ValueError):
            read_rows(self.root)
        self.data["bindings"] = []
        self.save()
        self.file.write_text(HEADER.replace("风险名称 | ", "") + self.a, encoding="utf-8")
        with self.assertRaises(ValueError):
            inventory(self.root, as_of=date(2026, 12, 30))
        self.file.write_text("| 名称 | 等级 |\n|---|---|\n| 测试 | P3 |\n\n" + HEADER + self.a, encoding="utf-8")
        self.assertEqual(len(read_rows(self.root)[0]), 1)

    def test_invalid_binding_fields_and_future_dates_rejected(self):
        original = self.data["bindings"][0].copy()
        for key, value in (("verified_scope", "  "), ("limitations", " "), ("partial_pending", 0),
                           ("historical", "false"), ("checked_on", "2999-01-01"), ("row_sha256", "bad"),
                           ("file", 1), ("source_doc", " ")):
            self.data["bindings"][0] = {**original, key: value}
            self.save()
            with self.subTest(key=key), self.assertRaises(ValueError):
                inventory(self.root, as_of=date(2026, 12, 30))
        self.data["bindings"][0] = original
        self.data["documents"]["sources.md"] = "bad"
        self.save()
        with self.assertRaises(ValueError):
            inventory(self.root, as_of=date(2026, 12, 30))

    def test_cli_strict_unmatched_exit_code(self):
        scripts = self.root.parent / (self.root.name + "-skill") / "scripts"
        scripts.mkdir(parents=True)
        shutil.copy(SKILL_ROOT / "scripts/reference_legal_source_inventory.py", scripts)
        shutil.copytree(self.root, scripts.parent / "references")
        target = scripts.parent / "references/contract-types/demo/sample.md"
        target.write_text(HEADER + self.b, encoding="utf-8")
        cmd = [sys.executable, str(scripts / "reference_legal_source_inventory.py"), "--as-of", "2026-12-30"]
        normal = subprocess.run(cmd, capture_output=True, text=True)
        strict = subprocess.run(cmd + ["--strict"], capture_output=True, text=True)
        self.assertEqual(normal.returncode, 0)
        self.assertEqual(strict.returncode, 1)
        self.assertEqual(json.loads(strict.stdout)["unmatched_bindings"], [["contract-types/demo/sample.md", "人工核验"]])

    def test_bundled_corpus_and_actual_company_routes(self):
        result = inventory()
        self.assertEqual(result["contract_type_files"], len(list((SKILL_ROOT / "references/contract-types").glob("*/*.md"))))
        self.assertEqual(sum(result["status_counts"].values()), result["risk_rows"])
        self.assertFalse(result["unmatched_bindings"])
        for name in ("认缴与实缴安排失真", "原股东优先认购权处理不足",
                     "转让程序不符合法定要求", "未缴或瑕疵出资转让责任未核"):
            matches = [r for r in result["rows"] if r["risk"] == name
                       and r["file"].startswith("contract-types/12-corporate-investment/")]
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]["source_doc"], "company-capital-legal-sources.md")
            self.assertEqual(matches[0]["status"], "已核原文")
        src = (SKILL_ROOT / "references/company-capital-legal-sources.md").read_text()
        for value in ("法释〔2024〕15号", "2024-12-24", "第88条第一款", "第88条第二款",
                      "2027-06-30", "2027-07-01", "实缴出资比例", "不作有效法源"):
            self.assertIn(value, src)


if __name__ == "__main__":
    unittest.main()
