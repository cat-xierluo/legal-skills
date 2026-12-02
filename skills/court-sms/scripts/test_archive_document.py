"""Synthetic tests for archive_document.py. Uses fictitious case numbers and a temp tree."""
import datetime as dt
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import archive_document as ad

SCRIPT = Path(__file__).with_name("archive_document.py")
RECEIVED = dt.date(2026, 12, 2)
RECORD_INPUT = {"sms_raw": "合成短信", "received_at": "2026-12-02T09:41:00+08:00"}


class CaseNoTests(unittest.TestCase):
    def test_keys_normalize_brackets_and_spaces(self):
        base = ad.case_no_keys("（2099）示例法院知民初0000号")
        self.assertEqual(base, ["（2099）示例法院知民初0000号"])
        self.assertEqual(ad.case_no_keys("(2099)示例法院 知民初 0000号"), base)
        self.assertEqual(ad.case_no_keys("案号（2099）示例法院民初0000号，另（2099）示例协查0000号"),
                         ["（2099）示例法院民初0000号", "（2099）示例协查0000号"])
        self.assertEqual(ad.case_no_keys("无案号文本"), [])

    def test_norm_keeps_brackets(self):
        self.assertEqual(ad.norm_case_no("(2099) 京 1号"), "（2099）京1号")


def make_tree(root: Path, legacy: bool = False) -> Path:
    case = root / "260101 测试 与 示例 著作权"
    (case / "00 - 📅 日程管理").mkdir(parents=True, exist_ok=True)
    (case / "08 - 🏛️ 法院送达").mkdir(exist_ok=True)
    (case / "00 - 📅 日程管理" / "case.yaml").write_text(
        "meta:\n  法院案号: （2099）示例法院知民初0000号\n案件基本信息:\n  案件名称: 测试与示例著作权纠纷\n",
        encoding="utf-8")
    (case / "08 - 🏛️ 法院送达" / ("260920 传票（测试与示例著作权）_20250920收.pdf" if legacy
                                  else "260920 传票.pdf")).write_bytes(b"%PDF-1.4\n")
    return case


def make_manifest(root: Path, name: str = "民初434测试-判决 .pdf") -> Path:
    staging = root / "staging"
    staging.mkdir(exist_ok=True)
    f = staging / name
    f.write_bytes(b"%PDF-1.4\n%%demo\n")
    m = staging / "download-manifest.json"
    m.write_text(json.dumps({"status": "downloaded", "documents": [
        {"name": name, "file": str(f), "court_name": "示例人民法院", "document_id": "doc-demo"}]},
        ensure_ascii=False), encoding="utf-8")
    return m


class PlanTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.case = make_tree(self.root)
        self.manifest = make_manifest(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def _plan(self, **kw):
        return ad.plan(self.manifest, kw.get("case_no", "（2099）示例法院知民初0000号"), kw.get("parties", []),
                       self.root, kw.get("received", RECEIVED), self.root, kw.get("rename"), kw.get("case_choice"))

    def test_case_no_match_targets_court_subdir_with_yymmdd_name(self):
        p = self._plan()
        self.assertEqual(p["match"]["by"], "case_no")
        self.assertEqual(p["warnings"], [])
        self.assertTrue(p["target_dir"].endswith("08 - 🏛️ 法院送达"))
        self.assertEqual(p["items"][0]["name"], "261202 民初434测试-判决.pdf")

    def test_legacy_convention_followed(self):
        make_tree(self.root, legacy=True)
        p = self._plan()
        self.assertEqual(p["items"][0]["convention"], "legacy")
        self.assertTrue(p["items"][0]["name"].endswith("_20261202收.pdf"))

    def test_rename_override(self):
        p = self._plan(rename="261202 民事判决书")
        self.assertEqual(p["items"][0]["name"], "261202 民事判决书.pdf")
        self.assertEqual(p["items"][0]["convention"], "override")

    def test_parties_match_with_cross_court_warning(self):
        p = self._plan(case_no="（2099）示例法院知民初0001号", parties=["测试", "示例"])
        self.assertEqual(p["status"], "case_selection_required")
        p = self._plan(case_no="（2099）示例法院知民初0001号", parties=["测试", "示例"], case_choice=self.case)
        self.assertEqual(p["match"]["by"], "confirmed_case_dir")
        self.assertIn("（2099）示例法院知民初0001号", p["items"][0]["name"])
        self.assertEqual(len(p["warnings"]), 1)

    def test_duplicate_case_number_requires_selection(self):
        second = self.root / "260102 独立目录"
        second.mkdir()
        (second / "case.yaml").write_text("法院案号: （2099）示例法院知民初0000号\n", encoding="utf-8")
        p = self._plan()
        self.assertEqual(p["status"], "case_selection_required")
        self.assertEqual(len(p["match"]["candidates"]), 2)
        self.assertIsNone(p["match"]["dir"])

    def test_same_parties_without_known_numbers_require_selection(self):
        second = self.root / "260102 测试 与 示例 另案"
        second.mkdir()
        p = self._plan(case_no="（2099）示例法院知民初0001号", parties=["测试", "示例"])
        self.assertEqual(p["status"], "case_selection_required")
        self.assertEqual(len(p["match"]["candidates"]), 2)
        self.assertIsNone(p["match"]["dir"])

    def test_missing_case_number_never_creates_with_configured_or_explicit_root(self):
        config = self.root / "config"
        config.mkdir()
        (config / "workspace.json").write_text(json.dumps({"case_root": str(self.root)}), encoding="utf-8")
        with mock.patch.object(ad, "CONFIG_DIR", config):
            for root in (None, self.root):
                p = ad.plan(self.manifest, "", [], root, RECEIVED, self.root, None)
                self.assertEqual(p["status"], "case_number_required")
                with self.assertRaises(ValueError):
                    ad.apply_plan(p)
        self.assertFalse(any("未知案号" in folder.name for folder in self.root.iterdir()))

    def test_no_match_creates_dir_under_root(self):
        p = self._plan(case_no="（2099）另一法院民初0000号", parties=["甲", "乙"])
        self.assertTrue(p["will_create_case_dir"])
        self.assertEqual(p["status"], "planned")
        self.assertTrue(p["target_dir"].endswith("08 - 🏛️ 法院送达"))

    def test_no_match_in_plain_cwd_preserves_default_creation_and_name(self):
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d).resolve()
            with mock.patch.object(ad, "CONFIG_DIR", directory / "absent"):
                p = ad.plan(self.manifest, "（2099）另一法院民初0000号", ["示例甲", "示例乙"],
                            None, RECEIVED, directory, None)
            self.assertEqual(p["status"], "planned")
            self.assertTrue(p["will_create_case_dir"])
            target = Path(p["items"][0]["dest"])
            self.assertIn(directory, target.parents)
            self.assertFalse(target.exists())
            self.assertEqual(p["items"][0]["convention"], "legacy(default)")
            self.assertTrue(target.name.endswith("_20261202收.pdf"))
            ad.apply_plan(p, move=False)
            self.assertTrue(target.is_file())

    def test_cwd_is_case_dir_archives_in_place(self):
        p = ad.plan(self.manifest, "（2099）示例法院知民初0000号", [], None, RECEIVED, self.case, None)
        self.assertEqual(p["base"]["basis"], "cwd_is_case_dir")
        self.assertEqual(p["match"]["dir"], str(self.case))

    def test_cwd_case_dir_without_recorded_case_number_requires_confirmation(self):
        meta = self.case / "00 - 📅 日程管理" / "case.yaml"
        meta.write_text("案件基本信息:\n  案件名称: 测试与示例著作权纠纷\n", encoding="utf-8")
        case_no = "（2099）另一法院知民初0001号"
        result = subprocess.run(
            [sys.executable, "-S", str(SCRIPT), "plan", "--manifest", str(self.manifest),
             "--case-no", case_no, "--received", RECEIVED.isoformat()],
            cwd=self.case, capture_output=True, text=True)
        p = json.loads(result.stdout)
        self.assertEqual(p["status"], "case_selection_required")
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("target_dir", p)
        self.assertNotIn("items", p)
        with self.assertRaises(ValueError):
            ad.apply_plan(p)
        self.assertEqual(len(list((self.case / "08 - 🏛️ 法院送达").iterdir())), 1)

        confirmed = ad.plan(self.manifest, case_no, [], None, RECEIVED, self.case, None,
                            case_choice=self.case)
        self.assertEqual(confirmed["status"], "planned")
        self.assertEqual(confirmed["match"]["by"], "confirmed_case_dir")
        self.assertEqual(confirmed["match"]["dir"], str(self.case))

    def test_missing_base_reports(self):
        p = ad.plan(self.manifest, "（2099）示例法院知民初0000号", [], Path("/nonexistent/__x__"), RECEIVED, self.root, None)
        self.assertEqual(p["status"], "base_missing")

    def test_empty_manifest_rejected(self):
        m = self.root / "empty.json"
        m.write_text('{"status":"empty","documents":[]}', encoding="utf-8")
        with self.assertRaises(ValueError):
            ad.plan(m, "（2099）示例法院知民初0000号", [], self.root, RECEIVED, self.root, None)


