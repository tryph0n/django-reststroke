"""The rule of the sign-in ways that decide, with DEMO_ALLAUTH_SIGN_IN on.

The tests turn the rule on with ``override_settings``, so they run with the
setting off too; the CI runs this file a second time with the variable on,
where ``test_the_setting_names_the_function_only_when_the_sign_in_is_on``
proves the real settings.
"""

from io import StringIO

import pytest
from accounts.sign_in import may_decide
from billing.demo_data import BILLING_MANAGERS, PASSWORD
from config.utils.env import env_bool
from demo_arrivals import arrival_answer, arrival_body
from demo_gate_keys import gate_client
from demo_totp import code_of, code_step, password_step, secret_in, seed, sign_in_on  # noqa: F401
from demo_users import make_known, person, search_tool, superuser
from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.db import transaction
from django.test import Client, RequestFactory, override_settings
from django.urls import reverse

from reststroke.models import AuditEntry, Call, Decision, Rule
from reststroke.sign_in_ways import SIGN_IN_WAY_NOT_ALLOWED
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

CHECK = "accounts.sign_in.may_decide"
EMAIL = "decider@entreprise.example"


@pytest.fixture
def rule_on(sign_in_on):  # noqa: F811
    with override_settings(RESTSTROKE_DECIDING_CHECK=CHECK):
        yield


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def waiting_call(tool):
    make_known(tool)
    answer = arrival_answer(gate_client(), **arrival_body())
    return Call.objects.get(pk=answer["call"])


def staff_decider(tool):
    """Return a staff user who decides the calls of ``tool`` and views the calls."""
    user = person(EMAIL, tool, password=PASSWORD, is_staff=True)
    user.user_permissions.add(
        *Permission.objects.filter(codename__in=["view_call", "view_auditentry"])
    )
    return user


def give_factor(email):
    out = StringIO()
    call_command("add_totp_factor", email, stdout=out)
    return secret_in(
        next(w for w in out.getvalue().split() if w.startswith("otpauth://"))
    )


def sign_in_with_code(email, secret):
    client = Client()
    password_step(client, email)
    assert code_step(client, code_of(secret)).status_code == 302
    return client


def sign_in_with_password_alone(email):
    client = Client()
    assert password_step(client, email).status_code == 302
    assert "_auth_user_id" in client.session
    return client


def accept(client, call, surface):
    name = (
        "reststroke_inbox:accept"
        if surface == "inbox"
        else "admin:reststroke_call_accept"
    )
    return client.post(
        reverse(name, args=[call.pk]), {"fingerprint": call.compute_fingerprint()}
    )


def session_of(user, *methods):
    request = RequestFactory().get("/")
    request.user = user
    request.session = {
        "account_authentication_methods": [{"method": m} for m in methods],
        "account_authentication_methods_user": str(user.pk),
    }
    return request


@pytest.mark.parametrize(
    ("methods", "usable_password", "allowed"),
    [
        (["socialaccount"], False, True),
        (["password", "mfa"], True, True),
        (["password"], True, False),
        (["socialaccount"], True, False),
        (["socialaccount", "password"], False, False),
        (["socialaccount", "password"], True, False),
        ([], True, False),
    ],
    ids=[
        "provider-no-password",
        "password-and-second-factor",
        "password-alone",
        "provider-with-usable-password",
        "provider-and-password-no-factor",
        "provider-and-password-usable-no-factor",
        "no-record",
    ],
)
def test_the_function_allows_a_provider_without_password_or_a_password_with_a_factor(
    methods, usable_password, allowed
):
    user = person(EMAIL, password=PASSWORD if usable_password else None)

    assert may_decide(session_of(user, *methods)) is allowed


@pytest.mark.usefixtures("rule_on")
@pytest.mark.parametrize("surface", ["inbox", "admin"])
def test_a_password_alone_cannot_decide_and_keeps_the_admin_access(
    surface, tool, waiting_call
):
    staff_decider(tool)
    client = sign_in_with_password_alone(EMAIL)

    accept(client, waiting_call, surface)

    waiting_call.refresh_from_db()
    assert waiting_call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert AuditEntry.objects.filter(call=waiting_call).last().reason_code == (
        SIGN_IN_WAY_NOT_ALLOWED
    )
    assert client.get(reverse("admin:index")).status_code == 200


@pytest.mark.usefixtures("rule_on")
@pytest.mark.parametrize("surface", ["inbox", "admin"])
@pytest.mark.parametrize("kind", ["demo-user", "superuser"])
def test_a_password_and_a_code_decide(surface, kind, tool, waiting_call):
    if kind == "superuser":
        superuser(EMAIL, password=PASSWORD)
    else:
        staff_decider(tool)
    client = sign_in_with_code(EMAIL, give_factor(EMAIL))

    accept(client, waiting_call, surface)

    waiting_call.refresh_from_db()
    assert waiting_call.status == CallStatus.ACCEPTED
    assert Decision.objects.get().decided_by.email == EMAIL


def snapshot():
    return {
        "calls": sorted(
            Call.objects.values_list("origin_reference", "status", "requester__email")
        ),
        "decisions": sorted(
            Decision.objects.values_list(
                "call__origin_reference", "outcome", "decided_by__email"
            )
        ),
        "audit": sorted(AuditEntry.objects.values_list("reason_code", flat=True)),
        "rules": Rule.objects.count(),
    }


def test_the_seed_loads_the_same_data_and_history_with_the_rule_on():
    with transaction.atomic():
        seed()
        without = snapshot()
        transaction.set_rollback(True)
    with transaction.atomic():
        seed(RESTSTROKE_DECIDING_CHECK=CHECK)
        with_rule = snapshot()
        transaction.set_rollback(True)

    assert without["decisions"]
    assert with_rule == without


@pytest.mark.usefixtures("rule_on")
def test_after_the_seed_a_password_alone_still_cannot_decide():
    seed()
    waiting = Call.objects.filter(status=CallStatus.PENDING).first()
    person(EMAIL, password=PASSWORD, groups=[Group.objects.get(name=BILLING_MANAGERS)])
    client = sign_in_with_password_alone(EMAIL)

    accept(client, waiting, "inbox")

    waiting.refresh_from_db()
    assert waiting.status == CallStatus.PENDING
    assert AuditEntry.objects.filter(call=waiting).last().reason_code == (
        SIGN_IN_WAY_NOT_ALLOWED
    )


@pytest.mark.skipif(
    env_bool("DEMO_ALLAUTH_SIGN_IN"), reason="the rule is on in this run"
)
def test_with_the_setting_off_a_sign_in_decides_as_before(tool, waiting_call):
    user = person(EMAIL, tool, password=PASSWORD)
    client = Client()
    client.force_login(user)

    accept(client, waiting_call, "inbox")

    waiting_call.refresh_from_db()
    assert waiting_call.status == CallStatus.ACCEPTED


def test_the_setting_names_the_function_only_when_the_sign_in_is_on():
    expected = CHECK if settings.DEMO_ALLAUTH_SIGN_IN else None

    assert getattr(settings, "RESTSTROKE_DECIDING_CHECK", None) == expected
