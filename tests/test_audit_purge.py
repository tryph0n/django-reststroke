from datetime import timedelta
from io import StringIO

import pytest
from audit_purge_rows import (
    MIDNIGHT,
    NOW,
    PLAIN,
    SECOND,
    pks,
    plain_row,
    stop_on_second_batch,
)
from django.apps import apps
from django.core.management import CommandError, call_command

from reststroke import retention
from reststroke.audit_purge import _CITING, _PLAIN_MODELS, purge_audit
from reststroke.models import AuditEntry, RuleVersion, ToolMarkEntry, ToolReview
from reststroke.models.base import _AppendOnlyModel
from reststroke.retention import InvalidRetention


@pytest.mark.parametrize(
    ("name", "days"),
    [(name, 0) for name in PLAIN] + [("toolmarkentry", 1)],
)
def test_a_record_at_the_cut_stays_and_one_second_earlier_goes(name, days, world):
    cut = MIDNIGHT - timedelta(days=days)
    early = plain_row(name, cut - SECOND, world)
    at_cut = plain_row(name, cut, world)
    late = plain_row(name, cut + SECOND, world)
    counts = purge_audit(days, now=NOW)
    assert counts[name] == 1
    assert pks(type(early)) == {at_cut.pk, late.pk}


@pytest.mark.parametrize(
    "retention",
    ["7", -1, 10**9],
    ids=["not-a-number", "negative", "too-large"],
)
def test_a_wrong_retention_removes_nothing_and_raises(retention, world):
    row = plain_row("toolmarkentry", MIDNIGHT - timedelta(days=500), world)
    with pytest.raises(InvalidRetention):
        purge_audit(retention, now=NOW)
    assert pks(ToolMarkEntry) == {row.pk}


@pytest.mark.parametrize(
    "value",
    [None, True, "7", -1, 99999999999],
    ids=["none", "boolean", "text", "negative", "too-large"],
)
def test_the_command_ends_with_an_error_naming_the_setting_and_removes_nothing(
    value, world, settings
):
    settings.RESTSTROKE_AUDIT_RETENTION_DAYS = value
    row = plain_row("toolmarkentry", MIDNIGHT - timedelta(days=500), world)
    with pytest.raises(CommandError, match="RESTSTROKE_AUDIT_RETENTION_DAYS"):
        call_command("purge_audit", stdout=StringIO())
    assert pks(ToolMarkEntry) == {row.pk}


def test_the_command_with_the_setting_unset_ends_with_an_error_and_removes_nothing(
    world, settings
):
    row = plain_row("toolmarkentry", MIDNIGHT - timedelta(days=500), world)
    with pytest.raises(
        CommandError, match="RESTSTROKE_AUDIT_RETENTION_DAYS is required"
    ):
        call_command("purge_audit", stdout=StringIO())
    assert pks(ToolMarkEntry) == {row.pk}


def test_the_command_writes_the_count_of_each_model(world, settings):
    settings.RESTSTROKE_AUDIT_RETENTION_DAYS = 0
    plain_row("toolmarkentry", MIDNIGHT - timedelta(days=500), world)
    plain_row("toolmarkentry", MIDNIGHT - timedelta(days=501), world)
    out = StringIO()
    call_command("purge_audit", stdout=out)
    line = out.getvalue().strip()
    assert line.startswith("Removed records: ")
    assert "toolmarkentry: 2" in line
    assert "ruleversion: 0" in line
    assert "scheduledjobrun: 0" in line
    assert len(line.split(", ")) == len(PLAIN) + 6


def test_a_run_that_fails_after_a_batch_writes_the_count_so_far(
    world, monkeypatch, settings
):
    settings.RESTSTROKE_AUDIT_RETENTION_DAYS = 0
    for _ in range(5):
        plain_row("toolmarkentry", MIDNIGHT - timedelta(days=500), world)
    monkeypatch.setattr(retention, "BATCH_SIZE", 2)
    stop_on_second_batch(monkeypatch, after_deletes=True)
    out = StringIO()
    with pytest.raises(RuntimeError):
        call_command("purge_audit", stdout=out)
    assert out.getvalue().strip() == (
        "Removed records: auditentry: 0, decision: 0, call: 0, toolmarkentry: 2"
    )


def test_the_purge_handles_each_append_only_model_and_each_cited_version():
    models = apps.get_app_config("reststroke").get_models()
    handled = {*_PLAIN_MODELS, ToolReview, RuleVersion, AuditEntry}
    assert {m for m in models if issubclass(m, _AppendOnlyModel)} == handled
    cited = {(model, version) for model, _rule, version in _CITING}
    version_fields = {
        (model, field.name)
        for model in apps.get_app_config("reststroke").get_models()
        for field in model._meta.get_fields()
        if field.name.endswith("rule_version")
    }
    assert version_fields == cited
