"""The sign-in bound of the inbox and the admin: an unnamed sign-in way opens no page.

``sign_in_bound`` goes after ``login_required`` on each view of
``reststroke.inbox_urls``, except ``decision_page``, which checks inline so that
an acceptance or a refusal POST reaches ``decide()``. The admin binds its URLs
with ``admin_sign_in_bound`` (see ``ShownNamesAdmin``), except the decision
pages of a call, which check inline for the same reason. A person who is not
signed in still goes to the sign-in. A signed-in session whose way
``sign_in_allowed()`` refuses gets ``sign_in_refused()``, the same 403 on each
page, with no data of reststroke. In the admin, only a session that the admin
site lets in gets it; a person whom the site does not let in goes to the
admin login.
"""

from collections.abc import Callable
from functools import wraps

from django.contrib.admin import AdminSite
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils.cache import add_never_cache_headers

from reststroke.calls.decisions import DecisionRefused
from reststroke.sign_in_ways import SIGN_IN_WAY_NOT_ALLOWED, sign_in_allowed


def sign_in_refused(request: HttpRequest) -> HttpResponse:
    """Return the 403 page: this sign-in way does not open these pages.

    The page is the same whatever the rights of the person and whether the
    object of the URL exists. It sends nowhere: a redirect to the sign-in page
    would loop with a sign-in page that sends a signed-in person back. It keeps
    the sign-out of the header, because the only way back is a new sign-in in an
    allowed way. The view returns it and never raises ``PermissionDenied``: with
    ``ATOMIC_REQUESTS``, an exception rolls back the audit entry of a refused
    decision.
    """
    response = render(request, "reststroke/sign_in_refused.html", status=403)
    add_never_cache_headers(response)
    return response


def sign_in_bound(
    view: Callable[..., HttpResponse],
) -> Callable[..., HttpResponse]:
    """Answer ``sign_in_refused()`` when the sign-in way of the request is not allowed."""

    @wraps(view)
    def bound(request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        if not sign_in_allowed(request):
            return sign_in_refused(request)
        return view(request, *args, **kwargs)

    return bound


def sign_in_allowed_for_page(request: HttpRequest) -> bool:
    """Return ``sign_in_allowed(request)``, asked once for each request.

    The index of the admin asks each model admin, and each page asks for its
    URL and for its permissions: the function of the host runs once for the
    request, not once for each question of reststroke. An admin site that calls
    ``sign_in_allowed_in_admin()`` in ``has_permission()``, as in the recipe of
    the docs, asks again with no cache. ``decide()`` does not use it: it asks again under
    the lock of the call, and ``refused_for_sign_in()`` asks again after a
    refused decision.
    """
    if not hasattr(request, "_reststroke_sign_in_allowed"):
        request._reststroke_sign_in_allowed = sign_in_allowed(request)
    return request._reststroke_sign_in_allowed


def admin_sign_in_bound(
    view: Callable[..., HttpResponse], admin_site: AdminSite
) -> Callable[..., HttpResponse]:
    """Bind an admin view that is already wrapped with ``admin_view()``.

    A person whom the admin site does not let in goes on to the sign-in of the
    admin, which ``admin_view()`` gives, as on the other admin pages. A person
    whom the site lets in, from a sign-in way that is not allowed, gets
    ``sign_in_refused()`` before the view reads the object of the URL, so that
    the answer does not tell whether it exists.
    """

    @wraps(view)
    def bound(request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        if (
            request.user.is_authenticated
            and admin_site.has_permission(request)
            and not sign_in_allowed_for_page(request)
        ):
            return sign_in_refused(request)
        return view(request, *args, **kwargs)

    return bound


def refused_for_sign_in(refused: DecisionRefused, request: HttpRequest) -> bool:
    """Return True when a refused decision gets ``sign_in_refused()``.

    The way is refused under the lock, or it is refused now although it passed
    there: a right that fails first, or a host function that changes, must not
    show the person another page.
    """
    return refused.reason_code == SIGN_IN_WAY_NOT_ALLOWED or not sign_in_allowed(
        request
    )
