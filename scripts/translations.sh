#!/usr/bin/env bash
# The French catalog of reststroke, in src/reststroke/locale/fr/LC_MESSAGES/.
# It needs GNU gettext, so it runs in the toolchain image, which pins it:
#   scripts/toolchain.sh scripts/translations.sh update
#   scripts/toolchain.sh scripts/translations.sh check
#
# update: writes the marked texts of src/reststroke/ into django.po, then
# compiles django.mo from it. Then give each new or changed text its French
# text (msgstr) in django.po, remove its "fuzzy" flag, and run update again.
# django.mo is in git, so that each build ships it with no compile step.
#
# check, before the commit and in the CI: django.po follows the marked texts,
# each text has a French text, and the wheel contains the django.mo compiled
# from django.po. It compares the texts and their translations, not the file
# layout, so that most differences between gettext versions do not change its
# result.
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
catalog=src/reststroke/locale/fr/LC_MESSAGES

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

case "${1:-}" in
  update)
    (cd src/reststroke && makemessages)
    msgfmt --check-format --output-file "$catalog/django.mo" "$catalog/django.po"
    ;;
  check)
    # Each run starts in a new container, so uv downloads Django again.
    if ! uv sync --quiet --locked --no-dev --inexact; then
      echo "If there is no network: the check downloads the Django of uv.lock from PyPI in each run, so skip it on purpose with SKIP=translations git commit. The CI runs it in any case." >&2
      exit 1
    fi
    work="$(mktemp -d)"
    # Each failure, an unexpected one (set -e) too, ends with the hint.
    trap 'if [ "$?" -ne 0 ]; then
        echo "To update the catalog: scripts/toolchain.sh scripts/translations.sh update" >&2
        echo "Then give each new text its French text in $catalog/django.po, and run update again." >&2
      fi
      rm -rf -- "$work"' EXIT
    status=0

    # makemessages runs on a copy, so that the check changes no file. With no
    # marked text, it writes no django.pot and leaves django.po as it is.
    cp -R src/reststroke "$work/reststroke"
    (cd "$work/reststroke" && makemessages --keep-pot)
    new_po="$work/reststroke/locale/fr/LC_MESSAGES/django.po"
    if [ ! -f "$work/reststroke/locale/django.pot" ] &&
      [ -n "$(entries "$catalog/django.po" | without_header)" ]; then
      echo "The code has no marked text, but django.po has texts: remove them from django.po by hand (update does not), then run update." >&2
      status=1
    fi
    if ! diff -u --label "$catalog/django.po" --label "from the marked texts" \
      <(entries "$catalog/django.po") <(entries "$new_po") >&2; then
      echo "django.po does not follow the marked texts of the code." >&2
      status=1
    fi
    missing="$(untranslated "$new_po")"
    if [ -n "$missing" ]; then
      printf '%s\n\n' "$missing" >&2
      echo "These texts have no French text." >&2
      status=1
    fi
    fuzzy="$(msgattrib --only-fuzzy "$new_po")"
    if [ -n "$fuzzy" ]; then
      without_header <<<"$fuzzy" >&2
      echo "These French texts are fuzzy: check each one, then remove its fuzzy flag." >&2
      status=1
    fi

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
    exit "$status"
    ;;
  *)
    echo "Usage: scripts/toolchain.sh scripts/translations.sh update|check" >&2
    exit 2
    ;;
esac
