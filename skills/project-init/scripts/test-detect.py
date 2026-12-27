"""Run only init.sh detect against synthetic files (Python 3.7+)."""
import re
import subprocess
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("init.sh")


def detect(tmp, extensions, lang):
    with tempfile.TemporaryDirectory() as home:
        return subprocess.run(
            ["/bin/bash", "--noprofile", "--norc", str(SCRIPT), "detect", tmp, *extensions],
            cwd=tmp, env={"HOME": home, "PATH": "/usr/bin:/bin", "LANG": lang},
            encoding="utf-8", capture_output=True, timeout=5,
        )


def check_extensions():
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("甲.doc", "乙.docx"):
            (Path(tmp) / name).touch()
        for lang in ("en_US.UTF-8", "C"):
            for extensions, rejected in [
                ([".doc、.doc"], ".doc、.doc"),
                (["doc"], "doc"),
                ([".doc,.doc"], ".doc,.doc"),
                ([".doc", ".DoC，.pdf", "doc"], ".DoC，.pdf"),
            ]:
                result = detect(tmp, extensions, lang)
                assert result.returncode == 1, (lang, result)
                assert "FOUND:" not in result.stdout, (lang, result)
                assert result.stderr == f"无效扩展名: {rejected}（应为 .doc 等字面后缀）\n", (lang, result)
            for extensions, summary in [
                ([], ".docx(1) .pdf(0) .doc(1)"),
                ([".doc", ".doc"], ".doc(1)"),
                ([".DoC", ".DOC", ".doc"], ".doc(1)"),
            ]:
                result = detect(tmp, extensions, lang)
                result.check_returncode()
                assert not result.stderr, (lang, result)
                assert result.stdout.splitlines()[1:] == [f"FOUND: {summary}"], (lang, result)
            print("PASS: extension arguments", lang)


def check(name, files, counts, *, directories=(), links=(), extensions=(), notebooks=0):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for directory in directories:
            (root / directory).mkdir(parents=True)
        for file in files:
            (root / file).parent.mkdir(parents=True, exist_ok=True)
            (root / file).touch()
        for link in links:
            (root / link).symlink_to(root / files[0])
        result = detect(tmp, extensions, "C")
        result.check_returncode()
        found = [(ext, int(n)) for ext, n in re.findall(r"(\.\w+)\((\d+)\)", result.stdout) if int(n)]
        assert sorted(found) == sorted(counts.items()), (name, result)
        notebook_lines = [line for line in result.stdout.splitlines() if "*.ipynb" in line]
        assert notebook_lines == ([f"FOUND: *.ipynb ({notebooks} files)"] if notebooks else [])
        print("PASS:", name, "total =", sum(n for _, n in found))


if __name__ == "__main__":
    check_extensions()
    check("mixed Word", ["a.docx", "b.docx", "c.doc"], {".docx": 2, ".doc": 1})
    check("legacy Word", ["a.doc", "b.doc", "c.doc"], {".doc": 3})
    check("directory only", [], {}, directories=["a.docx"])
    check("two files below threshold", ["a.doc", "b.pdf"], {".doc": 1, ".pdf": 1},
          directories=["c.docx", "d.doc", "e.pdf"], links=["f.docx", "g.pdf", "h.doc"])
    check("case and depth", ["one/A.DOC", "B.DocX", "one/C.PdF", "one/two/d.doc"], {".doc": 1, ".docx": 1, ".pdf": 1})
    check("profile override", ["a.odt", "b.ODT", "c.doc", "d.pdf"], {".odt": 2}, extensions=[".odt", ".ODT"])
    check("notebook file only", ["one/A.IPYNB", "one/two/b.ipynb"], {}, directories=["c.ipynb"],
          links=["d.ipynb"], notebooks=1)
    check("newline in filename", ["a\nb.docx"], {".docx": 1})
