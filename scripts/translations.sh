#!/usr/bin/env bash
# The French catalogs of reststroke, in src/reststroke/locale/fr/LC_MESSAGES/,
# and of the demo, in demo/locale/fr/LC_MESSAGES/ (it ships its own django.mo).
# It needs GNU gettext, so it runs in the toolchain image, which pins it:
#   scripts/toolchain.sh scripts/translations.sh update
#   scripts/toolchain.sh scripts/translations.sh check
#
# update: writes the marked texts of src/reststroke/ and of demo/, each into
# its django.po, then compiles django.mo from it. Then give each new or changed
# text its French text (msgstr) in django.po, remove its "fuzzy" flag, and run
# update again. django.mo is in git, so that each build ships it with no compile
# step.
#
# check, before the commit and in the CI: each django.po follows the marked
# texts, each text has a French text, and the django.mo of the wheel and the
# one of the demo are compiled from their django.po. It compares the texts and
# their translations, not the file layout, so that most differences between
# gettext versions do not change its result.
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
catalog=src/reststroke/locale/fr/LC_MESSAGES
demo_catalog=demo/locale/fr/LC_MESSAGES

# Scans the current directory and updates its locale/. Django comes from
# uv.lock. --no-location: moving a text changes nothing; --no-obsolete: a text
# removed from the code leaves the catalog. The default verbosity shows the
# xgettext warnings, for example on a format string with unnamed arguments.
makemessages() {
  uv run --quiet --locked --no-dev --project "$root" django-admin makemessages \
    --locale fr --no-location --no-obsolete "$@"
}

# The entries of a catalog, in one layout, without POT-Creation-Date, which
# gives the time of the makemessages run.
entries() {
  msgcat --sort-output --no-wrap "$1" | grep -v '^"POT-Creation-Date: '
}

# The entries of a msgattrib output, without the header entry.
without_header() {
  awk -v RS= -v ORS="\n\n" "NR > 1"
}

# The entries of a catalog with an empty French text, in msgstr or in one
# msgstr[N] of a plural text, without the header entry (msgattrib --untranslated
# sees only msgstr[0]). An empty text has no "..." line after its msgstr line.
untranslated() {
  msgcat --no-wrap "$1" |
    awk -v RS= -v ORS="\n\n" 'NR > 1 && /(^|\n)msgstr(\[[0-9]+\])? ""(\n[^"]|$)/'
}

# Checks one catalog against the texts that its code marks, on a copy, so that
# the check changes no file. $1: the folder of the code, $2: its catalog folder,
# the other arguments go to makemessages. With no marked text, makemessages
# writes no django.pot and leaves django.po as it is. Sets status=1 on a failure.
check_po() {
  local dir="$1" catalog="$2"
  shift 2
  local name
  name="$(basename "$dir")"
  cp -R "$dir" "$work/$name"
  (cd "$work/$name" && makemessages --keep-pot "$@")
  new_po="$work/$name/locale/fr/LC_MESSAGES/django.po"
  if [ ! -f "$work/$name/locale/django.pot" ] &&
    [ -n "$(entries "$catalog/django.po" | without_header)" ]; then
    echo "The code has no marked text, but $catalog/django.po has texts: remove them from it by hand (update does not), then run update." >&2
    status=1
  fi
  if ! diff -u --label "$catalog/django.po" --label "from the marked texts" \
    <(entries "$catalog/django.po") <(entries "$new_po") >&2; then
    echo "$catalog/django.po does not follow the marked texts of the code." >&2
    status=1
  fi
  missing="$(untranslated "$new_po")"
  if [ -n "$missing" ]; then
    printf '%s\n\n' "$missing" >&2
    echo "These texts of $catalog/django.po have no French text." >&2
    status=1
  fi
  fuzzy="$(msgattrib --only-fuzzy "$new_po")"
  if [ -n "$fuzzy" ]; then
    without_header <<<"$fuzzy" >&2
    echo "These French texts of $catalog/django.po are fuzzy: check each one, then remove its fuzzy flag." >&2
    status=1
  fi
}

case "${1:-}" in
  update)
    (cd src/reststroke && makemessages)
    msgfmt --check-format --output-file "$catalog/django.mo" "$catalog/django.po"
    # The demo, to remove with demo/ when it leaves the repository.
    (cd demo && makemessages --extension py)
    msgfmt --check-format --output-file "$demo_catalog/django.mo" "$demo_catalog/django.po"
    ;;
  check)
    # Each run starts in a new container, so uv downloads Django again.
    if ! uv sync --quiet --locked --no-dev --inexact; then
      echo "If there is no network: the check downloads the Django of uv.lock from PyPI in each run, so skip it on purpose with SKIP=translations git commit. The CI runs it in any case." >&2
      exit 1
    fi
    work="$(mktemp -d)"
    status=0
    # Each failure, an unexpected one (set -e) too, ends with the hint.
    trap 'if [ "$?" -ne 0 ]; then
        echo "To update the catalog: scripts/toolchain.sh scripts/translations.sh update" >&2
        echo "Then give each new text its French text in the django.po named above, and run update again." >&2
      fi
      rm -rf -- "$work"' EXIT
    check_po src/reststroke "$catalog"

    uv build --quiet --wheel --out-dir "$work/dist"
    uv run --quiet --locked --no-dev python -m zipfile \
      --extract "$work"/dist/*.whl "$work/wheel"
    msgfmt --check-format --output-file "$work/django.mo" "$catalog/django.po"
    mo="$work/wheel/reststroke/locale/fr/LC_MESSAGES/django.mo"
    if [ ! -f "$mo" ]; then
      echo "The wheel has no reststroke/locale/fr/LC_MESSAGES/django.mo." >&2
      status=1
    elif ! diff -u --label "compiled from django.po" --label "django.mo of the wheel" \
      <(msgunfmt "$work/django.mo") <(msgunfmt "$mo") >&2; then
      echo "The django.mo of the wheel is not compiled from django.po." >&2
      status=1
    fi

    # The demo, to remove with demo/ when it leaves the repository. Its
    # templates mark no text of their own (Django and django-allauth translate
    # theirs), so only the .py files are scanned. The README of the demo says
    # that it ships django.mo too, so the compiled file must follow django.po.
    check_po demo "$demo_catalog" --extension py
    msgfmt --check-format --output-file "$work/demo.mo" "$demo_catalog/django.po"
    if ! diff -u --label "compiled from the demo django.po" --label "the demo django.mo" \
      <(msgunfmt "$work/demo.mo") <(msgunfmt "$demo_catalog/django.mo") >&2; then
      echo "$demo_catalog/django.mo is not compiled from its django.po." >&2
      status=1
    fi
    exit "$status"
    ;;
  *)
    echo "Usage: scripts/toolchain.sh scripts/translations.sh update|check" >&2
    exit 2
    ;;
esac
