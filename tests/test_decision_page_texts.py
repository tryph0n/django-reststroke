"""The texts around a decision: the mark, the accept help, the deadline and the contact."""

import re
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone
from inbox_helpers import arrive, url
from requesters import make_known
from tools import client_of, person, search_tool, superuser

from reststroke.calls.decisions import decide
from reststroke.models import Agent, AgentToolRight, Call, Decision, Tool

pytestmark = pytest.mark.django_db

SENDS_OUT = "Marqué «\u00a0peut envoyer des données à l’extérieur\u00a0»"
SENDS_OUT_SENTENCE = "Cet outil peut envoyer des données hors de votre organisation."
SENDS_OUT_MARK = "Peut envoyer des données à l’extérieur"
OUTSIDE_LIST = "Hors de la liste d’outils de l’agent"
ABOVE = "Au-delà des droits du demandeur"
ACCEPT_HELP = "Une fois l’appel accepté, vous ne pouvez plus retirer votre acceptation."
DEADLINE_SENTENCE = (
    "Si l’appel n’est pas accepté d’ici là, il expire\u00a0: "
    "il ne part pas vers son outil."
)
MINE_SENTENCE = "Si vous n’avez pas demandé l’un de ces appels"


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
def admin_reader():
    return superuser("admin-reader")


def decision_page(name, call, user):
    target = {
        "inbox": url("decision", call),
        "admin refuse": reverse("admin:reststroke_call_refuse", args=[call.pk]),
        "admin accept": reverse("admin:reststroke_call_accept", args=[call.pk]),
    }[name]
    response = client_of(user).get(target)
    assert response.status_code == 200
    return response.content.decode()


def reader_of(name, decider, admin_reader):
    return decider if name == "inbox" else admin_reader


PAGES = ["inbox", "admin refuse", "admin accept"]


@pytest.mark.parametrize("name", PAGES)
@pytest.mark.parametrize("marked", [True, False], ids=["marked", "not-marked"])
def test_the_alert_sends_data_out_has_its_sentence_only_with_the_mark(
    known, tool, decider, admin_reader, name, marked
):
    Tool.objects.filter(pk=tool.pk).update(sends_data_out=marked)
    call = arrive()

    page = decision_page(name, call, reader_of(name, decider, admin_reader))

    if name == "inbox":
        assert (f"<li>{SENDS_OUT_MARK}</li>" in page) is marked
        assert SENDS_OUT_SENTENCE not in page
    else:
        assert (SENDS_OUT in page) is marked
        assert (SENDS_OUT_SENTENCE in page) is marked


def test_each_mark_of_the_page_of_a_waiting_call_is_its_short_text_alone(
    known, tool, decider
):
    Tool.objects.filter(pk=tool.pk).update(sends_data_out=True)
    call = arrive()
    Call.objects.filter(pk=call.pk).update(rights_class=Call.RightsClass.ABOVE)
    AgentToolRight.objects.filter(agent=call.agent_id).delete()

    page = decision_page("inbox", call, decider)

    marks = re.search(
        r'<ul class="reststroke-marks">(.*?)</ul>', page, re.DOTALL
    ).group(1)
    assert re.findall(r"<li>(.*?)</li>", marks) == [SENDS_OUT_MARK, ABOVE, OUTSIDE_LIST]


@pytest.mark.parametrize(
    ("name", "help_text"),
    [("inbox", "Définitif."), ("admin accept", ACCEPT_HELP)],
)
def test_the_accept_button_names_the_help_that_says_the_acceptance_stays(
    known, decider, admin_reader, name, help_text
):
    call = arrive()

    page = decision_page(name, call, reader_of(name, decider, admin_reader))

    assert 'aria-describedby="reststroke-accept-help"' in page
    assert 'id="reststroke-accept-help"' in page
    assert help_text in page


def refused_call(call, decider):
    decide(
        call,
        decider,
        Decision.Outcome.REFUSED,
        "No",
        fingerprint=call.compute_fingerprint(),
    )


