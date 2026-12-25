"""The sign-in ways that open the pages of reststroke.

The host names them with ``RESTSTROKE_PERSON_SIGN_IN_BACKENDS``,
``RESTSTROKE_PERSON_SIGN_IN_CHECK`` or both. With no setting, every Django
sign-in opens every page. With a setting, a session that signed in another way
is refused on every page, reading included, and its decisions are refused. The
check fails closed: a session that shows no allowed way, or an error of the
function of the host, refuses the page. ``sign_in_allowed()`` is the one place
that applies the two settings.
"""

import logging
from collections.abc import Callable
from copy import copy
from typing import Any

from django.conf import settings
from django.contrib import auth
from django.contrib.admin import AdminSite
from django.db import transaction
from django.http import HttpRequest
from django.urls import NoReverseMatch, Resolver404, get_script_prefix, resolve, reverse
from django.utils.module_loading import import_string

from reststroke.utils.log_fields import Event, log_fields

logger = logging.getLogger(__name__)

# The request comes from a session whose sign-in way the host does not allow to
# open the pages of reststroke, or the check of the host failed. A decision
# refused for this reason has this code in its audit entry.
SIGN_IN_WAY_NOT_ALLOWED = "sign_in_way_not_allowed"

_CHECKS_SIGN_IN_MARK = "reststroke_checks_sign_in"


def sign_in_allowed(request: HttpRequest | None) -> bool:
    """Return True when the sign-in of the request opens the pages of reststroke.

    With neither ``RESTSTROKE_PERSON_SIGN_IN_BACKENDS`` nor
    ``RESTSTROKE_PERSON_SIGN_IN_CHECK`` the answer is True, with or without a
    request. With a setting and no request it is False: a caller that forgets
    the request is not let in. With a setting and a request, the sign-in needs
    each setting that is set:

    - ``RESTSTROKE_PERSON_SIGN_IN_BACKENDS``: the backend that Django stores in
      the session is one of these dotted paths.
    - ``RESTSTROKE_PERSON_SIGN_IN_CHECK``: the dotted path of
      ``function(request)``, which returns True when the sign-in is allowed. It
      tells apart the sign-ins that share one backend, for example the ones of
      django-allauth (see its ``get_authentication_records()``). Any other
      result than True, and any error, refuse; a log line gives the type of the
      error only. It runs in a savepoint, so an error of the database does not
      abort the transaction of the caller, for example ``decide()`` under the
      lock of the call.

    Args:
        request: The request of the person, or None.
    """
    backends = getattr(settings, "RESTSTROKE_PERSON_SIGN_IN_BACKENDS", None)
    check = getattr(settings, "RESTSTROKE_PERSON_SIGN_IN_CHECK", None)
    if backends is None and check is None:
        return True
    if request is None:
        return False
    if backends is not None and _session_backend(request) not in backends:
        return False
    return check is None or _host_allows(check, request)


def mark_checks_sign_in(view: Callable[..., Any]) -> None:
    """Mark a view as the one that checks the sign-in way itself.

    ``ShownNamesAdmin`` marks the view of each URL named in
    ``sign_in_checked_in_view``; ``sign_in_allowed_in_admin()`` reads the mark.
    """
    setattr(view, _CHECKS_SIGN_IN_MARK, True)


def sign_in_allowed_in_admin(request: HttpRequest, admin_site: AdminSite) -> bool:
    """Return True when the admin site of the recipe lets the sign-in of the request in.

    ``has_permission()`` of an admin site that binds the whole admin returns
    ``super().has_permission(request) and sign_in_allowed_in_admin(request,
    self)``. The answer is True for a request that resolved, in the namespace
    of that site, to a view that ``ShownNamesAdmin`` marked because its URL is
    named in ``sign_in_checked_in_view``: such a view asks the sign-in way
    itself and audits a refused decision. For any other request, a request
    with no resolved URL included, the answer is ``sign_in_allowed(request)``,
    so a URL of the host that has the name of such a URL does not get through.

    Args:
        request: The request of the person.
        admin_site: The admin site that asks, usually ``self``.
    """
    match = request.resolver_match
    if (
        match is not None
        and match.namespace == admin_site.name
        and getattr(match.func, _CHECKS_SIGN_IN_MARK, False)
    ):
        return True
    return sign_in_allowed(request)


def sign_out_url(request: HttpRequest | None) -> str | None:
    """Return the URL whose POST signs the person of the request out, or None.

    The URL named ``logout`` when it resolves: a sign-out view of the host
    signs out any session. Else the logout of the admin site, only when that
    site lets the session in, asked as for the logout URL: ``admin_view()`` of
    Django sends a session that its ``has_permission()`` refuses from that
    logout to the admin index, still signed in. The copy of the request keeps
    its method, ``GET`` or ``POST``, so a ``has_permission()`` that reads it
    can answer otherwise on the real logout POST. With no request, no URL: the
    form of the header could carry no CSRF token.

    Args:
        request: The request of the page, or None.
    """
    if request is None:
        return None
    try:
        return reverse("logout")
    except NoReverseMatch:
        pass
    try:
        url = reverse("admin:logout")
    except NoReverseMatch:
        return None
    path_info = "/" + url.removeprefix(get_script_prefix())
    try:
        match = resolve(path_info)
    except Resolver404:
        return None
    site = getattr(match.func, "admin_site", None)
    if site is None:
        return None
    as_logout = copy(request)
    as_logout.path = url
    as_logout.path_info = path_info
    as_logout.resolver_match = match
    return url if site.has_permission(as_logout) else None


def _session_backend(request: HttpRequest) -> str | None:
    session = getattr(request, "session", None)
    if session is None:
        return None
    return session.get(auth.BACKEND_SESSION_KEY)


def _host_allows(path: str, request: HttpRequest) -> bool:
    try:
        with transaction.atomic():
            return import_string(path)(request) is True
    # Any error of the function of the host refuses the request.
    except Exception as error:  # noqa: BLE001
        logger.warning(
            "the check of the sign-in way failed (%s): the request is refused with %s",
            type(error).__name__,
            SIGN_IN_WAY_NOT_ALLOWED,
            extra=log_fields(
                Event.SIGN_IN_CHECK_FAILED,
                error_type=type(error).__name__,
                code=SIGN_IN_WAY_NOT_ALLOWED,
            ),
        )
        return False
