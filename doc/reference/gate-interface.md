# Gate interface

This page gives the routes that a gate calls, the shape of each request and answer, and the codes that a gate and an agent get. What the gate and reststroke do at each step (checks, locks, audit entries, log lines) is in [Gate behaviour](gate-behaviour.md). The decisions behind them and their reasons are in [ADR-004: The gate asks reststroke before each call](../adr/004-gate-interface.md).

## Transport

- HTTP with JSON bodies, `Content-Type: application/json` both ways. Each `POST` route answers `unsupported_media_type` to another media type, before it reads the body.
- The package gives `reststroke.urls`, with `app_name = "reststroke"`. The host includes it at a prefix that it chooses (`reststroke/` in [Install in your project](../getting-started/install.md#include-the-urls)). The paths below are relative to this prefix, and `<id>` is the `call` of the answer of the arrival.
- Each request carries the key of the gate: `Authorization: Bearer <key>`. A request without the key of a known gate gets `unknown_gate`, with the header `WWW-Authenticate: Bearer realm="reststroke"` ([The identity of the gate](../adr/004-gate-interface.md#the-identity-of-the-gate)).
- Django gives the other errors to a known gate, with no JSON body: 405 for a method that the route does not take, 400 for a body above `DATA_UPLOAD_MAX_MEMORY_SIZE`, and 500 for a failure.

## Routes

| Method and path | URL name | Purpose | Answer |
|---|---|---|---|
| `POST calls/` | `reststroke:arrival` | the arrival of a call | 201, [the answer](#the-answer) |
| `GET calls/<id>/` | `reststroke:answer` | the later answer of a call | 200, [the answer](#the-answer) |
| `POST calls/<id>/forward/` | `reststroke:forward` | the forward of an accepted call, before the gate runs it | 200, [the answer](#the-answer) |
| `POST calls/<id>/outcome/` | `reststroke:outcome` | the outcome of a call that the gate forwarded | 200 |
| `POST tools/` | `reststroke:tools` | the tools that a tool server serves, on each `tools/list` | 200, `{}` |
| `POST tools/refused/` | `reststroke:tools_refused` | the notice that reststroke refused the tool report of a server | 200, `{}` |
| `POST agents/check/` | `reststroke:agent_check` | whether an agent key is the key of an active agent whose key has not ended | 200 |

The sequence of [ADR-004](../adr/004-gate-interface.md#decision) shows in which order the gate sends these requests for one call. The tool report and its notice are not in it.

## The arrival

`POST calls/`. The body is one JSON object:

| Key | JSON type | Required | Rule | Stored in |
|---|---|---|---|---|
| `agent_key` | string | yes | not empty; the key of an `Agent` | the agent of the key in `Call.agent` and `AgentSession.agent`; the key is not stored |
| `requester` | string | yes | not empty; the value of the `USERNAME_FIELD` of the host user model, exactly as `get_username()` gives it | `Call.requester` |
| `server` | string | yes | 1 to 255 characters | `Call.server_name` |
| `tool` | string | yes | 1 to 255 characters; with `server`, one `Tool` | `Call.tool`, `Call.tool_name` |
| `arguments` | object | no; absent means `{}` | the exact arguments of the tool call | `Call.arguments` |
| `requester_message` | string | no; absent means `""` | | `Call.requester_message` |
| `justification` | string | no; absent means `""` | | `Call.justification` |
| `evidence` | string | no; absent means `""` | | `Call.evidence` |
| `session_reference` | string | yes | 1 to 255 characters | `AgentSession.reference` |
| `origin_reference` | string | yes | 1 to 255 characters | `Call.origin_reference` |
| `requester_proven` | boolean | no; absent means `false` | `true` or `false`; any other value is `invalid_field` | `Call.requester_proof`: `true` is "proven by a sign-in", `false` is "named by the agent" |

- reststroke ignores the keys that it does not know.
- The numbers `NaN`, `Infinity`, `-Infinity`, and a number with a point or an exponent that is out of the range of a float, are invalid JSON (Python `json.loads` accepts them; PostgreSQL `jsonb` and the fingerprint refuse them). An integer of more than 4300 digits is invalid JSON too: Python `json.loads` refuses it.
- Lookups: the agent by the hash of its key; the requester by the lookup of [what reststroke needs from the user model](../getting-started/install.md#what-reststroke-needs-from-the-user-model); the tool by `(server, name)`. The session is found or created by `(agent, session_reference)`: the first call of a session creates it.
- The answer is `201 Created` with [the answer](#the-answer). Each arrival that gets it stores one call.
- reststroke checks in this order and answers the first problem: the key of the gate, the media type, the JSON, the keys in the order of the table, the agent of the key, the characters of the requester, the server, the tool and the two references (`invalid_character`), the requester, then the tool. The codes are in [Errors](#errors).

## The answer

The arrival, the later answer and the forward answer with one JSON object, `{"call": "<id>", "answer": "<answer>"}`:

- `call` is the identifier of the call, a JSON string (`str(call.pk)`). The gate puts it in the URLs of the later answer, the forward and the outcome; it does not parse it.
- `answer` is one of three words: `pending` for a call that waits for a person, `yes` for an accepted call, and `no` for a refused or expired call and for a call that the gate already forwarded.
- With `no`, the answer has one more key, `reason`: the reason that [The codes that the agent gets](#the-codes-that-the-agent-gets) gives, and no other fact of the decision. It is empty for a call that the gate already forwarded.
- With `pending`, the answer has one more key, `deadline`: the deadline of the call (`Call.deadline`), an ISO 8601 date and time in UTC, such as `"2026-11-27T09:30:00+00:00"`. Each `pending` answer has it; when a call gets its deadline: [The answer](../adr/004-gate-interface.md#the-answer).
- A gate ignores the keys of an answer that it does not know, so a later version can add a key without breaking a gate.

## The later answer

`GET calls/<id>/`. The answer is 200 with [the answer](#the-answer). The answer of an `accepted` call also gives the content of the stored call: `server`, `tool`, `arguments` (the stored copy) and `requester` (the user name that reststroke recorded, `get_username()`). The answer of another status gives none of them. An unknown identifier gets `unknown_call`.

## The forward

`POST calls/<id>/forward/` with `Content-Type: application/json`; reststroke does not read the body. The answer is 200 with [the answer](#the-answer). Its `yes` has two more keys, `requester`: the user name that reststroke recorded for the call, and `stable_id`: the stable identifier of the call (`Call.stable_id`, a UUID version 4 as text, random, unique and never changed); only the request that forwards the call gets this `yes`. After the media type, an unknown identifier gets `unknown_call`. The checks before the forward, and the answer of each case, are in [The forward](gate-behaviour.md#the-forward).

## The outcome

`POST calls/<id>/outcome/` with the body `{"outcome": "succeeded"}` or `{"outcome": "failed"}`. The answer is 200 with `{"call": "<id>", "outcome": "<outcome>"}`.

reststroke checks in this order: the key of the gate, the media type, the JSON (`invalid_json`), the outcome (`invalid_field` with `"field": "outcome"` for a value other than `succeeded` or `failed`), the call (`unknown_call`), then whether the call takes an outcome (`outcome_not_open`). When the gate reports, and the delay after the forward: [The outcome](gate-behaviour.md#the-outcome).

## The tool report

`POST tools/` with the body `{"server": "<name>", "tools": [<tool>, ...]}`. `server` is the name of the tool server in the config of the gate. Each tool is its MCP definition (`name`, `title`, `description`, `inputSchema`, `outputSchema`, `annotations`, `_meta` and the other keys), with no namespace in the name. The answer is 200 with `{}`.

reststroke checks in this order: the key of the gate, the media type, the JSON (`invalid_json`), `server` (`invalid_field` with `"field": "server"`: absent, not a string, or empty), `tools` (`invalid_field` with `"field": "tools"`: not a list, an item that is not an object, a name that is absent, not a string, empty or given twice, or a nesting deeper than `MAX_DEPTH`, 100 levels from the list), then the characters (`invalid_character` for U+0000 or a surrogate code point in the server, a name, a key or a text of a definition). What reststroke stores, and what a refused report forgets: [What reststroke stores and forgets](gate-behaviour.md#what-reststroke-stores-and-forgets).

## The notice of a refused tool report

`POST tools/refused/` with the body `{"server": "<name>", "code": "<code>"}`. The gate sends it after a refused report. The answer is 200 with `{}`.

reststroke checks in this order: the key of the gate, the media type, the JSON (`invalid_json`), `server` (as on `POST tools/`), `code` (`invalid_field` with `"field": "code"`: absent, not a string, or not 1 to 64 ASCII letters, digits or `_`, the `SHORT_CODE` of `reststroke.utils.codes`), then the characters of `server` (`invalid_character`).

## The check of an agent key

`POST agents/check/` with the body `{"agent_key": "<key>"}`. The answer is 200:

- `{"answer": "yes"}` for the key of an active agent whose key has not ended;
- `{"answer": "no", "reason": "agent_disabled"}` for the key of a disabled agent;
- `{"answer": "no", "reason": "agent_key_ended"}` for the key of an active agent whose end date (`Agent.key_end_date`) is before the day of the check. The day is the day of the check in `TIME_ZONE`, and the end date itself still passes. A disabled agent whose key has ended gets `agent_disabled`.

reststroke checks in this order: the key of the gate, the media type, the JSON (`invalid_json`), the key (`invalid_field` with `"field": "agent_key"`: absent, not a string, or empty), then the agent (`unknown_agent`). The lookup is the one of the arrival, so a key with U+0000 or a surrogate code point is a key of no agent. What the route stores and logs: [The check of an agent key](../adr/004-gate-interface.md#the-check-of-an-agent-key).

## Errors

- The body is `{"error": "<code>"}`. With `invalid_field`, it has one more key, `"field": "<key of the request>"`. The error does not repeat the values of the request.
- An error stores no call, no session and no audit entry. A refused tool report can forget the definitions of its server ([What reststroke stores and forgets](gate-behaviour.md#what-reststroke-stores-and-forgets)).
- A code has the same status on each route that gives it.

| Code | HTTP status | When |
|---|---|---|
| `unknown_gate` | 401 | the request does not carry the key of a known gate; on each route |
| `unsupported_media_type` | 415 | the `Content-Type` of a `POST` is not `application/json` |
| `invalid_json` | 400 | the body is not JSON, not a JSON object, holds `NaN`, `Infinity`, a float out of range or an integer of more than 4300 digits, or is nested too deep to parse |
| `invalid_field` | 422 | a key breaks its rule: at the arrival, a required key is absent, a key has the wrong JSON type, a required string is empty, or a reference, a server or a tool is longer than 255 characters; on the other routes, the rule that their section gives |
| `invalid_character` | 422 | the requester, server, tool, session reference or origin reference of an arrival holds U+0000 or a surrogate code point (U+D800 to U+DFFF); also such a character in a tool report, and in the server of a notice of a refused report |
| `unknown_agent` | 403 | no `Agent` has the key `agent_key`, at the arrival and at the check of an agent key |
| `unknown_requester` | 422 | no user has this user name, or the user found has another `get_username()` than the name sent, as with a lookup that ignores case |
| `unknown_tool` | 422 | no `Tool` has this server and name, for a requester in the list of the agent; for another requester the call is stored and refused |
| `unknown_call` | 404 | no call has this identifier |
| `outcome_not_open` | 409 | the call takes no outcome: it is not `forwarded`, it already has an outcome, or the delay after its forward has passed |

A gate reads these statuses: it gives the agent `no` with `not_allowed` for `unknown_requester` with 422 (also with 400, so that an update of the two versions keeps the answer) and reads `unknown_agent` with 403 as an unknown key; how it reads the answer to a tool report is in [The tool report](gate-behaviour.md#the-tool-report). Update the gate with reststroke: a gate of an earlier version gives the agent `no_answer` for an unknown name, and a 503 `no_answer` for a key past its end date (it does not read `agent_key_ended`), and `no` with `not_allowed` for a name outside the list, so a holder of an agent key could tell the names that exist.

## The codes that the agent gets

The `reason` of a refused call comes from its refused decision: for a person, one of the four codes `not_requested`, `wrong_value`, `against_policy` and `other`; for a rule, `refused_by_rule`. A refusal by a person from a version that had no codes gives `other`. No answer holds the text that a person wrote. A call with no refused decision (refused at the arrival, at the forward, at a change of its agent or of the list of its agent, or expired) gives the code of the audit entry that refused or expired it, through the rules below (`reststroke.calls.arrivals.refusals_of()` and `public_reason()`). The audit entry and the admin keep the stored code.

- **The codes about a person.** Eight stored codes tell a fact about a person: `requester_not_allowed`, `requester_left_list`, `inactive_requester`, `requester_right_lost`, `no_right_to_decide`, `daily_limit_reached`, `own_call_reserved` and `own_call_above_rights`. The agent gets the stored code only when its list names the person whom the code is about, as a person or through a group: the requester, or for `no_right_to_decide` each person who accepted the call, so that code needs all of them on the list. Else it gets `not_allowed`. The list is read at each answer, so `requester_not_allowed` and `requester_left_list` give `not_allowed` unless the list names the requester again. `not_allowed` is never stored. The gate gives the same `not_allowed` for the error `unknown_requester` ([Errors](#errors)).
- **The target codes.** `target_not_visible`, `target_not_found` and `target_not_declared` give `target_not_visible`. So does `declaration_changed` when the tool declares a `target` argument. The declaration that the tool has at the time of the answer decides, so a later answer can give another code than an earlier one.
- **The precise codes.** The other codes reach the agent as they are: `missing_argument`, `unexpected_argument`, `wrong_type`, `unknown_type`, `text_too_long`, `character_not_allowed`, `unstorable_character`, `arguments_too_deep`, `agent_disabled`, `agent_key_changed`, `agent_key_ended`, `tool_removed`, `tool_to_review`, `several_approvals`, `target_changed`, `declaration_changed` (for a tool with no `target` argument) and `deadline_passed`.
- **The codes of the gate.** The gate gives its own codes under the key `error` of a `no`, not under `reason`, and reststroke stores none of them: `missing_field` (with `field`), `no_answer`, `unknown_handle`, `call_expired`, `call_changed` and `forward_failed`. When each one comes: [The come back](gate-behaviour.md#the-come-back), [The forward](gate-behaviour.md#the-forward) and [The outcome](gate-behaviour.md#the-outcome).

The label of each stored code is in [Reason codes](reason-codes.md). The reasons of these rules are in ADR-004, [The codes that the agent gets](../adr/004-gate-interface.md#the-codes-that-the-agent-gets).

## What the agent gets

The gate answers a `tools/call` of the agent, and a come back with the tool `reststroke-answer`, in one of these forms. Each form but the first is a tool execution error whose text is a JSON object.

- `yes`: the result of the tool.
- `no` with a reason: `{"answer": "no", "reason": "<reason>"}`, with the reason of [The codes that the agent gets](#the-codes-that-the-agent-gets). The reason is empty for a call that the gate already forwarded.
- `no` with a code of the gate: `{"answer": "no", "error": "<code>"}`, with one more key, `field`, for `missing_field`.
- `pending`: `{"answer": "pending", "handle": "<handle>", "deadline": "<deadline>", "next": "<text>"}`. `deadline` is the deadline that the handle holds, in ISO 8601 UTC ([The handle](gate-behaviour.md#the-handle)). `next` tells the agent to call `reststroke-answer` with the handle before the deadline.

In key mode, the gate refuses an HTTP request of the agent whose header holds no key of an active agent whose key has not ended before it reads the request: see [The refusals of the gate in key mode](#the-refusals-of-the-gate-in-key-mode).

## The refusals of the gate in key mode

In key mode (no `[sign_in]` table in the config of the gate), the program of the agent sends its key in `Authorization: Bearer <key>` on each HTTP request, and the gate asks reststroke about it with [the check of an agent key](#the-check-of-an-agent-key). The gate itself refuses a request in these four cases, before it reads the request. The refused request reaches no MCP session and no tool server. The body is `{"error": "<code>"}`, as in [Errors](#errors), with `Content-Type: application/json`.

| Case | HTTP status | Header | Body |
|---|---|---|---|
| no `Authorization` header, a scheme other than `Bearer` (`bearer` in any case is read as `Bearer`), an empty key, or a key that reststroke answers `unknown_agent` | 401 | `WWW-Authenticate: Bearer` | `{"error": "unauthorized"}` |
| the key of a disabled agent | 403 | none | `{"error": "agent_disabled"}` |
| the key of an agent past its end date | 403 | none | `{"error": "agent_key_ended"}` |
| no answer of reststroke within `time_limit`, or any other answer to the check of the key (an error, `unknown_gate`, a body that is not the expected JSON) | 503 | none | `{"error": "no_answer"}` |

- `unauthorized` is a code of the gate, not of reststroke: reststroke never sends it.
- In sign-in mode these refusals do not exist: the header holds the token of the user and the gate does not ask reststroke about it. A call of a disabled agent gets the stored refusal `agent_disabled`, and a call of a key past its end date gets the stored refusal `agent_key_ended`, at the arrival, not a 403 ([ADR-007](../adr/007-gate-sign-in.md)).
- The reasons of these statuses and the log line of each refusal: [The identity of the agent](../adr/004-gate-interface.md#the-identity-of-the-agent).
