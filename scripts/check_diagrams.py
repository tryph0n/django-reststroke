"""Checks the diagrams of doc/diagrams/: each PNG against its source, and their list.

A diagram is a pair: ``<name>.drawio`` (the text source, edited by hand or in
draw.io) and ``<name>.drawio.png`` (exported from it by scripts/diagrams.sh
with the diagram copy, ``-e``). draw.io embeds the source as it is in a zTXt
chunk of the PNG, so the check decodes the chunk and compares it with the
source. It needs no draw.io, and it does not prove that the image was drawn
from the source: only a PNG made by hand to pass gets around it.

The list is README.md in the same folder, with one section for each diagram:
its title is the name of the diagram, the line "False when" says what makes the
diagram false, and the last list gives the files to watch, from the root of the
repository. Nothing follows this list in a section. The check calls no git: a
listed path must be a file on the disk.

With ``--since``, it also names each diagram whose watched files changed in the
commits of the branch, for a person to read. That alone is no failure, because
the list knows files, not facts. Changes that it cannot read are a failure.

Usage: check_diagrams.py [directory] [--since BASE]   (default: doc/diagrams)
"""

import argparse
import os
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote_to_bytes

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
KEYWORD = b"mxGraphModel"
EXPORT = "scripts/diagrams.sh"
ROOT = Path(__file__).resolve().parent.parent
LIST = "README.md"
FALSE_WHEN = "- **False when:**"
WATCHED = "- **Look at it when these change:**"


class Section(NamedTuple):
    """What the list says of one diagram.

    Attributes:
        name: The title of the section, which is the name of the diagram.
        false_when: What makes the diagram false, or an empty text.
        files: The files to watch, as paths from the root of the repository.
    """

    name: str
    false_when: str
    files: list[str]


def embedded_text(png: bytes) -> bytes | None:
    """Returns the diagram text that a PNG holds, or None if it holds none.

    It reads the zTXt chunk with the keyword ``mxGraphModel`` (compression
    method 0, zlib), and decodes its percent-encoded text.
    """
    if not png.startswith(PNG_SIGNATURE):
        return None
    position = len(PNG_SIGNATURE)
    while position + 8 <= len(png):
        length, kind = struct.unpack(">I4s", png[position : position + 8])
        body = png[position + 8 : position + 8 + length]
        position += 12 + length
        if kind != b"zTXt":
            continue
        keyword, _, rest = body.partition(b"\0")
        if keyword != KEYWORD or rest[:1] != b"\0":
            continue
        try:
            return unquote_to_bytes(zlib.decompress(rest[1:]))
        except zlib.error:
            return None
    return None


def sections(directory: Path) -> list[Section]:
    """Reads the sections of the list of a folder of diagrams.

    A folder with no list gives no section, so each of its diagrams lacks one.
    Each line after the title of the last list counts as a file to watch, so a
    line in another form fails the check of the paths and is never skipped.
    """
    page = directory / LIST
    if not page.is_file():
        return []
    found = []
    for block in re.split(r"^## ", page.read_text("utf-8"), flags=re.MULTILINE)[1:]:
        title, _, body = block.partition("\n")
        reason = re.search(rf"^{re.escape(FALSE_WHEN)} (.+)$", body, re.MULTILINE)
        lines = body.partition(WATCHED)[2].splitlines()
        found.append(
            Section(
                name=title.strip(),
                false_when=reason[1] if reason else "",
                files=[
                    re.sub(r"^\s*[-*+]\s", "", line).strip(" `")
                    for line in lines
                    if line.strip()
                ],
            )
        )
    return found


def list_problems(directory: Path, names: set[str]) -> list[str]:
    """Lists what is wrong between the diagrams of a folder and their list."""
    page = directory / LIST
    listed = sections(directory)
    titles = [section.name for section in listed]
    messages = [
        f"{directory / (name + '.drawio')} has no section in {page}: add one with the title "
        f"{name}, what makes it false and the files to watch."
        for name in sorted(names - set(titles))
    ]
    messages.extend(
        f"{page}: the diagram {name} has {titles.count(name)} sections: keep one."
        for name in sorted(set(titles))
        if titles.count(name) > 1
    )
    for name, false_when, files in listed:
        if name not in names:
            messages.append(
                f"{page}: the section {name} has no diagram {name}.drawio: remove the section, "
                "or give it the name of its diagram."
            )
        if not false_when:
            messages.append(
                f'{page}: the section {name} has no line "{FALSE_WHEN}": say what makes the '
                "diagram false."
            )
        if not files:
            messages.append(
                f'{page}: the section {name} has no file to watch: list at least one under "{WATCHED}".'
            )
        messages.extend(
            f"{page}: the section {name} lists {file}, which is not the path of a file as git "
            "writes it, from the root of the repository: correct it, or remove it."
            for file in files
            if not (ROOT / file).is_file() or os.path.relpath(ROOT / file, ROOT) != file
        )
    return messages


