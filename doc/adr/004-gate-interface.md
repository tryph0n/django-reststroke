# ADR-004: The gate asks reststroke before each call

| Field | Value |
| --- | --- |
| Status | Accepted |
| Date | 2026-11-25 |
| Issue | #147 |
| The facts are on | [Gate behaviour](../reference/gate-behaviour.md) and [Gate interface](../reference/gate-interface.md) |

In short:

- The {term}`gate` asks reststroke over HTTP, under a prefix that the {term}`host` chooses ([Transport and URLs](#transport-and-urls)).
- Each gate and each {term}`agent` has its own key, kept as a hash ([The identity of the gate](#the-identity-of-the-gate)).
- reststroke answers "yes", "no" with a reason, or "pending" with a {term}`deadline` ([The answer](#the-answer)).
- The gate keeps no waiting call: the agent gets a sealed {term}`handle` ([The handle of the gate](#the-handle-of-the-gate)).
- Before each run, reststroke checks the call again, and a call runs {term}`at most once` ([The forward](#the-forward)).
- The gate reports the {term}`outcome` of each run and the tools of each {term}`tool server` ([The tool report](#the-tool-report)).

## Context

Two programs share each call. The gate runs as its own process, outside Django: it holds the {term}`tool keys <tool key>`, takes the {term}`tool calls <tool call>` of the agent over {term}`MCP`, and runs them on the tool servers. reststroke runs in the Django project of the host: it stores each call, applies the {term}`rules <rule>`, and lets a person decide.

The gate asks reststroke about each call and {term}`forwards <forward>` it only on "yes". A call can wait for a person for minutes or days, while an MCP request lasts seconds.

This ADR sets the shape of that interface: the requests, the answers, the errors, how the gate learns the later answer, and what each program checks before a tool runs.

**Hinge rule.** A hinge is a point where the code depends on a short contract, not on an implementation. The project adds one only when a second implementation is plausible and adding it later would be costly, and it ships one implementation.

## Decision

![Sequence diagram of one call that waits for a person: the check of the agent key (key mode), the tool call, the answer pending with a handle, the come back with the open of the handle, the later answer, the check of the content against the handle (call_changed when it differs), the forward, the check of the requester, the call to the tool and the outcome](../diagrams/call-path-sequence.drawio.png)

### Transport and URLs

The interface is HTTP with JSON bodies, on routes under a prefix that the host chooses. The path has no version segment.

Why:

- Before 0.1.0 the interface can still change; after 0.1.0, the users of reststroke rely on its public API.
- A second version, if one comes, adds new paths (hinge rule).

The routes: [Gate interface](../reference/gate-interface.md#routes). The steps: [The steps of a call](../reference/gate-behaviour.md#the-steps-of-a-call).

### The identity of the gate

Each gate has its own {term}`gate key`, sent as `Authorization: Bearer <key>`. reststroke keeps only the SHA-256 hash of each key, in [`RESTSTROKE_GATE_KEY_HASHES`](../reference/settings.md#reststroke_gate_key_hashes), and one check wraps each route of `reststroke.urls`. A key is replaced with no stop: add the new hash, give the new key to the gate, then remove the old hash.

Why:

- A bearer key in the header, as the gate sends the tool keys (RFC 6750, section 2.1). A 401 gives a challenge, no error code and `unknown_gate` in each case, so a party learns nothing from it (RFC 9110 section 15.5.2, RFC 6750 section 3). The scheme is read in any case (RFC 9110 section 11.1).
- One check for each route covers a route added later, so the host includes `reststroke.urls` and does not route the views itself. A test runs over the list of routes.
- Only the hash: a copy of the settings, in a repository, a backup or an error report, gives no key that works. Error reports hide the setting, whose name matches `KEY`.
- A key of 32 random bytes needs no salt and no slow hash (NIST SP 800-63B, section 5.1.2.2). `hmac.compare_digest` gives no timing clue.
- A key file holds visible ASCII only, as each tool key file: a CR, LF or NUL breaks each request, and the HTTP client may log the key.

The key files: [The key files](../reference/gate-config.md#the-key-files).

:::{dropdown} Where in the code
- The check: `views.gate_only`, which `reststroke.urls` applies to its whole list. The hash: `reststroke.utils.keys.key_hash()`, in lowercase hexadecimal.
- `manage.py new_gate_key <file>` writes 32 random bytes to a new file of mode 600, prints only the hash, and refuses a file that exists.
:::

### The identity of the agent

Each agent has its own {term}`agent key`, which the admin makes, shows once and keeps as a hash. The {term}`agent program` sends it in the `_meta` of each `tools/call`, and the gate copies it to the {term}`arrival`. The agent, its {term}`session` and its right to the tool come from the key, never from the body.

In {term}`key mode`, the program also sends the key in the `Authorization` header of each HTTP request, which the gate checks with reststroke. In {term}`sign-in mode`, the header holds the {term}`token` of the user ([ADR-007](007-gate-sign-in.md)). Each agent has a list of the {term}`requesters <requester>` for whom it may act.

Why:

- In the database, with an admin page, because the agents are many and change. A hash with no salt finds the agent in one query.
- In the `_meta`, which MCP reserves for metadata that the client and the server attach.
- The header on each request, because "authorization MUST be included in every HTTP request from client to server" (MCP 2025-11-25). No cache, so a disable acts at once, and a tool call costs two requests to reststroke.
- The gate does not compare the two keys: a party needs a valid key for each check, so a second key gives it nothing.
- `agent_disabled` and `agent_key_ended` are facts about the agent that holds the key. An ended key gets 403, because a 401 of the gate carries only `unauthorized`.
- No usable answer of reststroke gets 503: the key may be valid, and the program can send again later.
- The `WARNING` line of each refusal, with no key, shows an administrator that an old, disabled or ended key still calls. In sign-in mode, the stored refusal shows it in the {term}`audit`.
- An unknown name gets the answer of a requester outside the list, so a stolen agent key cannot tell which user names exist.
- Error reports hide the key: its views hide their local variables, and Django hides `HTTP_AUTHORIZATION`. No tool server gets it: the gate empties the `_meta` of the agent before a forward.
- Across a network that others share, the key needs TLS (RFC 6750, section 5.3).

Limit: a refusal is stored and an error is not, so a refusal may take a little longer. A receiver of the refusal signals that does more work for some codes widens this gap.

The steps: [The checks of each HTTP request](../reference/gate-behaviour.md#the-checks-of-each-http-request). The answers: [The refusals of the gate in key mode](../reference/gate-interface.md#the-refusals-of-the-gate-in-key-mode).

:::{dropdown} Where in the code
- The new key: the admin page `admin:reststroke_agent_key`, which calls `reststroke.utils.keys.make_key()`. `Agent.key_hash` holds the hash.
- The `_meta` key: `io.github.tryph0n.reststroke/agent_key`. The lookup: `reststroke.calls.arrivals.find_agent()`.
- `sensitive_variables()` marks `views.arrival`, `views.agent_check` and the page of a new key.
- The list: `Agent.requesters` and `Agent.requester_groups`, read with `Agent.may_act_for()`.
:::

### When an agent key or a list changes

A disable, a new key, the end of a key and a requester who leaves the list refuse the {term}`open calls <open call>` of the agent for good. Each refusal writes one {term}`audit entry` and no decision. A change that writes several entries refuses once, at its end. The locks come in one order: the requester row, the agent row, then the calls.

Why:

- For good, because the key may have been in other hands. The agent program can send the call again as a new call.
- `agent_key_changed` is not `agent_disabled`, because the agent stays active.
- One refusal at the end: a form writes the fields one after the other, and `set()` removes before it adds. A refusal at each removal would refuse a requester whom the save only moves.
- `requester_left_list` gives `not_allowed` while the list does not name the requester, so a key learns no state of an account.
- A call {term}`above the rights` locks the requester before the agent. The page of a user saves the user row, then removes a group, which locks the agents.
- The passes of `expire_calls` skip a locked requester row and lock no agent row. So they never wait for a person row while they hold a call.
- A skipped call waits for the next pass. This {term}`fails closed <fail closed>`: a pending call past its deadline can still be refused, not accepted.

The steps, the locks and the limits: [The changes of an agent and its list](../reference/gate-behaviour.md#the-changes-of-an-agent-and-its-list).

:::{dropdown} Where in the code
- The disable and the new key: `Agent.save()`, `Agent.make_key()`, and `save_agent()` and `stop_agent()` in `reststroke.agent_entries`.
- The list: the receivers of `reststroke.agent_lists`, {py:func}`~reststroke.agent_lists.one_change`, {py:class}`~reststroke.admin.OneListChangeAdmin` and `refuse_calls_outside_the_list()`. The groups of a person: `reststroke.membership_entries`.
- The passes: `refuse_ended_key_calls()` and `expire_calls()` in `reststroke.calls.expiries`.
:::

### Accepted limits: lock cycles

Fourteen cycles of locks remain. In each, PostgreSQL ends one of the two requests with a deadlock error, and that request stores nothing. A rename stands for a rename or another change of a unique field.

| Cycle | The two requests | How the locks cross | PostgreSQL ends |
| --- | --- | --- | --- |
| 1 | An arrival whose requester loses a right between its two reads; a change that holds that person, then locks the agent | The arrival locks the requester after the agent | The arrival or the change |
| 2 | A rename on a user page; an arrival within the rights, the decision of an {term}`own call` of that user, or an agent page that adds that user | The check of the new row (`FOR KEY SHARE` on the user row) waits for the page | The page or the other request |
| 3 | Code that locks an agent, then changes the groups of a person; an arrival above the rights of that person | The arrival holds the person and waits for the agent | The code or the arrival |
| 4 | Code that locks an agent, then deletes a {term}`right to decide` or a {term}`team manager` naming; the delete of that group | The delete locks its rights and namings, then the agents | The code or the delete |
| 5 | Two deletes of groups, each the contact of an agent that lists the other | Each clears its contacts, then locks the agents that list its group | One of the deletes |
| 6 | A rename of a team manager whose save also changes a group that the delete holds; the delete of that team | The "removed" naming record waits for the page, and the page for the delete | The page or the delete |
| 7 | The delete in code of a tool with a {term}`personal rule` of a person; a rename that takes that person out of a list | The removal record waits for the page, and the page for the calls that the delete holds | The page or the delete |
| 8 | A page that locks an agent, then writes or removes a row that points to a listed group; the delete of that group | The delete holds the group and its list rows, then locks the agents | The page or the delete |
| 9 | A rename that takes a user out of a listed group; the delete of that group, with an open call of that user | The audit entry of the refusal waits for the page, and the page for the membership | The page or the delete |
| 10 | Host code that adds or removes a list entry; the agent page that changes the same entry | The page locks the agent, then the entry; the code locks the agent after its change | The page or the code |
| 11 | An agent page that removes a list entry; the delete of that agent | The delete removes the list rows, then waits for the agent | The page or the delete |
| 12 | A rename that takes a user out of a listed group; another {term}`person who decides` an open call of that user | The audit entry of the decision waits for the page, and the page for the call | The page or the decision |
| 13 | The same page; the forward of an accepted call of that user | The forward holds the call and writes an entry that cites the requester | The page or the forward |
| 14 | The same page; a disable, a new key or a {term}`stop <stop an agent>` of an agent that lists that user | The save holds the agent and the calls, and writes an entry for each call | The page or the save |

No page and no demo seed reaches cycles 3 and 4, and only host code reaches cycle 10. Each cycle needs two requests at the same moment. When PostgreSQL ends a request:

- a page, a decision, a new key, the stop from the {term}`inbox` or a delete: the person gets an error, and nothing of the change is stored;
- an arrival: the gate gets "no", and the agent can send the call again;
- a forward: the call stays accepted, and the gate takes the answer that is not 200 as a refusal.

Why the orders stay: each cycle fails closed, and each other order that was tried moved a cycle to other requests.

The order of the locks: [The locks of a change](../reference/gate-behaviour.md#the-locks-of-a-change).

:::{dropdown} Where in the code
- Cycle 3: the receiver of `reststroke.membership_entries` waits for the person row. Cycle 7: the delete sets the calls of the tool to `NULL`, and the record is a `RuleRemoval`.
- Cycle 8: the delete locks the agents in `_group_deleted()`. The page comes three ways:
  - the contact of an agent (`save_agent()`);
  - the removal from the list;
  - a page of the users that adds a person to that group and removes them from another (`one_change()`, `OneListChangeAdmin`).
- Cycle 10: `remove()`, `set()`, `clear()` or `add()`, after which `_list_changed()` and `_groups_of_person_changed()` call `refuse_calls_outside_the_list()`. The demo seed locks the agent first (`update_or_create()`, then `set()`).
- Cycle 14: `Agent.save()`, reached by the agent page, by `make_key()` and by `save_agent()`.
:::

### The check of an agent key

A route tells the gate whether a key is the key of an active agent whose key has not ended, because only reststroke knows the agents. The route stores nothing and writes no audit entry.

Why:

- The key goes in the body, not in the URL, because web servers and HTTP clients log URLs.
- No audit entry: the gate asks on each HTTP request, which would fill the audit, and each audit entry cites a call.
- Each refusal writes one `WARNING` line, which never holds the key and names the agent when one is found.

Limit: the route reads the flag and the end date with no lock. A check at the same moment as a disable can still answer "yes", and the arrival then refuses the call under a lock.

The answers: [The check of an agent key](../reference/gate-interface.md#the-check-of-an-agent-key). The view, `views.agent_check`, finds the agent with `find_agent()`, as the arrival does.

### The request of the arrival

The arrival carries the agent key, the requester, the tool and its exact arguments, and the requester message. It also carries the texts of the agent, the session and the {term}`origin reference`, named as the fields of the models. `requester_proven` is the word of the gate that a sign-in proved the requester.

Why:

- `arguments` is an object and may be absent, as in the MCP schema.
- Unknown keys are ignored, as AuthZEN 1.0 asks of each receiver.
- No NaN or Infinity, which RFC 8259 section 6 does not permit.
- The requester is found with `get_by_natural_key`, the tool by its server and name, and a session by its agent and reference ([ADR-003](003-crossroads-storage.md)).
- A gate with no sign-in sends no `requester_proven`, and an older reststroke ignores it, so the mark never claims a proof that no gate made. No check reads it.
- 201 Created, because the arrival creates a call (RFC 9110, section 15.3.2).

The keys: [The arrival](../reference/gate-interface.md#the-arrival). The steps: [The arrival in reststroke](../reference/gate-behaviour.md#the-arrival-in-reststroke).

### The answer

The arrival, the later answer and the forward give one answer: the call, as an opaque text, and "yes", "no" with a reason, or "pending" with the deadline. The {term}`status of a call` stays internal. A call gets its deadline when it first waits, and the deadline does not change once set.

Why:

- Three words: the statuses are five today and can grow, and a gate needs only to know when to forward.
- An opaque text lets a later version change the identifier.
- The deadline in the answer, because the gate refuses a handle past it and does not know when a call that waits again got its deadline.
- ISO 8601 in UTC, as the dates of the {term}`fingerprint`. A time with no offset is refused, because it does not locate itself (Python `datetime`).
- At the arrival, a "pending" answer with no usable deadline is refused, because its handle would have no bounded lifetime.
- A gate ignores the keys that it does not know, so a later key breaks no gate.

The shape: [The answer](../reference/gate-interface.md#the-answer). The deadline: [The records of the arrival](../reference/gate-behaviour.md#the-records-of-the-arrival).

### The codes that the agent gets

The agent gets a public reason for each stored {term}`reason code`, and the audit keeps the stored code. The eight codes about a person reach the agent only when its list names that person, else `not_allowed`. The three codes about a {term}`target` give one public code, and the other codes stay precise.

Why:

- Whoever holds an agent key can name a requester. Without this rule, a stolen key, the operator of the agent or the AI provider could learn the account states and rights of any person.
- CWE-204, and OWASP: "a generic response is returned by the application but the error details are logged server side".
- The list is read at each answer, so a key whose list no longer names a person learns nothing more. The read takes no lock, so it adds none to the forward.
- One target code, so the gate cannot tell a missing record from an invisible one.
- The precise codes let an honest agent correct its call, as MCP tool errors should (MCP 2025-11-25, tools).
- The host sees the stored code in the audit and in the signal `call_refused` ([Signals](../reference/public-api.md#signals)).

Limit: for a requester whom the list names, `not_allowed` comes only from `no_right_to_decide`. It tells that a person who accepted the call is outside the list, not who.

[ADR-003](003-crossroads-storage.md) stays true: the agent gets only the reason of the refusal.

The code of each case: [The codes that the agent gets](../reference/gate-interface.md#the-codes-that-the-agent-gets).

:::{dropdown} Where in the code
`arrivals.refusals_of()` and `arrivals.refusal_of()` give the reasons, through `arrivals.public_reason(code, tool)`. Each read of the lists is `Agent.list_names()`, in one statement.
:::

### The errors

An error stores nothing, and a refusal is a stored call with the answer "no". Each status is the one that RFC 9110 gives to the case. A gate reads an answer that is not 201 or 200 with a known word as a refusal at the arrival. At the {term}`come back`, it reads it as "pending" with the same handle.

Why:

- AuthZEN 1.0 makes the same split: its HTTP errors are distinct from the outcome of a decision.
- At the arrival, no person has decided yet, so the gate refuses. At the come back, the call may be accepted, and the forward still gives "yes" to one request only.
- A known code for each reason, so that the gate can log it.
- 422 for the content codes (section 15.5.21), and 403 for `unknown_agent` (section 15.5.4), because the gate key in the header is valid.
- The signal `request_refused` is its own, so a receiver of refused calls never gets a request that stored nothing.

The codes: [Errors](../reference/gate-interface.md#errors). The signals: [Signals](../reference/public-api.md#signals).

### The later answer: the gate polls

After "pending", the gate asks reststroke for the later answer each time the agent comes back with the handle. The answer of an accepted call gives the content of the stored call. reststroke sends nothing by itself.

Why:

- No push and no long wait ([Options not chosen](#options-not-chosen)): each come back is one short request.
- The gate keeps no copy of the call, and checks this content against the handle before it asks the forward.

Limit: whoever holds a gate key reads, by its id, the content of each accepted call that is not forwarded yet. No audit entry records the read. [A leaked gate key](../how-to/operator-tasks.md#a-leaked-gate-key) ends it.

The route: [The later answer](../reference/gate-interface.md#the-later-answer). The steps: [The come back](../reference/gate-behaviour.md#the-come-back).

### The handle of the gate

On "pending", the gate keeps nothing for the call. It seals a handle under its {term}`handle secret`, which reststroke never gets: the {term}`call id`, an owner digest, a content digest and the deadline. Only the agent that sent the call can come back with it, and the gate checks the content against it before it asks the forward.

Why:

- No store of the waiting calls: a restart or a deploy loses none, several instances can serve one host, and the memory of the gate does not grow.
- MCP asks a stateful tool for a bounded lifetime, stated in the description of the tool. The deadline is in the seal and in that description.
- Without the owner check, another agent with the handle could take the result: for MCP, a handle is a name, not a capability.
- `unknown_handle` changes nothing, so the holder of another handle learns nothing and cannot use it up.
- The seal hides the call id, a sequential integer, because MCP warns that a handle with a visible structure invites guessing.
- AES-256 for security category 5 (NIST IR 8547, draft). With GCM-SIV, a repeated nonce shows only whether two handles hold the same values (RFC 8452).
- Without the secret, a reststroke that someone broke into cannot make a handle, change the requester that the tools trust, or choose what runs.
- A check of the content after the "yes" of the forward would leave a call recorded as forwarded that never ran.
- The deadline in the seal lets the gate answer `call_expired` with no request, and check it again before the forward: an accepted call does not expire in reststroke.
- A restore of the database forgets that a call ran, so a new secret at each restore stops a second run. The agents then send their waiting calls again. A failover that lost transactions counts as a restore.

Limits:

- Whoever holds the secret and an agent key can make handles for the calls whose content it knows. The secret is kept with the tool keys.
- A requester renamed between the arrival and the run gets `call_changed`, so the arrival refuses a name that differs from `get_username()`.

The steps: [The come back](../reference/gate-behaviour.md#the-come-back), [The handle](../reference/gate-behaviour.md#the-handle) and [The check of the content](../reference/gate-behaviour.md#the-check-of-the-content). The secret: [The handle secret file](../reference/gate-config.md#the-handle-secret-file).

:::{dropdown} Where in the code
- The seal: `seal()` and `handle_deadline()` in `reststroke.gate.handle`. The come back and the check of the content: `reststroke_answer()` and `_run_checked()` in `reststroke.gate.server`.
- `python -m reststroke.gate.new_handle_secret <file>` writes a new secret to a new file of mode 600, prints nothing, and refuses a file that exists.
:::

### The forward

The gate asks the forward just before it runs an accepted call. Under a row lock, reststroke compares the fingerprint with the one of the last acceptance: if equal, it checks the rights again; if not, the call waits again. Only the "yes" of the forward carries the requester and the {term}`stable identifier`, for the `_meta` of the call.

Why:

- The rights can change while a call waits, so each check reads the database at this moment. The list comes first, so its answer depends on no other check.
- A tool server chooses when a tool becomes a {term}`tool to review`, so the forward refuses such a call that a rule accepted. A call that a person accepted skips this check.
- A refusal of the review or of a target version does not make the call wait again: a call that a rule accepted has no deadline, and the fingerprint covers it, so a person could refuse it but not accept it.
- The audit entry names a person who lost the right to decide, and its actor stays empty: an actor would read as the person who refused.
- The requester comes with the forward: the agent cannot set it, with no new route and no new secret.
- The stable identifier lets a tool drop a call that reaches it again, for example after a restore. It is random and holds no personal data.
- A decision with another fingerprint is refused, so the call that the gate runs is the call that the person saw.

Limit: a "yes" with another requester leaves a call forwarded that did not run. Only a rename between the check and the forward, or a reststroke that someone broke into, causes it.

#### What the gate serves over MCP

The gate sends to a tool server only `tools/list` and the accepted `tools/call`, and announces only the tools. It accepts from an agent only MCP 2025-11-25 and 2026-07-28, speaks one revision to each tool server ([`mcp_revision`](../reference/gate-config.md#mcp_revision)), and offers it no sampling, elicitation or roots.

Why:

- The list of methods is closed and runs first: FastMCP reads a request before its own middlewares run, so a check there comes too late.
- A client uses what a server announces. A test compares the whole announced set, so a new default of FastMCP fails it.
- The revisions are a list of the gate, so a later `mcp` library adds none. The error -32022 lists them: a plain 400 would make a client that speaks both forms take the gate for an older server.
- A tool server can describe a tool differently in each revision, which makes it a tool to review. So a person decides when the revision changes, and the gate never uses the FastMCP mode `auto`.
- A tool server that agrees on another revision is refused, so the gate fails closed.
- With sampling, elicitation or roots, a tool server would get a text of the model, an answer of the person or the shared folders. No approval and no audit would cover it. FastMCP declares them only when the agent does, so a test agent that declares none would hide the flaw.

Limit: a tool server cannot give resources or prompts to the agent through the gate. The log line of a failed list is a value to check, not a diagnosis.

The steps: [The forward](../reference/gate-behaviour.md#the-forward), [What a tool server gets](../reference/gate-behaviour.md#what-a-tool-server-gets) and [What the gate serves over MCP](../reference/gate-behaviour.md#what-the-gate-serves-over-mcp).

:::{dropdown} Where in the code
{py:func}`~reststroke.calls.forwards.forward_call` runs the checks, and `decision_refusal()`, `requirements_now()` and `target_refusal()` in `reststroke.rights` give their codes. `Call.stable_id` is a UUID version 4, and `ACCEPTED_REVISIONS` in `reststroke.gate.revisions` holds the revisions.
:::

### The outcome

When the tool server answers, the gate reports the outcome before it gives the result to the agent: `failed` for a tool error, else `succeeded`. reststroke stores it once, within [`RESTSTROKE_OUTCOME_SECONDS`](../reference/settings.md#reststroke_outcome_seconds) after the forward, with its own audit entry; after that delay, `expire_calls` gives the {term}`outcome "unknown"`.

Why:

- Only the gate sees the answer of the tool, and its `isError`.
- A forward with no result reports nothing, because the gate cannot tell whether the call ran.
- A result that is not final reports nothing, because a client library may send the call again after `input_required`. On a 2025-11-25 link, MCP has no result type, so an answer with another `resultType` counts as final.
- The gate follows no redirect of a tool server, because the library would send the body of the call again.
- No check of the output schema: the agent cannot check the result at the come back, so a check would make one result differ by path.
- A report outside its limits gets 409 (RFC 9110, section 15.5.10), with the same code in each case. So the route tells no fact of a call.
- One hour by default, because no source gives a number: a report comes seconds after the tool answers, and the pass runs each minute.
- An audit entry is never changed and the status stays forwarded, so each outcome adds an entry.
- No report is sent again: the agent already has the result, and a store of reports would need to survive a restart.

Limit: a tool that runs longer than the delay gets "unknown", and its late report is refused.

The steps: [The outcome](../reference/gate-behaviour.md#the-outcome). The report follows the rule of `ProxyTool.run` of FastMCP 4.2.11 for the key `result`, and the pass is `give_unknown_outcomes()`.

### The tool report

On each `tools/list`, the gate sends a {term}`tool report` to reststroke before the agent sees the tools. reststroke stores a changed definition, which makes the tool a tool to review, and adds no tool. A refused report forgets the definitions of that server, and each tool server is open or closed in the gate.

Why:

- The agent reads the definitions on `tools/list`, so the gate reports them there.
- The definition is untrusted, as MCP asks of the annotations of a server that is not trusted. No part of it lets a call pass.
- Only the host adds a tool, so a tool server cannot add one.
- A refused report does not tell which tools changed, so reststroke forgets them all, and a later stored report does not make a tool reviewed.
- No notice after an unknown outcome: a slow or restarting reststroke would make a person review every tool again.
- The code of the notice is a short code or `status_<NNN>`, so no byte of it comes from the tool server.
- A schema with a reference "should be rejected rather than silently treated as permissive" (MCP), so the gate does not rewrite the definition that the person reviews.
- A list before each call would cost one list and one report for each call, so a call to an open tool server lists nothing.

Limits:

- An arrival and the forward read the tool with no lock. A report or a forget that commits at the same moment does not stop the call.
- The personal rule of an acceptance is the one lock on a tool after a call. It cannot deadlock, because no path locks a tool and then a call.
- When reststroke does not learn of a refusal, the admin can show "Reviewed" while the gate refuses each call to that server.
- One broken entry stops the "accept" rules of every tool of the server until a person reviews each one. This fails closed.
- A tool server that does not answer `tools/list` makes the calls to its tools wait, until the agent cancels or [`tool_time_limit`](../reference/gate-config.md#tool_time_limit) ends.
- The proxy of FastMCP 4.2.11 keeps its list for 300 seconds, or lists by itself with no report. So a tool server that does not answer before the first call gives `Unknown tool`.
- reststroke knows the last report only, so a version that a tool server adds after it can run before a person reviews it. Sending the stored version is a later change.

The steps: [The tool report](../reference/gate-behaviour.md#the-tool-report).

:::{dropdown} Where in the code
`store_definitions()` and `forget_definitions()` in `reststroke.tools.definitions`. The state: `GateMiddleware`, one for each tool server, with one `asyncio.Lock`. The cache: `ProxyProvider._get_tool()`. The gate sets `dereference_schemas=False`. The personal rule: `make_personal_rule()`, called by `decide()`.
:::

### CSRF and the media type

Each route is exempt from the CSRF check of Django, through `views.gate_only`. Each `POST` route requires the JSON media type, and no view reads `request.user`.

Why:

- A gate is not a browser and has no CSRF token, so its `POST` would get 403. The test client hides this, so the tests send a real request.
- A forged request uses what a browser adds by itself, such as a cookie, and a browser adds no gate key.
- `Authorization` is not a "CORS-safelisted request-header" (Fetch Standard), so a web page that sets it gets a preflight. reststroke sends no CORS header.
- Django REST framework makes the same choice: it checks CSRF only for a session sign-in.
- A browser sends a cross-site `POST` with no preflight only as `application/x-www-form-urlencoded`, `multipart/form-data` or `text/plain`, so JSON needs one.

The media type: [Transport](../reference/gate-interface.md#transport).

### The arrival transaction

reststroke finds the agent, the requester and the tool, and reads the rules, before any write. Then one transaction runs the checks, the rules and the writes. Any error rolls all of it back, and no error is caught inside.

Why:

- The rules decide after the lock of the "accept" rules that have a {term}`daily budget`. So two calls at the same moment cannot both pass the last call of a budget.
- The call gets its fingerprint when it arrives, and each change of a status writes its audit entry in the same transaction ([ADR-003](003-crossroads-storage.md)).

The steps: [The arrival in reststroke](../reference/gate-behaviour.md#the-arrival-in-reststroke), run by {py:func}`~reststroke.calls.arrivals.receive_call`.

## Options not chosen

| Option | Why not |
| --- | --- |
| The shape of AuthZEN 1.0 | Its evaluation answers true or false, with no "pending", and creates nothing. A call is a stored row, decided alone. |
| The pending answer of the AuthZEN approval profile | A draft. If a host needs AuthZEN later, it is a second view in front of the arrival (hinge rule). |
| agentgateway with AuthZEN, as it is | It sends the user, the tool and the agent, but no arguments, session or origin reference. |
| A push from reststroke to the gate | reststroke has no worker, and a push needs one, plus a URL and an identity for the gate. |
| A long wait inside the request | Timeouts allow a few seconds (MCP Tasks), and a person decides in minutes or days. |
| A second `POST` of the call to get its answer | Two identical calls are still two calls, each decided alone. |
| The length of the deadline in the gate settings | It repeats the setting of reststroke, and the gate does not know when a call that waits again got its deadline. |
| The gate keys in the database | The gates are part of the deployment, as `SECRET_KEY`: a setting needs no migration and no admin page. |
| A salted or slow hash of a key | A key of 256 bits needs neither, and a salted agent key would need the name of the agent. |
| Mutual TLS | TLS ends in the web server in front of Django, and PEP 3333 does not promise its variables. |
| OAuth 2.0 client credentials | A token endpoint and token lifetimes for one client that the host sets up, with the trust of a key. |
| A cache of the check of an agent key | It would delay a disable or a new key. |
| 401 for `unknown_agent` | A 401 challenges the credentials of the header, and stays the answer to a wrong gate key. |
| 404 for an unknown requester or tool | The target resource of the arrival is the route `calls/`, which exists. |
| A store of the waiting calls in the gate | A file, SQLite or Redis is a second copy of the arguments to run, back up and bound. |
| The owner check in reststroke | A new key in the route, and a stored link between a call and a key. |
| A random call reference in reststroke | New routes for the gate, and the seal already hides the call id. |
| A signed statement of the requester | A signing key shared with each tool, for the trust that the gate key already gives. |
| One tool key for each requester | A key store that grows with the users, for the same trust. |
| 2026-07-28 as soon as a tool server offers it | An upgrade of the tool server would change the link with no action of the host. |
| 2025-11-25 first, then 2026-07-28 on a refusal | The same, and a short network failure would look like a refusal. |
| A mark of review that the next stored report clears | It fails open when an older report arrives late, or comes from another gate. |
| A check of the output schema of a result | The tool ran, and `forward_failed` would make the agent call again. |

## Consequences

- A `POST` is not idempotent. A gate that sends the same call again gets a second call, which waits for its own decision. On an error or a late answer at the arrival, the gate refuses the call (#128); it does not send the arrival again. At the come back, the handle stays usable (#269); at the next come back of the agent, it asks again for the later answer or the forward, and the forward route gives "yes" to one request only.
- The interface becomes public with T5.2 (#84), which lists it on the page [Public API](../reference/public-api.md), which links the [gate interface](../reference/gate-interface.md#routes).
- A later key is additive: a later ticket can add a key to an answer without breaking a gate.
- The arrival can answer `yes` or `no` (#129): a rule decides the call with no person, the strictest rule wins (refuse, a failed rule, ask, a tool to review (#187), the mark "sends data out", the number of approvals above 1 (#599), an "accept" rule past its daily budget (#131), the rights of the requester (#179), the right of the agent (#180), accept), and the audit entry cites the lowest pk of that effect. A rule outside its dates (#193) is left out before this order: it cannot match, fail or be cited, so the call gets the answer of the other rules. The day of the call is the day of the arrival in the default time zone (`TIME_ZONE`, as the daily budget), and the start and end dates are included. A rule in observation (#194) is left out in the same way: it decides no call, and no `Decision` cites it. For each such rule that matches the call or fails on it, in pk order, after the entry of the arrival, one more `AuditEntry` is written in the same transaction: `old_status` and `new_status` are the status of the call, `rule` and `rule_version` cite the rule, and `reason_code` is `observed_accept`, `observed_refuse` or `observed_ask`, the effect that this rule alone would have given, or `observed_failed` when the rule cannot compare its argument (active, it would make the call wait). A matching "accept" rule gets `observed_accept_waits` instead of `observed_accept` when the same rule, active, would leave the call to a person for a fact of the tool or of the call (#743): the tool is to review, the tool is marked "sends data out", the tool needs more than one approval, the requester is above their rights, or the agent has no right to the tool. The arrival reads the rights of the requester and of the agent for this, also when no active rule matches. The entry does not say which fact: two of them are facts of the requester and of the agent, and the person who writes the rules of a tool reads this page with no right to open a call, so the entry would tell them who made it; a reader who knows that the tool was reviewed, not marked and needed one approval can tell from it that the requester or the agent lacked a right, and this limit stays because that reader already holds a trusted role on the tool (see the security model). The entry does not count the daily budget, because a rule in observation takes none, so no count of the calls that it would have accepted exists; and it does not say what the call would have got with the rule active, because that depends on the other rules, which the entry leaves out. One function, `accept_waits_because()` in `rules/evaluation.py`, reads these facts for the active rules and for the rules in observation, in the order of step 5 of the arrival. The entries written before the change keep their code, because an audit entry is never changed. A rule outside its dates and a rule that does not match write no such entry, and neither does a call refused at entry. The gate never reads these codes. A rule that cannot compare its argument gives `pending`, never `yes`. A call to a tool marked "sends data out" never gets `yes` from a rule: it waits for a person, and the entry cites the "accept" rule (#132). The same holds for a call to a tool to review, with the code `tool_to_review` (#187): a tool is to review until a person reviews its current definition (its server, its name, its declaration and its served definition, `Tool.definition`), and any change of one of them makes it to review again. A refused tool report of its server also makes it to review, and a later stored report does not make it reviewed (see "The tool report", #291).
- Only the text in force of a rule counts at arrival. A new rule, or a change to a rule, decides no call until a second person activates it (#133).
- A call of an inactive requester is refused at entry with the code `inactive_requester`. A call that names a record that the requester cannot see is refused at entry, after the check of the arguments and of the requester (#181). The audit entry stores the real reason: `target_not_visible` (the record exists and the requester cannot see it), `target_not_found` (the host function says the record does not exist) or `target_not_declared` (the tool has no host function). The answer to the gate is the same for the three ([The codes that the agent gets](../reference/gate-interface.md#the-codes-that-the-agent-gets)), so the gate cannot tell them apart; the admin shows the real code. The host sets `RESTSTROKE_TARGET_VISIBILITY`, a dict that maps `"<server>/<name>"` to the dotted path of `function(user, target)`; `target` is the value of each argument that the declaration marks `"target": true` (a `string` argument). The function returns True (visible), False (the record exists and is not visible) or None (it does not exist), and takes the same path and time for False and None. It must not raise: an error would give an HTTP 500 for one case and a refusal for the other, and so show which case it is. The check is `rights.target_refusal(user, tool, arguments)`, which returns the code or None and which the check before the forward calls again (#184). A call above the rights of the requester (no right to make calls to the tool, and no right to decide them) is never accepted by an "accept" rule: it waits, with the code `above_rights` (#179).
- The daily limit on calls above the rights (#124): the host sets `RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`, an integer, 1000 when unset. It counts, for the requester of the call, the calls that arrived since midnight in the default time zone (`TIME_ZONE`, as the daily budget of a rule) with the class `above_rights`. So it counts each call above the rights that passed the checks at entry, whether it is waiting, accepted, or refused by a rule, and it does not count a call within the rights, a call of another requester, or a call refused at entry, because such a call has no class, the call refused for the limit included. A call above the rights that arrives when the count is at the limit is refused with no rule and no decision: status `refused`, class empty, audit reason `daily_limit_reached`, and the gate gets `no` with the public code of `daily_limit_reached` ([The codes that the agent gets](../reference/gate-interface.md#the-codes-that-the-agent-gets)). The check locks the row of the requester (`select_for_update(no_key=True)`, that is `FOR NO KEY UPDATE`) inside the arrival transaction, before it counts, so two calls of one requester at the same moment cannot both pass the last call of the limit. The lock leaves the key of the row free: the deferred foreign key checks of another arrival of the same requester (`FOR KEY SHARE`) do not wait for it, so the two cannot deadlock.
- A requester cannot decide a call that arrived above their rights, even if they got the right to decide after the arrival: `decision_refusal()` gives `own_call_above_rights` (#124). The class does not change (#179), so such a call needs another person who has the right to decide. No route gives this code to the gate today: `decide()` leaves such a call pending, and the forward cannot find an accepted call with this class. If a later route gives it, the gate gets it as the other codes about a person: as it is while the list of the agent names the requester, else `not_allowed`.
- An agent has the right to a tool through an `AgentToolRight` row (#180). An agent with no such row is treated as any other agent by the rules: a "refuse" rule refuses its call and no rule leaves it waiting for a person. An "accept" rule does not pass it: the call waits for a person, who may still accept it, and the audit entry cites the rule and holds the code `agent_without_right` (#442). The forward does not check the tool list of the agent again: a call that a rule accepted goes to the forward at once, and an administrator who must stop an agent at once disables it (#243). The agent is the agent of the key that the call carries (#190).
- The deadline (#183): the host sets `RESTSTROKE_DEADLINE_SECONDS`, an integer number of seconds, 86400 (one day) when unset. A call that waits for a person gets `created_at` plus this length at arrival, before its fingerprint, which covers it; a call that a rule or a check at entry decides gets none at arrival. A call that a rule accepted and that the forward sends back to `pending` gets the same deadline then, and its stored fingerprint does not change (see "The forward", #211). Once the deadline is now or past, `decide()` refuses an acceptance with the code `deadline_passed`, even before the call expires, and still allows a refusal; the admin then shows only the refusal link. The command `expire_calls` (`reststroke.calls.expiries.expire_calls()`) moves each `pending` call whose deadline is now or past to `expired`, with one audit entry (actor empty, `pending` to `expired`, reason code `deadline_passed`, the fingerprint) and no decision, registers the signal `call_refused` with the code `deadline_passed` for the commit (#500; `RESTSTROKE_REFUSAL_SIGNAL = False` turns it off), then gives the outcomes and sends the reminders, and writes `Expired calls: <n>, unknown outcomes: <m>, reminders: <r>` (the third pass is in "The outcome", #185; the first pass, #729, refuses the open calls of an ended key, see "The identity of the agent"). It locks the calls and skips a call that another transaction holds, such as a decision, so a call gets one outcome (it also skips a call whose requester row is locked, see "The open calls of an agent stop for a requester who leaves its list"); the next pass takes it if it still waits. The expiry never changes an accepted call: only the first pass, which refuses the open calls of an ended key (#729), does. The reminder (#497) is the fourth pass, `reststroke.calls.expiries.send_reminders()`: it sends the signal `call_deadline_near` once, after the commit, with `call_id`, `server`, `tool` and `deadline` and no argument and no text of the agent, for each `pending` call that has no `reminded_at`, has its fingerprint of the arrival, has its tool and whose deadline is not past, when `RESTSTROKE_REMINDER_SECONDS` is unset and half of its waiting time has passed (also when that moment passed before the run), or when the setting is set (an integer from 0 to ten years, else `ImproperlyConfigured` at start), its waiting time is longer than the value and the time left is at most the value; the value 0 sends none. The pass locks the calls with `skip_locked` and writes `Call.reminded_at` under the lock, in the transaction that registers the signal for the commit, so two runs send one and a run that meets a decision sends none for that call; the next run sends it if the call still waits. `reminded_at` is not in the fingerprint, so an acceptance after the reminder keeps the fingerprint that the person saw. An error in this pass is logged (a bad value of `RESTSTROKE_REMINDER_SECONDS` stops the project at start, so it reaches the pass only when code changes the setting after the start, for example a test with `override_settings`; the pass checks the value again at each run), the summary line is written and the command exits with an error, after the expiries and the outcomes. The host runs it on a schedule ([Run the scheduled jobs](../how-to/scheduled-jobs.md)); the demo runs it in the `scheduler` service.
- The clocks of the gate and of reststroke (#186): reststroke stays the authority on the deadline. `decide()` refuses a late acceptance and `expire_calls` expires the call, whatever the clock of the gate, and the gate forwards only on the `yes` of the forward. The check of the gate only removes forwards: a gate clock that is behind accepts a handle longer, and the come back then gets the answer of reststroke: `no` with `deadline_passed` for an expired call, or `yes` for a call accepted before its deadline, which reststroke still forwards because an accepted call does not expire (#39); a gate clock that is ahead refuses a handle sooner, so fewer calls pass. Both compare in the same way (the deadline is now or past) and compare aware times as instants, so the time zone of the host (`TIME_ZONE`) changes nothing.
- A call that a person accepts before its deadline, and whose agent comes back after it, is not forwarded: the come back gives `call_expired`, and the call stays `accepted` in reststroke, because an accepted call does not expire (#39) (#186): no status `expired` and no signal `call_refused` follow, and a person who decides sees `accepted` for a call that never ran ([Security model](../explanation/security-model.md)).
- Only a known gate reaches the routes (#189). A known gate sends a call only for an agent whose key it got from the agent (#190). It could get the answer of a call that another agent sent until #191; since #191 the come back checks the owner of the call ("The come back works only for the agent that sent the call" above).
- An agent added in the admin cannot call until an administrator makes its key and the program of the agent has it (#190). A new key stops the old one at once, so the agent cannot call until its program has the new key.
- To disable an agent refuses its next calls at entry. Its calls that are already accepted or waiting are refused with it (#243, see "The identity of the agent"); the forward does not check the agent. In sign-in mode, a disabled agent still gets `unknown_requester` and, for a requester in its list, `unknown_tool`, because these errors come before the check of the agent, which needs a stored call (#190). In key mode, the gate refuses a disabled agent at the header with `agent_disabled`, before the arrival ([The refusals of the gate in key mode](../reference/gate-interface.md#the-refusals-of-the-gate-in-key-mode)).
- A gate needs its key file (`reststroke_key_file`) and its handle secret file (`handle_secret_file`, made by `python -m reststroke.gate.new_handle_secret <file>`), and the host lists the hash of its key in `RESTSTROKE_GATE_KEY_HASHES`: a gate config with no key file or no handle secret file stops the gate at start, and a host that lists no hash answers `unknown_gate` to each request. The instances of one gate share the handle secret.
- Update reststroke before the gate: a gate that keeps no waiting call runs no accepted call at the come back while reststroke does not give the content of the call in the later answer (#529); the agent gets `pending` and the gate logs `code=bad_content`. This gate also refuses the "yes" of the forward of an older reststroke, which gives no `stable_id`: the agent gets `no_answer`, so no call runs.
- A call whose server, tool or arguments change after a person accepted it, or whose requester gets another user name between the arrival and the run, never runs: the come back gives `call_changed`, and the call stays `accepted` in reststroke (see Reasons, "The check of the content before the forward" and "The digest covers the requester").
- A host on mod_wsgi sets `WSGIPassAuthorization On`, because "Authorisation headers are not passed through by default" (mod_wsgi docs); without it, each request of the gate gets `unknown_gate`.
- A tool that runs longer than the delay gets `unknown`, and the late report of the gate is refused (#185).
- ADR-003 stays as it is. This ADR says what it adds.

### Personal data

The interface carries the fields of the table "Personal data" of ADR-003, from the gate; nothing new. The later answer of an accepted call gives them back to the gate, which sent them at the arrival: the arguments and the user name of the requester (#529). The gate keeps none of them between the `pending` answer and the come back: the handle holds the call id, the deadline and two digests, sealed, and the agent holds the handle. The errors do not repeat the values. Only a known gate reaches the routes (#189), so a party without the key of a known gate does not learn whether a user name exists (`unknown_requester`) and reads no answer, the reason of a refusal included. The outcome (#185) carries no personal data and gives back only the identifier and the outcome that it got. The tool report (#187) carries the definitions of the tools that the tool servers serve, not data of a person, and its answer is empty. The notice of a refused tool report (#291) carries a server name and a short code, no data of a person, and its answer is empty. reststroke keeps only the hash of an agent key, and no log line, audit entry or error holds the key (#190).

## Evidence

- Code: `src/reststroke/admin/agents.py` (`AgentAdmin`, the page of a new key), `src/reststroke/models/agents.py` (`Agent`), `src/reststroke/calls/arrivals.py`, `src/reststroke/tools/definitions.py`, `src/reststroke/calls/expiries.py`, `src/reststroke/calls/forwards.py`, `src/reststroke/calls/outcomes.py`, `src/reststroke/rights.py`, `src/reststroke/rules/evaluation.py`, `src/reststroke/views.py` (`gate_only`, the tool routes, `answer` and the content of an accepted call), `src/reststroke/urls.py`, `src/reststroke/utils/codes.py`, `src/reststroke/utils/days.py`, `src/reststroke/utils/keys.py`, `src/reststroke/management/commands/new_gate_key.py`, `src/reststroke/gate/config.py` (the key file and the handle secret file of the gate), `src/reststroke/gate/new_handle_secret.py` (the command that makes the handle secret), `src/reststroke/gate/server.py` (the report of the outcome, the come back and the check of the content, the check of the requester at the forward, the tool report, the state of each tool server and the list before a call), `src/reststroke/gate/client.py` (the deadline of a `pending` answer, the content of the later answer, the key of the gate, the tool report, its outcome and the notice), `src/reststroke/gate/handle.py` (the seal, the owner and content digests, the rounding of the deadline), `src/reststroke/gate/revisions.py` (the revisions that the gate accepts from an agent).
- Tests: `tests/test_agent_keys.py` (the identity of the agent, the admin of the agents and of their keys), `tests/test_agent_requesters.py` (the list of requesters of an agent, and the same answer for an unknown requester), `tests/test_gate_identity.py` (the identity of the gate on each route, the list of hashes, `new_gate_key`), `tests/test_gate_config.py` (the key file and the handle secret file of the gate), `tests/test_new_handle_secret.py`, `tests/test_gate_handle.py` (the seal, the digests, the cipher at start), `tests/test_daily_limit.py`, `tests/test_coarse_reasons.py` (`arrivals.public_reason` and the codes about a person, `arrivals.refusals_of`), `tests/test_target_visibility.py` (`rights.target_refusal`; the public answer for a tool with no host function), `tests/test_target_version.py` (the version of each target at the arrival and at the forward, #602), `tests/test_arrival.py`, `tests/test_expiry.py`, `tests/test_several_approvals.py` (the forward checks each person who accepted), `tests/test_forward.py` (the review check of the forward, #292), `tests/test_outcome.py`, `tests/gate/` (the report of the outcome, the lifetime of a handle, the come back and the check of the content in `test_gate_come_back.py`, the cancels and the requester at the forward in `test_gate_forward.py`, the tool report, the state of each tool server and the notice, the forget end to end), `tests/test_tool_report.py` (the forget after a refused report, the notice), `tests/test_tool_review_admin.py` (the review page after a refused report), `demo/tests/test_demo_e2e.py` (the tool report of the demo gate), `tests/test_gate_client.py` (the deadline of a `pending` answer), `demo/tests/test_demo_data.py` (the rights checked again before the forward, in the demo), `tests/test_rules.py`, `tests/test_tool_review.py`, `tests/test_decisions.py` (the audit test), `tests/test_days.py`.
- Issues: #18, #27, #28, #30, #32, #39, #44, #46, #84, #124, #128, #129, #131, #132, #133, #137, #147, #148, #152, #177, #178, #179, #180, #181, #182, #183, #184, #185, #186, #187, #189, #190, #191, #192, #193, #194, #203, #206, #209, #211, #216, #220, #221, #222, #223, #224, #226, #243, #266, #267, #268, #269, #273, #274, #283, #291, #292, #355, #356, #373, #442, #468, #470, #471, #472, #494, #497, #500, #501, #502, #510, #518, #519, #527, #528, #529, #530, #531, #535, #558.
- Sources:
  - MCP, tools, stateful tools: https://modelcontextprotocol.io/specification/2026-07-28/server/tools#stateful-tools
  - Python, `datetime`, aware and naive objects: https://docs.python.org/3/library/datetime.html
  - AuthZEN Authorization API 1.0: https://openid.net/specs/authorization-api-1_0.html
  - AuthZEN Access Request and Approval Profile, Draft 1: https://github.com/openid/authzen/blob/05dc553/profiles/authzen-access-request-approval/authzen-access-request-approval-profile-1_0.md
  - agentgateway, MCP AuthZEN example: https://github.com/agentgateway/agentgateway/blob/18f83707118b/examples/mcp-authzen/README.md
  - MCP Tasks: https://modelcontextprotocol.io/extensions/tasks/overview
  - MCP 2025-11-25, tools: https://modelcontextprotocol.io/specification/2025-11-25/server/tools
  - MCP schema 2025-11-25, `CallToolRequestParams`, `CallToolResult` and `ToolAnnotations`: https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/schema/2025-11-25/schema.ts
  - RFC 8259, section 6: https://www.rfc-editor.org/rfc/rfc8259#section-6
  - RFC 9110, section 15.3.2: https://www.rfc-editor.org/rfc/rfc9110#section-15.3.2
  - RFC 9110, section 15.5.10: https://www.rfc-editor.org/rfc/rfc9110#section-15.5.10
  - Fetch Standard, CORS-safelisted request-header: https://fetch.spec.whatwg.org/#cors-safelisted-request-header
  - Django, `csrf_exempt`: https://docs.djangoproject.com/en/6.1/ref/csrf/#django.views.decorators.csrf.csrf_exempt
  - Django 6.1.3, `SafeExceptionReporterFilter`: https://github.com/django/django/blob/6.1.3/django/views/debug.py
  - Django REST framework 3.18.3, `APIView.as_view`: https://github.com/encode/django-rest-framework/blob/3.18.3/rest_framework/views.py
  - RFC 6750, sections 2.1, 3 and 5.3: https://www.rfc-editor.org/rfc/rfc6750
  - RFC 9110, sections 11.1 and 15.5.2: https://www.rfc-editor.org/rfc/rfc9110#section-11.1
  - RFC 6749, section 4.4: https://www.rfc-editor.org/rfc/rfc6749#section-4.4
  - NIST SP 800-63B, sections 5.1.1.2 and 5.1.2.2: https://pages.nist.gov/800-63-3/sp800-63b.html
  - Python, `secrets`: https://docs.python.org/3/library/secrets.html
  - Python, `hmac.compare_digest`: https://docs.python.org/3/library/hmac.html#hmac.compare_digest
  - PEP 3333: https://peps.python.org/pep-3333/
  - mod_wsgi, `WSGIPassAuthorization`: https://github.com/GrahamDumpleton/mod_wsgi/blob/develop/docs/configuration-directives/WSGIPassAuthorization.rst
  - Django, `BaseUserManager.get_by_natural_key`: https://docs.djangoproject.com/en/6.1/topics/auth/customizing/#django.contrib.auth.models.BaseUserManager.get_by_natural_key
  - Django, filtering error reports (`sensitive_variables`): https://docs.djangoproject.com/en/6.1/howto/error-reporting/#filtering-error-reports
  - MCP 2025-11-25, basic, `_meta`: https://modelcontextprotocol.io/specification/2025-11-25/basic#meta
  - RFC 8452, AES-GCM-SIV, section 1: https://www.rfc-editor.org/rfc/rfc8452
  - NIST IR 8547 (initial public draft), security categories: https://csrc.nist.gov/pubs/ir/8547/ipd
  - cryptography, `AESGCMSIV`: https://cryptography.io/en/latest/hazmat/primitives/aead/#cryptography.hazmat.primitives.ciphers.aead.AESGCMSIV
