import re

import django
import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from scripted_agent import script

from reststroke.calls.arrivals import receive_call

pytestmark = pytest.mark.django_db

CSP_BLOCKED = {
    "style element": r"<style\b",
    "style attribute": r"\sstyle\s*=",
    "script element": r"<script\b",
    "event handler attribute": r"\son[a-z]+\s*=",
}


@pytest.fixture
def seeded():
    call_command("seed_demo", verbosity=0)


def sign_in(client, name, **extra):
    return client.post(
        reverse("login"),
        {"username": name, "password": "demo", **extra},
    )


@pytest.mark.parametrize(
    "username",
    [
        "alice@acme.example",
        "bob@acme.example",
        "carol@acme.example",
        "dave@acme.example",
    ],
)
def test_each_demo_user_signs_in_and_reaches_the_inbox(seeded, username):
    client = Client()

    response = sign_in(client, username)

    assert response.status_code == 302
    assert response.url == reverse("reststroke_inbox:list")


def test_a_sign_in_goes_to_next_when_there_is_one(seeded):
    target = reverse("reststroke_inbox:follow_up_view", args=["mine"])

    response = sign_in(Client(), "alice@acme.example", next=target)

    assert response.url == target


def test_a_wrong_password_shows_the_form_again(seeded):
    response = Client().post(
        reverse("login"), {"username": "alice@acme.example", "password": "x"}
    )

    assert response.status_code == 200
    assert "_auth_user_id" not in response.wsgi_request.session


def test_sign_out_goes_to_the_sign_in_page_and_ends_the_session(seeded):
    client = Client()
    sign_in(client, "alice@acme.example")
    inbox = client.get(reverse("reststroke_inbox:follow_up_view", args=["mine"]))
    assert re.search(r'action="/accounts/logout/"', inbox.content.decode())

    response = client.post(reverse("logout"))

    assert response.status_code == 302
    assert response.url == reverse("login")
    assert (
        client.get(
            reverse("reststroke_inbox:follow_up_view", args=["mine"])
        ).status_code
        == 302
    )


@pytest.mark.skipif(
    django.VERSION < (6, 0), reason="Django 5.2 has no CSP middleware (added in 6.0)"
)
def test_the_sign_in_page_holds_no_inline_style_or_script_and_has_the_csp_header(
    seeded,
):
    client = Client()
    sign_in(client, "bob@acme.example")
    inbox = client.get(reverse("reststroke_inbox:list"))

    page = Client().get(reverse("login"))
    html = page.content.decode()

    assert page.status_code == 200
    assert "reststroke-inbox" in html
    assert [
        n for n, p in CSP_BLOCKED.items() if re.search(p, html, re.IGNORECASE)
    ] == []
    assert page["Content-Security-Policy"] == inbox["Content-Security-Policy"]


def test_the_sign_in_page_uses_texts_that_django_translates(seeded):
    html = Client().get(reverse("login")).content.decode()

    assert "Connexion" in html
    assert "Log in" not in html


def test_the_staff_users_keep_the_admin_login(seeded):
    response = Client().get(reverse("admin:index"))

    assert response.url.startswith(reverse("admin:login"))


def test_the_manager_sees_the_audit_entries_on_the_admin_page_of_a_call(seeded):
    call = receive_call(
        agent_key=script.AGENT_KEY,
        requester="alice@acme.example",
        server="billing",
        tool="send_message",
        session_reference="session-1",
        origin_reference="origin-1",
        arguments={"to": "a@example.org", "subject": "s", "body": "b"},
    )
    assert call.audit_entries.exists()
    client = Client()
    sign_in(client, "bob@acme.example")

    response = client.get(reverse("admin:reststroke_call_change", args=[call.pk]))

    assert response.status_code == 200
    assert 'id="audit_entries-group"' in response.content.decode()


def test_the_admin_shows_no_section_of_the_addresses_of_django_allauth():
    client = Client()
    superuser = get_user_model().objects.create_superuser("root@acme.example", "demo")
    client.force_login(superuser)

    html = client.get(reverse("admin:index")).content.decode()

    assert "/admin/accounts/" in html
    assert "/admin/account/" not in html


def test_the_demo_offers_no_page_to_create_an_account():
    assert Client().get("/accounts/signup/").status_code == 404


@pytest.mark.parametrize("urlconf", ["config.urls", "urls_allauth"])
def test_the_root_leads_to_the_inbox_in_each_sign_in_mode(client, urlconf, settings):
    settings.ROOT_URLCONF = urlconf

    response = client.get("/")

    assert response.status_code == 302
    assert response.url == reverse("reststroke_inbox:list")


def test_an_empty_sign_in_gives_the_focus_to_the_error_of_the_first_field_only(seeded):
    html = (
        Client()
        .post(reverse("login"), {"username": "", "password": ""})
        .content.decode()
    )

    focused = re.findall(r"<[^>]*\bautofocus\b[^>]*>", html)
    first = re.search(r'<span class="reststroke-error"[^>]*>', html).group()
    assert focused == [first]


def test_the_error_of_an_empty_field_is_named_by_its_input(seeded):
    html = (
        Client()
        .post(reverse("login"), {"username": "", "password": ""})
        .content.decode()
    )

    error = re.search(r'<span class="[^"]*" id="([^"]+)"[^>]*>', html).group(1)
    described = re.findall(r'aria-describedby="([^"]*)"', html)
    assert any(error in names.split() for names in described)
