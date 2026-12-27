"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from accounts.forms import AdminSignInForm, SignInForm
from allauth.account import views as allauth_views
from allauth.account.decorators import secure_admin_login
from allauth.account.models import EmailAddress
from allauth.account.urls import urlpatterns as allauth_account_urls
from allauth.mfa.base.urls import urlpatterns as allauth_mfa_urls
from allauth.mfa.models import Authenticator
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from django.views.decorators.http import require_GET
from django.views.generic import RedirectView

admin.site.login_form = AdminSignInForm
# The demo signs in with User.email; the addresses of django-allauth are not used.
admin.site.unregister(EmailAddress)
# The factors are made by seed_demo and by the command add_totp_factor; the admin
# page of an authenticator would show the secret of a factor in clear.
admin.site.unregister(Authenticator)

# Only the sign-in routes of django-allauth: no sign-up, and no page that
# changes an address or a password, which the demo users share; and only the
# page that asks for the code of the second factor, not the pages that add,
# remove or list the factors.
ALLAUTH_URL_NAMES = {"account_login", "account_logout", "account_inactive"}
ALLAUTH_URLS = [p for p in allauth_account_urls if p.name in ALLAUTH_URL_NAMES]
ALLAUTH_MFA_URLS = [p for p in allauth_mfa_urls if p.name == "mfa_authenticate"]


def build_urlpatterns(allauth_sign_in):
    """Route the sign-in views of Django, or those of django-allauth.

    With django-allauth, no Django login view stays: a session ended by a plain
    login view could skip the steps that django-allauth records. The admin login
    takes no password: it sends a person who is not signed in to the sign-in of
    django-allauth, and ``require_GET`` refuses a post from a staff member who
    is already signed in. The route is before ``admin.site.urls``, so that
    ``admin.site`` itself stays as it is for the other mode. In each mode, ``/``
    leads to the inbox, which asks for the sign-in itself.
    """
    if allauth_sign_in:
        sign_in = [
            path(
                "admin/login/",
                secure_admin_login(require_GET(admin.site.login)),
            ),
            # The inbox page reaches the logout view by this name.
            path("accounts/logout/", allauth_views.logout, name="logout"),
            path("accounts/", include(ALLAUTH_URLS)),
            path("accounts/2fa/", include(ALLAUTH_MFA_URLS)),
        ]
    else:
        sign_in = [
            path(
                "accounts/login/",
                auth_views.LoginView.as_view(authentication_form=SignInForm),
                name="login",
            ),
            path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
        ]
    return [
        path("", RedirectView.as_view(pattern_name="reststroke_inbox:list")),
        *sign_in,
        # The control of the language posts to the view set_language.
        path("i18n/", include("django.conf.urls.i18n")),
        path("admin/", admin.site.urls),
        path("reststroke/", include("reststroke.urls")),
        path("inbox/", include("reststroke.inbox_urls")),
    ]


urlpatterns = build_urlpatterns(settings.DEMO_ALLAUTH_SIGN_IN)
