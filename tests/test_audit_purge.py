from datetime import timedelta
from io import StringIO

import pytest
from audit_purge_rows import MIDNIGHT, NOW, PLAIN, SECOND, pks, plain_row
from django.core.management import CommandError, call_command

from reststroke.audit_purge import InvalidRetention, purge_audit
from reststroke.models import ToolMarkEntry


@pytest.mark.parametrize("days", [0, 1])
@pytest.mark.parametrize("name", PLAIN)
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
    [None, True, "7", -1, 1.5, 10**9],
    ids=["none", "boolean", "text", "negative", "float", "too-large"],
)
def test_a_wrong_retention_removes_nothing_and_raises(retention, world):
    row = plain_row("toolmarkentry", MIDNIGHT - timedelta(days=500), world)
    with pytest.raises(InvalidRetention):
        purge_audit(retention, now=NOW)
    assert pks(ToolMarkEntry) == {row.pk}


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["--retention-days=abc"],
        ["--retention-days=-1"],
        ["--retention-days=1.5"],
        ["--retention-days=99999999999"],
    ],
    ids=["missing", "text", "negative", "decimal", "too-large"],
)
def test_the_command_ends_with_an_error_and_removes_nothing(arguments, world):
    row = plain_row("toolmarkentry", MIDNIGHT - timedelta(days=500), world)
    with pytest.raises(CommandError):
        call_command("purge_audit", *arguments, stdout=StringIO())
    assert pks(ToolMarkEntry) == {row.pk}


def test_the_command_writes_the_count_of_each_model(world):
    plain_row("toolmarkentry", MIDNIGHT - timedelta(days=500), world)
    plain_row("toolmarkentry", MIDNIGHT - timedelta(days=501), world)
    out = StringIO()
    call_command("purge_audit", "--retention-days=0", stdout=out)
    line = out.getvalue().strip()
    assert line.startswith("Removed records: ")
    assert "toolmarkentry: 2" in line
    assert "ruleversion: 0" in line
    assert len(line.split(", ")) == len(PLAIN) + 2
