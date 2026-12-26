# The map of the code

This page tells a person who changes the code for the first time where to start. It names files and does not link them, because a link goes stale. A pull request that adds, moves or removes a package updates this page.

## The two programs

- The **Django app**, `src/reststroke/` except `gate/`. It holds the models, the rules, the inbox and the admin.
- The **gate**, `src/reststroke/gate/`. It runs in its own process, between an agent and its tools, and never imports Django. Of reststroke, it imports only `utils`, and only the modules of `utils` that do not use Django. It asks the Django app through the routes of `urls.py`.

## The packages

Each line gives what the package holds, then the packages of reststroke that it imports (the modules at the root count as one group, named below). Imports inside a function count.

| Package | Holds | Imports |
| --- | --- | --- |
| `utils` | Plain helpers: reason codes, fingerprint, keys, log fields, text checks | Nothing |
| `models` | The tables: agents, tools, calls, rules, rights, notifications, the audit | `utils` |
| `rules` | How a rule is written, activated and evaluated against a call | `models`, `tools`, `utils` |
| `tools` | The definitions of tools and their reviews | `models`, `rules`, `utils` |
| `calls` | The life of a call: arrival, decision, expiry, forward, outcome | `models`, `rules`, `utils` |
| `pages` | The inbox views and what they show | `calls`, `models`, `rules`, `utils` |
| `admin` | The Django admin of reststroke | `calls`, `models`, `pages`, `rules`, `tools`, `utils` |
| `templatetags` | The tags of the templates | `pages`, `utils` |
| `management` | The commands of `manage.py` | `calls`, `utils` |
| `gate` | The gate | `utils` |
| `templates`, `static`, `locale`, `migrations` | Files, no logic (`locale` holds the French catalog) | Nothing |

- `rules` and `tools` import each other.
- `calls` imports neither `pages` nor `admin`: the screens depend on the calls, not the reverse.
- `models` imports neither `rules`, `tools` nor `calls`. The module `signals` imports `calls` inside one function, and `models` imports `signals`.

## The modules at the root

- Startup and checks: `__init__.py`, `apps.py`, `checks.py`, `settings_check.py`.
- Routes: `urls.py` (the routes that the gate calls), `views.py` (their code), `inbox_urls.py` (the pages of the inbox).
- States and rights: `statuses.py`, `rights.py`, `signals.py`, `sign_in_ways.py`.
- Records of changes, written by receivers: `agent_entries.py`, `agent_lists.py`, `membership_entries.py`, `person_status_entries.py`, `right_entries.py`, `rule_removals.py`, `team_manager_entries.py`, and `model_listeners.py`, which connects them.
- Scheduled work: `scheduled_jobs.py`, `scheduled_runs.py`, `late_jobs.py`, `retention.py`, `audit_purge.py`, `content_emptying.py`.

## The path of a call

1. `gate/server.py` receives the call and asks the Django app with `gate/client.py`.
2. `urls.py` and `views.py` receive the question.
3. `calls/arrivals.py` records the call and checks its limits.
4. `rules/evaluation.py` evaluates the rules.
5. A call that waits shows in the inbox (`inbox_urls.py`, `pages/inbox.py`, `pages/decision_view.py`).
6. `calls/decisions.py` records the decision of a person, `calls/expiries.py` the end of a deadline.
7. `calls/forwards.py` and `calls/outcomes.py` give the outcome, which the gate reads.

## Where to start

| Change | First file |
| --- | --- |
| A page of the inbox | `inbox_urls.py`, then the view in `pages/`, then its template in `templates/reststroke/inbox/` |
| A page of the admin | The module of `admin/` that has the model's name, then `templates/admin/reststroke/` |
| A rule type | `models/rules.py`, then the guide [Add a rule type](../how-to/add-a-rule-type.md) |
| A reason code | `utils/codes.py`, then [Reason codes](../reference/reason-codes.md) |
| A setting | The module that reads it (named in [Settings](../reference/settings.md)); `settings_check.py` for a bounded one |
| A route of the gate | `urls.py` and `views.py` for the Django side; `gate/server.py` and `gate/client.py` for the gate |
| A scheduled job | `scheduled_jobs.py` |
| A text of a screen | The template, then the French catalog in `locale/fr/LC_MESSAGES/django.po` (`scripts/translations.sh`) |
