"""What ``seed_demo`` writes in an English demo."""

import pytest
from billing.models import Customer, Invoice
from demo_catalog import french_texts_of_the_data, texts_of_the_data
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import transaction

from reststroke.models import Call, KindOfWork, Rule

pytestmark = pytest.mark.django_db


def counts():
    return {
        "users": get_user_model().objects.count(),
        "customers": Customer.objects.count(),
        "invoices": Invoice.objects.count(),
        "calls": Call.objects.count(),
        "rules": Rule.objects.count(),
    }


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

    assert french_texts_of_the_data() == []


def test_a_second_english_seed_adds_nothing(english_demo):
    call_command("seed_demo", verbosity=0)
    first = (counts(), sorted(texts_of_the_data()), KindOfWork.objects.count())

    call_command("seed_demo", verbosity=0)

    assert (counts(), sorted(texts_of_the_data()), KindOfWork.objects.count()) == first
