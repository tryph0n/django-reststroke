#!/usr/bin/env bash
# The rule for a subject, in one place: Conventional Commits 1.0.0, with the
# types below.
# Usage: check-commit-message.sh <file that holds the commit message>
#          commit-msg hook. It also accepts the messages that git writes, because
#          a person makes a "fixup!" commit before the rebase.
#        check-commit-message.sh --subject <text>
#          a subject as it reaches main: the workflow "PR" checks the title of
#          the pull request, and check-commits.sh each commit.
set -euo pipefail

title_re='^(build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test)(\([a-z0-9_./-]+\))?!?: [^[:space:]]'
# commitlint also skips these messages by default.
git_re='^(Merge |Revert "|Reapply "|(fixup|squash|amend)! )'

if [[ $1 == --subject ]]; then
  subject="$2"
else
  # git removes the comment lines and the leading blank lines after this hook.
  subject="$(grep -v -m 1 -E '^(#|[[:space:]]*$)' "$1" || true)"
  if [[ $subject =~ $git_re ]]; then
    exit 0
  fi
fi

if [[ $subject =~ $title_re ]]; then
  exit 0
fi

echo "'$subject' must follow Conventional Commits 1.0.0 with one of the types build, chore, ci, docs, feat, fix, perf, refactor, revert, style, test. Example: 'feat(admin): add the approve button'." >&2
exit 1
