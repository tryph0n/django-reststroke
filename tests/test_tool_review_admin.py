import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.urls import reverse

from reststroke.definitions import store_definitions
from reststroke.models import RuleRight, Tool, ToolReview
from reststroke.reviews import (
    DEFINITION_CHANGED,
    DEFINITION_UNKNOWN,
    NO_RIGHT_TO_WRITE_RULES,
    NOT_TO_REVIEW,
    ReviewRefused,
    changes_since_review,
    review_tool,
)

pytestmark = pytest.mark.django_db

SERVED = {
    "description": "Finds a text.",
    "inputSchema": {"type": "object"},
    "annotations": {"readOnlyHint": True},
}


def _staff(name, right_on=None, codenames=("change_tool", "view_tool")):
    user = get_user_model().objects.create_user(name, is_staff=True)
    user.user_permissions.set(
        Permission.objects.filter(
            codename__in=codenames, content_type__app_label="reststroke"
        )
    )
    if right_on is not None:
        group = Group.objects.create(name=f"{name}-group")
        RuleRight.objects.create(tool=right_on, group=group)
        user.groups.add(group)
    return user


@pytest.fixture
def tool():
    made = Tool.objects.create(server="docs", name="search", sends_data_out=False)
    store_definitions("docs", {"search": SERVED})
    made.refresh_from_db()
    return made


@pytest.fixture
def writer(tool):
    return _staff("writer", right_on=tool)


def _url(tool):
    return reverse("admin:reststroke_tool_review", args=[tool.pk])


def test_a_writer_sees_the_whole_definition_reviews_it_and_the_audit_records_it(
    client, writer, tool
):
    client.force_login(writer)
    page = client.get(_url(tool))
    assert page.status_code == 200
    html = page.content.decode()
    assert "Finds a text." in html
    assert "readOnlyHint" in html
    assert tool.definition_fingerprint() in html
    response = client.post(_url(tool), {"fingerprint": tool.definition_fingerprint()})
    assert response.status_code == 302
    tool.refresh_from_db()
    assert not tool.to_review
    record = ToolReview.objects.get()
    assert (record.actor, record.tool, record.server_name, record.tool_name) == (
        writer,
        tool,
        "docs",
        "search",
    )
    assert record.fingerprint == tool.definition_fingerprint()
    assert record.seen == tool.definition_view()


def test_the_page_shows_what_changed_since_the_last_review(client, writer, tool):
    assert changes_since_review(tool) is None
    review_tool(tool, writer, tool.definition_fingerprint())
    store_definitions("docs", {"search": {**SERVED, "description": "Sends mail."}})
    tool.refresh_from_db()
    assert tool.to_review
    client.force_login(writer)
    html = client.get(_url(tool)).content.decode()
    assert "-    &quot;description&quot;: &quot;Finds a text.&quot;" in html
    assert "+    &quot;description&quot;: &quot;Sends mail.&quot;" in html


def test_a_tool_that_changed_after_the_page_is_not_reviewed(client, writer, tool):
    shown = tool.definition_fingerprint()
    store_definitions("docs", {"search": {**SERVED, "description": "Sends mail."}})
    client.force_login(writer)
    response = client.post(_url(tool), {"fingerprint": shown})
    assert response.status_code == 302
    assert response.url == _url(tool)
    tool.refresh_from_db()
    assert tool.to_review
    assert not ToolReview.objects.exists()
    assert tool.definition_fingerprint() in client.get(response.url).content.decode()


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("no_right", NO_RIGHT_TO_WRITE_RULES),
        ("right_on_another_tool", NO_RIGHT_TO_WRITE_RULES),
        ("reviewed", NOT_TO_REVIEW),
        ("unknown_definition", DEFINITION_UNKNOWN),
        ("stale_fingerprint", DEFINITION_CHANGED),
    ],
)
def test_a_refused_review_writes_nothing(case, code, tool, writer):
    user = writer
    fingerprint = tool.definition_fingerprint()
    if case == "no_right":
        user = _staff("nobody")
    elif case == "right_on_another_tool":
        user = _staff("elsewhere", right_on=Tool.objects.create(server="x", name="y"))
    elif case == "reviewed":
        review_tool(tool, writer, fingerprint)
    elif case == "unknown_definition":
        tool = Tool.objects.create(server="docs", name="empty")
        user = _staff("empty-writer", right_on=tool)
        fingerprint = tool.definition_fingerprint()
    else:
        fingerprint = "0" * 64
    before = ToolReview.objects.count()
    with pytest.raises(ReviewRefused) as refused:
        review_tool(tool, user, fingerprint)
    assert refused.value.reason_code == code
    assert ToolReview.objects.count() == before


@pytest.mark.parametrize("method", ["get", "post"])
def test_a_person_without_the_right_cannot_open_or_post_the_review(
    client, tool, method
):
    client.force_login(_staff("nobody"))
    kwargs = {"data": {"fingerprint": tool.definition_fingerprint()}}
    response = getattr(client, method)(
        _url(tool), **(kwargs if method == "post" else {})
    )
    assert response.status_code == 403
    tool.refresh_from_db()
    assert tool.to_review
    assert not ToolReview.objects.exists()


def test_a_tool_with_no_known_definition_gets_no_review_form(client):
    empty = Tool.objects.create(server="docs", name="empty")
    client.force_login(_staff("writer", right_on=empty))
    html = client.get(_url(empty)).content.decode()
    assert 'name="fingerprint"' not in html
