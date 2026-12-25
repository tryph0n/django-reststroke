import re
from datetime import timedelta
from pathlib import Path

import pytest
from django.core.management import get_commands

from reststroke.scheduled_jobs import SCHEDULED_JOBS, ScheduledJob

PAGE = Path(__file__).parents[1] / "doc" / "how-to" / "scheduled-jobs.md"
ROW = re.compile(
    r"^\| `([a-z_]+)` \| (.+?) \| (\d+) (minute|day)s? \| (\d+) (minute|day)s? \|$"
)
UNIT = {"minute": "minutes", "day": "days"}


def test_the_docs_page_gives_each_job_with_its_frequency_and_margin():
    rows = {}
    for line in PAGE.read_text().splitlines():
        match = ROW.match(line)
        if match:
            command, need, count, unit, margin_count, margin_unit = match.groups()
            rows[command] = (
                need,
                timedelta(**{UNIT[unit]: int(count)}),
                timedelta(**{UNIT[margin_unit]: int(margin_count)}),
            )

    assert {job.command for job in SCHEDULED_JOBS} == set(rows)
    for job in SCHEDULED_JOBS:
        need, frequency, margin = rows[job.command]
        assert (frequency, margin) == (job.frequency, job.margin)
        assert (job.setting in need) if job.setting else (need == "always")


CRON_LINE = re.compile(
    r"^((?:\S+ ){5})cd /path/to/your/project && /path/to/uv run --locked "
    r"--env-file \.env python manage\.py ([a-z_]+) >> /path/to/([a-z_]+)\.log 2>&1$"
)


def cron_fields(frequency):
    if frequency == timedelta(minutes=1):
        return r"\* \* \* \* \* "
    assert frequency == timedelta(days=1)
    return r"\d+ \d+ \* \* \* "


def test_the_cron_block_gives_one_line_for_each_job_at_its_frequency():
    lines = [
        line
        for line in PAGE.read_text().splitlines()
        if re.match(r"^\S+ \S+ \S+ \S+ \S+ cd ", line)
    ]
    matches = [CRON_LINE.match(line) for line in lines]

    assert all(matches), lines
    assert all(m[2] == m[3] for m in matches)
    by_command = {m[2]: m[1] for m in matches}
    assert len(by_command) == len(matches)
    assert set(by_command) == {job.command for job in SCHEDULED_JOBS}
    for job in SCHEDULED_JOBS:
        assert re.fullmatch(cron_fields(job.frequency), by_command[job.command])


def test_each_job_names_a_command_of_reststroke():
    commands = get_commands()

    assert all(commands.get(job.command) == "reststroke" for job in SCHEDULED_JOBS)


@pytest.mark.parametrize(
    ("setting", "present", "value", "needed"),
    [
        pytest.param(None, False, None, True, id="no-setting-always-needed"),
        pytest.param("RESTSTROKE_X_DAYS", False, None, False, id="setting-unset"),
        pytest.param("RESTSTROKE_X_DAYS", True, 30, True, id="setting-set"),
        pytest.param("RESTSTROKE_X_DAYS", True, "wrong", True, id="wrong-value-set"),
    ],
)
def test_a_job_is_needed_when_it_has_no_setting_or_the_settings_have_it(
    settings, setting, present, value, needed
):
    if present:
        settings.RESTSTROKE_X_DAYS = value
    job = ScheduledJob("x", timedelta(days=1), setting, timedelta(days=1))

    assert job.needed is needed
