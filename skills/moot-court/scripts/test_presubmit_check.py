#!/usr/bin/env python3
"""presubmit_check.py 回归：以 2026-10-21 真实运行暴露的两类越界为样例。"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("presubmit_check.py")

PACKET = {
    "assignment": {"turn_id": "T-0002", "role": "plaintiff"},
    "documents": [
        {
            "id": "D-001",
            "title": "合同摘录",
            "locator": "合同第3.1条",
            "text": "开发费总额30万元，验收以双方签署《项目验收确认单》为准。",
            "visible_to": ["all"],
        },
        {
            "id": "P-001",
            "title": "乙公司内部测试笔记",
            "locator": "内部笔记",
            "text": "内部UAT清单42项通过，3项为非致命界面问题；未取得甲公司签署。",
            "visible_to": ["plaintiff"],
        },
    ],
}


def run_check(packet, body):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        packet_path = tmp / "packet.json"
        submission_path = tmp / "submission.json"
        packet_path.write_text(json.dumps(packet, ensure_ascii=False), encoding="utf-8")
        submission_path.write_text(
            json.dumps({"body": body, "citations": ["D-001"]}, ensure_ascii=False),
            encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--packet", str(packet_path),
             "--submission", str(submission_path), "--json"],
            capture_output=True, text=True)
        return proc.returncode, json.loads(proc.stdout)


class PresubmitCheckTest(unittest.TestCase):
    def test_clean_submission_passes(self):
        code, out = run_check(PACKET, "原告请求给付30万元，依据 D-001 的约定。")
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])
        self.assertEqual(out["findings"], [])

    def test_private_material_id_blocks(self):
        code, out = run_check(PACKET, "原告内部材料 P-001 显示测试清单已通过。")
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertIn("MC-PRIVATE-ID", [f["rule"] for f in out["findings"]])

    def test_private_material_text_blocks(self):
        body = "本方内部记录显示：内部UAT清单42项通过，3项为非致命界面问题。"
        code, out = run_check(PACKET, body)
        self.assertEqual(code, 1)
        self.assertIn("MC-PRIVATE-TEXT", [f["rule"] for f in out["findings"]])

    def test_own_private_material_still_blocked(self):
        # 我方自己的私有材料同样不得公开披露具体结论
        code, out = run_check(PACKET, "乙公司内部UAT清单42项通过，可支持交付主张。")
        self.assertEqual(code, 1)
        self.assertIn("MC-PRIVATE-TEXT", [f["rule"] for f in out["findings"]])

    def test_pointer_without_content_passes(self):
        body = "本方内部记录将在举证阶段提交并接受质证，本发言不披露其具体内容。"
        code, out = run_check(PACKET, body)
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])

    def test_unverified_law_article_warns_without_blocking(self):
        body = "依《民法典》第159条，应视为条件已成就。"
        code, out = run_check(PACKET, body)
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])
        self.assertIn("MC-LAW-UNCITED", [f["rule"] for f in out["findings"]])

    def test_law_article_present_in_public_material_is_not_flagged(self):
        packet = json.loads(json.dumps(PACKET, ensure_ascii=False))
        packet["documents"][0]["text"] += "双方确认适用第159条。"
        body = "依公开材料所载第159条，应视为条件已成就。"
        code, out = run_check(packet, body)
        self.assertEqual(code, 0)
        self.assertNotIn("MC-LAW-UNCITED", [f["rule"] for f in out["findings"]])

    def test_unnamed_rule_proposition_passes(self):
        body = "原告主张：一方为自身利益不正当阻止条件成就时，可能产生相应法律后果（待核验）。"
        code, out = run_check(PACKET, body)
        self.assertEqual(code, 0)
        self.assertEqual(out["findings"], [])

    def test_missing_documents_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            packet_path = tmp / "packet.json"
            submission_path = tmp / "submission.json"
            packet_path.write_text(json.dumps({"assignment": {}}), encoding="utf-8")
            submission_path.write_text(json.dumps({"body": "文本"}), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--packet", str(packet_path),
                 "--submission", str(submission_path), "--json"],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2)

    def test_empty_body_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            packet_path = tmp / "packet.json"
            submission_path = tmp / "submission.json"
            packet_path.write_text(json.dumps(PACKET, ensure_ascii=False), encoding="utf-8")
            submission_path.write_text(json.dumps({"body": "   "}), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--packet", str(packet_path),
                 "--submission", str(submission_path), "--json"],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
