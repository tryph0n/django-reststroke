import re
import threading
from datetime import date
from decimal import Decimal

import pytest
from arrival_requests import arrival_answer
from django.contrib.admin.models import DELETION, LogEntry
from django.contrib.auth.models import Group, Permission
from django.contrib.messages import get_messages
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from django.utils.translation import gettext
from race_threads import a_connection_waits_for_a_lock, run_threads, start_threads
from requesters import make_known
from rules import (
    MISSING,
    activate,
    propose,
    rule_form,
    rule_in_force,
    rule_text,
    text_in_force,
    waiting_author,
    waiting_rule,
    waiting_text,
)
from tools import person, search_tool

from reststroke.admin.rules import _ACTIVATION_MESSAGES, RuleAdmin
from reststroke.models import (
    Call,
    Rule,
    RuleActivation,
    RuleRight,
    RuleText,
    RuleVersion,
    Tool,
    WaitingRuleText,
)
from reststroke.rules import activations
from reststroke.rules.activations import (
    AUTHOR_CANNOT_ACTIVATE,
    NO_RIGHT_TO_WRITE_RULES,
    NOTHING_WAITS,
    TEXT_CHANGED,
    ActivationRefused,
)

pytestmark = pytest.mark.django_db

ACCEPT = Rule.Effect.ACCEPT
REFUSE = Rule.Effect.REFUSE
ASK = Rule.Effect.ASK


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    make_known(tool)


def make_staff(name, tool=None):
    user = person(name, is_staff=True)
    user.user_permissions.set(
        Permission.objects.filter(
            codename__in=["add_rule", "change_rule", "delete_rule", "view_rule"],
            content_type__app_label="reststroke",
        )
    )
    if tool is not None:
        group = Group.objects.create(name=f"{name}-group")
        RuleRight.objects.create(tool=tool, group=group)
        user.groups.add(group)
    return user


@pytest.fixture
def writer(tool):
    return make_staff("writer", tool)


@pytest.fixture
def second_writer(tool):
    return make_staff("second-writer", tool)


def admin_url(action, *args):
    return reverse(f"admin:reststroke_rule_{action}", args=args)


def login(user):
    client = Client()
    client.force_login(user)
    return client


def arrive(gate, **changes):
    return arrival_answer(gate, arguments={"query": "été"}, **changes)["answer"]


def test_a_rule_added_in_the_admin_has_no_effect_on_calls(gate, known, tool, writer):
    data = {
        **rule_form(tool, "accept"),
        "effect": "refuse",
        "argument": "query",
        "value": "été",
        "daily_budget": "3",
    }
    response = login(writer).post(admin_url("add"), data)
    assert response.status_code == 302
    rule = Rule.objects.get()
    assert text_in_force(rule) == rule_text("")
    assert waiting_text(rule)["effect"] == ACCEPT
    assert waiting_author(rule) == writer
    assert arrive(gate) == "pending"
    assert Call.objects.get().audit_entries.get().rule == ""


def test_a_change_in_the_admin_keeps_the_text_in_force(gate, known, tool, writer):
    rule = rule_in_force(tool, REFUSE)
    response = login(writer).post(
        admin_url("change", rule.pk), rule_form(tool, "accept")
    )
    assert response.status_code == 302
    rule.refresh_from_db()
    assert text_in_force(rule)["effect"] == REFUSE
    assert waiting_text(rule)["effect"] == ACCEPT
    assert waiting_author(rule) == writer
    assert arrive(gate) == "no"


def test_saving_a_change_never_writes_the_text_in_force(
    client, tool, writer, monkeypatch
):
    rule = rule_in_force(tool, REFUSE)
    original = RuleAdmin.get_object
    activated = RuleVersion.objects.create(
        rule=str(rule.pk), number=2, **rule_text(ASK)
    )

    def read_then_activate(self, request, object_id, from_field=None):
        found = original(self, request, object_id, from_field)
        Rule.objects.filter(pk=rule.pk).update(in_force=activated)
        return found

    monkeypatch.setattr(RuleAdmin, "get_object", read_then_activate)
    client.force_login(writer)
    response = client.post(admin_url("change", rule.pk), rule_form(tool, "accept"))
    assert response.status_code == 302
    assert text_in_force(rule) == rule_text(ASK)
    assert Rule.objects.get(pk=rule.pk).in_force == activated
    assert waiting_text(rule)["effect"] == ACCEPT


