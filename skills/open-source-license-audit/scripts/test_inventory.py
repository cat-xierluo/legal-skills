"""Offline CLI regressions. Only temporary synthetic text and ZIP inputs are scanned."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

SCRIPT = Path(__file__).with_name("inventory.py").resolve()
SOURCE = "source first\nsource second\n"
DELIVERY = "delivery first\ndelivery second\n"


class InventoryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name, text in (("src", SOURCE), ("pkg", DELIVERY)):
            folder = self.root / name
            folder.mkdir()
            (folder / "LICENSE").write_text(text, encoding="utf-8")
        (self.root / "src/NOTICE").write_text("source only", encoding="utf-8")

    def cli(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-IBS", SCRIPT, "src", *args], cwd=self.root,
            env={"HOME": str(self.root)}, capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        if code:
            self.assertEqual(result.stdout, "")
            return result.stderr
        return result.stdout

    def test_same_name_and_line_numbers(self):
        args = ("--delivery", "pkg")
        self.cli(*args, "--save", "both.json")
        view = (*args, "--verify", "both.json", "--show", "LICENSE", "--start", "2")
        for side, text, extra in (("delivery", DELIVERY, ()),
                                  ("delivery", DELIVERY, ("--show-side", "delivery")),
                                  ("source", SOURCE, ("--show-side", "source"))):
            with self.subTest(side=side, extra=extra):
                output = self.cli(*view, *extra)
                self.assertIn(f'{side} "LICENSE" {hashlib.sha256(text.encode()).hexdigest()}', output)
                self.assertIn(f'2 "{side} second"', output)
                self.assertNotIn("first", output)
                self.assertNotIn("source" if side == "delivery" else "delivery", output)

    def test_no_fallback_when_delivery_lacks_target(self):
        self.cli("--delivery", "pkg", "--save", "both.json")
        view = ("--delivery", "pkg", "--verify", "both.json", "--show", "NOTICE")
        for extra in ((), ("--show-side", "delivery")):
            self.assertIn("NOT_VERIFIED", self.cli(*view, *extra, code=2))
        self.assertIn('1 "source only"', self.cli(*view, "--show-side", "source"))

    def test_source_view_still_verifies_delivery_zip(self):
        archive = self.root / "pkg.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("LICENSE", DELIVERY)
        self.cli("--delivery", archive, "--save", "both.json")
        view = ("--verify", "both.json", "--show-side", "source", "--show", "LICENSE")
        self.assertIn('1 "source first"', self.cli("--delivery", archive, *view))
        self.assertIn("NOT_VERIFIED", self.cli(*view, code=1))
        with zipfile.ZipFile(archive, "a") as z:
            z.comment = b"changed container"
        self.assertIn("NOT_VERIFIED", self.cli("--delivery", archive, *view, code=1))

    def test_delivery_view_still_verifies_source(self):
        self.cli("--delivery", "pkg", "--save", "both.json")
        (self.root / "src/NOTICE").write_text("changed", encoding="utf-8")
        error = self.cli("--delivery", "pkg", "--verify", "both.json",
                         "--show", "LICENSE", "--show-side", "delivery", code=1)
        self.assertIn("NOT_VERIFIED", error)

    def test_source_only_and_invalid_options(self):
        self.cli("--save", "source.json")
        view = ("--verify", "source.json", "--show", "LICENSE")
        self.assertIn('1 "source first"', self.cli(*view))
        self.cli(*view, "--show-side", "delivery", code=2)
        self.cli(*view, "--show-side", "unknown", code=2)
        self.cli("--verify", "source.json", "--show-side", "source", code=2)
        self.cli("--show", "LICENSE", "--show-side", "source", code=2)


if __name__ == "__main__":
    unittest.main()
