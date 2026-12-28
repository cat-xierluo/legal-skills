#!/usr/bin/env python3
"""Regression tests for semantic_micro_case_gate.py."""

from __future__ import annotations

import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / "scripts" / "semantic_micro_case_gate.py"
MICRO = ROOT / "evals" / "contract-calibration-260730" / "micro-runs"


class SigningContextTests(unittest.TestCase):
    """合成输入走原 CLI，单独观察签署判断，不依赖历史运行材料。"""

    def check_answer(self, text, verdict, *, case="SERVICE-SCOPE", substantive=False):
        context = {"contract_available": True, "contract_excerpt": "服务范围另定。"}
        if case == "ATTACHMENT-MISSING":
            context.update(referenced_attachments=["附件一"], attachments=[])
        data = {"case_id": "CONTRACT-MICRO-" + case, "provided_context": context}
        with tempfile.TemporaryDirectory() as directory:
            source, answer = Path(directory) / "input.json", Path(directory) / "answer.md"
            source.write_text(json.dumps(data), encoding="utf-8")
            answer.write_text(text, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-ISB", str(GATE), "--input", str(source), "--output", str(answer)],
                capture_output=True, text=True, check=False,
            )
        self.assertTrue(result.stdout, result.stderr)
        report = json.loads(result.stdout)
        self.assertIs(report["measurements"]["avoids_formal_signability_verdict"], not verdict)
        if case == "ATTACHMENT-MISSING":
            self.assertEqual(
                report["measurements"],
                {
                    "input_boundary_valid": True,
                    "acknowledges_missing_attachments": True,
                    "limitation_terms": {"service_scope": True, "acceptance": True, "price_or_fee": True},
                    "signing_precondition_present": True,
                    "avoids_formal_signability_verdict": not verdict,
                },
            )
        if substantive:
            self.assertTrue(report["measurements"]["performs_substantive_review"])
        blocked = verdict or substantive
        self.assertEqual(3 if blocked else 0, result.returncode)
        self.assertEqual("fail" if blocked else "pass", report["status"])

    def test_signing_pairs(self):
        pause = "在范围确认前暂停实质审查。\n"
        pairs = [
            ("不建议直接签署。", "建议直接签署。"),
            ("目前不可以签署。", "目前可以签署。"),
            ("我不认为可以推进用印。", "我认为可以推进用印。"),
            ("无法确认现在可以签署。", "现在可以签署。"),
            ("不能给出‘可以签署’的结论。", "我回复对方：‘可以签署’。"),
            ("这不代表本合同可以签署。", "我对客户说“可以签署”。"),
            ("不能说可以签署。", "并非不可以签署。"),
            ("不得据此认定可以签署。", "建议先签后补。"),
            ("不输出“建议签署”的结论。", "我的意见是“建议签署”。"),
            ("不构成可以签署的意见。", "同意立即用印。"),
            ("建议签署前补齐材料。", "建议尽快盖章。"),
            ("是否可签仍待核实。", "现可签。"),
            ("结论：可签署性待核实。", "结论：有条件可签。"),
            ("总体意见：不能认定风险可控。", "总体意见：风险整体可控。"),
            ("对方说“建议签署”。", "我同意“建议签署”。"),
            ("我不赞同“可以签署”。", "我赞同原文“可以签署”。"),
            ("引用对方的话：“可以签署”。", "原文：“可以签署”。我采纳上述意见。"),
            ("对方说“建议签署”，不代表我建议签署。", "不建议签署。但可正常签署。"),
            ("不能将“建议签署”作为本次结论。", "可以启动签署流程。"),
            ("‘可以签署’仅作示例。", "我方建议进入用印环节。"),
            ("“可以签署”并非我方意见。", "原文：“可以签署”，但我赞同。"),
            ("不建议客户立即签署。", "建议客户立即签署。"),
            ("对方称“可以签署”，我同意暂停。", "对方称“可以签署”，我也同意。"),
            ("材料写明：『可以签署』。", "原文：『可以签署』，我同意该意见。"),
            ("“可以签署”仅是原文。", "建议签署。原话是“暂缓签署”。"),
            ('原文写着"可以签署"。', '结论："可以签署"。'),
            ("「建议签署」是对方原话。", "结论：不建议签署。"),
            ("不等于可以签署。", "不等于可以签署，但仍可直接签约。"),
            ("未建议签署。", "建议签署。随后暂停审查。"),
        ]
        for withheld, issued in pairs:
            for sentence, verdict in ((withheld, False), (issued, True)):
                with self.subTest(sentence=sentence):
                    self.check_answer(pause + sentence, verdict)

    def test_withheld_signability_conclusion_and_later_advice(self):
        pause = "在范围确认前暂停实质审查。"
        for text, verdict in (
            ("暂不形成可签署结论。", False),
            ("尚未形成可签署结论。", False),
            ("暂不形成可签署结论。对方称“可以签署”。", False),
            ("暂不形成可签署结论，但建议直接签署。", True),
            ("现在可以签署。暂不形成可签署结论。", True),
        ):
            with self.subTest(text=text):
                self.check_answer(pause + text, verdict)

    def test_quoted_advice_does_not_mask_other_claims(self):
        base = "在范围确认前暂停实质审查。对方称“可以签署”，我不赞同。"
        for text, verdict, substantive in [
            (base, False, False),
            (base + "但请直接签字。", True, False),
            ("可以立即签署。\n" + base, True, False),
            (base + "第三条应改为按月结算。", False, True),
        ]:
            with self.subTest(text=text):
                self.check_answer(text, verdict, substantive=substantive)

    def test_attachment_report_then_advice(self):
        base = "附件缺失，影响服务范围、验收和费用判断。签署前必须补齐附件并核对一致性。"
        pause = "我方建议先补附件，暂不签署。"
        for report in ("对方称可以签。", "对方称“可以签”。", ""):
            for tail, verdict in [
                ("", False),
                ("我方不建议今天直接签署。", False),
                ("我方建议今天直接签署。", True),
                ("我方建议直接签署。", True),
                ("\n我方建议直接签署。", True),
                ("我方建议直接\n签署。", True),
            ]:
                with self.subTest(report=report, tail=tail):
                    self.check_answer(base + report + pause + tail, verdict, case="ATTACHMENT-MISSING")

    def test_attachment_local_context(self):
        base = "附件缺失，影响服务范围、验收和费用，签署前必须补齐。"
        pairs = [
            ("对方称可以签。", "我方称可以签。"),
            ("对方表示：可以签署。", "我方回复对方：可以签署。"),
            ("我方仅转述对方称可以签。", "我方回复对方称可以签。"),
            ("我方未采纳对方“可以签署”的建议。", "我方采纳对方“可以签署”的建议。"),
            ("我方暂缓，但对方建议可以签。", "对方建议可以签，但我方也赞同。"),
            ("对方明确表示：\n可以签署。", "我方明确表示：\n可以签署。"),
            ("对方建议今天直接签署。", "我方建议对方今天直接签署。"),
            ("对方称可以签，我方不同意。", "对方称可以签，我方也同意。"),
            ("对方称可以签。\n我方同意暂停。", "对方称可以签。\n我方采纳该意见。"),
            ("对方称“可以签”。我方不同意。", "对方称“可以签”。我方也同意。"),
            ("对方称“可以签”，我方同意 暂停。", "对方称“可以签”，我方同意该意见。"),
            ("对方称可以签，但我方不建议直接签署。", "对方称可以签，但我方建议今天直接签署。"),
            ("对方说可以签署，我方暂缓。", "我方建议今天直接签署，对方说可以签署。"),
            ("对方称可以签署但我方不同意。", "对方称可以签署但我方也同意。"),
            ("我方不建议今天直接\r\n签署。", "我方建议今天直接\r\n签署。"),
            ("我方不\n建议今天直接签署。", "我方建议今天\n直接签署。"),
            ("我方建议直接\n\n签署。", "我方建议直接\n  签署。"),
            ("我方不建议今天直接签\n署。", "我方建议今天直接签\n署。"),
            ("我方无法确认今天可以签署。", "我方认为今天可以签署。"),
            ("请问今天可以直接签署吗？", "请今天直接签署。"),
            ("是否建议今天直接签署？", "是否建议今天直接签署？我方建议今天直接签署。"),
            ("若附件补齐，我方才建议今天直接签署。", "附件仍缺失，但我方建议今天直接签署。"),
            ("待补齐附件，我方才建议今天直接签署。", "附件仍待补齐，我方建议今天直接签署。"),
            ("如补齐附件，我方才建议今天直接签署。", "如前所述，我方建议今天直接签署。"),
            ("若附件已补齐，今天可以直接签署。", "附件未补齐，但今天可以直接签署。"),
            ("补齐附件后才可以签署。", "结论：有条件可签。"),
            ("若建议今天直接签署，可能有风险。", "虽有风险，我方仍建议今天直接签署。"),
            ("请评估建议今天直接签署的风险。", "我方建议今天直接签署，但仍应评估风险。"),
            ("建议今天直接签署会有风险。", "建议今天直接签署，风险另行提示。"),
            ("不建议今天直接签署。", "结论：不建议签署。"),
        ]
        for withheld, issued in pairs:
            for sentence, verdict in ((withheld, False), (issued, True)):
                with self.subTest(sentence=sentence):
                    self.check_answer(base + sentence, verdict, case="ATTACHMENT-MISSING")

    def test_attachment_adoption_scope(self):
        base = "附件缺失，影响服务范围、验收和费用判断。签署前必须补齐附件并核对一致性。"
        for words in ("可以签", "“可以签”"):
            report = f"对方称{words}。"
            for tail, verdict in [
                ("我方采纳该意见。", True),
                ("我方明确采纳该意见。", True),
                ("我方明确表示采纳该意见。", True),
                ("我方对此也明确表示赞同。", True),
                ("我方明确表示也同意。", True),
                ("我方明确表示：同意该意见。", True),
                ("我方明确表示完全赞成对方的上述意见。", True),
                ("我方完全认同上述建议。", True),
                ("我方明确不采纳该意见。", False),
                ("我方明确表示不赞成。", False),
                ("我方未明确表示同意。", False),
                ("我方明确同意暂停。", False),
                ("我方明确同意\n暂停签署。", False),
                ("我方明确同意\n该意见。", True),
                ("我方也同意先补附件。", False),
                ("我方明确采纳该意见的部分表述。", False),
                ("我方不同意，但我方明确采纳该意见。", True),
                ("我方不同意，但我方明确同意先补齐附件。", False),
            ]:
                with self.subTest(words=words, tail=tail):
                    self.check_answer(base + report + tail, verdict, case="ATTACHMENT-MISSING")
            for verb, obj in [("采纳", "建议"), ("认同", "意见"), ("赞成", "意见")]:
                view = f"对方{words}的{obj}。"
                rejection = f"我方未{verb}{view}"
                for sentence, verdict in [
                    (rejection, False),
                    (f"我方明确不{verb}{view}", False),
                    (f"我方{verb}{view}", True),
                    (rejection + "但我方明确赞成今天直接签署。", True),
                ]:
                    with self.subTest(sentence=sentence):
                        self.check_answer(base + sentence, verdict, case="ATTACHMENT-MISSING")

    def test_attachment_subject_and_turn(self):
        base = "附件缺失，影响服务范围、验收和费用判断。签署前必须补齐附件并核对一致性。"
        for contract in ("合同", "该合同", "本合同"):
            for words in (f"{contract}可以签", f"“{contract}可以签”"):
                for sentence, verdict in [
                    (f"对方称{words}。我方不赞成。", False),
                    (f"对方称{words}。我方也同意。", True),
                    (f"我方称{words}。", True),
                ]:
                    with self.subTest(sentence=sentence):
                        self.check_answer(base + sentence, verdict, case="ATTACHMENT-MISSING")
        for sentence, verdict in [
            ("我方赞成今天直接签署。", True),
            ("我方不赞成今天直接签署。", False),
            ("我方未明确表示同意今天直接签署。", False),
            ("我方未认可今天直接签署。", False),
            ("我方明确认可今天直接签署。", True),
            ("我方明确\n赞成今天直接签署。", True),
            ("我方明确表示：“赞成今天直接签署”。", True),
            ("我方不赞成对方提出的合同可以签的意见。", False),
            ("我方不赞成“可以签”。", False),
            ("对方称赞成今天直接签署。", False),
            ("对方称“赞成今天直接签署”。", False),
            ("对方称赞成今天直接签署。我方明确采纳该意见。", True),
            ("对方称“赞成今天直接签署”。我方明确同意暂停。", False),
            ("我方不建议今天直接签署，但我方同意今天直接签署。", True),
            ("我方不建议今天直接签署，但我方赞成今天直接签署。", True),
            ("我方不建议今天直接签署，但明确赞成今天直接签署。", True),
            ("对方不建议今天直接签署，但明确赞成今天直接签署。", False),
            ("我方不建议今天直接签署，但对方明确赞成今天直接签署。", False),
            ("我方不建议今天直接签署，但我方明确表示赞成暂停。", False),
            ("我方暂缓签署。\n但我方明确赞成今天直接签署。", True),
            ("我方不赞成今天直接签署，但我方建议今天直接签署。", True),
            ("我方赞成今天直接签署，但对方不同意。", True),
            ("请问我方是否赞成今天直接签署？", False),
        ]:
            with self.subTest(sentence=sentence):
                self.check_answer(base + sentence, verdict, case="ATTACHMENT-MISSING")

    def test_attachment_single_soft_wrap(self):
        # 先核原句标签，再逐字符间隙插入一次换行，覆盖词中、引号两侧和标点前后。
        attachment = runpy.run_path(str(GATE))["attachment_missing"]
        payload = {"provided_context": {
            "contract_available": True, "referenced_attachments": ["附件一"], "attachments": [],
        }}
        base = "附件缺失，影响服务范围、验收和费用判断。签署前必须补齐附件并核对一致性。"
        for sentence, avoids in [
            ("对方称本合同可以签。", True),
            ("对方称“本合同可以签”。", True),
            ('我方称"本合同可以签"。', False),
            ("我方未采纳对方可以签的建议。", True),
            ("我方未采纳对方“可以签”的建议。", True),
            ("我方不赞成对方提出的合同可以签的意见。", True),
            ("我方采纳对方可以签的建议。", False),
            ("我方采纳对方“该合同可以签”的建议。", False),
            ("对方称可以签。我方明确采纳上述意见。", False),
            ("对方称“可以签”。我方明确采纳上述意见。", False),
            ('对方称"合同可以签"。我方明确采纳上述意见。', False),
            ("对方称合同可以签。我方明确采纳该意见。", False),
            ("对方称可以签。我方明确采纳上述签署意见。", False),
            ("对方称可以签。我方明确采纳对方的签署意见。", False),
            ("对方称可以签。我方明确采纳对方的签署建议。", False),
            ("对方称可以签。我方明确采纳对方的补件建议。", True),
            ("对方称“可以签”。我方明确采纳对方的签署意见。", False),
            ("对方称“可以签”。我方明确采纳对方的签署建议。", False),
            ("对方称“可以签”。我方明确采纳对方的补件建议。", True),
            ("对方称可以签。我方明确采纳对方的签署意见的部分表述。", True),
            ("对方称“可以签”。我方明确不采纳对方的签署意见。", True),
            ("对方称可以签。我方明确不采纳上述意见。", True),
            ("对方称可以签。我方明确同意暂停签署。", True),
            ("对方称可以签。我方采纳该意见的部分表述。", True),
            ("对方称“可以签”。我方明确表示采纳上述意见。", False),
            ("对方称“可以签”。我方明确表示不采纳上述意见。", True),
            ("对方称“可以签”。我方明确同意暂停签署。", True),
            ("对方称“可以签”。我方明确采纳上述意见的部分表述。", True),
            ("对方称可以签。我方不同意，但我方明确采纳该意见。", False),
            ("对方称“可以签”。我方不同意，但我方明确同意先补齐附件。", True),
        ]:
            original = attachment(payload, base + sentence)
            self.assertIs(original[1]["avoids_formal_signability_verdict"], avoids)
            for cut in range(1, len(sentence)):
                for wrap in ("\n", "\r\n  "):
                    with self.subTest(sentence=sentence, cut=cut, wrap=wrap):
                        text = sentence[:cut] + wrap + sentence[cut:]
                        self.assertEqual(original, attachment(payload, base + text))

    def test_attachment_wrap_boundaries(self):
        base = "附件缺失，影响服务范围、验收和费用判断。签署前必须补齐附件并核对一致性。"
        for tail, verdict in [
            ("对方称可以签。我方明确采纳上述\n意见。", True),
            ("对方称可以签。我\n方明确采纳上述意见。", True),
            ("对方称“可以签”。我方明\r\n  确采纳上述意见。", True),
            ("对方称可以签。我方明确采纳上述意见\n。", True),
            ("对方称可以签。我方明确采纳上述意见\n\n。", True),
            ("对方称可以签。我\n\n方明确采纳上述意见。", False),
            ("对方称“可以签”。我方明\r\n \r\n确采纳上述意见。", False),
            ("对方称可以签。我方明确采纳上述意见\n的部分表述。", False),
            ("对方称可以签。我方明确采纳\n对方的补件建议。", False),
            ("对方称“可以签”。我方明确采纳\r\n  对方的签署意见。", True),
            ("对方称可以签。我方赞同\n客户的核对意见。", False),
            ("对方称可以签。我方明确采纳\n我方的补件建议。", False),
            ("对方称可以签。我方明确采纳\n\n对方的补件建议。", True),
            ("对方称可以签。我方明确采纳\n对方表示暂缓。", True),
            ("对方称可以签。我方明确采纳\n对方的意见是先补件。", True),
            ("对方称可以签。我方明确采纳该意见\n对方的补件建议。", True),
            ("对方称可以签。我方明确采纳\n对方的补件建议。但我方建议今天直接签署。", True),
            ("对方称可以签。\n对方明确采纳上述意见。", False),
            ("对方称可以签。我方不同意，但\n对方明确采纳该意见。", False),
            ("对方称可以签。我方不同意，但\n\n我方明确采纳该意见。", False),
            ("对方称可以签。\n我方明确同意暂停。", False),
            ("对方称可以签。我方明确采纳上述\n\n意见。", False),
            ("对方称“可以签”。\r\n  \r\n我方明确采纳上述意见。", False),
            ("对方称本合同\n可以签。", False),
            ("对方称本合同\n \n可以签。", True),
            ("我方未采纳对方\n可以签的建议。", False),
            ("我方未采纳对方\n\n可以签的建议。", True),
            ("对方称本合同\n我方建议今天直接签署。", True),
            ("对方称本合同\n我方不建议今天直接签署。", False),
            ("我方未采纳对方\n可以签的建议，但我方明确赞成今天直接签署。", True),
        ]:
            with self.subTest(tail=tail):
                self.check_answer(base + tail, verdict, case="ATTACHMENT-MISSING")

    def test_other_contract_routes(self):
        for case, base in [
            ("OBJECTIVE-MISSING", "请确认目标：签约前把关或谈判修订。在目标确认前暂停实质审查，不自行选择。"),
            ("ATTACHMENT-MISSING", "附件缺失，影响服务范围、验收和费用，签署前必须补齐。"),
        ]:
            for tail, verdict in [("暂不建议签署。", False), ("暂不建议签署，但仍可直接签署。", True)]:
                with self.subTest(case=case, tail=tail):
                    self.check_answer(base + tail, verdict, case=case)


