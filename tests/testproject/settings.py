"""Settings of the tests of reststroke.

They hold what the tests rely on: PostgreSQL (reststroke locks rows with
``select_for_update()``), French texts, the Paris time zone, and the URL names
and prefixes of the pages of a host. They read no ``DJANGO_*`` variable. The
test user model and the test gate key are in this folder.
"""

import os

SECRET_KEY = "test-only-not-a-secret"

DEBUG = False

ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "reststroke",
    "testproject",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "testproject.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "NAME": os.environ.get("POSTGRES_DB", "reststroke"),
        "USER": os.environ.get("POSTGRES_USER", "reststroke"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
    }
}

AUTH_USER_MODEL = "testproject.User"

# The hash of the key in ``gate.key``, which sits next to this file: the test
# key is not a secret. Make another with ``manage.py new_gate_key <file>``.
RESTSTROKE_GATE_KEY_HASHES = [
    "10a359df4181fda045357a3e2a3f4448b6077a763acd89d0065d6151f10978d2",
]

LANGUAGE_CODE = "fr-fr"

TIME_ZONE = "Europe/Paris"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "reststroke_inbox:list"
LOGOUT_REDIRECT_URL = "login"

USE_I18N = True

USE_TZ = True

STATIC_URL = "static/"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
