"""金融借款/信用卡/融资租赁：真实 CLI 独立问题行及原始方框 run 回归。"""
from pathlib import Path
import re
import tempfile
import unittest

from test_checkbox_run_preservation import W, run_layout, runs, table_shape, text

CASES = {
    '08-loan': ('4. 是否主张担保权利', '5. 是否主张实现债权的费用', '明细：'),
    '10-creditcard': ('3. 是否主张担保权利', '4. 是否主张实现债权的费用', '费用明细：'),
    '12-lease-finance': ('6. 是否主张担保权利', '7. 是否主张实现债权的费用', '费用明细：'),
}


def normalize(label):
    return re.sub(r'\s+', '', label)


def row_index(root, label):
    matches = [i for i, row in enumerate(root.iter(W+'tr'))
               if len(row.findall(W+'tc')) == 2
               and normalize(text(row.findall(W+'tc')[0])) == normalize(label)]
    if len(matches) != 1:
        raise AssertionError(f'问题行不唯一：{label}')
    return matches[0]


def answers(root, index):
    row = list(root.iter(W+'tr'))[index]
    return list(row.findall(W+'tc')[1].iter(W+'p'))


def checkbox_runs(paragraph):
    return [(i, attrs) for i, (s, attrs) in enumerate(runs(paragraph)) for c in s if c in '□☑']


class FinanceClaimCheckboxes(unittest.TestCase):
    def test_independent_explicit_true_false_and_unknown_in_three_real_templates(self):
        vectors = (
            (True, True, False),
            (True, False, False),
            (False, True, False),
            (False, False, False),
            (None, '未知', True),
            ('false', 1, True),
            (True, True, True),
        )
        with tempfile.TemporaryDirectory(prefix='ecg-finance-claims-') as tmp:
            directory = Path(tmp)
            for case, (guarantee, expense, expense_label) in CASES.items():
                baseline = run_layout(case, {}, directory, case+'-baseline')
                gidx, eidx = row_index(baseline, guarantee), row_index(baseline, expense)
                b_rows = list(baseline.iter(W+'tr'))
                for i, (g, e, detail) in enumerate(vectors):
                    with self.subTest(case=case, guarantee=g, expense=e, detail=detail):
                        request = {'担保权利': {'勾选': g}, '实现债权费用': {'勾选': e}}
                        if detail:
                            request['担保权利']['内容'] = '合成担保说明'
                            request['实现债权费用']['明细' if expense_label == '明细：' else '费用明细'] = '合成费用说明'
                        root = run_layout(case, {'诉讼请求': request}, directory, f'{case}-{i}')
                        self.assertEqual(table_shape(root), table_shape(baseline))
                        actual_rows = list(root.iter(W+'tr'))
                        self.assertEqual(len(actual_rows), len(b_rows))
                        # 其他任何问题行、选项框和内容均不得受到本次两字段影响。
                        for j, (before, after) in enumerate(zip(b_rows, actual_rows)):
                            if j not in (gidx, eidx):
                                self.assertEqual(text(after), text(before), (case, j))
                        for idx, state, label, value in ((gidx, g, '内容：', '合成担保说明'),
                                                         (eidx, e, expense_label, '合成费用说明')):
                            before, after = answers(baseline, idx), answers(root, idx)
                            self.assertEqual(len(before), 2)
                            self.assertEqual(len(after), 2)
                            expected = [text(p) for p in before]
                            if state is True:
                                expected[0] = expected[0].replace('是□', '是☑', 1)
                                if detail:
                                    expected[0] = expected[0].replace(label, label+value, 1)
                            elif state is False:
                                expected[1] = expected[1].replace('否□', '否☑', 1)
                            self.assertEqual([text(p) for p in after], expected)
                            for old, new in zip(before, after):
                                self.assertEqual(checkbox_runs(new), checkbox_runs(old))
                                if not detail or state is not True:
                                    self.assertEqual([(s.replace('☑', '□'), attrs) for s, attrs in runs(new)],
                                                     [(s.replace('☑', '□'), attrs) for s, attrs in runs(old)])


if __name__ == '__main__':
    unittest.main()