def test_the_author_is_the_last_person_who_changed_the_text(
    tool, writer, second_writer
):
    login(writer).post(admin_url("add"), rule_form(tool, "accept"))
    rule = Rule.objects.get()
    assert waiting_author(rule) == writer
    login(second_writer).post(admin_url("change", rule.pk), rule_form(tool, "refuse"))
    rule.refresh_from_db()
    assert waiting_author(rule) == second_writer
    assert waiting_text(rule)["effect"] == REFUSE


def test_a_save_with_no_change_keeps_the_author(tool, writer, second_writer):
    login(writer).post(admin_url("add"), rule_form(tool, "accept"))
    rule = Rule.objects.get()
    response = login(second_writer).post(
        admin_url("change", rule.pk), rule_form(tool, "accept")
    )
    assert response.status_code == 302
    rule.refresh_from_db()
    assert waiting_author(rule) == writer

    active = rule_in_force(tool, ACCEPT)
    response = login(second_writer).post(
        admin_url("change", active.pk), rule_form(tool, "accept")
    )
    assert response.status_code == 302
    active.refresh_from_db()
    assert waiting_author(active) is None


def assert_refused(rule, user, code, **seen):
    before = text_in_force(rule)
    author = waiting_author(rule)
    with pytest.raises(ActivationRefused) as refused:
        activate(rule, user, **seen)
    assert refused.value.reason_code == code
    assert text_in_force(rule) == before
    assert waiting_author(rule) == author
    assert not RuleActivation.objects.exists()


def test_a_second_person_activates_a_rule_and_the_record_names_them(
    gate, known, tool, writer, second_writer
):
    rule = waiting_rule(tool, writer, argument="query", value="été")
    before = timezone.now()

    record = activate(rule, second_writer)

    after = timezone.now()
    rule.refresh_from_db()
    assert text_in_force(rule) == rule_text(ACCEPT, "query", "été")
    assert waiting_author(rule) is None
    assert RuleActivation.objects.get() == record
    assert record.rule == str(rule.pk)
    assert record.actor == second_writer
    assert record.author == writer
    assert record.by_superuser_alone is False
    assert before <= record.created_at <= after
    assert arrive(gate) == "yes"
    assert Call.objects.get().audit_entries.get().rule == str(rule.pk)


def test_the_author_cannot_activate_their_rule(tool, writer):
    rule = waiting_rule(tool, writer)
    assert_refused(rule, writer, AUTHOR_CANNOT_ACTIVATE)


@pytest.mark.parametrize("kind", ["other tool"])
def test_without_the_right_to_write_rules_on_its_tool_nobody_activates_a_rule(
    tool, writer, kind
):
    rule = waiting_rule(tool, writer)
    user = make_staff("elsewhere", Tool.objects.create(server="web", name="fetch"))
    assert_refused(rule, user, NO_RIGHT_TO_WRITE_RULES)


def test_an_activation_with_nothing_waiting_is_refused(tool, writer, second_writer):
    rule = rule_in_force(tool, ACCEPT)
    assert_refused(rule, second_writer, NOTHING_WAITS)

    waiting = waiting_rule(tool, writer)
    activate(waiting, second_writer)
    waiting.refresh_from_db()
    count = RuleActivation.objects.count()
    with pytest.raises(ActivationRefused) as refused:
        activate(waiting, second_writer)
    assert refused.value.reason_code == NOTHING_WAITS
    assert RuleActivation.objects.count() == count


