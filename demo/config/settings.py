"""Settings of the demo project.

Values that change between environments, and all secrets, come from
environment variables. ``.env.example`` at the repository root lists and
explains each one.

Reference: https://docs.djangoproject.com/en/6.1/ref/settings/
"""

import os
from pathlib import Path

import django
from demo_language import UnknownLanguage
from demo_language import language as demo_language
from django.core.exceptions import ImproperlyConfigured

from config.utils.env import env_bool, env_list

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = env_bool("DJANGO_DEBUG")

# On: every sign-in goes through django-allauth (the sign-in page and the admin
# login), as the docs ask of a host that names the sign-in ways that open the
# pages of reststroke. Off: the sign-in views of Django, as before. The apps of
# django-allauth are loaded in both cases; only the URLs, LOGIN_URL (and
# LOGOUT_REDIRECT_URL with it) and RESTSTROKE_PERSON_SIGN_IN_CHECK change.
DEMO_ALLAUTH_SIGN_IN = env_bool("DEMO_ALLAUTH_SIGN_IN")

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY.strip():
    if not DEBUG:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY is empty or not set. It is required when "
            "DJANGO_DEBUG is false. Set it to a long random value (see "
            ".env.example), or set DJANGO_DEBUG=true for local development."
        )
    # Fixed, not random: sessions survive reloads and all processes share it.
    SECRET_KEY = "django-insecure-debug-only"

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "reststroke",
    "accounts",
    "billing",
    # After "accounts": its templates replace those of django-allauth.
    "allauth",
    "allauth.account",
    "allauth.mfa",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "config.middleware.StartLanguageMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
]

# Django 5.2 has no CSP (added in 6.0): there the demo sends no policy, and the
# test that reads the header is skipped.
CSP_SUPPORTED = django.VERSION >= (6, 0)

if CSP_SUPPORTED:
    from django.utils.csp import CSP

    MIDDLEWARE.append("django.middleware.csp.ContentSecurityPolicyMiddleware")
    # No page of the demo needs an inline script or an inline style. The nonce
    # is for the admin, which puts it on its own scripts and styles: it needs
    # the context processor "django.template.context_processors.csp" below.
    SECURE_CSP = {
        "default-src": [CSP.SELF],
        "script-src": [CSP.SELF, CSP.NONCE],
        "style-src": [CSP.SELF, CSP.NONCE],
        "img-src": [CSP.SELF],
        "object-src": [CSP.NONE],
        "base-uri": [CSP.NONE],
        "form-action": [CSP.SELF],
        "frame-ancestors": [CSP.NONE],
    }

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
            + (["django.template.context_processors.csp"] if CSP_SUPPORTED else []),
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "NAME": os.environ.get("POSTGRES_DB", "reststroke"),
        "USER": os.environ.get("POSTGRES_USER", "reststroke"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
    }
}

# Set before the first migration: a database migrated with another user model
# does not accept a change of this value.
AUTH_USER_MODEL = "accounts.User"

# The only backend: ModelBackend left in the list would still accept a value
# that is not an address.
AUTHENTICATION_BACKENDS = ["accounts.backends.EmailBackend"]

# django-allauth signs in by address: the user model has no username, and the
# demo users and their groups come from seed_demo, so nobody signs up.
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_SIGNUP_ENABLED = False
ACCOUNT_EMAIL_VERIFICATION = "none"

# The second factor is an authenticator app (TOTP), made by seed_demo and by
# add_totp_factor. MFA_TOTP_ISSUER is set because these commands have no request
# to read a site name from.
# No recovery codes, no security keys, no "trust this browser" (MFA_TRUST_ENABLED
# stays off), and no bypass code (MFA_TOTP_INSECURE_BYPASS_CODE stays unset: with
# DEBUG on it ends any sign-in).
MFA_SUPPORTED_TYPES = ["totp"]
MFA_TOTP_ISSUER = "reststroke demo"

