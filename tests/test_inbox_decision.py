import re
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.db import connections
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from inbox_calls import (
    accepted_by,
    accepted_not_forwarded,
    expired_after_an_acceptance,
    forwarded_by_the_reader,
    refused_above_the_daily_limit,
    refused_at_arrival,
    refused_before_the_forward,
    waiting_again,
)
from inbox_helpers import arrive, url
from requesters import make_known
from rules import rule_in_force, rule_text
from tools import client_of, person, search_tool

from reststroke.calls.arrivals import DAILY_LIMIT_REACHED
from reststroke.calls.decisions import (
    ALREADY_DECIDED,
    FINGERPRINT_MISMATCH,
    decide,
)
from reststroke.calls.expiries import expire_calls
from reststroke.content_emptying import empty_content
from reststroke.models import (
    AuditEntry,
    Call,
    Decision,
    OwnCallRight,
    Rule,
    RuleVersion,
)
from reststroke.pages.decision_messages import (
    DECISION_DONE,
    DECISION_MESSAGES,
    NO_FINGERPRINT_MESSAGE,
    click_message,
)
from reststroke.pages.reasons import reason_label
from reststroke.rights import (
    DECLARATION_CHANGED,
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
)
from reststroke.rules.evaluation import REFUSED_BY_RULE
from reststroke.statuses import CallStatus
from reststroke.utils.codes import NOT_ALLOWED

pytestmark = pytest.mark.django_db

ACCEPTED_MESSAGE = str(DECISION_DONE[Decision.Outcome.ACCEPTED])
REFUSED_MESSAGE = str(DECISION_DONE[Decision.Outcome.REFUSED])
DECIDED_MESSAGE = str(DECISION_MESSAGES[ALREADY_DECIDED])
CHANGED_MESSAGE = str(DECISION_MESSAGES[FINGERPRINT_MISMATCH])
CHANGED_CLICK_MESSAGE = str(click_message(FINGERPRINT_MISMATCH))
MISSING_FINGERPRINT_MESSAGE = str(NO_FINGERPRINT_MESSAGE)
REASON_NEEDED_MESSAGE = "Un motif est nécessaire pour refuser un appel."


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


@pytest.fixture
def call(known):
    return arrive()


def form_value(response, name):
    found = re.search(
        rf'name="{name}" value="([0-9a-zA-Z]*)"', response.content.decode()
    )
    assert found
    return found.group(1)


def last_entry(call):
    return AuditEntry.objects.filter(call=call).last()


def assert_untouched(call, entries=0):
    """Check the call is pending, undecided, with ``entries`` refused attempts."""
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    attempts = AuditEntry.objects.filter(call=call).exclude(reason_code="")
    assert attempts.count() == entries


@pytest.mark.parametrize(
    ("name", "data", "status", "message"),
    [
        ("accept", {}, CallStatus.ACCEPTED, ACCEPTED_MESSAGE),
        ("refuse", {"reason": "Out of scope"}, CallStatus.REFUSED, REFUSED_MESSAGE),
    ],
)
def test_a_person_who_may_decide_opens_the_page_and_decides(
    call, decider, name, data, status, message
):
    client = client_of(decider, enforce_csrf_checks=True)
    page = client.get(url("decision", call))
    assert page.status_code == 200
    assert "arguments-7f3a" in page.content.decode()

    response = client.post(
        url(name, call),
        {
            "csrfmiddlewaretoken": form_value(page, "csrfmiddlewaretoken"),
            "fingerprint": form_value(page, "fingerprint"),
            **data,
        },
        follow=True,
    )

    assert response.redirect_chain == [(url("decision", call), 302)]
    assert escape(message) in response.content.decode()
    call.refresh_from_db()
    assert call.status == status
    decision = Decision.objects.get()
    assert (decision.decided_by, decision.reason) == (decider, data.get("reason", ""))


@pytest.mark.parametrize("name", ["accept", "refuse"])
def test_a_get_or_a_post_without_a_csrf_token_changes_nothing(call, decider, name):
    client = client_of(decider, enforce_csrf_checks=True)

    get = client.get(url(name, call))
    post = client.post(
        url(name, call),
        {"fingerprint": call.compute_fingerprint(), "reason": "No"},
    )

    assert get.status_code == 302
    assert post.status_code == 403
    assert_untouched(call)


def requester_above_rights(known, tool, decider):
    known.groups.set(decider.groups.all())
    return known