@pytest.mark.parametrize(
    "seen",
    [
        pytest.param({"effect": REFUSE}, id="effect"),
        pytest.param({"argument": "other"}, id="argument"),
        pytest.param({"value": "other"}, id="value"),
        pytest.param({"daily_budget": 9}, id="daily_budget"),
        pytest.param({"start_date": date(2026, 7, 11)}, id="start_date"),
        pytest.param({"end_date": date(2026, 7, 13)}, id="end_date"),
        pytest.param({"mode": "observation"}, id="mode"),
        pytest.param({"comparison": "ends_with"}, id="comparison"),
        pytest.param({"negated": True}, id="negated"),
        pytest.param({"texts": "@company.example"}, id="texts"),
        pytest.param({"lower_bound": Decimal(1)}, id="lower_bound"),
        pytest.param({"upper_bound": Decimal(10)}, id="upper_bound"),
        pytest.param({"start_date": None, "end_date": None}, id="dates omitted"),
        pytest.param({"mode": MISSING}, id="a missing field"),
        pytest.param({"colour": "red"}, id="an unknown field"),
    ],
)
def test_an_activation_of_a_text_that_changed_is_refused(
    tool, writer, second_writer, seen
):
    rule = waiting_rule(
        tool,
        writer,
        argument="query",
        value="été",
        daily_budget=5,
        start_date=date(2026, 7, 10),
        end_date=date(2026, 7, 12),
    )
    assert_refused(rule, second_writer, TEXT_CHANGED, **seen)


def test_the_activation_page_shows_a_row_and_a_hidden_input_for_each_field(
    tool, writer, admin_user
):
    rule = waiting_rule(tool, writer)

    page = login(admin_user).get(admin_url("activate", rule.pk)).content.decode()

    for name in RuleText.text_field_names():
        assert f'<input type="hidden" name="{name}"' in page
        label = RuleText._meta.get_field(name).verbose_name
        assert f"<th>{escape(label)}</th>" in page


def test_a_superuser_activates_their_own_rule_alone(tool, admin_user):
    rule = waiting_rule(tool, admin_user)

    record = activate(rule, admin_user)

    assert RuleActivation.objects.get() == record
    assert record.actor == record.author == admin_user
    assert record.by_superuser_alone is True
    assert text_in_force(rule)["effect"] == ACCEPT


def test_a_superuser_who_activates_the_rule_of_another_person_is_not_alone(
    tool, writer, admin_user
):
    rule = waiting_rule(tool, writer)

    record = activate(rule, admin_user)

    assert record.actor == admin_user
    assert record.author == writer
    assert record.by_superuser_alone is False


def test_the_database_refuses_a_lone_activation_without_its_mark(writer, admin_user):
    for actor, author, alone in [(writer, writer, False), (admin_user, writer, True)]:
        with pytest.raises(IntegrityError), transaction.atomic():
            RuleActivation.objects.create(
                rule="1", actor=actor, author=author, by_superuser_alone=alone
            )
    assert not RuleActivation.objects.exists()


def test_a_budget_change_waits_for_activation(tool, writer, second_writer):
    rule = rule_in_force(tool, ACCEPT, daily_budget=5)
    response = login(writer).post(
        admin_url("change", rule.pk), rule_form(tool, "accept", daily_budget=1)
    )
    assert response.status_code == 302
    assert text_in_force(rule)["daily_budget"] == 5

    activate(rule, second_writer)

    assert text_in_force(rule)["daily_budget"] == 1


@pytest.mark.parametrize("who", ["actor", "author"])
def test_a_person_named_by_an_activation_record_cannot_be_deleted(
    tool, writer, second_writer, who
):
    activate(waiting_rule(tool, writer), second_writer)
    person = second_writer if who == "actor" else writer
    with pytest.raises(ProtectedError, match=rf"'RuleActivation\.{who}'"):
        person.delete()


