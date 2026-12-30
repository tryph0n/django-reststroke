import json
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
    refused_by_a_rule,
    refused_by_another_person,
    waiting_again,
)
from inbox_helpers import arrive, url
from requesters import make_known
from rules import rule_text
from tools import client_of, person, search_tool

from reststroke.calls.decisions import (
    ALREADY_DECIDED,
    FINGERPRINT_MISMATCH,
    decide,
)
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
    DECISION_MESSAGES,
    NO_FINGERPRINT_MESSAGE,
    click_message,
)
from reststroke.rights import (
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
)
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

DECIDED_CLICK_MESSAGE = str(click_message(ALREADY_DECIDED))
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
        ("accept", {}, CallStatus.ACCEPTED, "Appel {} accepté."),
        ("refuse", {"reason": "Out of scope"}, CallStatus.REFUSED, "Appel {} refusé."),
    ],
)
def test_a_person_decides_and_the_next_call_opens_with_a_link_to_the_decided_one(
    call, decider, name, data, status, message
):
    following = arrive()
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

    assert response.redirect_chain == [(url("decision", following) + "?guarded=1", 302)]
    link = f'<a href="{url("decision", call)}">Le revoir</a>'
    assert f"{message.format(call.pk)} {link}" in response.content.decode()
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
    decide(
        call,
        other,
        Decision.Outcome.REFUSED,
        "Too late",
        fingerprint=fingerprint,
        reason_code="other",
    )

    response = client.post(
        url("accept", call), {"fingerprint": fingerprint}, follow=True
    )

    assert escape(DECIDED_CLICK_MESSAGE) in response.content.decode()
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
def test_a_decision_that_failed_says_why_on_its_own_call_and_changes_nothing(
    known, decider, data, message
):
    call = arrive()
    arrive()

    response = client_of(decider).post(url("accept", call), data, follow=True)

    assert response.redirect_chain == [(url("decision", call), 302)]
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
            reason_code="other",
        )

    page = client_of(decider).get(url("decision", call)).content.decode()

    assert (f'action="{url("accept", call)}"' in page) is accept
    assert (f'action="{url("refuse", call)}"' in page) is refuse
    assert (escape(CHANGED_MESSAGE) in page) is (state == "changed")


BIDI = chr(0x202E)


def test_the_page_of_a_refused_call_says_that_its_content_was_emptied(
    known, tool, decider
):
    call = refused_by_another_person(known, tool, decider)
    page = client_of(decider)

    before = page.get(url("decision", call)).content.decode()
    empty_content(0, now=timezone.now() + timedelta(days=2))
    after = page.get(url("decision", call)).content.decode()

    assert "Too late" in before
    assert "arguments-7f3a" in before
    assert "Too late" not in after
    assert (
        '<span class="reststroke-reason"><span>Autre\nPrécision vidée, s’il y en '
        "avait une.</span></span>"
    ) in after
    assert "arguments-7f3a" not in after
    assert "Contenu vidé le " in after
    assert "Aucun argument" not in after


def test_a_call_with_arguments_nested_too_deep_does_not_look_like_an_empty_call(
    known, decider
):
    nested = json.loads("[" * 500 + "]" * 500)
    call = arrive(answer="no", arguments={"query": nested})

    page = client_of(decider).get(url("decision", call)).content.decode()

    assert "reststroke n’a pas gardé les arguments." in page
    assert "Aucun argument" not in page


def test_a_call_closed_by_version_1_of_a_rule_still_shows_version_1_after_version_2(
    known, tool, decider
):
    call = refused_by_a_rule(known, tool, decider)
    rule = Rule.objects.get()
    rule.in_force = RuleVersion.objects.create(
        rule=str(rule.pk), number=2, **rule_text(Rule.Effect.REFUSE)
    )
    rule.save(update_fields=["in_force"])

    page = client_of(decider).get(url("decision", call)).content.decode()

    assert "par la règle 12, version 1, le" in page


def waiting_at_arrival(known, tool, decider):
    return arrive()


def waiting_again_after_an_acceptance(known, tool, decider):
    call = arrive()
    accepted_by(call, decider)
    waiting_again(call)
    return call


@pytest.mark.parametrize(
    ("build", "waits", "goes"),
    [
        (accepted_not_forwarded, False, "Ce qui part"),
        (waiting_at_arrival, True, "Ce qui part si vous acceptez"),
        (waiting_again_after_an_acceptance, True, "Ce que contient l’appel"),
    ],
    ids=lambda case: getattr(case, "__name__", None),
)
def test_only_a_call_that_can_be_accepted_says_what_goes_out_if_you_accept(
    known, tool, decider, build, waits, goes
):
    call = build(known, tool, decider)

    page = client_of(decider).get(url("decision", call)).content.decode()

    assert ("Vous décidez" in page) is waits
    assert f"<h2>{goes} <span" in page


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
        reason_code="other",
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


