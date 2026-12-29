#!/usr/bin/env python3

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SKILL_ROOT = Path(__file__).resolve().parent.parent
SCANNER = SKILL_ROOT / "scripts" / "scan_materials.py"
HANDOFF = SKILL_ROOT / "scripts" / "material_processing_handoff.py"
CHECKER = SKILL_ROOT / "scripts" / "check_material_manifest.py"


class MaterialProcessingHandoffTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name).resolve()
        self.source = self.root / "input"
        self.source.mkdir()
        (self.source / "sample.pdf").write_bytes(b"%PDF-1.4 synthetic")
        scan = subprocess.run(
            ["python3", str(SCANNER), str(self.source), "--no-write-md"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(scan.returncode, 0, scan.stdout + scan.stderr)
        manifests = list((self.root / ".legal-material-organizer").rglob("materials_manifest.json"))
        self.assertEqual(len(manifests), 1)
        self.manifest_path = manifests[0]

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def run_handoff(self, *args: str) -> tuple[subprocess.CompletedProcess[str], dict]:
        completed = subprocess.run(
            ["python3", str(HANDOFF), *args],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        payload = json.loads(completed.stdout.strip().splitlines()[-1])
        return completed, payload

    def export_task(self) -> dict:
        completed, payload = self.run_handoff("export", "--manifest", str(self.manifest_path))
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(payload["task_count"], 1)
        return payload["tasks"][0]

    def write_result(self, payload: dict, name: str = "result.json") -> Path:
        path = self.root / name
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return path

    def check_manifest(self, path: Path | None = None) -> dict:
        completed = subprocess.run(
            ["python3", str(CHECKER), "--input", str(path or self.manifest_path)],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        return json.loads(completed.stdout.strip().splitlines()[-1])

    def completed_result(self, output_path: Path, readability: str = "readable") -> dict:
        task = self.export_task()
        return {
            "schema_version": 1,
            "material_id": task["material_id"],
            "candidate_id": task["candidate_id"],
            "status": "completed",
            "capability": "text_extract",
            "producer": "available-document-reader",
            "output_path": str(output_path),
            "variant_kind": "clean_markdown",
            "readability_status": readability,
        }

    def test_rescan_rechecks_readable_output_and_recovers_only_matching_bytes(self) -> None:
        original = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        output = Path(original["work_dir"]) / "sample.md"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("synthetic text", encoding="utf-8")
        good = output.read_bytes()
        result_path = self.write_result(self.completed_result(output))
        completed, receipt = self.run_handoff("record", "--manifest", str(self.manifest_path), "--result", str(result_path))
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        baseline = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        runs = baseline["processing_runs"]

        def rescan() -> dict:
            proc = subprocess.run([sys.executable, "-B", str(SCANNER), str(self.source), "--no-write-md"],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            candidates = list((self.root / ".legal-material-organizer").rglob("materials_manifest.json"))
            self.manifest_path = max(candidates, key=lambda p: p.parent.name)
            return json.loads(self.manifest_path.read_text(encoding="utf-8"))

        def verify(expected: int) -> None:
            proc = subprocess.run([sys.executable, "-B", str(CHECKER), "--input", str(self.manifest_path),
                                   "--verify-files"], capture_output=True, text=True)
            self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)

        verify(0)
        output.unlink()
        missing = rescan()
        material = missing["materials"][0]
        self.assertEqual((material["readability_status"], material["processing_need"], material["content_status"]),
                         ("unknown", "need_review", "needs_review"))
        self.assertTrue(material["needs_human_review"])
        self.assertTrue(any(c["candidate_type"] == "human_review" and c["status"] == "candidate"
                            for c in missing["follow_up_candidates"]))
        self.assertEqual(missing["processing_runs"], runs)
        self.assertEqual(material["primary_readable_variant_id"], receipt["variant_id"])
        self.check_manifest()
        verify(3)
        damaged = json.loads(json.dumps(missing))
        damaged["materials"][0]["needs_human_review"] = False
        damaged_path = self.root / "damaged.json"
        damaged_path.write_text(json.dumps(damaged), encoding="utf-8")
        invalid = subprocess.run([sys.executable, "-B", str(CHECKER), "--input", str(damaged_path)],
                                 capture_output=True, text=True)
        self.assertEqual(invalid.returncode, 3, invalid.stdout + invalid.stderr)

        output.write_text("modified", encoding="utf-8")
        changed = rescan()
        self.assertEqual(changed["materials"][0]["readability_status"], "unknown")
        verify(3)

        output.unlink()
        actual = output.with_name("actual.md")
        actual.write_bytes(good)
        output.symlink_to(actual)
        linked = rescan()
        self.assertEqual(linked["materials"][0]["processing_need"], "need_review")
        verify(3)
        output.unlink()

        output.write_bytes(good)
        restored = rescan()
        material = restored["materials"][0]
        self.assertEqual((material["readability_status"], material["processing_need"], material["content_status"]),
                         ("readable", "none", "completed"))
        self.assertEqual(restored["processing_runs"], runs)
        self.assertNotIn("readable_integrity", material["extra_json"])
        self.assertFalse(any(c["candidate_type"] == "human_review" and c["status"] == "candidate"
                             for c in restored["follow_up_candidates"]))
        verify(0)

    def test_work_directory_symlink_alias_is_accepted_without_weakening_boundary(self) -> None:
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        work = Path(manifest["work_dir"])
        work.mkdir(parents=True, exist_ok=True)
        alias = self.root / "work-alias"
        alias.symlink_to(work, target_is_directory=True)
        output = work / "alias-output.md"
        output.write_text("synthetic", encoding="utf-8")
        result_path = self.write_result(self.completed_result(alias / output.name))
        completed, _ = self.run_handoff("record", "--manifest", str(self.manifest_path), "--result", str(result_path))
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)

    def test_rescan_replaces_cancelled_review_without_losing_historical_run_link(self) -> None:
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        output = Path(manifest["work_dir"]) / "partial.md"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("synthetic", encoding="utf-8")
        result_path = self.write_result(self.completed_result(output, "partial"))
        result, receipt = self.run_handoff("record", "--manifest", str(self.manifest_path), "--result", str(result_path))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        old, = [c for c in data["follow_up_candidates"] if c.get("candidate_type") == "human_review"]
        old["status"] = "cancelled"
        self.manifest_path.write_text(json.dumps(data), encoding="utf-8")
        scan = subprocess.run([sys.executable, "-B", str(SCANNER), str(self.source), "--no-write-md"],
                              capture_output=True, text=True)
        self.assertEqual(scan.returncode, 0, scan.stdout + scan.stderr)
        manifests = list((self.root / ".legal-material-organizer").rglob("materials_manifest.json"))
        self.manifest_path = max(manifests, key=lambda p: p.parent.name)
        updated = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        reviews = [c for c in updated["follow_up_candidates"] if c.get("candidate_type") == "human_review"]
        self.assertIn(old, reviews)
        new, = [c for c in reviews if c["status"] == "candidate"]
        self.assertNotEqual(new["candidate_id"], old["candidate_id"])
        self.assertEqual(new["extra_json"]["source_run_id"], receipt["run_id"])
        self.check_manifest()

    def test_rescan_does_not_reuse_outside_work_variants(self) -> None:
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        work = Path(manifest["work_dir"])
        work.mkdir(parents=True, exist_ok=True)
        output = work / "partial.md"
        output.write_text("synthetic", encoding="utf-8")
        request = self.write_result(self.completed_result(output))
        result, receipt = self.run_handoff("record", "--manifest", str(self.manifest_path), "--result", str(request))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        outside = work.parent / "outside.md"
        outside.write_bytes(output.read_bytes())
        link = work / "outside-link"
        link.symlink_to(work.parent, target_is_directory=True)
        for suspect in (work / ".." / outside.name, link / outside.name):
            with self.subTest(path=str(suspect)):
                data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
                variant = next(v for v in data["variants"] if v["variant_id"] == receipt["variant_id"])
                variant["file_path"] = str(suspect)
                data["processing_runs"][0]["output_path"] = str(suspect)
                self.manifest_path.write_text(json.dumps(data), encoding="utf-8")
                scan = subprocess.run([sys.executable, "-B", str(SCANNER), str(self.source), "--no-write-md"],
                                      capture_output=True, text=True)
                self.assertEqual(scan.returncode, 0, scan.stdout + scan.stderr)
                manifests = list((self.root / ".legal-material-organizer").rglob("materials_manifest.json"))
                self.manifest_path = max(manifests, key=lambda p: p.parent.name)
                current = json.loads(self.manifest_path.read_text(encoding="utf-8"))["materials"][0]
                self.assertEqual(current["readability_status"], "unknown")
                self.assertTrue(current["needs_human_review"])
                checked = subprocess.run([sys.executable, "-B", str(CHECKER), "--input", str(self.manifest_path),
                                          "--verify-files"], capture_output=True, text=True)
                self.assertEqual(checked.returncode, 3)
                self.assertIn("STORAGE-SEPARATION", checked.stdout)

    def test_export_is_tool_neutral_and_traceable(self) -> None:
        task = self.export_task()
        self.assertEqual(task["processing_need"], "need_ocr_or_visual")
        self.assertEqual(task["material_id"], "M-000001")
        self.assertIn("text_extract", task["acceptable_capabilities"])
        rendered = json.dumps(task, ensure_ascii=False).casefold()
        self.assertNotIn("mineru", rendered)
        self.assertNotIn("pdf-processor", rendered)

    def test_completed_result_creates_traceable_readable_variant(self) -> None:
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        output = Path(manifest["work_dir"]) / "readable" / "sample.md"
        output.parent.mkdir(parents=True)
        output.write_text("合成提取文本", encoding="utf-8")
        result_path = self.write_result(self.completed_result(output))

        completed, receipt = self.run_handoff(
            "record", "--manifest", str(self.manifest_path), "--result", str(result_path)
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertTrue(receipt["changed"])
        updated = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        material = updated["materials"][0]
        self.assertEqual(material["processing_need"], "none")
        self.assertEqual(material["readability_status"], "readable")
        self.assertEqual(material["primary_readable_variant_id"], receipt["variant_id"])
        variant = next(item for item in updated["variants"] if item["variant_id"] == receipt["variant_id"])
        run = next(item for item in updated["processing_runs"] if item["run_id"] == receipt["run_id"])
        candidate = next(item for item in updated["follow_up_candidates"] if item["candidate_id"] == run["candidate_id"])
        self.assertEqual(variant["file_path"], str(output.resolve()))
        self.assertEqual(run["output_variant_id"], variant["variant_id"])
        self.assertEqual(candidate["status"], "completed")

        self.check_manifest()

    def test_same_result_is_idempotent(self) -> None:
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        output = Path(manifest["work_dir"]) / "sample.md"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("相同结果", encoding="utf-8")
        result_path = self.write_result(self.completed_result(output))
        first, first_receipt = self.run_handoff(
            "record", "--manifest", str(self.manifest_path), "--result", str(result_path)
        )
        self.assertEqual(first.returncode, 0)
        before = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        second, second_receipt = self.run_handoff(
            "record", "--manifest", str(self.manifest_path), "--result", str(result_path)
        )
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertFalse(second_receipt["changed"])
        self.assertEqual(second_receipt["run_id"], first_receipt["run_id"])
        after = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(before, after)

    def test_output_outside_work_is_blocked_without_mutation(self) -> None:
        output = self.root / "outside.md"
        output.write_text("不得登记", encoding="utf-8")
        result_path = self.write_result(self.completed_result(output))
        before = self.manifest_path.read_bytes()
        completed, payload = self.run_handoff(
            "record", "--manifest", str(self.manifest_path), "--result", str(result_path)
        )
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(payload["status"], "blocked")
        self.assertIn("work_dir", payload["error"])
        self.assertEqual(self.manifest_path.read_bytes(), before)

    def test_material_body_in_result_json_is_blocked(self) -> None:
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        output = Path(manifest["work_dir"]) / "sample.md"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("正文只应留在工作目录", encoding="utf-8")
        payload = self.completed_result(output)
        payload["extra_json"] = {"raw_text": "不应写入 manifest 的材料全文"}
        result_path = self.write_result(payload)
        before = self.manifest_path.read_bytes()
        completed, response = self.run_handoff(
            "record", "--manifest", str(self.manifest_path), "--result", str(result_path)
        )
        self.assertEqual(completed.returncode, 2)
        self.assertIn("材料正文", response["error"])
        self.assertEqual(self.manifest_path.read_bytes(), before)

    def test_missing_completed_output_is_blocked_without_mutation(self) -> None:
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        missing = Path(manifest["work_dir"]) / "missing.md"
        result_path = self.write_result(self.completed_result(missing))
        before = self.manifest_path.read_bytes()
        completed, payload = self.run_handoff(
            "record", "--manifest", str(self.manifest_path), "--result", str(result_path)
        )
        self.assertEqual(completed.returncode, 2)
        self.assertIn("已存在", payload["error"])
        self.assertEqual(self.manifest_path.read_bytes(), before)

    def test_symlink_output_is_blocked_without_mutation(self) -> None:
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        work_dir = Path(manifest["work_dir"])
        work_dir.mkdir(parents=True, exist_ok=True)
        real_output = work_dir / "real.md"
        real_output.write_text("合成结果", encoding="utf-8")
        link_output = work_dir / "link.md"
        link_output.symlink_to(real_output)
        result_path = self.write_result(self.completed_result(link_output))
        before = self.manifest_path.read_bytes()
        completed, payload = self.run_handoff(
            "record", "--manifest", str(self.manifest_path), "--result", str(result_path)
        )
        self.assertEqual(completed.returncode, 2)
        self.assertIn("符号链接", payload["error"])
        self.assertEqual(self.manifest_path.read_bytes(), before)

    def test_failed_result_routes_human_review(self) -> None:
        task = self.export_task()
        result_path = self.write_result(
            {
                "schema_version": 1,
                "material_id": task["material_id"],
                "candidate_id": task["candidate_id"],
                "status": "failed",
                "capability": "ocr",
                "producer": "available-text-reader",
                "error_message": "输入损坏，未生成可读文本",
            }
        )
        completed, receipt = self.run_handoff(
            "record", "--manifest", str(self.manifest_path), "--result", str(result_path)
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        updated = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        material = updated["materials"][0]
        self.assertTrue(material["needs_human_review"])
        self.assertTrue(any("输入损坏" in reason for reason in material["review_reasons"]))
        run = next(item for item in updated["processing_runs"] if item["run_id"] == receipt["run_id"])
        self.assertEqual(run["status"], "failed")
        self.assertEqual(run["error_message"], "输入损坏，未生成可读文本")
        self.assertTrue(
            any(
                item.get("material_id") == task["material_id"]
                and item.get("candidate_type") == "human_review"
                and item.get("status") == "candidate"
                for item in updated["follow_up_candidates"]
            )
        )
        self.check_manifest()

    def test_partial_result_keeps_review_route(self) -> None:
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        output = Path(manifest["work_dir"]) / "partial.md"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("部分可读结果", encoding="utf-8")
        result_path = self.write_result(self.completed_result(output, readability="partial"))
        completed, _receipt = self.run_handoff(
            "record", "--manifest", str(self.manifest_path), "--result", str(result_path)
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        updated = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        material = updated["materials"][0]
        self.assertEqual(material["processing_need"], "need_review")
        self.assertTrue(material["needs_human_review"])
        preprocess = next(item for item in updated["follow_up_candidates"] if item["candidate_type"] == "preprocess_material")
        self.assertEqual(preprocess["status"], "needs_review")
        self.check_manifest()

    def test_three_completed_runs_preserve_processing_observable(self) -> None:
        observed: list[list[str]] = []
        for index in range(3):
            run_root = self.root / f"repeat-{index}"
            source = run_root / "input"
            source.mkdir(parents=True)
            (source / "sample.pdf").write_bytes(b"%PDF-1.4 synthetic")
            scan = subprocess.run(
                ["python3", str(SCANNER), str(source), "--no-write-md"],
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.assertEqual(scan.returncode, 0, scan.stdout + scan.stderr)
            manifest_path = next((run_root / ".legal-material-organizer").rglob("materials_manifest.json"))
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            task_result = subprocess.run(
                ["python3", str(HANDOFF), "export", "--manifest", str(manifest_path)],
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.assertEqual(task_result.returncode, 0, task_result.stdout + task_result.stderr)
            task = json.loads(task_result.stdout)["tasks"][0]
            output = Path(manifest["work_dir"]) / "readable" / "sample.md"
            output.parent.mkdir(parents=True)
            output.write_text("三轮相同合成结果", encoding="utf-8")
            result_path = run_root / "result.json"
            result_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "material_id": task["material_id"],
                        "candidate_id": task["candidate_id"],
                        "status": "completed",
                        "capability": "text_extract",
                        "producer": "available-document-reader",
                        "output_path": str(output),
                        "variant_kind": "clean_markdown",
                        "readability_status": "readable",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            record = subprocess.run(
                [
                    "python3",
                    str(HANDOFF),
                    "record",
                    "--manifest",
                    str(manifest_path),
                    "--result",
                    str(result_path),
                ],
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.assertEqual(record.returncode, 0, record.stdout + record.stderr)
            observed.append(self.check_manifest(manifest_path)["observables"]["processing-closure-set"])
        self.assertEqual(observed, [observed[0], observed[0], observed[0]])

    def test_mismatched_candidate_is_blocked(self) -> None:
        task = self.export_task()
        result_path = self.write_result(
            {
                "schema_version": 1,
                "material_id": task["material_id"],
                "candidate_id": "follow_M_999999_need_ocr_or_visual",
                "status": "failed",
                "capability": "ocr",
                "producer": "available-text-reader",
                "error_message": "合成失败",
            }
        )
        completed, payload = self.run_handoff(
            "record", "--manifest", str(self.manifest_path), "--result", str(result_path)
        )
        self.assertEqual(completed.returncode, 2)
        self.assertIn("candidate_id", payload["error"])


class ReadabilityReplayTest(unittest.TestCase):
    """直接重报已登记的结果，不重新导出已关闭的预处理候选。"""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        work = root / "work"
        work.mkdir()
        source = root / "sample.csv"
        source.write_text("段落,内容\n甲,待确认\n", encoding="utf-8")
        self.output = work / "sample.md"
        self.output.write_text("甲：待确认\n", encoding="utf-8")
        material_id = "M-000001"
        candidate_id = "follow_M_000001_need_text_extract"
        original_id = "variant_M_000001_original"
        manifest = {
            "work_dir": str(work), "archive_dir": str(root / "archive"),
            "materials": [{
                "material_id": material_id, "display_code": "D001", "absolute_path": str(source),
                "primary_variant_id": original_id, "processing_need": "need_text_extract",
                "readability_status": "unknown", "needs_human_review": False, "review_reasons": [],
            }],
            "variants": [{
                "variant_id": original_id, "material_id": material_id, "variant_kind": "original",
                "file_path": str(source), "file_hash": hashlib.sha256(source.read_bytes()).hexdigest(),
            }],
            "processing_runs": [],
            "follow_up_candidates": [{
                "candidate_id": candidate_id, "material_id": material_id,
                "candidate_type": "preprocess_material", "status": "candidate",
            }],
        }
        self.path = root / "materials_manifest.json"
        self.path.write_text(json.dumps(manifest), encoding="utf-8")
        self.common = {
            "schema_version": 1, "material_id": material_id, "candidate_id": candidate_id,
            "capability": "text_extract", "producer": "text-reader",
        }

    def record(self, payload: dict, expected_code: int = 0) -> dict:
        request = self.path.with_name("result.json")
        request.write_text(json.dumps({**self.common, **payload}), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, "-IB", str(HANDOFF), "record", "--manifest", str(self.path),
             "--result", str(request)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc.returncode, expected_code, proc.stdout + proc.stderr)
        return json.loads(proc.stdout)

    def completed(self, readability: str) -> dict:
        return {
            "status": "completed", "output_path": str(self.output),
            "variant_kind": "clean_markdown", "readability_status": readability,
        }

    def assert_replay(self, result: dict) -> dict:
        first = self.record(result)
        self.assertTrue(first["changed"])
        before = self.path.read_bytes()
        self.assertEqual(self.record(result), {**first, "changed": False})
        self.assertEqual(self.path.read_bytes(), before)
        return first

    def assert_conflict(self, initial: str, correction: str) -> None:
        first = self.assert_replay(self.completed(initial))
        before = self.path.read_bytes()
        data = json.loads(before)
        (material,) = data["materials"]
        self.assertEqual(material["primary_readable_variant_id"], first["variant_id"])
        variant = next(v for v in data["variants"] if v["variant_id"] == first["variant_id"])
        self.assertEqual(variant["readability_status"], initial)
        self.assertEqual(material["readability_status"], initial)
        self.assertEqual(material["processing_need"], "need_review" if initial == "partial" else "none")
        reviews = [c for c in data["follow_up_candidates"] if c["candidate_type"] == "human_review"]
        self.assertEqual(len(reviews), int(initial == "partial"))
        if initial == "partial":
            self.assertTrue(material["needs_human_review"])
            self.assertIn(reviews[0]["reason"], material["review_reasons"])
            self.assertEqual(reviews[0]["extra_json"]["source_run_id"], first["run_id"])
        self.assert_valid_manifest()
        other = self.output.with_name("other.md")
        other.write_text("另一份合成结果\n", encoding="utf-8")
        for change in ({}, {"producer": "second-reader"}, {"output_path": str(other)}):
            with self.subTest(change=list(change)):
                self.path.write_bytes(before)
                inode = self.path.stat().st_ino
                response = self.record({**self.completed(correction), **change}, 2)
                self.assertEqual(response["status"], "blocked")
                if not change:
                    self.assertIn("可读性", response["error"])
                self.assertIn("新的候选项", response["error"])
                self.assertEqual(self.path.read_bytes(), before)
                self.assertEqual(self.path.stat().st_ino, inode)

    def test_partial_then_failed_retry_preserves_history(self) -> None:
        first = self.record(self.completed("partial"))
        before = json.loads(self.path.read_text())
        first_run = before["processing_runs"][0].copy()
        first_variant = before["variants"][-1].copy()
        failure = self.record({"status": "failed", "error_message": "合成重试失败"})
        after = json.loads(self.path.read_text())
        self.assertEqual(after["processing_runs"][0], first_run)
        self.assertEqual(after["variants"][-1], first_variant)
        candidate = next(c for c in after["follow_up_candidates"] if c["candidate_id"] == self.common["candidate_id"])
        self.assertEqual(candidate["extra_json"]["last_run_id"], failure["run_id"])
        self.assertNotIn("output_variant_id", candidate["extra_json"])
        self.assertEqual(after["materials"][0]["primary_readable_variant_id"], first["variant_id"])
        self.assert_valid_manifest()
        snapshot = self.path.read_bytes()
        self.assertFalse(self.record({"status": "failed", "error_message": "合成重试失败"})["changed"])
        self.assertEqual(self.path.read_bytes(), snapshot)

    def test_readable_to_partial_is_not_a_replay(self) -> None:
        self.assert_conflict("readable", "partial")

    def test_partial_to_readable_keeps_review(self) -> None:
        self.assert_conflict("partial", "readable")

    def add_second_candidate(self, data: dict) -> str:
        second_id = "follow_M_000001_second"
        data["follow_up_candidates"].append({
            "candidate_id": second_id, "material_id": self.common["material_id"],
            "candidate_type": "preprocess_material", "status": "candidate",
        })
        self.path.write_text(json.dumps(data), encoding="utf-8")
        return second_id

    def record_correction(
        self, initial: str, latest: str, *, separate_output: bool = False, legacy: bool = False
    ) -> tuple[dict, dict]:
        first = self.record(self.completed(initial))
        data = json.loads(self.path.read_bytes())
        if legacy:
            del data["processing_runs"][0]["extra_json"]["readability_status"]
            del data["processing_runs"][0]["candidate_id"]
        prior_candidates = data["follow_up_candidates"].copy()
        second_id = self.add_second_candidate(data)
        correction = self.completed(latest)
        if separate_output:
            other = self.output.with_name("second.md")
            other.write_text("甲，第二份合成文本。\n", encoding="utf-8")
            correction["output_path"] = str(other)
        before = self.path.read_bytes()
        self.assertEqual(self.record(correction, 2)["status"], "blocked")
        self.assertEqual(self.path.read_bytes(), before)
        second = self.assert_replay({**correction, "candidate_id": second_id})
        self.assertNotEqual(first["run_id"], second["run_id"])
        updated = json.loads(self.path.read_bytes())
        self.assertEqual(updated["processing_runs"][:-1], data["processing_runs"])
        for candidate in prior_candidates:
            self.assertIn(candidate, updated["follow_up_candidates"])
        after = self.path.read_bytes()
        self.assertEqual(self.record(self.completed(initial)), {**first, "changed": False})
        self.assertEqual(self.path.read_bytes(), after)
        return first, second

    def test_distinct_outputs_preserve_history_in_either_direction(self) -> None:
        start = self.path.read_bytes()
        for old, new in (("partial", "readable"), ("readable", "partial")):
            with self.subTest(initial=old):
                self.path.write_bytes(start)
                first, second = self.record_correction(old, new, separate_output=True)
                self.assertNotEqual(first["variant_id"], second["variant_id"])
                data = json.loads(self.path.read_bytes())
                material = data["materials"][0]
                self.assertEqual(material["primary_readable_variant_id"], second["variant_id"])
                self.assertEqual(material["readability_status"], new)
                self.assertEqual(material["processing_need"], "none" if new == "readable" else "need_review")
                outputs = {v["variant_id"]: v for v in data["variants"]}
                for receipt, status in ((first, old), (second, new)):
                    variant = outputs[receipt["variant_id"]]
                    self.assertEqual(variant["extra_json"]["source_run_id"], receipt["run_id"])
                    self.assertEqual(variant["readability_status"], status)
                    self.assertEqual(variant["is_primary_readable"], status == new)
                (review,) = [c for c in data["follow_up_candidates"] if c["candidate_type"] == "human_review"]
                self.assertEqual(review["extra_json"]["source_run_id"], (first if old == "partial" else second)["run_id"])
                self.assertIn(review["reason"], material["review_reasons"])
                self.assert_valid_manifest(3)
                data["processing_runs"].reverse()
                self.path.write_text(json.dumps(data), encoding="utf-8")
                self.assert_valid_manifest(3)

    def test_completed_historical_review_remains_valid_after_readable_replacement(self) -> None:
        self.record_correction("partial", "readable", separate_output=True)
        data = json.loads(self.path.read_bytes())
        material = data["materials"][0]
        review, = [item for item in data["follow_up_candidates"] if item["candidate_type"] == "human_review"]
        review["status"] = "completed"
        material["needs_human_review"] = False
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.assert_valid_manifest(3)
        for status in ("dismissed", "cancelled"):
            with self.subTest(status=status):
                review["status"] = status
                self.assert_invalid_manifest(data, "人工复核")

    def test_legacy_correction_preserves_the_owned_output(self) -> None:
        start = self.path.read_bytes()
        for separate in (True, False):
            with self.subTest(separate=separate):
                self.path.write_bytes(start)
                first, second = self.record_correction("partial", "readable", separate_output=separate, legacy=True)
                self.assertNotEqual(first["variant_id"], second["variant_id"])
                self.assert_valid_manifest(3)

    def test_identical_text_at_another_path_keeps_both_files_traceable(self) -> None:
        first = self.record(self.completed("partial"))
        data = json.loads(self.path.read_bytes())
        second_id = self.add_second_candidate(data)
        other = self.output.with_name("copy.md")
        other.write_bytes(self.output.read_bytes())
        second = self.assert_replay({**self.completed("readable"), "candidate_id": second_id, "output_path": str(other)})
        self.assertNotEqual(first["variant_id"], second["variant_id"])
        self.assert_valid_manifest(3)
        self.output.rename(self.output.with_suffix(".held"))
        self.assert_invalid_manifest(json.loads(self.path.read_bytes()), "不存在")

    def test_correction_cannot_overwrite_damaged_output_history(self) -> None:
        self.record(self.completed("partial"))
        data = json.loads(self.path.read_bytes())
        correction = {**self.completed("readable"), "candidate_id": self.add_second_candidate(data)}
        for target, field, value in (
            (data["processing_runs"][0], "producer", "wrong-reader"),
            (data["variants"][-1]["extra_json"], "source_run_id", "missing"),
            (data["variants"][-1], "readability_status", "readable"),
        ):
            with self.subTest(field=field), patch.dict(target, {field: value}):
                self.path.write_text(json.dumps(data), encoding="utf-8")
                before = self.path.read_bytes()
                self.assertEqual(self.record(correction, 2)["status"], "blocked")
                self.assertEqual(self.path.read_bytes(), before)
        self.path.write_text(json.dumps(data), encoding="utf-8")
        before = self.path.read_bytes()
        self.output.write_text("原文件已被覆盖\n", encoding="utf-8")
        self.assertIn("指纹", self.record(correction, 2)["error"])
        self.assertEqual(self.path.read_bytes(), before)

    def test_distinct_outputs_reject_damaged_history_and_current_state(self) -> None:
        first, second = self.record_correction("partial", "readable", separate_output=True)
        data = json.loads(self.path.read_bytes())
        material = data["materials"][0]
        old_run, current_run = data["processing_runs"]
        original, old, current = data["variants"]
        candidate, review, other = data["follow_up_candidates"]
        self.assert_valid_manifest(3)
        for target, key, wrong, expected in (
            (old_run, "output_path", current["file_path"], "输出路径"),
            (old_run, "output_variant_id", current["variant_id"], "输出路径"),
            (old_run, "producer", "wrong-reader", "生成者"),
            (old_run["extra_json"], "readability_status", "readable", "可读性"),
            (old_run["extra_json"], "candidate_id", other["candidate_id"], "候选关联"),
            (candidate, "status", "completed", "needs_review"),
            (candidate["extra_json"], "last_run_id", second["run_id"], "候选"),
            (candidate["extra_json"], "output_variant_id", second["variant_id"], "候选"),
            (old, "processing_status", "failed", "未标记 completed"),
            (old, "readability_status", "readable", "可读性"),
            (old, "file_hash", current["file_hash"], "指纹"),
            (old, "is_primary_readable", True, "主可读"),
            (old["extra_json"], "source_run_id", second["run_id"], "来源"),
            (old["extra_json"], "source_run_id", None, "来源"),
            (original, "is_primary_readable", True, "主可读"),
            (current, "is_primary_readable", False, "主可读"),
            (current_run, "output_variant_id", first["variant_id"], "输出路径"),
            (material, "primary_readable_variant_id", original["variant_id"], "主可读"),
            (material, "primary_readable_variant_id", first["variant_id"], "主可读"),
            (material, "readability_status", "partial", "可读性"),
            (material, "processing_need", "need_review", "待处理动作"),
            (material, "needs_human_review", False, "人工复核"),
            (material, "review_reasons", [], "人工复核"),
            (review, "status", "cancelled", "人工复核"),
            (review, "reason", "", "人工复核"),
            (review, "reason", "其他原因", "人工复核"),
            (review["extra_json"], "source_run_id", second["run_id"], "复核来源"),
            (data, "follow_up_candidates", [candidate, other], "未转人工复核"),
        ):
            with self.subTest(field=key, error=expected), patch.dict(target, {key: wrong}):
                self.assert_invalid_manifest(data, expected)
        self.output.write_text("改动历史文件\n", encoding="utf-8")
        self.assert_invalid_manifest(data, "指纹")

    def test_current_partial_requires_review_after_replacing_readable_output(self) -> None:
        first, _ = self.record_correction("readable", "partial", separate_output=True)
        data = json.loads(self.path.read_bytes())
        material = data["materials"][0]
        (review,) = [c for c in data["follow_up_candidates"] if c["candidate_type"] == "human_review"]
        with patch.dict(material, processing_need="none"):
            self.assert_invalid_manifest(data, "待处理动作")
        with patch.dict(material, readability_status="readable"):
            self.assert_invalid_manifest(data, "可读性")
        with patch.dict(review["extra_json"], source_run_id=first["run_id"]):
            self.assert_invalid_manifest(data, "复核来源")

    def assert_damaged_history(self, data: dict, expected: str) -> None:
        """同一份受损记录既不能验收，也不能被新候选的回写掩盖。"""
        third = self.output.with_name("third.md")
        third.write_text("另一份独立合成文本\n", encoding="utf-8")
        pending = {**data["follow_up_candidates"][0], "candidate_id": "third", "status": "pending"}
        pending.pop("extra_json", None)
        data = {**data, "follow_up_candidates": [*data["follow_up_candidates"], pending]}
        self.assert_invalid_manifest(data, expected)
        before = self.path.read_bytes()
        inode = self.path.stat().st_ino
        request = {**self.completed("readable"), "candidate_id": "third", "output_path": str(third)}
        self.assertEqual(self.record(request, 2)["status"], "blocked")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.path.stat().st_ino, inode)

    def test_legacy_owner_is_checked_before_registering_an_unrelated_output(self) -> None:
        start = self.path.read_bytes()
        for old, new in (("partial", "readable"), ("readable", "partial")):
            with self.subTest(initial=old):
                self.path.write_bytes(start)
                first = self.record(self.completed(old))
                data = json.loads(self.path.read_bytes())
                del data["processing_runs"][0]["extra_json"]["readability_status"]
                del data["processing_runs"][0]["candidate_id"]
                output = next(v for v in data["variants"] if v["variant_id"] == first["variant_id"])
                output["extra_json"]["source_run_id"] = "missing"
                second_id = self.add_second_candidate(data)
                other = self.output.with_name("new.md")
                other.write_text("独立的新文本\n", encoding="utf-8")
                before = self.path.read_bytes()
                inode = self.path.stat().st_ino
                request = {**self.completed(new), "candidate_id": second_id, "output_path": str(other)}
                self.assertIn("归属", self.record(request, 2)["error"])
                self.assertEqual(self.path.read_bytes(), before)
                self.assertEqual(self.path.stat().st_ino, inode)

    def add_foreign_input(self, data: dict) -> None:
        data["materials"].append({
            "material_id": "M-000002", "display_code": "D002", "primary_variant_id": "foreign",
            "readability_status": "readable", "processing_need": "none",
        })
        data["variants"].append({**data["variants"][0], "material_id": "M-000002", "variant_id": "foreign"})

    def test_output_parent_and_input_are_bound_to_the_same_material(self) -> None:
        first, second = self.record_correction("partial", "readable", separate_output=True)
        data = json.loads(self.path.read_bytes())
        run = data["processing_runs"][0]
        output = data["variants"][1]
        self.add_foreign_input(data)
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.assert_valid_manifest(4)
        for field, wrong in (
            ("parent_variant_id", None),
            ("parent_variant_id", "missing"),
            ("parent_variant_id", "foreign"),
            ("parent_variant_id", first["variant_id"]),
            ("input_variant_id", "foreign"),
            ("input_variant_id", first["variant_id"]),
            ("input_variant_id", second["variant_id"]),
        ):
            target = run if field == "input_variant_id" else output
            with self.subTest(field=field, wrong=wrong), patch.dict(target, {field: wrong}):
                self.assert_damaged_history(data, "变体")
        del run["extra_json"]["readability_status"]
        del output["parent_variant_id"]
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.assert_valid_manifest(4)
        self.assertEqual(self.record(self.completed("partial")), {**first, "changed": False})

    def test_shared_output_requires_each_producer_but_only_owner_matches_generator(self) -> None:
        first = self.record(self.completed("readable"))
        second_id = self.add_second_candidate(json.loads(self.path.read_bytes()))
        second = self.record({**self.completed("partial"), "candidate_id": second_id, "producer": "reader-B"})
        self.assertEqual(first["variant_id"], second["variant_id"])
        self.assert_valid_manifest()
        data = json.loads(self.path.read_bytes())
        old = data["processing_runs"][0]
        del old["producer"]
        self.assert_damaged_history(data, "处理者")
        for value in ("   ", 1, None):
            with self.subTest(producer=value), patch.dict(old, producer=value):
                self.assert_damaged_history(data, "处理者")

    def test_review_reasons_and_last_run_survive_failed_correction(self) -> None:
        first = self.record(self.completed("partial"))
        second_id = self.add_second_candidate(json.loads(self.path.read_bytes()))
        failure = self.record({"candidate_id": second_id, "status": "failed", "error_message": "第二份待核"})
        other = self.output.with_name("second.md")
        other.write_text("新文本\n", encoding="utf-8")
        self.record({**self.completed("readable"), "candidate_id": second_id, "output_path": str(other)})
        data = json.loads(self.path.read_bytes())
        material = data["materials"][0]
        reasons = material["review_reasons"]
        self.assertEqual(len(reasons), 2)
        _, review, second = data["follow_up_candidates"]
        self.assertEqual(review["extra_json"]["source_run_id"], failure["run_id"])
        self.assertEqual(review["reason"], reasons[1])
        self.assert_valid_manifest(3)
        data["processing_runs"].reverse()
        with patch.dict(material, review_reasons=reasons[1:]):
            self.assert_damaged_history(data, "复核原因")
        with patch.dict(review["extra_json"], source_run_id=first["run_id"]):
            self.assert_damaged_history(data, "复核来源")
        with patch.dict(second["extra_json"], last_run_id=failure["run_id"]):
            self.assert_damaged_history(data, "候选")
        review["reason"] = "；".join(reasons)
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.assert_valid_manifest(3)
        del second["extra_json"]["last_run_id"]
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.assert_valid_manifest(3)

    def test_unfinished_run_input_must_belong_to_its_material(self) -> None:
        first = self.record(self.completed("partial"))
        data = json.loads(self.path.read_bytes())
        self.add_foreign_input(data)
        second_id = self.add_second_candidate(data)
        initial = self.path.read_bytes()
        other = self.output.with_name("second.md")
        other.write_text("第二份合成文本\n", encoding="utf-8")
        retry = {**self.completed("readable"), "candidate_id": second_id, "output_path": str(other)}
        for status in ("failed", "needs_review"):
            self.path.write_bytes(initial)
            self.record({"candidate_id": second_id, "status": status, "error_message": "待确认"})
            data = json.loads(self.path.read_bytes())
            run = data["processing_runs"][-1]
            self.assertEqual(run["status"], status)
            for wrong in ("missing", "foreign"):
                with self.subTest(status=status, wrong=wrong), patch.dict(run, input_variant_id=wrong):
                    self.assert_invalid_manifest(data, "输入变体")
                    before = self.path.read_bytes()
                    stat = self.path.stat()
                    response = self.record(retry, 2)
                    self.assertEqual(response["status"], "blocked")
                    self.assertIn("输入变体", response["error"])
                    self.assertEqual(self.path.read_bytes(), before)
                    after = self.path.stat()
                    self.assertEqual(after.st_ino, stat.st_ino)
                    self.assertEqual(after.st_mtime_ns, stat.st_mtime_ns)
                    self.assertEqual(after.st_ctime_ns, stat.st_ctime_ns)

            original = run.pop("input_variant_id")
            self.assertEqual(original, data["materials"][0]["primary_variant_id"])
            for fields in (
                {"input_variant_id": original}, {"input_variant_id": first["variant_id"]},
                {"input_variant_id": None}, {},
            ):
                with self.subTest(status=status, fields=fields), patch.dict(run, fields):
                    self.path.write_text(json.dumps(data), encoding="utf-8")
                    self.assert_valid_manifest(3)
                    self.assert_replay(retry)
                    updated = json.loads(self.path.read_bytes())
                    self.assertEqual(updated["processing_runs"][:-1], data["processing_runs"])
                    self.assertEqual(updated["materials"][1], data["materials"][1])
                    self.assert_valid_manifest(4)

    def test_unrecorded_retry_can_be_completed_before_final_validation(self) -> None:
        self.record(self.completed("partial"))
        data = json.loads(self.path.read_bytes())
        second_id = self.add_second_candidate(data)
        for status in ("failed", "needs_review"):
            with self.subTest(status=status):
                data["follow_up_candidates"][-1]["status"] = status
                self.assert_invalid_manifest(data, "缺少回写运行")
                self.assert_replay({**self.completed("readable"), "candidate_id": second_id})
                self.assert_valid_manifest()

    def test_other_material_does_not_block_record_or_pass_final_validation(self) -> None:
        data = json.loads(self.path.read_bytes())
        data["materials"].append({"material_id": "M-000002", "display_code": "D002"})
        data["follow_up_candidates"].append({
            "material_id": "M-000002", "candidate_id": "unrelated",
            "candidate_type": "preprocess_material", "status": "completed",
        })
        self.assert_invalid_manifest(data, "缺少回写运行")
        self.assert_replay(self.completed("partial"))
        updated = json.loads(self.path.read_bytes())
        self.assertEqual(updated["materials"][1], data["materials"][1])
        self.assertEqual(updated["follow_up_candidates"][1], data["follow_up_candidates"][1])
        self.assert_invalid_manifest(updated, "缺少回写运行")

    def test_shared_variant_keeps_each_runs_readability(self) -> None:
        first, second = self.record_correction("readable", "partial")
        self.assertEqual(first["variant_id"], second["variant_id"])
        original = self.completed("readable")
        before = self.path.read_bytes()
        data = json.loads(before)
        variant = next(v for v in data["variants"] if v["variant_id"] == first["variant_id"])
        self.assertEqual(variant["readability_status"], "partial")
        self.assertEqual(variant["extra_json"]["source_run_id"], second["run_id"])
        self.assert_valid_manifest()
        runs = {r["run_id"]: r["extra_json"] for r in data["processing_runs"]}
        self.assertEqual(runs[first["run_id"]]["readability_status"], "readable")
        self.assertEqual(runs[second["run_id"]]["readability_status"], "partial")
        with self.subTest(replay="original"):
            self.assertEqual(self.record(original), {**first, "changed": False})
        with self.subTest(replay="correction"):
            self.assertIn("可读性", self.record(self.completed("partial"), 2)["error"])
        self.assertEqual(self.path.read_bytes(), before)

        # 旧清单没有运行快照，变体已归第二次运行，不能替第一次推定任一状态。
        del runs[first["run_id"]]["readability_status"]
        self.assert_invalid_manifest(data, "归属")
        before = self.path.read_bytes()
        for status in ("readable", "partial"):
            with self.subTest(legacy=status):
                self.assertIn("归属", self.record(self.completed(status), 2)["error"])
                self.assertEqual(self.path.read_bytes(), before)

    def test_shared_variant_can_resolve_partial_without_losing_review(self) -> None:
        first, second = self.record_correction("partial", "readable")
        self.assertEqual(first["variant_id"], second["variant_id"])
        before = self.path.read_bytes()
        data = json.loads(before)
        self.assertEqual(data["materials"][0]["processing_need"], "none")
        (review,) = [c for c in data["follow_up_candidates"] if c["candidate_type"] == "human_review"]
        self.assertEqual(review["extra_json"]["source_run_id"], first["run_id"])
        self.assertEqual(self.record(self.completed("partial")), {**first, "changed": False})
        self.assertEqual(self.record(self.completed("readable"), 2)["status"], "blocked")
        correction = {**self.completed("readable"), "producer": "second-reader"}
        self.assertIn("可读性", self.record(correction, 2)["error"])
        self.assertEqual(self.path.read_bytes(), before)
        self.assert_valid_manifest()

        # 不依赖运行在清单中的先后顺序。
        data["processing_runs"].reverse()
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.assert_valid_manifest()
        data["materials"][0]["processing_need"] = "need_review"
        self.assert_invalid_manifest(data, "仍保留待处理动作")
        data["materials"][0]["processing_need"] = "none"
        data["follow_up_candidates"].remove(review)
        self.assert_invalid_manifest(data, "未转人工复核")

    def test_shared_variant_rejects_inconsistent_status(self) -> None:
        first, second = self.record_correction("readable", "partial")
        before = self.path.read_bytes()
        for damage, expected in (
            ("old_candidate", "未闭合为 completed"),
            ("partial_candidate", "needs_review"),
            ("snapshot", "可读性"),
            ("current_need", "待处理动作"),
            ("wrong_owner", "可读性"),
            ("missing_owner", "来源"),
        ):
            with self.subTest(damage=damage):
                data = json.loads(before)
                variant = next(v for v in data["variants"] if v["variant_id"] == second["variant_id"])
                if damage == "old_candidate":
                    data["follow_up_candidates"][0]["status"] = "needs_review"
                elif damage == "partial_candidate":
                    data["follow_up_candidates"][1]["status"] = "completed"
                elif damage == "snapshot":
                    data["processing_runs"][0]["extra_json"]["readability_status"] = "unknown"
                elif damage == "current_need":
                    data["materials"][0]["processing_need"] = "none"
                elif damage == "wrong_owner":
                    variant["extra_json"]["source_run_id"] = first["run_id"]
                else:
                    del variant["extra_json"]["source_run_id"]
                self.assert_invalid_manifest(data, expected)

    def check_files(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-IB", str(CHECKER), "--input", str(self.path), "--verify-files"],
            capture_output=True, text=True, check=False,
        )

    def assert_invalid_manifest(self, data: dict, expected: str) -> None:
        self.path.write_text(json.dumps(data), encoding="utf-8")
        checked = self.check_files()
        self.assertEqual(checked.returncode, 3, checked.stdout + checked.stderr)
        self.assertIn("[PROCESSING-CLOSURE]", checked.stdout)
        self.assertIn(expected, checked.stdout)

    def assert_valid_manifest(self, file_count: int = 2) -> None:
        checked = self.check_files()
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertIn(f"files-checked={file_count}", checked.stdout)
        result = json.loads(checked.stdout.splitlines()[-1])
        self.assertEqual(result["observables"]["files-checked"], file_count)

    def test_legacy_replay_requires_variant_ownership(self) -> None:
        result = self.completed("partial")
        first = self.record(result)
        data = json.loads(self.path.read_bytes())
        del data["processing_runs"][0]["extra_json"]["readability_status"]
        variant = next(v for v in data["variants"] if v["variant_id"] == first["variant_id"])
        self.path.write_text(json.dumps(data), encoding="utf-8")
        before = self.path.read_bytes()
        self.assert_valid_manifest()
        self.assertEqual(self.record(result), {**first, "changed": False})
        self.assertIn("可读性", self.record(self.completed("readable"), 2)["error"])
        self.assertEqual(self.path.read_bytes(), before)
        # 旧运行可只在 extra_json 保留候选编号，换处理者仍须核对原输出归属。
        del data["processing_runs"][0]["candidate_id"]
        self.path.write_text(json.dumps(data), encoding="utf-8")
        before = self.path.read_bytes()
        self.assert_valid_manifest()
        correction = {**self.completed("readable"), "producer": "second-reader"}
        self.assertIn("可读性", self.record(correction, 2)["error"])
        self.assertEqual(self.path.read_bytes(), before)
        for source in ("other-run", None):
            with self.subTest(source=source):
                variant["extra_json"] = {"source_run_id": source} if source else {}
                self.path.write_text(json.dumps(data), encoding="utf-8")
                before = self.path.read_bytes()
                self.assertEqual(self.record(result, 2)["status"], "blocked")
                self.assertIn("归属", self.record(correction, 2)["error"])
                self.assertEqual(self.path.read_bytes(), before)

    def test_missing_recorded_variant_blocks_replay(self) -> None:
        result = self.completed("readable")
        first = self.record(result)
        data = json.loads(self.path.read_bytes())
        data["variants"] = [v for v in data["variants"] if v["variant_id"] != first["variant_id"]]
        self.path.write_text(json.dumps(data), encoding="utf-8")
        before = self.path.read_bytes()
        response = self.record(result, 2)
        self.assertIn("输出变体", response["error"])
        self.assertEqual(self.path.read_bytes(), before)

    def test_missing_file_is_checked_before_replay(self) -> None:
        self.record(self.completed("readable"))
        before = self.path.read_bytes()
        self.output.rename(self.output.with_suffix(".held"))
        for status in ("readable", "partial"):
            with self.subTest(status=status):
                response = self.record(self.completed(status), 2)
                self.assertIn("已存在的普通文件", response["error"])
                self.assertEqual(self.path.read_bytes(), before)

    def test_non_completed_results_replay_without_output(self) -> None:
        for status in ("failed", "needs_review"):
            with self.subTest(status=status):
                self.assert_replay({"status": status, "error_message": "原文待核"})

    def test_unfinished_candidate_can_retry_without_losing_review(self) -> None:
        initial = self.path.read_bytes()
        for status in ("failed", "needs_review"):
            with self.subTest(status=status):
                self.path.write_bytes(initial)
                self.record({"status": status, "error_message": "原文待核"})
                before = json.loads(self.path.read_bytes())
                self.assert_replay(self.completed("readable"))
                after = json.loads(self.path.read_bytes())
                self.assertEqual(after["processing_runs"][:-1], before["processing_runs"])
                self.assertEqual(after["materials"][0]["review_reasons"], before["materials"][0]["review_reasons"])
                (review,) = [c for c in before["follow_up_candidates"] if c["candidate_type"] == "human_review"]
                self.assertIn(review, after["follow_up_candidates"])
                self.assert_valid_manifest()


if __name__ == "__main__":
    unittest.main()
