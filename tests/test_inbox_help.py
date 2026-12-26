"""The help page of the inbox and its link in the common header."""

import re

import pytest
from django.contrib.auth.models import AnonymousUser, Permission
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.urls import reverse
from inbox_helpers import arrive, url
from requesters import make_known
from sign_in_checks import IDP, LOCAL, signed_in_client
from tools import client_of, person, search_tool

pytestmark = pytest.mark.django_db

HELP = "/inbox/help/"
HEADER = re.compile(r"</nav>(.*?)<div class=\"reststroke-account\">", re.DOTALL)
MAIN = re.compile(r"<main[^>]*>(.*)</main>", re.DOTALL)


@pytest.fixture
def decider():
    tool = search_tool()
    make_known(tool, call_right=False)
    user = person("decider", tool)
    user.user_permissions.add(Permission.objects.get(codename="stop_agent"))
    return user


def page_of(user, path):
    return client_of(user).get(path).content.decode()


def link_zone(page):
    return HEADER.search(page).group(1).strip()


@pytest.mark.parametrize(
    ("language", "title", "label_of_tab"),
    [
        ("en", "Judge a call", "Calls to decide"),
        ("fr", "Juger un appel", "Appels à décider"),
    ],
)
def test_a_person_with_no_right_and_a_person_who_decides_read_the_same_text(
    decider, settings, language, title, label_of_tab
):
    settings.LANGUAGE_CODE = language
    nobody = person("nobody")

    text_of_nobody = MAIN.search(page_of(nobody, HELP)).group(1)
    text_of_decider = MAIN.search(page_of(decider, HELP)).group(1)

    assert text_of_nobody == text_of_decider
    assert title in text_of_nobody
    assert label_of_tab in text_of_nobody


def test_a_label_that_the_help_cites_is_the_text_of_the_tab_in_the_catalog(
    decider, settings
):
    settings.LANGUAGE_CODE = "fr"

    page = page_of(decider, HELP)

    assert "«\u00a0Appels à mon nom\u00a0»" in page
    assert ">Appels à mon nom</a>" in page


def test_the_link_is_at_the_same_place_on_each_page_of_the_inbox(decider, settings):
    settings.LANGUAGE_CODE = "en"
    call = arrive()
    paths = [
        reverse(f"reststroke_inbox:{name}")
        for name in ("list", "decided", "history", "mine", "rules", "notifications")
    ]
    paths += [url("decision", call), url("stop_agent", call)]

    zones = {path: link_zone(page_of(decider, path)) for path in paths}

    assert len(set(zones.values())) == 1
    assert f'href="{HELP}"' in zones[paths[0]]
    assert 'target="_blank"' in zones[paths[0]]
    assert "Help (opens in a new tab)" in zones[paths[0]]


def test_the_help_page_marks_its_own_link_as_the_current_page_in_the_same_place(
    decider, settings
):
    settings.LANGUAGE_CODE = "fr"

    zone = link_zone(page_of(decider, HELP))

    assert f'href="{HELP}" aria-current="page">Aide</a>' in zone
    assert "target" not in zone


def test_the_link_shows_to_nobody_who_is_not_signed_in_and_nothing_fails():
    request = RequestFactory().get("/inbox/")
    request.user = AnonymousUser()

    page = render_to_string("reststroke/sign_in_refused.html", request=request)
    other = render_to_string("reststroke/base.html", {"tabs": []}, request=request)

    assert HELP not in page
    assert HELP not in other


def test_the_link_does_not_show_on_the_page_that_refuses_a_sign_in_way(
    settings, decider
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    client = signed_in_client(settings, decider, LOCAL)

    response = client.get(HELP)

    assert response.status_code == 403
    assert HELP not in response.content.decode()


def test_the_link_does_not_show_and_nothing_fails_on_a_site_without_the_inbox(
    settings, decider
):
    settings.ROOT_URLCONF = "no_inbox_urls"
    request = RequestFactory().get("/admin/")
    request.user = decider

    page = render_to_string("reststroke/base.html", {"tabs": []}, request=request)

    assert 'class="reststroke-account"' in page
    assert "Help" not in page
