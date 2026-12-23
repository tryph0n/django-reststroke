import threading
from datetime import timedelta
from io import StringIO

import pytest
from audit_purge_rows import (
    MIDNIGHT,
    NOW,
    SECOND,
    plain_row,
    stop_on_second_batch,
)
from django.core.management import CommandError, call_command
from django.db import DatabaseError, IntegrityError, connection
from django.utils import timezone

from reststroke import retention
from reststroke.audit_purge import purge_audit
from reststroke.management.commands import empty_content, expire_calls
from reststroke.models import ScheduledJobRun
from reststroke.scheduled_jobs import SCHEDULED_JOBS
from reststroke.scheduled_runs import (
    MAX_ERROR_LENGTH,
    SettingError,
    error_text,
    recorded_run,
)

Result = ScheduledJobRun.RunResult


def run(command):
    call_command(command, stdout=StringIO())


def only_row():
    return ScheduledJobRun.objects.get()


@pytest.mark.parametrize("job", SCHEDULED_JOBS, ids=lambda job: job.command)
def test_each_job_of_the_list_adds_one_succeeded_row(job, settings, db):
    if job.setting:
        setattr(settings, job.setting, 0)
    before = timezone.now()

    run(job.command)

    row = only_row()
    assert row.job == job.command
    assert before <= row.started_at <= row.ended_at
    assert row.result == Result.SUCCEEDED
    assert row.error == ""
    assert row.count == (None if job.setting is None else 0)


@pytest.mark.django_db(transaction=True)
def test_the_row_is_committed_with_no_end_before_the_work_starts(monkeypatch):
    seen = {}

    def work():
        def read():
            seen["rows"] = list(
                ScheduledJobRun.objects.values_list("ended_at", "result")
            )
            connection.close()

        thread = threading.Thread(target=read)
        thread.start()
        thread.join()
        return 0

    monkeypatch.setattr(expire_calls, "expire_calls", work)

    run("expire_calls")

    assert seen["rows"] == [(None, "")]


@pytest.mark.parametrize(
    "error",
    [RuntimeError("x"), KeyboardInterrupt(), SystemExit(3)],
    ids=["exception", "keyboard-interrupt", "system-exit"],
)
def test_a_run_that_ends_with_an_exception_is_failed_with_an_end_and_raises_it(
    error, monkeypatch, db
):
    def work():
        raise error

    monkeypatch.setattr(expire_calls, "expire_calls", work)

    with pytest.raises(type(error)) as raised:
        run("expire_calls")

    assert raised.value is error
    row = only_row()
    assert (row.result, row.error) == (Result.FAILED, type(error).__name__)
    assert row.ended_at is not None


def test_a_setting_error_keeps_its_text_and_has_no_count(settings, db):
    with pytest.raises(CommandError):
        run("purge_audit")

    row = only_row()
    assert row.error == (
        "RESTSTROKE_AUDIT_RETENTION_DAYS is required: nothing was removed."
    )
    assert row.count is None


def test_a_database_error_that_quotes_a_row_keeps_only_its_class_names(
    settings, monkeypatch, db
):
    settings.RESTSTROKE_AUDIT_RETENTION_DAYS = 0

    def fail(retention_days, counts):
        raise IntegrityError("Failing row contains (secret-value)")

    monkeypatch.setattr("reststroke.management.commands.purge_audit.purge_audit", fail)

    with pytest.raises(IntegrityError):
        run("purge_audit")

    assert only_row().error == "IntegrityError"


def test_a_failed_reminder_pass_keeps_only_the_class_names(monkeypatch, db):
    def fail():
        raise ValueError("secret-value")

    monkeypatch.setattr(expire_calls, "send_reminders", fail)

    with pytest.raises(CommandError):
        run("expire_calls")

    assert only_row().error == "CommandError caused by ValueError"


def test_a_text_past_500_characters_is_cut():
    assert error_text(SettingError("x" * 600)) == "x" * MAX_ERROR_LENGTH


def test_a_run_that_cannot_write_its_row_does_no_work_and_ends_with_an_error(
    monkeypatch, db
):
    worked = []
    monkeypatch.setattr(expire_calls, "expire_calls", lambda: worked.append(1) or 0)
    with connection.schema_editor() as editor:
        editor.delete_model(ScheduledJobRun)

    with pytest.raises(DatabaseError):
        run("expire_calls")

    assert worked == []


def test_a_run_that_cannot_write_its_end_ends_with_an_error_and_its_row_has_no_end(
    monkeypatch, db
):
    save = ScheduledJobRun.save

    def refuse_the_end(self, *args, **kwargs):
        if kwargs.get("update_fields"):
            raise DatabaseError("no end")
        return save(self, *args, **kwargs)

    monkeypatch.setattr(ScheduledJobRun, "save", refuse_the_end)

    with pytest.raises(DatabaseError, match="no end"):
        run("expire_calls")

    row = only_row()
    assert (row.ended_at, row.result) == (None, "")


def test_the_count_of_purge_audit_holds_the_batches_committed_before_a_failure(
    world, settings, monkeypatch
):
    settings.RESTSTROKE_AUDIT_RETENTION_DAYS = 0
    for _ in range(5):
        plain_row("toolmarkentry", MIDNIGHT - timedelta(days=500), world)
    monkeypatch.setattr(retention, "BATCH_SIZE", 2)
    stop_on_second_batch(monkeypatch, after_deletes=True)

    with pytest.raises(RuntimeError):
        run("purge_audit")

    row = ScheduledJobRun.objects.get(job="purge_audit")
    assert (row.result, row.count) == (Result.FAILED, 2)


def test_the_count_of_empty_content_holds_the_calls_not_the_decisions(
    settings, monkeypatch, db
):
    settings.RESTSTROKE_CONTENT_RETENTION_DAYS = 0

    def empty(retention_days, counts):
        counts.update(call=3, decision=7)

    monkeypatch.setattr(empty_content, "empty_content", empty)

    run("empty_content")

    assert only_row().count == 3


def test_two_runs_of_one_job_at_the_same_time_add_two_rows(db):
    command = expire_calls.Command()

    with recorded_run(command), recorded_run(command):
        assert ScheduledJobRun.objects.filter(job="expire_calls").count() == 2


def test_the_purge_removes_the_old_runs_except_the_last_successful_one_of_each_job(
    db,
):
    def make(job, days_ago, result):
        started = MIDNIGHT - timedelta(days=days_ago) - SECOND
        return ScheduledJobRun.objects.create(
            job=job, started_at=started, ended_at=started, result=result
        )

    old_success = make("a", 9, Result.SUCCEEDED)
    last_success = make("a", 5, Result.SUCCEEDED)
    failed_after = make("a", 3, Result.FAILED)
    running_after = make("a", 2, "")
    only_failed = make("b", 4, Result.FAILED)
    today = ScheduledJobRun.objects.create(job="a", started_at=NOW)

    counts = purge_audit(0, now=NOW)

    assert counts["scheduledjobrun"] == 4
    assert set(ScheduledJobRun.objects.values_list("pk", flat=True)) == {
        last_success.pk,
        today.pk,
    }
    assert not {old_success, failed_after, running_after, only_failed} & set(
        ScheduledJobRun.objects.all()
    )
