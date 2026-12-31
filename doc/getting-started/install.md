# Install in your project

No Django project yet? [Start without a Django project](start-without-django.md) gives a ready folder.

This page adds reststroke to a Django project, from the install to a signed-in {term}`inbox`. You need Python 3.12 or later, Django 5.2 or 6.1 and a PostgreSQL database ([Requirements](#requirements)).

## Quick start

In a project made with `django-admin startproject`:

1. Install the package and the PostgreSQL driver:

   ```sh
   pip install django-reststroke "psycopg[binary]"
   ```

   On the machine where the {term}`gate` runs, install the extra `gate`, which adds the packages of the gate: `pip install "django-reststroke[gate]"`.

2. In the settings, add the app, a PostgreSQL default database, the template folder and the sign-in pages:

   ```python
   INSTALLED_APPS = [
       # ... the apps of startproject
       "reststroke",
   ]

   DATABASES = {
       "default": {
           "ENGINE": "django.db.backends.postgresql",
           "NAME": "mysite",
           "USER": "mysite",
           "PASSWORD": "<the password of the database user>",
           "HOST": "localhost",
       }
   }

   TEMPLATES = [
       {
           # ...
           "DIRS": [BASE_DIR / "templates"],
           # ...
       },
   ]

   LOGIN_URL = "login"
   LOGIN_REDIRECT_URL = "reststroke_inbox:list"
   LOGOUT_REDIRECT_URL = "login"
   ```

3. In the root URL configuration, add the sign-in, the sign-out, the interface of the gate and the inbox:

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

4. Save the sign-in template `templates/registration/login.html`, which neither Django nor reststroke ships:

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

5. Create the tables:

   ```sh
   python manage.py migrate
   ```

   The output holds `Applying reststroke.0001_release_schema... OK`. With a default database that is not PostgreSQL, `migrate` stops with the error `reststroke.E001`. The warning `reststroke.W002` means that `USE_TZ` is `False`. See the [requirements](#requirements).

6. Create a user and start the server:

   ```sh
   python manage.py createsuperuser
   python manage.py runserver
   ```

   Open `http://127.0.0.1:8000/inbox/`: your sign-in page opens. After the sign-in, the inbox opens on "To decide", with the button "Sign out" in its header. A server error there means that a route, a setting or the template is missing.

7. Run `expire_calls` every minute with the scheduler of your host: [Run the scheduled jobs](../how-to/scheduled-jobs.md#quick-start-with-cron) gives the cron line. One run by hand:

   ```sh
   python manage.py expire_calls
   ```

   Output: `Expired calls: 0, unknown outcomes: 0, reminders: 0`.

## In detail

### Requirements

reststroke needs these versions, and two settings of your project.

- Python 3.12 or later.
- Django 5.2 (long-term support) or 6.1 (`django>=5.2,!=6.0.*,<6.3` in `pyproject.toml`). Django 6.0 is excluded: its support ends in April 2027 and no CI cell tests it. Django 5.2 runs on Python 3.12 to 3.14, the newest Python that it supports. With Django 6.1, the CI tests Python 3.12 and 3.15.
- PostgreSQL as the default database, 14 or later with Django 5.2, 15 or later with Django 6.1.
- `USE_TZ = True`, the default of Django ([Django, `USE_TZ`](https://docs.djangoproject.com/en/6.1/ref/settings/#use-tz)). With `USE_TZ = False`, a call can fail at its arrival (see the dropdown below).

`manage.py check` reports both settings, each with what to do: the error `reststroke.E001` for a default database that is not PostgreSQL, which stops the project, and the warning `reststroke.W002` for `USE_TZ = False`, which lets it start. The CI tests run on PostgreSQL, with `USE_TZ = True`.

:::{dropdown} What fails with `USE_TZ = False`
With `USE_TZ = False`, Django gives naive datetimes. These functions then raise `ValueError`:

- `start_of_day()` in `utils/days.py`, the start of the day for the daily limits, which the arrival reads (`calls/arrivals.py`);
- `compute_fingerprint()` in `utils/fingerprint.py`, which refuses a naive datetime in the {term}`fingerprint` of a call;
- `time_text()` in `pages/decision_view.py`, the time that the inbox and the {term}`decision page` show.

The gate turns the error into the refusal `no_answer` for the agent. Its log has `reststroke gave no usable answer: status=500 error=...` (`_refusal()` in `gate/client.py`). The agent gets no HTTP 500 and no hint of the cause.
:::

### What reststroke needs from the user model

reststroke uses the user model of your project. A custom user model works if it has the needs below.

| Need | Used for | Code |
| --- | --- | --- |
| The model by its setting: `settings.AUTH_USER_MODEL` and `get_user_model()`, as Django asks of a reusable app ([Django](https://docs.djangoproject.com/en/6.1/topics/auth/customizing/#reusable-apps-and-auth-user-model)) | Each foreign key to a user | the package `models` |
| `get_by_natural_key()` on the default manager, by the `USERNAME_FIELD`; `BaseUserManager` gives it ([Django](https://docs.djangoproject.com/en/6.1/topics/auth/customizing/#django.contrib.auth.models.BaseUserManager.get_by_natural_key)) | To find the requester, in {term}`sign-in mode` by the claim `requester_claim`. Its `get_username()` must equal the name sent, else the call gets `unknown_requester` | `calls/arrivals.py` |
| A manager named `objects` | `persons_with_visible_counts()` and `persons_with_choices_for()`; the rest of the code uses `_default_manager` | `rights.py` |
| `get_username()` | To show a person on the decision page, in the later answer, the {term}`forward` and the inbox | `pages/decision_view.py`, `views.py`, `pages/inbox.py` and its templates |
| `is_superuser` and `groups`; `PermissionsMixin` gives both | The rights of a person: decide, use a tool, decide an {term}`own call`, write rules, see the counts of a team | the functions of `rights.py` |
| `is_superuser` | An author activates their own rule. Only a superuser activates a text that can lower a {term}`sensitivity level` or a {term}`number of approvals`, and only a superuser removes the mark "may send data out" of a tool while an "accept" rule is in force on it | `rules/activations.py`, `admin/tools.py` |
| `groups` | The list of an agent by its groups | `Agent.may_act_for()` and `Agent.list_names()` in `models/agents.py` |
| `is_active` | Each right; an inactive requester is refused at the arrival and at the forward | `rights.py`, `calls/arrivals.py`, `calls/forwards.py` |
| `is_active` and `is_superuser` as fields of the database. With no field, `AbstractBaseUser` gives `is_active` True, but these queries raise `FieldError` | `deciders_of()` filters on `is_active`; each save of a person reads both with `values()` | `rights.py`, `person_status_entries.py` |
| `groups` at the start; Django does not start with a user model that has no `groups` | `ready()` imports two modules that use `get_user_model().groups.through` | `apps.py`, `agent_lists.py`, `membership_entries.py` |
| `is_staff` and `has_perm()`; `PermissionsMixin` gives `has_perm()`, not `is_staff` | The admin ([The sign-in page](#the-sign-in-page)). `may_view_calls()` reads them and `is_active`, for the admin of the calls, the decision page (`call_visibility()`), and for who opens a call and reads the details of a refusal (`call_access()`) | `rights.py`, `pages/decision_view.py`, `pages/follow_up.py`, `pages/inbox.py`, `pages/decided_today.py` |
| `has_perm()` | The {term}`audit` in the admin of the calls (`reststroke.view_auditentry`); `may_stop_agent()`, which the inbox uses (`reststroke.stop_agent`) | `admin/calls.py`, `rights.py` |
| `is_active` and `is_staff` | The admin of the notifications | `admin/notifications.py` |


### Include the URLs

Step 3 includes two modules of reststroke and the two routes of the sign-in.

- `reststroke.urls` is the interface that the gate calls. The gate uses the address of its prefix as its `reststroke_url`, for example `http://127.0.0.1:8000/reststroke/`. Each route there answers only a known gate ([Gate interface](../reference/gate-interface.md#transport)).
- Each route of `reststroke.urls` checks the key of the gate first, and is exempt from the CSRF check of Django. So add no login rule and no CSRF rule for these routes ([ADR-004, "The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate) and ["CSRF and the media type"](../adr/004-gate-interface.md#csrf-and-the-media-type)).
- The two `accounts/` routes are the sign-in and the sign-out of the inbox. `LOGIN_URL` names the first, and the second gives the button "Sign out".
- `reststroke.inbox_urls` holds the pages of the inbox. There the {term}`persons who decide <person who decides>` read and decide the calls, and the persons who write the rules of a tool read the rules on trial and their pages. They do not need the admin, which shows all the calls and is for the technical team.

The pages of the inbox need the session, authentication, messages and CSRF middleware, and the messages context processor. The `startproject` template holds them, so step 2 changes only the line `"DIRS"`. A project that removed them adds them back:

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
```

### The sign-in page

`LOGIN_URL = "login"` names the login view of the project (`django.contrib.auth.views.LoginView`, URL name `login`), so each person signs in there. `LOGOUT_REDIRECT_URL` sends a person who signs out back to it.

The admin login would not do: it lets in only users with `is_staff` ([Django, `is_staff`](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.models.User.is_staff)). A person who decides would get the form again, with an error that asks for the sign-in value and the password of a staff account. Choose one:

- Give `LOGIN_URL` the login view of your project ([Django, `LoginView`](https://docs.djangoproject.com/en/6.1/topics/auth/default/#django.contrib.auth.views.LoginView)). The persons who decide then need no admin right.
- Or set `is_staff` on each person who decides. It gives no permission on any admin page, but the admin is for the technical team ([Advice to the host](../how-to/host-advice.md#the-admin-is-for-the-technical-team)), so prefer the login view.

`LOGIN_URL = "login"` is a URL name. With no route of that name, a person who is not signed in gets a server error (`NoReverseMatch`) on `/inbox/`.

The view also needs the template `registration/login.html` of step 4: the line `"DIRS"` lets Django find it in the folder `templates` of your project. The inbox shows the button "Sign out" for a URL named `logout`. With none, it shows it for the logout of the admin, only to a session that the admin lets in: a person who is not staff does not get it, nor, with the recipe that binds the whole admin, a person of another {term}`sign-in way` ([Choose the sign-in ways that open reststroke](../how-to/person-sign-in-ways.md#6-optional-bind-the-whole-admin)).

The persons who decide sign in through your identity provider or with a local password. To let only some sign-in ways open the pages of reststroke, see [Choose the sign-in ways that open reststroke](../how-to/person-sign-in-ways.md).

### The screens in French

A new project has `LANGUAGE_CODE = "en-us"` and no `LocaleMiddleware`, so the screens of reststroke show in English ([Django project template](https://github.com/django/django/blob/stable/6.1.x/django/conf/project_template/project_name/settings.py-tpl)). The package holds a French catalog. Choose one way to get it:

- One language for the whole site: set `LANGUAGE_CODE = "fr"`.
- The language of each browser: add `LocaleMiddleware` to `MIDDLEWARE`, after `SessionMiddleware` and before `CommonMiddleware`, and set `LANGUAGES = [("en", "English"), ("fr", "French")]`. A person gets French or English, as the browser asks, and the language of `LANGUAGE_CODE` when it asks for neither. Without `LANGUAGES`, a German browser shows the sign-in form in German and reststroke in English ([Django, how Django chooses the language](https://docs.djangoproject.com/en/6.1/topics/i18n/translation/#how-django-discovers-language-preference)).

```python
MIDDLEWARE = [
    # ...
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    # ...
]

LANGUAGES = [("en", "English"), ("fr", "French")]
```

The texts that an administrator writes (for example the text "what to check" of a tool) are not translated: they show as written.

### The static files

The pages of the inbox need `django.contrib.staticfiles` in `INSTALLED_APPS`, which `startproject` adds. Each page loads one style sheet, `reststroke/reststroke.css` or `reststroke/pages.css`, and some load the script `reststroke/refresh.js` with the `static` tag.

In production, run `collectstatic`, also after each upgrade of reststroke. The files work with `ManifestStaticFilesStorage` ([Django, `ManifestStaticFilesStorage`](https://docs.djangoproject.com/en/6.1/ref/contrib/staticfiles/#manifeststaticfilesstorage)): `reststroke/pages.css` names its two fonts, which are in the package, no sheet has an `@import`, and the script has no `import`.

### Expire calls and send reminders every minute

A call that waits for a person has a deadline, and after it the call can only be refused. The command `expire_calls` does the four passes of the table, in this order.

| Pass | The calls | What it does |
| --- | --- | --- |
| Ended key | Each pending or accepted call of an agent whose key ended (the day after its end date) | Refuses it with the code `agent_key_ended`, which the answer to the gate then gives with `no`. The output line does not count it |
| Expiry | Each pending call past its deadline, 24 hours after its arrival by default ([`RESTSTROKE_DEADLINE_SECONDS`](../reference/settings.md#reststroke_deadline_seconds)) | Moves it to "expired"; the gate then gets `no` with the reason `deadline_passed` |
| Late outcome | Each forwarded call whose {term}`outcome` the gate did not report within one hour ([`RESTSTROKE_OUTCOME_SECONDS`](../reference/settings.md#reststroke_outcome_seconds)) | Gives it the {term}`outcome "unknown"` |
| {term}`Reminder <reminder>` | Each waiting call when half of its waiting time has passed ([`RESTSTROKE_REMINDER_SECONDS`](../reference/settings.md#reststroke_reminder_seconds) changes the time left; 0 sends none) | Sends the signal `call_deadline_near`, once |

Each refusal sends the signal `call_refused` with its code ([`RESTSTROKE_REFUSAL_SIGNAL`](../reference/settings.md#reststroke_refusal_signal) `= False` turns it off). The reminder and the signal `call_refused` reach the persons only when a receiver of your project sends a message: see [Tell the persons who decide](../how-to/tell-the-persons-who-decide.md).

```sh
python manage.py expire_calls
```

Output: `Expired calls: <n>, unknown outcomes: <m>, reminders: <r>`. If the reminder pass fails, for example on a database error, the command still does the other passes. It logs the error, writes the output line and exits with an error.

A host runs the command on a schedule: [Run the scheduled jobs](../how-to/scheduled-jobs.md) gives its advised frequency and an example for cron. reststroke recommends no scheduler. The admin warns when `expire_calls` is late, for a person who may view the history of the runs ([the late warning](../how-to/scheduled-jobs.md#the-history-and-the-late-warning-in-the-admin)).

Without a schedule, a waiting call gets no reminder, and a pending call past its deadline keeps the status "pending" in the database. A forwarded call whose outcome the gate never reports never gets the outcome "unknown".

The deadline still holds: `decide()` refuses a late acceptance. The gate answers `call_expired` to an agent that comes back with the {term}`handle` ([ADR-004, "The handle of the gate"](../adr/004-gate-interface.md#the-handle-of-the-gate)).

### Operation

Each fact below has its page.

- The {term}`scheduled jobs <scheduled job>`, their frequency and the output line to keep: [Run the scheduled jobs](../how-to/scheduled-jobs.md).
- The command `empty_content` empties the content of the finished calls older than the {term}`retention`, and keeps the calls and the audit. reststroke never runs it by itself: see [Empty the content fields](../how-to/personal-data.md#empty-the-content-fields).
- The command `purge_audit` removes the audit records older than the retention. reststroke never runs it by itself, and no record goes without it: see [Remove the old audit records](../how-to/personal-data.md#remove-the-old-audit-records).
- Where the lines of the app and of the gate go, their setup, and the code of each problem: [Send the logs](../how-to/send-the-logs.md).

## Next

- [Run the gate and add an agent](../how-to/gate-and-agent.md): connect a gate to reststroke, then add the first agent.
