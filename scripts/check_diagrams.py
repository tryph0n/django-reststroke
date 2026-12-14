"""Checks that each diagram PNG of doc/diagrams/ holds the text of its source.

A diagram is a pair: ``<name>.drawio`` (the text source, edited by hand or in
draw.io) and ``<name>.drawio.png`` (exported from it by scripts/diagrams.sh
with the diagram copy, ``-e``). draw.io embeds the source as it is in a zTXt
chunk of the PNG, so the check decodes the chunk and compares it with the
source. It needs no draw.io, and it does not prove that the image was drawn
from the source: only a PNG made by hand to pass gets around it.

Usage: check_diagrams.py [directory]   (default: doc/diagrams)
"""

import struct
import sys
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from urllib.parse import unquote_to_bytes

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
KEYWORD = b"mxGraphModel"
EXPORT = "scripts/diagrams.sh"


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
    return messages


def main(argv: list[str]) -> int:
    """Prints each problem on stderr; returns 1 when there is one, else 0."""
    directory = (
        Path(argv[1])
        if len(argv) > 1
        else Path(__file__).resolve().parent.parent / "doc" / "diagrams"
    )
    messages = problems(directory)
    for message in messages:
        print(message, file=sys.stderr)
    return 1 if messages else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
