"""Check housing delivery and new-property handover rule boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class HousingDeliveryPropertyHandover(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "housing-delivery-property-handover-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        for name in ("realestate-sale-land-legal-sources.md", "housing-property-legal-sources.md"):
            self.assertTrue(any(r.get("source_doc") == name for r in result["rows"]))

    def test_sale_delivery(self):
        ref = ROOT / "references"
        doc = (ref / "housing-delivery-property-handover-legal-sources.md").read_text()
        for marker in ("未说明的应按样板房一致交付", "住宅质量保证书和住宅使用说明书", "非个人二手房交易", "不以一项资料缺失认定合同当然无效或一律退房"):
            self.assertIn(marker, doc)
        row = next(line for line in (ref / "contract-types/01-sale/commercial-housing.md").read_text().splitlines() if line.startswith("| 附件资料和交付标准锁定不足 |"))
        self.assertIn("未说明差异时应与样板房一致", row)

    def test_property_timing_and_roles(self):
        ref = ROOT / "references"
        doc = (ref / "housing-delivery-property-handover-legal-sources.md").read_text()
        for marker in ("交付使用15日前完成查验", "现场查验20日前移交资料", "签订后10日内建设单位办理交接", "自交接后30日内办理备案", "书面通知建设单位解决并组织物业复验", "前期合同终止时物业服务企业向业委会移交上述资料，是另一法律关系", "承接查验档案归全体业主所有", "非允许无条件接管"):
            self.assertIn(marker, doc)
        row = next(line for line in (ref / "contract-types/03-service/property-management.md").read_text().splitlines() if line.startswith("| 前期物业移交安排不足 |"))
        self.assertIn("新建物业承接与后续物业终止移交分开", row)
