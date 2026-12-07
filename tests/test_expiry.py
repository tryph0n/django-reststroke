import os
import shlex
import subprocess
from io import StringIO
from pathlib import Path

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.db import connection
from django.urls import reverse
from django.utils import timezone
from gate_keys import gate_client
from requesters import make_requester
from tools import reviewed_tool

from reststroke.calls.decisions import DEADLINE_PASSED, decide
from reststroke.models import Call, Decision, DecisionRight
from reststroke.statuses import CallStatus

ROOT = Path(__file__).resolve().parent.parent
BODY = {
    "agent_key": agent_key("assistant"),
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {"query": "arguments-7f3a"},
    "session_reference": "session-1",
    "origin_reference": "origin-1",
}


@pytest.fixture
def tool():
    return reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )


@pytest.fixture
def known(tool):
    make_agent()
    make_requester(tool)


@pytest.fixture
def decider(tool):
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    user = get_user_model().objects.create_user("decider")
    user.groups.add(group)
    return user


def arrive():
    response = gate_client().post(
        reverse("reststroke:arrival"), BODY, content_type="application/json"
    )
    assert response.json()["answer"] == "pending"
    return Call.objects.get(pk=response.json()["call"])


def expire():
    out = StringIO()
    call_command("expire_calls", stdout=out)
    return out.getvalue()


@pytest.mark.django_db
def test_a_pass_expires_only_the_waiting_calls_past_their_deadline(
    known, decider, settings
):
    waiting = arrive()
    accepted = arrive()
    decide(
        accepted, decider, Decision.Outcome.ACCEPTED, fingerprint=accepted.fingerprint
    )
    Call.objects.filter(pk=accepted.pk).update(deadline=timezone.now())
    settings.RESTSTROKE_DEADLINE_SECONDS = 0
    late = arrive()

    assert expire() == "Expired calls: 1, unknown outcomes: 0\n"

    assert Call.objects.get(pk=waiting.pk).status == CallStatus.PENDING
    assert Call.objects.get(pk=accepted.pk).status == CallStatus.ACCEPTED
    assert Call.objects.get(pk=late.pk).status == CallStatus.EXPIRED
    assert not late.decisions.exists()
    entry = late.audit_entries.order_by("pk").last()
    assert (entry.old_status, entry.new_status, entry.actor, entry.reason_code) == (
        CallStatus.PENDING,
        CallStatus.EXPIRED,
        None,
        DEADLINE_PASSED,
    )
    assert entry.fingerprint == late.fingerprint
    answer = gate_client().get(reverse("reststroke:answer", args=[late.pk]))
    assert answer.json() == {
        "call": str(late.pk),
        "answer": "no",
        "reason": DEADLINE_PASSED,
    }


def cron_line():
    page = ROOT / "doc" / "getting-started" / "install.md"
    lines = [
        line for line in page.read_text().splitlines() if line.startswith("* * * * * ")
    ]
    assert len(lines) == 1
    return lines[0].removeprefix("* * * * * ")


@pytest.mark.django_db(transaction=True)
def test_the_cron_line_loads_the_app_and_keeps_the_output(known, settings, tmp_path):
    settings.RESTSTROKE_DEADLINE_SECONDS = 0
    late = arrive()
    database = connection.settings_dict
    env_file = tmp_path / "app.env"
    env_file.write_text(
        "DJANGO_DEBUG=true\n"
        f"POSTGRES_HOST={database['HOST']}\n"
        f"POSTGRES_DB={database['NAME']}\n"
        f"POSTGRES_USER={database['USER']}\n"
        f"POSTGRES_PASSWORD={database['PASSWORD']}\n"
    )
    log = tmp_path / "expire_calls.log"
    command = cron_line()
    for placeholder, value in (
        ("/path/to/django-reststroke", shlex.quote(str(ROOT))),
        ("/path/to/uv", shlex.quote(os.environ["UV"])),
        ("--env-file .env", f"--env-file {shlex.quote(str(env_file))}"),
        ("/path/to/expire_calls.log", shlex.quote(str(log))),
    ):
        assert placeholder in command
        command = command.replace(placeholder, value)
    # The environment that cron gives (crontab(5)): no variable of the app.
    # UV_NO_SYNC and the uv variables of this run leave the installed packages
    # of the tests as they are.
    environment = {
        "HOME": os.environ["HOME"],
        "LOGNAME": os.environ.get("LOGNAME", ""),
        "PATH": "/usr/bin:/bin",
        "SHELL": "/bin/sh",
        **{name: value for name, value in os.environ.items() if name.startswith("UV")},
        "UV_NO_SYNC": "1",
    }

    result = subprocess.run(
        ["/bin/sh", "-c", command],
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    output = log.read_text()
    assert (result.returncode, result.stdout, result.stderr) == (0, "", ""), output
    assert output.endswith("Expired calls: 1, unknown outcomes: 0\n")
    assert Call.objects.get(pk=late.pk).status == CallStatus.EXPIRED
