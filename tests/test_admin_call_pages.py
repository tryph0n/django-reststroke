import re

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from tools import person, staff

from reststroke.models import Agent, AgentSession, AuditEntry, Call, Decision

pytestmark = pytest.mark.django_db

RAW = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]"
)


def make_call(n=1, **fields):
    agent = Agent.objects.create(name=f"agent-{n}")
    requester = person(f"requester-{n}")
    session = AgentSession.objects.create(
        agent=agent, reference=fields.pop("session_reference", f"session-{n}")
    )
    values = {
        "agent": agent,
        "requester": requester,
        "tool_name": f"tool-{n}",
        "server_name": f"server-{n}",
        "arguments": {"key": "value"},
        "session": session,
        "origin_reference": f"origin-{n}",
        "fingerprint": "f" * 64,
        **fields,
    }
    return Call.objects.create(**values)


def pages(call):
    return (
        reverse("admin:reststroke_call_changelist"),
        reverse("admin:reststroke_call_change", args=[call.pk]),
    )


@pytest.mark.parametrize(
    "field",
    [
        "server_name",
        "tool_name",
        "session_reference",
        "origin_reference",
        "requester_message",
        "justification",
        "evidence",
        "argument_key",
        "argument_value",
    ],
)
def test_a_hidden_character_of_the_call_shows_in_its_visible_form(admin_client, field):
    text = "a\u202eb"
    if field == "argument_key":
        fields = {"arguments": {text: "v"}}
    elif field == "argument_value":
        fields = {"arguments": {"key": text}}
    else:
        fields = {field: text}
    call = make_call(**fields)
    visible = "a\\u202eb"
    for url in pages(call):
        content = admin_client.get(url).content.decode()
        assert RAW.search(content) is None, url
        if field in ("server_name", "tool_name"):
            assert visible in content, url
        elif url == pages(call)[1]:
            assert visible in content


def test_the_title_and_the_breadcrumb_of_a_call_show_its_name_in_visible_form(
    admin_client,
):
    call = make_call(server_name="a\u202eb")
    name = "a\\u202eb/tool-1 #"
    change = pages(call)[1]
    page = admin_client.get(change).content.decode()
    assert f"<title>{name}" in page
    assert f'<li aria-current="page">{name}' in page


def test_the_page_of_a_call_groups_its_fields_then_shows_the_decisions(admin_client):
    call = make_call()
    Decision.objects.create(
        call=call,
        outcome=Decision.Outcome.REFUSED,
        decided_by=call.requester,
        reason="no",
    )
    response = admin_client.get(pages(call)[1])
    titles = [name for name, _ in response.context["adminform"].fieldsets]
    assert titles == [
        "Appel",
        "Demandeur et agent",
        "Textes envoyés par l’agent (non vérifiés)",
        "Arguments",
        "Heure et intégrité",
    ]
    inlines = [
        formset.opts.model for formset in response.context["inline_admin_formsets"]
    ]
    assert [model.__name__ for model in inlines] == ["Decision", "AuditEntry"]
    content = response.content.decode()
    positions = [
        content.index(f'fieldset-heading">{title}</h2>') for title in titles
    ] + [content.index("inline-group")]
    assert positions == sorted(positions)


def test_the_arguments_show_as_indented_json(admin_client):
    call = make_call(arguments={"b": [1, 2], "a": "é"})
    content = admin_client.get(pages(call)[1]).content.decode()
    assert (
        "<pre>{\n  &quot;a&quot;: &quot;é&quot;,\n  &quot;b&quot;: [\n    1," in content
    )


@pytest.mark.parametrize(
    "query",
    ["requester-1", "origin-1", "session-1", "tool-1", "server-1"],
)
def test_the_search_finds_a_call_by_each_of_its_five_fields(admin_client, query):
    call = make_call(1)
    make_call(2)
    found = admin_client.get(pages(call)[0], {"q": query}).context["cl"].result_list
    assert list(found) == [call]


def test_the_list_and_its_filters_hold_the_columns_of_the_ticket(admin_client):
    call = make_call(server_name="a\u202eb")
    make_call(2)
    Call.objects.filter(pk=call.pk).update(outcome=Call.Outcome.SUCCEEDED)
    response = admin_client.get(pages(call)[0])
    cl = response.context["cl"]
    assert cl.date_hierarchy == "created_at"
    assert [str(spec.title) for spec in cl.filter_specs] == [
        str(Call._meta.get_field(name).verbose_name)
        for name in ("status", "rights_class", "outcome", "agent", "server_name")
    ]
    filtered = admin_client.get(pages(call)[0], {"server": "a\u202eb"})
    assert list(filtered.context["cl"].result_list) == [call]
    other = admin_client.get(pages(call)[0], {"server": "other"})
    assert list(other.context["cl"].result_list) == []


def test_the_number_of_queries_of_the_list_does_not_grow_with_the_rows(admin_client):
    url = reverse("admin:reststroke_call_changelist")
    make_call(1)
    admin_client.get(url)
    counts = []
    for rows in (1, 5):
        for n in range(rows):
            make_call(100 * rows + n)
        with CaptureQueriesContext(connection) as queries:
            admin_client.get(url)
        counts.append(len(queries))
    assert counts[0] == counts[1]


