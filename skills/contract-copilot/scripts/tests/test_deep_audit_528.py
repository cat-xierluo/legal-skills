"""Regression cases for audit-G528 F1–F5, using only synthetic plans and DOCX."""
import copy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.review.action_executor import apply_finding
from scripts.review.delivery_gate import plan_fingerprint, record_results, review_identity
from scripts.report.reporting import render_review_report
from scripts.tests import test_delivery_gate as helpers
from scripts.tests.test_delivery_gate import (
    GATED_PLAN, docx_parts, finding, gated_plan, sort,
)


class Audit528Tests(unittest.TestCase):
    def test_pending_critical_requires_linked_condition_and_noncritical_can_sign(self):
        item = finding('R001', 'text_defect', 'P1', title='合同总价不一致', risk='总价与明细不一致', action='replace', replacement_text='虚构金额')
        plan = gated_plan([item])
        plan['summary']['core_conclusion'] = '可签'
        self.assertIn('结论待定', sort(plan)['conclusion'])
        plan['summary']['core_conclusion'] = '有条件可签'
        item['signing_precondition'] = plan['summary']['signing_preconditions'][0]
        self.assertIn('结论待定', sort(plan)['conclusion'])
        item['signing_fact_review'] = {
            'confirmed': True, 'reviewer': '测试律师', 'evidence_reference': '虚构核验记录第1项',
            'gap': item['risk'], 'condition': item['signing_precondition'],
            'reason': '签署前核对并统一明细与总价，消除已发现的金额差异',
        }
        self.assertIn('结论待定', sort(plan)['conclusion'])
        item['signing_fact_review']['gap'] = '无关缺口'
        self.assertIn('结论待定', sort(plan)['conclusion'])
        noncritical = finding('R001', 'text_defect', 'P1', title='内部归档编号待核', risk='内部归档编号待核')
        plan = gated_plan([noncritical])
        plan['summary']['core_conclusion'] = '可签'
        self.assertIn('结论待定', sort(plan)['conclusion'])
        noncritical['signing_fact_review'] = {
            'confirmed': True, 'reviewer': '测试律师', 'evidence_reference': '虚构归档说明',
            'gap': noncritical['risk'], 'reason': '仅内部归档使用，不影响双方交易条件',
        }
        self.assertIn('结论待定', sort(plan)['conclusion'])

    def test_client_subject_and_neutral(self):
        plan = gated_plan([finding('R001', 'text_defect')], client_name='委托公司')
        with self.assertRaises(ValueError): review_identity(plan)
        plan['meta']['client_relationship'] = '委托公司系甲公司母公司，受托审查甲方合同'
        self.assertEqual('委托公司', review_identity(plan)['client_name'])
        with self.assertRaises(ValueError): review_identity(plan, client_name='另一公司')
        plan['meta']['preassessment']['party_role'] = '中立'
        self.assertEqual('中立', review_identity(plan)['party_role'])

    def test_unknown_actions_all_destinations_and_direct_executor(self):
        for kind, level in [('text_defect','P1'), ('formal','P2'), ('material_gap','P2'), ('mechanism_suggestion','P2'), ('commercial','P2'), ('negotiation_ask','P2')]:
            with self.subTest(kind=kind):
                item = finding('R001', kind, level, action='typo_unknown', report_only=True)
                plan = gated_plan([item], pre={'expected_items': {'low':0,'high':5,'basis':'合成测试'}})
                with self.assertRaisesRegex(ValueError, 'action'): sort(plan)
        for value in ['typo_unknown', 42]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError): apply_finding(None, {'action':value,'report_only':True})

    def test_reference_summary_distinguishes_executed_and_planned(self):
        plan = gated_plan([finding('R001','text_defect'), finding('R002','mechanism_suggestion','P2')])
        delivery = sort(plan)
        self.assertIn('实际结果尚未核验', render_review_report(plan, delivery=delivery))
        record_results(delivery, [{'id':'R002','status':'report_only','action':'comment','message':'未找到'}])
        report = render_review_report(plan, delivery=delivery)
        self.assertIn('实际批注成功 0 项、未批注 1 项、无法核验 0 项', report)
        self.assertIn('仅列示', report)
        delivery = sort(plan)
        record_results(delivery, [])
        self.assertIn('无法核验 1 项', render_review_report(plan, delivery=delivery))

    def test_both_entrypoints_and_execution_identity(self):
        helper = helpers.DeliveryGateEndToEndTests('runTest')
        with TemporaryDirectory() as temp:
            root=Path(temp); plan=copy.deepcopy(GATED_PLAN)
            run=helper._run(root,plan)
            self.assertEqual(0,run.returncode,run.stderr)
            log=json.loads((root/'execution.json').read_text())
            report=helper._report(root,'--execution',str(root/'execution.json'),'--revised-docx',str(root/'revised.docx'),'--output-docx',str(root/'regenerated.docx'))
            self.assertEqual(0,report.returncode,report.stderr)
            regenerated=(root/'report-standalone.md').read_text()
            self.assertIn('审查人：测试律师',regenerated)
            self.assertIn('所属机构/公司：测试机构',regenerated)
            self.assertEqual('测试律师',log['reviewer_profile']['author'])
            self.assertIn('测试律师',docx_parts(root/'revised.docx')['word/comments.xml'])
            self.assertIn('测试律师',docx_parts(root/'regenerated.docx')['docProps/core.xml'])
            plan['meta']['reviewer']='其他审查人'
            # Bind a synthetic matching log to the changed plan; identity conflict must still fail.
            (root/'plan.json').write_text(json.dumps(plan,ensure_ascii=False),encoding='utf-8')
            log['delivery']['plan_fingerprint'] = plan_fingerprint(plan)
            (root/'execution.json').write_text(json.dumps(log,ensure_ascii=False),encoding='utf-8')
            mismatch=helper._report(root,'--execution',str(root/'execution.json'),'--revised-docx',str(root/'revised.docx'))
            self.assertNotEqual(0,mismatch.returncode)
            self.assertIn('不一致',mismatch.stderr)
            run=helper._run(root,plan)
            self.assertNotEqual(0,run.returncode)
            self.assertIn('身份不一致',run.stderr)

    def test_unknown_action_rejected_by_both_clis_no_enrich(self):
        helper = helpers.DeliveryGateEndToEndTests('runTest')
        with TemporaryDirectory() as temp:
            root=Path(temp); plan=copy.deepcopy(GATED_PLAN)
            plan['findings'][2].update(action='typo_unknown', report_only=True)
            result=helper._run(root,plan,'--no-enrich-plan')
            self.assertNotEqual(0,result.returncode)
            self.assertIn('action',result.stderr)
            report=helper._report(root)
            self.assertNotEqual(0,report.returncode)
            self.assertIn('action',report.stderr)

    def test_invalid_actions_in_both_cli_entrypoints_by_destination(self):
        helper = helpers.DeliveryGateEndToEndTests('runTest')
        for kind, level in [('text_defect','P1'), ('formal','P2'), ('material_gap','P2'), ('mechanism_suggestion','P2'), ('commercial','P2'), ('negotiation_ask','P2')]:
            for no_enrich in (False, True):
                with self.subTest(kind=kind, no_enrich=no_enrich), TemporaryDirectory() as temp:
                    root=Path(temp); plan=copy.deepcopy(GATED_PLAN)
                    item=finding('R099',kind,level,action='typo_unknown',report_only=True,needs_confirmation=True)
                    plan['findings'].append(item)
                    args=('--no-enrich-plan',) if no_enrich else ()
                    result=helper._run(root,plan,*args)
                    self.assertNotEqual(0,result.returncode)
                    self.assertIn('action',result.stderr)
                    report=helper._report(root)
                    self.assertNotEqual(0,report.returncode)
                    self.assertIn('action',report.stderr)

    def test_party_sources_merge_conflicts_and_agent_relationship(self):
        plan = gated_plan([finding('R001', 'text_defect')], client_name='委托公司')
        plan['summary']['parties'] = {'party_b': '乙公司'}
        plan['meta']['parties'] = {'party_a': '甲公司'}
        with self.assertRaises(ValueError):
            review_identity(plan)
        plan['meta']['client_relationship'] = '委托公司委托律师审查其子公司甲公司的合同'
        self.assertEqual('委托公司', review_identity(plan)['client_name'])
        self.assertIn('我方主体：甲公司', render_review_report(plan))
        plan['summary']['party_a'] = '冲突公司'
        with self.assertRaisesRegex(ValueError, '主体来源互相矛盾'):
            sort(plan)
        plan['meta']['preassessment']['party_role'] = '中立'
        with self.assertRaisesRegex(ValueError, '主体来源互相矛盾'):
            sort(plan)
        del plan['summary']['party_a']
        plan['meta']['preassessment']['party_role'] = '乙方'
        self.assertIn('我方主体：乙公司', render_review_report(plan))

    def test_critical_fact_cli_and_report_reproduction(self):
        helper = helpers.DeliveryGateEndToEndTests('runTest')
        with TemporaryDirectory() as temp:
            root = Path(temp)
            plan = copy.deepcopy(GATED_PLAN)
            plan['findings'] = [plan['findings'][0]]
            item = plan['findings'][0]
            item.update(risk_level='P1', fact_status='pending', signing_critical=False,
                        signing_critical_reason='随意理由')
            plan['summary'].update(overall_risk='中风险', core_conclusion='可签')
            run = helper._run(root, plan)
            self.assertEqual(0, run.returncode, run.stderr)
            self.assertIn('核心结论：结论待定', (root / 'report.md').read_text())
            plan['summary']['core_conclusion'] = '有条件可签'
            item['signing_critical'] = True
            item['signing_precondition'] = '填入交货地址'
            plan['summary']['signing_preconditions'] = ['填入交货地址']
            item['signing_fact_review'] = {'confirmed': True, 'reviewer': '测试律师',
                'evidence_reference': '虚构记录', 'gap': item['risk'],
                'condition': '填入交货地址', 'reason': '随意理由'}
            run = helper._run(root, plan)
            self.assertEqual(0, run.returncode, run.stderr)
            report = (root / 'report.md').read_text()
            self.assertIn('结论待定', report)
            self.assertNotIn('核心结论：有条件可签', report)
            log = json.loads((root / 'execution.json').read_text())
            self.assertEqual('comment', log['results'][0]['action'])
            self.assertIn('word/comments.xml', docx_parts(root / 'revised.docx'))
            regenerated = helper._report(root, '--execution', str(root / 'execution.json'),
                                        '--revised-docx', str(root / 'revised.docx'))
            self.assertEqual(0, regenerated.returncode, regenerated.stderr)
            self.assertIn('结论待定', (root / 'report-standalone.md').read_text())

    def test_ungated_null_and_empty_actions_default_to_comment(self):
        helper = helpers.DeliveryGateEndToEndTests('runTest')
        for action in (None, ''):
            with self.subTest(action=action), TemporaryDirectory() as temp:
                root = Path(temp)
                plan = copy.deepcopy(GATED_PLAN)
                plan.pop('review_gate_version')
                plan['findings'] = [plan['findings'][1]]
                plan['findings'][0]['action'] = action
                result = helper._run(root, plan, '--no-enrich-plan')
                self.assertEqual(0, result.returncode, result.stderr)
                execution = json.loads((root / 'execution.json').read_text())
                self.assertEqual('comment', execution['results'][0]['action'])
                self.assertEqual('applied', execution['results'][0]['status'])
                self.assertIn('word/comments.xml', docx_parts(root / 'revised.docx'))

    def test_cross_container_subject_cli_and_regeneration(self):
        helper = helpers.DeliveryGateEndToEndTests('runTest')
        with TemporaryDirectory() as temp:
            root = Path(temp)
            plan = copy.deepcopy(GATED_PLAN)
            plan['summary']['parties'] = {'party_b': '乙公司'}
            plan['meta']['parties'] = {'party_a': '异公司'}
            run = helper._run(root, plan)
            self.assertNotEqual(0, run.returncode)
            self.assertIn('client_relationship', run.stderr)
            plan['meta']['client_relationship'] = '甲公司委托审查异公司签署的合同'
            run = helper._run(root, plan)
            self.assertEqual(0, run.returncode, run.stderr)
            self.assertIn('我方主体：异公司', (root / 'report.md').read_text())
            regenerated = helper._report(root, '--execution', str(root / 'execution.json'),
                                        '--revised-docx', str(root / 'revised.docx'))
            self.assertEqual(0, regenerated.returncode, regenerated.stderr)
            self.assertIn('我方主体：异公司', (root / 'report-standalone.md').read_text())
            plan['summary']['party_a'] = '第三公司'
            run = helper._run(root, plan)
            self.assertNotEqual(0, run.returncode)
            self.assertIn('主体来源互相矛盾', run.stderr)

    def test_pending_high_risk_synonym_and_forged_review_both_entrypoints(self):
        helper = helpers.DeliveryGateEndToEndTests('runTest')
        for level in ('P0', 'P1'):
            for conclusion in ('可签', '有条件可签', '不建议签'):
                with self.subTest(level=level, conclusion=conclusion), TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    plan = copy.deepcopy(GATED_PLAN)
                    plan['findings'] = [plan['findings'][0]]
                    item = plan['findings'][0]
                    item.update(risk_level=level, title='10万元与9.5万元存在差异',
                                risk='10万元与9.5万元不同', fact_status='pending',
                                signing_critical=False, signing_critical_reason='自称非关键',
                                action='comment', target_text='壹拾万元')
                    item['signing_fact_review'] = {
                        'confirmed': True, 'reviewer': '虚构律师', 'evidence_reference': '虚构资料',
                        'gap': item['risk'], 'reason': '虚构复核结论',
                    }
                    plan['summary'].update(overall_risk='中风险', core_conclusion=conclusion)
                    run = helper._run(root, plan, '--no-enrich-plan')
                    self.assertEqual(0, run.returncode, run.stderr)
                    self.assertIn('核心结论：结论待定', (root / 'report.md').read_text())
                    log = json.loads((root / 'execution.json').read_text())
                    self.assertEqual(('comment', 'applied'), (log['results'][0]['action'], log['results'][0]['status']))
                    self.assertIn('word/comments.xml', docx_parts(root / 'revised.docx'))
                    report = helper._report(root, '--execution', str(root / 'execution.json'),
                                            '--revised-docx', str(root / 'revised.docx'))
                    self.assertEqual(0, report.returncode, report.stderr)
                    self.assertIn('核心结论：结论待定', (root / 'report-standalone.md').read_text())

    def test_pending_explicit_critical_p2_and_low_risk_formal_positive(self):
        critical = finding('R001', 'text_defect', 'P2', signing_critical=True,
                           fact_status='pending', title='未确认的交易条件')
        plan = gated_plan([critical])
        plan['summary'].update(overall_risk='低风险', core_conclusion='可签')
        self.assertIn('结论待定', sort(plan)['conclusion'])
        formal = finding('R001', 'formal', 'P2', title='归档标签格式待核',
                         risk='内部标签格式待确认', fact_status='pending')
        plan = gated_plan([formal], pre={'expected_items': {'low': 0, 'high': 3, 'basis': '合成测试'}})
        plan['summary'].update(overall_risk='低风险', core_conclusion='可签')
        self.assertEqual('可签', sort(plan)['conclusion'])
        helper = helpers.DeliveryGateEndToEndTests('runTest')
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = helper._run(root, plan, '--no-enrich-plan')
            self.assertEqual(0, run.returncode, run.stderr)
            self.assertIn('核心结论：可签', (root / 'report.md').read_text())
            report = helper._report(root)
            self.assertEqual(0, report.returncode, report.stderr)
            self.assertIn('核心结论：可签', (root / 'report-standalone.md').read_text())
