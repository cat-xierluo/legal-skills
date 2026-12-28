#!/bin/sh
# Install both templates under scripts/ in the target repository, never globally.
set -eu

fail() { printf '%s\n' "$1" >&2; exit 2; }
[ "$#" -gt 0 ] || fail "Usage: $0 COMMAND [ARG ...]"
scripts=$(CDPATH='' cd -P "$(dirname "$0")" && pwd -P)
root=$(git rev-parse --show-toplevel)
[ "$scripts" = "$root/scripts" ] || fail 'Use the scripts/ entry in the current worktree.'

[ "${1##*/} ${2:-}" != "cargo clean" ] || fail 'Do not clean the shared target.'
[ -z "${CARGO_BUILD_BUILD_DIR:-}" ] || fail 'Check the configured build directory before using this template.'
common=$(git rev-parse --path-format=absolute --git-common-dir)

# A deliberate override belongs to the caller (e.g. parallel verification).
if [ -n "${CARGO_TARGET_DIR:-}" ]; then
    case "$CARGO_TARGET_DIR" in
        /*) ;;
        *) CARGO_TARGET_DIR="$PWD/$CARGO_TARGET_DIR" ;;
    esac
    # Compare actual directories, including paths whose final components do not exist yet.
    python3 -I -B - "$CARGO_TARGET_DIR" "${common%/.git}/.local/cargo-target" <<'PY' ||
import sys
from pathlib import Path
from unicodedata import normalize


def physical(path):
    missing = []
    while True:
        try:
            path.lstat()
            break
        except FileNotFoundError:
            if path.name == ".." or path == path.parent:
                raise
            missing.append(path.name)
            path = path.parent
    return path.resolve(strict=True).joinpath(*reversed(missing))


try:
    custom, shared = (physical(Path(arg)) for arg in sys.argv[1:])
    # Compare conservatively on case-insensitive and Unicode-normalizing volumes.
    if normalize("NFD", str(custom)).casefold() == normalize("NFD", str(shared)).casefold():
        sys.exit(1)
    if custom.exists() and shared.exists() and custom.samefile(shared):
        sys.exit(1)
except (OSError, RuntimeError, ValueError):
    sys.exit(1)
PY
        fail 'Cannot verify an isolated target. Choose another directory or unset CARGO_TARGET_DIR.'
    export CARGO_TARGET_DIR
    exec "$@"
fi

case "$common" in
    */.git) main=${common%/.git} ;;
    *) fail 'Nonstandard Git layout: use an isolated CARGO_TARGET_DIR.' ;;
esac
[ -d "$main/.git" ] && [ ! -L "$main/.git" ] || fail 'Cannot identify the primary checkout.'
[ ! -L "$main/.local" ] && [ ! -L "$main/.local/cargo-target" ] || fail 'Refusing a symlinked cache.'
[ -z "${RUSTC_WORKSPACE_WRAPPER:-}${CARGO_BUILD_RUSTC_WORKSPACE_WRAPPER:-}" ] ||
    fail 'Existing workspace wrapper: use an isolated CARGO_TARGET_DIR.'
[ -x "$scripts/rustc-worktree.sh" ] || fail 'Missing executable scripts/rustc-worktree.sh.'

# The absolute workspace wrapper path separates local crates, not registry dependencies.
export CARGO_TARGET_DIR="$main/.local/cargo-target"
export RUSTC_WORKSPACE_WRAPPER="$scripts/rustc-worktree.sh"
exec "$@"
