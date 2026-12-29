#!/usr/bin/env python3
"""Build a portable, deterministic ZIP from a staged directory."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import stat
import tempfile
import zipfile


FIXED_TIME = (1980, 1, 1, 0, 0, 0)


def entries(root: Path):
    """Follow in-tree links as zip -r does; refuse escapes, cycles and missing targets."""
    boundary = root.resolve(strict=True)

    def walk(path: Path, name: str, parents: frozenset[tuple[int, int]]):
        resolved = path.resolve(strict=True)
        try:
            resolved.relative_to(boundary)
        except ValueError as exc:
            raise ValueError(f"链接越出待打包目录: {name}") from exc
        metadata = resolved.stat()
        if stat.S_ISDIR(metadata.st_mode):
            identity = (metadata.st_dev, metadata.st_ino)
            if identity in parents:
                raise ValueError(f"目录链接形成循环: {name}")
            yield resolved, name + "/", True
            next_parents = parents | {identity}
            for child in sorted(resolved.iterdir(), key=lambda item: item.name.encode("utf-8")):
                yield from walk(child, f"{name}/{child.name}", next_parents)
        elif stat.S_ISREG(metadata.st_mode):
            yield resolved, name, False
        else:
            raise ValueError(f"不支持的打包文件类型: {name}")

    yield from walk(root, root.name, frozenset())


def build(root: Path, output: Path) -> None:
    if root.is_symlink() or not root.is_dir():
        raise ValueError("待打包根必须是实体目录")
    try:
        output.resolve().relative_to(root.resolve())
    except ValueError:
        pass
    else:
        raise ValueError("输出 ZIP 不得位于待打包目录内")
    # No DEFLATE: identical bytes do not depend on the host zlib version.
    # POSIX modes and DOS timestamps are normalized; Git's executable bit survives.
    fd, temp_name = tempfile.mkstemp(prefix=".reproducible-zip-", dir=output.parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(temp_name, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
            for path, name, is_directory in entries(root):
                info = zipfile.ZipInfo(name, date_time=FIXED_TIME)
                info.create_system = 3
                info.create_version = 20
                info.extract_version = 20
                info.compress_type = zipfile.ZIP_STORED
                permissions = 0o755 if is_directory or path.stat().st_mode & 0o111 else 0o644
                info.external_attr = ((stat.S_IFDIR if is_directory else stat.S_IFREG) | permissions) << 16
                if is_directory:
                    info.external_attr |= 0x10
                    archive.writestr(info, b"")
                else:
                    info.file_size = path.stat().st_size
                    with path.open("rb") as source, archive.open(info, "w") as destination:
                        shutil.copyfileobj(source, destination, length=1024 * 1024)
        os.replace(temp_name, output)
    finally:
        if os.path.lexists(temp_name):
            os.unlink(temp_name)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        build(args.source, args.output)
    except (OSError, ValueError, UnicodeError, RuntimeError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"ERROR: ZIP 构建失败: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
