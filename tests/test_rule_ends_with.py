import pytest
from arrival_requests import arrival_answer
from django.core.exceptions import ValidationError
from django.test import Client
from django.urls import reverse
from django.utils.translation import gettext
from requesters import make_known
from rules import (
    check_waiting_text,
    rule_form,
    rule_in_force,
    rule_text,
    text_in_force,
    two_authors,
    waiting_text,
)
from tools import reviewed_tool

from reststroke.models import Call, Rule
from reststroke.models.rules import is_plain_text

pytestmark = pytest.mark.django_db

REFUSE = Rule.Effect.REFUSE
ENDS_WITH = Rule.Comparison.ENDS_WITH
ALLOWED = "@company.example\n@partner.example"
FAILED = "rule_evaluation_failed"
LABEL = str(ENDS_WITH.label)


@pytest.fixture
def mail():
    return reviewed_tool(
        server="mail",
        name="send",
        sends_data_out=True,
        arguments={"to": {"type": "any", "required": False}},
    )


@pytest.fixture
def known(mail):
    make_known(mail)


def send(gate, **arguments):
    answer = arrival_answer(gate, server="mail", tool="send", arguments=arguments)
    return answer["answer"], Call.objects.get(pk=answer["call"]).audit_entries.get()


@pytest.mark.parametrize(
    ("arguments", "answer", "reason_code"),
    [
        pytest.param({"to": "x@outside.example"}, "no", "", id="outside"),
        pytest.param({"to": "y@company.example"}, "pending", "", id="company"),
        pytest.param({"to": "z@partner.example"}, "pending", "", id="partner"),
        pytest.param({}, "pending", "", id="absent"),
        pytest.param({"to": 12}, "pending", FAILED, id="number"),
        pytest.param({"to": ["y@company.example"]}, "pending", FAILED, id="list"),
        pytest.param(
            {"to": "x@outside.example, y@company.example"},
            "pending",
            "",
            id="case 1: a list of addresses that ends with an allowed text",
        ),
        pytest.param(
            {"to": "x@evilcompany.example"},
            "no",
            "",
            id="case 2: a longer domain than the allowed one",
        ),
        pytest.param(
            {"to": "x@COMPANY.EXAMPLE"},
            "pending",
            "",
            id="case 3: the case of the domain",
        ),
        pytest.param(
            {"to": "Name <x@outside.example>"},
            "no",
            "",
            id="case 4: a display name, outside",
        ),
        pytest.param(
            {"to": "Name <y@company.example>"},
            "no",
            "",
            id="case 4: a display name, inside, refused too",
        ),
    ],
)
def test_a_refuse_rule_on_what_is_not_an_allowed_address_never_lets_a_call_pass(
    gate, known, mail, arguments, answer, reason_code
):
    rule = rule_in_force(
        mail, REFUSE, "to", comparison=ENDS_WITH, negated=True, texts=ALLOWED
    )

    got, entry = send(gate, **arguments)

    assert got == answer
    assert entry.reason_code == reason_code
    if answer == "no" or reason_code:
        assert entry.rule == str(rule.pk)
    else:
        assert not entry.rule


@pytest.mark.parametrize(
    ("texts", "to", "answer"),
    [
        pytest.param("@outside.example", "x@outside.example", "no", id="ends"),
        pytest.param(
            "@outside.example", "X@OUTSIDE.Example", "no", id="case of the value"
        ),
        pytest.param(
            "@OUTSIDE.EXAMPLE", "x@outside.example", "no", id="case of the text"
        ),
        pytest.param("@outside.example", "y@company.example", "pending", id="goes on"),
        pytest.param(
            "@\u00e9t\u00e9.example",
            "x@\u00c9T\u00c9.example",
            "pending",
            id="only ASCII letters change case",
        ),
    ],
)
def test_a_refuse_rule_on_a_deny_list_refuses_the_addresses_that_end_with_a_text(
    gate, known, mail, texts, to, answer
):
    rule_in_force(mail, REFUSE, "to", comparison=ENDS_WITH, texts=texts)

    assert send(gate, to=to)[0] == answer