def requester_of_a_reserved_call(known, tool, decider):
    known.groups.set(decider.groups.all())
    OwnCallRight.objects.create(tool=tool, group=Group.objects.create(name="own"))
    return known


def person_without_right(known, tool, decider):
    return person("viewer")


@pytest.mark.parametrize(
    ("who", "code", "above"),
    [
        (person_without_right, NO_RIGHT_TO_DECIDE, True),
        (requester_above_rights, OWN_CALL_ABOVE_RIGHTS, True),
        (requester_of_a_reserved_call, OWN_CALL_RESERVED, False),
    ],
)
@pytest.mark.parametrize(
    ("name", "method"),
    [
        ("decision", "get"),
        ("state", "get"),
        ("accept", "post"),
        ("refuse", "post"),
    ],
)
def test_a_person_who_may_not_decide_gets_the_response_of_a_missing_call(
    known, tool, decider, who, code, above, name, method
):
    call = arrive()
    if not above:
        Call.objects.filter(pk=call.pk).update(rights_class=Call.RightsClass.WITHIN)
    client = client_of(who(known, tool, decider))
    data = {"fingerprint": call.compute_fingerprint(), "reason": "No"}
    missing = Call(pk=call.pk + 1000)

    response = getattr(client, method)(url(name, call), data)
    expected = getattr(client, method)(url(name, missing), data)

    assert response.status_code == expected.status_code == 404
    assert response.content == expected.content
    entries = 1 if method == "post" else 0
    assert_untouched(call, entries=entries)
    if entries:
        assert last_entry(call).reason_code == code


def test_a_decision_after_another_person_decided_changes_nothing(call, decider, tool):
    client = client_of(decider)
    fingerprint = form_value(client.get(url("decision", call)), "fingerprint")
    other = person("other", tool)
    decide(call, other, Decision.Outcome.REFUSED, "Too late", fingerprint=fingerprint)

    response = client.post(
        url("accept", call), {"fingerprint": fingerprint}, follow=True
    )

    assert escape(DECIDED_MESSAGE) in response.content.decode()
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    assert Decision.objects.get().decided_by == other
    assert last_entry(call).reason_code == ALREADY_DECIDED


@pytest.mark.parametrize("name", ["accept", "refuse"])
def test_a_person_who_lost_the_right_gets_the_404_response_and_the_entry_stays(
    call, decider, name, monkeypatch
):
    monkeypatch.setitem(connections.settings["default"], "ATOMIC_REQUESTS", True)
    client = client_of(decider)
    fingerprint = form_value(client.get(url("decision", call)), "fingerprint")
    decider.groups.clear()

    response = client.post(
        url(name, call), {"fingerprint": fingerprint, "reason": "No"}
    )

    assert response.status_code == 404
    assert_untouched(call, entries=1)
    assert last_entry(call).reason_code == NO_RIGHT_TO_DECIDE


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({}, MISSING_FINGERPRINT_MESSAGE),
        ({"fingerprint": "0"}, CHANGED_CLICK_MESSAGE),
    ],
    ids=["no-fingerprint", "other-fingerprint"],
)
def test_a_refused_decision_says_why_and_changes_nothing(known, decider, data, message):
    call = arrive()

    response = client_of(decider).post(url("accept", call), data, follow=True)

    assert escape(message) in response.content.decode()
    assert_untouched(call, entries=1)
    assert last_entry(call).reason_code == FINGERPRINT_MISMATCH


@pytest.mark.parametrize(
    ("state", "accept", "refuse"),
    [
        ("pending", True, True),
        ("deadline", False, True),
        ("changed", False, True),
        ("decided", False, False),
    ],
)
def test_the_page_offers_only_the_decisions_that_are_open(
    known, decider, settings, state, accept, refuse
):
    settings.RESTSTROKE_DEADLINE_SECONDS = 0 if state == "deadline" else 3600
    call = arrive()
    if state == "changed":
        Call.objects.filter(pk=call.pk).update(justification="changed")
    if state == "decided":
        decide(
            call,
            decider,
            Decision.Outcome.REFUSED,
            "No",
            fingerprint=call.compute_fingerprint(),
        )

    page = client_of(decider).get(url("decision", call)).content.decode()

    assert (f'action="{url("accept", call)}"' in page) is accept
    assert (f'action="{url("refuse", call)}"' in page) is refuse
    assert (escape(DECIDED_MESSAGE) in page) is (state == "decided")
    assert (escape(CHANGED_MESSAGE) in page) is (state == "changed")


