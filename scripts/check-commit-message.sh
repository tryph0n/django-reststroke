#!/usr/bin/env bash
# commit-msg hook: the subject follows Conventional Commits 1.0.0, with the
# types and the pattern of the PR title check (.github/workflows/pr.yml), so
# that a commit and a PR title follow one rule. Change both together.
# Usage: check-commit-message.sh <file that holds the commit message>
set -euo pipefail

# git removes the comment lines and the leading blank lines after this hook.
subject="$(grep -v -m 1 -E '^(#|[[:space:]]*$)' "$1" || true)"

title_re='^(build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test)(\([a-z0-9_./-]+\))?!?: [^[:space:]]'
# Messages that git writes itself; commitlint also skips them by default.
git_re='^(Merge |Revert "|Reapply "|(fixup|squash|amend)! )'

if [[ $subject =~ $title_re || $subject =~ $git_re ]]; then
  exit 0
fi

echo "The commit message must follow Conventional Commits 1.0.0 with one of the types build, chore, ci, docs, feat, fix, perf, refactor, revert, style, test. Example: 'feat(admin): add the approve button'." >&2
echo "Subject: '$subject'" >&2
exit 1