@pytest.mark.django_db(transaction=True)
def test_two_activations_at_the_same_time_count_once(tool, writer, monkeypatch):
    first = make_staff("first", tool)
    second = make_staff("second", tool)
    rule = waiting_rule(tool, writer)
    barrier = threading.Barrier(2, timeout=1)
    original = activations.can_write_rules

    def check_then_wait(user, target):
        result = original(user, target)
        try:
            barrier.wait()
        except threading.BrokenBarrierError:
            pass
        return result

    monkeypatch.setattr(activations, "can_write_rules", check_then_wait)
    results = run_threads(
        lambda: activate(rule, first),
        lambda: activate(rule, second),
        expected=(ActivationRefused,),
    )

    won = [item for item in results if isinstance(item, RuleActivation)]
    lost = [item for item in results if isinstance(item, ActivationRefused)]
    assert len(won) == 1
    assert len(lost) == 1
    assert lost[0].reason_code == NOTHING_WAITS
    assert RuleActivation.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_a_deletion_waits_for_an_activation_of_the_same_rule(tool, writer, monkeypatch):
    activator = make_staff("activator", tool)
    deleter = make_staff("deleter", tool)
    rule = waiting_rule(tool, writer)
    locked = threading.Event()
    release = threading.Event()
    original = activations.can_write_rules

    def pause_after_the_rule_lock(user, target):
        locked.set()
        release.wait(timeout=10)
        return original(user, target)

    monkeypatch.setattr(activations, "can_write_rules", pause_after_the_rule_lock)
    results = {}

    def activation():
        try:
            results["activation"] = activate(rule, activator)
        finally:
            connection.close()

    def deletion():
        try:
            response = login(deleter).post(
                admin_url("delete", rule.pk), {"post": "yes"}
            )
            results["deletion"] = response.status_code
        finally:
            connection.close()

    activating = threading.Thread(target=activation)
    deleting = threading.Thread(target=deletion)
    activating.start()
    assert locked.wait(timeout=10)
    deleting.start()
    deleting.join(timeout=0.5)
    assert deleting.is_alive()
    release.set()
    activating.join(timeout=10)
    deleting.join(timeout=10)
    assert not activating.is_alive()
    assert not deleting.is_alive()

    assert isinstance(results.get("activation"), RuleActivation)
    assert results.get("deletion") == 302
    assert not Rule.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_a_deletion_that_waited_for_an_activation_checks_the_text_now_in_force(
    tool, writer
):
    activator = make_staff("activator", tool)
    deleter = make_staff("deleter", tool)
    rule = waiting_rule(tool, writer, effect=Rule.Effect.REFUSE)

    with transaction.atomic():
        Rule.objects.select_for_update().get(pk=rule.pk)
        workers = start_threads(
            lambda: (
                login(deleter)
                .post(admin_url("delete", rule.pk), {"post": "yes"})
                .status_code
            )
        )
        assert a_connection_waits_for_a_lock()
        activation = activate(rule, activator)
    [status] = workers.join()

    assert isinstance(activation, RuleActivation)
    assert status == 403
    assert Rule.objects.get().in_force.effect == Rule.Effect.REFUSE
    assert not LogEntry.objects.filter(action_flag=DELETION).exists()


@pytest.mark.parametrize(
    ("in_force", "waiting", "state", "named"),
    [
        pytest.param(
            None, ACCEPT, "Waits for activation", ACCEPT, id="never activated"
        ),
        pytest.param(REFUSE, None, "Active", REFUSE, id="active"),
        pytest.param(REFUSE, ACCEPT, "Active", REFUSE, id="a change waits"),
    ],
)
def test_the_state_and_the_name_of_a_rule_read_the_text_in_force_first(
    tool, writer, in_force, waiting, state, named
):
    rule = rule_in_force(tool, in_force) if in_force else Rule.objects.create(tool=tool)
    if waiting:
        propose(rule, writer, effect=waiting)
    rule = Rule.objects.get(pk=rule.pk)

    expected = gettext(state)
    if waiting and in_force:
        expected = gettext("{state}, a change waits").format(state=gettext("Active"))
    assert rule.state == expected
    assert str(rule).startswith(f"{Rule.Effect(named).label}:")


