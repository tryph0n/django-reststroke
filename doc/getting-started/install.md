# Install in your project

This page adds reststroke to a Django project. To see it work first, follow the [tutorial](tutorial.md).

## Requirements

- Python 3.12 or later.
- Django 5.2 (long-term support) or 6.1 (`django>=5.2,!=6.0.*,<6.3` in `pyproject.toml`). Django 6.0 is excluded: its support ends in April 2027 and no CI cell tests it. Django 5.2 runs on Python 3.12 to 3.14, the newest Python that it supports; with Django 6.1, the CI tests Python 3.12 and 3.15.
- The demo and the CI tests run on PostgreSQL, with `USE_TZ = True`. Both are required in your project:
  - Use PostgreSQL as the default database. On SQLite, `select_for_update()` has no effect, so the locks that reststroke takes do not hold ([Django, `select_for_update()`](https://docs.djangoproject.com/en/6.1/ref/models/querysets/#select-for-update)).
  - Keep `USE_TZ = True`, which is the default of Django ([Django, `USE_TZ`](https://docs.djangoproject.com/en/6.1/ref/settings/#use-tz)). With `USE_TZ = False`, Django gives naive datetimes. Then the start of the day for the daily limits ([`start_of_day`](https://github.com/tryph0n/django-reststroke/blob/369b746fd7b6047ae10355bc8846f837d447ab4c/src/reststroke/utils/days.py#L8-L12), used in [`arrivals.py`](https://github.com/tryph0n/django-reststroke/blob/369b746fd7b6047ae10355bc8846f837d447ab4c/src/reststroke/arrivals.py#L69) and [`arrivals.py`](https://github.com/tryph0n/django-reststroke/blob/369b746fd7b6047ae10355bc8846f837d447ab4c/src/reststroke/arrivals.py#L92)), the fingerprint of a call ([`fingerprint.py`](https://github.com/tryph0n/django-reststroke/blob/369b746fd7b6047ae10355bc8846f837d447ab4c/src/reststroke/utils/fingerprint.py#L27-L30), which refuses a naive datetime) and the deadline that the admin shows ([`admin.py`](https://github.com/tryph0n/django-reststroke/blob/369b746fd7b6047ae10355bc8846f837d447ab4c/src/reststroke/admin.py#L522)) raise `ValueError`. The agent then gets an HTTP 500, with no hint of the cause.

## 1. Install the package

```sh
pip install django-reststroke
```

PostgreSQL needs a driver: add `psycopg[binary]` ([Django, PostgreSQL notes](https://docs.djangoproject.com/en/6.1/ref/databases/#postgresql-notes)).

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

- `reststroke.urls` is the interface that the gate calls. Choose its prefix: the gate uses the address of that prefix as its `reststroke_url`, for example `http://127.0.0.1:8000/reststroke/`. Each route there answers only a known gate ([ADR-004, "Transport and URLs"](../adr/004-gate-interface.md#transport-and-urls)). Each route checks the key of the gate first, and is exempt from the CSRF check of Django. So do not add a login rule or a CSRF rule for these routes ([ADR-004, "The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate) and ["CSRF and the media type"](../adr/004-gate-interface.md#csrf-and-the-media-type)).
- `reststroke.inbox_urls` holds the pages of the inbox, where the persons who decide read and decide the calls, and where the persons who write the rules of a tool read the rules in observation. They do not need the admin, which shows all the calls and is reserved to the technical team. These pages need the session, authentication, messages and CSRF middleware, the messages context processor, and a `LOGIN_URL`. The `startproject` template already holds the middleware and the context processor, so only `LOGIN_URL` is new. The demo sets them in `demo/config/settings.py`:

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

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "reststroke_inbox:list"
LOGOUT_REDIRECT_URL = "login"
```

The demo sets `LOGIN_URL` to the login view of the project (`django.contrib.auth.views.LoginView`, URL name `login`), so every demo user signs in there, and `LOGOUT_REDIRECT_URL` sends a person who signs out back to it. The admin login would not do: it lets in only users with `is_staff` ([Django, `is_staff`](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.models.User.is_staff)), so a person who decides would get the form again, with an error that asks for the user name and password of a staff account. Choose one:

- Give `LOGIN_URL` the login view of your project ([Django, `LoginView`](https://docs.djangoproject.com/en/6.1/topics/auth/default/#django.contrib.auth.views.LoginView)). The persons who decide then need no admin right.
- Or set `is_staff` on each person who decides. It gives no permission on any admin page, but the admin is for the technical team ([Advice to the host](../how-to/host-advice.md#the-admin-is-for-the-technical-team)), so prefer the login view.

The inbox pages also need `django.contrib.staticfiles` in `INSTALLED_APPS`, because they load the style sheet `reststroke/reststroke.css` with the `static` tag. In production, run `collectstatic`. The sheet works with `ManifestStaticFilesStorage` ([Django, `ManifestStaticFilesStorage`](https://docs.djangoproject.com/en/6.1/ref/contrib/staticfiles/#manifeststaticfilesstorage)), because it has no `url()` and no `@import`.

## 4. Create the tables

```sh
python manage.py migrate
```

Output: `Applying reststroke.<migration>... OK` for each migration of reststroke.

## 5. Let the gate in

reststroke answers only a gate whose key it knows: the hash of the key must be in the setting `RESTSTROKE_GATE_KEY_HASHES`. When the list is empty or unset, reststroke answers no gate. To make the key, add its hash and start the gate, follow [Run the gate and add an agent](../how-to/gate-and-agent.md).

Keep the tool keys and the handle secret of the gate in the secret store of your host, in files that only the gate reads, and not in the settings of Django. Then a broken-into Django gives no key, no route to the tools and no way to make a handle. The config file of the gate names these files: see the key `key_file` of each tool server and the key `handle_secret_file` in {doc}`the module docstring of the config of the gate </api/reststroke/gate/config/index>`, and step 3 of the page above.

## 6. Expire the calls and send the reminders every minute

A call that waits for a person has a deadline: 24 hours after its arrival (`RESTSTROKE_DEADLINE_SECONDS` in the settings, a number of seconds, changes it). After the deadline the call can only be refused: an agent that comes back with the handle of the call gets the error `call_expired`, and `expire_calls` sends the signal `call_refused` with the code `deadline_passed`, as each other refusal does with its own code (`RESTSTROKE_REFUSAL_SIGNAL = False` turns it off). The gate reports the outcome of each call that it forwards; a forwarded call with no report one hour after its forward gets the outcome "unknown" (`RESTSTROKE_OUTCOME_SECONDS`, a number of seconds, changes the delay). Before the deadline, each call that still waits gets one reminder, the signal `call_deadline_near`, when half of its waiting time has passed (`RESTSTROKE_REMINDER_SECONDS`, a number of seconds, changes the time left; 0 sends none). See [Settings](../reference/settings.md).

The command `expire_calls` moves the calls past their deadline to "expired", gives the late outcomes "unknown" and sends the reminder for each waiting call near its deadline:

```sh
python manage.py expire_calls
```

Output: `Expired calls: <n>, unknown outcomes: <m>, reminders: <r>`. The gate then gets `no` with the reason `deadline_passed`. The reminder and the signal `call_refused` reach the persons only when a receiver of your project sends a message: see [Advice to the host](../how-to/host-advice.md#tell-the-persons-who-decide-when-a-call-waits). If the reminder pass fails (for example `RESTSTROKE_REMINDER_SECONDS` is not a number), the command still does the expiries and the outcomes, logs the error, writes the summary line and exits with an error.

On a host, cron runs the command every minute. Add this line with `crontab -e`, with your paths (`command -v uv` gives the path of uv):

```
* * * * * cd /path/to/django-reststroke && /path/to/uv run --locked --env-file .env python demo/manage.py expire_calls >> /path/to/expire_calls.log 2>&1
```

This line runs the demo project of a clone of the repository. cron starts the command with almost no environment variables and keeps no output. `--env-file .env` loads the variables of the app, and `>> /path/to/expire_calls.log 2>&1` keeps the summary line and the errors. In another project, use its `manage.py` and its environment file.

The demo in Docker runs `expire_calls` every minute in its `scheduler` service (`compose.yaml`).

Without this line, a waiting call gets no reminder, and a pending call past its deadline keeps the status "pending" in the database. A forwarded call whose outcome the gate never reports never gets the outcome "unknown". The deadline still holds: `decide()` refuses a late acceptance, and the gate answers `call_expired` to an agent that comes back with the handle ([ADR-004, "The handle of the gate"](../adr/004-gate-interface.md#the-handle-of-the-gate)).

## Operation

- The command writes `Expired calls: <n>, unknown outcomes: <m>, reminders: <r>` at each run. With the cron line above, the file `expire_calls.log` keeps it.
- Each module of reststroke and of the gate logs under its own name, for example `reststroke.gate.server`, except `reststroke.calls.arrivals` and `reststroke.tools.definitions`, which log as `reststroke.arrivals` and `reststroke.definitions`. [Public API](../reference/public-api.md#logger-names) lists them all. Set the level or the handler of the loggers of the Django app (`reststroke.arrivals`, `reststroke.definitions`, `reststroke.views`) in the `LOGGING` setting of your project. The gate runs as its own process and never reads that setting. Its `reststroke.gate.*` loggers write at the level INFO and above to standard error, in the default format of Python logging. You cannot change this today.
- In key mode, an HTTP request to the gate with an unknown agent key in the header makes reststroke write a log line at the level WARNING: `agent check refused: no agent has the key`, and the gate writes `request refused: reststroke refused the agent key`; a request with no key writes `request refused: no agent key` in the log of the gate. A call whose header key is valid and whose `_meta` key is unknown writes `arrival refused: no agent has the key of the call`, and a call with no key in the `_meta` writes `arrival refused: the call has no agent key`. Each line names the attempt and not the key ([ADR-004, "The identity of the agent"](../adr/004-gate-interface.md#the-identity-of-the-agent)).
