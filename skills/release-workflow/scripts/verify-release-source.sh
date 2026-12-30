#!/usr/bin/env bash
# Verify the existing release tag, exact checked-out source, and clean tracked inputs.
set -euo pipefail
die() { printf 'Release source verification failed: %s\n' "$1" >&2; exit 1; }
tag="${1:-}"
[ -n "$tag" ] || die "missing tag"
git check-ref-format "refs/tags/$tag" || die "invalid tag name"
target=$(git rev-parse --verify "refs/tags/$tag^{commit}") || die "tag not found or not a commit"
head=$(git rev-parse --verify 'HEAD^{commit}') || die "HEAD is not a commit"
[ "$target" = "$head" ] || die "tag does not match HEAD"
if [ -n "${SOURCE_REF:-}" ]; then
    [ "$SOURCE_REF" = "$target" ] || die "source changed since earlier verification"
fi
changes=$(git status --porcelain=v1 --untracked-files=all -- .gitattributes skills expert-suites README.md .github/workflows/release.yml) || die "git status failed"
[ -z "$changes" ] || die "release inputs differ from the selected commit"
printf 'SOURCE_REF=%s\n' "$target"
