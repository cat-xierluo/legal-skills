"""Check current ecological land and soil liability time and role boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class EcologicalLandSoilLiability(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "ecological-land-soil-liability-legal-sources.md"]
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        self.assertTrue(any(r.get("source_doc") == "housing-price-planning-legal-sources.md" for r in result["rows"]))

    def test_land_conditions(self):
        doc = (ROOT / "references/ecological-land-soil-liability-legal-sources.md").read_text()
        for marker in ("列入名录的地块不得作为居住、公共管理与公共服务用地", "禁止无关项目开工", "土壤污染重点监管单位生产经营用地用途变更", "调查报告作为不动产登记资料", "并非所有普通土地转让均触发"):
            self.assertIn(marker, doc)

    def test_responsibility_and_time(self):
        doc = (ROOT / "references/ecological-land-soil-liability-legal-sources.md").read_text()
        for marker in ("2026-08-15施行", "原土壤污染防治法等十部法律同时废止", "已届满则不依该款重新起算", "旧终审再审不适用法典", "承继其债权债务的单位或个人", "无法认定时土地使用权人依法实施", "仅股东变更而公司仍为同一法人", "不改变依法对外承担的责任"):
            self.assertIn(marker, doc)
        row = next(x for x in (ROOT / "references/contract-types/12-corporate-investment/equity-transfer.md").read_text().splitlines() if x.startswith("| 历史负债和或有事项承担不清 |"))
        self.assertIn("不因同一法人股东变更或责任帽自动免除", row)
