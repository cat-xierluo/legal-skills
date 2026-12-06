#!/usr/bin/env python3
"""Regression tests for evaluation_package_gate.py."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from evaluation_package_gate import load_package


ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / "scripts" / "evaluation_package_gate.py"
ASSETS = ROOT / "assets"


class GateFixtureTests(unittest.TestCase):
    def run_gate(self, fixture: str | Path, *options: str) -> tuple[int, dict]:
        result = subprocess.run(
            [
                sys.executable,
                str(GATE),
                "check",
                "--input",
                str(ASSETS / fixture),
                *options,
            ],
            capture_output=True,
            text=True,
            check=False,
            cwd=ROOT,
        )
        self.assertTrue(result.stdout.strip(), result.stderr)
        return result.returncode, json.loads(result.stdout)

    def run_stability_gate(self, fixture: str) -> tuple[int, dict]:
        return self.run_gate(fixture, "--stability-protocol")

    def test_valid_package_passes(self) -> None:
        code, payload = self.run_gate("evaluation-package-valid.json")
        self.assertEqual(0, code)
        self.assertEqual("pass", payload["status"])
        self.assertEqual(
            {
                "EVAL-REPORT-COVERAGE",
                "EVAL-EVIDENCE-BINDING",
                "EVAL-CLOSURE",
            },
            set(payload["passed_constraint_ids"]),
        )

    def test_legal_near_miss_with_na_reason_passes(self) -> None:
        code, payload = self.run_gate("evaluation-package-legal-near-miss.json")
        self.assertEqual(0, code)
        self.assertEqual("pass", payload["status"])

    def test_sealed_schema_packages_pass_in_standard_and_quick_modes(self) -> None:
        for fixture in ("evaluation-package-sealed-valid.json", ROOT / "config/evaluation-package-v1.5.example.json"):
            with self.subTest(fixture=fixture):
                code, payload = self.run_gate(fixture, "--require-current-schema")
                self.assertEqual(0, code)
                self.assertEqual("pass", payload["status"])

    def test_public_mutations_only_report_the_intended_errors(self) -> None:
        expectations = {
            "evaluation-package-release-regression-not-run.json": ("EVAL-CLOSURE", {"CLOSE-026"}),
            "evaluation-package-usage-evidence-missing.json": ("EVAL-CLOSURE", {"CLOSE-028"}),
            "evaluation-package-usage-cross-case.json": ("EVAL-CLOSURE", {"CLOSE-029"}),
            "evaluation-package-duplicate-ids.json": ("EVAL-REPORT-COVERAGE", {"COV-020", "COV-021"}),
            "evaluation-package-stage-follow-up-missing.json": ("EVAL-REPORT-COVERAGE", {"COV-025"}),
            "evaluation-package-plan-input-mismatch.json": ("EVAL-REPORT-COVERAGE", {"PLAN-004"}),
            "evaluation-package-available-without-ledger.json": ("EVAL-EVIDENCE-BINDING", {"BIND-037"}),
            "evaluation-package-companion-missing.json": ("EVAL-EVIDENCE-BINDING", {"BIND-036"}),
            "evaluation-package-duplicate-artifact.json": ("EVAL-EVIDENCE-BINDING", {"BIND-036"}),
            "evaluation-gate-receipt-missing.json": ("EVAL-EVIDENCE-BINDING", {"BIND-038"}),
            "evaluation-formal-marker-without-receipt.json": ("EVAL-EVIDENCE-BINDING", {"BIND-039"}),
            "evaluation-formal-manifest-without-candidate.json": ("EVAL-EVIDENCE-BINDING", {"BIND-040"}),
            "evaluation-formal-marker-with-receipt.json": ("EVAL-EVIDENCE-BINDING", {"BIND-041"}),
            "evaluation-legacy-parked-finding-adoption.json": ("EVAL-CLOSURE", {"CLOSE-023"}),
            "evaluation-sealed-outputs-missing.json": ("EVAL-REPORT-COVERAGE", {"PLAN-005"}),
            "evaluation-sealed-output-unregistered.json": ("EVAL-EVIDENCE-BINDING", {"BIND-044"}),
            "evaluation-sealed-false-assertion.json": ("EVAL-EVIDENCE-BINDING", {"BIND-045"}),
            "evaluation-sealed-comparison-drift.json": ("EVAL-EVIDENCE-BINDING", {"BIND-045"}),
            "evaluation-sealed-output-unchecked.json": ("EVAL-EVIDENCE-BINDING", {"BIND-046"}),
            "evaluation-sealed-exit-code-missing.json": ("EVAL-EVIDENCE-BINDING", {"BIND-036"}),
            "evaluation-sealed-receipt-without-ledger.json": ("EVAL-EVIDENCE-BINDING", {"BIND-037"}),
            "evaluation-package-sealed-duplicate.json": ("EVAL-CLOSURE", {"CLOSE-032"}),
        }
        for fixture, (constraint, codes) in expectations.items():
            with self.subTest(fixture=fixture), tempfile.TemporaryDirectory() as directory:
                staged = Path(directory) / "staged.json"
                staged.write_bytes((ASSETS / fixture).read_bytes())
                code, payload = self.run_gate(staged, "--fixture-root", "assets")
                self.assertEqual(3, code, payload)
                self.assertEqual([constraint], payload["failed_constraint_ids"])
                self.assertEqual(codes, {item["code"] for item in payload["errors"]}, payload["errors"])
                usage = payload["observables"]["EVAL-CLOSURE"]["usage_evidence"]
                if usage is not None:
                    self.assertEqual({}, usage["verified_uses"])

    def test_public_cases_match_contract_when_staged_with_new_names(self) -> None:
        contract = json.loads((ROOT / "config/instruction-stability-contract.json").read_text(encoding="utf-8"))
        checker, = contract["checkers"]
        violation_counts = {
            "EVAL-REPORT-COVERAGE": "coverage-violation-count",
            "EVAL-EVIDENCE-BINDING": "binding-violation-count",
        }
        for case in contract["cases"]:
            with self.subTest(case=case["id"]), tempfile.TemporaryDirectory() as directory:
                artifact, = case["artifacts"]
                staged = Path(directory) / "staged.json"
                data = (ROOT / artifact["path"]).read_bytes()
                staged.write_bytes(data)
                args = [
                    str(staged) if arg == "{artifact:evaluation-package}" else arg
                    for arg in checker["args"]
                ]
                result = subprocess.run(
                    [sys.executable, str(ROOT / checker["implementation"]), *args],
                    cwd=ROOT, capture_output=True, text=True, check=False,
                )
                self.assertEqual(case["expected_exit_code"], result.returncode, result.stdout + result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual({"evaluation-package": hashlib.sha256(data).hexdigest()}, payload["artifact_sha256"])
                if case["expected"] == "blocked":
                    self.assertEqual(case["constraint_ids"], payload["failed_constraint_ids"])
                else:
                    self.assertEqual(
                        {item["id"] for item in contract["constraints"]},
                        set(payload["passed_constraint_ids"]),
                    )
                for constraint, measurements in payload["measurements"].items():
                    if constraint in violation_counts:
                        count = measurements[violation_counts[constraint]]
                        if case["expected"] == "blocked":
                            self.assertGreater(count, 0)
                        else:
                            self.assertEqual(0, count)

    def test_explicit_evidence_root_and_regular_packages_keep_their_own_root(self) -> None:
        fixture = ASSETS / "evaluation-package-available-without-ledger.json"
        with tempfile.TemporaryDirectory() as directory:
            staged = Path(directory) / "staged.json"
            staged.write_bytes(fixture.read_bytes())
            code, payload = self.run_gate(staged, "--fixture-root", "assets", "--evidence-root", directory)
            self.assertEqual(3, code, payload)
            self.assertEqual({"BIND-036"}, {item["code"] for item in payload["errors"]})

            package = load_package(fixture)
            staged.write_text(json.dumps(package), encoding="utf-8")
            code, payload = self.run_gate(staged, "--fixture-root", "assets")
            self.assertEqual(3, code, payload)
            self.assertEqual({"BIND-036"}, {item["code"] for item in payload["errors"]})

    def test_release_fixture_passes_when_only_regression_receipts_are_repaired(self) -> None:
        package = load_package(ASSETS / "evaluation-package-release-regression-not-run.json")
        for check in ("fail_to_pass", "pass_to_pass"):
            package["regression"][check] = "pass"
            package["regression"]["receipts"].append({
                "check": check,
                "status": "pass",
                "reference": f"receipt:synthetic-{check}",
                "candidate_sha256": package["candidate"]["sha256"],
            })
        with tempfile.TemporaryDirectory() as directory:
            staged = Path(directory) / "staged.json"
            staged.write_text(json.dumps(package), encoding="utf-8")
            code, payload = self.run_gate(staged)
        self.assertEqual(0, code, payload)
        self.assertEqual([], payload["errors"])

    def test_missing_dimension_fails_coverage(self) -> None:
        code, payload = self.run_gate("evaluation-package-missing-dimension.json")
        self.assertEqual(3, code)
        self.assertIn("EVAL-REPORT-COVERAGE", payload["failed_constraint_ids"])

    def test_stale_candidate_hash_fails_binding(self) -> None:
        code, payload = self.run_gate("evaluation-package-stale-candidate.json")
        self.assertEqual(3, code)
        self.assertIn("EVAL-EVIDENCE-BINDING", payload["failed_constraint_ids"])

    def test_candidate_hash_scope_mismatch_fails_binding(self) -> None:
        code, payload = self.run_gate("evaluation-package-scope-mismatch.json")
        self.assertEqual(3, code)
        self.assertIn("EVAL-EVIDENCE-BINDING", payload["failed_constraint_ids"])

    def test_false_pass_fails_closure(self) -> None:
        code, payload = self.run_gate("evaluation-package-false-pass.json")
        self.assertEqual(3, code)
        self.assertIn("EVAL-CLOSURE", payload["failed_constraint_ids"])

    def test_historical_template_omission_is_caught(self) -> None:
        code, payload = self.run_gate("evaluation-package-historical-omission.json")
        self.assertEqual(3, code)
        self.assertIn("EVAL-REPORT-COVERAGE", payload["failed_constraint_ids"])

    def test_historical_unbound_output_cannot_support_false_pass(self) -> None:
        code, payload = self.run_gate("evaluation-package-unbound-false-pass.json")
        self.assertEqual(3, code)
        self.assertIn("EVAL-CLOSURE", payload["failed_constraint_ids"])

    def test_out_of_scope_finding_cannot_support_false_pass(self) -> None:
        code, payload = self.run_gate("evaluation-package-out-of-scope-false-pass.json")
        self.assertEqual(3, code)
        self.assertIn("EVAL-CLOSURE", payload["failed_constraint_ids"])

    def test_stability_protocol_positive_shape(self) -> None:
        code, payload = self.run_stability_gate("evaluation-package-valid.json")
        self.assertEqual(0, code)
        self.assertEqual(
            {
                "passed_constraint_ids",
                "artifact_sha256",
                "measurements",
                "observables",
            },
            set(payload),
        )
        self.assertEqual(
            {
                "EVAL-REPORT-COVERAGE",
                "EVAL-EVIDENCE-BINDING",
                "EVAL-CLOSURE",
            },
            set(payload["measurements"]),
        )

    def test_stability_protocol_negative_shape(self) -> None:
        code, payload = self.run_stability_gate(
            "evaluation-package-stale-candidate.json"
        )
        self.assertEqual(3, code)
        self.assertEqual(
            {"failed_constraint_ids", "artifact_sha256", "measurements"},
            set(payload),
        )
        self.assertEqual(
            ["EVAL-EVIDENCE-BINDING"],
            payload["failed_constraint_ids"],
        )

    def test_candidate_hash_changes_with_content(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "SKILL.md").write_text("version one\n", encoding="utf-8")
            first = subprocess.run(
                [
                    sys.executable,
                    str(GATE),
                    "hash",
                    "--candidate-root",
                    str(root),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            (root / "SKILL.md").write_text("version two\n", encoding="utf-8")
            second = subprocess.run(
                [
                    sys.executable,
                    str(GATE),
                    "hash",
                    "--candidate-root",
                    str(root),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(0, first.returncode)
            self.assertEqual(0, second.returncode)
            self.assertNotEqual(
                json.loads(first.stdout)["candidate_sha256"],
                json.loads(second.stdout)["candidate_sha256"],
            )

    def test_git_tracked_scope_ignores_untracked_runtime_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = Path(directory)
            root = repository / "skill"
            root.mkdir()
            (root / "SKILL.md").write_text("tracked candidate\n", encoding="utf-8")
            (root / "reference.md").write_text("tracked reference\n", encoding="utf-8")
            init = subprocess.run(
                ["git", "init", str(repository)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(0, init.returncode, init.stderr)
            add = subprocess.run(
                [
                    "git",
                    "-C",
                    str(repository),
                    "add",
                    "skill/SKILL.md",
                    "skill/reference.md",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(0, add.returncode, add.stderr)

            def hash_candidate(scope: str) -> str:
                result = subprocess.run(
                    [
                        sys.executable,
                        str(GATE),
                        "hash",
                        "--candidate-root",
                        str(root),
                        "--scope",
                        scope,
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(0, result.returncode, result.stderr)
                return json.loads(result.stdout)["candidate_sha256"]

            tracked_before = hash_candidate("git-tracked")
            full_before = hash_candidate("full-directory")
            archive = root / "archive"
            archive.mkdir()
            (archive / "runtime-output.txt").write_text(
                "untracked private output\n",
                encoding="utf-8",
            )
            tracked_after = hash_candidate("git-tracked")
            full_after = hash_candidate("full-directory")
            self.assertEqual(tracked_before, tracked_after)
            self.assertNotEqual(full_before, full_after)

            (root / "reference.md").unlink()
            tracked_after_deletion = hash_candidate("git-tracked")
            self.assertNotEqual(tracked_after, tracked_after_deletion)


if __name__ == "__main__":
    unittest.main()
