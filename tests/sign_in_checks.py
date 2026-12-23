"""Backends and checks of the host for the tests of the sign-in ways.

``SharedBackend`` stands for the one backend of django-allauth, and ``way_is_idp``
for the read of its authentication records: the sign-in way sits in the session.
"""

from django.contrib.auth.backends import ModelBackend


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


def way_is_idp(request):
    return request.session.get("way") == "idp"


def raises(request):
    raise RuntimeError("the identity provider is down")


def says_yes_loudly(request):
    return "yes"
