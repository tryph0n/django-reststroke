"""Backends and checks of the host for the tests of the sign-in ways.

``SharedBackend`` stands for the one backend of django-allauth, and ``way_is_idp``
for the read of its authentication records: the sign-in way sits in the session.
"""

import re

from django.contrib.auth.backends import ModelBackend
from django.db import connection
from django.test import Client

CSRF_FIELD = re.compile(r'name="csrfmiddlewaretoken" value="[^"]*"')


def the_page(response):
    """Return the text of a page without its CSRF token, which differs on each request."""
    return CSRF_FIELD.sub("", response.content.decode())


class IdentityProviderBackend(ModelBackend):
    """A backend of the host for its identity provider."""


class SharedBackend(ModelBackend):
    """One backend for each sign-in, as django-allauth does."""


LOCAL = "django.contrib.auth.backends.ModelBackend"
IDP = "sign_in_checks.IdentityProviderBackend"
SHARED = "sign_in_checks.SharedBackend"
BACKENDS = [LOCAL, IDP, SHARED]
CHECK = "sign_in_checks.way_is_idp"
RAISING_CHECK = "sign_in_checks.raises"
LOUD_CHECK = "sign_in_checks.says_yes_loudly"
BROKEN_DB_CHECK = "sign_in_checks.queries_a_missing_table"


MISSING = 987654
COUNTING_CHECK = "sign_in_checks.counts_its_calls"
CALLS = []


def counts_its_calls(request):
    CALLS.append(request.path)
    return request.session.get("way") == "idp"


def way_is_idp(request):
    return request.session.get("way") == "idp"


def raises(request):
    raise RuntimeError("the identity provider is down")


def says_yes_loudly(request):
    return "yes"


def signed_in_client(settings, user, backend, **session):
    """Return a client signed in by ``backend``, with ``session`` added to its session."""
    settings.AUTHENTICATION_BACKENDS = BACKENDS
    client = Client()
    client.force_login(user, backend=backend)
    stored = client.session
    for key, value in session.items():
        stored[key] = value
    stored.save()
    return client


def queries_a_missing_table(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM no_such_table_of_the_host")
    return True


def true_at_the_first_call_only(request):
    """Say yes once for a request, then no: the answer that changes under the lock."""
    asked_before = getattr(request, "asked_before", False)
    request.asked_before = True
    return not asked_before


LOCKED_ROWS = []


def note_locks(execute, sql, params, many, context):
    """Database wrapper that records each query that locks rows."""
    if "FOR UPDATE" in sql:
        LOCKED_ROWS.append(sql)
    return execute(sql, params, many, context)


def true_until_a_row_is_locked(request):
    """Say yes until a query locks rows: yes at the site and the page, no under the lock."""
    return not LOCKED_ROWS
