"""Run only init.sh detect against synthetic files (Python 3.7+)."""
import re
import subprocess
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("init.sh")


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
        result = subprocess.run(
            ["/bin/bash", "--noprofile", "--norc", str(SCRIPT), "detect", tmp, *extensions],
            cwd=tmp, env={"HOME": tmp, "PATH": "/usr/bin:/bin"}, check=True,
            text=True, capture_output=True, timeout=5,
        )
        found = [(ext, int(n)) for ext, n in re.findall(r"(\.\w+)\((\d+)\)", result.stdout) if int(n)]
        assert sorted(found) == sorted(counts.items()), (name, result)
        notebook_lines = [line for line in result.stdout.splitlines() if "*.ipynb" in line]
        assert notebook_lines == ([f"FOUND: *.ipynb ({notebooks} files)"] if notebooks else [])
        print("PASS:", name, "total =", sum(n for _, n in found))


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
