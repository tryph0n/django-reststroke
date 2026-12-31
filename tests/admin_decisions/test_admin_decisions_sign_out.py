"""The form "Sign out" shows only where its POST signs the person out."""

import re

import pytest
from admin_decisions_helpers import accept_url
from django.test import RequestFactory
from django.test.utils import override_script_prefix
from django.urls import reverse
from sign_in_checks import IDP, LOCAL, signed_in_client
from tools import person

from reststroke.sign_in_ways import sign_out_url

pytestmark = pytest.mark.django_db

FORM = re.compile(
    r'<form method="post" action="([^"]*)">\s*'
    r'<input type="hidden" name="csrfmiddlewaretoken" value="([^"]*)"'
)
HOST_LOGOUT = "/accounts/logout/"
ADMIN_LOGOUT = "/admin/logout/"
ONLY_ADMIN = "inbox_no_logout_urls"
NOTHING = "inbox_no_sign_out_urls"
FOREIGN = "inbox_foreign_admin_logout_urls"
ACCENT_ADMIN = "inbox_accent_admin_urls"


@pytest.fixture(autouse=True)
def _only_idp(settings):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]


@pytest.fixture
def with_recipe(request):
    """Bind the whole admin as step 6 does, when the case asks for it."""
    if request.param:
        request.getfixturevalue("recipe")
    return request.param


recipe_on_and_off = pytest.mark.parametrize(
    "with_recipe", [False, True], ids=["no recipe", "recipe"], indirect=True
)


def inbox(client, call):
    return client.get(reverse("reststroke_inbox:follow_up_view", args=["mine"]))


def admin_refusal(client, call):
    """Post a decision: the 403 page of a session of another way, in the admin."""
    return client.post(accept_url(call), {"fingerprint": call.compute_fingerprint()})


def the_form(response):
    found = FORM.search(response.content.decode())
    return found and found.groups()


def sign_out_with(client, response, **extra):
    """Post the form of the page, with its token, from a client that enforces CSRF.

    Returns:
        True when the session of the client has ended.
    """
    client.handler.enforce_csrf_checks = True
    action, token = the_form(response)
    # The test client takes the path without the script name that the form carries.
    action = action.removeprefix(extra.get("SCRIPT_NAME", ""))
    client.post(action, {"csrfmiddlewaretoken": token}, **extra)
    return "_auth_user_id" not in client.session


@pytest.mark.parametrize(
    ("page", "with_recipe"),
    [(inbox, False), (admin_refusal, False), (admin_refusal, True)],
    ids=["inbox", "admin", "admin with the recipe"],
    indirect=["with_recipe"],
)
def test_a_host_logout_url_gives_the_form_and_its_post_ends_the_session(
    settings, with_recipe, call, decider, page
):
    client = signed_in_client(settings, decider, LOCAL)
    response = page(client, call)

    assert response.status_code == 403
    assert the_form(response)[0] == HOST_LOGOUT
    assert sign_out_with(client, response)


@pytest.mark.parametrize("page", [inbox, admin_refusal], ids=["inbox", "admin"])
def test_with_only_the_admin_a_barred_staff_session_gets_the_admin_logout(
    settings, call, decider, page
):
    settings.ROOT_URLCONF = ONLY_ADMIN
    client = signed_in_client(settings, decider, LOCAL)
    response = page(client, call)

    assert response.status_code == 403
    assert the_form(response)[0] == ADMIN_LOGOUT
    assert sign_out_with(client, response)


@pytest.mark.usefixtures("recipe")
@pytest.mark.parametrize("page", [inbox, admin_refusal], ids=["inbox", "admin"])
def test_with_only_the_admin_and_the_recipe_a_barred_session_gets_no_form(
    settings, call, decider, page
):
    settings.ROOT_URLCONF = ONLY_ADMIN
    response = page(signed_in_client(settings, decider, LOCAL), call)

    assert response.status_code == 403
    assert the_form(response) is None


@recipe_on_and_off
def test_with_only_the_admin_a_staff_session_of_an_allowed_way_signs_out_from_the_header(
    settings, with_recipe, decider
):
    settings.ROOT_URLCONF = ONLY_ADMIN
    client = signed_in_client(settings, decider, IDP)
    response = inbox(client, None)

    assert the_form(response)[0] == ADMIN_LOGOUT
    assert sign_out_with(client, response)


def test_with_only_the_admin_a_barred_person_who_is_not_staff_gets_no_form(
    settings, tool
):
    settings.ROOT_URLCONF = ONLY_ADMIN
    response = inbox(signed_in_client(settings, person("plain", tool), LOCAL), None)

    assert response.status_code == 403
    assert the_form(response) is None


def test_under_a_sub_path_the_admin_logout_form_posts_with_the_prefix(
    settings, decider
):
    settings.ROOT_URLCONF = ONLY_ADMIN
    client = signed_in_client(settings, decider, IDP)

    with override_script_prefix("/app/"):
        response = client.get("/inbox/", SCRIPT_NAME="/app")

        assert response.status_code == 200
        assert the_form(response)[0] == "/app/admin/logout/"
        assert sign_out_with(client, response, SCRIPT_NAME="/app")


@pytest.mark.parametrize(("backend", "status"), [(IDP, 200), (LOCAL, 403)])
def test_a_host_with_no_logout_and_no_admin_gets_each_page_with_no_form(
    settings, decider, backend, status
):
    settings.ROOT_URLCONF = NOTHING

    response = inbox(signed_in_client(settings, decider, backend), None)

    assert response.status_code == status
    assert "<form" not in response.content.decode()


def test_an_admin_logout_that_is_no_view_of_an_admin_site_gives_no_url(settings):
    settings.ROOT_URLCONF = FOREIGN

    assert sign_out_url(RequestFactory().get("/inbox/")) is None


def test_with_an_accent_in_the_path_of_the_admin_the_logout_form_shows_and_signs_out(
    settings, decider
):
    settings.ROOT_URLCONF = ACCENT_ADMIN
    client = signed_in_client(settings, decider, IDP)

    response = inbox(client, None)

    assert the_form(response)[0] == "/gestion-priv%C3%A9e/logout/"
    assert sign_out_with(client, response)
