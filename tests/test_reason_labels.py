import pytest
from agents import make_agent
from declarations import OPEN
from django.contrib.auth.models import Permission
from django.urls import reverse
from django.utils import translation
from django.utils.html import escape
from tools import person, staff

from reststroke import rights, sign_in_ways, statuses
from reststroke.calls import arrivals, decisions, outcomes
from reststroke.models import (
    AgentSession,
    AuditEntry,
    Call,
    Decision,
    Tool,
)
from reststroke.pages.reasons import REASON_LABELS, page_reason
from reststroke.rules import evaluation
from reststroke.statuses import CallStatus
from reststroke.utils import declaration

pytestmark = pytest.mark.django_db

ANSWERS_TO_THE_GATE_ONLY = {
    "INVALID_CHARACTER",
    "NOT_ALLOWED",
    "UNKNOWN_AGENT",
    "UNKNOWN_REQUESTER",
    "UNKNOWN_TOOL",
}
LIST = "admin:reststroke_auditentry_changelist"
PAGE = "admin:reststroke_call_change"


@pytest.fixture
def call():
    agent = make_agent("helper")
    tool = Tool.objects.create(server="docs", name="search", arguments=OPEN)
    requester = person("requester")
    return Call.objects.create(
        agent=agent,
        requester=requester,
        tool=tool,
        tool_name="search",
        server_name="docs",
        session=AgentSession.objects.create(agent=agent, reference="s-1"),
        origin_reference="o-1",
        fingerprint="f" * 64,
    )


def stored_codes():
    modules = (
        arrivals,
        decisions,
        outcomes,
        rights,
        sign_in_ways,
        evaluation,
        declaration,
        statuses,
    )
    return {
        value
        for module in modules
        for name, value in vars(module).items()
        if name.isupper()
        and not name.startswith("_")
        and isinstance(value, str)
        and name not in ANSWERS_TO_THE_GATE_ONLY
    }


def entries(call):
    for code in (*REASON_LABELS, "a_code_of_a_host"):
        AuditEntry.objects.create(
            call=call, new_status=CallStatus.REFUSED, reason_code=code
        )


def page(client, name, *args, language="fr", **query):
    with translation.override(language):
        response = client.get(reverse(name, args=args), query)
    assert response.status_code == 200
    return response


def test_each_code_of_the_project_has_a_label_and_a_french_text():
    assert stored_codes() == set(REASON_LABELS)
    for code, label in REASON_LABELS.items():
        with translation.override("en"):
            english = str(label)
        with translation.override("fr"):
            assert str(label) != english, code


@pytest.mark.parametrize("language", ["fr", "en"])
def test_the_list_of_audit_entries_shows_each_label_in_the_active_language(
    admin_client, call, language
):
    entries(call)

    content = page(admin_client, LIST, language=language).content.decode()

    with translation.override(language):
        for code, label in REASON_LABELS.items():
            assert f'<span title="{code}">{escape(label)}</span>' in content
    assert '<td class="field-shown_reason_code">a_code_of_a_host</td>' in content

    entry = AuditEntry.objects.get(reason_code="above_rights")
    detail = page(
        admin_client, "admin:reststroke_auditentry_change", entry.pk, language=language
    ).content.decode()
    with translation.override(language):
        label = escape(str(REASON_LABELS["above_rights"]))
    assert f'<span title="above_rights">{label}</span>' in detail


def test_the_filter_shows_labels_and_filters_on_the_stored_code(admin_client, call):
    entries(call)

    unfiltered = page(admin_client, LIST).content.decode()
    chosen = page(admin_client, LIST, reason_code="missing_argument")

    assert "?reason_code=missing_argument" in unfiltered
    assert "Un argument obligatoire est manquant" in unfiltered
    assert [e.reason_code for e in chosen.context["cl"].result_list] == [
        "missing_argument"
    ]


def test_the_page_of_a_call_shows_the_label_of_a_refusal_by_a_rule_and_the_words_of_a_person_as_written(
    admin_client, call
):
    Decision.objects.create(
        call=call,
        outcome=Decision.Outcome.REFUSED,
        rule="1",
        reason=evaluation.REFUSED_BY_RULE,
    )
    Decision.objects.create(
        call=call,
        outcome=Decision.Outcome.REFUSED,
        decided_by=call.requester,
        reason="Out of scope",
    )
    Decision.objects.create(
        call=call,
        outcome=Decision.Outcome.REFUSED,
        decided_by=call.requester,
        reason=evaluation.REFUSED_BY_RULE,
    )

    content = page(admin_client, PAGE, call.pk).content.decode()

    shown = '<span title="refused_by_rule">Refusé par une règle</span>'
    assert content.count(shown) == 1
    assert "<p>Out of scope</p>" in content
    assert "<p>refused_by_rule</p>" in content


def test_the_audit_entries_of_a_call_need_the_view_permission_of_the_entries(
    client, call
):
    AuditEntry.objects.create(
        call=call, new_status=CallStatus.REFUSED, reason_code="wrong_type"
    )
    viewer = staff("viewer", ("view_call",))
    client.force_login(viewer)

    without = page(client, PAGE, call.pk).content
    viewer.user_permissions.add(Permission.objects.get(codename="view_auditentry"))
    with_permission = page(client, PAGE, call.pk).content

    assert b"wrong_type" not in without
    assert b'title="wrong_type"' in with_permission


@pytest.mark.parametrize(
    ("decision_of", "code", "shown"),
    [
        (
            None,
            "approval_recorded",
            "Une acceptation avant la dernière\u00a0: l’appel reste en attente",
        ),
        (
            lambda: Decision(
                decided_by=person("decider"),
                reason_code="other",
                reason="a\u00a0b\u202ec",
            ),
            "other",
            "Autre\na\\u00a0b\\u202ec",
        ),
        (
            None,
            "target_not_visible",
            "Le demandeur ne peut pas voir le dossier visé",
        ),
    ],
    ids=[
        "a-code-keeps-the-no-break-space-of-its-label",
        "the-details-of-a-person-follow-the-label",
        "a-hidden-target-does-not-say-that-the-record-exists",
    ],
)
def test_the_reason_of_a_page_shows_a_label_whole_and_details_with_their_escapes(
    decision_of, code, shown
):
    decision = decision_of() if decision_of else None

    with translation.override("fr"):
        assert page_reason(decision, code, emptied=False, may_open=True) == shown
