from datetime import date, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import DatabaseError
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext
from inbox_helpers import arrive, url
from requesters import make_known
from rules import activate, propose, rule_in_force
from tools import allow_decisions, client_of, person, search_tool, superuser

from reststroke.calls.decisions import DecisionRefused, decide
from reststroke.models import (
    AuditEntry,
    Call,
    Decision,
    OwnCallRight,
    Rule,
    Tool,
)
from reststroke.pages.decision_messages import (
    PERSONAL_RULE_IN_FORCE,
    PERSONAL_RULE_MADE,
)
from reststroke.rules.personal import make_personal_rule
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

BOX = 'name="personal_rule"'


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def requester(tool):
    user = make_known(tool)
    allow_decisions(user, tool)
    return user


@pytest.fixture
def call(requester):
    return arrive()


def make_superuser_requester(requester):
    get_user_model().objects.filter(pk=requester.pk).update(
        is_staff=True, is_superuser=True
    )
    return get_user_model().objects.get(pk=requester.pk)


def rules_of(user, tool):
    return list(Rule.objects.filter(person=user, tool=tool))


def accept(call, user, **options):
    return decide(
        call, user, Decision.Outcome.ACCEPTED, fingerprint=call.fingerprint, **options
    )


def reserve_own_calls(requester, tool):
    OwnCallRight.objects.create(tool=tool, group=Group.objects.create(name="own"))
    return requester


def mark_sends_data_out(requester, tool):
    Tool.objects.filter(pk=tool.pk).update(sends_data_out=True)
    return requester


def needs_several_approvals(requester, tool):
    Tool.objects.filter(pk=tool.pk).update(approvals_needed=2)
    return requester


def matches_an_ask_rule(requester, tool):
    rule_in_force(tool, Rule.Effect.ASK, argument="query", value="arguments-7f3a")
    return requester


def matches_a_refuse_rule(requester, tool):
    rule_in_force(tool, Rule.Effect.REFUSE)
    return requester


def meets_a_rule_that_fails(requester, tool):
    rule_in_force(
        tool,
        Rule.Effect.ACCEPT,
        argument="query",
        comparison=Rule.Comparison.AT_MOST,
        upper_bound=5,
    )
    return requester


def other_person(requester, tool):
    return person("other", tool)


def above_rights(requester, tool):
    Call.objects.update(rights_class=Call.RightsClass.ABOVE)
    return requester


NOT_OFFERED = [
    other_person,
    above_rights,
    reserve_own_calls,
    mark_sends_data_out,
    needs_several_approvals,
    matches_an_ask_rule,
    matches_a_refuse_rule,
    meets_a_rule_that_fails,
]


def misses_the_condition_of_an_ask_rule(requester, tool):
    rule_in_force(tool, Rule.Effect.ASK, argument="query", value="another-value")
    return requester


def has_an_ask_rule_in_observation(requester, tool):
    rule_in_force(tool, Rule.Effect.ASK, mode=Rule.Mode.OBSERVATION)
    return requester


def has_an_ask_rule_that_ended(requester, tool):
    rule_in_force(tool, Rule.Effect.ASK, end_date=date(2000, 1, 1))
    return requester


OFFERED_THOUGH_A_RULE_EXISTS = [
    misses_the_condition_of_an_ask_rule,
    has_an_ask_rule_in_observation,
    has_an_ask_rule_that_ended,
]


def test_an_acceptance_with_the_box_makes_the_rule_of_the_person_for_the_tool(
    call, requester, tool
):
    accept(call, requester, personal_rule=True)

    (rule,) = rules_of(requester, tool)
    waiting = rule.waiting
    assert (waiting.effect, waiting.author, rule.in_force) == (
        "accept",
        requester,
        None,
    )
    assert Call.objects.get().status == CallStatus.ACCEPTED


def test_an_acceptance_without_the_box_makes_no_rule(call, requester, tool):
    accept(call, requester)

    assert Rule.objects.count() == 0


