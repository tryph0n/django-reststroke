import pytest
from django.urls import reverse
from inbox_helpers import arrive, url
from requesters import make_known
from tools import client_of, person, search_tool

from reststroke.calls.decisions import decide
from reststroke.models import Agent, Decision

pytestmark = pytest.mark.django_db


def page_of(reader, name, *args):
    response = client_of(reader).get(reverse(name, args=args))
    assert response.status_code == 200
    return response.content.decode()


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        pytest.param("a\u202eb", "a\\u202eb", id="bidi-control"),
        pytest.param("a\u200bb", "a\\u200bb", id="zero-width-format"),
        pytest.param("José", "José", id="accented-letter"),
    ],
)
def test_each_inbox_page_shows_the_agent_and_user_names_in_their_visible_form(
    text, shown, settings
):
    settings.LANGUAGE_CODE = "en"
    tool = search_tool()
    requester = make_known(tool, call_right=False)
    decider = person("decider", tool)
    first = arrive()
    second = arrive()
    other = person(f"other {text}", tool)
    Agent.objects.update(name=f"agent {text}")
    setattr(requester, requester.USERNAME_FIELD, f"requester {text}")
    requester.save()
    pages = {
        "list": page_of(decider, "reststroke_inbox:list"),
        "decision": client_of(decider).get(url("decision", first)).content.decode(),
    }
    decide(
        first,
        decider,
        Decision.Outcome.ACCEPTED,
        "",
        fingerprint=first.compute_fingerprint(),
    )
    decide(
        second,
        other,
        Decision.Outcome.ACCEPTED,
        "",
        fingerprint=second.compute_fingerprint(),
    )
    pages["decided"] = page_of(decider, "reststroke_inbox:follow_up_view", "decided")
    pages["mine"] = page_of(requester, "reststroke_inbox:follow_up_view", "mine")

    expected = {
        "list": [f">named by agent {shown}</span>", f">requester {shown} <span"],
        "decision": [f"Agent agent {shown} · requester requester {shown} ("],
        "decided": [f">requester {shown} <span"],
        "mine": [f"passed on by agent {shown},", f"by other {shown}<"],
    }
    for name, page in pages.items():
        for fragment in expected[name]:
            assert fragment in page, name
        assert text == shown or text not in page, name
    assert f"Signed in: requester {shown}" in pages["mine"]