# With the sign-in through django-allauth, only the sign-ins that
# accounts.sign_in.may_sign_in allows open the pages of reststroke: a local
# password with a second factor. With the setting off, no setting names the
# sign-in ways: every sign-in opens them, as before.
if DEMO_ALLAUTH_SIGN_IN:
    RESTSTROKE_PERSON_SIGN_IN_CHECK = "accounts.sign_in.may_sign_in"

# The hash of the key of each gate that may call reststroke: the demo gate
# reads its key from docker/demo/gate.key, which is not a secret. Make the key
# of another gate with: python manage.py new_gate_key <file>
RESTSTROKE_GATE_KEY_HASHES = [
    "761e8d823d4aeb229d1948275158189b38620a8ded2421e39df21de40ef1c1f4",
]

# Who can see the target of each tool that names a record: a call on an invoice
# that the requester cannot see is refused at entry.
RESTSTROKE_TARGET_VISIBILITY = {
    "billing/read_invoice_note": "billing.visibility.can_see_invoice",
    "billing/issue_credit_note": "billing.visibility.can_see_invoice",
    "billing/send_reminder": "billing.visibility.can_see_invoice",
}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# The language of the start: DEMO_LANGUAGE, "fr" or "en", French when absent or
# empty (demo_language.py). The screens, the emails, the data and the programs
# of the demo all follow it, so that a demo is in one language.
try:
    DEMO_LANGUAGE = demo_language()
except UnknownLanguage as error:
    raise ImproperlyConfigured(str(error)) from None

# The screens come in French and in English: reststroke, Django and
# django-allauth ship both, and the demo has its own catalog in locale/ (French
# translation of its English texts). A person who has not clicked the control
# gets the language of the start, not the one of the browser
# (config.middleware.StartLanguageMiddleware).
LANGUAGE_CODE = DEMO_LANGUAGE

# Each language is named in itself: the control that switches to it is read by a
# person who may not read the present page.
LANGUAGES = [("fr", "Français"), ("en", "English")]

LOCALE_PATHS = [BASE_DIR / "locale"]

# One cookie for each language of the start. The cookie lives for a year on the
# same address, so a click made in a French demo must not reach an English one
# (and the other way round): their data are in one language.
LANGUAGE_COOKIE_NAME = f"django_language_{DEMO_LANGUAGE}"

# One year. A session cookie would end with the browser, and the choice has to
# stay for the next visits.
LANGUAGE_COOKIE_AGE = 60 * 60 * 24 * 365

TIME_ZONE = "Europe/Paris"

# Every demo user signs in at the page of the project: the admin login lets in
# only staff users, and the staff users keep it for the admin. Without
# LOGOUT_REDIRECT_URL, the logout view shows the logged-out page of the admin.
LOGIN_URL = "account_login" if DEMO_ALLAUTH_SIGN_IN else "login"
LOGIN_REDIRECT_URL = "reststroke_inbox:list"
LOGOUT_REDIRECT_URL = LOGIN_URL

USE_I18N = True

USE_TZ = True

STATIC_URL = "static/"

# The console backend is for development only (check --deploy, mail.E001).
# Outside debug, sending email fails (no SMTP host): the receivers of
# billing/notifications.py then fail, and reststroke logs the error.
_MAIL_BACKEND = (
    "django.core.mail.backends.console.EmailBackend"
    if DEBUG
    else "django.core.mail.backends.smtp.EmailBackend"
)
if django.VERSION >= (6, 1):
    MAILERS = {"default": {"BACKEND": _MAIL_BACKEND}}
else:
    # MAILERS is new in 6.1, where EMAIL_BACKEND is deprecated.
    EMAIL_BACKEND = _MAIL_BACKEND

# Django 6.0 made BigAutoField the default; the demo migrations have it.
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# The address of the demo site, for the link in the email that tells a person
# that a call waits, or reminds them of it (compose.yaml publishes the app there).
DEMO_SITE_URL = "http://127.0.0.1:8000"

# Who gets the notice when no person with a right can accept a call.
DEMO_NOTICE_RECIPIENTS = ["support@acme.example"]