def test_a_staff_person_with_change_call_only_sees_the_decisions_of_a_call(client):
    call = make_call()
    Decision.objects.create(
        call=call,
        outcome=Decision.Outcome.REFUSED,
        decided_by=call.requester,
        reason="a reason typed by a person",
    )
    client.force_login(staff("changer", ("change_call",)))

    response = client.get(pages(call)[1])

    assert response.status_code == 200
    assert "a reason typed by a person" in response.content.decode()


@pytest.mark.parametrize(
    "period",
    [
        {"created_at__year": "9999"},
        {"created_at__year": "9999", "created_at__month": "12"},
        {
            "created_at__year": "9999",
            "created_at__month": "12",
            "created_at__day": "31",
        },
        {"created_at__year": "99999999999999999999"},
    ],
    ids=["year", "month", "day", "year-too-large"],
)
def test_a_period_that_ends_after_the_year_9999_redirects_to_the_error_flag(
    admin_client, period
):
    make_call()

    response = admin_client.get(pages(make_call(2))[0], period)

    assert response.status_code == 302
    assert response["Location"].endswith("?e=1")


@pytest.mark.parametrize(
    "period",
    [
        {"created_at__year": "9998"},
        {"created_at__year": "9999", "created_at__month": "11"},
        {
            "created_at__year": "9999",
            "created_at__month": "12",
            "created_at__day": "30",
        },
    ],
    ids=["year", "month", "day"],
)
def test_a_period_that_ends_by_the_year_9999_gives_the_filtered_list(
    admin_client, period
):
    call = make_call()

    response = admin_client.get(pages(call)[0], period)

    assert response.status_code == 200
    assert list(response.context["cl"].result_list) == []


def test_the_breadcrumbs_of_the_call_page_load_the_sheet_that_styles_them(
    admin_client,
):
    call = make_call()

    content = admin_client.get(pages(call)[1]).content.decode()

    assert '<ol class="breadcrumbs reststroke-breadcrumbs">' in content
    assert re.search(r'<body class="[^"]*\breststroke-admin\b', content)
    assert 'href="/static/reststroke/reststroke.css"' in content


def test_the_number_of_queries_of_a_call_page_does_not_grow_with_its_rows(
    admin_client,
):
    call = make_call()
    url = pages(call)[1]
    admin_client.get(url)
    counts = []
    for rows in (1, 5):
        for n in range(rows):
            user = person(f"cell-{rows}-{n}")
            Decision.objects.create(
                call=call, outcome=Decision.Outcome.REFUSED, decided_by=user
            )
            AuditEntry.objects.create(
                call=call,
                new_status="refused",
                actor=user,
                person=user,
                requester=user,
            )
        with CaptureQueriesContext(connection) as queries:
            admin_client.get(url)
        counts.append(len(queries))
    assert counts[0] == counts[1]


def test_the_page_of_a_call_shows_a_hidden_character_of_a_reason_as_an_escape(
    admin_client,
):
    call = make_call()
    Decision.objects.create(
        call=call,
        outcome=Decision.Outcome.REFUSED,
        decided_by=call.requester,
        reason="fine\u202eevil",
    )

    content = admin_client.get(pages(call)[1]).content.decode()

    assert "fine\\u202eevil" in content
    assert "\u202e" not in content


def test_the_history_button_of_a_call_leads_to_its_decisions_and_its_audit_entries(
    admin_client,
):
    call = make_call()
    Decision.objects.create(
        call=call,
        outcome=Decision.Outcome.REFUSED,
        decided_by=call.requester,
        reason="the decision reason",
    )
    AuditEntry.objects.create(
        call=call,
        new_status="refused",
        actor=call.requester,
        person=call.requester,
        requester=call.requester,
        reason_code="the_audit_code",
    )
    history = reverse("admin:reststroke_call_history", args=[call.pk])

    response = admin_client.get(history, follow=True)

    assert response.redirect_chain == [(pages(call)[1] + "#decisions-group", 302)]
    content = response.content.decode()
    assert 'id="decisions-group"' in content
    assert "the decision reason" in content
    assert 'id="audit_entries-group"' in content
    assert "the_audit_code" in content


def test_a_person_who_may_not_view_the_audit_entries_reaches_the_decisions_only(
    client,
):
    call = make_call()
    Decision.objects.create(
        call=call,
        outcome=Decision.Outcome.REFUSED,
        decided_by=call.requester,
        reason="the decision reason",
    )
    client.force_login(staff("viewer", ("view_call",)))

    response = client.get(
        reverse("admin:reststroke_call_history", args=[call.pk]), follow=True
    )

    content = response.content.decode()
    assert "the decision reason" in content
    assert 'id="audit_entries-group"' not in content


def test_a_person_without_the_view_permission_gets_no_redirect_to_the_call(client):
    call = make_call()
    client.force_login(staff("nobody", ()))

    response = client.get(reverse("admin:reststroke_call_history", args=[call.pk]))

    assert response.status_code == 403
