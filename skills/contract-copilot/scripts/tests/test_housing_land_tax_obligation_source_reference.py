"""Check housing and land tax obligation boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class HousingLandTaxObligation(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result['rows'] if r.get('source_doc') == 'housing-land-tax-obligation-legal-sources.md']
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r['status'] == '待核验' and r['level'] == 'P1' for r in rows))
        self.assertFalse(result['unmatched_bindings'])
        self.assertTrue(any(r.get('source_doc') == 'housing-price-planning-legal-sources.md' for r in result['rows']))

    def test_housing_tax_time(self):
        doc = (ROOT / 'references/housing-land-tax-obligation-legal-sources.md').read_text()
        for marker in ('2026-01-01施行', '不含个体工商户中的一般纳税人', '购买不足2年的住房按3%', '不能用增值税持有2年条件替代个税', '承受方是契税纳税人', '不自动把2026税率回溯旧交易'):
            self.assertIn(marker, doc)
        row = next(x for x in (ROOT / 'references/contract-types/01-sale/secondhand-housing.md').read_text().splitlines() if x.startswith('| 税费承担和交易成本口径不清 |'))
        self.assertIn('不以分担约定改变法定义务', row)

    def test_land_transaction_roles(self):
        doc = (ROOT / 'references/housing-land-tax-obligation-legal-sources.md').read_text()
        for marker in ('土地所有者出让土地使用权', '不等于普通第三人转让土地使用权一概免征', '闲置费为非税收入', '合同商业负担不改变行政决定', '违法恶意囤地'):
            self.assertIn(marker, doc)
        for file, risk in [('land-grant.md', '税费承担边界不清'), ('land-transfer.md', '税费和历史欠费承担不清')]:
            row = next(x for x in (ROOT / 'references/contract-types/10-real-estate' / file).read_text().splitlines() if x.startswith(f'| {risk} |'))
            self.assertIn('housing-land-tax-obligation-legal-sources.md', row)