def problems(directory: Path) -> list[str]:
    """Lists what is wrong in a folder of diagrams, one message with its fix each."""
    messages = []
    sources = {path.name.removesuffix(".drawio") for path in directory.glob("*.drawio")}
    images = {
        path.name.removesuffix(".drawio.png") for path in directory.glob("*.drawio.png")
    }
    for name in sorted(sources - images):
        messages.append(
            f"{directory / (name + '.drawio')} has no PNG: run {EXPORT} {name}, then commit both."
        )
    for name in sorted(images - sources):
        messages.append(
            f"{directory / (name + '.drawio.png')} has no source: save its diagram as "
            f"{name}.drawio (draw.io, File > Export as > XML, uncompressed), or remove the PNG."
        )
    for name in sorted(sources & images):
        source_path = directory / f"{name}.drawio"
        png_path = directory / f"{name}.drawio.png"
        source = source_path.read_bytes()
        try:
            ET.fromstring(source)
        except ET.ParseError as error:
            messages.append(
                f"{source_path} is not well-formed XML ({error}): fix it, then run {EXPORT} {name}."
            )
            continue
        text = embedded_text(png_path.read_bytes())
        if text is None:
            messages.append(
                f"{png_path} holds no diagram text that inflates as zlib (an export without -e, "
                f"or by draw.io 29.6.6): run {EXPORT} {name}."
            )
        elif text != source:
            messages.append(
                f"{png_path} differs from {source_path} (the source changed and was not "
                f"exported): run {EXPORT} {name}, then commit both."
            )
    messages.extend(list_problems(directory, sources | images))
    return messages


def git(*args: str) -> str:
    """Runs git at the root of the repository and returns its output."""
    done = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return done.stdout


def changed_since(base: str) -> set[str]:
    """Returns the files that the commits of the branch changed since it left ``base``.

    A renamed file counts under its two names, because the list can still hold
    the old one.

    Raises:
        subprocess.CalledProcessError: git does not know ``base``, or the branch
            has no commit in common with it.
    """
    start = git("merge-base", base, "HEAD").strip()
    names = git("diff", "--name-only", "--no-renames", "-z", start, "HEAD")
    return set(names.split("\0")) - {""}


def to_read(directory: Path, base: str, changed: set[str]) -> str:
    """Says which diagrams a person must read again, or that there is none."""
    entries = []
    for name, false_when, watched in sections(directory):
        files = [file for file in watched if file in changed]
        if files:
            entries.append(
                f"{directory / (name + '.drawio.png')}\n"
                f"  changed: {', '.join(files)}\n"
                f"  false when: {false_when}\n"
            )
    if not entries:
        return f"No watched file of a diagram changed since '{base}'."
    return (
        "\n".join(entries)
        + "\nRead each diagram above. If one is false, correct it in the same pull request."
    )


def main(argv: list[str]) -> int:
    """Prints each problem on stderr; returns 1 when there is one, else 0."""
    parser = argparse.ArgumentParser(description="Checks the diagrams and their list.")
    parser.add_argument(
        "directory", nargs="?", type=Path, default=ROOT / "doc" / "diagrams"
    )
    parser.add_argument(
        "--since",
        metavar="BASE",
        help="also name each diagram whose watched files changed since the branch left BASE",
    )
    options = parser.parse_args(argv[1:])
    messages = problems(options.directory)
    if options.since is not None:
        try:
            changed = changed_since(options.since)
        except subprocess.CalledProcessError as error:
            reason = error.stderr.strip() or "no commit in common with HEAD"
            messages.append(
                f"Cannot read the changes since '{options.since}' ({reason}): fetch it, "
                "or give another base."
            )
        else:
            print(to_read(options.directory, options.since, changed))
    for message in messages:
        print(message, file=sys.stderr)
    return 1 if messages else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
