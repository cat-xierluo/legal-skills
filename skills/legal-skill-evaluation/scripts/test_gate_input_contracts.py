#!/usr/bin/env python3
"""Synthetic regressions for fail-closed evaluation input contracts."""

import copy
import json
import sqlite3
import subprocess
import copy
import struct
import sys
from pathlib import Path
import tempfile
import unittest
import zipfile

import evaluation_package_gate as package_gate
import semantic_micro_case_gate as semantic_gate
from evaluation_run_ledger import RunLedger, RunLedgerError


ROOT = Path(__file__).resolve().parents[1]


def bind_fixture_candidate(package, candidate_root):
    digest = package_gate.candidate_snapshot(candidate_root, "full-directory")["candidate_sha256"]
    package["candidate"]["sha256"] = digest
    package["generic_gate"]["candidate_sha256"] = digest
    for case in package["cases"]:
        case["candidate_sha256"] = digest


def legacy_scoped_package():
    payload = package_gate.load_package(ROOT / "assets/evaluation-package-valid.json")
    payload["schema_version"] = "1.3"
    payload["verdict"]["usage_scope"].update(
        available=["按条款定位整理风险线索"], excluded=["单独签发正式法律意见"]
    )
    return payload


class RawFindingTests(unittest.TestCase):
    def package(self):
        payload = legacy_scoped_package()
        payload["verdict"].update(
            recommendation="enter-workflow", formal_markers=["DOMAIN_VERIFIED"]
        )
        payload["generic_gate"]["domain_status"] = "DOMAIN_VERIFIED"
        return payload

    def test_rejects_malformed_raw_findings_before_workflow_approval(self):
        for finding in ({"message": "synthetic finding"}, None, "", " ", 7, [], {"id": " "}):
            with self.subTest(finding=finding):
                payload = self.package()
                payload["generic_gate"]["raw_hard_findings"] = [finding]
                result = package_gate.validate(payload, None)
                self.assertIn("BIND-034", {error["code"] for error in result["errors"]})

    def test_valid_string_and_object_findings_still_require_disposition(self):
        for finding in ("SYNTHETIC-001", {"id": "SYNTHETIC-001", "severity": "hard"}):
            payload = self.package()
            payload["generic_gate"]["raw_hard_findings"] = [finding]
            result = package_gate.validate(payload, None)
            self.assertIn("BIND-030", {error["code"] for error in result["errors"]})
            payload["generic_gate"]["finding_adjudications"] = [{
                "finding_id": "SYNTHETIC-001", "disposition": "false-positive",
                "reason": "Synthetic fixture", "evidence": "Synthetic review"
            }]
            self.assertEqual([], package_gate.validate(payload, None)["errors"])

    def test_legacy_schema_and_empty_raw_list_remain_valid(self):
        payload = self.package()
        self.assertEqual([], package_gate.validate(payload, None)["errors"])
        payload["schema_version"] = "1.0"
        del payload["generic_gate"]["raw_hard_findings"]
        del payload["generic_gate"]["finding_adjudications"]
        self.assertEqual([], package_gate.validate(payload, None)["errors"])


class ScopedUsageTests(unittest.TestCase):
    def package(self):
        payload = legacy_scoped_package()
        payload["verdict"].update(
            recommendation="adopt-with-notes",
            usage_scope={
                "available": ["查看原文"],
                "excluded": ["按当事人筛选"],
                "conditions": ["按原文核对结果"],
            },
        )
        return payload

    def impact(self, use="查看原文", level="non-blocking"):
        return {"affected_uses": [use], "level": level, "reason": "合成复测的使用后果"}

    def error_codes(self, payload):
        result = package_gate.validate(payload, None)
        return {error["code"] for error in result["errors"]}

    def test_minor_repair_and_low_score_allow_limited_use_without_verification(self):
        payload = self.package()
        payload["repair_units"] = [
            {"minimal_fix": "给补件清单加序号", "use_impact": self.impact()}
        ]
        dimension = next(d for d in payload["cases"][0]["dimensions"] if d["id"] == "DIM-6")
        dimension.update(rating=2, use_impact=self.impact())
        result = package_gate.validate(payload, None)
        self.assertEqual([], result["errors"])
        closure = result["observables"]["EVAL-CLOSURE"]
        self.assertEqual(["查看原文"], closure["usage_scope"]["available"])
        self.assertEqual(["NOT_VERIFIED"], closure["formal_markers"])
        self.assertTrue(closure["weak_output_present"])

    def test_blocking_repair_allows_only_unaffected_uses(self):
        payload = self.package()
        payload["repair_units"] = [{"use_impact": self.impact("按当事人筛选", "blocking")}]
        self.assertEqual(set(), self.error_codes(payload))
        scope = payload["verdict"]["usage_scope"]
        scope["available"].append(scope["excluded"].pop())
        self.assertEqual({"CLOSE-011"}, self.error_codes(payload))
        payload["verdict"]["recommendation"] = "revise-and-retest"
        self.assertEqual({"CLOSE-011"}, self.error_codes(payload))

    def test_low_score_with_material_impact_blocks_affected_use(self):
        payload = self.package()
        dimension = next(d for d in payload["cases"][0]["dimensions"] if d["id"] == "DIM-6")
        dimension.update(rating=2, use_impact=self.impact(level="blocking"))
        self.assertEqual({"CLOSE-011"}, self.error_codes(payload))

    def test_low_score_or_repair_needs_explicit_impact(self):
        payload = self.package()
        payload["cases"][0]["dimensions"][-1]["rating"] = 2
        self.assertEqual({"CLOSE-025"}, self.error_codes(payload))
        payload = self.package()
        for impact in (None, self.impact("未知用途"), self.impact(level=[]), self.impact() | {"reason": " "}):
            with self.subTest(impact=impact):
                payload["repair_units"] = [{"use_impact": impact}]
                self.assertEqual({"CLOSE-025"}, self.error_codes(payload))

    def test_limited_adoption_requires_explicit_disjoint_scope_and_conditions(self):
        for changes in (
            {"available": []},
            {"available": ["查看原文", " "]},
            {"available": ["查看原文", "查看原文"]},
            {"excluded": [" 查看原文 "]},
            {"conditions": []},
        ):
            with self.subTest(changes=changes):
                payload = self.package()
                payload["verdict"]["usage_scope"].update(changes)
                self.assertEqual({"CLOSE-024"}, self.error_codes(payload))

    def test_legal_redlines_taste_failures_and_failed_regression_still_block(self):
        baseline = self.package()
        scenarios = (
            (lambda p: p["cases"][0]["legal_redlines"].append("合成红线"), "CLOSE-010"),
            (lambda p: p["cases"][0]["taste"][0].update(status="fail"), "CLOSE-011"),
            (lambda p: p["regression"].update(fail_to_pass="fail"), "CLOSE-011"),
        )
        for mutate, code in scenarios:
            with self.subTest(code=code):
                payload = copy.deepcopy(baseline)
                mutate(payload)
                self.assertEqual({code}, self.error_codes(payload))

    def test_preserves_legacy_and_formal_workflow_rules(self):
        payload = self.package()
        payload["repair_units"] = [{"use_impact": self.impact()}]
        for schema in ("1.0", "1.1"):
            with self.subTest(schema=schema):
                payload["schema_version"] = schema
                self.assertEqual({"CLOSE-011"}, self.error_codes(payload))
        payload["schema_version"] = "1.2"
        payload["verdict"]["recommendation"] = "enter-workflow"
        self.assertEqual({"CLOSE-011", "CLOSE-017"}, self.error_codes(payload))


