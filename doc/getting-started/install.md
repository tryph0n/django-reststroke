# Install in your project

This page adds reststroke to a Django project. To see it work first, follow the [tutorial](tutorial.md).

## Requirements

- Python 3.12 or later.
- Django 6.1 (`django>=6.1,<6.3` in `pyproject.toml`).
- The demo and the CI tests run on PostgreSQL, with `USE_TZ = True`.

## 1. Install the package

```sh
pip install django-reststroke
```

On the machine where the gate runs, install the extra `gate`, which adds the packages of the gate:

```sh
pip install "django-reststroke[gate]"
```

## 2. Add the app

In the settings of your project:

```python
INSTALLED_APPS = [
    # ...
    "reststroke",
]
```

## 3. Include the URLs

In the root URL configuration, as the demo does (`demo/config/urls.py`):

```python
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("reststroke/", include("reststroke.urls")),
    path("inbox/", include("reststroke.inbox_urls")),
]
```

- `reststroke.urls` is the interface that the gate calls. Choose its prefix: the gate uses the address of that prefix as its `reststroke_url`, for example `http://127.0.0.1:8000/reststroke/`. Each route there answers only a known gate ([ADR-004, "Transport and URLs"](../adr/004-gate-interface.md#transport-and-urls)).
- `reststroke.inbox_urls` holds the pages of the inbox, where the people who decide read and decide the calls. These pages need the session, authentication, messages and CSRF middleware, the messages context processor, and a `LOGIN_URL`. The demo sets them in `demo/config/settings.py`:

```python
MIDDLEWARE = [
    # ...
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    # ...
]

TEMPLATES = [
    {
        # ...
        "OPTIONS": {
            "context_processors": [
                # ...
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

LOGIN_URL = "admin:login"
```

## 4. Create the tables

```sh
python manage.py migrate
```

Output: `Applying reststroke.<migration>... OK` for each migration of reststroke.

## 5. Let the gate in

reststroke answers only a gate whose key it knows: the hash of the key must be in the setting `RESTSTROKE_GATE_KEY_HASHES`. When the list is empty or unset, reststroke answers no gate. To make the key, add its hash and start the gate, follow [Run the gate and add an agent](../how-to/gate-and-agent.md).

## 6. Expire the calls every minute

A call that waits for a person has a deadline: 24 hours after its arrival (`RESTSTROKE_DEADLINE_SECONDS` in the settings, a number of seconds, changes it). After the deadline the call can only be refused, and the gate drops the handle of the call: an agent that comes back with it gets the error `call_expired`. The gate reports the outcome of each call that it forwards; a forwarded call with no report one hour after its forward gets the outcome "unknown" (`RESTSTROKE_OUTCOME_SECONDS`, a number of seconds, changes the delay). See [Settings](../reference/settings.md).

The command `expire_calls` moves the calls past their deadline to "expired" and gives the late outcomes "unknown":

```sh
python manage.py expire_calls
```

Output: `Expired calls: <n>, unknown outcomes: <m>`. The gate then gets `no` with the reason `deadline_passed`.

On a host, cron runs the command every minute. Add this line with `crontab -e`, with your paths (`command -v uv` gives the path of uv):

```
* * * * * cd /path/to/django-reststroke && /path/to/uv run --locked --env-file .env python demo/manage.py expire_calls >> /path/to/expire_calls.log 2>&1
```

This line runs the demo project of a clone of the repository. cron starts the command with almost no environment variables and keeps no output. `--env-file .env` loads the variables of the app, and `>> /path/to/expire_calls.log 2>&1` keeps the summary line and the errors. In another project, use its `manage.py` and its environment file.

The demo in Docker runs `expire_calls` every minute in its `scheduler` service (`compose.yaml`).
