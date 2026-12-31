#!/usr/bin/env bash
# Exports each diagram source of doc/diagrams/ to its PNG with draw.io desktop
# (30.2.4 or later), then checks each PNG against its source, and the list of the
# diagrams (README.md of the same folder):
#   scripts/diagrams.sh              every source
#   scripts/diagrams.sh workflow     the sources that are named (no extension)
# The export keeps a copy of the diagram in the PNG (-e), with a border of 10,
# so that an export of an unchanged source gives the same bytes. The check
# (scripts/check_diagrams.py) is also a hook of prek and a step of the CI.
#
# On a WSL2 machine the export hangs while DBUS_SESSION_BUS_ADDRESS is set, so
# the script unsets it. With no display (DISPLAY unset), it runs draw.io under
# xvfb-run. DIAGRAMS_DIR gives another folder (the tests of the script).
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
dir="${DIAGRAMS_DIR:-$root/doc/diagrams}"

if ! command -v drawio >/dev/null; then
  echo "draw.io desktop 30.2.4 or later is not installed: install it (https://github.com/jgraph/drawio-desktop/releases) so that the command drawio runs." >&2
  exit 1
fi

runner=()
if [ -z "${DISPLAY:-}" ]; then
  if ! command -v xvfb-run >/dev/null; then
    echo "No display (DISPLAY is unset) and no xvfb-run: set DISPLAY or install xvfb." >&2
    exit 1
  fi
  runner=(xvfb-run -a)
fi

if [ "$#" -gt 0 ]; then
  names=("$@")
else
  names=()
  for source in "$dir"/*.drawio; do
    [ -e "$source" ] || continue
    names+=("$(basename "$source" .drawio)")
  done
fi

for name in "${names[@]}"; do
  source="$dir/$name.drawio"
  if [ ! -f "$source" ]; then
    echo "No source $source." >&2
    exit 1
  fi
  if ! "${runner[@]}" env -u DBUS_SESSION_BUS_ADDRESS drawio --no-sandbox -x -f png -e -b 10 \
    -o "$dir/$name.drawio.png" "$source" >/dev/null 2>&1; then
    echo "The export of $source failed." >&2
    exit 1
  fi
done

# A truncated source exports with exit 0, so the check also reads each source.
exec uv run --no-project python -I "$root/scripts/check_diagrams.py" "$dir"
