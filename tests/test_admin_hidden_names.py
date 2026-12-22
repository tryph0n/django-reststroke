"""Each page of the admin shows a hidden character of a name as a visible escape (#302)."""

import re
from itertools import chain

import pytest
from django.contrib import admin
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from rules import propose, rule_in_force, waiting_rule
from tools import person, search_tool, staff

from reststroke.models import (
    Agent,
    AgentSession,
    AgentStateEntry,
    AgentToolRight,
    AuditEntry,
    Call,
    CallRight,
    Decision,
    DecisionRight,
    DecisionRightEntry,
    GroupMembershipEntry,
    NotificationChoice,
    OwnCallRight,
    PersonStatusEntry,
    Rule,
    RuleActivation,
    RuleRemoval,
    RuleRight,
    RuleVersion,
    TeamManager,
    TeamManagerEntry,
    Tool,
    ToolApprovalsEntry,
    ToolMarkEntry,
    ToolReview,
)

pytestmark = pytest.mark.django_db

RAW = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]"
)
HIDDEN = [
    pytest.param("\x01", "\\u0001", id="control"),
    pytest.param("\u200b", "\\u200b", id="format"),
    pytest.param("\u202e", "\\u202e", id="bidi"),
]


def named_rows(text):
    """Create a row of each model of the admin, each name of it being ``text``.

    Return the rows as a dict by model.
    """
    user = person(text)
    group = Group.objects.create(name=text)
    tool = Tool(server=text, name=text, arguments=search_tool().arguments)
    tool.reviewed_fingerprint = tool.definition_fingerprint()
    tool.save()
    agent = Agent.objects.create(name=text, purpose="x")
    agent.requesters.add(user)
    session = AgentSession.objects.create(agent=agent, reference=text)
    call = Call.objects.create(
        agent=agent,
        requester=user,
        tool=tool,
        tool_name=text,
        server_name=text,
        session=session,
        origin_reference=text,
        fingerprint="f" * 64,
    )
    decision = Decision.objects.create(
        call=call, outcome="refused", decided_by=user, reason="no"
    )
    audit = AuditEntry.objects.create(
        call=call,
        new_status="pending",
        old_status="pending",
        actor=user,
        person=user,
    )
    rule = rule_in_force(tool)
    rule.person = user
    rule.save(update_fields=["person"])
    waiting = waiting_rule(tool, author=user)
    names = {"server_name": text, "tool_name": text}
    rows = {
        Agent: agent,
        AgentSession: session,
        AgentStateEntry: AgentStateEntry.objects.create(
            agent=agent, agent_name=text, is_active=False, actor=user
        ),
        Call: call,
        Decision: decision,
        AuditEntry: audit,
        Tool: tool,
        ToolMarkEntry: ToolMarkEntry.objects.create(
            tool=tool, actor=user, sends_data_out=True, **names
        ),
        ToolApprovalsEntry: ToolApprovalsEntry.objects.create(
            tool=tool, actor=user, approvals_needed=2, **names
        ),
        ToolReview: ToolReview.objects.create(
            tool=tool, actor=user, fingerprint="a" * 64, seen={}, **names
        ),
        DecisionRight: DecisionRight.objects.create(tool=tool, group=group),
        CallRight: CallRight.objects.create(tool=tool, group=group),
        OwnCallRight: OwnCallRight.objects.create(tool=tool, group=group),
        RuleRight: RuleRight.objects.create(tool=tool, group=group),
        AgentToolRight: AgentToolRight.objects.create(agent=agent, tool=tool),
        TeamManager: TeamManager.objects.create(group=group, person=user),
        DecisionRightEntry: DecisionRightEntry.objects.create(
            kind=DecisionRightEntry.Kind.DECIDE,
            granted=True,
            tool=tool,
            group=group,
            group_name=text,
            actor=user,
            **names,
        ),
        GroupMembershipEntry: GroupMembershipEntry.objects.create(
            person=user, group=group, group_name=text, added=True, actor=user
        ),
        PersonStatusEntry: PersonStatusEntry.objects.create(
            person=user,
            flag=PersonStatusEntry.Flag.ACTIVE,
            is_set=False,
            actor=user,
        ),
        TeamManagerEntry: TeamManagerEntry.objects.create(
            group=group, group_name=text, person=user, named=True, actor=user
        ),
        Rule: rule,
        RuleVersion: RuleVersion.objects.get(rule=str(rule.pk)),
        RuleActivation: RuleActivation.objects.create(
            rule=str(rule.pk),
            actor=person("other"),
            author=user,
            by_superuser_alone=False,
        ),
        RuleRemoval: RuleRemoval.objects.create(
            rule="99", person=user, actor=user, **names
        ),
        NotificationChoice: NotificationChoice.objects.create(person=user),
    }
    propose(waiting, user, effect="refuse")
    rows["waiting"] = waiting
    return rows