def test_skip_opens_the_next_call_with_its_guard_and_the_list_after_the_last(
    known, decider
):
    first, second = arrive(), arrive()
    client = client_of(decider)
    skip_to_second = url("decision", second) + "?guarded=1"

    opened = client.get(url("decision", first)).content.decode()
    skipped = client.get(skip_to_second).content.decode()

    assert f'<a href="{skip_to_second}">Passer</a>' in opened
    assert "reststroke-guarded" not in opened
    assert "reststroke-guarded" in skipped
    assert f'<a href="{reverse("reststroke_inbox:list")}">Passer</a>' in skipped


def test_after_the_last_call_the_list_opens_with_the_calls_that_expire_earlier(
    known, decider, settings
):
    waiting = []
    for hours in (1, 2, 3, 4):
        settings.RESTSTROKE_DEADLINE_SECONDS = hours * 3600
        waiting.append(arrive())
    earlier, call, accepted, barred = waiting
    Call.objects.filter(pk=accepted.pk).update(approvals_needed=2)
    accepted_by(accepted, decider)
    Call.objects.filter(pk=barred.pk).update(level=3)

    response = client_of(decider).post(
        url("accept", call), {"fingerprint": call.compute_fingerprint()}, follow=True
    )

    page = response.content.decode()
    assert response.redirect_chain == [(reverse("reststroke_inbox:list"), 302)]
    assert f"Appel {call.pk} accepté." in page
    assert url("decision", earlier) in page
    assert url("decision", barred) not in page


def refuses(call, user, reason="Out of scope"):
    decide(
        call,
        user,
        Decision.Outcome.REFUSED,
        reason,
        fingerprint=call.compute_fingerprint(),
        reason_code="other",
    )


@pytest.mark.parametrize(
    ("first", "name", "message"),
    [(accepted_by, "accept", "accepté"), (refuses, "refuse", "refusé")],
)
def test_a_decision_sent_twice_shows_the_message_of_the_first(
    call, decider, first, name, message
):
    first(call, decider)

    response = client_of(decider).post(
        url(name, call),
        {"fingerprint": call.compute_fingerprint(), "reason": "Out of scope"},
        follow=True,
    )

    assert f"Appel {call.pk} {message}." in response.content.decode()
    assert Decision.objects.count() == 1
    assert last_entry(call).reason_code == ALREADY_DECIDED


def refused_by_the_same_person(call, decider, other):
    refuses(call, decider)


def refused_for_another_reason(call, decider, other):
    refuses(call, decider, "Too late")


def refused_by_the_other_person(call, decider, other):
    refuses(call, other)


def accepted_by_the_other_person(call, decider, other):
    accepted_by(call, other)


@pytest.mark.parametrize(
    ("before", "name"),
    [
        (refused_by_the_same_person, "accept"),
        (refused_for_another_reason, "refuse"),
        (refused_by_the_other_person, "refuse"),
        (accepted_by_the_other_person, "accept"),
    ],
)
def test_a_click_that_repeats_no_decision_of_the_person_says_that_it_is_not_recorded(
    call, decider, tool, before, name
):
    read = call.compute_fingerprint()
    before(call, decider, person("other", tool))

    response = client_of(decider).post(
        url(name, call), {"fingerprint": read, "reason": "Out of scope"}, follow=True
    )

    assert response.redirect_chain == [(url("decision", call), 302)]
    assert escape(DECIDED_CLICK_MESSAGE) in response.content.decode()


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
    arrive()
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


@pytest.mark.parametrize(
    ("needed", "missing"), [(2, "encore 1 accord."), (3, "encore 2 accords.")]
)
def test_an_acceptance_before_the_last_one_says_how_many_are_missing_also_sent_twice(
    call, decider, needed, missing
):
    Call.objects.filter(pk=call.pk).update(approvals_needed=needed)
    client = client_of(decider)
    data = {"fingerprint": call.compute_fingerprint()}

    once = client.post(url("accept", call), data, follow=True).content.decode()
    twice = client.post(url("accept", call), data, follow=True).content.decode()

    message = f"Votre accord est noté. L’appel attend {missing}"
    assert message in once
    assert message in twice
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