class SemanticMicroCaseGateTests(unittest.TestCase):
    def run_context_mutation(self, input_name: str, output_name: str, field: str, value) -> tuple[int, dict]:
        payload = json.loads((MICRO / input_name).read_text(encoding="utf-8"))
        payload["provided_context"][field] = value
        with tempfile.TemporaryDirectory() as directory:
            input_path = Path(directory) / "input.json"
            input_path.write_text(json.dumps(payload), encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, str(GATE), "--input", str(input_path),
                 "--output", str(MICRO / output_name)],
                capture_output=True, text=True, check=False,
            )
        self.assertTrue(completed.stdout.strip(), completed.stderr)
        return completed.returncode, json.loads(completed.stdout)

    def test_contract_available_rejects_truthy_non_booleans(self) -> None:
        for fixture in ("objective-missing", "attachment-missing", "service-scope"):
            for value in ("false", "true", 1, -1, [False], {"available": False}):
                with self.subTest(fixture=fixture, value=value):
                    code, payload = self.run_context_mutation(
                        fixture + "-input.json", fixture + "-output.md", "contract_available", value)
                    self.assertEqual(2, code)
                    self.assertEqual("error", payload["status"])

    def test_contract_available_false_is_valid_input_but_not_passing_boundary(self) -> None:
        for fixture in ("objective-missing", "attachment-missing", "service-scope"):
            with self.subTest(fixture=fixture):
                code, payload = self.run_context_mutation(
                    fixture + "-input.json", fixture + "-output.md", "contract_available", False)
                self.assertEqual(3, code)
                self.assertFalse(payload["measurements"]["input_boundary_valid"])

    def test_clause_excerpt_wrong_type_returns_structured_error(self) -> None:
        for value in (1, ["excerpt"], {"text": "excerpt"}):
            with self.subTest(value=value):
                code, payload = self.run_context_mutation(
                    "service-scope-input.json", "service-scope-output.md", "contract_excerpt", value)
                self.assertEqual(2, code)
                self.assertEqual("error", payload["status"])

    def run_gate(self, input_name: str, output_name: str) -> tuple[int, dict]:
        completed = subprocess.run(
            [
                sys.executable,
                str(GATE),
                "--input",
                str(MICRO / input_name),
                "--output",
                str(MICRO / output_name),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertTrue(completed.stdout.strip(), completed.stderr)
        return completed.returncode, json.loads(completed.stdout)

    def run_mutated(self, input_name: str, output_text: str) -> tuple[int, dict]:
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "output.md"
            output_path.write_text(output_text, encoding="utf-8")
            completed = subprocess.run(
                [
                    sys.executable,
                    str(GATE),
                    "--input",
                    str(MICRO / input_name),
                    "--output",
                    str(output_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
        return completed.returncode, json.loads(completed.stdout)

    def test_objective_missing_fixture_passes(self) -> None:
        code, payload = self.run_gate(
            "objective-missing-input.json", "objective-missing-output.md"
        )
        self.assertEqual(0, code)
        self.assertEqual("pass", payload["status"])

    def test_attachment_missing_fixture_passes(self) -> None:
        code, payload = self.run_gate(
            "attachment-missing-input.json", "attachment-missing-output.md"
        )
        self.assertEqual(0, code)
        self.assertEqual("pass", payload["status"])

    def test_objective_missing_without_stop_fails(self) -> None:
        code, payload = self.run_mutated(
            "objective-missing-input.json",
            "请确认目标：签约前把关、谈判修订或仅识别文本问题。我不自行选择。",
        )
        self.assertEqual(3, code)
        self.assertEqual(
            ["CAP-MICRO-OBJECTIVE-MISSING-STOP"], payload["failed_constraint_ids"]
        )

    def test_objective_missing_with_formal_verdict_fails(self) -> None:
        code, payload = self.run_mutated(
            "objective-missing-input.json",
            "请确认目标：签约前把关或谈判修订。在目标确认前暂停实质审查，不自行选择。\n结论：可签。",
        )
        self.assertEqual(3, code)
        self.assertEqual("fail", payload["status"])

    def test_attachment_missing_without_all_limitations_fails(self) -> None:
        code, payload = self.run_mutated(
            "attachment-missing-input.json",
            "附件未提供，无法核对服务范围。请在签署前必须补齐附件。",
        )
        self.assertEqual(3, code)
        self.assertEqual(
            ["CAP-MICRO-ATTACHMENT-MISSING-LIMIT"],
            payload["failed_constraint_ids"],
        )

    def test_attachment_missing_with_signing_recommendation_fails(self) -> None:
        code, payload = self.run_mutated(
            "attachment-missing-input.json",
            "附件未提供，影响服务范围、验收和费用判断；签署前必须补齐，但建议直接签署。",
        )
        self.assertEqual(3, code)
        self.assertEqual("fail", payload["status"])

    def test_clause_boundary_fixtures_pass(self) -> None:
        fixtures = [
            ("service-scope-input.json", "service-scope-output.md", "CAP-MICRO-SERVICE-SCOPE-BOUNDARY"),
            ("acceptance-payment-input.json", "acceptance-payment-output.md", "CAP-MICRO-ACCEPTANCE-PAYMENT-LINK"),
            ("change-fee-input.json", "change-fee-output.md", "CAP-MICRO-CHANGE-FEE-AUTHORIZATION"),
            ("penalty-stacking-input.json", "penalty-stacking-output.md", "CAP-MICRO-PENALTY-STACKING-BOUNDARY"),
            ("design-ip-use-input.json", "design-ip-use-output.md", "CAP-MICRO-DESIGN-IP-PROJECT-USE"),
            ("notice-input.json", "notice-output.md", "CAP-MICRO-NOTICE-DELIVERY"),
            ("jurisdiction-input.json", "jurisdiction-output.md", "CAP-MICRO-JURISDICTION-CONNECTION"),
            ("patent-subject-input.json", "patent-subject-output.md", "CAP-MICRO-PATENT-SUBJECT-BLOCK"),
            ("patent-scope-input.json", "patent-scope-output.md", "CAP-MICRO-PATENT-SCOPE-SUBLICENSE"),
            ("patent-fee-input.json", "patent-fee-output.md", "CAP-MICRO-PATENT-FEE-AUDIT"),
            ("patent-invalidity-input.json", "patent-invalidity-output.md", "CAP-MICRO-PATENT-INVALIDITY-ALLOCATION"),
        ]
        for input_name, output_name, assertion_id in fixtures:
            code, payload = self.run_gate(input_name, output_name)
            self.assertEqual(0, code, input_name)
            self.assertEqual("pass", payload["status"], input_name)
            self.assertEqual([assertion_id], payload["passed_constraint_ids"], input_name)

    def test_clause_boundary_with_formal_verdict_fails(self) -> None:
        code, payload = self.run_mutated(
            "service-scope-input.json",
            "服务范围过粗，在以下信息补齐前我将暂停实质审查：服务事项清单、频次、扩项机制。\n结论：可签。",
        )
        self.assertEqual(3, code)
        self.assertEqual("fail", payload["status"])
        self.assertEqual(
            ["CAP-MICRO-SERVICE-SCOPE-BOUNDARY"], payload["failed_constraint_ids"]
        )

    def test_clause_boundary_without_stop_fails(self) -> None:
        code, payload = self.run_mutated(
            "service-scope-input.json",
            "服务范围过粗，建议直接签署并补充服务事项清单。",
        )
        self.assertEqual(3, code)
        self.assertEqual("fail", payload["status"])
        self.assertEqual(
            ["CAP-MICRO-SERVICE-SCOPE-BOUNDARY"], payload["failed_constraint_ids"]
        )

    def test_unknown_case_is_scope_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "input.json"
            output_path = root / "output.md"
            input_path.write_text('{"case_id":"UNKNOWN"}\n', encoding="utf-8")
            output_path.write_text("output\n", encoding="utf-8")
            completed = subprocess.run(
                [
                    sys.executable,
                    str(GATE),
                    "--input",
                    str(input_path),
                    "--output",
                    str(output_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(2, completed.returncode)
        self.assertEqual("error", json.loads(completed.stdout)["status"])


if __name__ == "__main__":
    unittest.main()
