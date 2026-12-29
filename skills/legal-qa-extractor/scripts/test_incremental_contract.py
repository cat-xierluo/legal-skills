"""规则静态回归与内存场景模拟；不实现真实扫描或问答提取。"""

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


def simulated_round(previous, current, *, complete=True, succeeds=True):
    """以来源路径和 hash 映射模拟一次项目判定及成功提交。"""
    if not complete:
        return 0, previous.copy()
    if previous == current:
        return 0, previous.copy()
    return 1, current.copy() if succeeds else previous.copy()


class IncrementalContractTest(unittest.TestCase):
    def test_entry_points_to_single_incremental_contract(self):
        entry = (ROOT / 'SKILL.md').read_text(encoding='utf-8')
        spec = (ROOT / 'references/scan-log-spec.md').read_text(encoding='utf-8')
        self.assertIn('references/scan-log-spec.md#六增量判定与提交', entry)
        self.assertNotIn('所有文件均变化才触发', entry + spec)
        for condition in ('新增', '内容 hash 变化', '删除', '重命名'):
            self.assertIn(condition, spec)
        for protection in ('重算零次', '当前全部有效来源', '不得推进该项目', '原子替换', '扫描不完整'):
            self.assertIn(protection, spec)

    def test_synthetic_one_change_retry_and_repeat(self):
        before = {'A.md': 'hash-a', 'B.md': 'hash-b'}
        changed = {'A.md': 'hash-a', 'B.md': 'hash-b2'}
        count, failed_snapshot = simulated_round(before, changed, succeeds=False)
        self.assertEqual((count, failed_snapshot), (1, before))
        count, committed = simulated_round(failed_snapshot, changed)
        self.assertEqual((count, committed), (1, changed))
        count, unchanged = simulated_round(committed, changed)
        self.assertEqual((count, unchanged), (0, changed))

    def test_synthetic_delete_rename_move_and_incomplete(self):
        before = {'A.md': 'a', 'B.md': 'b'}
        for current in ({'A.md': 'a'}, {'A.md': 'a', 'D.md': 'b'}):
            with self.subTest(current=current):
                count, committed = simulated_round(before, current)
                self.assertEqual((count, committed), (1, current))
        other = {'C.md': 'c'}
        self.assertEqual(simulated_round(before, {'A.md': 'a'})[0], 1)
        self.assertEqual(simulated_round(other, {'C.md': 'c', 'B.md': 'b'})[0], 1)
        self.assertEqual(simulated_round(before, {'A.md': 'a'}, complete=False), (0, before))

    def test_failed_result_and_record_commit_leave_all_success_fields(self):
        original = {
            'sources': {'A.md': 'a', 'B.md': 'b'}, 'last_extracted': 'old',
            'output_file': 'old-result.md', 'qa_count': 2, 'archived': [],
            'last_scanned': 'old-scan',
        }
        changed = {'A.md': 'a', 'B.md': 'new'}
        for failed_stage in ('result', 'record'):
            with self.subTest(failed_stage=failed_stage):
                snapshot = dict(original)
                count, saved_sources = simulated_round(snapshot['sources'], changed, succeeds=False)
                self.assertEqual(count, 1)
                snapshot['sources'] = saved_sources
                self.assertEqual(snapshot, original)
                self.assertEqual(simulated_round(snapshot['sources'], changed)[0], 1)

    def test_documented_scenarios_cover_commit_boundary(self):
        sample = (ROOT / 'assets/benchmarks/09-incremental-project.md').read_text(encoding='utf-8')
        for scenario in ('第二份变化', '失败再试', '删除与重命名', '不完整与空结果', '快照竞争'):
            self.assertIn(scenario, sample)
        self.assertIn('不代表已执行真实定时扫描', sample)


if __name__ == '__main__':
    unittest.main()
