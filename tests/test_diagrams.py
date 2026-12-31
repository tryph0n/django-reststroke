import shutil
import struct
import subprocess
import sys
import zlib
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from urllib.parse import quote

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
DIAGRAMS = SCRIPTS.parent / "doc" / "diagrams"

spec = spec_from_file_location("check_diagrams", SCRIPTS / "check_diagrams.py")
check_diagrams = module_from_spec(spec)
sys.modules["check_diagrams"] = check_diagrams
spec.loader.exec_module(check_diagrams)

SOURCE = '<mxGraphModel>\r\n  <root><mxCell id="0" value="café" /></root>\r\n</mxGraphModel>\r\n'
SECTION = """- **False when:** a step comes or goes.
- **Look at it when these change:**
  - `scripts/diagrams.sh`
"""


def chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + b"\0\0\0\0"


def png_with(text: bytes | None, raw_deflate: bool = False) -> bytes:
    """A PNG shell with the text chunk that draw.io writes with -e (None: no chunk)."""
    chunks = chunk(b"IHDR", b"\0" * 13)
    if text is not None:
        compressed = zlib.compress(quote(text, safe="").encode("ascii"))
        if raw_deflate:
            compressed = compressed[2:-4]
        chunks += chunk(b"zTXt", b"mxGraphModel\0\0" + compressed)
    return check_diagrams.PNG_SIGNATURE + chunks + chunk(b"IEND", b"")


def list_of(directory: Path, *names: str, section: str = SECTION) -> None:
    text = "".join(f"## {name}\n\n{section}\n" for name in names)
    (directory / "README.md").write_text(f"# The diagrams\n\n{text}")


def pair(directory: Path, name: str, source: str, png: bytes) -> None:
    (directory / f"{name}.drawio").write_bytes(source.encode())
    (directory / f"{name}.drawio.png").write_bytes(png)


def test_each_diagram_of_the_repository_matches_its_source_and_the_list():
    assert check_diagrams.problems(DIAGRAMS) == []


def test_a_png_that_holds_its_source_passes_with_crlf_and_non_ascii_text(tmp_path):
    pair(tmp_path, "a", SOURCE, png_with(SOURCE.encode()))
    list_of(tmp_path, "a")

    assert check_diagrams.problems(tmp_path) == []


@pytest.mark.parametrize(
    ("case", "file_named"),
    [
        ("source_changed_and_not_exported", "a.drawio.png"),
        ("source_with_no_png", "a.drawio"),
        ("png_with_no_source", "a.drawio.png"),
        ("png_exported_without_the_copy", "a.drawio.png"),
        ("png_whose_text_is_raw_deflate_data", "a.drawio.png"),
        ("truncated_source_exported_again", "a.drawio"),
    ],
)
def test_a_diagram_that_does_not_match_fails_with_the_file_and_the_fix(
    tmp_path, capsys, case, file_named
):
    source = SOURCE.encode()
    list_of(tmp_path, "a")
    if case == "source_changed_and_not_exported":
        pair(tmp_path, "a", SOURCE.replace("0", "1"), png_with(source))
    elif case == "source_with_no_png":
        (tmp_path / "a.drawio").write_bytes(source)
    elif case == "png_with_no_source":
        (tmp_path / "a.drawio.png").write_bytes(png_with(source))
    elif case == "png_exported_without_the_copy":
        pair(tmp_path, "a", SOURCE, png_with(None))
    elif case == "png_whose_text_is_raw_deflate_data":
        pair(tmp_path, "a", SOURCE, png_with(source, raw_deflate=True))
    else:
        truncated = SOURCE[:30]
        pair(tmp_path, "a", truncated, png_with(truncated.encode()))

    status = check_diagrams.main(["check_diagrams.py", str(tmp_path)])

    message = capsys.readouterr().err
    assert status == 1
    assert str(tmp_path / file_named) in message
    assert "a.drawio" in message
    if case == "png_with_no_source":
        assert "save its diagram as a.drawio" in message
    else:
        assert "scripts/diagrams.sh a" in message


