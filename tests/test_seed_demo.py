import pytest
from billing.models import Customer, Invoice
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command


def demo_rows() -> dict[str, int]:
    models = (get_user_model(), Group, Customer, Invoice)
    return {model.__name__: model.objects.count() for model in models}


@pytest.mark.django_db
def test_seed_demo_runs_again_without_duplicates():
    call_command("seed_demo", verbosity=0)
    first = demo_rows()
    # A demo session changes the data, and a new run puts it back.
    Invoice.objects.filter(number="F-2026-001").update(status=Invoice.Status.PAID)
    get_user_model().objects.filter(username="alice").update(is_superuser=True)
    call_command("seed_demo", verbosity=0)
    assert demo_rows() == first == {"User": 4, "Group": 2, "Customer": 4, "Invoice": 6}
    assert Invoice.objects.get(number="F-2026-001").status == Invoice.Status.OPEN
    assert not get_user_model().objects.get(username="alice").is_superuser
