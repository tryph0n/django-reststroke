import re

import pytest
from django.contrib.auth.models import Group, Permission
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from proposal_calls import decided_call, known
from tools import (
    allow_decisions,
    client_of,
    person,
    reviewed_tool,
    search_tool,
    superuser,
)

from reststroke.models import RuleRight
from reststroke.pages.inbox import ROWS_PER_PAGE
from reststroke.pages.proposal_page import CALLS_SHOWN
from reststroke.pages.text_parts import text_of
from reststroke.rules.proposal_address import find_proposal, proposal_token
from reststroke.rules.proposals import read_proposals

pytestmark = pytest.mark.django_db

OLD_LIST = "reststroke_inbox:tool_proposals"
TOOL_PAGE = "reststroke_inbox:follow_up_tool"
PROPOSAL = "reststroke_inbox:proposal"


@pytest.fixture
def tool():
    return search_tool()


def reader(tool, name="reader", decide=True, write=True, level=0, add=False):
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


def decide_twice(tool, effect, arguments, level=0):
    for minutes in (0, 10):
        decided_call(tool, arguments, effect, minutes=minutes, level=level)


def address(tool, effect, argument="", value=""):
    """Return the address of the proposal of ``tool`` that has this effect, argument and text."""
    [proposal] = [
        p
        for p in read_proposals(tool).proposals
        if (p.effect, p.argument, p.value) == (effect, argument, value)
    ]
    return reverse(PROPOSAL, args=[tool.pk, proposal_token(tool.pk, proposal)])


def without_token(response):
    """Return the page without its CSRF token, which differs at each load."""
    return re.sub(
        r'name="csrfmiddlewaretoken" value="[^"]*"', "", response.content.decode()
    )


def words_of(response):
    """Return the page without the marks around the names and the values."""
    return re.sub(r"</?code>", "", response.content.decode())


def page_of(user, url):
    return client_of(user).get(url)


KINDS = [
    pytest.param(
        "accept",
        "q",
        "été",
        "Accept docs/search when q is exactly été",
        "Accept the calls whose q has exactly this value, whatever the other values",
        "Accepter docs/search quand q est exactement été",
        "Accepter les appels dont q a exactement cette valeur, "
        "quelles que soient les autres valeurs",
        id="accept a value",
    ),
    pytest.param(
        "accept",
        "",
        "",
        "Accept docs/search, for all calls",
        "Accept every call to this tool, whatever its values",
        "Accepter docs/search, pour tous les appels",
        "Accepter tout appel à cet outil, quelles que soient ses valeurs",
        id="accept every call",
    ),
    pytest.param(
        "refuse",
        "q",
        "été",
        "Refuse docs/search when q is exactly été",
        "Refuse the calls whose q has exactly this value",
        "Refuser docs/search quand q est exactement été",
        "Refuser les appels dont q a exactement cette valeur",
        id="refuse a value",
    ),
    pytest.param(
        "refuse",
        "",
        "",
        "Refuse docs/search, for all calls",
        "Refuse every call to this tool",
        "Refuser docs/search, pour tous les appels",
        "Refuser tout appel à cet outil",
        id="refuse every call",
    ),
]


@pytest.mark.parametrize(
    ("effect", "argument", "value", "rule_en", "does_en", "rule_fr", "does_fr"), KINDS
)
@pytest.mark.parametrize("language", ["en", "fr"])
def test_each_kind_has_its_sentence_and_its_effect_in_both_languages(
    tool,
    settings,
    language,
    effect,
    argument,
    value,
    rule_en,
    does_en,
    rule_fr,
    does_fr,
):
    settings.LANGUAGE_CODE = language
    decide_twice(tool, effect, {"q": "été"})

    page = page_of(reader(tool), address(tool, effect, argument, value))
    html = words_of(page)

    rule, does = (rule_en, does_en) if language == "en" else (rule_fr, does_fr)
    assert page.status_code == 200
    assert f"<h1>{rule}</h1>" in html
    assert does in html


@pytest.mark.parametrize(
    ("effect", "argument", "value", "expected"),
    [
        pytest.param(
            "accept",
            "q",
            "a",
            "Nobody would read these calls any more.",
            id="accept a value",
        ),
        pytest.param(
            "accept",
            "",
            "",
            "Nobody would read these calls any more. A rule with a limit lets less through.",
            id="accept every call",
        ),
        pytest.param(
            "refuse",
            "q",
            "a",
            "Any other value goes by the other rules.",
            id="refuse a value",
        ),
        pytest.param(
            "refuse",
            "",
            "",
            "Every new call would be refused: a rule that refuses comes before all the others.",
            id="refuse every call",
        ),
    ],
)
def test_each_kind_says_what_stays_under_its_effect(
    tool, settings, effect, argument, value, expected
):
    settings.LANGUAGE_CODE = "en"
    decide_twice(tool, effect, {"q": "a"})

    html = page_of(
        reader(tool), address(tool, effect, argument, value)
    ).content.decode()

    assert f"<p>{expected}</p>" in html