@pytest.mark.parametrize(
    ("names", "section", "named"),
    [
        pytest.param([], SECTION, "a.drawio has no section", id="diagram_not_listed"),
        pytest.param(
            ["a", "gone"], SECTION, "gone has no diagram", id="section_with_no_diagram"
        ),
        pytest.param(["a", "a"], SECTION, "a has 2 sections", id="two_sections"),
        pytest.param(
            ["a"],
            "- **False when:** a step comes or goes.\n",
            "a has no file to watch",
            id="no_file_to_watch",
        ),
        pytest.param(
            ["a"],
            SECTION + "  - `scripts/moved.sh`\n",
            "a lists scripts/moved.sh",
            id="path_that_does_not_exist",
        ),
        pytest.param(
            ["a"],
            SECTION + "  - `scripts`\n",
            "a lists scripts,",
            id="folder_in_place_of_a_file",
        ),
        pytest.param(
            ["a"],
            SECTION + "  - `./scripts/diagrams.sh`\n",
            "a lists ./scripts/diagrams.sh",
            id="path_that_git_writes_in_another_form",
        ),
        pytest.param(
            ["a"],
            SECTION + "* `scripts/moved.sh`\n",
            "a lists scripts/moved.sh",
            id="item_with_another_mark_and_no_indent",
        ),
        pytest.param(
            ["a"],
            "- **Look at it when these change:**\n  - `scripts/diagrams.sh`\n",
            "a has no line",
            id="nothing_that_makes_it_false",
        ),
    ],
)
def test_a_list_that_is_not_complete_fails_with_the_diagram_or_the_path(
    tmp_path, capsys, names, section, named
):
    pair(tmp_path, "a", SOURCE, png_with(SOURCE.encode()))
    list_of(tmp_path, *names, section=section)

    status = check_diagrams.main(["check_diagrams.py", str(tmp_path)])

    lines = capsys.readouterr().err.splitlines()
    assert status == 1
    assert len(lines) == 1
    assert named in lines[0]


@pytest.fixture
def branch(git, tmp_path, monkeypatch):
    """The branch "work", on a main with two diagrams that watch one file each."""
    monkeypatch.setattr(check_diagrams, "ROOT", tmp_path)
    diagrams = tmp_path / "doc" / "diagrams"
    diagrams.mkdir(parents=True)
    text = ""
    for name, file, reason in (
        ("path", "gate.py", "a route comes or goes."),
        ("checks", "rules.py", "a check comes or goes."),
    ):
        pair(diagrams, name, SOURCE, png_with(SOURCE.encode()))
        (tmp_path / file).write_text("start = 1\n")
        text += (
            f"## {name}\n\n- **False when:** {reason}\n"
            f"- **Look at it when these change:**\n  - `{file}`\n\n"
        )
    (diagrams / "README.md").write_text(text)
    git("add", ".")
    git("commit", "-m", "docs: add the diagrams")
    git("branch", "--force", "main")
    return git


def change(git, path: Path) -> None:
    path.write_text("changed = 1\n")
    git("add", ".")
    git("commit", "-m", f"fix: change {path.name}")


def test_since_names_the_diagram_the_file_and_the_reason_of_a_change_of_the_branch(
    branch, tmp_path, capsys
):
    change(branch, tmp_path / "gate.py")
    branch("switch", "main")
    change(branch, tmp_path / "rules.py")
    branch("switch", "work")

    status = check_diagrams.main(["check_diagrams.py", "--since", "main"])

    shown = capsys.readouterr().out
    assert status == 0
    assert "path.drawio.png" in shown
    assert "changed: gate.py" in shown
    assert "false when: a route comes or goes." in shown
    assert "checks.drawio.png" not in shown


def test_since_says_that_no_watched_file_changed(branch, tmp_path, capsys):
    change(branch, tmp_path / "other.py")

    status = check_diagrams.main(["check_diagrams.py", "--since", "main"])

    assert status == 0
    assert "No watched file of a diagram changed" in capsys.readouterr().out