@pytest.mark.django_db(transaction=True)
def test_an_edit_of_the_waiting_text_waits_for_an_activation_of_the_same_rule(
    tool, writer, monkeypatch
):
    activator = make_staff("activator", tool)
    editor = make_staff("editor", tool)
    rule = waiting_rule(tool, writer, ACCEPT)
    compared = threading.Event()
    release = threading.Event()
    activating = []
    original = RuleText.text_field_names

    def pause_in_the_activation():
        names = original()
        if threading.current_thread() in activating:
            compared.set()
            release.wait(timeout=10)
        return names

    monkeypatch.setattr(
        RuleText, "text_field_names", staticmethod(pause_in_the_activation)
    )

    def activation():
        try:
            activate(rule, activator)
        finally:
            connection.close()

    def edit():
        try:
            login(editor).post(admin_url("change", rule.pk), rule_form(tool, "refuse"))
        finally:
            connection.close()

    activating.append(threading.Thread(target=activation))
    editing = threading.Thread(target=edit)
    activating[0].start()
    assert compared.wait(timeout=10)
    editing.start()
    editing.join(timeout=0.5)
    assert editing.is_alive()
    release.set()
    activating[0].join(timeout=10)
    editing.join(timeout=10)
    assert not activating[0].is_alive()
    assert not editing.is_alive()

    assert RuleVersion.objects.get().effect == ACCEPT
    assert waiting_text(rule)["effect"] == REFUSE
    assert waiting_author(rule) == editor


def test_a_rule_with_versions_and_none_in_force_gets_the_next_number(
    tool, writer, second_writer
):
    rule = waiting_rule(tool, writer, REFUSE)
    for number in (1, 2):
        RuleVersion.objects.create(
            rule=str(rule.pk), number=number, **rule_text(ACCEPT)
        )

    record = activate(rule, second_writer)

    rule.refresh_from_db()
    assert (record.rule_version, rule.in_force.number) == (3, 3)


def test_a_post_with_no_waiting_text_on_the_add_page_shows_an_error(tool, writer):
    response = login(writer).post(admin_url("add"), {"tool": tool.pk})

    assert response.status_code == 200
    assert "waiting_effect" in response.context["adminform"].form.errors
    assert not Rule.objects.exists()


def test_after_an_activation_no_waiting_text_is_left_and_the_form_starts_from_the_text_in_force(
    tool, writer, second_writer
):
    rule = waiting_rule(tool, writer, REFUSE, argument="query", value="été")
    activate(rule, second_writer)

    response = login(writer).get(admin_url("change", rule.pk))

    form = response.context["adminform"].form
    assert not WaitingRuleText.objects.exists()
    assert {
        name: form[f"waiting_{name}"].value() for name in RuleText.text_field_names()
    } == text_in_force(rule)


def test_a_person_who_cannot_change_a_rule_reads_its_waiting_text(tool, writer):
    rule = waiting_rule(
        tool, writer, REFUSE, argument="zzarg", start_date=date(2026, 2, 3)
    )
    viewer = person("viewer", is_staff=True)
    viewer.user_permissions.set(Permission.objects.filter(codename="view_rule"))

    response = login(viewer).get(admin_url("change", rule.pk))

    page = response.content.decode()
    assert response.status_code == 200
    assert "zzarg" in page
    assert gettext("Refuse") in page
    assert "None" not in page
    assert re.search(
        r"field-waiting_start_date.*?<div class=\"readonly\">3 février 2026</div>",
        page,
        re.DOTALL,
    )
    assert re.search(
        r"field-waiting_daily_budget.*?<div class=\"readonly\">-</div>",
        page,
        re.DOTALL,
    )


def page_messages(response):
    return [str(message) for message in get_messages(response.wsgi_request)]


def hidden_fields(rule):
    text = waiting_text(rule)
    return {name: "" if value is None else value for name, value in text.items()}