@pytest.mark.parametrize(
    ("calls", "expected"),
    [
        pytest.param(
            [{"q": "a", "lang": "fr"}, {"q": "a", "lang": "en"}],
            "Across these 2 calls, lang changed from call to call: "
            "the rule would not look at it.",
            id="one name",
        ),
        pytest.param(
            [{"q": "a", "lang": "fr", "page": 1}, {"q": "a", "page": 2}],
            "Across these 2 calls, lang, page changed from call to call: "
            "the rule would not look at them.",
            id="a name that one call lacks, and two names",
        ),
        pytest.param(
            [{"q": "a", "lang": "fr"}, {"q": "a", "lang": "fr"}],
            "Across these 2 calls, the other values were always the same. "
            "The rule would also let different values through.",
            id="none differed",
        ),
        pytest.param([{"q": "a"}, {"q": "a"}], None, id="no other argument"),
    ],
)
def test_to_accept_a_value_the_page_says_what_the_other_arguments_did(
    tool, settings, calls, expected
):
    settings.LANGUAGE_CODE = "en"
    for minutes, arguments in enumerate(calls):
        decided_call(tool, arguments, "accept", minutes=minutes * 10)

    html = words_of(page_of(reader(tool), address(tool, "accept", "q", "a")))

    assert html.count("Across these") == (expected is not None)
    if expected is not None:
        assert f"<p>{expected}</p>" in html


def test_the_other_kinds_never_speak_of_the_other_arguments(tool, settings):
    settings.LANGUAGE_CODE = "en"
    decide_twice(tool, "refuse", {"q": "a", "lang": "fr"})
    user = reader(tool)

    pages = [
        page_of(user, address(tool, "refuse", *proposed)).content.decode()
        for proposed in (("q", "a"), ("", ""))
    ]

    assert [page.count("Across these") for page in pages] == [0, 0]


def test_a_hidden_character_of_a_name_shows_as_an_escape(tool, settings):
    settings.LANGUAGE_CODE = "en"
    decided_call(tool, {"q": "a", "x\u200bz": "one"}, "accept", minutes=0)
    decided_call(tool, {"q": "a", "x\u200bz": "two"}, "accept", minutes=10)

    html = words_of(page_of(reader(tool), address(tool, "accept", "q", "a")))

    assert (
        'x<span class="reststroke-escape">\\u200b</span>z changed from call to call'
        in html
    )
    assert "\u200b" not in html


def test_the_page_lists_the_newest_calls_with_the_total(tool, settings):
    settings.LANGUAGE_CODE = "en"
    calls = []
    for minutes in range(CALLS_SHOWN + 3):
        calls.append(decided_call(tool, {"q": "a"}, "refuse", minutes=minutes * 10))

    page = page_of(reader(tool), address(tool, "refuse", "q", "a"))
    html = page.content.decode()

    assert f"From {CALLS_SHOWN + 3} calls refused by persons" in html
    assert f"The {CALLS_SHOWN} newest of {CALLS_SHOWN + 3}." in html
    assert f'href="{reverse("reststroke_inbox:decision", args=[calls[-1].pk])}"' in html
    assert (
        f'href="{reverse("reststroke_inbox:decision", args=[calls[0].pk])}"' not in html
    )


def test_the_page_names_no_requester_and_no_person_who_decided(tool):
    for minutes in (0, 10):
        decided_call(
            tool,
            {"q": "a"},
            "accept",
            by=known("alice-decider"),
            minutes=minutes,
            requester=known("bob-requester"),
        )

    html = page_of(reader(tool), address(tool, "accept", "q", "a")).content.decode()

    assert "alice-decider" not in html
    assert "bob-requester" not in html


def test_the_address_holds_no_part_of_the_proposal_and_two_proposals_never_share_one(
    tool,
):
    # Field by field, "a" + "bc" and "ab" + "c" glue to the same text.
    decide_twice(tool, "refuse", {"a": "bc", "ab": "c", "name": "secret-value"})
    proposals = read_proposals(tool).proposals
    urls = [
        reverse(PROPOSAL, args=[tool.pk, proposal_token(tool.pk, proposal)])
        for proposal in proposals
    ]

    assert len(urls) == len(set(urls)) == 4
    assert not [
        url
        for url in urls
        if any(word in url for word in ("secret-value", "name", "refuse"))
    ]
    assert proposal_token(tool.pk, proposals[0]) == proposal_token(
        tool.pk, read_proposals(tool).proposals[0]
    )


