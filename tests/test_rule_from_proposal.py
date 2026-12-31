import pytest
from django.contrib.auth.models import Group, Permission
from django.urls import reverse
from proposal_calls import decided_call
from tools import allow_decisions, client_of, person, search_tool

from reststroke.models import Rule, RuleRight, RuleText, WaitingRuleText
from reststroke.rules.from_proposal import ProposalWrite, write_rule_from_proposal
from reststroke.rules.proposal_address import proposal_token
from reststroke.rules.proposals import read_proposals

pytestmark = pytest.mark.django_db

WRITE = "reststroke_inbox:write_proposed_rule"
TOOL_PAGE = "reststroke_inbox:follow_up_tool"
PROPOSAL = "reststroke_inbox:proposal"
EVERY_CALL = ("accept", "", "")
ON_TEXT = ("accept", "q", "a")


@pytest.fixture
def tool():
    return search_tool()


def writer(tool, name="writer", decide=True, write=True, add=True, level=0):
    user = person(name)
    if decide:
        allow_decisions(user, tool, level)
    if write:
        group = Group.objects.create(name=f"{name}-writers")
        RuleRight.objects.create(tool=tool, group=group)
        user.groups.add(group)
    if add:
        user.user_permissions.add(Permission.objects.get(codename="add_rule"))
    return user


def accepted_twice(tool, arguments=None):
    for minutes in (0, 10):
        decided_call(tool, arguments or {"q": "a"}, "accept", minutes=minutes)


def press(user, tool, effect="accept", argument="", value="", **options):
    data = {"effect": effect, "argument": argument, "value": value}
    return client_of(user).post(reverse(WRITE, args=[tool.pk]), data, **options)


@pytest.mark.parametrize(
    ("proposal", "effect"),
    [
        pytest.param(EVERY_CALL, "accept", id="every call"),
        pytest.param(ON_TEXT, "accept", id="one argument"),
        pytest.param(("refuse", "q", "a"), "refuse", id="refuse"),
    ],
)
def test_a_press_writes_one_rule_for_all_with_a_waiting_text_in_observation(
    tool, proposal, effect
):
    for minutes in (0, 10):
        decided_call(tool, {"q": "a"}, effect, minutes=minutes)
    user = writer(tool)

    result = write_rule_from_proposal(user, tool.pk, *proposal)

    rule = Rule.objects.get()
    waiting = rule.waiting
    assert result == ProposalWrite.WRITTEN
    assert (rule.tool, rule.person, rule.in_force) == (tool, None, None)
    assert (waiting.effect, waiting.argument, waiting.value) == proposal
    assert (waiting.author, waiting.comparison, waiting.mode) == (
        user,
        RuleText.Comparison.EXACT,
        RuleText.Mode.OBSERVATION,
    )
    assert (waiting.end_date, waiting.daily_budget, waiting.level) == (None, None, 0)


def test_the_page_answers_with_the_message_and_the_proposal_is_held_afterwards(
    tool, settings
):
    settings.LANGUAGE_CODE = "en"
    accepted_twice(tool)
    user = writer(tool)

    response = press(user, tool, argument="q", value="a", follow=True)

    assert response.redirect_chain == [(reverse(TOOL_PAGE, args=[tool.pk]), 302)]
    assert "waits for another person to activate it in the admin" in (
        response.content.decode()
    )
    assert [link.sentence for link in response.context["proposals"].links] == [
        "Accept docs/search, for all calls"
    ]
    assert WaitingRuleText.objects.count() == 1


def test_a_second_press_on_the_same_proposal_writes_nothing_and_says_so(tool, settings):
    settings.LANGUAGE_CODE = "en"
    accepted_twice(tool)
    user = writer(tool)
    press(user, tool, argument="q", value="a")

    response = press(user, tool, argument="q", value="a", follow=True)

    assert "no longer holds" in response.content.decode()
    assert Rule.objects.count() == 1