def test_a_new_rule_decides_after_a_second_person_activates_it(
    gate, known, tool, writer, second_writer
):
    login(writer).post(admin_url("add"), rule_form(tool, "accept"))
    rule = Rule.objects.get()
    assert arrive(gate) == "pending"
    client = login(second_writer)
    page = client.get(admin_url("activate", rule.pk))
    assert page.status_code == 200

    response = client.post(admin_url("activate", rule.pk), hidden_fields(rule))

    assert response.status_code == 302
    assert arrive(gate, origin_reference="origin-2") == "yes"
    entry = Call.objects.get(origin_reference="origin-2").audit_entries.get()
    assert entry.rule == str(rule.pk)
    assert RuleActivation.objects.get().actor == second_writer


def test_the_activation_page_refuses_a_person_without_the_right(tool, writer):
    rule = waiting_rule(tool, writer)
    elsewhere = make_staff("elsewhere", Tool.objects.create(server="web", name="f"))
    viewer = person("viewer", is_staff=True)
    viewer.user_permissions.set(Permission.objects.filter(codename="view_rule"))
    for user in (elsewhere, viewer):
        client = login(user)
        assert client.get(admin_url("activate", rule.pk)).status_code == 403
        response = client.post(admin_url("activate", rule.pk), hidden_fields(rule))
        assert response.status_code == 403
    rule.refresh_from_db()
    assert waiting_author(rule) == writer
    assert text_in_force(rule)["effect"] == ""
    assert not RuleActivation.objects.exists()


def test_the_activation_page_refuses_a_text_that_changed_after_it_opened(
    tool, writer, second_writer
):
    rule = waiting_rule(tool, writer)
    client = login(second_writer)
    assert client.get(admin_url("activate", rule.pk)).status_code == 200
    old = hidden_fields(rule)
    login(writer).post(admin_url("change", rule.pk), rule_form(tool, "refuse"))

    response = client.post(admin_url("activate", rule.pk), old)

    assert response.status_code == 302
    assert page_messages(response) == [str(_ACTIVATION_MESSAGES[TEXT_CHANGED])]
    rule.refresh_from_db()
    assert waiting_text(rule)["effect"] == REFUSE
    assert waiting_author(rule) == writer
    assert text_in_force(rule)["effect"] == ""
    assert not RuleActivation.objects.exists()


def test_the_activation_page_refuses_a_post_that_is_not_the_text(
    tool, writer, second_writer
):
    rule = waiting_rule(tool, writer)
    response = login(second_writer).post(
        admin_url("activate", rule.pk), {"effect": "accept", "daily_budget": "x"}
    )
    assert page_messages(response) == [str(_ACTIVATION_MESSAGES[TEXT_CHANGED])]
    assert not RuleActivation.objects.exists()


def test_the_activation_page_of_a_rule_with_no_waiting_text_shows_no_form(
    tool, writer, second_writer
):
    rule = waiting_rule(tool, writer)
    activate(rule, second_writer)
    response = login(second_writer).get(admin_url("activate", rule.pk))
    assert response.status_code == 302
    assert response.url == admin_url("change", rule.pk)
    assert page_messages(response) == [str(_ACTIVATION_MESSAGES[NOTHING_WAITS])]


def test_the_activation_page_needs_a_staff_login(client, tool, writer):
    rule = waiting_rule(tool, writer)
    response = client.get(admin_url("activate", rule.pk))
    assert response.status_code == 302
    assert reverse("admin:login") in response.url
    response = client.post(admin_url("activate", rule.pk), hidden_fields(rule))
    assert response.status_code == 302
    assert reverse("admin:login") in response.url
    assert not RuleActivation.objects.exists()


def test_the_change_page_links_to_the_activation_of_a_waiting_text(
    tool, writer, second_writer
):
    rule = waiting_rule(tool, writer)
    link = admin_url("activate", rule.pk)
    client = login(second_writer)
    assert link in client.get(admin_url("change", rule.pk)).content.decode()
    activate(rule, second_writer)
    assert link not in client.get(admin_url("change", rule.pk)).content.decode()