@pytest.mark.parametrize(
    ("effect", "text", "field"),
    [
        pytest.param("accept", {"argument": "to", "texts": "@a.example"}, "effect"),
        pytest.param("refuse", {"texts": "@a.example"}, "argument"),
        pytest.param("refuse", {"argument": "to"}, "texts"),
        pytest.param("refuse", {"argument": "to", "texts": "@a\n\n@b"}, "texts"),
        pytest.param("refuse", {"argument": "to", "texts": "@a\n"}, "texts"),
        pytest.param("refuse", {"argument": "to", "texts": "@a "}, "texts"),
        pytest.param("refuse", {"argument": "to", "texts": "@a\n @b"}, "texts"),
        pytest.param("refuse", {"argument": "to", "texts": "@a\n \n@b"}, "texts"),
        pytest.param("refuse", {"argument": "to", "texts": "@a\u200b"}, "texts"),
        pytest.param("refuse", {"argument": "to", "texts": "@a\u3164"}, "texts"),
        pytest.param(
            "refuse", {"argument": "to", "texts": "@a", "value": "x"}, "value"
        ),
    ],
)
def test_a_rule_of_the_ends_with_type_that_is_not_complete_is_refused(
    mail, effect, text, field
):
    mail.sends_data_out = False
    with pytest.raises(ValidationError) as error:
        check_waiting_text(mail, effect, comparison=ENDS_WITH, **text)

    assert set(error.value.message_dict) == {field}


@pytest.mark.parametrize(
    ("text", "field"),
    [
        pytest.param({"texts": "@a.example"}, "texts"),
        pytest.param({"negated": True}, "negated"),
    ],
)
def test_the_exact_type_takes_neither_texts_nor_the_does_not_choice(mail, text, field):
    with pytest.raises(ValidationError) as error:
        check_waiting_text(mail, "refuse", argument="to", value="x", **text)

    assert set(error.value.message_dict) == {field}


def test_the_type_the_choice_and_the_texts_go_through_the_form_the_pages_and_the_activation(
    mail,
):
    author, second = two_authors()
    client = Client()
    client.force_login(author)
    form = rule_form(
        mail,
        "refuse",
        "to",
        comparison="ends_with",
        negated=True,
        texts="@company.example\r@partner.example",
    )
    client.post(reverse("admin:reststroke_rule_add"), form)
    rule = Rule.objects.get()

    page = client.get(reverse("admin:reststroke_rule_activate", args=[rule.pk]))
    waiting = waiting_text(rule)
    browser = {name: "" if value is None else value for name, value in waiting.items()}
    browser["texts"] = browser["texts"].replace("\n", "\r\n")
    sent = Client()
    sent.force_login(second)
    response = sent.post(
        reverse("admin:reststroke_rule_activate", args=[rule.pk]), browser
    )

    assert response.status_code == 302
    assert waiting["texts"] == "@company.example\n@partner.example"
    assert f"<td>{gettext('Yes')}</td>" in page.content.decode()
    assert LABEL in page.content.decode()
    assert b"@partner.example" in page.content
    assert text_in_force(rule) == rule_text(
        REFUSE,
        "to",
        comparison=ENDS_WITH,
        negated=True,
        texts="@company.example\n@partner.example",
    )
    for name in ("rule_changelist", "ruleversion_changelist"):
        listing = client.get(reverse(f"admin:reststroke_{name}"))
        assert b"@partner.example" in listing.content
        assert LABEL in listing.content.decode()


@pytest.mark.parametrize(
    ("text", "plain"),
    [
        pytest.param("", True, id="empty"),
        pytest.param("@société example", True, id="accent-and-inner-space"),
        pytest.param(" a", False, id="starts-with-space"),
        pytest.param("a\u200b", False, id="zero-width-space"),
        pytest.param("a\u3164b", False, id="hangul-filler-a-letter"),
        pytest.param("@a\u2800", False, id="braille-blank-at-the-end"),
        pytest.param("a\ufe0f", False, id="variation-selector-a-mark"),
        pytest.param("a\u034f", False, id="grapheme-joiner-a-mark"),
    ],
)
def test_a_text_is_plain_when_a_person_can_read_it_whole(text, plain):
    assert is_plain_text(text) is plain