def changed_call(call, decider):
    Call.objects.filter(pk=call.pk).update(justification="changed")


@pytest.mark.parametrize(
    ("name", "prepare"),
    [
        ("admin refuse", lambda call, decider: None),
        ("inbox", changed_call),
        ("inbox", refused_call),
    ],
    ids=["refuse page", "accept changed", "decided"],
)
def test_a_page_that_offers_no_accept_does_not_show_the_help(
    known, decider, admin_reader, name, prepare
):
    call = arrive()
    prepare(call, decider)

    page = decision_page(
        name, call, admin_reader if name == "admin refuse" else decider
    )

    assert ACCEPT_HELP not in page
    assert "reststroke-accept-help" not in page


def accepted_by_the_reader(call, decider):
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    decide(
        call,
        decider,
        Decision.Outcome.ACCEPTED,
        "",
        fingerprint=call.compute_fingerprint(),
    )


def deadline_passed(call, decider):
    Call.objects.filter(pk=call.pk).update(
        deadline=timezone.now() - timedelta(seconds=1)
    )


def no_deadline(call, decider):
    Call.objects.filter(pk=call.pk).update(deadline=None)


@pytest.mark.parametrize(
    ("prepare", "shown"),
    [
        (lambda call, decider: None, True),
        (accepted_by_the_reader, True),
        (deadline_passed, False),
        (no_deadline, False),
        (refused_call, False),
    ],
    ids=[
        "waiting",
        "already accepted by the reader",
        "deadline passed",
        "no deadline",
        "not waiting",
    ],
)
def test_the_sentence_on_the_deadline_shows_only_while_the_call_waits_for_it(
    known, decider, settings, prepare, shown
):
    settings.RESTSTROKE_DEADLINE_SECONDS = 3600
    call = arrive()
    prepare(call, decider)

    page = decision_page("inbox", call, decider)

    assert (DEADLINE_SENTENCE in page) is shown


@pytest.mark.parametrize(
    ("marked", "above", "labels"),
    [
        (True, False, [SENDS_OUT]),
        (False, True, [ABOVE]),
        (True, True, [SENDS_OUT, ABOVE]),
        (False, False, []),
    ],
    ids=["mark-only", "above-only", "both", "none"],
)
def test_a_row_of_the_list_shows_each_mark_as_its_own_mark(
    known, tool, decider, marked, above, labels
):
    Tool.objects.filter(pk=tool.pk).update(sends_data_out=marked)
    call = arrive()
    rights = Call.RightsClass.ABOVE if above else Call.RightsClass.WITHIN
    Call.objects.filter(pk=call.pk).update(rights_class=rights)

    page = client_of(decider).get(reverse("reststroke_inbox:list")).content.decode()

    assert page.count('<p class="reststroke-alert">') == len(labels)
    assert [label in page for label in (SENDS_OUT, ABOVE)] == [
        label in labels for label in (SENDS_OUT, ABOVE)
    ]
    if len(labels) == 2:
        assert page.index(SENDS_OUT) < page.index(ABOVE)


def test_calls_in_my_name_says_what_to_do_and_names_the_contact_group(known, tool):
    group = Group.objects.create(name="sup" + chr(0x202E) + "port")
    arrive()
    Agent.objects.update(contact=group)

    page = client_of(known).get(reverse("reststroke_inbox:mine")).content.decode()

    assert MINE_SENTENCE in page
    assert "<br>groupe de contact sup\\u202eport" in page
    assert chr(0x202E) not in page


def test_a_call_of_an_agent_with_no_contact_group_shows_no_label(known):
    arrive()

    page = client_of(known).get(reverse("reststroke_inbox:mine")).content.decode()

    assert MINE_SENTENCE in page
    assert "<br>groupe de contact" not in page


def test_calls_in_my_name_with_no_row_shows_no_sentence(decider):
    page = client_of(decider).get(reverse("reststroke_inbox:mine")).content.decode()

    assert MINE_SENTENCE not in page
