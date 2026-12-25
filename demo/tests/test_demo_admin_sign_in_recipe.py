"""The recipe of the how-to that binds the whole admin to the sign-in ways.

The tests write the code blocks of the page as the files that they name and
import them, so a change that breaks the recipe fails here. A project applies
the recipe with its ``AdminConfig``, which Django reads once at the start; the
tests swap the class of the default admin site for the class that the
``AdminConfig`` of the recipe names.
"""

import re
import sys
from importlib import import_module
from pathlib import Path

import pytest
from demo_arrivals import make_waiting_call
from demo_users import superuser
from django.contrib import admin
from django.contrib.admin.apps import AdminConfig
from django.test import Client, override_settings
from django.urls import reverse
from django.utils.module_loading import import_string
from test_demo_allauth_sign_in import ALLAUTH_ON

from reststroke.models import AuditEntry
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

PAGE = Path(__file__).resolve().parents[2] / "doc" / "how-to" / "person-sign-in-ways.md"
HEADING = "## 6. Optional: bind the whole admin\n"
ALLOWED = "accounts.backends.EmailBackend"
OTHER = "django.contrib.auth.backends.ModelBackend"


def write_recipe(folder):
    """Write each Python block of the recipe to the file that its first line names.

    Returns:
        The dotted names of the modules, in the order of the page.
    """
    section = PAGE.read_text().split(HEADING)[1].split("\n## ")[0]
    names = []
    for block in re.findall(r"```python\n(.*?)```", section, re.DOTALL):
        path = folder / re.match(r"# (\S+\.py)\n", block)[1]
        path.parent.mkdir(exist_ok=True)
        path.write_text(block)
        names.append(".".join(path.relative_to(folder).with_suffix("").parts))
    return names


@pytest.fixture(autouse=True)
def _recipe_on(tmp_path, monkeypatch):
    names = write_recipe(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    config = next(
        value
        for name in names
        for value in vars(import_module(name)).values()
        if isinstance(value, type)
        and issubclass(value, AdminConfig)
        and value is not AdminConfig
    )
    monkeypatch.setattr(admin.site, "__class__", import_string(config.default_site))
    with override_settings(
        AUTHENTICATION_BACKENDS=[ALLOWED, OTHER],
        RESTSTROKE_PERSON_SIGN_IN_BACKENDS=[ALLOWED],
        RESTSTROKE_PERSON_SIGN_IN_CHECK=None,
    ):
        yield
    package = names[0].split(".")[0]
    for name in [n for n in sys.modules if n.split(".")[0] == package]:
        del sys.modules[name]


def signed_in(backend):
    client = Client()
    client.force_login(superuser("boss@entreprise.example"), backend=backend)
    return client


def assert_admin_login(response):
    assert response.status_code == 200
    assert response.request["PATH_INFO"] == reverse("admin:login")
    assert "admin/login.html" in [template.name for template in response.templates]


# The index and the pages of the models of the host stop at the same
# admin_view() of the site; a page of reststroke passes its own bound first.
@pytest.mark.parametrize(
    "page",
    [
        pytest.param("admin:index", id="index-with-my-actions"),
        pytest.param("admin:reststroke_call_changelist", id="page-of-reststroke"),
    ],
)
def test_a_superuser_of_another_way_gets_the_admin_login(page):
    response = signed_in(OTHER).get(reverse(page), follow=True)

    assert_admin_login(response)


def test_with_the_admin_login_of_django_allauth_the_login_shows_with_no_loop():
    with ALLAUTH_ON:
        response = signed_in(OTHER).get(reverse("admin:index"), follow=True)

        assert_admin_login(response)


def test_a_superuser_of_an_allowed_way_opens_a_page_of_reststroke():
    response = signed_in(ALLOWED).get(reverse("admin:reststroke_call_changelist"))

    assert response.status_code == 200
    assert "admin/change_list.html" in [t.name for t in response.templates]


def test_a_decision_post_of_another_way_gets_the_403_and_is_audited():
    call = make_waiting_call()
    entries = AuditEntry.objects.filter(call=call).count()

    response = signed_in(OTHER).post(
        reverse("admin:reststroke_call_accept", args=[call.pk]),
        {"fingerprint": call.compute_fingerprint()},
    )

    assert response.status_code == 403
    assert "reststroke/sign_in_refused.html" in [t.name for t in response.templates]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert AuditEntry.objects.filter(call=call).count() == entries + 1
    assert AuditEntry.objects.filter(call=call).last().reason_code == (
        "sign_in_way_not_allowed"
    )