def test_a_refusal_with_the_box_makes_no_rule(call, requester):
    decide(
        call,
        requester,
        Decision.Outcome.REFUSED,
        "No",
        fingerprint=call.fingerprint,
        personal_rule=True,
        reason_code="other",
    )

    assert Rule.objects.count() == 0
    assert Call.objects.get().status == CallStatus.REFUSED


def test_an_acceptance_that_decide_refuses_makes_no_rule(call, requester):
    with pytest.raises(DecisionRefused):
        decide(
            call,
            requester,
            Decision.Outcome.ACCEPTED,
            fingerprint="not-the-fingerprint",
            personal_rule=True,
        )

    assert Rule.objects.count() == 0


def test_an_audit_entry_that_cannot_be_written_makes_no_rule(
    call, requester, monkeypatch
):
    def failing(self, *args, **kwargs):
        raise DatabaseError("audit entry refused")

    monkeypatch.setattr(AuditEntry, "save", failing)

    with pytest.raises(DatabaseError):
        accept(call, requester, personal_rule=True)

    assert Rule.objects.count() == 0
    assert Call.objects.get().status == CallStatus.PENDING


def test_the_inbox_box_shows_not_ticked_for_the_requester_within_their_rights(
    call, requester
):
    page = client_of(requester).get(url("decision", call)).content.decode()

    box = page.split(BOX)[1].split(">")[0]
    assert "checked" not in box


def test_the_box_goes_with_accept_so_after_the_deadline_there_is_no_box_and_still_refuse(
    call, requester
):
    Call.objects.filter(pk=call.pk).update(
        deadline=timezone.now() - timedelta(seconds=1)
    )

    page = client_of(requester).get(url("decision", call)).content.decode()

    assert BOX not in page
    assert 'id="reststroke-accept-form"' not in page
    assert 'id="reststroke-refuse-form"' in page


def test_the_page_of_an_own_call_shows_the_reason_and_the_quoted_text_of_the_agent(
    call, requester
):
    Call.objects.filter(pk=call.pk).update(
        justification="reason-5c1d", evidence="quoted-8e2a"
    )

    page = client_of(requester).get(url("decision", call)).content.decode()

    assert "La raison que donne l’agent" in page
    assert "reason-5c1d" in page
    assert "quoted-8e2a" in page


@pytest.mark.parametrize("change", NOT_OFFERED)
def test_the_inbox_box_does_not_show_where_it_is_not_offered(
    call, requester, tool, change
):
    user = change(requester, tool)

    response = client_of(user).get(url("decision", call))

    assert BOX not in response.content.decode()


@pytest.mark.parametrize("change", OFFERED_THOUGH_A_RULE_EXISTS)
def test_the_inbox_box_shows_when_the_ask_rule_does_not_decide_this_call(
    call, requester, tool, change
):
    user = change(requester, tool)

    response = client_of(user).get(url("decision", call))

    assert BOX in response.content.decode()


@pytest.mark.parametrize(
    "change", [other_person, mark_sends_data_out, matches_an_ask_rule]
)
def test_an_acceptance_asking_for_a_rule_that_is_not_offered_accepts_and_makes_none(
    call, requester, tool, change
):
    user = change(requester, tool)

    decision = accept(call, user, personal_rule=True)

    assert decision.personal_rule is None
    assert not Rule.objects.filter(person__isnull=False).exists()
    assert Call.objects.get().status == CallStatus.ACCEPTED


def test_the_decision_names_the_rule_that_it_made(call, requester, tool):
    decision = accept(call, requester, personal_rule=True)

    assert decision.personal_rule == rules_of(requester, tool)[0]


def test_the_inbox_says_no_rule_is_made_when_decide_made_none(call, requester, tool):
    user = other_person(requester, tool)

    response = client_of(user).post(
        url("accept", call),
        {"fingerprint": call.compute_fingerprint(), "personal_rule": "1"},
        follow=True,
    )

    assert Rule.objects.count() == 0
    assert str(PERSONAL_RULE_MADE) not in response.content.decode()