BIDI = chr(0x202E)
ACCEPT = Decision.Outcome.ACCEPTED
REFUSE = Decision.Outcome.REFUSED
RULE = object()


def refused_by_another_person(known, tool, decider):
    call = arrive()
    decide(
        call,
        person("other", tool),
        REFUSE,
        "Too late",
        fingerprint=call.compute_fingerprint(),
    )
    return call


def refused_by_a_rule(known, tool, decider):
    rule_in_force(tool, Rule.Effect.REFUSE)
    return arrive(answer="no")


def expired_with_no_decision(known, tool, decider):
    call = arrive()
    Call.objects.filter(pk=call.pk).update(
        deadline=timezone.now() - timedelta(seconds=1)
    )
    assert expire_calls() == 1
    return call


@pytest.mark.parametrize(
    ("build", "expected"),
    [
        (forwarded_by_the_reader, (ACCEPT, "decider (vous)", None)),
        (refused_by_another_person, (REFUSE, "other", "Too late")),
        (refused_by_a_rule, (REFUSE, RULE, reason_label(REFUSED_BY_RULE))),
        (refused_at_arrival, ("", "", NOT_ALLOWED)),
        (refused_above_the_daily_limit, ("", "", reason_label(DAILY_LIMIT_REACHED))),
        (expired_with_no_decision, ("", "", None)),
        (refused_before_the_forward, ("", "", reason_label(DECLARATION_CHANGED))),
        (expired_after_an_acceptance, ("", "", None)),
    ],
    ids=lambda case: getattr(case, "__name__", None),
)
def test_a_closed_call_shows_the_decision_that_closed_it(
    known, tool, decider, build, expected
):
    call = build(known, tool, decider)

    closing = client_of(decider).get(url("decision", call)).context["closing"]

    outcome, by, reason = expected
    if by is RULE:
        by = f"règle {Rule.objects.get().pk}, version 1"
    assert (closing.outcome, closing.by, closing.reason) == (outcome, by, reason)
    assert (closing.at is not None) is bool(outcome)


def test_the_page_of_a_refused_call_says_that_its_emptied_reason_was_emptied(
    known, tool, decider
):
    call = refused_by_another_person(known, tool, decider)
    page = client_of(decider)

    before = page.get(url("decision", call)).content.decode()
    empty_content(0, now=timezone.now() + timedelta(days=2))
    after = page.get(url("decision", call)).content.decode()

    assert "Too late" in before
    assert "Too late" not in after
    assert (
        '<span class="reststroke-reason"><span>Vidé\u00a0: le contenu a été vidé, '
        "il n’a pas été envoyé vide.</span></span>"
    ) in after


def test_a_call_closed_by_version_1_of_a_rule_still_shows_version_1_after_version_2(
    known, tool, decider
):
    call = refused_by_a_rule(known, tool, decider)
    rule = Rule.objects.get()
    rule.in_force = RuleVersion.objects.create(
        rule=str(rule.pk), number=2, **rule_text(Rule.Effect.REFUSE)
    )
    rule.save(update_fields=["in_force"])

    closing = client_of(decider).get(url("decision", call)).context["closing"]

    assert closing.by == f"règle {rule.pk}, version 1"


def waiting_at_arrival(known, tool, decider):
    return arrive()


def waiting_again_after_an_acceptance(known, tool, decider):
    call = arrive()
    accepted_by(call, decider)
    waiting_again(call)
    return call


WAIT_HEADING = "Vous décidez"
ACCEPT_TAG = "Ce qui part si vous acceptez"


@pytest.mark.parametrize(
    ("build", "shown"),
    [
        (forwarded_by_the_reader, False),
        (refused_by_another_person, False),
        (refused_by_a_rule, False),
        (refused_at_arrival, False),
        (expired_with_no_decision, False),
        (refused_before_the_forward, False),
        (expired_after_an_acceptance, False),
        (accepted_not_forwarded, False),
        (waiting_at_arrival, True),
        (waiting_again_after_an_acceptance, True),
    ],
    ids=lambda case: getattr(case, "__name__", None),
)
def test_only_a_pending_call_says_that_it_waits_and_what_goes_out_if_accepted(
    known, tool, decider, build, shown
):
    call = build(known, tool, decider)

    page = client_of(decider).get(url("decision", call)).content.decode()

    assert (WAIT_HEADING in page) is shown
    assert (ACCEPT_TAG in page) is shown


