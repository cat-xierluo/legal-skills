"""Real DOCX regressions for generic agent special-authorization input."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from lxml import etree

SKILL = Path(__file__).resolve().parent.parent
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MISSING = object()


def generate(case_type, authorization, directory, stem):
    source = directory / f"{stem}.json"
    output = directory / f"{stem}.docx"
    agent = {"姓名": "合成代理人"}
    if authorization is not MISSING:
        agent["特别授权"] = authorization
    source.write_text(json.dumps({"当事人": {"委托诉讼代理人": [agent]}},
                                 ensure_ascii=False), encoding="utf-8")
    result = subprocess.run([sys.executable, "-B", str(SKILL / "scripts/fill_template.py"),
                             "--case-type", case_type, "--elements", str(source),
                             "--output", str(output), "--layout-check", "docx"],
                            capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise AssertionError(result.stdout + result.stderr)
    with zipfile.ZipFile(output) as archive:
        return etree.fromstring(archive.read("word/document.xml"))


def run_agent(agent, directory, stem, case_type="44"):
    source = directory / f"{stem}.json"
    output = directory / f"{stem}.docx"
    source.write_text(json.dumps({"当事人": {"委托诉讼代理人": [agent]}},
                                 ensure_ascii=False), encoding="utf-8")
    result = subprocess.run([sys.executable, "-B", str(SKILL / "scripts/fill_template.py"),
                             "--case-type", case_type, "--elements", str(source),
                             "--output", str(output), "--layout-check", "docx"],
                            capture_output=True, text=True, timeout=90)
    root = None
    if result.returncode == 0:
        with zipfile.ZipFile(output) as archive:
            root = etree.fromstring(archive.read("word/document.xml"))
    return result, root


def paragraph_text(paragraph):
    return "".join(node.text or "" for node in paragraph.iter(W + "t"))


def authority_paragraph(root):
    matches = [p for p in root.iter(W + "p") if paragraph_text(p).startswith("代理权限：")]
    if len(matches) != 1:
        raise AssertionError(f"代理权限段数：{len(matches)}")
    return matches[0]


class GenericAgentAuthorization(unittest.TestCase):
    def test_only_explicit_true_checks_special_authorization(self):
        with tempfile.TemporaryDirectory(prefix="ecg-agent-authority-") as tmp:
            directory = Path(tmp)
            for case in ("44", "46", "06-sale"):
                baseline = generate(case, MISSING, directory, case + "-base")
                base_text = paragraph_text(authority_paragraph(baseline))
                self.assertIn("特别授权□", base_text)
                self.assertIn("姓名：合成代理人", "".join(
                    paragraph_text(p) for p in baseline.iter(W + "p")))
                for i, value in enumerate((True, False, "未知", "false", "true", "是", [], {}, 1, 0, None, "", MISSING)):
                    with self.subTest(case=case, value=value):
                        actual = generate(case, value, directory, f"{case}-{i}")
                        expected = base_text.replace("特别授权□", "特别授权☑") if value is True else base_text
                        paragraph = authority_paragraph(actual)
                        self.assertEqual(paragraph_text(paragraph), expected)
                        if value is True:
                            checked = [t for t in paragraph.iter(W + "t") if "☑" in (t.text or "")]
                            self.assertEqual(len(checked), 1)
                            checked[0].text = checked[0].text.replace("☑", "□", 1)
                        # Reverting the sole approved character must restore the entire
                        # document XML: run/style/space, grids/merges and all other content.
                        self.assertEqual(etree.tostring(actual), etree.tostring(baseline))

    def test_non_boolean_and_identity_less_true_warn_instead_of_silent_blank(self):
        with tempfile.TemporaryDirectory(prefix="ecg-agent-warning-") as tmp:
            directory = Path(tmp)
            for i, value in enumerate(("是", [], {})):
                with self.subTest(value=value):
                    result, root = run_agent(
                        {"姓名": "合成代理人", "特别授权": value}, directory, f"warn-{i}")
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertIn("警告", result.stderr)
                    self.assertIn("特别授权", result.stderr)
                    self.assertIn("待核", result.stderr)
                    self.assertIn("特别授权□", paragraph_text(authority_paragraph(root)))
            result, root = run_agent({"特别授权": True}, directory, "no-identity")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("警告", result.stderr)
            self.assertIn("姓名/单位/职务/联系电话均为空", result.stderr)
            self.assertIn("待核", result.stderr)
            self.assertIn("特别授权□", paragraph_text(authority_paragraph(root)))


if __name__ == "__main__":
    unittest.main()
