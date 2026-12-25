from io import StringIO

import pytest
from django.core.management import call_command
from django.db import connections

from reststroke.checks import check_installation


@pytest.fixture
def vendor(monkeypatch):
    def set_vendor(name):
        monkeypatch.setattr(connections["default"], "vendor", name)

    return set_vendor


def ids(messages):
    return [message.id for message in messages]


def test_supported_installation_has_no_message():
    assert check_installation() == []


def test_other_database_is_an_error_with_what_to_do(vendor):
    vendor("sqlite")
    (message,) = check_installation()
    assert message.id == "reststroke.E001"
    assert message.is_serious()
    assert "sqlite" in message.msg
    assert "PostgreSQL" in message.hint


def test_use_tz_false_warns_with_what_to_do(settings):
    settings.USE_TZ = False
    (message,) = check_installation()
    assert message.id == "reststroke.W002"
    assert not message.is_serious()
    assert "USE_TZ = True" in message.hint


def test_both_problems_give_both_messages(vendor, settings):
    vendor("sqlite")
    settings.USE_TZ = False
    assert ids(check_installation()) == ["reststroke.E001", "reststroke.W002"]


def test_manage_check_runs_the_check(settings):
    settings.USE_TZ = False
    err = StringIO()
    call_command("check", stdout=StringIO(), stderr=err)
    assert "reststroke.W002" in err.getvalue()
