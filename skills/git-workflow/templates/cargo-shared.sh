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
    [ "${CARGO_TARGET_DIR%/}" != "${common%/.git}/.local/cargo-target" ] ||
        fail 'Unset CARGO_TARGET_DIR to use the shared cache with worktree separation.'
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
