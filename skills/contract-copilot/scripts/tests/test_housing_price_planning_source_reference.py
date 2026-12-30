"""Check the two scoped legal-source records and their risk rows."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class HousingPricePlanningSources(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "housing-price-planning-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(len({r["file"] for r in rows}), 2)
        self.assertTrue(all(r["level"] == "P0" and r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        self.assertTrue(any(r.get("source_doc") == "realestate-sale-land-legal-sources.md" for r in result["rows"]))

    def test_separate_contract_and_admin_consequences(self):
        ref = ROOT / "references"
        doc = (ref / "housing-price-planning-legal-sources.md").read_text()
        for marker in ("被隐藏合同的效力另行查实", "均真实的多份合同", "不能只因两份价款不同", "不能仅从价差或核定计税依据直接认定偷税", "仅为立法动态", "解释施行前已终审的再审案件不适用", "规划条件未纳入的，出让合同无效", "不能仅以未找到附件", "此行政程序和出让合同无效是不同判断", "不将第38—39条扩展至集体经营性建设用地"):
            self.assertIn(marker, doc)
        for filename, risk, marker in (("01-sale/secondhand-housing.md", "阴阳合同或价款拆分安排失真", "不能凭价差判全部合同无效"), ("10-real-estate/land-grant.md", "土地用途与规划条件不清", "未纳入的出让合同无效")):
            row = next(line for line in (ref / "contract-types" / filename).read_text().splitlines() if line.startswith("| " + risk + " |"))
            self.assertIn(marker, row)
