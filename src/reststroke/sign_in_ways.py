"""The sign-in ways that may decide a call.

The host names them with ``RESTSTROKE_DECIDING_BACKENDS``,
``RESTSTROKE_DECIDING_CHECK`` or both. With no setting, every Django sign-in
decides. With a setting, a decision from a session that signed in another way
is refused. The check fails closed: a session that shows no allowed way, or an
error of the function of the host, refuses the decision.
"""

import logging
from collections.abc import Sequence

from django.conf import settings
from django.contrib import auth
from django.db import transaction
from django.http import HttpRequest
from django.utils.module_loading import import_string

from reststroke.utils.log_fields import Event, log_fields

logger = logging.getLogger(__name__)

# The decision came from a session whose sign-in way the host does not allow to
# decide, or the check of the host failed.
SIGN_IN_WAY_NOT_ALLOWED = "sign_in_way_not_allowed"


def deciding_backends() -> Sequence[str] | None:
    """Return the backend paths that may decide, or None when the setting is absent."""
    return getattr(settings, "RESTSTROKE_DECIDING_BACKENDS", None)


def deciding_check() -> str | None:
    """Return the dotted path of the check of the host, or None when it is absent."""
    return getattr(settings, "RESTSTROKE_DECIDING_CHECK", None)


def sign_in_refusal(request: HttpRequest | None) -> str | None:
    """Return ``SIGN_IN_WAY_NOT_ALLOWED`` when the sign-in of the request may not decide.

    With neither ``RESTSTROKE_DECIDING_BACKENDS`` nor ``RESTSTROKE_DECIDING_CHECK``
    the answer is None, with or without a request. With a setting and no request
    it is the refusal: a caller that forgets the request is not let in.
    With a setting and a request, the decision needs each setting that is set:

    - ``RESTSTROKE_DECIDING_BACKENDS``: the backend that Django stores in the
      session is one of these dotted paths.
    - ``RESTSTROKE_DECIDING_CHECK``: the dotted path of ``function(request)``,
      which returns True when the sign-in may decide. It tells apart the sign-ins
      that share one backend, for example the ones of django-allauth (see its
      ``get_authentication_records()``). Any other result than True, and any
      error, refuse the decision; a log line gives the type of the error only.
      It runs in a savepoint inside the transaction of ``decide()``, under the lock
      of the call, so an error of the database does not abort that transaction.

    Args:
        request: The request of the person who decides, or None.
    """
    backends = deciding_backends()
    check = deciding_check()
    if backends is None and check is None:
        return None
    if request is None:
        return SIGN_IN_WAY_NOT_ALLOWED
    if backends is not None and _session_backend(request) not in backends:
        return SIGN_IN_WAY_NOT_ALLOWED
    if check is not None and not _host_allows(check, request):
        return SIGN_IN_WAY_NOT_ALLOWED
    return None


def _session_backend(request: HttpRequest) -> str | None:
    session = getattr(request, "session", None)
    if session is None:
        return None
    return session.get(auth.BACKEND_SESSION_KEY)


def _host_allows(path: str, request: HttpRequest) -> bool:
    try:
        with transaction.atomic():
            return import_string(path)(request) is True
    # Any error of the function of the host refuses the decision.
    except Exception as error:  # noqa: BLE001
        logger.warning(
            "the check of the sign-in way failed (%s): the decision is refused with %s",
            type(error).__name__,
            SIGN_IN_WAY_NOT_ALLOWED,
            extra=log_fields(
                Event.SIGN_IN_CHECK_FAILED,
                error_type=type(error).__name__,
                code=SIGN_IN_WAY_NOT_ALLOWED,
            ),
        )
        return False