def test_nothing_is_written_when_the_proposal_no_longer_holds(tool):
    accepted_twice(tool)
    user = writer(tool)
    decided_call(tool, {"q": "a"}, "refuse", minutes=30)

    result = write_rule_from_proposal(user, tool.pk, *ON_TEXT)

    assert result == ProposalWrite.GONE
    assert not Rule.objects.exists()


def test_a_request_that_names_no_proposal_writes_nothing(tool):
    accepted_twice(tool)

    result = write_rule_from_proposal(writer(tool), tool.pk, "accept", "q", "b")

    assert result == ProposalWrite.GONE
    assert not Rule.objects.exists()


@pytest.mark.parametrize(
    "who",
    [
        pytest.param({"decide": False}, id="no right to decide"),
        pytest.param({"add": False}, id="no permission to add a rule"),
    ],
)
def test_a_person_who_lacks_a_right_or_the_permission_writes_nothing_and_gets_404(
    tool, who
):
    accepted_twice(tool)
    user = writer(tool, **who)

    response = press(user, tool, argument="q", value="a")
    result = write_rule_from_proposal(user, tool.pk, *ON_TEXT)

    assert response.status_code == 404
    assert result == ProposalWrite.FORBIDDEN
    assert not Rule.objects.exists()


def test_a_tool_that_does_not_exist_gets_404(tool):
    user = writer(tool)

    response = client_of(user).post(reverse(WRITE, args=[tool.pk + 1000]), {})

    assert response.status_code == 404


def test_a_request_that_is_not_a_post_writes_nothing(tool):
    accepted_twice(tool)
    user = writer(tool)

    response = client_of(user).get(
        reverse(WRITE, args=[tool.pk]),
        {"effect": "accept", "argument": "", "value": ""},
    )

    assert response.status_code == 405
    assert not Rule.objects.exists()


def test_a_right_that_covers_the_level_of_the_calls_read_writes_the_rule(tool):
    accepted_twice(tool)
    decided_call(tool, {"q": "z"}, "accept", minutes=30, level=2)

    result = write_rule_from_proposal(writer(tool, level=2), tool.pk, *EVERY_CALL)

    assert result == ProposalWrite.WRITTEN
    assert Rule.objects.count() == 1


def test_a_person_below_the_level_gets_the_same_answer_whatever_the_proposal_named(
    tool, settings
):
    settings.LANGUAGE_CODE = "en"
    accepted_twice(tool)
    decided_call(tool, {"q": "z"}, "accept", minutes=30, level=2)
    user = writer(tool)

    results = {
        write_rule_from_proposal(user, tool.pk, *named)
        for named in (ON_TEXT, ("accept", "q", "nobody"))
    }

    page = press(user, tool, argument="q", value="a", follow=True)

    assert results == {ProposalWrite.ABOVE}
    assert "above your sensitivity level, so no rule is written" in (
        page.content.decode()
    )
    assert not Rule.objects.exists()


def test_a_failure_in_the_write_leaves_neither_the_rule_nor_its_text(tool, monkeypatch):
    accepted_twice(tool)
    user = writer(tool)

    def fail(*args, **kwargs):
        raise RuntimeError("the text is not written")

    monkeypatch.setattr(WaitingRuleText, "save", fail)

    with pytest.raises(RuntimeError):
        write_rule_from_proposal(user, tool.pk, *EVERY_CALL)

    assert not Rule.objects.exists()


@pytest.mark.parametrize(
    ("add", "button"),
    [
        pytest.param(True, True, id="with the permission"),
        pytest.param(False, False, id="without the permission"),
    ],
)
def test_the_button_shows_only_to_a_person_who_may_write(tool, settings, add, button):
    settings.LANGUAGE_CODE = "en"
    accepted_twice(tool)
    user = writer(tool, add=add)

    [every] = [p for p in read_proposals(tool).proposals if not p.argument]
    url = reverse(PROPOSAL, args=[tool.pk, proposal_token(tool.pk, every)])

    response = client_of(user).get(url)

    html = response.content.decode()
    assert response.status_code == 200
    assert ("Write this rule" in html) is button
    assert "Accept docs/search, for all calls" in html
