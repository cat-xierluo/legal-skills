"""Check mortgage priority and pledgor protection boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class SecurityPriorityPledgeRealization(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "security-priority-pledge-realization-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])

    def test_priority(self):
        ref = ROOT / "references"
        doc = (ref / "security-priority-pledge-realization-legal-sources.md").read_text()
        for marker in ("已登记优先于未登记", "未登记的抵押权按照债权比例受偿", "不能将未设立的登记生效型抵押当成有效的未登记抵押", "按登记和交付先后确定清偿顺序", "留置权例外", "未经其他抵押权人书面同意不得对其造成不利影响", "不能代替权利公示或保证受偿"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/05-guarantee/mortgage.md").read_text().splitlines() if x.startswith("| 抵押顺位和既有负担未披露 |"))
        self.assertIn("顺位变更不得违反其他权利人法定权益", row)

    def test_pledge(self):
        ref = ROOT / "references"
        doc = (ref / "security-priority-pledge-realization-legal-sources.md").read_text()
        for marker in ("债务已履行或出质人提前清偿时质权人须返还质押财产", "出质人有权要求及时行使质权", "因质权人怠于行使且造成出质人损害", "登记公示型权利质权参照该条第一款抵押权规则", "动产质权及以交付权利凭证公示的权利质权参照第二款留置规则", "不用合同通知期限替代法定时效"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/05-guarantee/pledge.md").read_text().splitlines() if x.startswith("| 实现质权触发和配合义务不足 |"))
        self.assertIn("依法返还", row)
        self.assertIn("出质人依法请求及时行使质权的权利", row)