def urls_of(model, row):
    """Return the admin pages of one row: list, change, history, delete, and add."""
    meta = model._meta
    name = f"admin:{meta.app_label}_{meta.model_name}"
    return [
        reverse(f"{name}_changelist"),
        reverse(f"{name}_change", args=[row.pk]),
        reverse(f"{name}_history", args=[row.pk]),
        reverse(f"{name}_delete", args=[row.pk]),
        reverse(f"{name}_add"),
    ]


def page_urls(rows):
    """Return the pages of each reststroke model that has an admin."""
    return list(
        chain.from_iterable(
            urls_of(model, row)
            for model, row in rows.items()
            if isinstance(model, type) and admin.site.is_registered(model)
        )
    )


def edit_every_row(rows, text):
    """Log a change of each row by an editor whose name holds ``text``."""
    editor = person(f"e{text}", is_staff=True)
    for model, row in rows.items():
        if isinstance(model, type) and admin.site.is_registered(model):
            LogEntry.objects.create(
                user_id=editor.pk,
                content_type_id=ContentType.objects.get_for_model(model).pk,
                object_id=str(row.pk),
                object_repr="x",
                action_flag=CHANGE,
                change_message="changed",
            )


def without_name_input(url, content):
    """Return the page of an agent without the input of its name.

    The input shows the raw name, so that a person can remove the character;
    the page also shows the visible form of the name beside it.
    """
    if "/reststroke/agent/" in url and url.endswith("/change/"):
        return re.sub(r'<input[^>]*name="name"[^>]*>', "", content)
    return content


@pytest.mark.parametrize("char, escape", HIDDEN)
def test_no_page_of_the_admin_writes_a_hidden_character_of_a_name_raw(
    admin_client, char, escape
):
    text = f"a{char}b"
    rows = named_rows(text)
    edit_every_row(rows, text)
    activate = reverse("admin:reststroke_rule_activate", args=[rows["waiting"].pk])
    seen = 0
    for url in [*page_urls(rows), activate]:
        response = admin_client.get(url)
        assert response.status_code in (200, 403, 404), url
        content = without_name_input(url, response.content.decode())
        assert RAW.search(content) is None, (url, raw_near(content))
        seen += f"a{escape}b" in content
    assert seen > 40
    assert f"a{escape}b" in admin_client.get(activate).content.decode()


@pytest.mark.parametrize("char, escape", HIDDEN)
def test_a_filter_of_a_list_gives_each_name_in_visible_form(admin_client, char, escape):
    rows = named_rows(f"a{char}b")
    for model in (Call, AuditEntry, DecisionRight, AgentToolRight, Rule):
        url = reverse(f"admin:reststroke_{model._meta.model_name}_changelist")
        content = admin_client.get(url).content.decode()
        assert RAW.search(content) is None, url
        assert f"a{escape}b" in content, url
    assert rows


def test_the_change_page_of_an_agent_keeps_its_name_editable_and_shows_it_visible(
    admin_client,
):
    agent = named_rows("a\u202eb")[Agent]
    content = admin_client.get(
        reverse("admin:reststroke_agent_change", args=[agent.pk])
    ).content.decode()
    assert re.search(r'<input[^>]*name="name"[^>]*value="a\u202eb"', content)
    assert "field-name_visible" in content
    assert "a\\u202eb" in content


def test_a_viewer_of_an_agent_reads_its_requesters_and_groups_in_visible_form(client):
    agent = Agent.objects.create(name="agent", purpose="x")
    agent.requesters.add(person("a\u202eb"))
    agent.requester_groups.add(Group.objects.create(name="c\u202ed"))
    client.force_login(staff("viewer", codenames=("view_agent",)))
    content = client.get(
        reverse("admin:reststroke_agent_change", args=[agent.pk])
    ).content.decode()
    assert RAW.search(content) is None
    assert "a\\u202eb" in content
    assert "c\\u202ed" in content


