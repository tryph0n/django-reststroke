# Settings

reststroke reads these settings from the settings of the Django project. Each one has a default, except `RESTSTROKE_AUDIT_RETENTION_DAYS` and `RESTSTROKE_CONTENT_RETENTION_DAYS`.

The app checks the number settings, `RESTSTROKE_REFUSAL_SIGNAL`, `RESTSTROKE_PERSON_SIGN_IN_BACKENDS`, `RESTSTROKE_PERSON_SIGN_IN_CHECK`, `RESTSTROKE_TARGET_VISIBILITY` and `RESTSTROKE_TARGET_VERSION` once, when the Django project starts, WSGI and ASGI included (`ReststrokeConfig.ready()`). A bad value raises `ImproperlyConfigured`, with a message that names the setting and its range, and the project does not start. A value of `RESTSTROKE_REMINDER_SECONDS` changed at run time, for example with `override_settings`, is checked again by the reminder pass of `manage.py expire_calls` at each run, and a bad value ends that pass with `ImproperlyConfigured`. The other settings are checked at the start only. A host that edits its settings file never reaches this, because the start check stops the project first.

| Setting | Unit | Default | Read by |
| --- | --- | --- | --- |
| `RESTSTROKE_GATE_KEY_HASHES` | a list of SHA-256 hashes | empty: no gate is known | `reststroke.views` |
| `RESTSTROKE_DEADLINE_SECONDS` | integer seconds, 0 to ten years | 86400 (one day) | `reststroke.calls.arrivals` |
| `RESTSTROKE_OUTCOME_SECONDS` | integer seconds, 0 to ten years | 3600 (one hour) | `reststroke.calls.outcomes` |
| `RESTSTROKE_REMINDER_SECONDS` | integer seconds, 0 to ten years | unset: half of the waiting time of the call | `reststroke.calls.expiries` |
| `RESTSTROKE_REFUSAL_SIGNAL` | `True` or `False` | `True` (on) | `reststroke.signals` |
| `RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT` | calls a day, for each requester: an integer, 0 or more | 1000 | `reststroke.calls.arrivals` |
| `RESTSTROKE_TARGET_VISIBILITY` | a dict: `"<server>/<name>"` to a dotted path | `{}` | `reststroke.rights` |
| `RESTSTROKE_TARGET_VERSION` | a dict: `"<server>/<name>"` to a dotted path | `{}` | `reststroke.rights` |
| `RESTSTROKE_DECISION_COUNTS` | `True` or `False` | `False` (off) | `reststroke.pages.team_counts` |
| `RESTSTROKE_PERSON_SIGN_IN_BACKENDS` | a list of dotted backend paths, not empty | unset: every sign-in opens the pages | `reststroke.sign_in_ways` |
| `RESTSTROKE_PERSON_SIGN_IN_CHECK` | the dotted path of `function(request)` | unset: every sign-in opens the pages | `reststroke.sign_in_ways` |
| `RESTSTROKE_AUDIT_RETENTION_DAYS` | a whole number of days, 0 or more | none: `purge_audit` removes nothing while it is unset | `reststroke.management.commands.purge_audit` |
| `RESTSTROKE_CONTENT_RETENTION_DAYS` | a whole number of days, 0 or more | none: `empty_content` empties nothing while it is unset | `reststroke.management.commands.empty_content` |

## `RESTSTROKE_GATE_KEY_HASHES`

