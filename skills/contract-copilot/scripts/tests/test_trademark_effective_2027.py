"""Regression for manually rechecked 2027 trademark contract sources."""
from datetime import date
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class TrademarkEffective2027(unittest.TestCase):
    def test_rechecked_exact_risk_rows_are_pending_not_future(self):
        result = inventory(as_of=date(2027, 1, 2))
        rows = [r for r in result["rows"] if r["file"] in (
            "contract-types/04-ip/trademark-assignment.md",
            "contract-types/04-ip/trademark-license.md")
            and r.get("checked_on") == "2027-01-01"]
        self.assertEqual(len(rows), 12)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(any("future_effective_on" in r for r in rows))
        self.assertEqual(result["future_effective_note_count"], 1)
        self.assertFalse(result["unmatched_bindings"])

    def test_current_law_and_historical_trigger_remain_distinct(self):
        ref = ROOT / "references"
        license = (ref / "contract-types/04-ip/trademark-license.md").read_text()
        assignment = (ref / "contract-types/04-ip/trademark-assignment.md").read_text()
        self.assertIn("2027-01-01起施行的新第55条", license)
        self.assertIn("法定例外及终审状态", license)
        self.assertNotIn("新解除权仅未来施行", license)
        self.assertNotIn("现行2019法", license)
        self.assertIn("2027-01-01前国内初审/WIPO公告异议期三个月，当日及以后两个月", assignment)
        self.assertIn("不以公告712行政处理规则替代司法解释", assignment)
        self.assertNotIn("明确未来法未生效", assignment)
