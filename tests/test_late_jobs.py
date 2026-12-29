"""The late warning and the history page of the scheduled jobs."""

from datetime import UTC, datetime, timedelta

import pytest
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import translation
from tools import staff

from reststroke import scheduled_jobs
from reststroke.late_jobs import LateJob, late_jobs
from reststroke.models import ScheduledJobRun
from reststroke.scheduled_jobs import ScheduledJob

pytestmark = pytest.mark.django_db

Result = ScheduledJobRun.RunResult
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
LIMIT = timedelta(minutes=11)
SINCE_TEXT = "la tâche planifiée expire_calls n’a eu aucun passage réussi."
YET_TEXT = "La tâche planifiée expire_calls n’a encore eu aucun passage réussi."
NO_END_TEXT = "en cours, ou arrêté avant sa fin"


def run(job, age, result=Result.SUCCEEDED):
    """Add a run of ``job`` that started ``age`` before ``NOW``."""
    started = NOW - age
    return ScheduledJobRun.objects.create(
        job=job,
        started_at=started,
        ended_at=started if result else None,
        result=result,
    )


@pytest.mark.parametrize(
    ("runs", "late"),
    [
        pytest.param([(LIMIT, Result.SUCCEEDED)], False, id="success at the limit"),
        pytest.param(
            [(LIMIT + timedelta(seconds=1), Result.SUCCEEDED)],
            True,
            id="success past the limit",
        ),
        pytest.param(
            [
                (timedelta(minutes=5), Result.SUCCEEDED),
                (timedelta(minutes=2), Result.FAILED),
                (timedelta(minutes=1), ""),
            ],
            False,
            id="recent success, later runs failed or with no end",
        ),
        pytest.param(
            [
                (timedelta(hours=1), Result.SUCCEEDED),
                (timedelta(minutes=2), Result.FAILED),
                (timedelta(minutes=1), ""),
            ],
            True,
            id="old success, later runs failed or with no end",
        ),
        pytest.param(
            [(timedelta(minutes=1), Result.FAILED), (timedelta(seconds=5), "")],
            True,
            id="no success",
        ),
    ],
)
def test_a_job_is_late_when_its_last_success_started_before_frequency_plus_margin(
    runs, late
):
    for age, result in runs:
        run("expire_calls", age, result)
    successes = [age for age, result in runs if result == Result.SUCCEEDED]
    last_success = NOW - min(successes) if successes else None

    expected = [LateJob("expire_calls", last_success)] if late else []
    assert late_jobs(NOW) == expected


def test_a_job_is_checked_only_when_it_is_needed(settings):
    assert [job.command for job in late_jobs(NOW)] == ["expire_calls"]

    settings.RESTSTROKE_AUDIT_RETENTION_DAYS = 30

    assert [job.command for job in late_jobs(NOW)] == ["expire_calls", "purge_audit"]


def test_an_entry_added_to_the_list_is_checked_with_no_other_change(monkeypatch):
    entry = ScheduledJob("a_new_job", timedelta(hours=1), None, timedelta(hours=1))
    monkeypatch.setattr(
        scheduled_jobs, "SCHEDULED_JOBS", (*scheduled_jobs.SCHEDULED_JOBS, entry)
    )

    assert LateJob("a_new_job", None) in late_jobs(NOW)


def test_a_run_shows_its_start_in_the_time_zone_of_the_project():
    started = datetime(2026, 12, 1, 10, 30, tzinfo=UTC)

    assert str(ScheduledJobRun(job="purge_audit", started_at=started)) == (
        "purge_audit 2026-12-01 11:30:00"
    )


def url(name):
    return reverse(f"admin:reststroke_{name}")


def test_the_history_lists_the_newest_run_first_and_shows_a_run_with_no_end(
    admin_client,
):
    old = run("purge_audit", timedelta(days=2))
    running = run("expire_calls", timedelta(minutes=1), "")
    new = run("expire_calls", timedelta(seconds=30))

    page = admin_client.get(url("scheduledjobrun_changelist"))

    assert list(page.context["cl"].result_list) == [new, running, old]
    assert page.content.decode().count(NO_END_TEXT) == 1
    detail = admin_client.get(
        reverse("admin:reststroke_scheduledjobrun_change", args=[running.pk])
    )
    assert NO_END_TEXT in detail.content.decode()