def test_the_activation_page_of_a_deleted_rule_is_not_found(
    tool, writer, second_writer, monkeypatch
):
    rule = waiting_rule(tool, writer)
    client = login(second_writer)
    fields = hidden_fields(rule)
    pk = rule.pk
    original = RuleAdmin.get_object

    def read_then_delete(self, request, object_id, from_field=None):
        found = original(self, request, object_id, from_field)
        Rule.objects.filter(pk=pk).delete()
        return found

    monkeypatch.setattr(RuleAdmin, "get_object", read_then_delete)
    assert client.post(admin_url("activate", pk), fields).status_code == 404
    monkeypatch.undo()
    assert client.get(admin_url("activate", pk)).status_code == 404
    assert client.post(admin_url("activate", pk), fields).status_code == 404
    assert not RuleActivation.objects.exists()


def test_the_activation_page_names_the_tool_with_its_server(
    tool, writer, second_writer
):
    docs = tool
    mail = Tool.objects.create(server="mail", name="search")
    for user in (writer, second_writer):
        RuleRight.objects.create(tool=mail, group=user.groups.get())
    rule = waiting_rule(mail, writer)
    other = waiting_rule(docs, writer)

    page = login(second_writer).get(admin_url("activate", rule.pk)).content.decode()

    sentence = gettext(
        "This rule decides the calls to the tool %(name)s of the server %(server)s."
    )
    assert sentence % {"name": "search", "server": "mail"} in page
    assert sentence % {"name": "search", "server": "docs"} not in page
    other_page = (
        login(second_writer).get(admin_url("activate", other.pk)).content.decode()
    )
    assert sentence % {"name": "search", "server": "docs"} in other_page


def activation_page(user, rule):
    return login(user).get(admin_url("activate", rule.pk)).content.decode()


def written_by_sentence(author):
    return gettext(
        "This text was written by %(author)s. It decides no call until you activate it."
    ) % {"author": author}


@pytest.mark.parametrize(
    ("author", "viewer", "second_person", "alone", "sentence", "button"),
    [
        ("writer", "writer", True, False, False, False),
        ("writer", "second_writer", False, False, True, True),
        ("admin_user", "admin_user", False, True, True, True),
    ],
    ids=["author-not-superuser", "second-person", "superuser-author"],
)
def test_the_activation_page_tells_each_viewer_who_activates_and_offers_the_button_to_who_may(
    request, tool, author, viewer, second_person, alone, sentence, button
):
    author = request.getfixturevalue(author)
    viewer = request.getfixturevalue(viewer)
    rule = waiting_rule(tool, author)

    page = activation_page(viewer, rule)

    second_person_text = gettext(
        "You wrote this text: a second person must activate it."
    )
    alone_text = gettext("You activate this rule alone; the audit records it.")
    assert (second_person_text in page) is second_person
    assert (alone_text in page) is alone
    assert (written_by_sentence(author) in page) is sentence
    assert ('class="default"' in page) is button
    assert ("tant que vous ne l" in page) is sentence


def test_the_activation_page_shows_the_sentence_on_the_author_once_in_french(
    tool, writer, second_writer
):
    rule = waiting_rule(tool, writer)

    page = activation_page(second_writer, rule)

    sentence = written_by_sentence(writer)
    assert sentence.startswith("Ce texte a été écrit par")
    assert page.count(sentence) == 1


def test_the_state_column_of_the_rule_list_has_a_french_label(tool, writer):
    waiting_rule(tool, writer)

    page = login(writer).get(admin_url("changelist")).content.decode()

    header = re.search(r"<th[^>]*column-state[^>]*>.*?</th>", page, re.DOTALL)
    assert header is not None
    assert "État" in header.group(0)


def test_the_rule_list_shows_the_text_in_force_and_waits_with_empty_cells(tool, writer):
    rule_in_force(tool, REFUSE, argument="query", value="needle-in-force")
    waiting_rule(tool, writer, ACCEPT, argument="query", value="needle-waiting")

    page = login(writer).get(admin_url("changelist")).content.decode()

    assert page.count("needle-in-force") == 1
    assert "needle-waiting" not in page
    assert page.count('<td class="field-in_force_effect">-</td>') == 1
    assert page.count('<td class="field-in_force_mode">-</td>') == 1