def test_a_save_and_a_delete_leave_the_visible_form_in_the_message_and_the_log(
    admin_client,
):
    rows = named_rows("a\u202eb")
    agent = rows[Agent]
    url = reverse("admin:reststroke_agent_change", args=[agent.pk])
    response = admin_client.post(
        url,
        {"name": agent.name, "purpose": "x", "contact": "", "is_active": "on"},
        follow=True,
    )
    content = response.content.decode()
    assert "a\\u202eb" in content
    entry = LogEntry.objects.latest("pk")
    assert entry.object_repr == "a\\u202eb"
    assert RAW.search(entry.object_repr) is None
    other = Agent.objects.create(name="c\u202ed", purpose="x")
    response = admin_client.post(
        reverse("admin:reststroke_agent_delete", args=[other.pk]),
        {"post": "yes"},
        follow=True,
    )
    content = response.content.decode()
    assert "c\\u202ed" in content
    assert "\\u00a0" not in content
    assert RAW.search(content) is None
    assert not Agent.objects.filter(pk=other.pk).exists()
    assert LogEntry.objects.latest("pk").object_repr == "c\\u202ed"


def test_the_delete_page_escapes_a_name_in_its_list_as_in_its_texts(admin_client):
    agent = Agent.objects.create(name="x\u00a0y", purpose="x")
    content = admin_client.get(
        reverse("admin:reststroke_agent_delete", args=[agent.pk])
    ).content.decode()
    assert "x\u00a0y" not in content
    assert "x\\u00a0y" in content


def test_the_messages_keep_the_words_around_a_name_unescaped(admin_client):
    agent = named_rows("a\u202eb")[Agent]
    content = admin_client.post(
        reverse("admin:reststroke_agent_change", args=[agent.pk]),
        {"name": agent.name, "purpose": "x", "contact": "", "is_active": "on"},
        follow=True,
    ).content.decode()
    assert "\\u00a0" not in content
    assert "\\u202f" not in content


def test_the_review_page_and_the_key_page_show_the_names_in_visible_form(
    admin_client,
):
    rows = named_rows("a\u202eb")
    Tool.objects.filter(pk=rows[Tool].pk).update(reviewed_fingerprint="")
    review = reverse("admin:reststroke_tool_review", args=[rows[Tool].pk])
    key = reverse("admin:reststroke_agent_key", args=[rows[Agent].pk])
    for url in (review, key):
        content = admin_client.get(url).content.decode()
        assert RAW.search(content) is None, url
        assert "a\\u202eb" in content, url


def test_the_host_page_of_the_users_is_not_changed_and_gives_no_hash_to_a_viewer(
    client,
):
    viewer = staff("viewer", codenames=("view_user",))
    viewer.user_permissions.add(
        Permission.objects.get(
            codename="view_user", content_type__app_label="testproject"
        )
    )
    target = person("target")
    target.set_password("secret-value")
    target.save()
    client.force_login(viewer)
    content = client.get(
        reverse("admin:testproject_user_change", args=[target.pk])
    ).content.decode()
    assert "field-safe_" not in content
    assert target.password not in content
    assert "field-password" in content


def raw_near(content):
    """Return the text around the first raw hidden character, or an empty text."""
    found = RAW.search(content)
    return (
        "" if found is None else repr(content[found.start() - 100 : found.end() + 40])
    )


@pytest.mark.parametrize("char, escape", HIDDEN)
def test_the_history_page_shows_the_user_of_each_entry_in_visible_form(
    admin_client, char, escape
):
    text = f"a{char}b"
    rows = named_rows("clean")
    edit_every_row(rows, text)
    content = admin_client.get(
        reverse("admin:reststroke_tool_history", args=[rows[Tool].pk])
    ).content.decode()
    assert f"<td>ea{escape}b</td>" in content
    assert RAW.search(content) is None


def test_a_related_object_on_a_read_only_page_keeps_its_link_with_the_visible_name(
    admin_client,
):
    rows = named_rows("a\u202eb")
    call = rows[Call]
    content = admin_client.get(
        reverse("admin:reststroke_auditentry_change", args=[rows[AuditEntry].pk])
    ).content.decode()
    link = reverse("admin:reststroke_call_change", args=[call.pk])
    assert re.search(rf'<a href="{link}">[^<]*a\\u202eb[^<]*</a>', content)
