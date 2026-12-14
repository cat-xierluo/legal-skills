"""Locate equal line blocks in two selected local UTF-8 files. No excerpts."""
import argparse
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path
import sys


def read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2**20:
        raise ValueError("expected regular file up to 1 MiB")
    raw = path.read_bytes()
    if b"\x00" in raw:
        raise ValueError("binary file")
    lines = raw.decode("utf-8-sig").splitlines()
    if not lines or len(lines) > 6000:
        raise ValueError("expected 1–6000 lines")
    return {"sha256": hashlib.sha256(raw).hexdigest(), "lines": len(lines)}, lines


def compare(upstream, target, minimum):
    first, a = read(upstream)
    second, b = read(target)
    blocks = []
    for i, j, length in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        if length >= minimum and any(line.strip() for line in a[i:i+length]):
            blocks.append({"upstream": [i+1, i+length], "target": [j+1, j+length]})
    return dict(schema=1, upstream=first, target=second, minimum=minimum, blocks=blocks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("upstream", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--minimum", default=3, type=int)
    args = parser.parse_args()
    if args.minimum < 1:
        parser.error("minimum must be positive")
    try:
        print(json.dumps(compare(args.upstream, args.target, args.minimum), indent=2))
    except (OSError, ValueError) as err:
        print("Comparison unavailable:", type(err).__name__, file=sys.stderr)
        sys.exit(2)
