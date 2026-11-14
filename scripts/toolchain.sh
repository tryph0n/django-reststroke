#!/usr/bin/env bash
# Builds the toolchain image (docker/toolchain/Dockerfile), then runs a command
# in it as the current user, with the repository mounted at /src. A check that
# needs a system tool runs through it, before the commit and in the CI, so that
# both use the same tools.
# Usage: scripts/toolchain.sh [<command> [<argument>...]]
# With no command, it only builds the image, and shows the build log.
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"

if ! error="$(docker info 2>&1 >/dev/null)"; then
  printf '%s\n' "$error" >&2
  echo "This check runs in the toolchain image, and Docker does not answer. Start Docker, or skip the check on purpose: SKIP=<hook id> git commit. The CI runs it in any case." >&2
  exit 1
fi

# The exact uv version of the CI, written once in ci.yml.
uv_version="$(sed -n 's/^  UV_VERSION: "\([0-9][0-9.]*\)"$/\1/p' "$root/.github/workflows/ci.yml")"
if [ -z "$uv_version" ]; then
  echo "No 'UV_VERSION: \"X.Y.Z\"' line in the env of .github/workflows/ci.yml." >&2
  exit 1
fi
python_version="$(<"$root/.python-version")"

build=(docker build --tag django-reststroke-toolchain
  --build-arg "UV_VERSION=$uv_version" --build-arg "PYTHON_VERSION=$python_version")
if [ "$#" -eq 0 ]; then
  exec "${build[@]}" "$root/docker/toolchain"
fi
# --quiet hides the cause of a failed build, so point to the full build log.
if ! image="$("${build[@]}" --quiet "$root/docker/toolchain")"; then
  echo "The toolchain image does not build. To see the build log: scripts/toolchain.sh" >&2
  exit 1
fi

# --pull never: the command runs in the image built above, never in an image
# from a registry.
exec docker run --rm --pull never --user "$(id -u):$(id -g)" \
  --volume "$root:/src" "$image" "$@"
