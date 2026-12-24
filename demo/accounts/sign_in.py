"""The sign-in ways that open the pages of reststroke, with DEMO_ALLAUTH_SIGN_IN on.

``RESTSTROKE_PERSON_SIGN_IN_CHECK`` names ``may_sign_in``: the function of
``doc/how-to/person-sign-in-ways.md`` for django-allauth, with its optional
branch, where a provider sign-in of an account with no usable password, or a
local password with a second factor of ``allauth.mfa``, opens the pages.
"""

from allauth.account.authentication import get_authentication_records


def may_sign_in(request):
    """Return True when the sign-in of the request opens the pages of reststroke."""
    records = get_authentication_records(request, request.user)
    methods = {record["method"] for record in records}
    if (
        "socialaccount" in methods
        and "password" not in methods
        and not request.user.has_usable_password()
    ):
        return True
    return "password" in methods and "mfa" in methods
