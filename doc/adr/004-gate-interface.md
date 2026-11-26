# ADR-004: Interface between a gate and reststroke

- **Status:** accepted
- **Date:** 2026-11-25
- **Issue:** #147 (T1.4.1, arrival of a call)

## Context

The gate holds the tool keys and asks reststroke about each call (#18, #128). It forwards the call only on "yes". This ADR sets the shape of that interface: the request, the answers, the errors, and how the gate learns the later answer. #148 (later answer), #129 (rules at arrival) and #128 (the gate) use this shape.

## Decision

### Transport and URLs

- HTTP with JSON bodies, `Content-Type: application/json` both ways.
- The package gives `reststroke.urls` with `app_name = "reststroke"`. The host includes it at a prefix that it chooses; the demo includes it at `reststroke/`. The paths below are relative to this prefix.
- `POST calls/`, URL name `reststroke:arrival`: the arrival of a call. Built by #147.
- `GET calls/<id>/`, URL name `reststroke:answer`: the later answer. Shape set here, built by #148.
- `POST calls/<id>/forward/`, URL name `reststroke:forward`: the forward of an accepted call. Built by #32.
- `POST calls/<id>/outcome/`, URL name `reststroke:outcome`: the outcome that the gate reports for a call that it forwarded. Built by #185.
- No version segment in the path. A second version, if one comes, adds new paths.

### The request of the arrival

The body is one JSON object:

| Key | JSON type | Required | Rule | Stored in |
|---|---|---|---|---|
| `agent` | string | yes | not empty; an `Agent.name` | `Call.agent`, `AgentSession.agent` |
| `requester` | string | yes | not empty; the value of the `USERNAME_FIELD` of the host user model | `Call.requester` |
| `server` | string | yes | not empty | `Call.server_name` |
| `tool` | string | yes | not empty; with `server`, one `Tool` | `Call.tool`, `Call.tool_name` |
| `arguments` | object | no; absent means `{}` | the exact arguments of the tool call | `Call.arguments` |
| `requester_message` | string | no; absent means `""` | | `Call.requester_message` |
| `justification` | string | no; absent means `""` | | `Call.justification` |
| `evidence` | string | no; absent means `""` | | `Call.evidence` |
| `session_reference` | string | yes | 1 to 255 characters | `AgentSession.reference` |
| `origin_reference` | string | yes | 1 to 255 characters | `Call.origin_reference` |

- These are the fields of #18: agent, requester, tool, exact arguments, requester message, the texts of the agent, session and origin reference. The names follow the model fields.
- `arguments` is an object and may be absent.
- reststroke ignores the keys that it does not know.
- The numbers `NaN`, `Infinity`, `-Infinity`, and a number out of the range of a float, are invalid JSON. (Python `json.loads` accepts them; PostgreSQL `jsonb` and the fingerprint refuse them.)
- Lookups: the agent by `Agent.name`; the requester with `get_user_model()._default_manager.get_by_natural_key(value)`; the tool by `(server, name)`. The session is found or created by `(agent, session_reference)`: the first call of a session creates it.

### The answer

- Arrival: HTTP `201 Created`, body `{"call": "<id>", "answer": "<answer>"}`, with the answer of the rules (#129). Each arrival creates a call row.
- `call` is a JSON string. The gate keeps it and puts it in the URL of the later answer; it does not parse it. In #147 it is `str(call.pk)`.
- `answer` is one of three words: `yes`, `no`, `pending`, the words of #18 and #129. The statuses of a call stay internal. A rule can answer `yes` or `no` at arrival (#129).
- With `no`, the answer has one more key, `reason`: the reason of the person (#148), and no other fact of the decision. #148 builds it; a rule refusal gives the reason `refused_by_rule` (#129); a call refused at entry has no decision, so its reason is the `reason_code` of its first audit entry (`missing_argument`, `unexpected_argument`, `wrong_type` or `unknown_type`, #177, `text_too_long`, `character_not_allowed` or `unstorable_character`, #178, `inactive_requester`, #179, `daily_limit_reached`, #124, or `target_not_visible`, #181; the audit entry of a call on a record keeps the real code, `target_not_visible`, `target_not_found` or `target_not_declared`, and the gate always gets `target_not_visible`), at arrival and when the gate asks later. A call refused before the gate forwards it (#184) has no refused decision either: it answers `no` with the `reason_code` of the audit entry of that refusal, shown as at entry (see "The forward"). An expired call has no decision either: it answers `no` with the `reason_code` of the audit entry of its expiry, `deadline_passed` (#183).
- With `pending`, the answer has one more key, `deadline`: the deadline of the call (`Call.deadline`), an ISO 8601 date and time in UTC, such as `"2026-11-27T09:30:00+00:00"` (#186). The arrival, the later answer and the forward give it. A call that waits for a person gets its deadline at arrival (#183), and a call that the forward sends back to `pending` gets it in that step (#211), so its first `pending` answer, the answer of the forward, already carries it. So each `pending` call has a deadline, and the deadline of a call does not change once it is set. The gate refuses a `pending` answer with no usable `deadline` (see "The handle of the gate").
- A gate ignores the keys of an answer that it does not know, so a later ticket can add a key without breaking a gate.

### The errors

- Body `{"error": "<code>"}`, `Content-Type: application/json`. With `invalid_field`, one more key `"field": "<key of the request>"`. The error does not repeat the values of the request.
- An error stores nothing: no call, no session, no audit entry (#147).

| Code | HTTP status | When |
|---|---|---|
| `unsupported_media_type` | 415 | the `Content-Type` is not `application/json` |
| `invalid_json` | 400 | the body is not JSON, not a JSON object, or holds `NaN`, `Infinity` or a number out of range |
| `invalid_field` | 400 | a required key is absent, a key has the wrong JSON type, a required string is empty, or a reference is longer than 255 characters |
| `invalid_character` | 400 | (#178) the agent, requester, server, tool, session reference or origin reference holds U+0000 or a surrogate code point (U+D800 to U+DFFF) |
| `unknown_agent` | 400 | no `Agent` has this name |
| `unknown_requester` | 400 | no user has this user name |
| `unknown_tool` | 400 | no `Tool` has this server and name |
| `unknown_call` | 404 | (#148) no call has this identifier |
| `outcome_not_open` | 409 | (#185) the call takes no outcome: it is not `forwarded`, it already has an outcome, or the delay after its forward has passed (see "The outcome") |

- reststroke checks in this order and reports the first problem: the media type, the JSON, the keys in the order of the table of the request, then the characters of the names and references (`invalid_character`), then the agent, the requester, the tool.
- Django gives the other errors, with no JSON body: 405 for a method other than `POST`, 400 for a body above `DATA_UPLOAD_MAX_MEMORY_SIZE`, 500 for a failure. A gate treats each answer that is not `201` (arrival) or `200` (later answer, forward) with a known `answer` as a refusal (#128). A report of an outcome that does not get `200` changes nothing for the agent (#185).
- An error and a refusal are different. An error: the request cannot become a stored call. A refusal: the call is stored as refused and the answer is `no` (#28, #129).

### The later answer: the gate polls

- After `pending`, the call does not reach the tool and the agent is informed (#128). To learn the later answer, the gate asks `GET calls/<id>/` with the identifier of the arrival. When and how often it asks (while it holds the call, or when the agent comes back) is the choice of #128. The answer has the shape of "The answer", with HTTP 200.
- The arrival needs no change for it (#148): the answer of the arrival already carries `call`.
- No push from reststroke to the gate, no long wait inside the request, and no second `POST` of the same call to get the answer (see Reasons).

### The handle of the gate

- On `pending`, the gate keeps the exact call in memory under a handle, with the deadline of the `pending` answer, and gives the agent the tool execution error `{"answer": "pending", "handle": "<handle>", "deadline": "<deadline>", "next": "<text>"}`, the deadline in ISO 8601 UTC. The agent comes back with the tool `reststroke-answer` and the handle. A later `pending` answer keeps the handle and its deadline. A restart of the gate loses the handles.
- The gate learns the deadline only from the key `deadline` of the `pending` answer that gives the handle: the arrival, or the forward for a call that waits again (#211) (#186). The gate refuses a `pending` answer whose `deadline` is absent, is not a string, is not ISO 8601, or has no UTC offset: the agent gets `no_answer`, the log gets the code `bad_deadline`, and the gate keeps no handle.
- A handle is 32 random hexadecimal digits (`uuid4`), a hyphen, and the deadline in whole seconds since 1970-01-01 UTC.
- A handle lives until its deadline. Each time the gate keeps or takes a handle, it drops each handle whose deadline is now or past, as reststroke counts it (`decide()`, `expire_calls`), so a dropped handle leaves the memory even if the agent never comes back.
- A come back with a handle that the gate does not hold sends no request to reststroke. It gives the tool execution error `{"answer": "no", "error": "call_expired"}` when the handle has the form above and its deadline is now or past, else `{"answer": "no", "error": "unknown_handle"}`.
- A handle past its deadline never leads to a forward. After the later answer `yes`, the gate checks the deadline again, before it asks the forward: past it, the agent gets `call_expired` and the gate sends no forward. A `pending` answer whose deadline is now or past gives `call_expired`, and the gate keeps no handle.
- The description of `reststroke-answer` states that a handle lives until the deadline of its call, given in the `pending` result, that it then gives `call_expired`, that it works once, and that a restart of the gate loses it.

### The forward

- The gate asks the forward when it holds an accepted call and is about to run it. It sends `POST calls/<id>/forward/` with `Content-Type: application/json` (else 415); reststroke does not read the body. The identifier is the `call` of the arrival.
- In one transaction, with a row lock, reststroke computes the fingerprint of the stored call again and compares it with the fingerprint of the last accepted decision, whoever accepted (a person or a rule).
  - `accepted` and equal: reststroke checks the rights again, in the same transaction and under the same lock (#184), because they can change while the call waits (#39). The checks run in this order, and the first that fails gives the reason code: the tool of the call still exists (`tool_removed`); the arguments of the call still match the declaration of the tool (`declaration_changed`); the requester is active (`inactive_requester`); the requester of a call that is not above their rights can still make calls to the tool (`requester_right_lost`; a call above the rights skips this check, because its requester never had the right, #179); the person who accepted can still decide the call (`decision_refusal()`, as at the decision: `no_right_to_decide`, `own_call_above_rights` or `own_call_reserved`; a call that a rule accepted has no person to check); last, the requester can still see each target (`target_refusal()`, #181). The tool and the declaration come first, because the other checks need them; the function of the host runs last, only when all the rights hold. Each check reads the database at this moment: no cache.
    - The rights hold: the call becomes `forwarded`, with one audit entry (actor empty, `accepted` to `forwarded`, the fingerprint). The answer is `yes`, with one more key, `requester`: the user name that reststroke recorded for the call (#182). The gate runs the tool.
    - A check fails: the call becomes `refused`, with one audit entry (actor empty, `accepted` to `refused`, the reason code, the computed fingerprint) and no decision, as a refusal at entry, because no rule and no person decides it. A removed tool or a changed declaration gives this refusal, not an error. The answer is `no` with the reason code, except that `declaration_changed` and the three target codes give `target_not_visible` (`public_reason()`): a target that cannot be checked gives the gate the same refusal as a target that the requester cannot see. The audit entry keeps the real code.
  - `accepted` and different: the call becomes `pending`, with one audit entry that has the reason code `fingerprint_mismatch` and the computed fingerprint. The answer is `pending`: the call waits for a new decision. A call with no deadline, because a rule accepted it at arrival, gets one in the same step, under the same lock: its arrival time plus `RESTSTROKE_DEADLINE_SECONDS`, as a call that waits for a person at arrival (#211). A call that a person accepted keeps the deadline of its arrival. If the deadline is already past, the next pass of `expire_calls` expires the call. The audit entry keeps the fingerprint that the forward computed and compared, before this deadline is set: the fingerprint of the call as the gate found it, which differs from the accepted fingerprint only by the change. For a call that gets its deadline here, the later entries (a decision, a refused decision, the expiry) carry a fingerprint that covers the deadline, so it differs from this one. The stored fingerprint (`Call.fingerprint`) stays the fingerprint of the arrival, which covers no deadline: a person can refuse the call, but an acceptance is refused with `fingerprint_mismatch`, even if the stored call gets back the content of its arrival. A refusal or the expiry ends the call with `no`.
  - Any other status: no change and no audit entry. The answer is the answer of the status; a `forwarded` call answers `no` with an empty `reason`, so an accepted call passes the gate once.
- The answer has the shape of "The answer", HTTP 200. `GET calls/<id>/` on a `forwarded` call also gives `no` with an empty `reason`. An unknown identifier gives `unknown_call` (404).
- The requester that each tool of the host that the gate calls (read and write tools) learns (#182): only the "yes" of the forward carries `requester`, and the gate refuses the call if that "yes" has none. The gate removes each `_meta` key of the agent that starts with `io.github.tryph0n.reststroke/`, then sets `io.github.tryph0n.reststroke/requester` in the `_meta` of the `tools/call` that it sends to the tool server, with the recorded requester. The tool server trusts it as it trusts the tool key: only the gate holds the key, and the agent cannot set this value, neither in the arguments nor in its own `_meta`. The tool reads only this exact key: the gate passes the other `_meta` keys of the agent unchanged, so look-alike keys are not the requester. The tool reads the key and filters what it returns; a tool that needs a requester refuses a call without it.
- The gate sends to a tool server only the tool list (`tools/list`) and the tool calls that reststroke accepted (`tools/call`) (#206). The list is closed: a middleware of the gate refuses each other request of the agent with the MCP error `Method not found` (-32601), before it reaches a tool server, so a method that the gate does not name, such as one of a later MCP version, is refused too. This covers `resources/list`, `resources/templates/list`, `resources/read`, `prompts/list`, `prompts/get` and `completion/complete`. The session start passes, and the gate answers it itself: `initialize` in MCP 2025-11-25, `server/discover` in MCP 2026-07-28. `ping` passes; it exists only in MCP 2025-11-25 (2026-07-28 removed it). The notifications pass. The gate still announces the capabilities `prompts`, `resources` and `logging` to the agent (FastMCP announces them for any server, also for a server with tools only), but each request that uses them is refused. A tool server cannot give resources or prompts to the agent through the gate until a later ticket sends them through reststroke.
- The gate holds the call that it forwards, and reststroke holds the stored call. A person accepts only when the stored call still has the fingerprint of its arrival (a decision with another fingerprint is refused with `fingerprint_mismatch`), so the call that the gate runs is the call that the person saw.

### The outcome

- When the tool answers a call that the gate forwarded, the gate reports the outcome before it gives the result to the agent (#185): `POST calls/<id>/outcome/` with `Content-Type: application/json` (else 415) and the body `{"outcome": "failed"}` when the tool answers with a tool error (`isError` true), else `{"outcome": "succeeded"}`. The identifier is the `call` of the arrival. A forward with no answer of the tool (`forward_failed`: the tool server is down or does not answer) reports nothing, because the call may have run or not.
- In one transaction, with a row lock, reststroke stores the outcome in `Call.outcome` only when the call is `forwarded`, has no outcome, and the report comes before the end of the delay after the forward: `RESTSTROKE_OUTCOME_SECONDS`, an integer number of seconds, 3600 (one hour) when unset, counted from the time of the audit entry of the forward. The answer is HTTP 200, `{"call": "<id>", "outcome": "<outcome>"}`. The status does not change and no audit entry is written: T2.9.1 (#44) adds the outcome to the audit entries.
- Else the outcome does not change and the answer is `outcome_not_open` (409), the same code whether the call is not `forwarded`, already has an outcome, or is past the delay: the answer tells no other fact of the call. reststroke checks in this order: the media type, the JSON (`invalid_json` for a body that is not a JSON object), the outcome (`invalid_field` with `"field": "outcome"` for a value other than `succeeded` or `failed`; `unknown` never comes from the gate), then the call (`unknown_call`, 404).
- The command `expire_calls` also gives the outcome `unknown` to each `forwarded` call with no outcome whose forward is the delay old or more (`reststroke.outcomes.give_unknown_outcomes()`), and writes `Expired calls: <n>, unknown outcomes: <m>`. A call gets one outcome, and it is final (#39): the report and the pass lock the row of the call and check it under the lock; the pass skips a call that a report holds and takes only a call with no outcome, and a report is refused from the end of the delay, when the pass can take the call.
- The gate does not send a report again. A report that fails (an error, a status other than 200, or no answer within the time limit of the gate) is only logged, the agent gets the result of the tool, and the call gets `unknown` after the delay.

### CSRF and the media type

- The view is exempt from the CSRF check of Django (`django.views.decorators.csrf.csrf_exempt`). The tests use `Client(enforce_csrf_checks=True)` and one real HTTP request.
- The view requires `Content-Type: application/json` (else 415).
- The view does not read `request.user` and needs no login. The identity of the gate is #137.

### The arrival transaction

`receive_call()` resolves the agent, the requester and the tool first (an unknown one raises before any write). Then the rules of the tool are read, before the block (#129). Then, in one `transaction.atomic()`:

0. the checks that refuse a call at entry, in this order: the arguments against the declaration of the tool, the active state of the requester, the record that the requester can see (#181), then the daily limit (#124): a requester who has no right to make calls to the tool and who already has the daily limit of calls above their rights is refused with `daily_limit_reached`. Only then the rules run;
1. the "accept" rules of the tool that have a daily budget are locked (`select_for_update()`, in pk order), and their acceptances since midnight in the default time zone are counted; then the rules give the outcome, in plain Python (#129, #131). With no such rule, nothing is locked;
2. `AgentSession.objects.get_or_create(agent=..., reference=session_reference)`;
3. a `Call` with the status of the outcome (`pending`, `accepted` or `refused`), `tool_name=tool.name`, `server_name=tool.server`, `deadline` (for a `pending` outcome, `created_at` plus `RESTSTROKE_DEADLINE_SECONDS`; else empty) (#183), `rights_class` (`within_rights` or `above_rights`; empty for a call refused at entry) (#179), and `fingerprint = call.compute_fingerprint()` set before the first `save()` (#30);
4. for an accepted or refused outcome, a `Decision` with no person: `rule` is the pk of the rule that decided, an acceptance stores the fingerprint of the call, a refusal stores the reason `refused_by_rule`;
5. `AuditEntry.objects.create(...)` with `old_status=""` and `new_status=call.status`: `actor` empty, `rule` the pk of the cited rule (empty when no rule applies), `reason_code` `rule_evaluation_failed` when a failed rule gives `pending`, `sends_data_out` when an "accept" rule matches a call to a tool marked "sends data out" (#132), `daily_budget_used_up` when an "accept" rule past its daily budget gives `pending` (#131), or `above_rights` when an "accept" rule matches a call above the rights of its requester, which waits (#179) or `agent_without_right` when an "accept" rule accepts a call from an agent with no right to the tool (#180) (else empty), and `fingerprint` the fingerprint of the call for an acceptance (else empty) (#44).

Any exception inside the block rolls back all of it (#18). The rules are read before the block and no exception is caught there. Their outcome is computed after the lock, so two calls at the same moment cannot both pass the last call of a budget (#131).

## Reasons

- **No version segment.** The host chooses the prefix, and before 0.1.0 the interface can still change (T5.2 #84: "after 0.1.0, the users of reststroke rely on its public API"). A second version, if one comes, adds new paths (hinge rule).
- **Request fields.** `arguments` is an object and may be absent, as in MCP: `arguments?: { [key: string]: unknown };` (MCP schema 2025-11-25, `CallToolRequestParams`).
- **Unknown keys.** Source, AuthZEN 1.0: "To ensure forward compatibility, receivers MUST ignore unknown fields present in request or response bodies".
- **Numbers.** Source, RFC 8259 section 6: "Numeric values that cannot be represented in the grammar below (such as Infinity and NaN) are not permitted."
- **Lookups.** `get_by_natural_key` "Retrieves a user instance using the contents of the field nominated by USERNAME_FIELD" (Django docs, `BaseUserManager.get_by_natural_key`). The tool is one `(server, name)` pair (ADR-003: "A tool is one `(server, name)` pair"). `AgentSession` is unique for the pair `(agent, reference)` (ADR-003).
- **201 Created.** RFC 9110 section 15.3.2, 201 Created: "the request has been fulfilled and has resulted in one or more new resources being created".
- **An opaque `call`.** An opaque string lets a later version change the identifier without a change of the type.
- **Three answer words, not the statuses.** The statuses are five today and can grow, and a gate needs only to know when to forward (#128: *it forwards the call only on "yes"*).
- **A known error code per reason.** One code per reason so that the gate can log it.
- **Error and refusal.** AuthZEN makes the same split: its HTTP errors "are unrelated to the outcome of an authorization decision and are distinct from it" (AuthZEN 1.0, errors). A gate refuses when reststroke fails: "If reststroke does not answer, answers with an error or answers too late, the gate refuses the call" (#128).
- **The gate polls.**
  - No push from reststroke to the gate: the crossroads has no worker (#27, out of scope: "the crossroads has no worker"), and a push needs one, plus a URL and an identity for the gate.
  - No long wait inside the request: a person decides in minutes or days (ADR-001), and MCP Tasks says of a blocked request: "Many clients and transport intermediaries impose timeouts that make this impractical beyond a few seconds." MCP Tasks gives a durable task identifier and polls: "Polling is the default."
  - No second `POST` of the same call to get the answer: "Two identical calls are still two calls, each decided alone" (#147).
- **The deadline in the `pending` answer (#186).**
  - The gate drops the handle of a call past its deadline (#39), so it needs the deadline of reststroke. A new key needs no new route and no new request: "A gate ignores the keys of an answer that it does not know, so a later ticket can add a key without breaking a gate." The same key covers the call that waits again (#211), because the forward answers with `_answer_body` too.
  - A length in the settings of the gate would repeat `RESTSTROKE_DEADLINE_SECONDS`, which the host can change, and the gate does not know when the forward gave a deadline to a call that waits again (#211).
  - ISO 8601 in UTC, as the dates of the fingerprint (ADR-003: "dates in ISO 8601 UTC"). A time with no offset is refused, because "A naive object does not contain enough information to unambiguously locate itself relative to other date/time objects" (Python docs, `datetime`).
  - A `pending` answer with no usable deadline is refused, as each answer that the gate cannot use (#128): a handle with no deadline would have no bounded lifetime.
- **The lifetime of a handle.** A handle works as a bearer token, and the MCP guidance on stateful tools (non-normative) says that it should be "generated with sufficient entropy (e.g., a UUIDv4) and given a bounded lifetime" (#39). The same section: "the server's retention policy should be stated in the creation tool's description" and "A call against an expired or unknown handle should return a tool execution error that says so, so the model can recover by creating a new one." #186 puts the lifetime in the description of the come-back tool.
- **The deadline in the handle.** The same MCP section says: "Handles that encode internal structure invite parsing or guessing; opaque identifiers do not." The handle shows one fact, its deadline, which the `pending` result already gives the agent. It lets the gate say `call_expired` for a dropped handle (#186: "A come back with this handle gives a tool execution error that says the call expired") and keep nothing for it, also after a restart. A list of the dropped handles would keep memory for each one. A changed suffix changes only the error word: the gate finds a call only by the exact handle, with its random part, and takes the deadline from the answer of reststroke, never from the handle.
- **The check before the forward.** An accepted call does not expire in reststroke (#39: "An accepted call that the agent does not send does not expire"), so the forward does not check the deadline. The deadline can pass while the gate waits for the later answer. The gate drops a handle past its deadline (#186: "The gate drops the handle of a pending call past its deadline"), so it checks the deadline again and does not use such a handle for a forward either.
- **Why not the AuthZEN shape.** The OpenID AuthZEN Authorization API 1.0 (Final, published 11 January 2026) is the nearest standard. reststroke does not take its shape:
  - An AuthZEN evaluation answers `{"decision": true|false}`. It has no "pending". The answer "pending" comes in the AuthZEN Access Request and Approval Profile, which is a draft (Draft 1); a requestable denial there must carry `expires_at`, and M1 has no deadline (#39).
  - An AuthZEN evaluation creates nothing. A call of reststroke is a stored row with its own identifier, decided alone (#147).
  - agentgateway, the gate of #128 that speaks AuthZEN, sends the user, the tool name and the agent, and reads only the boolean decision (agentgateway, `examples/mcp-authzen`). It sends no arguments, no session and no origin reference, so it cannot send the fields of #18 without an adapter (#128 already says it lacks the arguments). The AuthZEN shape would not let it use reststroke as it is.
  - The JSON of reststroke follows the AuthZEN rule on unknown keys. If a host needs an AuthZEN entry point later, it is a second view in front of `receive_call()` (hinge rule).
- **CSRF exempt.** A gate is not a browser and has no CSRF token, so with `CsrfViewMiddleware` its `POST` gets 403. The test client hides this (pitfall of #147).
- **JSON media type required.** A web page in a browser sends a cross-site `POST` with no preflight only with the content types `application/x-www-form-urlencoded`, `multipart/form-data` and `text/plain` (Fetch Standard, "CORS-safelisted request-header"). With `application/json`, the browser first sends a preflight, and reststroke sends no CORS header, so a web page cannot send a call through the browser of a user.
- **The requester comes with the forward, in the `_meta`.** The gate already asks the forward before it runs a call, and reststroke holds the recorded requester, so the "yes" carries it: no new route and no new secret. A signed statement needs a signing key shared with each tool, and one tool key for each requester needs a key store that grows with the users; both cost more for the same trust, since the tool already trusts the gate key. The agent cannot reach the value: the gate overwrites the `_meta` key and takes the value from reststroke, never from the call of the agent. A forward answer with no requester is refused, so a tool never gets a call with a missing requester that it might read as "all".
- **The gate reports the outcome.** Only the gate sees the answer of the tool, and #39 asks: "The gate reports the outcome of each call that it forwards, and the call keeps it."
  - A tool error is `failed`: in MCP, `isError` of `CallToolResult` says "Whether the tool call ended in an error." (MCP schema 2025-11-25).
  - A forward with no answer of the tool reports nothing: the gate cannot tell whether the call ran, and #39 gives such a call its outcome: "If the gate reports no outcome within a delay, the outcome of the call is "unknown"".
  - No report is sent again: the agent already has the result, a gate that keeps reports to send needs a store that survives a restart, and the call gets `unknown`, the outcome that #39 sets for a missing report.
- **409 for a report that is not taken.** RFC 9110 section 15.5.10, 409 Conflict: "the request could not be completed due to a conflict with the current state of the target resource". One code for the three cases, as the three target codes give the gate one reason (`public_reason()`), so a client learns no fact of a call from this route.
- **The delay: one hour.** No source gives a number, so this is a default that the host changes with `RESTSTROKE_OUTCOME_SECONDS`. The gate reports in the request of the agent, right after the tool answers, and a request lasts seconds, not more (MCP Tasks, "impractical beyond a few seconds", see "The gate polls"); the pass runs every minute, because "minute precision is enough" (#39). One hour is a wide margin over both, so a slow tool or a late pass does not give `unknown` to a call that the gate reports. A shorter delay would cut the time in which any client can report an outcome until the gate identity (#189), and a longer one would leave a call with no outcome for longer.
- **No audit entry for the outcome yet.** The status does not change, and T2.9.1 (#44) adds the outcome to the audit entries: "Each transition writes an entry with ... the outcome that the gate reported for a forwarded call".
- **Transaction.** The call is written with its fingerprint "computed when the call arrives" (ADR-003). The actor is empty because the field is "Empty when a rule or reststroke acts". Each status change writes its audit entry in the same transaction (#18).

## Consequences

- A `POST` is not idempotent. A gate that sends the same call again gets a second call, which waits for its own decision. On an error or a late answer, the gate refuses the call (#128); it does not send it again.
- The interface becomes public with T5.2 (#84), which lists it in the "Public API" section of the guide.
- A later key is additive: a later ticket can add a key to an answer without breaking a gate.
- The arrival can answer `yes` or `no` (#129): a rule decides the call with no person, the strictest rule wins (refuse, a failed rule, ask, the mark "sends data out", an "accept" rule past its daily budget (#131), accept), and the audit entry cites the lowest pk of that kind. A rule that cannot compare its argument gives `pending`, never `yes`. A call to a tool marked "sends data out" never gets `yes` from a rule: it waits for a person, and the entry cites the "accept" rule (#132).
- Only the text in force of a rule counts at arrival. A new rule, or a change to a rule, decides no call until a second person activates it (#133).
- A call of an inactive requester is refused at entry with the code `inactive_requester`. A call that names a record that the requester cannot see is refused at entry, after the check of the arguments and of the requester (#181). The audit entry stores the real reason: `target_not_visible` (the record exists and the requester cannot see it), `target_not_found` (the host function says the record does not exist) or `target_not_declared` (the tool has no host function). The answer to the gate is the same for the three: status `no`, reason `target_not_visible` (`rights.public_reason()`, used by `_answer_body`), so the gate cannot tell them apart; the admin shows the real code. The host sets `RESTSTROKE_TARGET_VISIBILITY`, a dict that maps `"<server>/<name>"` to the dotted path of `function(user, target)`; `target` is the value of each argument that the declaration marks `"target": true` (a `string` argument). The function returns True (visible), False (the record exists and is not visible) or None (it does not exist), and takes the same path and time for False and None. It must not raise: an error would give an HTTP 500 for one case and a refusal for the other, and so show which case it is. The check is `rights.target_refusal(user, tool, arguments)`, which returns the code or None and which the check before the forward calls again (#184). A call above the rights of the requester (no right to make calls to the tool, and no right to decide them) is never accepted by an "accept" rule: it waits, with the code `above_rights` (#179).
- The daily limit on calls above the rights (#124): the host sets `RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`, an integer, 1000 when unset. It counts, for the requester of the call, the calls that arrived since midnight in the default time zone (`TIME_ZONE`, as the daily budget of a rule) with the class `above_rights`. So it counts each call above the rights that passed the checks at entry, whether it is waiting, accepted, or refused by a rule, and it does not count a call within the rights, a call of another requester, or a call refused at entry, because such a call has no class, the call refused for the limit included. A call above the rights that arrives when the count is at the limit is refused with no rule and no decision: status `refused`, class empty, audit reason `daily_limit_reached`, and the gate gets `no` with this reason. The check locks the row of the requester (`select_for_update(no_key=True)`, that is `FOR NO KEY UPDATE`) inside the arrival transaction, before it counts, so two calls of one requester at the same moment cannot both pass the last call of the limit. The lock leaves the key of the row free: the deferred foreign key checks of another arrival of the same requester (`FOR KEY SHARE`) do not wait for it, so the two cannot deadlock.
- A requester cannot decide a call that arrived above their rights, even if they got the right to decide after the arrival: `decision_refusal()` gives `own_call_above_rights` (#124). The class does not change (#179), so such a call needs another person who has the right to decide.
- An agent has the right to a tool through an `AgentToolRight` row (#180). An agent with no such row is treated as any other agent by the rules: a "refuse" rule refuses its call and no rule leaves it waiting for a person. An "accept" rule still passes it, and the audit entry of the acceptance holds the code `agent_without_right`. Until #137, the agent is the one that the call names.
- The deadline (#183): the host sets `RESTSTROKE_DEADLINE_SECONDS`, an integer number of seconds, 86400 (one day) when unset. A call that waits for a person gets `created_at` plus this length at arrival, before its fingerprint, which covers it; a call that a rule or a check at entry decides gets none at arrival. A call that a rule accepted and that the forward sends back to `pending` gets the same deadline then, and its stored fingerprint does not change (see "The forward", #211). Once the deadline is now or past, `decide()` refuses an acceptance with the code `deadline_passed`, even before the call expires, and still allows a refusal; the admin then shows only the refusal link. The command `expire_calls` (`reststroke.expiries.expire_calls()`) moves each `pending` call whose deadline is now or past to `expired`, with one audit entry (actor empty, `pending` to `expired`, reason code `deadline_passed`, the fingerprint) and no decision, then writes `Expired calls: <n>, unknown outcomes: <m>` (the second pass is in "The outcome", #185). It locks the calls and skips a call that another transaction holds, such as a decision, so a call gets one outcome; the next pass takes it if it still waits. It never changes an accepted call. The host runs it every minute (the cron line of the README); the demo runs it in the `scheduler` service.
- The clocks of the gate and of reststroke (#186): reststroke stays the authority on the deadline. `decide()` refuses a late acceptance and `expire_calls` expires the call, whatever the clock of the gate, and the gate forwards only on the `yes` of the forward. The check of the gate only removes forwards: a gate clock that is behind keeps a handle longer, and the come back then gets the answer of reststroke: `no` with `deadline_passed` for an expired call, or `yes` for a call accepted before its deadline, which reststroke still forwards because an accepted call does not expire (#39); a gate clock that is ahead drops a handle sooner, so fewer calls pass. Both compare in the same way (the deadline is now or past) and compare aware times as instants, so the time zone of the host (`TIME_ZONE`) changes nothing.
- A call that a person accepts before its deadline, and whose agent comes back after it, is not forwarded: the come back gives `call_expired`, and the call stays `accepted` in reststroke, because an accepted call does not expire (#39) (#186).
- Until #137, any client that reaches the port can send a call for any known agent and read any answer. It can also mark an accepted call as forwarded, and the gate then gets `no` for it. Until the gate identity (#189), any such client can also report the outcome of a forwarded call that has none, within the delay, and the report of the gate then gets `outcome_not_open` (#185).
- A tool that runs longer than the delay gets `unknown`, and the late report of the gate is refused (#185).
- ADR-003 stays as it is. This ADR says what it adds.

### Personal data

The interface carries the fields of the table "Personal data" of ADR-003, from the gate; nothing new. The errors do not repeat the values. Limit until #137: `unknown_requester` tells any client that reaches the port whether a user name exists, and `GET calls/<id>/` (#148) shows any answer, the reason of a refusal included, and `POST calls/<id>/forward/` (#32) marks an accepted call as forwarded for any client. `POST calls/<id>/outcome/` (#185) carries no personal data and gives back only the identifier and the outcome that it got. The repo is private and the demo ports are local (#147 limit).

## Evidence

- Code: `src/reststroke/arrivals.py`, `src/reststroke/expiries.py`, `src/reststroke/forwards.py`, `src/reststroke/outcomes.py`, `src/reststroke/rights.py`, `src/reststroke/rules.py`, `src/reststroke/views.py`, `src/reststroke/urls.py`, `src/reststroke/utils/days.py`, `src/reststroke/gate/server.py` (the report of the outcome, the handle), `src/reststroke/gate/client.py` (the deadline of a `pending` answer), `src/reststroke/gate/pending.py` (the lifetime of a handle).
- Tests: `tests/test_daily_limit.py`, `tests/test_arrival.py`, `tests/test_expiry.py`, `tests/test_forward.py`, `tests/test_outcome.py`, `tests/test_gate.py` (the report of the outcome, the lifetime of a handle), `tests/test_gate_client.py` (the deadline of a `pending` answer), `tests/test_demo_data.py` (the rights checked again before the forward, in the demo), `tests/test_rules.py`, `tests/test_decisions.py` (the audit test), `tests/test_days.py`.
- Issues: #18, #27, #28, #30, #32, #39, #44, #84, #183, #184, #185, #186, #128, #129, #137, #147, #148, #189, #211.
- Sources:
  - MCP, tools, stateful tools: https://modelcontextprotocol.io/specification/2026-07-28/server/tools#stateful-tools
  - Python, `datetime`, aware and naive objects: https://docs.python.org/3/library/datetime.html
  - AuthZEN Authorization API 1.0: https://openid.net/specs/authorization-api-1_0.html
  - AuthZEN Access Request and Approval Profile, Draft 1: https://github.com/openid/authzen/blob/05dc553/profiles/authzen-access-request-approval/authzen-access-request-approval-profile-1_0.md
  - agentgateway, MCP AuthZEN example: https://github.com/agentgateway/agentgateway/blob/18f83707118b/examples/mcp-authzen/README.md
  - MCP Tasks: https://modelcontextprotocol.io/extensions/tasks/overview
  - MCP schema 2025-11-25, `CallToolRequestParams` and `CallToolResult`: https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/schema/2025-11-25/schema.ts
  - RFC 8259, section 6: https://www.rfc-editor.org/rfc/rfc8259#section-6
  - RFC 9110, section 15.3.2: https://www.rfc-editor.org/rfc/rfc9110#section-15.3.2
  - RFC 9110, section 15.5.10: https://www.rfc-editor.org/rfc/rfc9110#section-15.5.10
  - Fetch Standard, CORS-safelisted request-header: https://fetch.spec.whatwg.org/#cors-safelisted-request-header
  - Django, `csrf_exempt`: https://docs.djangoproject.com/en/6.1/ref/csrf/#django.views.decorators.csrf.csrf_exempt
  - Django, `BaseUserManager.get_by_natural_key`: https://docs.djangoproject.com/en/6.1/topics/auth/customizing/#django.contrib.auth.models.BaseUserManager.get_by_natural_key