class ApplyAndRecordTests(unittest.TestCase):
    def run_record_cli(self, root, applied, info, *evidence_options):
        receipt = root / "applied.json"
        receipt.write_text(json.dumps(applied), encoding="utf-8")
        record_input = root / "record-input.json"
        record_input.write_text(json.dumps(info), encoding="utf-8")
        args = [str(SCRIPT), "record", "--applied-json", str(receipt), "--input", str(record_input), *evidence_options]
        with mock.patch.object(ad, "ARCHIVE_DIR", root / "archive"), mock.patch.object(sys, "argv", args), \
                redirect_stdout(io.StringIO()) as output:
            self.assertEqual(ad.main(), 0)
        return json.loads(output.getvalue())

    def test_record_cli_requires_explicit_evidence_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            base_args = [str(SCRIPT), "record", "--applied-json", "unused.json", "--input", "unused.json"]
            with mock.patch.object(ad, "ARCHIVE_DIR", root / "archive"), \
                    mock.patch.object(sys, "argv", base_args), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    ad.main()
                self.assertEqual(error.exception.code, 2)
            self.assertFalse((root / "archive").exists())

    def test_apply_copy_and_duplicate_and_record(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            make_tree(root)
            manifest = make_manifest(root)
            kw = dict(case_no="（2099）示例法院知民初0000号", parties=[], root=root, received=RECEIVED)
            p1 = ad.plan(manifest, kw["case_no"], [], root, RECEIVED, root, None)
            p1 = ad.apply_plan(p1, move=False)
            self.assertEqual(p1["status"], "archived")
            first = Path(p1["items"][0]["dest"])
            self.assertTrue(first.exists())
            p2 = ad.apply_plan(ad.plan(manifest, kw["case_no"], [], root, RECEIVED, root, None), move=False)
            second = Path(p2["items"][0]["dest"])
            self.assertNotEqual(first, second)
            self.assertTrue(second.name.endswith("_2.pdf"))
            out = self.run_record_cli(root, p1, RECORD_INPUT, "--service-pending")
            later = self.run_record_cli(root, p2, RECORD_INPUT, "--service-pending")
            rec = json.loads(Path(out["record_path"]).read_text(encoding="utf-8"))
            self.assertNotEqual(out["record_path"], later["record_path"])
            self.assertEqual(rec["download"]["status"], "success")
            self.assertFalse(Path(rec["archive"]["target_path"]).is_absolute())
            self.assertNotIn("sms_raw", out)
            self.assertEqual(rec["document"]["service"]["status"], "pending")
            self.assertEqual(rec["document"]["deadline_status"], "pending")
            self.assertIsNone(rec["document"]["appeal_deadline"])
            self.assertEqual(oct(os.stat(out["record_path"]).st_mode & 0o777), "0o600")

    def test_cli_applies_reviewed_target_after_new_case_appears(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            original = make_tree(root)
            manifest = make_manifest(root)
            planned = subprocess.run([sys.executable, str(SCRIPT), "plan", "--manifest", str(manifest),
                                      "--case-no", "（2099）示例法院知民初0000号"],
                                     cwd=root, check=True, capture_output=True, text=True)
            plan_path = root / "plan.json"
            plan_path.write_text(planned.stdout, encoding="utf-8")
            other_case = root / "260102 合成同案号目录"
            other_case.mkdir()
            (other_case / "case.yaml").write_text("法院案号: （2099）示例法院知民初0000号\n", encoding="utf-8")
            applied = subprocess.run([sys.executable, str(SCRIPT), "apply", "--plan-json", str(plan_path)],
                                     cwd=other_case, check=True, capture_output=True, text=True)
            item = json.loads(applied.stdout)["items"][0]
            self.assertIn(original, Path(item["dest"]).parents)
            self.assertTrue(Path(item["dest"]).is_file())
            self.assertFalse(Path(item["source"]).exists())

    def test_new_target_collision_does_not_overwrite_or_move_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_tree(root)
            plan = ad.plan(make_manifest(root), "（2099）示例法院知民初0000号", [], root, RECEIVED, root, None)
            item = plan["items"][0]
            target = Path(item["dest"])
            target.write_bytes(b"existing")
            with self.assertRaises(ValueError):
                ad.apply_plan(plan)
            self.assertEqual(target.read_bytes(), b"existing")
            self.assertTrue(Path(item["source"]).exists())

    def test_archive_preserves_ofd_and_binds_evidence_per_document_recipient(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_tree(root)
            manifest = make_manifest(root)
            data = json.loads(manifest.read_text(encoding="utf-8"))
            ofd = manifest.parent / "示例附件.ofd"
            with zipfile.ZipFile(ofd, "w") as bundle:
                bundle.writestr("OFD.xml", "<OFD/>")
            data["documents"].append({"file": ofd.name, "name": ofd.name, "document_id": "ofd-demo"})
            manifest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            planned = ad.plan(manifest, "（2099）示例法院知民初0000号", [], root, RECEIVED, root, None)
            evidence = root / "evidence.json"
            evidence.write_text(json.dumps({
                "document_id": "doc-demo", "recipient_id": "recipient-demo",
                "service_basis": {"checked": True, "ref": "demo consent"},
                "conflict_checked": True, "has_conflict": False,
                "evidence": [{"kind": "court_delivery_receipt", "event": "delivered", "date": "2099-12-01",
                              "document_ids": ["doc-demo"], "recipient_id": "recipient-demo",
                              "checked": True, "ref": "demo receipt"}],
            }), encoding="utf-8")
            second = root / "second-recipient.json"
            second.write_text('{"document_id":"doc-demo","recipient_id":"recipient-second","evidence":[]}',
                              encoding="utf-8")
            with mock.patch.object(ad, "ARCHIVE_DIR", root / "archive"):
                with self.assertRaises(ValueError):
                    ad.write_record(planned, RECORD_INPUT, [])
                applied = ad.apply_plan(planned)
                with self.assertRaises(ValueError):
                    ad.write_record(applied, RECORD_INPUT, [evidence, evidence])
            context = "合成程序历程：曾退回管辖，现案重新立案"
            single = self.run_record_cli(root, {**applied, "items": applied["items"][:1]}, RECORD_INPUT,
                                         "--service-file", str(evidence))
            single_record = json.loads(Path(single["record_path"]).read_text(encoding="utf-8"))
            self.assertEqual(single_record["document"]["recipient_id"], "recipient-demo")
            self.assertEqual(single_record["document"]["service"]["status"], "confirmed")
            result = self.run_record_cli(root, applied, {**RECORD_INPUT, "context_notes": [context]},
                                         "--service-file", str(evidence), "--service-file", str(second))
            archived = Path(applied["items"][1]["dest"])
            self.assertEqual(archived.suffix, ".ofd")
            self.assertTrue(zipfile.is_zipfile(archived))
            record = json.loads(Path(result["record_path"]).read_text(encoding="utf-8"))
            self.assertNotIn("document", record)
            self.assertEqual(record["archive"]["context_notes"], [context])
            entries = {(entry["document_id"], entry["recipient_id"]): entry for entry in record["documents"]}
            self.assertEqual(entries[("doc-demo", "recipient-demo")]["service"]["served_on"], "2099-12-01")
            self.assertEqual(entries[("doc-demo", "recipient-second")]["service"]["status"], "pending")
            self.assertEqual(entries[("ofd-demo", None)]["service"]["status"], "pending")
            self.assertTrue(entries[("ofd-demo", None)]["target_path"].endswith(".ofd"))


if __name__ == "__main__":
    unittest.main()
