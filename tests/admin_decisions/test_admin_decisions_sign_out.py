"""The form "Sign out" shows only where its POST signs the person out."""

import re

import pytest
from admin_decisions_helpers import accept_url
from django.urls import reverse
from sign_in_checks import IDP, LOCAL, signed_in_client
from tools import person

pytestmark = pytest.mark.django_db

FORM = re.compile(
    r'<form method="post" action="([^"]*)">\s*'
    r'<input type="hidden" name="csrfmiddlewaretoken" value="([^"]*)"'
)
HOST_LOGOUT = "/accounts/logout/"
ADMIN_LOGOUT = "/admin/logout/"
ONLY_ADMIN = "inbox_no_logout_urls"
NOTHING = "inbox_no_sign_out_urls"


@pytest.fixture(
    autouse=True, params=[False, True], ids=["without the recipe", "with the recipe"]
)
def with_recipe(request):
    """Run each case without the recipe of step 6, then with it."""
    if request.param:
        request.getfixturevalue("recipe")
    return request.param


@pytest.fixture(autouse=True)
def _only_idp(settings):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]


def inbox(client, call):
    return client.get(reverse("reststroke_inbox:mine"))


def admin_refusal(client, call):
    """Post a decision: the 403 page of a session of another way, in the admin."""
    return client.post(accept_url(call), {"fingerprint": call.compute_fingerprint()})


def the_form(response):
    found = FORM.search(response.content.decode())
    return found and found.groups()


def sign_out_with(client, response):
    """Post the form of the page, with its token, as a client that enforces the CSRF check, and tell whether the session ended."""
    client.handler.enforce_csrf_checks = True
    action, token = the_form(response)
    client.post(action, {"csrfmiddlewaretoken": token})
    return "_auth_user_id" not in client.session


@pytest.mark.parametrize("page", [inbox, admin_refusal], ids=["inbox", "admin"])
def test_a_host_logout_url_gives_the_form_and_its_post_ends_the_session(
    settings, call, decider, page
):
    client = signed_in_client(settings, decider, LOCAL)
    response = page(client, call)

    assert response.status_code == 403
    assert the_form(response)[0] == HOST_LOGOUT
    assert sign_out_with(client, response)


@pytest.mark.parametrize("page", [inbox, admin_refusal], ids=["inbox", "admin"])
def test_with_only_the_admin_a_barred_session_gets_the_admin_logout_only_where_its_site_lets_it_in(
    settings, with_recipe, call, decider, page
):
    settings.ROOT_URLCONF = ONLY_ADMIN
    client = signed_in_client(settings, decider, LOCAL)
    response = page(client, call)

    form = the_form(response)
    if with_recipe:
        assert form is None
    else:
        assert form[0] == ADMIN_LOGOUT
        assert sign_out_with(client, response)


def test_with_only_the_admin_a_staff_session_of_an_allowed_way_signs_out_from_the_header(
    settings, decider
):
    settings.ROOT_URLCONF = ONLY_ADMIN
    client = signed_in_client(settings, decider, IDP)
    response = inbox(client, None)

    assert the_form(response)[0] == ADMIN_LOGOUT
    assert sign_out_with(client, response)


def test_with_only_the_admin_a_person_who_is_not_staff_gets_no_form(settings, tool):
    settings.ROOT_URLCONF = ONLY_ADMIN
    user = person("plain", tool)

    allowed = inbox(signed_in_client(settings, user, IDP), None)
    barred = inbox(signed_in_client(settings, user, LOCAL), None)

    assert allowed.status_code == 200
    assert barred.status_code == 403
    assert the_form(allowed) is None
    assert the_form(barred) is None


def test_a_host_with_no_logout_and_no_admin_gets_each_page_with_no_form(
    settings, decider
):
    settings.ROOT_URLCONF = NOTHING

    for backend in (IDP, LOCAL):
        response = inbox(signed_in_client(settings, decider, backend), None)
        assert response.status_code in (200, 403)
        assert "<form" not in response.content.decode()
