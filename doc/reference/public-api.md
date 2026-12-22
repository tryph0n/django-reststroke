# Public API

A host, a gate or an agent program can rely on the items on this page. Each other module and name is internal and can change in any release.

An item is public when the README, a page of this site or an ADR tells a host, a gate or an agent program to use it. When a public item changes in a way that breaks a user, the entry for that change gets a "Breaking" line in the changelog section of its release (see [Changelog](../project/changelog.md)). A change to an internal item gets no such line.

## Settings

The settings `RESTSTROKE_GATE_KEY_HASHES`, `RESTSTROKE_DEADLINE_SECONDS`, `RESTSTROKE_OUTCOME_SECONDS`, `RESTSTROKE_REMINDER_SECONDS`, `RESTSTROKE_REFUSAL_SIGNAL`, `RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`, `RESTSTROKE_TARGET_VISIBILITY`, `RESTSTROKE_DECISION_COUNTS` and `RESTSTROKE_AUDIT_RETENTION_DAYS`: see [Settings](settings.md).

## Commands

- `manage.py expire_calls`: see {doc}`its docstring </api/reststroke/management/commands/expire_calls/index>`.
- `manage.py purge_audit` (the retention is the setting `RESTSTROKE_AUDIT_RETENTION_DAYS`): see {doc}`its docstring </api/reststroke/management/commands/purge_audit/index>` and [Remove the old audit records](../how-to/operator-tasks.md#remove-the-old-audit-records).
- `manage.py new_gate_key <file>`: see {doc}`its docstring </api/reststroke/management/commands/new_gate_key/index>`.
- `python -m reststroke.gate.new_handle_secret <file>`: makes the handle secret of a gate, see {doc}`its docstring </api/reststroke/gate/new_handle_secret/index>`.
- `python -m reststroke.gate <config file>`, the command that starts the gate: see [Run the gate and add an agent](../how-to/gate-and-agent.md#4-start-the-gate).

## URLs

- `reststroke.urls`: the routes of the gate interface, with `app_name = "reststroke"`. See [Gate interface](gate-interface.md).
- `reststroke.inbox_urls`: the pages of the inbox, with `app_name = "reststroke_inbox"`. See {doc}`its docstring </api/reststroke/inbox_urls/index>`.

## Python names

- `reststroke.admin.OneListChangeAdmin`: see {py:class}`reststroke.admin.OneListChangeAdmin`.
- `reststroke.agent_lists.one_change()`: see {py:func}`reststroke.agent_lists.one_change`.
- `reststroke.models.Tool` and its fields `server`, `name`, `arguments` and `sends_data_out`, and its state "to review", `Tool.to_review`: see {py:class}`reststroke.models.Tool` and [Add a tool](../how-to/add-a-tool.md).
- The migration `0001_schema` of the app `reststroke`, which a data migration of a host that adds a `Tool` names in its `dependencies`: see [Add a tool](../how-to/add-a-tool.md#1-add-the-tool-in-code).
- The shape of a declaration of arguments (`Tool.arguments`): see {doc}`its docstring </api/reststroke/utils/declaration/index>`.
- `reststroke.admin.ToolAdmin`: see {py:class}`reststroke.admin.ToolAdmin`.
- `reststroke.rights.can_decide()` and `reststroke.rights.can_write_rules()`, the checks of the right to decide calls of a tool, of some sensitivity level (not of a given call), and of the right to write its rules: see {py:func}`reststroke.rights.can_decide` and {py:func}`reststroke.rights.can_write_rules`.
- `reststroke.rights.target_refusal()`, the check that refuses a call that names a record that the requester cannot see: see {py:func}`reststroke.rights.target_refusal` and [Settings](settings.md#reststroke_target_visibility).
- `reststroke.tools.reviews.review_tool()`, the review of a tool that is "to review": see {py:func}`reststroke.tools.reviews.review_tool`.
- `reststroke.rules.activations.activate_rule()`, the activation of a rule text by a second person: see {py:func}`reststroke.rules.activations.activate_rule`.
- `reststroke.gate.revisions.ACCEPTED_REVISIONS`, the MCP revisions that the gate accepts, and `reststroke.gate.server.REQUIRED_FIELDS` and `reststroke.gate.server.OPTIONAL_FIELDS`, the keys of the `_meta` of a `tools/call`: see {py:data}`reststroke.gate.revisions.ACCEPTED_REVISIONS`, {py:data}`reststroke.gate.server.REQUIRED_FIELDS` and {py:data}`reststroke.gate.server.OPTIONAL_FIELDS`.
- The five statuses of a call, `pending`, `accepted`, `forwarded`, `refused` and `expired`, which a host reads in `AuditEntry.old_status` and `AuditEntry.new_status`: see {py:class}`reststroke.statuses.CallStatus`.
- `reststroke.models.AuditEntry` and its fields `created_at`, `call`, `requester`, `origin_reference`, `rights_class`, `actor`, `person`, `rule`, `rule_version`, `old_status`, `new_status`, `reason_code` and `fingerprint`: see {py:class}`reststroke.models.AuditEntry`.

- `reststroke.signals.call_waiting`, the signal that a call starts to wait for a person, with its values `call_id`, `server`, `tool` and `deadline`: see {py:data}`reststroke.signals.call_waiting` and [Tell the persons who decide when a call waits](../how-to/host-advice.md#tell-the-persons-who-decide-when-a-call-waits).
- `reststroke.signals.call_deadline_near`, the signal that a call that waits for a person is near its deadline, sent once by `expire_calls`, with the same values: see {py:data}`reststroke.signals.call_deadline_near` and [Tell the persons who decide when a call waits](../how-to/host-advice.md#tell-the-persons-who-decide-when-a-call-waits).
- `reststroke.signals.call_refused`, the signal that a call ends with "no", sent after the commit by each place that ends a call with "no" (the arrival, a person, the check before the forward, the stop of an agent and `expire_calls`), with the values `call_id`, `server`, `tool` and `code` (the stored code of the refusal, such as `deadline_passed` or `agent_disabled`; `refused_by_rule` for a rule and `refused_by_person` for a person) and no argument value and no text of the agent; the setting `RESTSTROKE_REFUSAL_SIGNAL = False` turns it off: see {py:data}`reststroke.signals.call_refused` and [Tell the persons who decide when a call waits](../how-to/host-advice.md#tell-the-persons-who-decide-when-a-call-waits).
- `reststroke.signals.request_refused`, the signal that the arrival refused a request of a known gate before a call exists, sent after the commit with the values `code` (`unsupported_media_type`, `invalid_json`, `invalid_field`, `unknown_agent`, `invalid_character`, `unknown_requester` or `unknown_tool`) and `field` (the name of the key for `invalid_field`, else an empty text), no call identifier and no value of the request; `unknown_gate`, the answers of Django, the key check, the outcome and the tool routes send none; the setting `RESTSTROKE_REFUSAL_SIGNAL = False` turns it off: see {py:data}`reststroke.signals.request_refused` and [Tell the persons who decide when a call waits](../how-to/host-advice.md#tell-the-persons-who-decide-when-a-call-waits).
- `reststroke.rights.deciders_of()`, the persons who may decide a call: see {py:func}`reststroke.rights.deciders_of`.
- `reststroke.signals.persons_wanting()`, the persons of a list who want an event, from the notification choice of each person: see {py:func}`reststroke.signals.persons_wanting` and [Tell the persons who decide when a call waits](../how-to/host-advice.md#tell-the-persons-who-decide-when-a-call-waits). The event names, which stay the same in later versions, are `call_waiting` (`EVENT_CALL_WAITING`), `call_deadline_near` (`EVENT_DEADLINE_NEAR`) and `refused:<code>` for each code of `reststroke.signals.refusal_codes()` (`refused_event(code)`, for example `refused:deadline_passed`); a person with no stored choice wants `call_waiting`, `call_deadline_near` and `refused:deadline_passed` (`DEFAULT_EVENTS`).

For the use of the first two, see [Run the gate and add an agent](../how-to/gate-and-agent.md#7-set-the-requesters-of-the-agent).

## Logger names

Each module logs under its own name, except three: `reststroke.calls.arrivals` logs as `reststroke.arrivals`, `reststroke.tools.definitions` logs as `reststroke.definitions`, and `reststroke.models.calls` logs as `reststroke.transitions`, so that a host keeps the names that it already sets or sets one name for the line of each transition.

- A host can set the level or the handler of `reststroke.arrivals`, `reststroke.definitions`, `reststroke.rights`, `reststroke.transitions`, `reststroke.views` and `reststroke.management.commands.expire_calls` in the `LOGGING` setting of its project.
- The `reststroke.gate.*` loggers belong to the gate, which runs as its own process and never imports Django. With no setup, its start command calls `logging.basicConfig(level=logging.INFO)`: these loggers write at the level INFO and above to standard error, in the [default format of Python logging](https://docs.python.org/3/library/logging.html#logging.basicConfig). A host gives the gate its own setup in the table `[logging]` of the config file, a dictionary of `logging.config.dictConfig`; it holds for the loggers of FastMCP and uvicorn too ([Run the gate and add an agent](../how-to/gate-and-agent.md#13-send-the-logs-to-a-tool-of-the-host)).

- `reststroke.arrivals`: see {doc}`the module </api/reststroke/calls/arrivals/index>`.
- `reststroke.definitions`: see {doc}`the module </api/reststroke/tools/definitions/index>`.
- `reststroke.rights`: see {doc}`the module </api/reststroke/rights/index>`.
- `reststroke.transitions`: one line at the level INFO for each change of the status of a call (the arrival, the decision, the forward, the expiry, the stop of an agent). The line has the form `call <id>: <old status> -> <new status>, reason=<code> actor=<user id> rule=<rule id> rule_version=<number>`, where an empty value shows as `-` and the old status of a new call as `(new)`. It holds identifiers and codes only: never the arguments, the message of the requester or the text of the agent. It is written when the change is stored, so a change that is cancelled writes no line. An entry that does not change the status (a fact, an outcome, a refused decision, an observation) writes none. See {py:class}`reststroke.models.AuditEntry`.
- `reststroke.views`: see {doc}`the module </api/reststroke/views/index>`.
- `reststroke.management.commands.expire_calls`: one line at the level ERROR, with the traceback, when the reminder pass fails; see {doc}`the module </api/reststroke/management/commands/expire_calls/index>`.
- `reststroke.gate.server`: see {doc}`the module </api/reststroke/gate/server/index>`.
- `reststroke.gate.agent_key`: see {doc}`the module </api/reststroke/gate/agent_key/index>`.
- `reststroke.gate.client`: see {doc}`the module </api/reststroke/gate/client/index>`.
- `reststroke.gate.config`: see {doc}`the module </api/reststroke/gate/config/index>`.
- `reststroke.gate.sign_in`: see {doc}`the module </api/reststroke/gate/sign_in/index>`.
- `reststroke.gate.__main__`: see {doc}`the module </api/reststroke/gate/__main__/index>`.

## The interface of a gate

The routes of the gate interface, their URL names, paths, bodies and answers are in [Gate interface](gate-interface.md#routes).

## The agent side of the gate

- The `_meta` keys carry the prefix `io.github.tryph0n.reststroke/`. See {doc}`the docstring of the gate server </api/reststroke/gate/server/index>`.
- The come-back tool is `reststroke-answer`. See {doc}`the docstring of the gate server </api/reststroke/gate/server/index>`.
- The codes and the texts of the results that the agent gets: see [The codes that the agent gets](gate-interface.md#the-codes-that-the-agent-gets).
- The config format of the gate: see {doc}`the docstring of the config module </api/reststroke/gate/config/index>`.