@pytest.mark.parametrize(
    ("query", "shown", "hidden"),
    [
        ("in_force__effect__exact=refuse", "needle-refuse", "needle-observe"),
        ("in_force__mode__exact=observation", "needle-observe", "needle-refuse"),
    ],
)
def test_the_rule_list_filters_by_the_effect_and_the_mode_in_force(
    tool, writer, query, shown, hidden
):
    rule_in_force(tool, REFUSE, argument="query", value="needle-refuse")
    rule_in_force(
        tool,
        ACCEPT,
        argument="query",
        value="needle-observe",
        mode=Rule.Mode.OBSERVATION,
    )
    waiting_rule(tool, writer, REFUSE, argument="query", value="needle-waiting")

    page = login(writer).get(f"{admin_url('changelist')}?{query}").content.decode()

    assert shown in page
    assert hidden not in page
    assert "needle-waiting" not in page


def test_the_rule_list_makes_the_same_queries_for_one_rule_and_for_three(tool, writer):
    client = login(writer)
    waiting_rule(tool, writer)
    with CaptureQueriesContext(connection) as one:
        client.get(admin_url("changelist"))

    rule_in_force(tool, ACCEPT)
    waiting_rule(tool, writer)
    with CaptureQueriesContext(connection) as three:
        client.get(admin_url("changelist"))

    assert len(three) == len(one)


def test_the_activation_page_shows_the_text_in_force_next_to_the_waiting_text(
    tool, writer, second_writer
):
    rule = rule_in_force(tool, REFUSE, argument="query", value="needle-in-force")
    propose(rule, writer, effect=ACCEPT, argument="query", value="needle-waiting")

    page = activation_page(second_writer, rule)

    assert "<td>needle-in-force</td><td>needle-waiting</td>" in page


def test_the_change_page_shows_an_empty_value_in_force_as_a_dash_and_a_date_in_french(
    tool, writer
):
    empty = rule_in_force(tool, ACCEPT)
    dated = rule_in_force(tool, ACCEPT, daily_budget=5, start_date=date(2026, 12, 1))

    empty_page = login(writer).get(admin_url("change", empty.pk)).content.decode()
    dated_page = login(writer).get(admin_url("change", dated.pk)).content.decode()

    assert "None" not in empty_page
    assert re.search(
        r"field-in_force_daily_budget.*?<div class=\"readonly\">-</div>",
        empty_page,
        re.DOTALL,
    )
    assert re.search(
        r"field-in_force_start_date.*?<div class=\"readonly\">1 décembre 2026</div>",
        dated_page,
        re.DOTALL,
    )


def test_the_filters_of_the_rule_list_are_titled_in_force(tool, writer):
    rule_in_force(tool, ACCEPT)

    page = login(writer).get(admin_url("changelist")).content.decode()

    assert "Par effet en vigueur" in page
    assert "Par mode en vigueur" in page


def test_a_waiting_daily_budget_of_the_integer_limit_is_saved(tool, writer):
    login(writer).post(admin_url("add"), rule_form(tool, "accept"))
    rule = Rule.objects.get()

    response = login(writer).post(
        admin_url("change", rule.pk),
        rule_form(tool, "accept", daily_budget="2147483647"),
    )

    assert response.status_code == 302
    assert waiting_text(rule)["daily_budget"] == 2147483647


def test_a_waiting_daily_budget_past_the_integer_limit_gives_a_form_error(tool, writer):
    login(writer).post(admin_url("add"), rule_form(tool, "accept"))
    rule = Rule.objects.get()
    before = waiting_text(rule)

    response = login(writer).post(
        admin_url("change", rule.pk),
        rule_form(tool, "accept", daily_budget="2147483648"),
    )

    assert response.status_code == 200
    assert "waiting_daily_budget" in response.context["adminform"].form.errors
    assert waiting_text(rule) == before
