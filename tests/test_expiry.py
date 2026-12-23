import os
import shlex
import subprocess
from io import StringIO
from pathlib import Path

import pytest
from arrival_requests import arrival_answer, get_answer
from django.core.management import call_command
from django.db import connection
from django.utils import timezone
from requesters import make_known
from tools import person, search_tool

from reststroke.calls.decisions import decide
from reststroke.models import Call, Decision
from reststroke.statuses import CallStatus
from reststroke.utils.codes import DEADLINE_PASSED

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    make_known(tool)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def arrive():
    body = arrival_answer()
    assert body["answer"] == "pending"
    return Call.objects.get(pk=body["call"])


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

    assert expire() == "Expired calls: 1, unknown outcomes: 0, reminders: 0\n"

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
    answer = get_answer(late.pk)
    assert answer.json() == {
        "call": str(late.pk),
        "answer": "no",
        "reason": DEADLINE_PASSED,
    }


def cron_line():
    page = ROOT / "doc" / "how-to" / "scheduled-jobs.md"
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
        f"POSTGRES_HOST={database['HOST']}\n"
        f"POSTGRES_DB={database['NAME']}\n"
        f"POSTGRES_USER={database['USER']}\n"
        f"POSTGRES_PASSWORD={database['PASSWORD']}\n"
    )
    log = tmp_path / "expire_calls.log"
    project = tmp_path / "project"
    project.mkdir()
    (project / "manage.py").write_text(
        "import os\n"
        "import sys\n"
        "from django.core.management import execute_from_command_line\n"
        f"sys.path.insert(0, {str(ROOT / 'tests')!r})\n"
        "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'testproject.settings')\n"
        "execute_from_command_line(sys.argv)\n"
    )
    command = cron_line()
    for placeholder, value in (
        ("/path/to/your/project", shlex.quote(str(project))),
        ("/path/to/uv", shlex.quote(os.environ["UV"])),
        ("--env-file .env", f"--env-file {shlex.quote(str(env_file))}"),
        ("/path/to/expire_calls.log", shlex.quote(str(log))),
    ):
        assert placeholder in command
        command = command.replace(placeholder, value)
    # The environment that cron gives (crontab(5)): no variable of the app.
    # The folder "project" stands for the project of a host, whose own
    # manage.py sets the settings module; UV_PROJECT gives uv the environment of
    # the tests, and UV_NO_SYNC and the uv variables of this run leave its
    # packages as they are.
    environment = {
        "HOME": os.environ["HOME"],
        "LOGNAME": os.environ.get("LOGNAME", ""),
        "PATH": "/usr/bin:/bin",
        "SHELL": "/bin/sh",
        "UV_PROJECT": str(ROOT),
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
    assert output.endswith("Expired calls: 1, unknown outcomes: 0, reminders: 0\n")
    assert Call.objects.get(pk=late.pk).status == CallStatus.EXPIRED
