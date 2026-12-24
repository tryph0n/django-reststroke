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

from django.conf import settings
from django.contrib import auth
from django.db import transaction
from django.http import HttpRequest
from django.utils.module_loading import import_string

from reststroke.utils.log_fields import Event, log_fields

logger = logging.getLogger(__name__)

# The request comes from a session whose sign-in way the host does not allow to
# open the pages of reststroke, or the check of the host failed. A decision
# refused for this reason has this code in its audit entry.
SIGN_IN_WAY_NOT_ALLOWED = "sign_in_way_not_allowed"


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