def test_the_token_depends_on_the_tool_and_a_token_of_another_tool_finds_nothing(tool):
    other = reviewed_tool(server="docs", name="other", arguments=tool.arguments)
    for each in (tool, other):
        decide_twice(each, "refuse", {"q": "a"})
    [mine] = [p for p in read_proposals(tool).proposals if p.argument == "q"]
    [theirs] = [p for p in read_proposals(other).proposals if p.argument == "q"]

    assert proposal_token(tool.pk, mine) != proposal_token(other.pk, theirs)
    assert (
        find_proposal(other.pk, proposal_token(tool.pk, mine), read_proposals(other))
        is None
    )


def test_a_token_that_names_no_proposal_gives_the_page_gone_with_the_link_to_the_tool(
    tool, settings
):
    settings.LANGUAGE_CODE = "en"
    decide_twice(tool, "refuse", {"q": "a"})
    url = reverse(PROPOSAL, args=[tool.pk, "0" * 64])

    page = page_of(reader(tool), url)

    assert page.status_code == 404
    assert "This proposal is gone" in page.content.decode()
    assert f'href="{reverse(TOOL_PAGE, args=[tool.pk])}"' in page.content.decode()


def test_a_proposal_that_a_rule_now_holds_is_gone(tool, settings):
    settings.LANGUAGE_CODE = "en"
    decide_twice(tool, "refuse", {"q": "a"})
    url = address(tool, "refuse", "q", "a")
    user = reader(tool, add=True)
    client_of(user).post(
        reverse(
            "reststroke_inbox:write_proposed_rule", args=[tool.pk, url.split("/")[-2]]
        )
    )

    assert page_of(user, url).status_code == 404


def test_only_a_person_with_both_rights_opens_the_page(tool):
    decide_twice(tool, "refuse", {"q": "a"})
    url = address(tool, "refuse", "q", "a")
    other = reviewed_tool(server="docs", name="other", arguments=tool.arguments)
    users = {
        "both": reader(tool, "both"),
        "decide": reader(tool, "decide-only", write=False),
        "write": reader(tool, "write-only", decide=False),
        "none": reader(tool, "none", decide=False, write=False),
    }

    statuses = {name: page_of(user, url).status_code for name, user in users.items()}
    missing = page_of(
        users["both"], reverse(PROPOSAL, args=[other.pk + 1000, "0" * 64])
    )

    assert statuses == {"both": 200, "decide": 404, "write": 404, "none": 404}
    assert missing.status_code == 404


def test_a_person_with_one_right_gets_the_same_page_for_a_real_and_an_invented_token(
    tool,
):
    decide_twice(tool, "refuse", {"q": "a"})
    real = address(tool, "refuse", "q", "a")
    invented = reverse(PROPOSAL, args=[tool.pk, "f" * 64])
    user = reader(tool, write=False)

    answers = [page_of(user, url) for url in (real, invented)]

    assert [a.status_code for a in answers] == [404, 404]
    assert without_token(answers[0]) == without_token(answers[1])


@pytest.mark.parametrize(
    ("make_reader", "shown"),
    [
        pytest.param(lambda tool: reader(tool), False, id="right of level 0"),
        pytest.param(lambda tool: reader(tool, level=2), True, id="right of level 2"),
        pytest.param(lambda tool: superuser("root"), True, id="superuser"),
    ],
)
def test_a_reader_below_the_level_of_a_call_read_gets_one_sentence_whatever_the_token(
    tool, settings, make_reader, shown
):
    settings.LANGUAGE_CODE = "en"
    decide_twice(tool, "refuse", {"q": "X"})
    decided_call(tool, {"q": "X"}, "refuse", minutes=20, level=2)
    real = address(tool, "refuse", "q", "X")
    invented = reverse(PROPOSAL, args=[tool.pk, "e" * 64])
    user = make_reader(tool)

    answers = [page_of(user, url) for url in (real, invented)]

    html = words_of(answers[0])
    assert [a.status_code for a in answers] == [200, 200 if not shown else 404]
    assert ("above your sensitivity level" in html) is not shown
    assert ("Refuse docs/search when q is exactly X" in html) is shown
    if not shown:
        assert [without_token(a) for a in answers] == [without_token(answers[0])] * 2


def test_the_page_of_a_tool_links_each_proposal_by_its_sentence_with_no_value_in_the_link(
    tool, settings
):
    settings.LANGUAGE_CODE = "en"
    decide_twice(tool, "refuse", {"q": "secret-value"})
    user = reader(tool)

    page = client_of(user).get(reverse(TOOL_PAGE, args=[tool.pk]))

    links = page.context["proposals"].links
    assert [text_of(link.sentence) for link in links] == [
        "Refuse docs/search, for all calls",
        "Refuse docs/search when q is exactly secret-value",
    ]
    assert [link.url for link in links] == [
        address(tool, "refuse"),
        address(tool, "refuse", "q", "secret-value"),
    ]
    assert not [link for link in links if "secret-value" in link.url]
    assert "A rule is proposed" not in page.content.decode()
    assert "2 rules are proposed from past decisions." in page.content.decode()


