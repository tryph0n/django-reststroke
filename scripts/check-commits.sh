#!/usr/bin/env bash
# Checks each commit of a branch before its merge, because the merge brings
# each one to main as it is. The workflow "PR" runs this script; a person can
# run it too:
#   git fetch origin main
#   scripts/check-commits.sh origin/main
#
# Checks the commits that HEAD has and the base (the argument) does not have:
# each subject follows Conventional Commits, so no "fixup!", "squash!" or
# "amend!" commit stays, and no commit is a merge commit. It fails when it
# cannot read all of them.
set -euo pipefail

if (( $# != 1 )); then
  echo "usage: $0 <base>" >&2
  exit 2
fi
base="$1"
scripts="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

# In GitHub Actions, the page of the pull request shows each "::error::" line.
error="error: "
if [[ ${GITHUB_ACTIONS:-} == true ]]; then
  error="::error::"
fi

# A shallow clone hides the older commits of the branch.
if [[ "$(git rev-parse --is-shallow-repository)" != false ]]; then
  echo "${error}The clone is shallow: fetch the whole history first." >&2
  exit 1
fi
if ! git rev-parse --verify --quiet "${base}^{commit}" > /dev/null; then
  echo "${error}'${base}' not found: fetch it first." >&2
  exit 1
fi
commits="$(git rev-list --reverse "${base}..HEAD")"
if [[ -z $commits ]]; then
  echo "${error}No commit to check between '${base}' and HEAD." >&2
  exit 1
fi

status=0
while IFS= read -r commit; do
  name="$(git rev-parse --short "$commit")"
  # The runner reads a carriage return as a new line, so a subject could hold
  # a workflow command of its own.
  subject="$(git show -s --format=%s "$commit" | tr -d '\r')"
  parents="$(git show -s --format=%P "$commit")"
  if [[ $parents == *" "* ]]; then
    echo "${error}Commit ${name}: '${subject}' is a merge commit. Rebase the branch on '${base}' in place of a merge." >&2
    status=1
  elif ! reason="$(bash "$scripts/check-commit-message.sh" --subject "$subject" 2>&1)"; then
    echo "${error}Commit ${name}: ${reason} Reword it, or join it to the commit that it corrects: git rebase -i --autosquash ${base}" >&2
    status=1
  fi
done <<< "$commits"

if (( status == 0 )); then
  echo "ok: each commit between '${base}' and HEAD can reach main."
fi
exit "$status"