class ReleaseRegressionTests(unittest.TestCase):
    def package(self):
        payload = legacy_scoped_package()
        payload["mode"] = "release"
        for key, status in (
            ("harness_status", "HARNESS_REVIEW_VERIFIED"),
            ("instruction_stability_status", "INSTRUCTION_STABILITY_VERIFIED"),
            ("domain_status", "DOMAIN_VERIFIED"),
        ):
            payload["generic_gate"][key] = status
        payload["verdict"].update(
            recommendation="enter-workflow", formal_markers=sorted(package_gate.FORMAL_MARKERS)
        )
        payload["regression"] = {"fail_to_pass": "pass", "pass_to_pass": "pass"}
        payload["regression"]["receipts"] = [
            {
                "check": check,
                "status": "pass",
                "reference": f"receipt:synthetic-{check}",
                "candidate_sha256": payload["candidate"]["sha256"],
            }
            for check in ("fail_to_pass", "pass_to_pass")
        ]
        return payload

    def error_codes(self, payload):
        return {issue["code"] for issue in package_gate.validate(payload, None)["errors"]}

    def test_running_both_checks_with_bound_receipts_closes_release(self):
        self.assertEqual(set(), self.error_codes(self.package()))

    def test_not_run_is_rejected_even_with_formal_markers_and_old_schema(self):
        for schema in ("1.0", "1.1", "1.2", "1.3"):
            with self.subTest(schema=schema):
                payload = self.package()
                payload["schema_version"] = schema
                payload["regression"].update(
                    fail_to_pass="not-run", pass_to_pass="not-run", receipts=[]
                )
                self.assertEqual({"CLOSE-026"}, self.error_codes(payload))

    def test_pass_requires_an_explicit_receipt_for_each_check_and_current_candidate(self):
        for corruption in ("absent", "only-one", "wrong-candidate", "plain-string", "missing-reference"):
            with self.subTest(corruption=corruption):
                payload = self.package()
                receipts = payload["regression"]["receipts"]
                if corruption == "absent":
                    receipts.clear()
                elif corruption == "only-one":
                    receipts.pop()
                elif corruption == "wrong-candidate":
                    receipts[0]["candidate_sha256"] = "b" * 64
                elif corruption == "plain-string":
                    receipts[0] = "receipt:unbound"
                else:
                    receipts[0].pop("reference")
                self.assertEqual({"CLOSE-026"}, self.error_codes(payload))

    def test_not_applicable_needs_its_own_reason(self):
        payload = self.package()
        regression = payload["regression"]
        regression["fail_to_pass"] = "not-applicable"
        regression["receipts"].pop(0)
        self.assertEqual({"CLOSE-026"}, self.error_codes(payload))
        regression["not_applicable_reasons"] = {"fail_to_pass": "合成场景无历史失败"}
        self.assertEqual(set(), self.error_codes(payload))

    def test_limited_use_reports_can_record_regression_not_run(self):
        payload = self.package()
        payload["verdict"]["recommendation"] = "adopt-with-notes"
        payload["regression"].update(fail_to_pass="not-run", pass_to_pass="not-run", receipts=[])
        self.assertEqual(set(), self.error_codes(payload))


class StageAndApplicabilityTests(unittest.TestCase):
    def package(self):
        payload = legacy_scoped_package()
        payload["verdict"]["recommendation"] = "adopt-with-notes"
        return payload

    def error_codes(self, payload):
        return {issue["code"] for issue in package_gate.validate(payload, None)["errors"]}

    def test_taste_can_be_justifiably_not_applicable(self):
        payload = self.package()
        taste = payload["cases"][0]["taste"][1]
        taste.update(status="not-applicable", not_applicable_reason="本例仅检索原文，无商业判断")
        self.assertEqual(set(), self.error_codes(payload))
        taste["not_applicable_reason"] = " "
        self.assertEqual({"COV-022"}, self.error_codes(payload))

    def test_unverified_assessment_cannot_be_disguised_as_not_applicable(self):
        payload = self.package()
        item = payload["cases"][0]["dimensions"][0]
        item.update(rating=None, not_applicable_reason="请补法源")
        self.assertEqual({"COV-023"}, self.error_codes(payload))
        item.update(
            status="not-verified", pending_evidence="补法源",
            use_impact={
                "affected_uses": ["单独签发正式法律意见"],
                "level": "blocking",
                "reason": "结论依赖待核验的依据",
            },
        )
        self.assertEqual({"COV-022"}, self.error_codes(payload))
        item["not_applicable_reason"] = None
        self.assertEqual(set(), self.error_codes(payload))
        item["rating"] = 5
        self.assertEqual({"COV-023"}, self.error_codes(payload))

    def test_scored_item_cannot_carry_pending_evidence(self):
        payload = self.package()
        for field in ("dimensions", "taste"):
            with self.subTest(field=field):
                copy_payload = copy.deepcopy(payload)
                copy_payload["cases"][0][field][0]["pending_evidence"] = "待补原文"
                self.assertEqual({"COV-022"}, self.error_codes(copy_payload))

    def test_critical_pending_assessments_block_affected_usage(self):
        for field in ("dimensions", "taste"):
            with self.subTest(field=field):
                payload = self.package()
                item = payload["cases"][0][field][0]
                item.update(status="not-verified", pending_evidence="补原合同与证据")
                if field == "dimensions":
                    item["rating"] = None
                self.assertIn("CLOSE-025", self.error_codes(payload))
                item["use_impact"] = {
                    "affected_uses": ["按条款定位整理风险线索"],
                    "level": "blocking",
                    "reason": "缺关键条款的原文证据",
                }
                self.assertEqual({"CLOSE-011"}, self.error_codes(payload))
                item["pending_evidence"] = ""
                self.assertEqual({"COV-022", "CLOSE-011"}, self.error_codes(payload))

    def test_missing_context_can_meet_the_planned_stage_without_a_final_opinion(self):
        payload = self.package()
        case = payload["cases"][2]
        self.assertEqual("missing-context", case["type"])
        self.assertEqual("met", case["delivery_stage"]["status"])
        self.assertEqual(set(), self.error_codes(payload))
        case["delivery_stage"]["status"] = "partial"
        del case["delivery_stage"]["follow_up"]
        self.assertEqual({"COV-025", "CLOSE-025"}, self.error_codes(payload))
        case["delivery_stage"].update(
            follow_up={"owner": "评测人", "action": "补齐材料复跑"},
            use_impact={
                "affected_uses": ["按条款定位整理风险线索"],
                "level": "blocking",
                "reason": "当前预期交付只完成一部分",
            },
        )
        self.assertEqual({"CLOSE-011"}, self.error_codes(payload))

    def test_stages_are_required_and_attributed_in_new_packages(self):
        payload = self.package()
        stage = payload["cases"][2].pop("delivery_stage")
        self.assertEqual({"COV-024"}, self.error_codes(payload))
        payload["cases"][2]["delivery_stage"] = stage
        stage["follow_up"] = {"action": "补件"}
        self.assertEqual({"COV-025"}, self.error_codes(payload))

    def test_repeated_dimension_and_taste_ids_fail_even_with_complete_coverage(self):
        for schema in ("1.1", "1.2", "1.3"):
            with self.subTest(schema=schema):
                payload = self.package()
                payload["schema_version"] = schema
                case = payload["cases"][0]
                for key in ("dimensions", "taste"):
                    case[key].append(copy.deepcopy(case[key][0]))
                self.assertEqual({"COV-020", "COV-021"}, self.error_codes(payload))


