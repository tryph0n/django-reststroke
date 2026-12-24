# Public API

A host, a gate or an agent program can rely on the items on this page. Each other module and name is internal and can change in any release.

An item is public when the README, a page of this site or an ADR tells a host, a gate or an agent program to use it. When a public item changes in a way that breaks a user, the entry for that change gets a "Breaking" line in the changelog section of its release (see [Changelog](../project/changelog.md)). A change to an internal item gets no such line.

## Settings

The settings `RESTSTROKE_GATE_KEY_HASHES`, `RESTSTROKE_DEADLINE_SECONDS`, `RESTSTROKE_OUTCOME_SECONDS`, `RESTSTROKE_REMINDER_SECONDS`, `RESTSTROKE_REFUSAL_SIGNAL`, `RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`, `RESTSTROKE_TARGET_VISIBILITY`, `RESTSTROKE_TARGET_VERSION`, `RESTSTROKE_DECISION_COUNTS`, `RESTSTROKE_PERSON_SIGN_IN_BACKENDS`, `RESTSTROKE_PERSON_SIGN_IN_CHECK`, `RESTSTROKE_AUDIT_RETENTION_DAYS` and `RESTSTROKE_CONTENT_RETENTION_DAYS`: see [Settings](settings.md).

## Commands

- `manage.py expire_calls`: see {doc}`its docstring </api/reststroke/management/commands/expire_calls/index>`.
- `manage.py purge_audit` (the retention is the setting `RESTSTROKE_AUDIT_RETENTION_DAYS`): see {doc}`its docstring </api/reststroke/management/commands/purge_audit/index>` and [Remove the old audit records](../how-to/operator-tasks.md#remove-the-old-audit-records).
- `manage.py empty_content` (the retention is the setting `RESTSTROKE_CONTENT_RETENTION_DAYS`): see {doc}`its docstring </api/reststroke/management/commands/empty_content/index>` and [Empty the content fields](../how-to/personal-data.md#empty-the-content-fields).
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
- The migration `0001_release_schema` of the app `reststroke`, which a data migration of a host that adds a `Tool` names in its `dependencies`: see [Add a tool](../how-to/add-a-tool.md#1-add-the-tool-in-code).
- The shape of a declaration of arguments (`Tool.arguments`): see {doc}`its docstring </api/reststroke/utils/declaration/index>`.
- `reststroke.admin.ToolAdmin`: see {py:class}`reststroke.admin.ToolAdmin`.
- `reststroke.rights.can_decide()` and `reststroke.rights.can_write_rules()`, the checks of the right to decide calls of a tool, of some sensitivity level (not of a given call), and of the right to write its rules: see {py:func}`reststroke.rights.can_decide` and {py:func}`reststroke.rights.can_write_rules`.
- `reststroke.rights.target_refusal()`, the check that refuses a call that names a record that the requester cannot see: see {py:func}`reststroke.rights.target_refusal` and [Settings](settings.md#reststroke_target_visibility).
- `reststroke.tools.reviews.review_tool()`, the review of a tool that is "to review": see {py:func}`reststroke.tools.reviews.review_tool`.
- `reststroke.rules.activations.activate_rule()`, the activation of a rule text by a second person: see {py:func}`reststroke.rules.activations.activate_rule`.
- `reststroke.gate.revisions.ACCEPTED_REVISIONS`, the MCP revisions that the gate accepts, and `reststroke.gate.server.REQUIRED_FIELDS` and `reststroke.gate.server.OPTIONAL_FIELDS`, the keys of the `_meta` of a `tools/call`: see {py:data}`reststroke.gate.revisions.ACCEPTED_REVISIONS`, {py:data}`reststroke.gate.server.REQUIRED_FIELDS` and {py:data}`reststroke.gate.server.OPTIONAL_FIELDS`.
- The five statuses of a call, `pending`, `accepted`, `forwarded`, `refused` and `expired`, which a host reads in `AuditEntry.old_status` and `AuditEntry.new_status`: see {py:class}`reststroke.statuses.CallStatus`.
- `reststroke.scheduled_jobs.SCHEDULED_JOBS`, the list of the commands that a host runs on a schedule, and `reststroke.scheduled_jobs.ScheduledJob`, one entry, with its fields `command` (the name of the command), `frequency` (a `timedelta`, the advised time between two runs) and `setting` (the name of the setting that makes the job needed, or `None` when it is always needed) and its property `needed`; the margin of an entry is not public: see {py:data}`reststroke.scheduled_jobs.SCHEDULED_JOBS` and [Run the scheduled jobs](../how-to/scheduled-jobs.md).
- `reststroke.models.AuditEntry` and its fields `created_at`, `call`, `requester`, `origin_reference`, `rights_class`, `actor`, `person`, `rule`, `rule_version`, `old_status`, `new_status`, `reason_code` and `fingerprint`: see {py:class}`reststroke.models.AuditEntry`.

- `reststroke.signals.call_waiting`, the signal that a call starts to wait for a person, with its values `call_id`, `server`, `tool` and `deadline`: see {py:data}`reststroke.signals.call_waiting` and [Tell the persons who decide when a call waits](../how-to/host-advice.md#tell-the-persons-who-decide-when-a-call-waits).
- `reststroke.signals.call_deadline_near`, the signal that a call that waits for a person is near its deadline, sent once by `expire_calls`, with the same values: see {py:data}`reststroke.signals.call_deadline_near` and [Tell the persons who decide when a call waits](../how-to/host-advice.md#tell-the-persons-who-decide-when-a-call-waits).
- `reststroke.signals.call_refused`, the signal that a call ends with "no", sent after the commit by each place that ends a call with "no" (the arrival, a person, the check before the forward, the stop of an agent and `expire_calls`, which refuses the open calls of an ended key with `agent_key_ended`), with the values `call_id`, `server`, `tool` and `code` (the stored code of the refusal, such as `deadline_passed`, `agent_disabled` or `agent_key_ended`; `refused_by_rule` for a rule and `refused_by_person` for a person) and no argument value and no text of the agent; the setting `RESTSTROKE_REFUSAL_SIGNAL = False` turns it off: see {py:data}`reststroke.signals.call_refused` and [Tell the persons who decide when a call waits](../how-to/host-advice.md#tell-the-persons-who-decide-when-a-call-waits).
- `reststroke.signals.request_refused`, the signal that the arrival refused a request of a known gate before a call exists, sent after the commit with the values `code` (`unsupported_media_type`, `invalid_json`, `invalid_field`, `unknown_agent`, `invalid_character`, `unknown_requester` or `unknown_tool`) and `field` (the name of the key for `invalid_field`, else an empty text), no call identifier and no value of the request; `unknown_gate`, the answers of Django, the key check, the outcome and the tool routes send none; the setting `RESTSTROKE_REFUSAL_SIGNAL = False` turns it off: see {py:data}`reststroke.signals.request_refused` and [Tell the persons who decide when a call waits](../how-to/host-advice.md#tell-the-persons-who-decide-when-a-call-waits).
- `reststroke.rights.deciders_of()`, the persons who may decide a call: see {py:func}`reststroke.rights.deciders_of`.
- `reststroke.sign_in_ways.sign_in_allowed()`, the answer of `RESTSTROKE_PERSON_SIGN_IN_BACKENDS` and `RESTSTROKE_PERSON_SIGN_IN_CHECK` for a request, which the recipe that binds the whole admin of the host calls: see {py:func}`reststroke.sign_in_ways.sign_in_allowed` and [Bind the whole admin](../how-to/person-sign-in-ways.md#6-optional-bind-the-whole-admin).
- `reststroke.signals.persons_wanting()`, the persons of a list who want an event, from the notification choice of each person: see {py:func}`reststroke.signals.persons_wanting` and [Tell the persons who decide when a call waits](../how-to/host-advice.md#tell-the-persons-who-decide-when-a-call-waits). The event names, which stay the same in later versions, are `call_waiting` (`EVENT_CALL_WAITING`), `call_deadline_near` (`EVENT_DEADLINE_NEAR`) and `refused:<code>` for each code of `reststroke.signals.refusal_codes()` (`refused_event(code)`, for example `refused:deadline_passed`); a person with no stored choice wants `call_waiting`, `call_deadline_near` and `refused:deadline_passed` (`DEFAULT_EVENTS`).

For the use of the first two, see [Run the gate and add an agent](../how-to/gate-and-agent.md#7-set-the-requesters-of-the-agent).

## Logger names

Each module logs under its own name, except three: `reststroke.calls.arrivals` logs as `reststroke.arrivals`, `reststroke.tools.definitions` logs as `reststroke.definitions`, and `reststroke.models.calls` logs as `reststroke.transitions`, so that a host keeps the names that it already sets or sets one name for the line of each transition.

- A host can set the level or the handler of `reststroke.arrivals`, `reststroke.definitions`, `reststroke.rights`, `reststroke.transitions`, `reststroke.views` and `reststroke.management.commands.expire_calls` in the `LOGGING` setting of its project.
- The `reststroke.gate.*` loggers belong to the gate, which runs as its own process and never imports Django. With no setup, its start command calls `logging.basicConfig(level=logging.INFO)`: these loggers write at the level INFO and above to standard error, in the [default format of Python logging](https://docs.python.org/3/library/logging.html#logging.basicConfig). A host gives the gate its own setup in the table `[logging]` of the config file, a dictionary of `logging.config.dictConfig`; it holds for the loggers of FastMCP and uvicorn too ([Run the gate and add an agent](../how-to/gate-and-agent.md#13-send-the-logs-to-a-tool-of-the-host)).

- `reststroke.arrivals`: see {doc}`the module </api/reststroke/calls/arrivals/index>`.
- `reststroke.definitions`: see {doc}`the module </api/reststroke/tools/definitions/index>`.
- `reststroke.rights`: see {doc}`the module </api/reststroke/rights/index>`.
- `reststroke.transitions`: one line at the level INFO for each change of the status of a call (the arrival, the decision, the forward, the expiry, the stop of an agent). The line has the form `call <id>: <old status> -> <new status>, reason=<code> actor=<user id> rule=<rule id> rule_version=<number>`, where an empty value shows as `-` and the old status of a new call as `(new)`. It holds identifiers and codes only: never the arguments, the message of the requester or the text of the agent. Its record also gives the fields of `call_transition` ([Log record fields](#log-record-fields)). It is written when the change is stored, so a change that is cancelled writes no line. An entry that does not change the status (a fact, an outcome, a refused decision, an observation) writes none. See {py:class}`reststroke.models.AuditEntry`.
- `reststroke.views`: see {doc}`the module </api/reststroke/views/index>`.
- `reststroke.management.commands.expire_calls`: one line at the level ERROR, with the traceback, when the reminder pass fails; see {doc}`the module </api/reststroke/management/commands/expire_calls/index>`.
- `reststroke.gate.server`: see {doc}`the module </api/reststroke/gate/server/index>`.
- `reststroke.gate.agent_key`: see {doc}`the module </api/reststroke/gate/agent_key/index>`.
- `reststroke.gate.client`: see {doc}`the module </api/reststroke/gate/client/index>`.
- `reststroke.gate.config`: see {doc}`the module </api/reststroke/gate/config/index>`.
- `reststroke.gate.sign_in`: see {doc}`the module </api/reststroke/gate/sign_in/index>`.
- `reststroke.gate.__main__`: see {doc}`the module </api/reststroke/gate/__main__/index>`.

## Log record fields

Each log line of reststroke and of the gate gives, as separate attributes of its log record, the code of its kind of event and each value that its text gives, so that a log tool can filter and alert on fields. The text of a line is not public, except the form of the line of `reststroke.transitions`; the codes and the attribute names below stay the same in later versions. Every attribute name has the prefix `reststroke_`, so that none clashes with an attribute of the log record (`name`, `module`, `process`). A value that a line has not is left out, not empty. No attribute holds an argument, a text of the agent, a key, a token or a text of a tool server: only identifiers, short codes, names of the configuration and types of errors. A host reads the attributes in a handler, a filter or a JSON formatter; a text format that names one fails on a line of another logger that lacks it.

| Attribute | Value |
| --- | --- |
| `reststroke_event` | The code of the kind of event, on each line. |
| `reststroke_call_id` | The identifier of the call in reststroke, which the audit entries of the call cite (`AuditEntry.call`). |
| `reststroke_stable_id` | The stable identifier of the call (`Call.stable_id`), the one that the tool gets in the `_meta` key `io.github.tryph0n.reststroke/stable_id`. A line has it where its process has it. |
| `reststroke_old_status`, `reststroke_new_status` | The statuses of a transition; no old status for a new call. |
| `reststroke_code` | A short code: the reason code of a transition, or the code that a refusal or an answer carries. Never a text. |
| `reststroke_actor_id`, `reststroke_rule`, `reststroke_rule_version` | The user, the rule and the rule version of a transition, when it has them. |
| `reststroke_agent` | The name of the agent. |
| `reststroke_tool` | The tool, as `<server>/<name>`. |
| `reststroke_server` | The name of the tool server in the configuration of the gate. |
| `reststroke_revision` | The MCP revision of a tool server, from the configuration of the gate. |
| `reststroke_http_status` | The HTTP status of an answer of reststroke. |
| `reststroke_error_type` | The class name of an error, never its text. |
| `reststroke_host`, `reststroke_port`, `reststroke_mode` | The address of the gate at its start, and its mode, `key` or `sign_in`. |
| `reststroke_field` | The name of a field of the table `[sign_in]` of the configuration of the gate. |
| `reststroke_reason` | The fixed reason why the gate refuses a token: `no exp`, `no sub`, `no requester claim` or `a client ID that is not allowed`. |

| Code | The line | Attributes |
| --- | --- | --- |
| `call_transition` | The change of the status of a call (`reststroke.transitions`). | `call_id`, `stable_id`, `old_status`, `new_status`, `code`, `actor_id`, `rule`, `rule_version` |
| `arrival_no_agent` | The arrival is refused: no agent has the key of the call. | none |
| `arrival_no_agent_key` | The arrival is refused: the call has no agent key. | none |
| `agent_check_no_agent` | The check of an agent key is refused: no agent has the key. | none |
| `agent_check_disabled` | The check of an agent key is refused: the agent is disabled. | `agent` |
| `agent_check_key_ended` | The check of an agent key is refused: the key is past its end date. | `agent` |
| `reminder_pass_failed` | The reminder pass of `expire_calls` failed (with the traceback). | `error_type` |
| `target_function_failed` | The target function of the host raised for the requester without the superuser status. | `call_id`, `stable_id` (at the forward only), `tool`, `error_type`, `code` |
| `target_version_unreadable` | The version of a target cannot be compared at the forward: the version function of the host raised or gave no text, or the call stored no version. The call is refused with `target_changed`. | `call_id`, `stable_id`, `tool`, `error_type` (`MissingVersion` when no version was stored), `code` |
| `sign_in_check_failed` | The check of the host for the sign-in ways that open the pages (`RESTSTROKE_PERSON_SIGN_IN_CHECK`) raised or did not import. The page answers 403, and a decision is refused with `sign_in_way_not_allowed`. | `error_type`, `code` |
| `tool_report_refused` | The report of the tools of a server is refused, and its tools wait for a review. | `server`, `code` |
| `gate_starting` | The gate starts. | `host`, `port`, `mode` |
| `plain_http` | A URL of `[sign_in]` uses plain http. | `field` |
| `key_missing` | A request has no agent key. | none |
| `key_refused` | reststroke refused the agent key. | none |
| `key_agent_disabled` | The agent of the key is disabled. | none |
| `key_ended` | The key of the agent is past its end date. | none |
| `key_no_answer` | reststroke gave no answer to the check of the agent key. When the exchange failed, a `no_usable_answer` line just before it gives its `error_type`. | none |
| `no_usable_answer` | reststroke gave no usable answer. | `call_id`, `http_status`, `code` (of an answer) or `error_type` (the exchange failed) |
| `unknown_requester` | reststroke refused the call: unknown requester. | `call_id` |
| `tool_report_notice_failed` | reststroke did not take the notice of a refused tool report. | `server`, `http_status`, `error_type` |
| `outcome_not_stored` | reststroke did not store the outcome of a forwarded call. | `call_id`, `stable_id`, `http_status`, `error_type` |
| `no_handle` | The gate made no handle for a pending call. | `call_id`, `code` |
| `forward_failed` | The forward to a tool server failed. | `call_id`, `stable_id`, `server`, `error_type` |
| `entrance_unreadable` | The entrance could not read a request and refused it. | none |
| `tool_list_failed` | The tool list of a tool server failed. | `server`, `revision` |
| `tool_server_closed` | A tool server is closed and a call is refused. | `server`, `error_type`, `code` |
| `requester_changed` | The forward names another requester than the one checked. | `call_id`, `stable_id`, `code` |
| `content_unusable` | The later answer of a call has no usable content. | `call_id`, `code` |
| `call_changed` | The call changed after the check, so the gate runs nothing. | `call_id`, `code` |
| `unknown_tool_server` | The call names a tool server that the gate does not serve. | `call_id`, `code` |
| `keys_fetch_failed` | The signing keys of the sign-in could not be fetched. | `error_type` |
| `token_exp_not_finite` | The token has an `exp` that is not finite. | none |
| `token_checks_failed` | The token did not pass the library checks. | `error_type` (of the last failed fetch of the keys) |
| `token_refused` | The token has no exp, no sub, no requester claim or a client ID that is not allowed. | `reason` |

In each row the attribute names are given without the prefix; the record has `reststroke_<name>`.

## The interface of a gate

The routes of the gate interface, their URL names, paths, bodies and answers are in [Gate interface](gate-interface.md#routes).

## The agent side of the gate

- The `_meta` keys carry the prefix `io.github.tryph0n.reststroke/`. See {doc}`the docstring of the gate server </api/reststroke/gate/server/index>`.
- The come-back tool is `reststroke-answer`. See {doc}`the docstring of the gate server </api/reststroke/gate/server/index>`.
- The codes and the texts of the results that the agent gets: see [The codes that the agent gets](gate-interface.md#the-codes-that-the-agent-gets).
- The config format of the gate: see {doc}`the docstring of the config module </api/reststroke/gate/config/index>`.