def test_since_names_the_diagram_of_a_file_that_moved_under_its_old_name(
    branch, capsys
):
    branch("mv", "gate.py", "door.py")
    branch("commit", "-m", "refactor: rename the gate")

    status = check_diagrams.main(["check_diagrams.py", "--since", "main"])

    shown = capsys.readouterr()
    assert status == 1
    assert "changed: gate.py" in shown.out
    assert "path lists gate.py" in shown.err


def test_since_fails_when_the_base_is_unknown(branch, capsys):
    status = check_diagrams.main(["check_diagrams.py", "--since", "nowhere"])

    shown = capsys.readouterr()
    assert status == 1
    assert "Cannot read the changes since 'nowhere'" in shown.err
    assert shown.out == ""


@pytest.fixture
def fake_tools(tmp_path):
    """A folder that is the whole PATH: the tools of scripts/diagrams.sh, no drawio yet."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("bash", "env", "dirname", "basename", "cp", "uv"):
        (bin_dir / tool).symlink_to(shutil.which(tool))
    diagrams = tmp_path / "diagrams"
    diagrams.mkdir()
    pair(diagrams, "a", SOURCE, png_with(SOURCE.encode()))
    list_of(diagrams, "a")
    (tmp_path / "ready.png").write_bytes(png_with(SOURCE.encode()))
    return bin_dir


FAKE_DRAWIO = """#!/usr/bin/env bash
echo "dbus=${DBUS_SESSION_BUS_ADDRESS-unset} $*" >> "$LOG"
[ -z "${FAKE_FAIL:-}" ] || exit 1
cp "$READY" "${@: -2:1}"
"""

FAKE_XVFB = """#!/usr/bin/env bash
echo "xvfb $*" >> "$LOG"
shift
exec "$@"
"""


def run_export(tmp_path, fake_tools, drawio=True, xvfb=True, extra=None):
    for name, body, wanted in (
        ("drawio", FAKE_DRAWIO, drawio),
        ("xvfb-run", FAKE_XVFB, xvfb),
    ):
        if wanted:
            (fake_tools / name).write_text(body)
            (fake_tools / name).chmod(0o755)
    variables = {
        "PATH": str(fake_tools),
        "HOME": str(tmp_path),
        "DIAGRAMS_DIR": str(tmp_path / "diagrams"),
        "LOG": str(tmp_path / "log"),
        "READY": str(tmp_path / "ready.png"),
        "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/bus",
        **(extra or {}),
    }
    return subprocess.run(
        [str(SCRIPTS / "diagrams.sh")],
        env=variables,
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_export_runs_drawio_with_the_copy_flag_and_no_dbus_address(
    tmp_path, fake_tools
):
    result = run_export(tmp_path, fake_tools, extra={"DISPLAY": ":0"})

    target = tmp_path / "diagrams" / "a.drawio"
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "log").read_text() == (
        f"dbus=unset --no-sandbox -x -f png -e -b 10 -o {target}.png {target}\n"
    )


def test_the_export_runs_through_xvfb_run_when_no_display_is_set(tmp_path, fake_tools):
    result = run_export(tmp_path, fake_tools)

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "log").read_text().startswith("xvfb -a env ")


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (
            {"drawio": False, "extra": {"DISPLAY": ":0"}},
            "draw.io desktop 30.2.4 or later",
        ),
        ({"xvfb": False}, "no xvfb-run"),
        ({"extra": {"DISPLAY": ":0", "FAKE_FAIL": "1"}}, "The export of "),
    ],
    ids=["no_drawio", "no_display_and_no_xvfb_run", "failed_export"],
)
def test_the_export_stops_with_a_message_and_a_non_zero_status(
    tmp_path, fake_tools, options, message
):
    result = run_export(tmp_path, fake_tools, **options)

    assert result.returncode != 0
    assert message in result.stderr
    if "FAKE_FAIL" in options.get("extra", {}):
        assert str(tmp_path / "diagrams" / "a.drawio") in result.stderr
