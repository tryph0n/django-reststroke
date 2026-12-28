"""What ``seed_demo`` writes in an English demo."""

import re

import pytest
from billing.models import Customer, Invoice
from demo_catalog import compiled_catalog
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import transaction

from reststroke.models import Agent, Call, Decision, KindOfWork, Rule, Tool

STORED_TEXT = "stored text\x04"
ACCENT = re.compile(r"[à-öø-ÿœ’]", re.IGNORECASE)

pytestmark = pytest.mark.django_db


def counts():
    return {
        "users": get_user_model().objects.count(),
        "customers": Customer.objects.count(),
        "invoices": Invoice.objects.count(),
        "calls": Call.objects.count(),
        "rules": Rule.objects.count(),
    }


def texts_of_the_data():
    """Give each text that a person reads in the rows of the seed."""
    users = get_user_model().objects.all()
    arguments = [
        value
        for call in Call.objects.all()
        for value in (call.arguments or {}).values()
        if isinstance(value, str)
    ]
    return [
        *(text for user in users for text in (user.first_name, user.last_name)),
        *Customer.objects.values_list("name", flat=True),
        *Invoice.objects.values_list("notes", flat=True),
        *Agent.objects.values_list("purpose", flat=True),
        *(
            text
            for kind in KindOfWork.objects.all()
            for text in (kind.name, kind.what_to_check)
        ),
        *Tool.objects.values_list("what_to_check", flat=True),
        *(
            text
            for call in Call.objects.all()
            for text in (call.requester_message, call.justification)
        ),
        *Decision.objects.values_list("reason", flat=True),
        *arguments,
    ]


def test_the_english_demo_has_the_counts_of_the_french_demo(english_demo, monkeypatch):
    with transaction.atomic():
        monkeypatch.setenv("DEMO_LANGUAGE", "fr")
        call_command("seed_demo", verbosity=0)
        french = counts()
        transaction.set_rollback(True)
    monkeypatch.setenv("DEMO_LANGUAGE", "en")

    call_command("seed_demo", verbosity=0)

    assert counts() == french


def test_the_english_demo_holds_no_french_text(english_demo):
    call_command("seed_demo", verbosity=0)

    stored = [
        french
        for key, french in compiled_catalog().items()
        if key.startswith(STORED_TEXT)
    ]
    texts = [text for text in texts_of_the_data() if text]

    assert texts
    assert [t for t in texts if ACCENT.search(t) or any(f in t for f in stored)] == []


def test_a_second_english_seed_adds_nothing(english_demo):
    call_command("seed_demo", verbosity=0)
    first = (counts(), sorted(texts_of_the_data()), KindOfWork.objects.count())

    call_command("seed_demo", verbosity=0)

    assert (counts(), sorted(texts_of_the_data()), KindOfWork.objects.count()) == first
