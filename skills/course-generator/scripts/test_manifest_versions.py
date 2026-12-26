"""用纯文本小课复查初始化、版本标识和最终验收。"""

import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from index_sources import build_index
from ledger_tool import command_init, parse_args
from verify_course import main as verify


SKILL = Path(__file__).resolve().parents[1]


class ManifestVersionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=SKILL / "scripts")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "course"
        self.root.mkdir()
        self.source = self.root.parent / "source.txt"
        self.manifest = self.root / "course-manifest.json"
        index = self.root / "source-index.json"
        overview = "00 测量方法 - 总览.md"
        chapter = "01 记录方法.md"
        evidence = (
            "测量水温时，先把温度计放入水中，保持探头与杯底之间的距离，等到读数稳定后再记录温度。"
            "每次记录还要写清测量时间和取样位置，注明温度单位和测量次数，便于下一次在相同条件下复测。"
        )
        self.source.write_text(evidence, encoding="utf-8")
        build_index(self.source, index)
        command_init(parse_args([
            "init", "--source-index", str(index), "--source-root", str(self.source),
            "--manifest", str(self.manifest), "--title", "测量方法", "--overview-file", overview,
        ]))
        self.data = json.loads(self.manifest.read_text(encoding="utf-8"))
        (self.root / overview).write_text("# 测量方法 - 总览\n\n本章介绍水温的测量与记录。\n", encoding="utf-8")
        (self.root / chapter).write_text(f"# 记录方法\n\n## 测量水温\n\n{evidence}\n", encoding="utf-8")
        self.data["chapters"] = [{
            "id": "CH-01", "file": chapter, "title": "记录方法", "section_headings": ["测量水温"],
            "source_refs": ["SRC-001#L0001-L0001"], "material_ids": ["MAT-001"], "image_ids": [],
        }]
        self.data["materials"] = [{
            "id": "MAT-001", "type": "操作", "summary": "测量水温并记录取样位置",
            "source_refs": ["SRC-001#L0001-L0001"], "source_block_ids": ["BLK-00001"],
            "coverage_terms": ["测量水温", "取样位置"], "disposition": "include",
            "target_chapter_id": "CH-01", "target_section_heading": "测量水温",
            "reader_evidence": {"quotes": [evidence]},
        }]
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.current = re.search(r'^version: "([^"]+)"$', skill, re.M).group(1)

    def check_course(self, expected_failures):
        self.manifest.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
        with redirect_stdout(io.StringIO()) as output:
            code = verify([str(self.root), "--source-root", str(self.source)])
        lines = output.getvalue().splitlines()
        self.assertEqual(code, int(bool(expected_failures)), output.getvalue())
        report = json.loads(lines[-1])
        self.assertEqual(report["failed_constraint_ids"], expected_failures, output.getvalue())
        self.assertIn(f"v{self.current}", lines[0])
        return report

    def test_current_version(self):
        self.assertEqual(self.data["schema_version"], "1.8")
        self.assertEqual(self.data["generator_version"], self.current)
        report = self.check_course([])
        versions = report["measurements"]["CG-CONTRACT-MANIFEST"]
        self.assertEqual(versions["generator-version"], self.current)
        self.assertEqual(versions["schema-version"], "1.8")
        self.assertFalse(any("generator_version" in line for line in report["manual_checks"]))
        with redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit) as stop:
            verify(["--help"])
        self.assertEqual(stop.exception.code, 0)
        self.assertIn(f"v{self.current}", output.getvalue())

    def test_older_generator_warns_and_preserves_origin(self):
        self.data["generator_version"] = "2.10.1"
        report = self.check_course([])
        warnings = "\n".join(report["manual_checks"])
        self.assertIn("2.10.1", warnings)
        self.assertIn(self.current, warnings)
        self.assertEqual(json.loads(self.manifest.read_text(encoding="utf-8")), self.data)

    def test_unknown_numeric_version_is_not_silently_current(self):
        self.data["generator_version"] = "999.0.0"
        report = self.check_course([])
        self.assertTrue(any("999.0.0" in line for line in report["manual_checks"]))

    def test_invalid_generator(self):
        schema = json.loads((SKILL / "config/course-manifest.schema.json").read_text(encoding="utf-8"))
        pattern = schema["properties"]["generator_version"]["pattern"]
        self.assertIsNotNone(re.search(pattern, self.current))
        for value in ("无意义", "2.10", "02.10.1", "2.10.1\n", " ", None, 123):
            with self.subTest(value=value):
                self.data["generator_version"] = value
                self.check_course(["CG-CONTRACT-MANIFEST"])
                if isinstance(value, str):
                    self.assertIsNone(re.search(pattern, value))

    def test_old_schema_still_fails(self):
        self.data["schema_version"] = "1.7"
        self.check_course(["CG-CONTRACT-MANIFEST"])


if __name__ == "__main__":
    unittest.main()
