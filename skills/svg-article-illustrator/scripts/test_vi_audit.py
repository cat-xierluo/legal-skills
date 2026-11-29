"""vi_audit 的正反例。"""

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest


SCRIPT = pathlib.Path(__file__).with_name("vi_audit.py")

SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 450">
<rect x="0" y="0" width="800" height="450" rx="{canvas}" fill="{bg}"/>
{fills}
<rect x="40" y="60" width="200" height="60" rx="10"/>
<text x="60" y="100" font-size="{font}" fill="#243B32">标签</text>
<path d="M40 200 H400" stroke="#1B6249" stroke-width="{stroke}"/>
{extra}
</svg>"""


def write(directory, name, bg="#F5F3EE", canvas=20, font=26, stroke=2, fills=None, extra=""):
    fills = fills if fills is not None else '<rect x="0" y="0" width="10" height="10" fill="#1B6249"/>'
    path = pathlib.Path(directory) / name
    path.write_text(SVG.format(bg=bg, canvas=canvas, font=font, stroke=stroke, fills=fills, extra=extra),
                    encoding="utf-8")
    return path


class ViAuditTests(unittest.TestCase):
    def run_audit(self, *paths, extra=()):
        result = subprocess.run([sys.executable, str(SCRIPT), "--json", *extra, *map(str, paths)],
                                capture_output=True, text=True)
        return result, json.loads(result.stdout) if result.stdout.strip().startswith("{") else None

    def test_consistent_set_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = write(tmp, "a.svg", font=26, stroke=2)
            b = write(tmp, "b.svg", font=29, stroke=3)
            result, report = self.run_audit(a, b)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(report["ok"])

    def test_background_and_palette_drift_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = write(tmp, "a.svg", bg="#F5F3EE",
                      fills='<rect width="10" height="10" fill="#1B6249"/><rect width="10" height="10" fill="#1B6249"/><rect width="10" height="10" fill="#1B6249"/>')
            b = write(tmp, "b.svg", bg="#DCE8FD",
                      fills='<rect width="10" height="10" fill="#1655DD"/><rect width="10" height="10" fill="#1655DD"/><rect width="10" height="10" fill="#1655DD"/>')
            c = write(tmp, "c.svg", bg="#FBE9DC",
                      fills='<rect width="10" height="10" fill="#A0471F"/><rect width="10" height="10" fill="#A0471F"/><rect width="10" height="10" fill="#A0471F"/>')
            result, report = self.run_audit(a, b, c)
            self.assertNotEqual(result.returncode, 0)
            codes = {p["code"] for p in report["problems"]}
            self.assertIn("BACKGROUND_FAMILIES", codes)
            self.assertIn("PALETTE_DRIFT", codes)
            self.assertIn("PALETTE_SHARE", codes)

    def test_markdown_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = write(tmp, "a.svg", font=26, stroke=2)
            b = write(tmp, "b.svg", font=29, stroke=3)
            md = pathlib.Path(tmp) / "article.md"
            md.write_text("# 标题\n\n" + a.read_text() + "\n\n正文\n\n" + b.read_text(), encoding="utf-8")
            result, report = self.run_audit(md)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(report["summary"]["figures"], 2)

    def test_report_only_never_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = write(tmp, "a.svg", bg="#F5F3EE")
            b = write(tmp, "b.svg", bg="#DCE8FD", fills='<rect width="10" height="10" fill="#1655DD"/>')
            c = write(tmp, "c.svg", bg="#FBE9DC", fills='<rect width="10" height="10" fill="#A0471F"/>')
            result, report = self.run_audit(a, b, c, extra=("--report-only",))
            self.assertEqual(result.returncode, 0)
            self.assertFalse(report["ok"])

    def test_light_and_dark_canvas_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = write(tmp, "a.svg", bg="#F5F3EE")
            b = write(tmp, "b.svg", bg="#0B3B2E")
            result, report = self.run_audit(a, b)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("BACKGROUND_LIGHTNESS", {p["code"] for p in report["problems"]})

    def test_sixty_forty_palette_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            green = '<rect width="10" height="10" fill="#1B6249"/><rect width="10" height="10" fill="#1B6249"/>'
            blue = '<rect width="10" height="10" fill="#1655DD"/><rect width="10" height="10" fill="#1655DD"/>'
            files = [write(tmp, f"g{i}.svg", fills=green) for i in range(3)]
            files += [write(tmp, f"b{i}.svg", fills=blue) for i in range(2)]
            result, report = self.run_audit(*files)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("PALETTE_SHARE", {p["code"] for p in report["problems"]})


if __name__ == "__main__":
    unittest.main()