def test_the_title_and_the_heading_show_a_hidden_character_as_an_escape(call, decider):
    Call.objects.filter(pk=call.pk).update(tool_name=f"se{BIDI}arch")

    page = client_of(decider).get(url("decision", call)).content.decode()

    assert BIDI not in page
    assert page.count("docs/se\\u202earch #") == 1
    assert "<h1><code>docs/se\\u202earch</code></h1>" in page


def refused_by_another(call, decider, tool):
    decide(
        call,
        person("other", tool),
        Decision.Outcome.REFUSED,
        "Too late",
        fingerprint=call.compute_fingerprint(),
    )


def content_changed(call, decider, tool):
    Call.objects.filter(pk=call.pk).update(justification="changed")


@pytest.mark.parametrize(
    ("prepare", "message", "link"),
    [
        (None, "Rien n’est envoyé\u00a0: écrivez un motif pour refuser.", True),
        (
            content_changed,
            "Rien n’est envoyé\u00a0: le contenu a changé. Relisez l’appel.",
            False,
        ),
        (
            refused_by_another,
            (
                "Votre décision n’est pas enregistrée\u00a0: cet appel n’attend plus "
                "de décision."
            ),
            False,
        ),
    ],
    ids=["no-reason", "content-changed-first", "decided-first"],
)
def test_a_click_on_refuse_with_no_reason_says_the_one_reason_it_failed_at_the_top(
    call, decider, tool, prepare, message, link
):
    fingerprint = call.compute_fingerprint()
    if prepare:
        prepare(call, decider, tool)

    response = client_of(decider).post(
        url("refuse", call), {"fingerprint": fingerprint}
    )
    page = response.content.decode()

    assert response.status_code == 200
    assert re.findall(r'<p class="reststroke-done" role="alert">(.*?)</p>', page) == [
        message + (' <a href="#id_reason">Corriger</a>' if link else "")
    ]
    assert "<title>Erreur\u00a0: " in page
    assert ("autofocus" in page) is link
    field_error = (
        f'<p class="reststroke-error" id="id_reason_error">{REASON_NEEDED_MESSAGE}</p>'
    )
    if link:
        assert field_error in page
        assert 'aria-describedby="id_reason_helptext id_reason_error"' in page
    else:
        assert "id_reason_error" not in page
    assert Decision.objects.filter(decided_by=decider).count() == 0


def test_the_next_call_is_the_oldest_other_call_and_is_absent_when_there_is_none(
    known, decider
):
    first, second, third = (arrive() for _ in range(3))
    client = client_of(decider)

    link = f'<a href="{url("decision", second)}">Appel suivant</a>'
    before = client.get(url("decision", first)).content.decode()
    from_first = client.get(url("decision", first)).context["next_call"]
    from_second = client.get(url("decision", second)).context["next_call"]
    Call.objects.filter(pk__in=[second.pk, third.pk]).update(status=CallStatus.EXPIRED)
    alone = client.get(url("decision", first)).context["next_call"]

    assert from_first.call == second
    assert from_first.url == url("decision", second)
    assert from_second.call == first
    assert alone is None
    assert link in before


@pytest.mark.parametrize(
    ("name", "data", "role"),
    [
        ("accept", {}, "status"),
        ("refuse", {}, "alert"),
    ],
)
def test_a_decision_done_is_a_status_banner_and_an_error_is_an_alert(
    call, decider, name, data, role
):
    fingerprint = call.compute_fingerprint()
    response = client_of(decider).post(
        url(name, call), {"fingerprint": fingerprint, **data}, follow=True
    )

    assert re.search(
        rf'<p class="reststroke-done" role="{role}">', response.content.decode()
    )


def test_the_page_has_the_tabs_with_the_count_and_none_is_the_current_page(
    known, decider
):
    first = arrive()
    arrive()

    page = client_of(decider).get(url("decision", first)).content.decode()

    assert re.search(
        rf'<a class="reststroke-tab" href="{reverse("reststroke_inbox:list")}">'
        r"[^<]*\(2\)</a>",
        page,
    )
    assert (
        "aria-current"
        not in re.search(r'<a class="reststroke-tab"[^>]*>', page).group()
    )


def test_a_first_acceptance_of_a_call_that_needs_two_says_that_it_waits(call, decider):
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    client = client_of(decider)
    page = client.get(url("decision", call))

    response = client.post(
        url("accept", call),
        {"fingerprint": form_value(page, "fingerprint")},
        follow=True,
    )

    content = response.content.decode()
    assert "Votre acceptation est enregistrée." in content
    assert escape(ACCEPTED_MESSAGE) not in content
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
