"""Synthetic tests for archive_document.py. Uses fictitious case numbers and a temp tree."""
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import archive_document as ad

SCRIPT = Path(__file__).with_name("archive_document.py")
RECEIVED = dt.date(2026, 12, 2)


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
        self.root = Path(self._tmp.name)
        self.case = make_tree(self.root)
        self.manifest = make_manifest(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def _plan(self, **kw):
        return ad.plan(self.manifest, kw.get("case_no", "（2099）示例法院知民初0000号"), kw.get("parties", []),
                       self.root, kw.get("received", RECEIVED), self.root, kw.get("rename"))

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
        self.assertEqual(p["match"]["by"], "parties")
        self.assertEqual(len(p["warnings"]), 1)

    def test_no_match_creates_dir_under_root(self):
        p = self._plan(case_no="（2099）另一法院民初0000号", parties=["甲", "乙"])
        self.assertTrue(p["will_create_case_dir"])
        self.assertEqual(p["status"], "planned")
        self.assertTrue(p["target_dir"].endswith("08 - 🏛️ 法院送达"))

    def test_no_match_in_plain_cwd_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            p = ad.plan(self.manifest, "（2099）另一法院民初0000号", ["张三", "李四"], None, RECEIVED, Path(d), None)
            self.assertEqual(p["status"], "no_match_in_cwd")
            self.assertIn("next", p)

    def test_cwd_is_case_dir_archives_in_place(self):
        p = ad.plan(self.manifest, "（2099）示例法院知民初0000号", [], None, RECEIVED, self.case, None)
        self.assertEqual(p["base"]["basis"], "cwd_is_case_dir")
        self.assertEqual(p["match"]["dir"], str(self.case))

    def test_missing_base_reports(self):
        p = ad.plan(self.manifest, "（2099）示例法院知民初0000号", [], Path("/nonexistent/__x__"), RECEIVED, self.root, None)
        self.assertEqual(p["status"], "base_missing")

    def test_empty_manifest_rejected(self):
        m = self.root / "empty.json"
        m.write_text('{"status":"empty","documents":[]}', encoding="utf-8")
        with self.assertRaises(ValueError):
            ad.plan(m, "（2099）示例法院知民初0000号", [], self.root, RECEIVED, self.root, None)


class ApplyAndRecordTests(unittest.TestCase):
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
            with mock.patch.object(ad, "ARCHIVE_DIR", root / "skill-archive"):
                out = ad.write_record(p1, "【示例人民法院】测试你好", "2026-12-02T09:41:00+08:00",
                                      kw["case_no"], [], "https://zxfw.example/x", manifest, None)
            rec = out["record"]
            self.assertEqual(rec["download"]["status"], "success")
            self.assertEqual(rec["document"]["service"]["status"], "pending")
            self.assertEqual(rec["document"]["deadline_status"], "pending")
            self.assertIsNone(rec["document"]["appeal_deadline"])
            self.assertEqual(oct(os.stat(out["record_path"]).st_mode & 0o777), "0o600")


if __name__ == "__main__":
    unittest.main()
