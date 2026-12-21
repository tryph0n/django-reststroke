"""The new_gate_key command writes a key that makes a gate known (#189)."""

import os
import stat
from io import StringIO

import pytest
from arrival_requests import get_answer
from django.core.management import CommandError, call_command
from django.test import Client

from reststroke.gate.config import read_key

pytestmark = pytest.mark.django_db


def test_the_new_key_command_gives_a_key_that_makes_a_gate_known(settings, tmp_path):
    path = tmp_path / "gate.key"
    printed = StringIO()

    call_command("new_gate_key", str(path), stdout=printed)
    settings.RESTSTROKE_GATE_KEY_HASHES = [printed.getvalue().strip()]
    key = read_key(path)
    party = Client(headers={"Authorization": f"Bearer {key}"})

    assert key not in printed.getvalue()
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert get_answer("0", party).status_code == 404


def test_the_new_key_command_does_not_replace_a_file(tmp_path):
    path = tmp_path / "gate.key"
    path.write_text("kept\n")

    with pytest.raises(CommandError):
        call_command("new_gate_key", str(path), stdout=StringIO())

    assert path.read_text() == "kept\n"
