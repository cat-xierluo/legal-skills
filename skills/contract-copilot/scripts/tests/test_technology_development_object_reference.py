"""Check the actual offline source inventory and template, not a legal outcome."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT / "references"


class TechnologyDevelopmentObjectReference(unittest.TestCase):
    def test_source_inventory_binds_one_p0_and_preserves_prior_bindings(self):
        run = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/reference_legal_source_inventory.py"),
             "--json", "--strict", "--as-of", "2027-01-02"],
            check=True, capture_output=True, text=True,
        )
        report = json.loads(run.stdout)
        rows = {r["risk"]: r for r in report["rows"]
                if r["file"] == "contract-types/04-ip/technology-development.md"}
        target = rows["研发目标和成果定义模糊"]
        self.assertEqual(target["status"], "待核验")
        self.assertEqual(target.get("checked_on"), "2027-01-01")
        for marker in ("845", "148、152、157", "第9、11、17—19、46条"):
            self.assertIn(marker, target["verified_scope"])
        for risk in ("开发模式和权利结构识别错误", "技术上无法克服的困难风险未分配"):
            self.assertEqual(rows[risk]["checked_on"], "2026-12-30")
        self.assertFalse(report["unmatched_bindings"])

    def test_actual_row_and_source_cover_object_and_specific_fraud_boundary(self):
        line = next(l for l in (REF / "contract-types/04-ip/technology-development.md").read_text().splitlines()
                    if l.startswith("| 研发目标和成果定义模糊 |"))
        for marker in ("按约定纳入", "订约时尚未掌握", "无技术创新", "验收标准",
                       "欺诈", "同一课题", "违背真实意思", "不当然无效"):
            self.assertIn(marker, line)
        page = (REF / "technology-development-object-legal-sources.md").read_text()
        for marker in ("第845条", "按照当事人约定", "第853条", "第9条",
                       "尚未实现工业化应用", "第11条", "过错在对方",
                       "第152条", "五年", "第157条", "第46条", "第21条", "负有告知义务", "2022-03-01", "施行后尚未终审", "已终审后的再审不适用",
                       "旧第9条", "变更或者撤销", "2017-10-01",
                       "2021-01-01", "历史事实"):
            self.assertIn(marker, page)
