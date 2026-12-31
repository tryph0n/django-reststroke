"""The navigation zones of the inbox pages each have their own name."""

import re

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse
from inbox_helpers import arrive
from requesters import make_known
from tools import client_of, person, search_tool, superuser

from reststroke.pages.inbox import ROWS_PER_PAGE

pytestmark = pytest.mark.django_db

NAMES = {
    "en": {"tabs": "Inbox", "path": "Breadcrumb", "pages": "Result pages"},
    "fr": {
        "tabs": "Boîte de réception",
        "path": "Fil d’Ariane",
        "pages": "Pages de résultats",
    },
}


def nav_names(page):
    """Return the aria-label of each nav of a page, None for a nav with no name."""
    names = []
    for attributes in re.findall(r"<nav\b([^>]*)>", page):
        label = re.search(r'aria-label="([^"]*)"', attributes)
        names.append(label.group(1) if label else None)
    return names


@pytest.fixture
def decider():
    tool = search_tool()
    make_known(tool, call_right=False)
    user = person("decider", tool)
    user.user_permissions.add(Permission.objects.get(codename="stop_agent"))
    return user


@pytest.mark.parametrize("language", ["en", "fr"])
def test_the_tabs_the_path_and_the_page_numbers_each_have_a_name(
    decider, settings, language
):
    settings.LANGUAGE_CODE = language
    names = NAMES[language]
    call = arrive()
    root = superuser("root")
    for number in range(ROWS_PER_PAGE):
        person(f"user{number:03}")

    decision = client_of(decider).get(
        reverse("reststroke_inbox:decision", args=[call.pk])
    )
    stop = client_of(decider).get(
        reverse("reststroke_inbox:stop_agent", args=[call.pk])
    )
    paged = client_of(root).get(reverse("reststroke_inbox:notifications"))

    assert nav_names(decision.content.decode()) == [names["tabs"], names["path"]]
    assert nav_names(stop.content.decode()) == [names["tabs"], names["path"]]
    assert nav_names(paged.content.decode()) == [names["tabs"], names["pages"]]
