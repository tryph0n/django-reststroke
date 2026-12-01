#!/usr/bin/env bash
# The checks that a release must pass before its files are built. The build
# job of .github/workflows/release.yml runs this script; a person can run it
# too, from a full clone (the check needs the history of main):
#   git fetch origin main --tags
#   scripts/check-release.sh v0.1.0a1
#
# Checks: the tag is "v" followed by the version of pyproject.toml, and the
# checked-out commit (HEAD) is on main. The tag is the first argument; the
# optional second argument is the ref of main (default: refs/remotes/origin/main, the
# full name, so that a tag named origin/main cannot replace it).
set -euo pipefail

if (( $# < 1 || $# > 2 )); then
  echo "usage: $0 <tag> [main-ref]" >&2
  exit 2
fi
tag="$1"
main_ref="${2:-refs/remotes/origin/main}"

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

version="$(uv version --short)"
if [[ "$tag" != "v${version}" ]]; then
  echo "error: the tag is '${tag}', but pyproject.toml has version '${version}': the tag must be 'v${version}'." >&2
  exit 1
fi

if ! git rev-parse --verify --quiet "${main_ref}^{commit}" > /dev/null; then
  echo "error: '${main_ref}' not found: fetch the history of main first." >&2
  exit 1
fi
if ! git merge-base --is-ancestor HEAD "$main_ref"; then
  echo "error: commit $(git rev-parse --short HEAD) is not on ${main_ref}." >&2
  exit 1
fi

echo "ok: tag ${tag} matches the version, and commit $(git rev-parse --short HEAD) is on ${main_ref}."