The hash of the key of each gate that may call reststroke: the SHA-256 hash of the key, in lowercase hexadecimal, as `manage.py new_gate_key <file>` prints it. reststroke compares the hash of the key that each request carries with each item of the list. A request whose key hash is not in the list gets `unknown_gate` ([Errors](gate-interface.md#errors)). When the setting is unset or empty, or is not a list, a tuple or a set, reststroke answers no gate. See [Run the gate and add an agent](../how-to/gate-and-agent.md).

## `RESTSTROKE_DEADLINE_SECONDS`

How long a call that waits for a person waits: its deadline is its arrival time plus this number of seconds. The value is an integer from 0 to ten years (315360000 seconds), because the deadline is a date; a boolean, a float, a text, a negative number or a larger one stops the start. After the deadline the call can only be refused, and `expire_calls` moves it to "expired" ([Install in your project](../getting-started/install.md#expire-calls-and-send-reminders-every-minute)).

## `RESTSTROKE_OUTCOME_SECONDS`

How long after the forward of a call the report of its outcome by the gate counts, in seconds: an integer from 0 to ten years (315360000 seconds); anything else stops the start. After this delay, `expire_calls` gives the outcome "unknown" to each forwarded call with no outcome.

## `RESTSTROKE_REMINDER_SECONDS`

How long before its deadline a call that waits for a person gets its reminder, in seconds. `expire_calls` sends the signal `call_deadline_near` once for each waiting call whose time left is at most this value; the call must be longer in waiting than the value. When the setting is unset, the reminder goes when half of the waiting time of the call has passed (12 hours for the default deadline), also when that moment passed before the run. The value 0 sends no reminder. A call that a person decided, that waits again after a change, whose tool was removed or whose deadline is past gets none. The value is an integer from 0 to ten years (315360000 seconds); a boolean, a float, a text, a negative number or a larger one stops the start. If the value is changed at run time to a bad one, the reminder pass raises `ImproperlyConfigured` and still leaves the expiries and the outcomes done. See [Tell the persons who decide when a call waits](../how-to/host-advice.md#tell-the-persons-who-decide-when-a-call-waits).

## `RESTSTROKE_REFUSAL_SIGNAL`

Whether reststroke sends the signals `call_refused` (a call ends with "no") and `request_refused` (the arrival refuses a request of a known gate before a call exists). Each place that ends a call with "no" sends it: a refusal at entry or by a rule, a person, the check before the forward, the stop of an agent and `expire_calls` (the codes `deadline_passed` and, for an open call of an agent whose key ended, `agent_key_ended`); `request_refused` goes for each error of the arrival after the check of the key of the gate. The setting is unset, `True` or `False`: the signal is on when it is unset or `True`. Any other value (`"False"`, `0`, `None`) stops the start, so that a text read from an environment variable cannot keep the signals on by mistake. With `False`, no signal goes and the call is still refused or expires (and the request still gets its error), and a receiver of your project, such as one that sends an email, gets nothing. See [Tell the persons who decide when a call waits](../how-to/host-advice.md#tell-the-persons-who-decide-when-a-call-waits).

## `RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`

The number of calls above their rights that one requester can make in one day: an integer of 0 or more, with no ceiling; a boolean, a float, a text or a negative number stops the start. The day starts at midnight in the default time zone (`TIME_ZONE`). Only the calls classed above the rights count: a call within the rights does not count, and neither does a call refused at entry. A call past the limit is refused with the code `daily_limit_reached`, which the audit entry keeps: the gate gets `no` with that reason while the list of the agent names the requester, and with the reason `not_allowed` when it does not.

## `RESTSTROKE_TARGET_VISIBILITY`

The function that tells who sees a record, for each tool that names one. The keys are the tools, as `"<server>/<name>"`; each value is the dotted path of a function `function(user, target)`. A value that is not a dict, or a path that is not a text or cannot be imported, stops the start with a message that names the setting and the tool; a key that names no tool does not. `target` is the value of an argument that the declaration of the tool marks `target`. For example, for two tools of a billing app:

```python
RESTSTROKE_TARGET_VISIBILITY = {
    "billing/read_invoice_note": "billing.visibility.can_see_invoice",
    "billing/issue_credit_note": "billing.visibility.can_see_invoice",
}
```

The rules of the function (`reststroke.rights.target_refusal()`):

- It returns True when the user can see the record, False when the record exists and the user cannot see it, and None when the record does not exist.
- It takes the same path and the same time for False and None, because the timing must not show that a record exists.
- It does not raise: an error would give an HTTP 500 for one case and a refusal for the other, and so show which case it is.
- For a superuser whom it lets see each target, reststroke calls it once more with a copy of the user without the superuser status, and the audit keeps `superuser_only_target` when this second call refuses or raises (`reststroke.rights.target_fact()`). This second call does not change the answer; an error in it writes a warning to the logger `reststroke.rights`.

A call refused here gets `no` with the reason `target_not_visible`, whether the record is not visible, does not exist, or the tool has no function in this setting. A call that names no record is not checked. The database is read at each call: no cache.

## `RESTSTROKE_TARGET_VERSION`

The function that gives the version of a record, for each tool that needs it: a call is accepted for its target as it was when the call arrived, and a record can change before the run (an order that ships in between). The keys are the tools, as `"<server>/<name>"`; each value is the dotted path of a function `function(target)` that returns a text that changes when the record changes in a way that matters (a version number, the time of the last change). A value that is not a dict, or a path that is not a text or cannot be imported, stops the start with a message that names the setting and the tool; a key that names no tool does not. Only the tools that the setting names are checked, because only the host knows which changes matter. A tool with no entry, and a call that names no target, read and store no version.

```python
RESTSTROKE_TARGET_VERSION = {
    "orders/ship_order": "orders.versions.order_version",
}
```

When the call arrives, after the check of the visibility (`target_refusal()`), reststroke reads the version of each target and stores it with the call (`Call.target_versions`: the name of each target argument and its version, no value of a target, because the content of a call can be emptied). At the forward, after the check of the visibility, it reads each version again. A version that differs refuses the call with the code `target_changed`, which the agent gets as it is, because the requester sees the target. The call does not wait again: the agent can make the call again, and the new call stores the new version.

The rules of the function:

- It returns a text, with no value of the target and no personal data: `empty_content` does not empty `Call.target_versions`. It does not raise. At the arrival, an error or a value that is not a text gives the HTTP 500 of any error, nothing is stored, and the gate refuses the call.
- At the forward, a version that cannot be compared counts as a change, because only an equal version proves that the target did not change: an error of the function (a database error included, which runs in a savepoint), a value that is not a text, or a target with no stored version. A warning to the logger `reststroke.rights` gives the tool and the type of the error (event `target_version_unreadable`), and no value.
- When the host adds a tool to the setting, the open calls of that tool have no stored version, so their forward refuses them.
- The function reads the record with no lock, and the tool runs after the forward, so a change after that read is not seen: the tool still checks the record on its side.

## `RESTSTROKE_DECISION_COUNTS`

Turns on the inbox page "Decision counts", which gives the number of calls that each person of a team accepted and refused over a period. It is off by default, because these figures are data about employees. Only the value `True` turns it on: a text such as `"False"` read from an environment variable stays off. The setting is read at each request.

While it is on, the page and its tab show only to a person for whom the rule of the managers of a team gives at least one person: the managers of a team (named in the admin, in "Team managers") see the members of their teams, active or not, and an active superuser sees every person. Any other person, and every person while the setting is off, gets "not found" and no tab, so the page does not show that it exists. The reader gives a first and a last day; for each of these persons with at least one decision in the period, the page gives the user name, the number of accepted calls and the number of refused calls. Days run from midnight in the default time zone (`TIME_ZONE`), both days included. Only the decisions of persons count: a decision by a rule, a refused attempt and an expired call do not. The audit does not change: it still names each person. The setting does not limit who sets the notification choices: a manager of a team sets them for each member of the team, whether or not the setting is on.

In France, the staff must be told before you turn this on: *"Aucune information concernant personnellement un salarié ne peut être collectée par un dispositif qui n'a pas été porté préalablement à sa connaissance."* (Code du travail, L1222-4). See [Personal data](../how-to/personal-data.md).

## `RESTSTROKE_PERSON_SIGN_IN_BACKENDS` and `RESTSTROKE_PERSON_SIGN_IN_CHECK`

The sign-in ways that open the pages of reststroke: each page of the inbox and of the admin of reststroke, reading included. With neither setting, every Django sign-in opens them, as the rights allow. With one or both, a session that signed in another way gets a 403 on each of these pages, and the models of reststroke leave the index of the admin. Its decision is refused: the call stays as it was, and the audit entry has the code `sign_in_way_not_allowed` with the person named. In the admin, a person whom the admin site does not let in gets the admin login instead, and a decision that they post writes no entry. The rule binds a superuser too. When both are set, a page needs both to allow it. The settings are read at each request. [Choose the sign-in ways that open reststroke](../how-to/person-sign-in-ways.md) gives the steps, the examples and a recipe that binds the whole admin of the host.

- `RESTSTROKE_PERSON_SIGN_IN_BACKENDS`: a list (or tuple or set) of dotted backend paths, for example `["mozilla_django_oidc.auth.OIDCAuthenticationBackend"]`. The page is allowed when the backend that Django stored in the session (`request.session["_auth_user_backend"]`, [Django, selecting the authentication backend](https://docs.djangoproject.com/en/6.1/topics/auth/default/#selecting-the-authentication-backend)) is in the list. An empty list, a value that is not a list of texts, or a path that is not in `AUTHENTICATION_BACKENDS` stops the start: no session could carry such a backend, so nobody could open the pages.
- `RESTSTROKE_PERSON_SIGN_IN_CHECK`: the dotted path of `function(request)`, which returns `True` when the sign-in of the request opens the pages. It is for the hosts whose sign-in ways share one backend, such as django-allauth. Any other result than `True` refuses the page, and so does an error of the function: the check fails closed, and a log line gives the type of the error, with no message. A path that does not import stops the start.

`reststroke.sign_in_ways.sign_in_allowed(request)` gives the answer of both settings for a request ([Public API](public-api.md#python-names)). With a setting set, it answers `False` with no request, so a decision that no request goes with is refused with `sign_in_way_not_allowed`: the check fails closed. The admin and the inbox always pass their request. An agent key and the identity of the gate never decide a call, because no route of the gate calls `decide()`.

## `RESTSTROKE_AUDIT_RETENTION_DAYS`

How long the audit keeps its records, in whole days, 0 included: `manage.py purge_audit` removes the records from before midnight (`TIME_ZONE`) that many days before the current day. It has no default, because the controller of the data chooses the duration. A project that does not set it still starts, because the start check does not read it: only a run of `purge_audit` does. A run with the setting unset, or with a boolean, a text, a negative number or a number too large for a date, removes nothing and ends with an error that names the setting. See [Remove the old audit records](../how-to/operator-tasks.md#remove-the-old-audit-records).

## `RESTSTROKE_CONTENT_RETENTION_DAYS`

How long a finished call keeps its content, in whole days, 0 included: `manage.py empty_content` empties the content of the finished calls that [the guide lists](../how-to/personal-data.md#empty-the-content-fields) (a call keeps its content while its deadline is ahead, or while its session has a pending call to the same server and tool) and whose last audit entry is from before midnight (`TIME_ZONE`) that many days before the current day. It has no default, because the controller of the data chooses the duration. A project that does not set it still starts, because the start check does not read it: only a run of `empty_content` does. A run with the setting unset, or with a boolean, a text, a negative number or a number too large for a date, empties nothing and ends with an error that names the setting. See [Empty the content fields](../how-to/personal-data.md#empty-the-content-fields).
