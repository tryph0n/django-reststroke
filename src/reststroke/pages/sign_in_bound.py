"""The bound of the inbox: a sign-in way that the host does not name opens no page.

``sign_in_bound`` goes after ``login_required`` on each view of
``reststroke.inbox_urls``, except ``decision_page``, which checks inline so that
an acceptance or a refusal POST reaches ``decide()``. A person who is not signed
in still goes to the sign-in, and a signed-in session whose way
``sign_in_allowed()`` refuses gets ``sign_in_refused()``, the same 403 on each
page, with no data of reststroke.
"""

from collections.abc import Callable
from functools import wraps

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils.cache import add_never_cache_headers

from reststroke.sign_in_ways import sign_in_allowed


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
    response = render(request, "reststroke/inbox/sign_in_refused.html", status=403)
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
