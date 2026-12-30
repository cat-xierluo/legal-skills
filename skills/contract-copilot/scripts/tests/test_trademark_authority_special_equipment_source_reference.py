"""Check scoped qualification rules and pending effective-date boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class TrademarkAuthoritySpecialEquipmentSources(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "trademark-authority-special-equipment-legal-sources.md"]
        self.assertEqual(len(rows), 3)
        self.assertEqual(len({r["file"] for r in rows}), 3)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P0" for r in rows))
        future = [r for r in rows if r.get("future_effective_on")]
        self.assertEqual(len(future), 2)
        self.assertTrue(all(r["future_effective_on"] == "2027-01-01" and "到期人工复核" in r["future_source_status"] for r in future))
        self.assertFalse(result["unmatched_bindings"])
        for name in ("technology-ip-legal-sources.md", "trademark-judicial-time-sources.md", "equipment-development-internal-contracting-legal-sources.md"):
            self.assertTrue(any(r.get("source_doc") == name for r in result["rows"]))

    def test_trademark_authority(self):
        ref = ROOT / "references"
        doc = (ref / "trademark-authority-special-equipment-legal-sources.md").read_text()
        for text in ("继承等非协议转让", "不能要求继承一概补签", "不是2027才出现的新要求", "不得许可给非集体成员", "不得在自己提供的商品上使用", "许可后3个月备案", "不能自动断定合同无效", "2027-01-01才施行"):
            self.assertIn(text, doc)
        for filename, risk, text in (("trademark-assignment.md", "权属链和处分资格不完整", "继承等移转凭证明或法律文书"), ("trademark-license.md", "许可主体授权链不完整", "集体商标不得许可非成员")):
            row = next(line for line in (ref / "contract-types/04-ip" / filename).read_text().splitlines() if line.startswith("| " + risk + " |"))
            self.assertIn(text, row)

    def test_special_equipment_role_scope(self):
        ref = ROOT / "references"
        doc = (ref / "trademark-authority-special-equipment-legal-sources.md").read_text()
        for text in ("并非所有承揽均需特种设备许可证", "检验、检测机构核准", "相应人员资格", "2022-06-01替代2019年第3号公告", "不得出厂或交付使用", "不得以合同验收替代", "民事赔偿与合同效力分别查明"):
            self.assertIn(text, doc)
        row = next(line for line in (ref / "contract-types/03-service/work-contract.md").read_text().splitlines() if line.startswith("| 承揽人资质或生产条件不足 |"))
        self.assertIn("不能套所有承揽", row)
