"""22 合理费用总框及各凭证框，真实 CLI 独立 OOXML 回归。"""
from pathlib import Path
import tempfile
import unittest

from test_checkbox_run_preservation import W, run_layout, runs, table_shape, text

FEES = ('律师费', '取证费', '差旅费')


def fee_paragraphs(root):
    for row in root.iter(W+'tr'):
        cells = row.findall(W+'tc')
        if len(cells) == 2 and text(cells[0]).strip() == '3. 支付合理费用':
            return [p for p in cells[1].iter(W+'p') if '凭证：' in text(p)]
    raise AssertionError('缺少合理费用原模板问题行')


def boxes(paragraph):
    return [(i, props, c) for i, (s, props) in enumerate(runs(paragraph))
            for c in s if c in '□☑']


class CopyrightFeeCheckboxes(unittest.TestCase):
    def test_distinct_total_and_receipt_boxes_in_real_cli(self):
        with tempfile.TemporaryDirectory(prefix='ecg-22-fees-') as tmp:
            directory = Path(tmp)
            baseline = run_layout('22-copyright', {}, directory, 'empty')
            untouched = fee_paragraphs(baseline)
            self.assertEqual(len(untouched), 3)
            amounts = {fee: {'金额': str((i+1)*100)} for i, fee in enumerate(FEES)}
            unknown_root = run_layout('22-copyright', {'诉讼请求': amounts}, directory, 'unknown')
            unknown = fee_paragraphs(unknown_root)
            self.assertEqual([text(p).count('☑') for p in unknown], [1, 0, 0])
            self.assertTrue(text(unknown[0]).startswith('有☑'))
            for p in unknown:
                self.assertIn('凭证：有□   无□', text(p))
            for index, selections in enumerate(((True, False, None), (False, None, True),
                                                 (None, True, False), ('未知', 'false', 1))):
                request = {fee: {**amounts[fee], '凭证': value}
                           for fee, value in zip(FEES, selections)}
                root = run_layout('22-copyright', {'诉讼请求': request}, directory, str(index))
                self.assertEqual(table_shape(root), table_shape(baseline))
                actual = fee_paragraphs(root)
                for i, (p, before, checked) in enumerate(zip(actual, unknown, selections)):
                    expected = text(before)
                    if checked is True:
                        expected = expected.replace('凭证：有□', '凭证：有☑')
                    elif checked is False:
                        expected = expected.replace('凭证：有□   无□', '凭证：有□   无☑')
                    self.assertEqual(text(p), expected)
                    # The same amount-only output supplies the original run location
                    # and formatting for each box; only the selected glyph may differ.
                    self.assertEqual([(j, props) for j, props, _ in boxes(p)],
                                     [(j, props) for j, props, _ in boxes(before)])
                    self.assertEqual([(s.replace('☑', '□'), props) for s, props in runs(p)],
                                     [(s.replace('☑', '□'), props) for s, props in runs(before)])

    def test_shared_fee_rule_preserves_receipt_boxes_in_other_template_layouts(self):
        # 23 合并段落、27 独立凭证段，四格空白均按原字体/间距保留。
        with tempfile.TemporaryDirectory(prefix='ecg-ip-fee-layouts-') as tmp:
            directory = Path(tmp)
            for i, case in enumerate(('23-trademark', '27-tradesecret')):
                with self.subTest(case=case):
                    roots = [run_layout(case, {'诉讼请求': {'律师费': {'凭证': value}}},
                                        directory, f'{i}-{value}')
                             for value in (None, True, False)]
                    paragraphs = [next(p for p in root.iter(W+'p') if '律师费凭证：' in text(p))
                                  for root in roots]
                    before, yes, no = paragraphs
                    self.assertIn('凭证：有□    无□', text(before))
                    self.assertEqual(text(yes), text(before).replace('凭证：有□', '凭证：有☑'))
                    self.assertEqual(text(no), text(before).replace('凭证：有□    无□', '凭证：有□    无☑'))
                    for root, p in zip(roots[1:], paragraphs[1:]):
                        self.assertEqual(table_shape(root), table_shape(roots[0]))
                        self.assertEqual([(s.replace('☑', '□'), props) for s, props in runs(p)],
                                         [(s.replace('☑', '□'), props) for s, props in runs(before)])

    def test_other_fee_does_not_assert_attorney_receipt(self):
        with tempfile.TemporaryDirectory(prefix='ecg-22-single-fee-') as tmp:
            directory = Path(tmp)
            root = run_layout('22-copyright', {'诉讼请求': {'取证费': {'金额':'200', '凭证':False}}},
                              directory, 'only-evidence')
            attorney, evidence, travel = (text(p) for p in fee_paragraphs(root))
            self.assertTrue(attorney.startswith('有☑'))
            self.assertIn('律师费凭证：有□   无□', attorney)
            self.assertIn('取证费凭证：有□   无☑', evidence)
            self.assertIn('差旅费凭证：有□   无□', travel)


if __name__ == '__main__':
    unittest.main()