def test_nobody_adds_changes_or_deletes_a_run_in_the_admin_not_even_a_superuser(
    admin_client,
):
    row = run("expire_calls", timedelta(minutes=1))
    change = reverse("admin:reststroke_scheduledjobrun_change", args=[row.pk])
    delete = reverse("admin:reststroke_scheduledjobrun_delete", args=[row.pk])

    listing = admin_client.get(url("scheduledjobrun_changelist"))

    assert admin_client.get(url("scheduledjobrun_add")).status_code == 403
    assert admin_client.post(change, {"job": "x"}).status_code == 403
    assert admin_client.post(delete, {"post": "yes"}).status_code == 403
    assert "action-select" not in listing.content.decode()
    row.refresh_from_db()
    assert row.job == "expire_calls"


def test_the_warning_names_the_job_and_links_to_the_runs_of_that_job(admin_client):
    run("expire_calls", timedelta(days=9))
    run("purge_audit", timedelta(days=9))
    old = ScheduledJobRun.objects.get(job="expire_calls")

    page = admin_client.get(reverse("admin:app_list", args=["reststroke"]))
    text = page.content.decode()
    link = f"{url('scheduledjobrun_changelist')}?job=expire_calls"

    assert SINCE_TEXT in text
    assert f'href="{link}"' in text
    assert "Voir ses passages" in text
    followed = admin_client.get(link)
    assert list(followed.context["cl"].result_list) == [old]


def test_the_warning_gives_the_start_of_the_last_success_in_the_project_zone(
    admin_client,
):
    ScheduledJobRun.objects.create(
        job="expire_calls",
        started_at=datetime(2026, 12, 1, 10, 30, tzinfo=UTC),
        ended_at=datetime(2026, 12, 1, 10, 30, tzinfo=UTC),
        result=Result.SUCCEEDED,
    )

    page = admin_client.get(reverse("admin:app_list", args=["reststroke"]))

    assert f"Depuis le 1 décembre 2026 11:30, {SINCE_TEXT}" in page.content.decode()


@pytest.mark.parametrize("hour", [15, 12], ids=["p.m.", "noon"])
def test_the_english_notice_of_a_late_job_ends_with_one_period(hour):
    job = LateJob("expire_calls", datetime(2026, 12, 1, hour, 30, tzinfo=UTC))

    with translation.override("en"):
        text = render_to_string(
            "admin/reststroke/late_jobs.html", {"jobs": [job], "history_url": "/runs/"}
        )

    assert "has had no successful run." in text
    assert ".." not in text


def test_a_job_with_no_successful_run_gets_the_text_for_no_run_yet(admin_client):
    run("expire_calls", timedelta(minutes=1), Result.FAILED)

    text = admin_client.get(
        reverse("admin:app_list", args=["reststroke"])
    ).content.decode()

    assert YET_TEXT in text
    assert SINCE_TEXT not in text


@pytest.mark.parametrize(
    "page",
    [
        pytest.param(("admin:app_list", ["reststroke"]), id="app page"),
        pytest.param(("admin:reststroke_call_changelist", []), id="list page"),
    ],
)
def test_the_warning_shows_on_the_app_page_and_the_list_pages(admin_client, page):
    name, args = page

    text = admin_client.get(reverse(name, args=args)).content.decode()

    assert YET_TEXT in text


def test_a_person_without_the_view_permission_of_the_history_sees_nothing(client):
    client.force_login(staff("reader", ("view_call",)))

    app_page = client.get(reverse("admin:app_list", args=["reststroke"]))
    list_page = client.get(reverse("admin:reststroke_call_changelist"))

    for page in (app_page, list_page):
        assert page.status_code == 200
        assert "expire_calls" not in page.content.decode()
    assert client.get(url("scheduledjobrun_changelist")).status_code == 403


def test_a_person_with_the_view_permission_of_the_history_sees_the_warning(client):
    client.force_login(staff("watcher", ("view_call", "view_scheduledjobrun")))

    text = client.get(url("call_changelist")).content.decode()

    assert YET_TEXT in text
