"""Scope and binding checks for land contracts; no real transaction data."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class LandExchangeAcquisitionCompensationSources(unittest.TestCase):
    def test_pending_and_prior_scope(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "land-exchange-acquisition-compensation-legal-sources.md"]
        self.assertEqual(len(rows), 18)
        self.assertEqual(len({r["file"] for r in rows}), 3)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])

    def test_distinct_procedures(self):
        ref = ROOT / "references"
        doc = (ref / "land-exchange-acquisition-compensation-legal-sources.md").read_text()
        for marker in ("先签依法拟征收补偿协议再报批", "不能未批", "先补偿后搬迁",
                       "15个工作日内公告", "10个工作日", "30日", "旧拆迁许可证",
                       "不同法定效力", "不得对抗善意第三人", "价格差额"):
            self.assertIn(marker, doc if marker != "不同法定效力" and marker != "不能未批" else (ref / "contract-types/10-real-estate/land-exchange.md").read_text() + (ref / "contract-types/10-real-estate/relocation-compensation.md").read_text())
        table = (ref / "contract-types/10-real-estate/relocation-compensation.md").read_text()
        self.assertNotIn("先签补偿后补程序", table)
        self.assertIn("先补偿后搬迁", table)

    def test_no_guaranteed_award_or_tax_exemption(self):
        doc = (ROOT / "references/land-exchange-acquisition-compensation-legal-sources.md").read_text()
        self.assertIn("不能以前期意向承诺竞得", doc)
        self.assertIn("不能一律免税", doc)
        self.assertIn("2015-05-01后订立", doc)
        table = (ROOT / "references/contract-types/10-real-estate/land-option.md").read_text()
        self.assertIn("不能以缩短期限替代合法性", table)


if __name__ == "__main__":
    unittest.main()
