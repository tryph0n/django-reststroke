# Install in your project

This page adds reststroke to a Django project. To see it work first, follow the [tutorial](tutorial.md).

## Requirements

- Python 3.12 or later.
- Django 5.2 (long-term support) or 6.1 (`django>=5.2,!=6.0.*,<6.3` in `pyproject.toml`). Django 6.0 is excluded: its support ends in April 2027 and no CI cell tests it. Django 5.2 runs on Python 3.12 to 3.14, the newest Python that it supports; with Django 6.1, the CI tests Python 3.12 and 3.15.
- The demo and the CI tests run on PostgreSQL, with `USE_TZ = True`. Both are required in your project:
  - Use PostgreSQL as the default database. On SQLite, `select_for_update()` has no effect, so the locks that reststroke takes do not hold ([Django, `select_for_update()`](https://docs.djangoproject.com/en/6.1/ref/models/querysets/#select-for-update)).
  - Keep `USE_TZ = True`, which is the default of Django ([Django, `USE_TZ`](https://docs.djangoproject.com/en/6.1/ref/settings/#use-tz)). With `USE_TZ = False`, Django gives naive datetimes. Then the start of the day for the daily limits ([`start_of_day`](https://github.com/tryph0n/django-reststroke/blob/a2c794d4fe7564e873d6b589f370e2396b43d886/src/reststroke/utils/days.py#L13-L15), used in [`arrivals.py`](https://github.com/tryph0n/django-reststroke/blob/a2c794d4fe7564e873d6b589f370e2396b43d886/src/reststroke/calls/arrivals.py#L153) and [`arrivals.py`](https://github.com/tryph0n/django-reststroke/blob/a2c794d4fe7564e873d6b589f370e2396b43d886/src/reststroke/calls/arrivals.py#L224)), the fingerprint of a call ([`fingerprint.py`](https://github.com/tryph0n/django-reststroke/blob/a2c794d4fe7564e873d6b589f370e2396b43d886/src/reststroke/utils/fingerprint.py#L29-L31), which refuses a naive datetime) and the time that the inbox and the decision page show ([`decision_view.py`](https://github.com/tryph0n/django-reststroke/blob/a2c794d4fe7564e873d6b589f370e2396b43d886/src/reststroke/pages/decision_view.py#L233-L237)) raise `ValueError`. The gate turns the error into the refusal `no_answer` for the agent and logs `reststroke gave no usable answer: status=500 error=...` ([`gate/client.py`](https://github.com/tryph0n/django-reststroke/blob/a2c794d4fe7564e873d6b589f370e2396b43d886/src/reststroke/gate/client.py#L112-L125), [`gate/server.py`](https://github.com/tryph0n/django-reststroke/blob/a2c794d4fe7564e873d6b589f370e2396b43d886/src/reststroke/gate/server.py#L422)). The agent gets no HTTP 500 and no hint of the cause.
  - `manage.py check` warns about both (`reststroke.W001` for a default database that is not PostgreSQL, `reststroke.W002` for `USE_TZ = False`), each with what to do. They are warnings: the project still starts.

### What reststroke needs from the user model

reststroke uses the user model of your project, so a host that signs its users in through another identity provider, with its own user model, keeps working if the model has the following. The list names the code that uses each need. [The arrival](../reference/gate-interface.md#the-arrival) and [step 9 of the gate and agent guide](../how-to/gate-and-agent.md#9-set-up-the-agent-program) link here.

- **The model by its setting.** reststroke reads it through `settings.AUTH_USER_MODEL` (each foreign key to a user in the package `models`) and `get_user_model()`, as Django asks of a reusable app ([Django, Reusable apps and `AUTH_USER_MODEL`](https://docs.djangoproject.com/en/6.1/topics/auth/customizing/#reusable-apps-and-auth-user-model)).
- **The lookup of the requester.** `get_by_natural_key()` on the default manager finds the requester, in sign-in mode the value of the claim `requester_claim`, by the value of the `USERNAME_FIELD`. The `get_username()` of the person found must equal the name sent, else the call gets `unknown_requester` (`calls/arrivals.py`). `BaseUserManager` gives `get_by_natural_key()` ([Django, `get_by_natural_key()`](https://docs.djangoproject.com/en/6.1/topics/auth/customizing/#django.contrib.auth.models.BaseUserManager.get_by_natural_key)).
- **A manager named `objects`.** `persons_with_visible_counts()` and `persons_with_choices_for()` in `rights.py` use `get_user_model().objects`; the rest of the code uses `_default_manager`.
- **`get_username()`**, to show a person: the decision page (`pages/decision_view.py`), the later answer and the forward (`views.py`), the inbox (`pages/inbox.py` and its templates).
- **`is_superuser` and `groups`**, for the rights of a person: to decide, to make a call, to decide an own call, to write rules, and to see the counts of a team (the functions of `rights.py`). `is_superuser` also lets an author activate their own rule, and only a superuser activates a text that can lower a sensitivity level or a number of approvals (`rules/activations.py`). `groups` gives the list of an agent its groups (`Agent.may_act_for()` and `Agent.list_names()` in `models/agents.py`). `PermissionsMixin` gives both.
- **`is_active`**, for each right (`rights.py`) and for the requester: an inactive requester is refused at the arrival (`calls/arrivals.py`) and at the forward (`calls/forwards.py`).
- **`is_active` and `is_superuser` as fields of the database.** `deciders_of()` in `rights.py` filters on `is_active`, and each save of a person reads both with `values()` (`person_status_entries.py`). `AbstractBaseUser` sets `is_active` to True when the model has no such field, but these queries then raise `FieldError`.
- **`groups` at the start.** `ready()` in `apps.py` imports `agent_lists.py` and `membership_entries.py`, which use `get_user_model().groups.through`. Django does not start with a user model that has no `groups`.
- **`is_staff` and `has_perm()`.** The admin reads them (step 2, the text on `LOGIN_URL`). `may_view_calls()` in `rights.py` reads `is_active`, `is_staff` and `has_perm()`; the admin of the calls uses it, and so does the decision page, through `call_visibility()` in `pages/decision_view.py`. `admin/calls.py` also reads `has_perm("reststroke.view_auditentry")`, and `admin/notifications.py` reads `is_active` and `is_staff`. `may_stop_agent()` in `rights.py`, used by `pages/inbox.py`, reads `has_perm("reststroke.stop_agent")`. `PermissionsMixin` gives `has_perm()`, not `is_staff`.

The login of a person who decides through an identity provider is not covered here (#139).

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
from django.contrib.auth import views as auth_views
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/login/", auth_views.LoginView.as_view(), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("reststroke/", include("reststroke.urls")),
    path("inbox/", include("reststroke.inbox_urls")),
]
```

- `reststroke.urls` is the interface that the gate calls. Choose its prefix: the gate uses the address of that prefix as its `reststroke_url`, for example `http://127.0.0.1:8000/reststroke/`. Each route there answers only a known gate ([Gate interface](../reference/gate-interface.md#transport)). Each route checks the key of the gate first, and is exempt from the CSRF check of Django. So do not add a login rule or a CSRF rule for these routes ([ADR-004, "The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate) and ["CSRF and the media type"](../adr/004-gate-interface.md#csrf-and-the-media-type)).
- The two `accounts/` routes are the sign-in and the sign-out of the inbox: `LOGIN_URL` below names the first, and the second gives the button "Sign out".
- `reststroke.inbox_urls` holds the pages of the inbox, where the persons who decide read and decide the calls, and where the persons who write the rules of a tool read the rules in observation. They do not need the admin, which shows all the calls and is reserved to the technical team. These pages need the session, authentication, messages and CSRF middleware, the messages context processor, and a `LOGIN_URL`. The `startproject` template already holds the middleware and the context processor, so you change only the line `"DIRS"` and add the three `LOGIN_*` settings. The demo sets them in `demo/config/settings.py`; it finds its login template in its app `accounts`, so the line `"DIRS"` is for your project:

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
        "DIRS": [BASE_DIR / "templates"],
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

The demo sets `LOGIN_URL` to the login view of the project (`django.contrib.auth.views.LoginView`, URL name `login`), so every demo user signs in there, and `LOGOUT_REDIRECT_URL` sends a person who signs out back to it. The admin login would not do: it lets in only users with `is_staff` ([Django, `is_staff`](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.models.User.is_staff)), so a person who decides would get the form again, with an error that asks for the sign-in value (in the demo, the email) and the password of a staff account. Choose one:

- Give `LOGIN_URL` the login view of your project ([Django, `LoginView`](https://docs.djangoproject.com/en/6.1/topics/auth/default/#django.contrib.auth.views.LoginView)). The persons who decide then need no admin right.
- Or set `is_staff` on each person who decides. It gives no permission on any admin page, but the admin is for the technical team ([Advice to the host](../how-to/host-advice.md#the-admin-is-for-the-technical-team)), so prefer the login view.

With the first choice, the `login` route above needs its URL name, because `LOGIN_URL = "login"` is a URL name: with no route of that name, a person who is not signed in gets a server error (`NoReverseMatch`) on `/inbox/`. The view also needs the template `registration/login.html`, which neither Django nor reststroke ships (the demo has one, `demo/accounts/templates/registration/login.html`). The line `"DIRS"` above lets Django find one in the folder `templates` of your project. A minimal one, `templates/registration/login.html`:

```html
<!doctype html>
<html>
<head><title>Log in</title></head>
<body>
  <h1>Log in</h1>
  <form method="post" action="{% url 'login' %}">
    {% csrf_token %}
    {{ form.as_p }}
    <input type="hidden" name="next" value="{{ next }}">
    <button type="submit">Log in</button>
  </form>
</body>
</html>
```

The inbox shows the button "Sign out" only when a URL is named `logout` ([`base.html`](https://github.com/tryph0n/django-reststroke/blob/a2c794d4fe7564e873d6b589f370e2396b43d886/src/reststroke/templates/reststroke/base.html#L21-L27)): the second `accounts/` route above gives it.

The inbox pages also need `django.contrib.staticfiles` in `INSTALLED_APPS`, because they load the style sheet `reststroke/reststroke.css` and the script `reststroke/refresh.js` with the `static` tag. In production, run `collectstatic`, also after each upgrade of reststroke. The two files work with `ManifestStaticFilesStorage` ([Django, `ManifestStaticFilesStorage`](https://docs.djangoproject.com/en/6.1/ref/contrib/staticfiles/#manifeststaticfilesstorage)), because the sheet has no `url()` and no `@import`, and the script has no `import`.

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

Output: `Expired calls: <n>, unknown outcomes: <m>, reminders: <r>`. The gate then gets `no` with the reason `deadline_passed`. The reminder and the signal `call_refused` reach the persons only when a receiver of your project sends a message: see [Advice to the host](../how-to/host-advice.md#tell-the-persons-who-decide-when-a-call-waits). If the reminder pass fails (for example on a database error; a bad `RESTSTROKE_REMINDER_SECONDS` stops the project at start, so it reaches the pass only when code changes the setting after the start), the command still does the expiries and the outcomes, logs the error, writes the summary line and exits with an error.

On a host, cron runs the command every minute. Add this line with `crontab -e`, with your paths (`command -v uv` gives the path of uv):

```
* * * * * cd /path/to/django-reststroke && /path/to/uv run --locked --env-file .env python demo/manage.py expire_calls >> /path/to/expire_calls.log 2>&1
```

This line runs the demo project of a clone of the repository. cron starts the command with almost no environment variables and keeps no output. `--env-file .env` loads the variables of the app, and `>> /path/to/expire_calls.log 2>&1` keeps the summary line and the errors. In another project, use its `manage.py` and its environment file.

The demo in Docker runs `expire_calls` every minute in its `scheduler` service (`compose.yaml`).

Without this line, a waiting call gets no reminder, and a pending call past its deadline keeps the status "pending" in the database. A forwarded call whose outcome the gate never reports never gets the outcome "unknown". The deadline still holds: `decide()` refuses a late acceptance, and the gate answers `call_expired` to an agent that comes back with the handle ([ADR-004, "The handle of the gate"](../adr/004-gate-interface.md#the-handle-of-the-gate)).

## 7. Check the setup

The setup is done only when the first page of the inbox opens. Create a user, start the server and open `/inbox/`:

```sh
python manage.py createsuperuser
python manage.py runserver
```

A user who is not signed in opens `http://127.0.0.1:8000/inbox/` and gets your login page. After the sign-in, the inbox "Calls to decide" opens, with the button "Sign out" in its header. A server error on the first page means that a route, a setting or the template of step 3 is missing.

## Operation

- The command writes `Expired calls: <n>, unknown outcomes: <m>, reminders: <r>` at each run. With the cron line above, the file `expire_calls.log` keeps it.
- The command `empty_content` empties the content of the finished calls older than the retention in the setting `RESTSTROKE_CONTENT_RETENTION_DAYS`, and keeps the calls and the audit. reststroke never runs it by itself: see [Empty the content fields](../how-to/personal-data.md#empty-the-content-fields).
- The command `purge_audit` removes the audit records older than the retention in the setting `RESTSTROKE_AUDIT_RETENTION_DAYS`. reststroke never runs it by itself, and no record goes without it: see [Remove the old audit records](../how-to/operator-tasks.md#remove-the-old-audit-records), with its cron line.
- The loggers that reststroke writes to, and the names that you can set in the `LOGGING` setting of your project, are listed in [Public API](../reference/public-api.md#logger-names). The gate runs as its own process and never reads that setting: give it its own setup in the table `[logging]` of its config file ([Send the logs to a tool of the host](../how-to/gate-and-agent.md#13-send-the-logs-to-a-tool-of-the-host)).
- In key mode, an HTTP request to the gate with an unknown agent key in the header makes reststroke write a log line at the level WARNING: `agent check refused: no agent has the key`, and the gate writes `request refused: reststroke refused the agent key`; a request with no key writes `request refused: no agent key` in the log of the gate. A call whose header key is valid and whose `_meta` key is unknown writes `arrival refused: no agent has the key of the call`, and a call with no key in the `_meta` writes `arrival refused: the call has no agent key`. Each line names the attempt and not the key ([ADR-004, "The identity of the agent"](../adr/004-gate-interface.md#the-identity-of-the-agent)).
