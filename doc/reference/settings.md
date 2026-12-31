# Settings

reststroke reads these settings from the settings of your Django project. Each name opens its section: the value, the default, when reststroke checks it and the module that reads it.

| Setting | Unit | Default |
| --- | --- | --- |
| [`RESTSTROKE_GATE_KEY_HASHES`](#reststroke_gate_key_hashes) | a list of SHA-256 hashes | empty: no {term}`gate` is known |
| [`RESTSTROKE_DEADLINE_SECONDS`](#reststroke_deadline_seconds) | integer seconds, 0 to ten years | 86400 (one day) |
| [`RESTSTROKE_OUTCOME_SECONDS`](#reststroke_outcome_seconds) | integer seconds, 0 to ten years | 3600 (one hour) |
| [`RESTSTROKE_REMINDER_SECONDS`](#reststroke_reminder_seconds) | integer seconds, 0 to ten years | unset: half of the waiting time of the call |
| [`RESTSTROKE_REFUSAL_SIGNAL`](#reststroke_refusal_signal) | `True` or `False` | `True` (on) |
| [`RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`](#reststroke_daily_above_rights_limit) | calls a day, for each {term}`requester`: an integer, 0 or more | 1000 |
| [`RESTSTROKE_TARGET_VISIBILITY`](#reststroke_target_visibility) | a dict: `"<server>/<name>"` to a dotted path | `{}` |
| [`RESTSTROKE_TARGET_VERSION`](#reststroke_target_version) | a dict: `"<server>/<name>"` to a dotted path | `{}` |
| [`RESTSTROKE_PERSON_SIGN_IN_BACKENDS`](#reststroke_person_sign_in_backends) | a list of dotted backend paths, not empty | unset: every sign-in opens the pages |
| [`RESTSTROKE_PERSON_SIGN_IN_CHECK`](#reststroke_person_sign_in_check) | the dotted path of `function(request)` | unset: every sign-in opens the pages |
| [`RESTSTROKE_DECISION_COUNTS`](#reststroke_decision_counts) | `True` or `False` | `False` (off) |
| [`RESTSTROKE_AUDIT_RETENTION_DAYS`](#reststroke_audit_retention_days) | a whole number of days, 0 or more | none: `purge_audit` removes nothing while it is unset |
| [`RESTSTROKE_CONTENT_RETENTION_DAYS`](#reststroke_content_retention_days) | a whole number of days, 0 or more | none: `empty_content` empties nothing while it is unset |

## When reststroke checks the values

reststroke checks most settings once, when the Django project starts, and an unset setting passes that check. The table gives the moment for each setting, and what a bad value does.

| When | Settings | A bad value |
| --- | --- | --- |
| At the start of each Django process, WSGI and ASGI included (`ReststrokeConfig.ready()`) | [`RESTSTROKE_DEADLINE_SECONDS`](#reststroke_deadline_seconds), [`RESTSTROKE_OUTCOME_SECONDS`](#reststroke_outcome_seconds), [`RESTSTROKE_REMINDER_SECONDS`](#reststroke_reminder_seconds), [`RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`](#reststroke_daily_above_rights_limit), [`RESTSTROKE_REFUSAL_SIGNAL`](#reststroke_refusal_signal), [`RESTSTROKE_PERSON_SIGN_IN_BACKENDS`](#reststroke_person_sign_in_backends), [`RESTSTROKE_PERSON_SIGN_IN_CHECK`](#reststroke_person_sign_in_check), [`RESTSTROKE_TARGET_VISIBILITY`](#reststroke_target_visibility) and [`RESTSTROKE_TARGET_VERSION`](#reststroke_target_version) | raises `ImproperlyConfigured` with a message that names the setting, and the project does not start |
| Again at each {term}`reminder` pass of `expire_calls` | [`RESTSTROKE_REMINDER_SECONDS`](#reststroke_reminder_seconds) | ends the command with an error, after its expiries and its {term}`outcomes <outcome>` |
| When its command runs | [`RESTSTROKE_AUDIT_RETENTION_DAYS`](#reststroke_audit_retention_days) for `purge_audit`, [`RESTSTROKE_CONTENT_RETENTION_DAYS`](#reststroke_content_retention_days) for `empty_content` | the run removes or empties nothing and ends with an error that names the setting |
| At each use, with no check at the start | [`RESTSTROKE_GATE_KEY_HASHES`](#reststroke_gate_key_hashes) and [`RESTSTROKE_DECISION_COUNTS`](#reststroke_decision_counts) | for the hashes, no gate is known; for the counts, the page stays off, as only `True` turns it on |

Only code that changes a setting after the start, such as `override_settings` in a test, reaches the check of the reminder pass. A {term}`host` that edits its settings file never does, because the start check stops the project first.

## The gate

One setting names the gates that may call reststroke, by the hash of their key.

### `RESTSTROKE_GATE_KEY_HASHES`

The hash of the {term}`gate key` of each gate that may call reststroke.

| Value | Default | Checked | Read by |
| --- | --- | --- | --- |
| a list, a tuple or a set of SHA-256 hashes, in lowercase hexadecimal | empty: no gate is known | at each request, not at the start | `reststroke.views` |

- `manage.py new_gate_key <file>` writes a new key to a new file and prints its hash: add that hash to the list.
- reststroke compares the hash of the key that each request carries with each item. A request whose hash is not in the list gets `unknown_gate` ([Errors](gate-interface.md#errors)).
- [Run the gate and add an agent](../how-to/gate-and-agent.md) gives the steps.

:::{warning}
A value that is not a list, a tuple or a set, such as one text, makes no gate known: each gate gets `unknown_gate`. A hash in uppercase never matches its key.
:::

## Times

Three settings give delays in seconds. Each value is an integer from 0 to ten years (315360000 seconds), because the code adds it to a date. A boolean, a float, a text, a negative number or a larger one stops the start.

### `RESTSTROKE_DEADLINE_SECONDS`

How long a call that waits for a person waits: its {term}`deadline` is its {term}`arrival` time plus this number of seconds.

| Value | Default | Checked | Read by |
| --- | --- | --- | --- |
| integer seconds, 0 to ten years | 86400 (one day) | at the start | `reststroke.calls.arrivals` |

- After the deadline, the call can only be refused.
- `expire_calls` then moves it to "expired" ([Expire calls and send reminders every minute](../getting-started/install.md#expire-calls-and-send-reminders-every-minute)).

### `RESTSTROKE_OUTCOME_SECONDS`

How long after the {term}`forward` of a call the gate may report its outcome.

| Value | Default | Checked | Read by |
| --- | --- | --- | --- |
| integer seconds, 0 to ten years | 3600 (one hour) | at the start | `reststroke.calls.outcomes` |

- A report after this delay gets `outcome_not_open` ([Errors](gate-interface.md#errors)).
- After this delay, `expire_calls` gives the {term}`outcome "unknown"` to each forwarded call with no outcome.

### `RESTSTROKE_REMINDER_SECONDS`

How long before its deadline a call that waits for a person gets its reminder, the signal `call_deadline_near`.

| Value | Default | Checked | Read by |
| --- | --- | --- | --- |
| integer seconds, 0 to ten years | unset: at half of the waiting time of the call | at the start, and again at each reminder pass | `reststroke.calls.expiries` |

- `expire_calls` sends it, at most once for each call.
- Unset: the reminder goes when half of the waiting time of the call has passed, 12 hours for the default deadline. It goes also when that moment passed before the run.
- Set: the reminder goes when the time left is at most this value. The waiting time of the call, from its arrival to its deadline, must be longer than the value.
- The value 0 sends no reminder.
- The calls that get no reminder are listed in {py:data}`~reststroke.signals.call_deadline_near`.
- [Tell the persons who decide](../how-to/tell-the-persons-who-decide.md) gives the receivers of the reminder.

## Refusals and limits

One setting turns the refusal signals off, and one limits the calls {term}`above the rights` of each requester.

### `RESTSTROKE_REFUSAL_SIGNAL`

Whether reststroke sends the signals `call_refused` and `request_refused`. The first comes when a call ends with "no", the second when the arrival refuses a request of a known gate before a call exists.

| Value | Default | Checked | Read by |
| --- | --- | --- | --- |
| `True` or `False` | `True` (on) | at the start | `reststroke.signals` |

- The signals are on when the setting is unset or `True`.
- Any other value, such as `"False"`, `0` or `None`, stops the start. So a text read from an environment variable cannot keep the signals on by mistake.
- With `False`, no signal goes, and a receiver of your project, such as one that sends an email, gets nothing. The call is still refused or expires, and the request still gets its error.
- [Signals](public-api.md#signals) gives the values of each signal and opens its docstring, which names the places that send it.
- [Tell the persons who decide](../how-to/tell-the-persons-who-decide.md) gives the receivers.

### `RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`

The number of calls above the rights that one requester can make in one day.

| Value | Default | Checked | Read by |
| --- | --- | --- | --- |
| an integer, 0 or more, with no ceiling | 1000 | at the start | `reststroke.calls.arrivals` |

- A boolean, a float, a text or a negative number stops the start.
- The day starts at midnight in the default time zone (`TIME_ZONE`).
- Only the calls classed above the rights count. A call within the rights does not count, and neither does a call refused at entry.
- A call past the limit is refused with the {term}`reason code` `daily_limit_reached`, which the {term}`audit entry` keeps. The value 0 refuses each call above the rights.
- What the {term}`agent` gets for this code is in [The codes that the agent gets](gate-interface.md#the-codes-that-the-agent-gets).

## The records that a call names

Two settings give, for each tool whose call names a record, the functions of your project that check that record. The record is the value of an argument that the declaration of the tool marks `target` (a {term}`target record`).

Both settings are dicts: each key is a tool, as `"<server>/<name>"`, and each value is the dotted path of a function. A key that names no tool is allowed.

A value that is not a dict, or a path that is not a text or does not import, stops the start. The message names the setting, and the tool for a bad path.

### `RESTSTROKE_TARGET_VISIBILITY`

The function that tells who sees a record, for each tool that names one.

| Value | Default | Checked | Read by |
| --- | --- | --- | --- |
| a dict: `"<server>/<name>"` to the dotted path of `function(user, target)` | `{}` | at the start | `reststroke.rights` |

For example, for two tools of a billing app:

```python
RESTSTROKE_TARGET_VISIBILITY = {
    "billing/read_invoice_note": "billing.visibility.can_see_invoice",
    "billing/issue_credit_note": "billing.visibility.can_see_invoice",
}
```

The rules of the function ({py:func}`~reststroke.rights.target_refusal`):

- It returns `True` when the user can see the record, and `False` when the record exists but the user cannot see it. It returns `None` when the record does not exist.
- It takes the same path and the same time for `False` and `None`, because the timing must not show that a record exists.
- It does not raise. An error would give an HTTP 500 for one case and a refusal for the other, and so show which case it is.

What reststroke does with it:

- A call that names no record is not checked.
- The agent gets `target_not_visible` for a hidden record, a missing one, or a tool with no function here. [The codes that the agent gets](gate-interface.md#the-codes-that-the-agent-gets) gives the rule.
- The function reads the database at each call: reststroke keeps no cache.

:::{warning}
A tool that declares a `target` argument and has no function in this setting refuses each call that names a record.
:::

:::{dropdown} A superuser whom only that status lets see the record
For a {term}`superuser` whom the function lets see each target, reststroke calls it once more with a copy of the user without the superuser status. The audit keeps `superuser_only_target` when this second call refuses or raises ({py:func}`~reststroke.rights.target_fact`).

This second call does not change the answer. An error in it writes a warning to the logger `reststroke.rights`.
:::

### `RESTSTROKE_TARGET_VERSION`

The function that gives the version of a record, for each tool that must run on the record as it was when the call arrived.

| Value | Default | Checked | Read by |
| --- | --- | --- | --- |
| a dict: `"<server>/<name>"` to the dotted path of `function(target)` | `{}` | at the start | `reststroke.rights` |

```python
RESTSTROKE_TARGET_VERSION = {
    "orders/ship_order": "orders.versions.order_version",
}
```

The rules of the function:

- It returns a text that changes when the record changes in a way that matters: a version number or the time of the last change.
- The text does not hold the value of the `target` argument and no personal data, because `empty_content` does not empty `Call.target_versions`.
- It does not raise. At the arrival, an error or a value that is not a text gives the HTTP 500 of any error. Nothing is stored, and the gate refuses the call.
- It reads the record with no lock, and the tool runs after the forward. So a change after that read is not seen: the tool still checks the record on its side.

What reststroke does with it:

- A record can change between the arrival and the run, such as an order that ships in between.
- Only the tools that the setting names are checked, because only the host knows which changes matter. A tool with no entry, and a call that names no target record, read and store no version.
- At the arrival, after the check of the visibility, reststroke stores the version of each target record, by the name of its argument, in `Call.target_versions`. It does not store the value of the argument, because the content of a call can be emptied.
- At the forward, after the check of the visibility, it reads each version again. A version that differs refuses the call with `target_changed`, which the agent gets as it is, because the requester sees the target record.
- The call does not wait again: the agent can make the call again, and the new call stores the new version.

:::{warning}
When you add a tool to this setting, its {term}`open calls <open call>` have no stored version, so their forward refuses them.
:::

:::{dropdown} The versions that cannot be compared
At the forward, a version that cannot be compared counts as a change, because only an equal version proves that the target record did not change:

- an error of the function, a database error included, which runs in a savepoint;
- a value that is not a text;
- a target record with no stored version.

A warning to the logger `reststroke.rights` gives the tool and the type of the error (event `target_version_unreadable`), and no value.
:::

(reststroke_person_sign_in_backends-and-reststroke_person_sign_in_check)=

## The sign-in and the inbox

Two settings choose the {term}`sign-in ways <sign-in way>` that open the pages of reststroke, and one turns on a page of the {term}`inbox`. A host sets one or both of the sign-in settings.

:::{note}
With neither sign-in setting, each Django sign-in opens the pages of reststroke, as the rights allow. With one or both, a {term}`session` that signed in another way gets a 403 on each page, reading included. When both are set, a page needs both to allow it.
:::

The common rule of the two sign-in settings:

- The pages are those of the inbox and of the admin of reststroke. For such a session, the models of reststroke also leave the index of the admin.
- The decision of such a session on a call is refused, and the call stays as it was. The audit entry names the person, with `sign_in_way_not_allowed` unless a right fails first.
- In the admin, a person whom the admin site does not let in gets the admin login instead. A decision that they post writes no entry.
- The rule binds a superuser too.
- reststroke reads both settings at each request.
- [Choose the sign-in ways that open reststroke](../how-to/person-sign-in-ways.md) gives the steps, the examples and a recipe that binds the whole admin of the host.

:::{dropdown} The answer for code that decides with no request
`reststroke.sign_in_ways.sign_in_allowed(request)` gives the answer of both settings for a request ([Rights checks](public-api.md#rights-checks)). With a setting set, it answers `False` with no request. So a decision that no request goes with is refused with `sign_in_way_not_allowed`: the check {term}`fails closed <fail closed>`.

The admin and the inbox always pass their request. An {term}`agent key` and the identity of the gate never decide a call, because no route of the gate calls `decide()`.
:::

### `RESTSTROKE_PERSON_SIGN_IN_BACKENDS`

The authentication backends whose sign-in opens the pages of reststroke.

| Value | Default | Checked | Read by |
| --- | --- | --- | --- |
| a list, a tuple or a set of dotted backend paths, not empty | unset: every sign-in opens the pages | at the start | `reststroke.sign_in_ways` |

- For example: `["mozilla_django_oidc.auth.OIDCAuthenticationBackend"]`.
- A page is allowed when the backend that Django stored in the session is in the list. Django stores it in `request.session["_auth_user_backend"]` ([Django, selecting the authentication backend](https://docs.djangoproject.com/en/6.1/topics/auth/default/#selecting-the-authentication-backend)).
- An empty list, a value that is not a list of texts, or a path that is not in `AUTHENTICATION_BACKENDS` stops the start. No session could carry such a backend, so nobody could open the pages.

### `RESTSTROKE_PERSON_SIGN_IN_CHECK`

The function of your project that tells whether the sign-in of a request opens the pages of reststroke.

| Value | Default | Checked | Read by |
| --- | --- | --- | --- |
| the dotted path of `function(request)` | unset: every sign-in opens the pages | at the start | `reststroke.sign_in_ways` |

- The function returns `True` when the sign-in of the request opens the pages. It is for the hosts whose sign-in ways share one backend, such as django-allauth.
- Any other result than `True` refuses the page, and so does an error of the function. The check fails closed, and the log line [`sign_in_function_failed`](public-api.md#the-codes-of-the-events) gives the type of the error, with no message.
- A value that is not a text, or a path that does not import, stops the start.

### `RESTSTROKE_DECISION_COUNTS`

Turns on the view "Decisions by person" of the inbox page "Follow-up", which gives the number of calls that each person of a team accepted and refused over a period.

| Value | Default | Checked | Read by |
| --- | --- | --- | --- |
| `True` or `False` | `False` (off) | at each request, not at the start | `reststroke.pages.team_counts` |

- It is off by default, because these figures are data about employees.
- Only the value `True` turns it on: a text such as `"False"` read from an environment variable stays off.
- While it is on, the page and its tab show only to a reader who sees at least one person. A {term}`team manager` sees the members of their teams, active or not, and an active superuser sees every person.
- Any other person, and every person while the setting is off, gets "not found" and no tab. So the page does not show that it exists.
- The reader gives a first and a last day, both included, from midnight in the default time zone (`TIME_ZONE`). For each person with at least one decision in the period, the page gives the user name and the numbers of accepted and refused calls.
- Only the decisions of persons count: a decision by a {term}`rule`, a refused attempt and an expired call do not. The audit does not change: it still names each person.
- The setting does not limit who sets the {term}`notification choices <notification choice>`: a team manager sets them for each member, with the setting on or off.

:::{note}
In France, the staff must be told before you turn this on (Code du travail, L1222-4). See [Show the decision counts](../how-to/personal-data.md#show-the-decision-counts).

> *"Aucune information concernant personnellement un salarié ne peut être collectée par un dispositif qui n'a pas été porté préalablement à sa connaissance."*
:::

## Retention

Two settings give the {term}`retention` of the data, in whole days, 0 included. They have no default, because the controller of the data chooses the duration. A project that does not set them still starts, because only a run of the command reads its setting.

A run with its setting unset, or with a boolean, a text, a negative number or a number too large for a date, changes nothing. It ends with an error that names the setting. The cut of a run is midnight (`TIME_ZONE`) that many days before the current day.

### `RESTSTROKE_AUDIT_RETENTION_DAYS`

How long the audit keeps its records: the {term}`purge` (`manage.py purge_audit`) removes the records from before the cut.

| Value | Default | Checked | Read by |
| --- | --- | --- | --- |
| a whole number of days, 0 or more | none: `purge_audit` removes nothing while it is unset | when `purge_audit` runs | `reststroke.management.retention` |

- [Remove the old audit records](../how-to/personal-data.md#remove-the-old-audit-records) gives the steps and what a run removes.

:::{warning}
`purge_audit` removes audit records for good. Set the retention that your host needs before its first run.
:::

### `RESTSTROKE_CONTENT_RETENTION_DAYS`

How long a finished call keeps its content: the {term}`content emptying` (`manage.py empty_content`) empties the calls whose last audit entry is before the cut.

| Value | Default | Checked | Read by |
| --- | --- | --- | --- |
| a whole number of days, 0 or more | none: `empty_content` empties nothing while it is unset | when `empty_content` runs | `reststroke.management.retention` |

- A call keeps its content while its deadline is ahead. A refused call also keeps it while its {term}`session` has a pending call to the same server and tool.
- [Empty the content fields](../how-to/personal-data.md#empty-the-content-fields) lists the calls that a run empties and the fields that it empties.
