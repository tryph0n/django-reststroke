"""The sign-in ways that may decide, with the setting DEMO_ALLAUTH_SIGN_IN on.

``RESTSTROKE_DECIDING_CHECK`` names ``may_decide``: the variant of
``doc/how-to/sign-in-ways-that-decide.md`` for django-allauth, where a provider
sign-in of an account with no usable password, or a local password with a second
factor of ``allauth.mfa``, may decide.
"""

from allauth.account.authentication import get_authentication_records


def may_decide(request):
    """Return True when the sign-in of the request may decide a call."""
    records = get_authentication_records(request, request.user)
    methods = {record["method"] for record in records}
    if (
        "socialaccount" in methods
        and "password" not in methods
        and not request.user.has_usable_password()
    ):
        return True
    return "password" in methods and "mfa" in methods