@pytest.mark.parametrize(
    ("effect", "source"),
    [
        ("accept", "D’après 2 appels acceptés par des personnes"),
        ("refuse", "D’après 2 appels refusés par des personnes"),
    ],
)
def test_the_french_sentences_with_a_count_agree_with_it(
    tool, settings, effect, source
):
    settings.LANGUAGE_CODE = "fr"
    decide_twice(tool, effect, {"q": "a"})
    client = client_of(reader(tool))

    listed = client.get(reverse(TOOL_PAGE, args=[tool.pk])).content.decode()
    page = client.get(address(tool, effect)).content.decode()

    assert "2 règles sont proposées d’après les décisions passées." in listed
    assert source in page


def test_the_proposals_beyond_the_first_page_have_a_page_of_their_own(tool):
    decide_twice(tool, "refuse", {f"k{i}": "v" for i in range(ROWS_PER_PAGE + 1)})
    client = client_of(reader(tool))
    url = reverse(TOOL_PAGE, args=[tool.pk])

    first = client.get(url)
    second = client.get(url, {"proposals_page": 2})

    on_first = first.context["proposals"].links
    on_second = second.context["proposals"].links
    assert (len(on_first), len(on_second)) == (ROWS_PER_PAGE, 2)
    assert len({link.url for link in on_first + on_second}) == ROWS_PER_PAGE + 2
    assert first.context["query"] == ""
    assert second.context["query"] == "proposals_page=2"


def test_the_pages_of_proposals_and_of_calls_keep_each_other(tool):
    decide_twice(tool, "refuse", {f"k{i}": "v" for i in range(ROWS_PER_PAGE + 1)})
    for minutes in range(20, 20 + ROWS_PER_PAGE):
        decided_call(tool, {"other": "x"}, "refuse", minutes=minutes)
    client = client_of(reader(tool))

    page = client.get(reverse(TOOL_PAGE, args=[tool.pk]), {"page": 2})

    html = page.content.decode()
    assert page.context["page"].number == 2
    assert 'href="?page=2&amp;proposals_page=2"' in html
    other = client.get(
        reverse(TOOL_PAGE, args=[tool.pk]), {"proposals_page": 2, "page": 1}
    ).content.decode()
    assert 'href="?proposals_page=2&amp;page=2"' in other


@pytest.mark.parametrize(
    ("make_reader", "high_call", "linked"),
    [
        pytest.param(lambda tool: reader(tool), False, True, id="both rights"),
        pytest.param(
            lambda tool: reader(tool, write=False), False, False, id="decide only"
        ),
        pytest.param(
            lambda tool: reader(tool, decide=False), False, False, id="write only"
        ),
        pytest.param(lambda tool: reader(tool), True, False, id="level too low"),
        pytest.param(lambda tool: reader(tool, level=2), True, True, id="level covers"),
    ],
)
def test_the_page_of_a_tool_links_the_proposals_only_to_a_person_who_may_read_them(
    tool, make_reader, high_call, linked
):
    decide_twice(tool, "refuse", {"q": "a"})
    if high_call:
        decided_call(tool, {"q": "a"}, "refuse", minutes=20, level=2)

    page = client_of(make_reader(tool)).get(reverse(TOOL_PAGE, args=[tool.pk]))

    assert page.status_code == 200
    assert (page.context["proposals"] is not None) is linked


def test_the_page_of_a_tool_with_no_proposal_links_nothing(tool):
    page = client_of(reader(tool)).get(reverse(TOOL_PAGE, args=[tool.pk]))

    assert page.context["proposals"] is None


def test_the_old_list_leads_to_the_page_of_the_tool_and_keeps_nothing_of_a_value(tool):
    decide_twice(tool, "refuse", {"q": "secret-value"})

    response = client_of(reader(tool)).get(
        reverse(OLD_LIST, args=[tool.pk]) + "?page=2&value=secret-value"
    )

    assert response.status_code == 301
    assert response["Location"] == reverse(TOOL_PAGE, args=[tool.pk])


def test_the_queries_of_the_page_do_not_grow_with_the_number_of_calls(tool):
    user = reader(tool)

    def count():
        client = client_of(user)
        with CaptureQueriesContext(connection) as queries:
            client.get(address(tool, "refuse", "q", "a"))
        return len(queries)

    decide_twice(tool, "refuse", {"q": "a"})
    one = count()
    for minutes in range(2, CALLS_SHOWN + 5):
        decided_call(tool, {"q": "a"}, "refuse", minutes=minutes * 10)

    assert count() == one
