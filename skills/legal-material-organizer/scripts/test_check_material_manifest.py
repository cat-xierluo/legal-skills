#!/usr/bin/env python3

from __future__ import annotations

import json
import hashlib
import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SKILL_ROOT = Path(__file__).resolve().parent.parent
CHECKER = SKILL_ROOT / "scripts" / "check_material_manifest.py"
SCANNER = SKILL_ROOT / "scripts" / "scan_materials.py"
ASSETS = SKILL_ROOT / "assets"


class MaterialManifestCheckerTest(unittest.TestCase):
    def test_not_readable_requires_current_route_and_preserves_completed_review(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            data = json.loads((ASSETS / "stability-manifest-valid.json").read_text(encoding="utf-8"))
            material = data["materials"][0]
            material.update(readability_status="not_readable", processing_need="none",
                            needs_human_review=False, review_reasons=["不可读待核"])
            data["follow_up_candidates"] = []

            def check(expected: int) -> dict:
                path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                result, payload = self.run_checker_args("--input", str(path))
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                return payload

            self.assertIn("UNCERTAINTY-ROUTING", check(3)["failed_constraint_ids"])
            review = {"candidate_id": "review", "material_id": "M-000001", "candidate_type": "human_review",
                      "status": "candidate", "reason": "不可读待核"}
            data["follow_up_candidates"] = [review]
            check(0)
            for status in ("dismissed", "cancelled"):
                with self.subTest(status=status):
                    review["status"] = status
                    material["needs_human_review"] = True
                    self.assertIn("UNCERTAINTY-ROUTING", check(3)["failed_constraint_ids"])
                    data["follow_up_candidates"].append({"candidate_id": "finished-preprocess", "material_id": "M-000001",
                                                         "candidate_type": "preprocess_material", "status": "needs_review"})
                    self.assertIn("UNCERTAINTY-ROUTING", check(3)["failed_constraint_ids"])
                    data["follow_up_candidates"].pop()
            review["status"] = "completed"
            material["needs_human_review"] = False
            check(0)
            review["reason"] = "历史不同事项"
            self.assertIn("UNCERTAINTY-ROUTING", check(3)["failed_constraint_ids"])
            data["follow_up_candidates"] = []
            material["needs_human_review"] = True
            check(0)  # An explicit review flag without any stale candidate remains supported.

    def test_work_path_traversal_and_directory_links_do_not_read_external_output(self) -> None:
        spec = importlib.util.spec_from_file_location("review_manifest_checker", CHECKER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            manifest, output = self._writeback_fixture(root)
            original = json.loads(manifest.read_text(encoding="utf-8"))
            outside = root / "outside.md"
            outside.write_bytes(output.read_bytes())
            alias = root / "alias-work"
            alias.symlink_to(output.parent, target_is_directory=True)
            linked = output.parent / "external-link"
            linked.symlink_to(root, target_is_directory=True)
            real_sha = module._sha256

            def guarded_sha(path: Path) -> str:
                self.assertNotEqual(path.resolve(), outside.resolve(), "不得读取越界文件")
                return real_sha(path)

            for suspect in (output.parent / ".." / outside.name, linked / outside.name):
                with self.subTest(path=str(suspect)):
                    data = json.loads(json.dumps(original))
                    variant = next(v for v in data["variants"] if v["variant_kind"] == "clean_markdown")
                    variant["file_path"] = str(suspect)
                    data["processing_runs"][0]["output_path"] = str(suspect)
                    violations, _ = module.validate_manifest(data)
                    self.assertTrue(violations["STORAGE-SEPARATION"])
                    with patch.object(module, "_sha256", side_effect=guarded_sha):
                        module.verify_recorded_files(data, violations)
                    manifest.write_text(json.dumps(data), encoding="utf-8")
                    result, payload = self.run_checker_args("--input", str(manifest), "--verify-files")
                    self.assertEqual(result.returncode, 3)
                    self.assertIn("STORAGE-SEPARATION", payload["failed_constraint_ids"])

            data = json.loads(json.dumps(original))
            variant = next(v for v in data["variants"] if v["variant_kind"] == "clean_markdown")
            variant["file_path"] = str(alias / output.name)
            manifest.write_text(json.dumps(data), encoding="utf-8")
            result, _ = self.run_checker_args("--input", str(manifest), "--verify-files")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_tmp_alias_and_resolved_work_path_are_equivalent(self) -> None:
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            root = Path(tmp)
            manifest, _ = self._writeback_fixture(root)
            data = json.loads(manifest.read_text(encoding="utf-8"))
            data["work_dir"] = str(root / "work")
            manifest.write_text(json.dumps(data), encoding="utf-8")
            result, _ = self.run_checker_args("--input", str(manifest), "--verify-files")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def run_checker(self, fixture: str) -> tuple[subprocess.CompletedProcess[str], dict]:
        result = subprocess.run(
            ["python3", str(CHECKER), "--input", str(ASSETS / fixture)],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        return result, payload

    def test_contract_and_success_payload_have_the_same_observables(self) -> None:
        import re

        contract = json.loads((SKILL_ROOT / "config/instruction-stability-contract.json").read_text())
        header = (SKILL_ROOT / "SKILL.md").read_text().split("---", 2)[1]
        version = re.search(r'(?m)^\s*version:\s*["\x27]?([\d.]+)', header)
        self.assertIsNotNone(version)
        self.assertEqual(contract["skill"], {"name": SKILL_ROOT.name, "version": version[1]})
        fields = {item["id"] for item in contract["stability"]["observables"]}
        self.assertIn("files-checked", fields)
        for case in contract["cases"]:
            if case["expected_exit_code"] == 0:
                with self.subTest(case=case["id"]):
                    fixture = SKILL_ROOT / case["artifacts"][0]["path"]
                    result, payload = self.run_checker_args("--input", str(fixture))
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertEqual(set(payload["observables"]), fields)
                    self.assertEqual(payload["observables"]["files-checked"], 0)
                    self.assertIn("files-unverified", result.stdout)

    def test_valid_fixture_passes_all_constraints(self) -> None:
        result, payload = self.run_checker("stability-manifest-valid.json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(
            payload["passed_constraint_ids"],
            [
                "STORAGE-SEPARATION",
                "TRACEABILITY-INTEGRITY",
                "UNCERTAINTY-ROUTING",
                "PROCESSING-CLOSURE",
            ],
        )

    def test_completed_processing_fixture_passes(self) -> None:
        result, payload = self.run_checker("stability-manifest-processing-complete.json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PROCESSING-CLOSURE", payload["passed_constraint_ids"])

    def test_legacy_output_without_confirmed_origin_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            data = json.loads((ASSETS / "stability-manifest-processing-complete.json").read_text(encoding="utf-8"))
            del data["variants"][1]["extra_json"]
            path.write_text(json.dumps(data), encoding="utf-8")
            result = subprocess.run(["python3", "-sB", str(CHECKER), "--input", str(path)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
            self.assertIn("PROCESSING-CLOSURE", json.loads(result.stdout.strip().splitlines()[-1])["failed_constraint_ids"])

    def test_completed_candidate_without_writeback_isolated(self) -> None:
        result, payload = self.run_checker("stability-manifest-processing-without-writeback.json")
        self.assertEqual(result.returncode, 3)
        self.assertEqual(payload["failed_constraint_ids"], ["PROCESSING-CLOSURE"])

    def test_processing_payload_in_metadata_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            data = json.loads((ASSETS / "stability-manifest-processing-complete.json").read_text(encoding="utf-8"))
            data["processing_runs"][0]["extra_json"]["result_extra"] = {"raw_text": "合成材料正文"}
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            result = subprocess.run(
                ["python3", str(CHECKER), "--input", str(path)],
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            payload = json.loads(result.stdout.strip().splitlines()[-1])
            self.assertEqual(result.returncode, 3)
            self.assertEqual(payload["failed_constraint_ids"], ["PROCESSING-CLOSURE"])

    def test_storage_mutation_isolated(self) -> None:
        result, payload = self.run_checker("stability-manifest-storage-under-archive.json")
        self.assertEqual(result.returncode, 3)
        self.assertEqual(payload["failed_constraint_ids"], ["STORAGE-SEPARATION"])

    def test_historical_archive_payload_isolated(self) -> None:
        result, payload = self.run_checker("stability-manifest-historical-archive-payload.json")
        self.assertEqual(result.returncode, 3)
        self.assertEqual(payload["failed_constraint_ids"], ["STORAGE-SEPARATION"])

    def test_broken_reference_mutation_isolated(self) -> None:
        result, payload = self.run_checker("stability-manifest-broken-reference.json")
        self.assertEqual(result.returncode, 3)
        self.assertEqual(payload["failed_constraint_ids"], ["TRACEABILITY-INTEGRITY"])

    def test_unrouted_uncertainty_mutation_isolated(self) -> None:
        result, payload = self.run_checker("stability-manifest-unrouted-uncertainty.json")
        self.assertEqual(result.returncode, 3)
        self.assertEqual(payload["failed_constraint_ids"], ["UNCERTAINTY-ROUTING"])

    def test_real_scanner_manifest_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "input"
            source.mkdir()
            (source / "sample.pdf").write_bytes(b"%PDF-1.4 synthetic")
            scan = subprocess.run(
                ["python3", str(SCANNER), str(source), "--no-write-md"],
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.assertEqual(scan.returncode, 0, scan.stdout + scan.stderr)
            manifests = list((root / ".legal-material-organizer").rglob("materials_manifest.json"))
            self.assertEqual(len(manifests), 1)
            result = subprocess.run(
                ["python3", str(CHECKER), "--input", str(manifests[0])],
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def _writeback_fixture(self, root: Path) -> tuple[Path, Path]:
        source = root / "input"
        source.mkdir()
        (source / "sample.pdf").write_bytes(b"%PDF-1.4 synthetic")
        archive = root / "metadata"
        work = root / "work"
        scan = subprocess.run(
            ["python3", str(SCANNER), str(source), "--no-write-md",
             "--archive-dir", str(archive), "--work-dir", str(work)],
            check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.assertEqual(scan.returncode, 0, scan.stdout + scan.stderr)
        manifest, = archive.rglob("materials_manifest.json")
        handoff = SKILL_ROOT / "scripts" / "material_processing_handoff.py"
        export = subprocess.run(
            ["python3", str(handoff), "export", "--manifest", str(manifest)],
            check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.assertEqual(export.returncode, 0, export.stdout + export.stderr)
        task, = json.loads(export.stdout)["tasks"]
        output = work / "readable.md"
        work.mkdir(exist_ok=True)
        output.write_text("合成提取文本", encoding="utf-8")
        result_path = root / "result.json"
        result_path.write_text(json.dumps({
            "schema_version": 1, "material_id": task["material_id"],
            "candidate_id": task["candidate_id"], "status": "completed",
            "capability": "text_extract", "producer": "synthetic-reader",
            "output_path": str(output), "variant_kind": "clean_markdown",
            "readability_status": "readable",
        }, ensure_ascii=False), encoding="utf-8")
        record = subprocess.run(
            ["python3", str(handoff), "record", "--manifest", str(manifest), "--result", str(result_path)],
            check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.assertEqual(record.returncode, 0, record.stdout + record.stderr)
        return manifest, output

    def run_checker_args(self, *args: str) -> tuple[subprocess.CompletedProcess[str], dict]:
        result = subprocess.run(
            ["python3", str(CHECKER), *args],
            check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        return result, payload

    def test_verify_files_passes_while_output_matches_writeback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest, output = self._writeback_fixture(Path(tmp))
            result, payload = self.run_checker_args("--input", str(manifest), "--verify-files")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("files-checked=", result.stdout.splitlines()[0])
            self.assertEqual(payload["observables"]["files-checked"], 2)
            self.assertEqual(
                hashlib.sha256(output.read_bytes()).hexdigest(),
                next(v for v in json.loads(manifest.read_text())["variants"] if v["variant_kind"] == "clean_markdown")["file_hash"],
            )

    def test_verify_files_rejects_edited_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest, output = self._writeback_fixture(Path(tmp))
            output.write_text("回写后被其他编辑器改动的文本", encoding="utf-8")
            result, payload = self.run_checker_args("--input", str(manifest), "--verify-files")
            self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
            self.assertIn("PROCESSING-CLOSURE", payload["failed_constraint_ids"])
            self.assertIn("变体文件内容与清单指纹不一致", result.stdout)
            self.assertNotIn("DOMAIN_VERIFIED", result.stdout)

    def test_verify_files_rejects_missing_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest, output = self._writeback_fixture(Path(tmp))
            output.unlink()
            result, payload = self.run_checker_args("--input", str(manifest), "--verify-files")
            self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
            self.assertIn("PROCESSING-CLOSURE", payload["failed_constraint_ids"])
            self.assertIn("变体文件不存在", result.stdout)

    def test_verify_files_rejects_output_replaced_by_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest, output = self._writeback_fixture(root)
            held = root / "held.md"
            output.rename(held)
            output.symlink_to(held)
            result, payload = self.run_checker_args("--input", str(manifest), "--verify-files")
            self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
            self.assertIn("变体文件不存在或不是普通文件", result.stdout)

    def test_structural_check_without_verify_files_declares_scope(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest, output = self._writeback_fixture(Path(tmp))
            output.unlink()
            result, payload = self.run_checker_args("--input", str(manifest))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("files-unverified", result.stdout.splitlines()[0])
            self.assertEqual(payload["observables"]["files-checked"], 0)

    def test_three_runs_preserve_contract_observables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "input"
            source.mkdir()
            (source / "sample.pdf").write_bytes(b"%PDF-1.4 synthetic")
            observed: list[dict] = []
            seen_manifests: set[Path] = set()
            for _ in range(3):
                scan = subprocess.run(
                    ["python3", str(SCANNER), str(source), "--no-write-md", "--fresh"],
                    check=False,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                self.assertEqual(scan.returncode, 0, scan.stdout + scan.stderr)
                manifests = set((root / ".legal-material-organizer").rglob("materials_manifest.json"))
                current = manifests - seen_manifests
                self.assertEqual(len(current), 1)
                seen_manifests = manifests
                result = subprocess.run(
                    ["python3", str(CHECKER), "--input", str(current.pop())],
                    check=False,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                observed.append(json.loads(result.stdout.strip().splitlines()[-1])["observables"])
            self.assertEqual(observed, [observed[0], observed[0], observed[0]])


if __name__ == "__main__":
    unittest.main()