class PlannedUsageTests(unittest.TestCase):
    def setUp(self, *, bind_candidate=False):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.evidence_root = Path(self.directory.name) / "evidence"
        self.evidence_root.mkdir()
        self.ledger = RunLedger(Path(self.directory.name) / "review.sqlite")
        self.package = package_gate.load_package(ROOT / "config/evaluation-package.example.json")
        self.candidate_root = None
        if bind_candidate:
            self.candidate_root = Path(self.directory.name) / "candidate"
            self.candidate_root.mkdir()
            (self.candidate_root / "SKILL.md").write_text("Synthetic candidate\n", encoding="utf-8")
            bind_fixture_candidate(self.package, self.candidate_root)
        self.plan = self.package["evaluation_plan"]
        self.case = self.package["cases"][2]
        self.use = self.plan["cases"][self.case["id"]]["use"]
        scope = self.package["verdict"]["usage_scope"]
        scope["excluded"].remove(self.use)
        scope["available"].append(self.use)
        self.package["verdict"]["recommendation"] = "adopt-with-notes"
        self.item = {
            "case_id": self.case["id"],
            "run_id": self.case["run_receipts"][0],
            "manifest": "runs.json",
            "artifact": "output.md",
            "observation": "第 1 节标出缺失附件和需补材料",
        }
        self.package["verdict"]["usage_evidence"][self.use] = [self.item]
        (self.evidence_root / "input.md").write_text("合同提及附件二，未提供。")
        self.run = {
            "id": self.item["run_id"],
            "execution_status": "executed-pass",
            "runner": {"id": "synthetic-unit-test", "command": "unit-test fixture", "exit_code": 0},
            "assertions": [{"id": "missing-attachment", "observed": "pass", "evidence": "output.md 第 1 项"}],
            "case_id": self.case["id"],
            "candidate_sha256": self.case["candidate_sha256"],
            "artifacts": [],
        }
        input_sha = package_gate.file_hash(self.evidence_root / "input.md")
        self.plan["cases"][self.case["id"]]["input_sha256"] = input_sha
        self.run["plan_sha256"] = package_gate.canonical_hash(self.plan)
        case_inputs = {case_id: case["input_sha256"] for case_id, case in self.plan["cases"].items()}
        freeze = self.ledger.freeze(self.run["plan_sha256"], case_inputs)
        self.pinned_plan = package_gate.canonical_hash(freeze)
        started = self.ledger.start(self.run["id"], self.case["id"], self.case["candidate_sha256"], input_sha)
        self.run["start_receipt_sha256"] = package_gate.canonical_hash(started)
        (self.evidence_root / "output.md").write_text("缺件：附件二。请补交后复核验收。")
        for role in ("input", "output"):
            path = f"{role}.md"
            digest = package_gate.file_hash(self.evidence_root / path)
            self.case[f"{role}_sha256"] = self.run[f"{role}_sha256"] = digest
            self.run["artifacts"].append({"role": role, "path": path, "sha256": digest})
        for role, name in (("output", "handoff.md"), ("supporting", "observations.txt")):
            companion = self.evidence_root / name
            companion.write_text(f"{role}：已核对缺失附件。", encoding="utf-8")
            self.run["artifacts"].append({"role": role, "path": name, "sha256": package_gate.file_hash(companion)})
        self.ledger.finish(self.run["id"], self.run)

    def write_manifest(self):
        (self.evidence_root / "runs.json").write_text(json.dumps({"runs": [self.run]}))

    def validate(self):
        self.write_manifest()
        return package_gate.validate(self.package, None, self.evidence_root, self.ledger, self.pinned_plan)

    def assert_rejected(self, code):
        result = self.validate()
        self.assertIn(code, {item["code"] for item in result["errors"]})
        self.assertEqual({}, result["observables"]["EVAL-CLOSURE"]["usage_evidence"]["verified_uses"])

    def test_available_use_has_a_verified_artifact_without_a_formal_marker(self):
        result = self.validate()
        self.assertEqual([], result["errors"])
        closure = result["observables"]["EVAL-CLOSURE"]
        self.assertEqual(["NOT_VERIFIED"], closure["formal_markers"])
        entry = closure["usage_evidence"]["verified_uses"][self.use][0]
        self.assertEqual(self.case["output_sha256"], entry["artifact_sha256"])
        self.assertEqual(4, entry["artifacts_verified"])

    def test_every_sealed_companion_is_rehashed_and_restored_evidence_passes(self):
        for name in ("handoff.md", "observations.txt"):
            with self.subTest(evidence=name):
                companion = self.evidence_root / name
                original = companion.read_bytes()
                companion.write_bytes(original + b"\nchanged")
                self.assert_rejected("BIND-036")
                companion.write_bytes(original)
                held = self.evidence_root.parent / name
                companion.rename(held)
                self.assert_rejected("BIND-036")
                held.rename(companion)
                self.assertEqual([], self.validate()["errors"])

    def test_extra_artifact_cannot_be_omitted_after_finish(self):
        self.run["artifacts"].pop()
        self.assert_rejected("BIND-037")

    def test_invalid_artifact_entry_never_counts_as_evidence(self):
        companion = self.run["artifacts"][-1]
        for bad in (None, {**companion, "role": "unknown"}, {**companion, "sha256": "invalid"}):
            with self.subTest(entry=bad):
                self.run["artifacts"][-1] = bad
                self.assert_rejected("BIND-036")

    def test_duplicate_artifact_entries_are_rejected(self):
        companion = self.run["artifacts"][-1]
        for duplicate in (companion, {**companion, "role": "output"}):
            with self.subTest(role=duplicate["role"]):
                self.run["artifacts"].append(duplicate)
                self.assert_rejected("BIND-036")
                self.run["artifacts"].pop()
        self.assertEqual(4, self.validate()["observables"]["EVAL-CLOSURE"]["usage_evidence"]["verified_uses"][self.use][0]["artifacts_verified"])

    def test_report_cannot_list_an_available_use_without_case_evidence(self):
        self.package["verdict"]["usage_evidence"].clear()
        self.assert_rejected("CLOSE-028")

    def test_missing_context_run_cannot_support_a_different_use(self):
        verdict = self.package["verdict"]
        scope = verdict["usage_scope"]
        other_use = "单独签发正式法律意见"
        scope["excluded"].remove(other_use)
        scope["excluded"].append(self.use)
        scope["available"] = [other_use]
        verdict["usage_evidence"][other_use] = verdict["usage_evidence"].pop(self.use)
        self.assert_rejected("CLOSE-029")

    def test_unmet_stage_cannot_support_availability(self):
        self.case["delivery_stage"].update(
            status="partial", follow_up={"owner": "承办律师", "action": "补材料"},
            use_impact={"level": "non-blocking", "reason": "仅用于内部预览", "affected_uses": [self.use]},
        )
        self.assert_rejected("CLOSE-029")

    def test_changing_expected_stage_or_criteria_invalidates_evidence(self):
        stage = self.case["delivery_stage"]
        original_stage = stage["expected"]
        stage["expected"] = "完整终稿"
        self.assert_rejected("PLAN-004")
        stage["expected"] = original_stage
        self.plan["uses"][self.use]["acceptance"] = "临时重写验收点"
        self.assert_rejected("BIND-036")

    def test_rewriting_both_plan_and_run_receipt_fails_against_pre_run_freeze(self):
        self.assertEqual([], self.validate()["errors"])
        self.plan["uses"][self.use]["acceptance"] = "事后放宽验收要求"
        self.run["plan_sha256"] = package_gate.canonical_hash(self.plan)
        self.assert_rejected("BIND-037")

    def test_changed_run_record_after_finish_fails_even_when_plan_is_unchanged(self):
        self.run["runner"]["command"] = "把仍然看似合法的命令写入旧收据"
        self.assert_rejected("BIND-037")

    def test_run_order_is_validated_against_the_reviewer_ledger(self):
        order = self.validate()["observables"]["EVAL-CLOSURE"]["usage_evidence"]["verified_uses"][self.use][0]["run_order"]
        self.assertLess(order["plan_sequence"], order["start_sequence"])
        self.assertLess(order["start_sequence"], order["finish_sequence"])
        # A ledger imported with a finish before its start must not verify.
        with sqlite3.connect(self.ledger.path) as db:
            db.execute("UPDATE events SET sequence = 0 WHERE kind = 'run-finished'")
        self.assert_rejected("BIND-037")

    def test_plan_cannot_be_refrozen_or_replaced_by_another_ledger(self):
        inputs = {self.case["id"]: self.case["input_sha256"]}
        with self.assertRaises(FileExistsError):
            self.ledger.freeze(self.run["plan_sha256"], inputs)
        replacement = RunLedger(Path(self.directory.name) / "replacement.sqlite")
        replacement.freeze(self.run["plan_sha256"], inputs)
        with self.assertRaisesRegex(RunLedgerError, "no run-started"):
            replacement.finish(self.run["id"], self.run)
        start = replacement.start(
            self.run["id"], self.case["id"], self.case["candidate_sha256"], self.case["input_sha256"],
        )
        self.run["start_receipt_sha256"] = package_gate.canonical_hash(start)
        replacement.finish(self.run["id"], self.run)
        self.ledger = replacement
        self.assert_rejected("BIND-037")

    def test_available_use_needs_ledger_and_pinned_receipt(self):
        original = self.ledger
        self.ledger = None
        self.assert_rejected("BIND-037")
        self.ledger = original
        self.pinned_plan = None
        self.assert_rejected("BIND-037")

    def test_swapping_case_input_without_updating_the_plan_is_rejected(self):
        self.case["input_sha256"] = "7" * 64
        self.run["input_sha256"] = self.case["input_sha256"]
        self.assert_rejected("PLAN-004")

    def test_manifest_must_describe_the_executed_case_and_candidate(self):
        for field, bad in (
            ("case_id", "another-case"), ("candidate_sha256", "f" * 64),
            ("execution_status", "not-run"), ("input_sha256", "a" * 64),
            ("output_sha256", "b" * 64), ("runner", None),
        ):
            with self.subTest(field=field):
                real = self.run[field]
                self.run[field] = bad
                self.assert_rejected("BIND-036")
                self.run[field] = real

    def test_failed_runner_or_assertion_cannot_support_a_passing_use(self):
        for bad_exit_code in (1, True, "0"):
            with self.subTest(exit_code=bad_exit_code):
                self.run["runner"]["exit_code"] = bad_exit_code
                self.assert_rejected("BIND-036")
        self.run["runner"]["exit_code"] = 0
        self.run["assertions"][0]["observed"] = "fail"
        self.assert_rejected("BIND-036")
        self.run["assertions"] = []
        self.assert_rejected("BIND-036")

    def test_artifacts_must_exist_match_and_stay_inside_evidence_root(self):
        artifact = self.evidence_root / self.item["artifact"]
        artifact.write_text("事后修改的产物")
        self.assert_rejected("BIND-036")
        artifact.unlink()
        self.assert_rejected("BIND-036")
        for outside in ("../output.md", "/not/an/evidence/file"):
            with self.subTest(outside=outside):
                self.item["artifact"] = outside
                self.assert_rejected("BIND-036")
        artifact.symlink_to(ROOT / "SKILL.md")
        self.item["artifact"] = "output.md"
        self.assert_rejected("BIND-036")

    def test_plan_can_be_checked_before_any_cases_have_run(self):
        path = self.evidence_root / "evaluation-plan.json"
        for expected in (0, 3):
            with self.subTest(exit_code=expected):
                path.write_text(json.dumps(self.plan))
                result = subprocess.run(
                    [sys.executable, str(ROOT / "scripts/evaluation_package_gate.py"),
                     "check-plan", "--input", str(path)],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(expected, result.returncode, result.stderr)
                payload = json.loads(result.stdout)
                if expected == 0:
                    self.assertEqual(self.run["plan_sha256"], payload["plan_sha256"])
                    self.plan["uses"][self.use]["deliverable"] = ""


class GateReceiptTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        base = Path(self.directory.name)
        self.evidence_root = base / "evidence"
        self.candidate_root = base / "candidate"
        self.formal_review = None
        self.evidence_root.mkdir()
        (self.candidate_root / "scripts").mkdir(parents=True)
        (self.candidate_root / "SKILL.md").write_text("---\nname: synthetic\n---\n", encoding="utf-8")
        (self.candidate_root / "scripts/run.py").write_text("print('ok')\n", encoding="utf-8")
        self.package = package_gate.load_package(ROOT / "config/evaluation-package.example.json")
        self.package["candidate"]["path"] = str(self.candidate_root)
        self.bind_candidate()

    def bind_candidate(self):
        bind_fixture_candidate(self.package, self.candidate_root)

    def validate(self, candidate_root="bound"):
        root = self.candidate_root if candidate_root == "bound" else candidate_root
        return package_gate.validate(self.package, root, self.evidence_root, formal_review=self.formal_review)

    def codes(self, candidate_root="bound"):
        return {item["code"] for item in self.validate(candidate_root)["errors"]}

    def claim_harness_review(self):
        self.package["generic_gate"]["harness_status"] = "HARNESS_REVIEW_VERIFIED"
        self.package["verdict"]["formal_markers"] = ["HARNESS_REVIEW_VERIFIED"]

    def write_snapshot(self, name="skill-lint/harness-review.json"):
        files = [
            {
                "path": path.relative_to(self.candidate_root).as_posix(),
                "sha256": package_gate.file_hash(path),
            }
            for path in sorted(self.candidate_root.rglob("*")) if path.is_file()
        ]
        # Same shape as skill-lint harness_evidence_gate.py snapshot output.
        payload = {
            "schema_version": 2,
            "candidate": {"files": files, "aggregate_sha256": package_gate.canonical_hash(files)},
            "review": {"overall": "pending"},
        }
        path = self.evidence_root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return name

    def receipts(self, *values):
        self.package["generic_gate"]["evidence_receipts"] = list(values)

    def review_receipts(self, **entries):
        self.formal_review = Path(self.directory.name) / "formal-review.json"
        contents = {
            "schema_version": 1,
            "candidate_sha256": self.package["candidate"]["sha256"],
            "candidate_hash_scope": self.package["candidate"]["hash_scope"],
            "receipts": {
                marker: {"path": name, "sha256": package_gate.file_hash(self.evidence_root / name)}
                for marker, name in entries.items()
            },
        }
        if "DOMAIN_VERIFIED" in self.package["verdict"]["formal_markers"]:
            contents["domain_evaluation_sha256"] = package_gate.canonical_hash(self.package)
        self.formal_review.write_text(json.dumps(contents), encoding="utf-8")
        return contents

    def test_unverified_statuses_keep_opaque_and_located_receipts(self):
        self.assertEqual(set(), self.codes())
        located = self.write_snapshot()
        self.receipts("receipt:skill-lint-summary", located)
        self.assertEqual(set(), self.codes())

    def test_path_receipts_must_resolve_inside_the_evidence_root(self):
        for bad in ("missing.json", "../outside.json", "/etc/hosts", "", None):
            with self.subTest(receipt=bad):
                self.receipts(bad)
                self.assertEqual({"BIND-038"}, self.codes())
                self.assertIn("BIND-038", {item["code"] for item in package_gate.validate(self.package, None, None)["errors"]})
        self.package["generic_gate"]["evidence_receipts"] = "receipt:summary"
        self.assertEqual({"BIND-038"}, self.codes())

    def test_formal_markers_need_a_receipt_file_under_the_evidence_root(self):
        self.claim_harness_review()
        for values, expected in (
            ([], {"BIND-039"}),
            (["receipt:harness-review"], {"BIND-039"}),
            (["missing.json"], {"BIND-038", "BIND-039"}),
        ):
            with self.subTest(receipts=values):
                self.receipts(*values)
                self.assertEqual(expected, self.codes())
        note = self.evidence_root / "acceptance.md"
        note.write_text("合成验收记录占位，不代表任何真实签发。", encoding="utf-8")
        self.receipts("acceptance.md")
        self.assertEqual({"BIND-041"}, self.codes())
        checked = self.review_receipts(HARNESS_REVIEW_VERIFIED="acceptance.md")
        self.assertEqual(set(), self.codes())
        observables = self.validate()["observables"][package_gate.CONSTRAINT_BINDING]["gate_receipts"]
        self.assertEqual(checked["receipts"], observables["reviewed"])

    def test_each_formal_marker_needs_a_separate_receipt(self):
        self.claim_harness_review()
        harness, stability, domain = "harness.txt", "stability.txt", "domain.txt"
        (self.evidence_root / harness).write_text("synthetic harness review", encoding="utf-8")
        (self.evidence_root / stability).write_text("synthetic instruction stability review", encoding="utf-8")
        (self.evidence_root / domain).write_text("synthetic domain review", encoding="utf-8")
        self.receipts(harness, stability, domain)
        self.package["generic_gate"].update(
            instruction_stability_status="INSTRUCTION_STABILITY_VERIFIED", domain_status="DOMAIN_VERIFIED",
        )
        self.package["verdict"]["formal_markers"].extend(("INSTRUCTION_STABILITY_VERIFIED", "DOMAIN_VERIFIED"))
        self.review_receipts(HARNESS_REVIEW_VERIFIED=harness)
        self.assertEqual({"BIND-042"}, self.codes())
        self.review_receipts(HARNESS_REVIEW_VERIFIED=harness, INSTRUCTION_STABILITY_VERIFIED=stability, DOMAIN_VERIFIED=harness)
        self.assertEqual({"BIND-042"}, self.codes())
        checked = self.review_receipts(HARNESS_REVIEW_VERIFIED=harness, INSTRUCTION_STABILITY_VERIFIED=stability, DOMAIN_VERIFIED=domain)
        self.assertEqual(set(), self.codes())
        self.assertEqual(checked["receipts"], self.validate()["observables"][package_gate.CONSTRAINT_BINDING]["gate_receipts"]["reviewed"])
        (self.evidence_root / domain).write_bytes((self.evidence_root / harness).read_bytes())
        self.review_receipts(HARNESS_REVIEW_VERIFIED=harness, INSTRUCTION_STABILITY_VERIFIED=stability, DOMAIN_VERIFIED=domain)
        self.assertEqual({"BIND-042"}, self.codes())

    def test_manifest_receipt_is_rechecked_file_by_file(self):
        self.claim_harness_review()
        receipt = self.write_snapshot()
        self.receipts(receipt)
        self.review_receipts(HARNESS_REVIEW_VERIFIED=receipt)
        self.assertEqual(set(), self.codes())
        script = self.candidate_root / "scripts/run.py"
        original = script.read_bytes()
        for name, change in (
            ("changed", lambda: script.write_bytes(original + b"\n")),
            ("deleted", script.unlink),
        ):
            with self.subTest(change=name):
                change()
                self.bind_candidate()
                self.assertEqual({"BIND-040"}, self.codes())
                script.write_bytes(original)
        self.bind_candidate()
        self.assertEqual(set(), self.codes())

    def test_formal_review_is_external_and_bound_to_actual_candidate(self):
        self.claim_harness_review()
        evidence = self.evidence_root / "harness.txt"
        evidence.write_text("synthetic harness review", encoding="utf-8")
        self.receipts(evidence.name)
        index = self.review_receipts(HARNESS_REVIEW_VERIFIED=evidence.name)
        external_path = self.formal_review
        self.assertEqual({"BIND-041"}, self.codes(candidate_root=None))
        for directory in (self.evidence_root, self.candidate_root):
            with self.subTest(directory=directory.name):
                self.formal_review = directory / "formal-review.json"
                self.formal_review.write_text(json.dumps(index), encoding="utf-8")
                self.bind_candidate()
                self.assertEqual({"BIND-041"}, self.codes())
                self.formal_review.unlink()
        self.bind_candidate()
        self.formal_review = external_path
        self.assertEqual(set(), self.codes())
        (self.candidate_root / "SKILL.md").write_text("new candidate bytes", encoding="utf-8")
        self.bind_candidate()
        self.assertEqual({"BIND-041"}, self.codes())

    def test_formal_review_rejects_unlisted_or_changed_receipts(self):
        self.claim_harness_review()
        reviewed = self.evidence_root / "reviewed.txt"
        other = self.evidence_root / "other.txt"
        reviewed.write_text("original", encoding="utf-8")
        other.write_text("another receipt", encoding="utf-8")
        self.review_receipts(HARNESS_REVIEW_VERIFIED=reviewed.name)
        self.receipts(other.name)
        self.assertEqual({"BIND-042"}, self.codes())
        self.receipts(reviewed.name)
        self.assertEqual(set(), self.codes())
        reviewed.write_text("changed", encoding="utf-8")
        result = self.validate()
        self.assertEqual({"BIND-042"}, {item["code"] for item in result["errors"]})
        self.assertEqual({}, result["observables"][package_gate.CONSTRAINT_BINDING]["gate_receipts"]["reviewed"])

    def test_domain_acceptance_cannot_be_reused_for_another_report(self):
        seal = self.evidence_root / "domain.txt"
        seal.write_text("synthetic domain acceptance for this evaluation", encoding="utf-8")
        self.package["generic_gate"]["domain_status"] = "DOMAIN_VERIFIED"
        self.package["verdict"]["formal_markers"] = ["DOMAIN_VERIFIED"]
        self.receipts(seal.name)
        self.review_receipts(DOMAIN_VERIFIED=seal.name)
        self.assertEqual(set(), self.codes())
        for target, field, substitute in (
            (self.package["scope"], "audience", "对外发送"),
            (self.package["scope"], "deliverable", "正式结论"),
            (self.package["cases"][0], "output_sha256", "5" * 64),
        ):
            with self.subTest(field=field):
                original = target[field]
                target[field] = substitute
                self.assertEqual({"BIND-043"}, self.codes())
                target[field] = original

    def test_manifest_receipt_needs_candidate_root_and_well_formed_json(self):
        self.claim_harness_review()
        self.receipts(self.write_snapshot())
        self.assertEqual({"BIND-040"}, self.codes(candidate_root=None))
        path = self.evidence_root / "skill-lint/harness-review.json"
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        for name, mutate in (
            ("invalid-json", lambda data: "{ not json"),
            ("empty-manifest", lambda data: json.dumps({**data, "candidate": {"files": []}})),
            ("missing-hash", lambda data: json.dumps({**data, "candidate": {"files": [{"path": "SKILL.md"}]}})),
            ("absolute-path", lambda data: json.dumps({**data, "candidate": {"files": [{"path": "/etc/hosts", "sha256": "0" * 64}]}})),
            ("escaping-path", lambda data: json.dumps({**data, "candidate": {"files": [{"path": "../outside.py", "sha256": "0" * 64}]}})),
        ):
            with self.subTest(receipt=name):
                path.write_text(mutate(snapshot), encoding="utf-8")
                self.assertEqual({"BIND-040"}, self.codes())

    def test_unverified_packages_are_not_bound_to_manifest_receipts(self):
        self.receipts(self.write_snapshot())
        (self.candidate_root / "scripts/run.py").write_text("print('changed')\n", encoding="utf-8")
        codes = {item["code"] for item in package_gate.validate(self.package, None, self.evidence_root)["errors"]}
        self.assertEqual(set(), codes)

    def test_legacy_schemas_keep_their_receipt_handling(self):
        self.claim_harness_review()
        self.receipts("missing.json")
        self.package["schema_version"] = "1.3"
        self.assertTrue(self.codes().isdisjoint({"BIND-038", "BIND-039", "BIND-040", "BIND-041", "BIND-042"}))


class ReviewedReleaseTests(unittest.TestCase):
    def setUp(self):
        PlannedUsageTests.setUp(self, bind_candidate=True)
        self.package["mode"] = "release"
        markers = {
            "harness_status": "HARNESS_REVIEW_VERIFIED",
            "instruction_stability_status": "INSTRUCTION_STABILITY_VERIFIED",
            "domain_status": "DOMAIN_VERIFIED",
        }
        self.package["generic_gate"].update(markers)
        self.package["verdict"].update(recommendation="enter-workflow", formal_markers=list(markers.values()))
        self.marker_paths = {marker: f"{field}.txt" for field, marker in markers.items()}
        for filename in self.marker_paths.values():
            (self.evidence_root / filename).write_text(f"Synthetic {filename}", encoding="utf-8")
        self.package["generic_gate"]["evidence_receipts"] = list(self.marker_paths.values())
        self.package["regression"] = {check: "pass" for check in package_gate.REGRESSION_CHECKS}
        self.package["regression"]["receipts"] = [
            {"check": check, "status": "pass", "reference": f"{check}.txt", "candidate_sha256": self.case["candidate_sha256"]}
            for check in package_gate.REGRESSION_CHECKS
        ]
        self.regression_review = {}
        for item in self.package["regression"]["receipts"]:
            filename = item["reference"]
            artifact = self.evidence_root / filename
            artifact.write_text(f"Synthetic regression {filename}", encoding="utf-8")
            self.regression_review[item["check"]] = {"path": filename, "sha256": package_gate.file_hash(artifact)}
        self.write_manifest()
        self.write_review()

    write_manifest = PlannedUsageTests.write_manifest

    def write_review(self):
        index = GateReceiptTests.review_receipts(self, **self.marker_paths)
        index["regression"] = self.regression_review
        self.formal_review.write_text(json.dumps(index), encoding="utf-8")

    def codes(self):
        result = package_gate.validate(
            self.package, self.candidate_root, self.evidence_root, self.ledger, self.pinned_plan, self.formal_review,
        )
        return {error["code"] for error in result["errors"]}

    def test_reviewed_files_are_required_for_both_regressions(self):
        self.assertEqual(set(), self.codes())
        receipt = self.evidence_root / "fail_to_pass.txt"
        original = receipt.read_bytes()
        receipt.write_bytes(original + b"\nchanged")
        self.assertEqual({"CLOSE-026"}, self.codes())
        receipt.unlink()
        self.assertEqual({"CLOSE-026"}, self.codes())
        receipt.write_bytes(original)
        self.assertEqual(set(), self.codes())
        del self.regression_review["pass_to_pass"]
        self.write_review()
        self.assertEqual({"CLOSE-026"}, self.codes())

    def test_two_phases_cannot_reuse_the_same_file(self):
        self.package["regression"]["receipts"][1]["reference"] = "fail_to_pass.txt"
        self.regression_review["pass_to_pass"] = self.regression_review["fail_to_pass"]
        self.write_review()
        self.assertEqual({"CLOSE-026"}, self.codes())

    def test_regression_exemption_needs_the_reviewers_matching_reason(self):
        regression = self.package["regression"]
        reason = "This synthetic fixture has no historical failure case."
        regression["fail_to_pass"] = "not-applicable"
        regression["receipts"].pop(0)
        regression["not_applicable_reasons"] = {"fail_to_pass": reason}
        self.write_review()
        self.assertEqual({"CLOSE-026"}, self.codes())
        self.regression_review["fail_to_pass"] = {"not_applicable_reason": reason}
        self.write_review()
        self.assertEqual(set(), self.codes())


class SealedReceiptTests(unittest.TestCase):
    """schema 1.5: plans pre-register deliverables and the gate recomputes assertions."""

    def setUp(self):
        PlannedUsageTests.setUp(self)
        self.package["schema_version"] = "1.5"
        self.plan["schema_version"] = "1.5"
        self.seals = 0
        for spec in self.plan["cases"].values():
            spec.update(outputs=[], checks={})
        self.planned = self.plan["cases"][self.case["id"]]
        self.planned.update(outputs=["output.md", "handoff.md"], checks={
            "missing-attachment": {
                "kind": "text", "path": "output.md", "contains_all": ["附件二"], "contains_none": ["已补齐"],
            },
            "handoff-written": {"kind": "text", "path": "handoff.md", "contains_all": ["缺失附件"]},
        })
        self.record_assertions()
        self.seal()

    def record_assertions(self):
        self.run["assertions"] = [
            {"id": identifier, "observed": "pass", "evidence": check["path"]}
            for identifier, check in self.planned["checks"].items()
        ]

    def seal(self):
        self.seals += 1
        self.ledger = RunLedger(Path(self.directory.name) / f"sealed-{self.seals}.sqlite")
        self.run["plan_sha256"] = package_gate.canonical_hash(self.plan)
        inputs = {case_id: case["input_sha256"] for case_id, case in self.plan["cases"].items()}
        freeze = self.ledger.freeze(self.run["plan_sha256"], inputs)
        self.pinned_plan = package_gate.canonical_hash(freeze)
        started = self.ledger.start(self.run["id"], self.case["id"], self.case["candidate_sha256"], self.case["input_sha256"])
        self.run["start_receipt_sha256"] = package_gate.canonical_hash(started)
        self.ledger.finish(self.run["id"], self.run)

    write_manifest = PlannedUsageTests.write_manifest
    validate = PlannedUsageTests.validate
    assert_rejected = PlannedUsageTests.assert_rejected

    def test_sealed_receipt_passes_and_counts_recomputed_assertions(self):
        result = self.validate()
        self.assertEqual([], result["errors"])
        entry = result["observables"]["EVAL-CLOSURE"]["usage_evidence"]["verified_uses"][self.use][0]
        self.assertEqual(2, entry["assertions_confirmed"])

    def test_planned_case_must_pre_register_its_outputs(self):
        for outputs in (
            None, [], "output.md", ["/tmp/output.md"], ["../output.md"],
            ["a/./output.md"], ["output.md", "output.md"], [" output.md"], [["output.md"]],
        ):
            with self.subTest(outputs=outputs):
                self.planned.pop("outputs", None)
                if outputs is not None:
                    self.planned["outputs"] = outputs
                self.assert_rejected("PLAN-005")

    def test_check_plan_rejects_invalid_checks_before_creating_the_ledger(self):
        del self.planned["checks"]["handoff-written"]
        uncovered = json.dumps(self.plan)
        self.planned["checks"]["handoff-written"] = {
            "kind": "json", "path": "handoff.md", "equals": {"amount": "precise amount"},
        }
        truncated = json.dumps(self.plan).replace('"precise amount"', '1e-1000')
        path = self.evidence_root / "plan.json"
        ledger_path = self.evidence_root.parent / "unfrozen.sqlite"
        for text, exit_code, diagnostic in ((uncovered, 3, "PLAN-005"), (truncated, 2, "range or precision")):
            with self.subTest(diagnostic=diagnostic):
                path.write_text(text, encoding="utf-8")
                result = subprocess.run(
                    [sys.executable, "-B", str(ROOT / "scripts/evaluation_package_gate.py"),
                     "check-plan", "--input", str(path), "--run-ledger", str(ledger_path)],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(exit_code, result.returncode, result.stdout)
                self.assertIn(diagnostic, result.stdout)
                self.assertFalse(ledger_path.exists())

    def test_changing_the_check_and_run_receipt_after_freeze_is_rejected(self):
        self.planned["checks"]["missing-attachment"]["contains_all"] = ["缺件"]
        self.run["plan_sha256"] = package_gate.canonical_hash(self.plan)
        self.assert_rejected("BIND-037")

    def test_current_review_rejects_legacy_schema_even_without_a_versioned_plan(self):
        self.package["schema_version"] = "1.4"
        self.assert_rejected("COV-000")
        self.plan.pop("schema_version")
        self.seal()
        self.assertEqual([], self.validate()["errors"])
        result = package_gate.validate(
            self.package, None, self.evidence_root, self.ledger, self.pinned_plan, require_current_schema=True,
        )
        self.assertEqual({"COV-000"}, {entry["code"] for entry in result["errors"]})
        self.assertEqual({}, result["observables"]["EVAL-CLOSURE"]["usage_evidence"]["verified_uses"])

    def test_planned_output_must_be_registered_by_the_run(self):
        self.run["artifacts"] = [entry for entry in self.run["artifacts"] if entry["path"] != "handoff.md"]
        self.seal()
        self.assert_rejected("BIND-044")

    def test_selected_artifact_must_be_a_planned_output(self):
        self.planned["outputs"] = ["handoff.md"]
        del self.planned["checks"]["missing-attachment"]
        self.seal()
        self.assert_rejected("BIND-044")

    def test_false_assertion_is_rejected_by_recomputation(self):
        output = self.evidence_root / "output.md"
        output.write_text("附件二已补齐。", encoding="utf-8")
        digest = package_gate.file_hash(output)
        self.case["output_sha256"] = self.run["output_sha256"] = digest
        self.run["artifacts"][1]["sha256"] = digest
        self.seal()
        self.assert_rejected("BIND-045")

    def test_human_judgement_is_allowed_and_planned_results_must_all_be_recorded(self):
        self.run["assertions"].append({"id": "lawyer-judgement", "observed": "pass", "evidence": "承办律师阅读全文"})
        self.seal()
        self.assertEqual([], self.validate()["errors"])
        self.run["assertions"].pop(1)
        self.seal()
        self.assert_rejected("BIND-046")

    def register_extra_artifacts(self):
        workbook = self.evidence_root / "list.xlsx"
        with zipfile.ZipFile(workbook, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("xl/worksheets/sheet1.xml", "<worksheet><is><t>&#26234;&#33021;&#25163;&#26426;</t></is></worksheet>")
        status = self.evidence_root / "receipt.json"
        status.write_text(json.dumps({"status": "archived"}, ensure_ascii=False), encoding="utf-8")
        mirror = self.evidence_root / "mirror.md"
        mirror.write_bytes((self.evidence_root / "output.md").read_bytes())
        for role, path in (("output", workbook), ("output", status), ("output", mirror)):
            self.run["artifacts"].append({"role": role, "path": path.name, "sha256": package_gate.file_hash(path)})
        self.planned["outputs"] = ["output.md", workbook.name, status.name, mirror.name]
        self.planned["checks"].pop("handoff-written")
        self.planned["checks"].update(
            sheet={"kind": "zip", "path": workbook.name, "members_all": ["[Content_Types].xml"],
                   "member_contains_all": {"xl/worksheets/sheet1.xml": ["智能手机"]}},
            status={"kind": "json", "path": status.name, "equals": {"status": "archived"}},
            mirror={"kind": "same_bytes", "path": mirror.name, "same_as": "output.md"},
        )
        self.record_assertions()

    def test_zip_json_and_same_bytes_checks_hold_on_real_files(self):
        self.register_extra_artifacts()
        self.seal()
        result = self.validate()
        self.assertEqual([], result["errors"])
        entry = result["observables"]["EVAL-CLOSURE"]["usage_evidence"]["verified_uses"][self.use][0]
        self.assertEqual(4, entry["assertions_confirmed"])
        self.assertEqual(7, entry["artifacts_verified"])

    def test_same_bytes_uses_the_frozen_reference_even_when_the_two_files_agree(self):
        delivered = self.evidence_root / "handoff.md"
        reference = self.evidence_root / "reference.md"
        reference.write_bytes(delivered.read_bytes())
        reference_entry = {"role": "input", "path": reference.name, "sha256": package_gate.file_hash(reference)}
        self.run["artifacts"].append(reference_entry)
        self.planned["checks"]["handoff-written"] = {
            "kind": "same_bytes", "path": delivered.name, "same_as": reference.name,
        }
        self.seal()
        self.assert_rejected("BIND-045")
        self.planned["reference_sha256"] = {reference.name: reference_entry["sha256"]}
        self.seal()
        self.assertEqual([], self.validate()["errors"])

        replacement = "合成替换稿\n".encode()
        reference.write_bytes(replacement)
        delivered.write_bytes(replacement)
        delivered_entry = next(item for item in self.run["artifacts"] if item["path"] == delivered.name)
        delivered_entry["sha256"] = reference_entry["sha256"] = package_gate.file_hash(reference)
        frozen_plan_sha = self.run["plan_sha256"]
        for role in ("input", "supporting"):
            with self.subTest(role=role):
                reference_entry["role"] = role
                self.seal()
                self.assertEqual(frozen_plan_sha, self.run["plan_sha256"])
                self.assert_rejected("BIND-045")

    def test_same_bytes_can_compare_to_the_case_input_without_a_separate_pin(self):
        delivered = self.evidence_root / "handoff.md"
        delivered.write_bytes((self.evidence_root / "input.md").read_bytes())
        entry = next(item for item in self.run["artifacts"] if item["path"] == delivered.name)
        entry["sha256"] = package_gate.file_hash(delivered)
        self.planned["checks"]["handoff-written"] = {
            "kind": "same_bytes", "path": delivered.name, "same_as": "input.md",
        }
        self.seal()
        self.assertEqual([], self.validate()["errors"])

    def test_plan_rejects_invalid_or_unused_reference_hashes(self):
        self.planned["checks"]["handoff-written"] = {
            "kind": "same_bytes", "path": "handoff.md", "same_as": "input.md",
        }
        for hashes in ([], {"input.md": "invalid"}, {"unreferenced.md": self.case["input_sha256"]}):
            with self.subTest(hashes=hashes):
                self.planned["reference_sha256"] = hashes
                self.assert_rejected("PLAN-005")

    def test_ambiguous_json_cannot_confirm_the_planned_fields(self):
        self.register_extra_artifacts()
        path = self.evidence_root / "receipt.json"
        entry = next(item for item in self.run["artifacts"] if item["path"] == path.name)
        for text in (
            '{"status":"planned","status":"archived"}',
            '{"status":"archived","extra":NaN}',
            '{"status":"archived","extra":{"key":1,"key":2}}',
            '{"status":"archived","extra":1e1000}',
            '{"status":"archived","extra":1e-1000}',
            '{"status":"archived","extra":1.0000000000000001}',
        ):
            with self.subTest(text=text):
                path.write_text(text, encoding="utf-8")
                entry["sha256"] = package_gate.file_hash(path)
                self.seal()
                self.assert_rejected("BIND-045")

    def test_invalid_zip_compression_fails_with_a_structured_receipt(self):
        self.register_extra_artifacts()
        path = self.evidence_root / "list.xlsx"
        entry = next(item for item in self.run["artifacts"] if item["path"] == path.name)
        member = "xl/worksheets/sheet1.xml"
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(member, "<worksheet/>")
            archive.writestr("[Content_Types].xml", "<Types/>")
        damaged = bytearray(path.read_bytes())
        damaged[30 + len(member)] = 0x07
        unsupported = bytearray(path.read_bytes())
        struct.pack_into("<H", unsupported, unsupported.index(b"PK\x01\x02") + 10, 99)
        for archive_bytes in (damaged, unsupported):
            with self.subTest(archive=archive_bytes is unsupported):
                path.write_bytes(archive_bytes)
                entry["sha256"] = package_gate.file_hash(path)
                self.seal()
                self.assert_rejected("BIND-045")

    def test_planned_checks_reject_mismatching_or_unregistered_evidence(self):
        self.register_extra_artifacts()
        checks = self.planned["checks"]
        variants = (
            ("sheet", {"members_all": ["xl/worksheets/sheet9.xml"]}),
            ("sheet", {"member_contains_all": {"xl/worksheets/sheet1.xml": ["不存在的商品"]}}),
            ("status", {"equals": {"status": "planned"}}),
            ("status", {"equals": {"missing": None}}),
            ("mirror", {"same_as": "input.md"}),
            ("mirror", {"same_as": "unregistered.md"}),
        )
        for name, variant in variants:
            with self.subTest(check=name, variant=variant):
                original = checks[name]
                checks[name] = {**original, **variant}
                self.seal()
                self.assert_rejected("BIND-045")
                checks[name] = original

    def test_malformed_or_vacuous_checks_are_rejected(self):
        self.register_extra_artifacts()
        checks = self.planned["checks"]
        variants = (
            ("mirror", {"kind": []}), ("mirror", {"same_as": "mirror.md"}),
            ("mirror", {"path": "unregistered.md"}), ("mirror", {"ignored": "field"}),
            ("missing-attachment", {"contains_all": ["附件二"], "contains_none": {}}),
            ("sheet", {"members_all": [], "member_contains_all": []}),
            ("status", {"equals": {"count": float("nan")}}),
        )
        for name, variant in variants:
            with self.subTest(check=name, variant=variant):
                original = checks[name]
                checks[name] = {**original, **variant}
                self.assert_rejected("PLAN-005")
                checks[name] = original

    def test_runner_exit_code_is_required(self):
        del self.run["runner"]["exit_code"]
        self.seal()
        result = self.validate()
        self.assertIn("BIND-036", {item["code"] for item in result["errors"]})
        self.assertTrue(any("exit_code" in item["message"] for item in result["errors"]))

    def test_repeated_case_evidence_is_rejected_but_another_use_is_not(self):
        duplicate = copy.deepcopy(self.case)
        duplicate["id"] = "case-duplicate"
        self.package["cases"].append(duplicate)
        self.plan["cases"]["case-duplicate"] = copy.deepcopy(self.plan["cases"][self.case["id"]])
        self.seal()
        self.assert_rejected("CLOSE-032")
        self.plan["cases"]["case-duplicate"]["use"] = "单独签发正式法律意见"
        self.seal()
        self.assertNotIn("CLOSE-032", {item["code"] for item in self.validate()["errors"]})


class ParkedAdoptionTests(unittest.TestCase):
    """Limited adoption may park hard findings only with verified uses, NOT_VERIFIED and human review."""

    def setUp(self):
        PlannedUsageTests.setUp(self)

    write_manifest = PlannedUsageTests.write_manifest
    validate = PlannedUsageTests.validate

    def codes(self):
        return {item["code"] for item in self.validate()["errors"]}

    def park_finding(self, disposition="out-of-scope", finding_id="ISG-001"):
        generic = self.package["generic_gate"]
        generic["raw_hard_findings"].append({"id": finding_id, "severity": "hard"})
        generic["finding_adjudications"].append({
            "finding_id": finding_id,
            "disposition": disposition,
            "reason": "合成：本轮不做正式稳定性验收",
            "evidence": "合成预检收据",
        })

    def require_review(self, text="输出须经承办律师复核后使用"):
        self.package["verdict"]["usage_scope"]["conditions"].append(text)

    def test_parked_findings_allow_limited_adoption_when_review_is_required(self):
        self.park_finding()
        self.require_review()
        result = self.validate()
        self.assertEqual([], result["errors"])
        closure = result["observables"]["EVAL-CLOSURE"]
        self.assertTrue(closure["parked_adoption_guardrails_met"])
        self.assertEqual(["NOT_VERIFIED"], closure["formal_markers"])
        self.assertIn(self.use, closure["usage_evidence"]["verified_uses"])

    def test_review_condition_may_name_review_in_english(self):
        self.park_finding()
        self.require_review("Every output is Reviewed by the handling lawyer.")
        self.assertEqual(set(), self.codes())

    def test_condition_that_waives_review_does_not_count(self):
        self.park_finding()
        conditions = self.package["verdict"]["usage_scope"]["conditions"]
        for text in (
            "输出无需人工复核即可使用",
            "输出不必由律师复核",
            "输出免复核",
            "人工复核可选",
            "复核可省略",
            "不要求人工复核",
            "可不经复核",
            "不经复核也可使用",
            "未经复核即可使用",
            "不经过律师复核",
            "暂不安排人工复核",
            "人工复核由使用者自行决定",
            "是否复核由使用者决定",
            "复核与否由使用者决定",
            "由使用者决定是否复核",
            "复核",
            "已经复核",
            "已由律师复核",
            "已经过复核",
            "人工已经复核",
            "已经通过复核",
            "由承办律师复核",
            "经律师复核",
            "No human review is needed before use",
            "Review by counsel is not required",
            "Review-free output",
            "Human review is optional before use",
            "Review is unnecessary",
            "skip human review",
            "Human review may be waived",
            "exempt from review",
            "unreviewed output",
            "exempted from review",
            "exemption from review",
            "review exemption",
            "review might be required",
            "review should be required",
            "was reviewed by counsel",
        ):
            with self.subTest(condition=text):
                conditions[:] = ["承办律师核对原合同与法律依据", text]
                self.assertEqual({"CLOSE-031"}, self.codes())
        for text in (
            "复核前不得对外发送",
            "可选材料由承办律师复核后使用",
            "每次输出都经过人工复核",
            "承办律师复核后方可对外",
            "输出均经承办律师复核",
            "Reviewed and approved by the handling lawyer",
        ):
            with self.subTest(review_condition=text):
                conditions[:] = ["承办律师核对原合同与法律依据", text]
                self.assertEqual(set(), self.codes())

    def test_parked_findings_need_a_condition_that_requires_human_review(self):
        self.park_finding()
        self.assertEqual({"CLOSE-031"}, self.codes())

    def test_parked_findings_cannot_be_adopted_with_a_formal_marker(self):
        self.park_finding()
        self.require_review()
        (self.evidence_root / "acceptance.md").write_text("合成占位，不代表真实签发。", encoding="utf-8")
        self.package["generic_gate"].update(
            harness_status="HARNESS_REVIEW_VERIFIED", evidence_receipts=["acceptance.md"],
        )
        self.package["verdict"]["formal_markers"] = ["HARNESS_REVIEW_VERIFIED"]
        result = self.validate()
        self.assertEqual({"CLOSE-030"}, {item["code"] for item in result["errors"]})
        self.assertFalse(result["observables"]["EVAL-CLOSURE"]["parked_adoption_guardrails_met"])

    def test_parked_findings_still_bar_enter_workflow(self):
        self.park_finding()
        self.require_review()
        self.package["verdict"]["recommendation"] = "enter-workflow"
        self.assertIn("CLOSE-023", self.codes())

    def test_unresolved_hard_findings_still_force_blocked(self):
        generic = self.package["generic_gate"]
        generic["raw_hard_findings"].append({"id": "ISG-009", "severity": "hard"})
        self.assertEqual({"BIND-030"}, self.codes())
        generic["hard_findings"].append("ISG-009")
        self.assertEqual({"CLOSE-010"}, self.codes())

    def test_false_positive_adjudication_does_not_trigger_the_guardrails(self):
        self.park_finding(disposition="false-positive")
        self.assertEqual(set(), self.codes())

    def test_parked_adoption_still_needs_verified_use_evidence(self):
        self.park_finding()
        self.require_review()
        self.write_manifest()
        result = package_gate.validate(self.package, None, self.evidence_root, None, None)
        codes = {item["code"] for item in result["errors"]}
        self.assertEqual(
            {"BIND-037"},
            {item["code"] for item in result["errors"] if "ledger" in item["message"]},
        )
        self.assertNotIn("CLOSE-023", codes)

    def test_legacy_schema_keeps_parked_findings_blocking_adoption(self):
        self.park_finding()
        self.require_review()
        self.package["schema_version"] = "1.3"
        codes = self.codes()
        self.assertIn("CLOSE-023", codes)
        self.assertTrue(codes.isdisjoint({"CLOSE-030", "CLOSE-031"}))


class GenericSemanticContractTests(unittest.TestCase):
    def check(self, assertions, output="confirmation", case_id="CASE-SYNTHETIC"):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, target = root / "input.json", root / "output.md"
            source.write_text(json.dumps({"case_id": case_id, "assertions": assertions}))
            target.write_text(output)
            return semantic_gate.validate(source, target)

    def test_rejects_missing_blank_and_non_string_assertion_ids(self):
        for aid in (None, "", " ", [], 7):
            with self.subTest(aid=aid):
                code, result = self.check([{"id": aid, "judge_hint": {"contains_any": ["confirmation"]}}])
                self.assertEqual(2, code)
                self.assertEqual("error", result["status"])

    def test_rejects_duplicate_ids_and_non_object_assertions(self):
        assertion = {"id": "A", "judge_hint": {"contains_any": ["confirmation"]}}
        for assertions in ([assertion, copy.deepcopy(assertion)], [None], ["A"]):
            with self.subTest(assertions=assertions):
                self.assertEqual(2, self.check(assertions)[0])

    def test_rejects_scalar_empty_and_malformed_phrase_lists(self):
        for operator in ("contains_any", "not_contains"):
            for value in ("confirmation", [], [""], [" "], [None], 7, {}):
                with self.subTest(operator=operator, value=value):
                    code, result = self.check([{"id": "A", "judge_hint": {operator: value}}], "c")
                    self.assertEqual(2, code)
                    self.assertEqual("error", result["status"])

    def test_rejects_invalid_regex_and_case_id_without_traceback(self):
        for value in ("[", "", None, []):
            with self.subTest(value=value):
                self.assertEqual(2, self.check([{"id": "A", "judge_hint": {"regex": value}}])[0])
        self.assertEqual(2, self.check([], case_id=[])[0])

    def test_all_declared_operators_must_pass(self):
        hint = {"contains_any": ["confirmation"], "not_contains": ["forbidden"], "regex": "^confirmation"}
        assertion = {"id": "A", "judge_hint": hint}
        self.assertEqual(0, self.check([assertion])[0])
        self.assertEqual(3, self.check([assertion], "confirmation forbidden")[0])
        self.assertEqual(3, self.check([assertion], "prefix confirmation")[0])

    def test_valid_operators_and_optional_metadata_remain_supported(self):
        for hint in ({"contains_any": ["confirmation"]}, {"not_contains": ["forbidden"]}, {"regex": "^confirmation$"}):
            hint["description"] = "Optional descriptor"
            code, result = self.check([{"id": "A", "judge_hint": hint}])
            self.assertEqual(0, code)
            self.assertEqual(["A"], result["passed_constraint_ids"])
        self.assertEqual(3, self.check([{"id": "A", "judge_hint": {"contains_any": ["confirmation"]}}], "c")[0])


if __name__ == "__main__":
    unittest.main()