def test_the_inbox_accept_with_the_box_makes_the_rule_and_says_it_waits(
    call, requester, tool
):
    client = client_of(requester)
    page = client.get(url("decision", call)).content.decode()

    response = client.post(
        url("accept", call),
        {"fingerprint": call.compute_fingerprint(), "personal_rule": "1"},
        follow=True,
    )

    assert len(rules_of(requester, tool)) == 1
    assert str(PERSONAL_RULE_MADE) in response.content.decode().replace("&#x27;", "'")
    assert 'id="reststroke-personal-rule-help"' in page


def test_the_inbox_accept_without_the_box_says_no_rule_is_made(call, requester):
    response = client_of(requester).post(
        url("accept", call), {"fingerprint": call.compute_fingerprint()}, follow=True
    )

    assert Rule.objects.count() == 0
    assert str(PERSONAL_RULE_MADE) not in response.content.decode()


def test_the_admin_offers_the_box_to_the_requester_and_makes_the_rule(
    call, requester, tool
):
    user = make_superuser_requester(requester)
    page_url = reverse("admin:reststroke_call_accept", args=[call.pk])
    client = client_of(user)

    assert BOX in client.get(page_url).content.decode()
    client.post(
        page_url,
        {"fingerprint": call.compute_fingerprint(), "personal_rule": "1"},
    )

    assert len(rules_of(user, tool)) == 1


def test_the_admin_does_not_offer_the_box_to_another_person(call, requester, tool):
    other = person("other", is_staff=True, is_superuser=True)
    page_url = reverse("admin:reststroke_call_accept", args=[call.pk])

    assert BOX not in client_of(other).get(page_url).content.decode()


def accept_in_the_inbox(call, user):
    return client_of(user).post(
        url("accept", call),
        {"fingerprint": call.compute_fingerprint(), "personal_rule": "1"},
        follow=True,
    )


def accept_in_the_admin(call, user):
    return client_of(user).post(
        reverse("admin:reststroke_call_accept", args=[call.pk]),
        {"fingerprint": call.compute_fingerprint(), "personal_rule": "1"},
        follow=True,
    )


def page_text(response):
    return response.content.decode().replace("&#x27;", "'")


@pytest.mark.parametrize(
    ("accept_page", "text", "state"),
    [
        pytest.param(accept_in_the_inbox, {}, "Active", id="inbox-active"),
        pytest.param(
            accept_in_the_admin,
            {"end_date": date(2000, 1, 1)},
            "Ended",
            id="admin-ended",
        ),
    ],
)
def test_the_box_finding_a_rule_in_force_says_its_state_not_that_it_is_made(
    call, requester, tool, accept_page, text, state
):
    user = make_superuser_requester(requester)
    rule = make_personal_rule(user, tool)
    propose(rule, user, **text)
    activate(rule, superuser("second"))

    page = page_text(accept_page(call, user))

    assert str(PERSONAL_RULE_MADE) not in page
    assert str(PERSONAL_RULE_IN_FORCE).format(state=gettext(state)) in page
    assert len(rules_of(user, tool)) == 1


@pytest.mark.parametrize("accept_page", [accept_in_the_inbox, accept_in_the_admin])
def test_the_box_finding_a_waiting_rule_says_it_is_made_and_waits(
    call, requester, tool, accept_page
):
    user = make_superuser_requester(requester)
    make_personal_rule(user, tool)

    page = page_text(accept_page(call, user))

    assert str(PERSONAL_RULE_MADE) in page
    assert str(PERSONAL_RULE_IN_FORCE).split("{")[0] not in page


@pytest.mark.parametrize("accept_page", [accept_in_the_inbox, accept_in_the_admin])
def test_the_accept_with_the_box_sent_twice_says_again_that_the_rule_waits(
    call, requester, tool, accept_page
):
    user = make_superuser_requester(requester)
    accept_page(call, user)

    page = page_text(accept_page(call, user))

    assert len(rules_of(user, tool)) == 1
    assert str(PERSONAL_RULE_MADE) in page
