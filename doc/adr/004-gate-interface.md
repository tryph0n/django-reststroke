# ADR-004: The gate asks reststroke before each call

| Field | Value |
| --- | --- |
| Status | Accepted |
| Date | 2026-11-25 |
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

![Sequence of one call that waits for a person: the requests and answers of the agent program, the gate, reststroke and the tool server.](../diagrams/call-path-sequence.drawio.png)

The sequence shows a call that waits for a person, in {term}`key mode`. A solid arrow is a request, and a dashed arrow is its answer.

1. The agent program sends the call with its {term}`agent key`. The gate asks reststroke to check the key (`POST agents/check/`), then sends the {term}`arrival` of the call (`POST calls/`).
2. reststroke answers "pending" with the deadline, and the gate gives a handle to the agent program. Later, the {term}`person who decides` accepts the call.
3. The agent program {term}`comes back <come back>` with the handle. This is a new HTTP request, so the gate first asks reststroke to check the agent key again (`POST agents/check/`).
4. The gate opens the handle, checks its owner, then its deadline. It asks for the later answer (`GET calls/<id>/`) and compares the content with the handle.
5. The gate asks for the forward (`POST calls/<id>/forward/`). reststroke checks the {term}`fingerprint` and the rights again, and its "yes" gives the {term}`requester`, which the gate compares.
6. The gate sends the call with the tool key, reports the outcome (`POST calls/<id>/outcome/`) and gives the result to the agent program.

A call that a rule accepts at once goes from the arrival to the forward, with no handle. In {term}`sign-in mode`, the gate checks the {term}`token` of the user itself and sends no `POST agents/check/` ([ADR-007](007-gate-sign-in.md)).

When a check fails, the call does not reach its tool, and the agent gets a code or "pending". [Gate behaviour](../reference/gate-behaviour.md#the-steps-of-a-call) gives each check and its code.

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
- `manage.py new_gate_key <file>` writes a key of 32 random bytes ([step 1 of the gate guide](../how-to/gate-and-agent.md#1-make-the-key-of-the-gate)).
:::

### The identity of the agent

Each agent has its own {term}`agent key`, which the admin makes, shows once and keeps as a hash. The {term}`agent program` sends it in the `_meta` of each `tools/call`, and the gate copies it to the {term}`arrival`. The agent, its {term}`session` and its right to the tool come from the key, never from the body.

In {term}`key mode`, the program also sends the key in the `Authorization` header of each HTTP request, which the gate checks with reststroke. In {term}`sign-in mode`, the header holds the {term}`token` of the user ([ADR-007](007-gate-sign-in.md)). Each agent has a list of the {term}`requesters <requester>` for whom it may act.

Why:

- In the database, with an admin page, because the agents are many and change. A hash with no salt finds the agent in one query.
- In the `_meta`, which MCP reserves for metadata that the client and the server attach.
- The header on each request, because "authorization MUST be included in every HTTP request from client to server" (MCP 2025-11-25).
- The gate does not compare the two keys: a party needs a valid key for each check, so a second key gives it nothing.
- `agent_disabled` and `agent_key_ended` are facts about the agent that holds the key. An ended key gets 403, because a 401 of the gate carries only `unauthorized`.
- No usable answer of reststroke gets 503: the key may be valid, and the program can send again later.
- The `WARNING` line of each refusal, with no key, shows an administrator that an old, disabled or ended key still calls. In sign-in mode, the stored refusal shows it in the {term}`audit`.
- An unknown name gets the answer of a requester outside the list, so a stolen agent key cannot tell which user names exist.
- Error reports hide the key: its views hide their local variables, and Django hides `HTTP_AUTHORIZATION`. No tool server gets it: the gate empties the `_meta` of the agent before a forward.
- Across a network that others share, the key needs TLS (RFC 6750, section 5.3).

Limits:

- A refusal is stored and an error is not, so a refusal may take a little longer. A holder of an agent key may tell an unknown name from a name outside the list by that time. Each try on a real name leaves an {term}`audit entry`.
- A receiver of the refusal signals that does more work for some codes widens this gap.

The steps: [The checks of each HTTP request](../reference/gate-behaviour.md#the-checks-of-each-http-request). The answers: [The refusals of the gate in key mode](../reference/gate-interface.md#the-refusals-of-the-gate-in-key-mode).

:::{dropdown} Where in the code
- The new key: the admin page `admin:reststroke_agent_key`, which calls `reststroke.utils.keys.make_key()`. `Agent.key_hash` holds the hash. The admin history records that the key changed, never the key (`log_change()` in `AgentAdmin.key_view()`).
- The `_meta` key: `io.github.tryph0n.reststroke/agent_key`. The lookup: `reststroke.calls.arrivals.find_agent()`.
- `sensitive_variables()` marks `views.arrival`, `views.agent_check` and the page of a new key.
- The list: `Agent.requesters` and `Agent.requester_groups`, read with `Agent.may_act_for()`.
:::

### When an agent key or a list changes

A disable, a new key, an ended key and a requester who leaves the list refuse the {term}`open calls <open call>` of the agent for good. A change that writes several entries of the list refuses once, at its end.

Why:

- For good, because the key may have been in other hands. The agent program can send the call again as a new call.
- `agent_key_changed` is not `agent_disabled`, because the agent stays active.
- One refusal at the end: a form writes the fields one after the other, and `set()` removes before it adds. A refusal at each removal would refuse a requester whom the save only moves.
- `requester_left_list` gives `not_allowed` while the list does not name the requester, so a key learns no state of an account.
- A call {term}`above the rights` locks the requester before the agent. The page of a user saves the user row, then removes a group, which locks the agents.
- The passes of `expire_calls` lock no agent row and never wait for a person row while they hold a call. A call whose requester row a rename or another change of a unique field holds waits for the next pass. This {term}`fails closed <fail closed>`: a pending call past its deadline can still be refused, not accepted.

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
| 4 | Code that locks an agent, then deletes a {term}`right to decide`, or changes or deletes a {term}`team manager` naming; the delete of that group | The delete locks its rights and namings, then the agents that list the group or name it as contact | The code or the delete |
| 5 | Two deletes of groups, each the contact of an agent that lists the other | Each clears its contacts, then locks the agents that list its group | One of the deletes |
| 6 | A rename of a team manager whose save also waits for a row that the delete holds; the delete of that team | The "removed" naming record waits for the page, and the page for the delete | The page or the delete |
| 7 | The delete in code of a tool with a {term}`personal rule` of a person; a rename that takes that person out of a list | The removal record waits for the page, and the page for the calls that the delete holds | The page or the delete |
| 8 | A page that locks an agent, then writes or removes a row that points to a listed group; the delete of that group | The delete holds the group and its list rows, then locks the agents | The page or the delete |
| 9 | A rename that takes a user out of a listed group; the delete of that group, with an open call of that user | The audit entry of the refusal waits for the page, and the page for the membership | The page or the delete |
| 10 | Host code that adds or removes a list entry; the agent page that changes the same entry | The page locks the agent, then the entry; the code locks the agent after its change | The page or the code |
| 11 | An agent page that removes a list entry; the delete of that agent | The delete removes the list rows, then waits for the agent | The page or the delete |
| 12 | A rename that takes a user out of a listed group; another {term}`person who decides` an open call of that user | The audit entry of the decision waits for the page, and the page for the call | The page or the decision |
| 13 | The same page; the forward of an accepted call of that user | The forward holds the call and writes an entry that cites the requester | The page or the forward |
| 14 | The same page; a disable, a new key or a {term}`stop <stop an agent>` of an agent that lists that user | The save holds the agent and the calls, and writes an entry for each call | The page or the save |

No page and no demo seed reaches cycle 3, and only host code reaches cycle 10. No page reaches cycle 4, but the demo seed can: it saves its agents, then deletes the rights of other groups on the demo tools.

Each cycle needs two requests at the same moment. When PostgreSQL ends a request:

- a page, a decision, a new key, the stop from the {term}`inbox` or a delete: the person gets an error, and nothing of the change is stored;
- an arrival: the gate gets "no", and the agent can send the call again;
- a forward: the call stays accepted, and the gate takes the answer that is not 200 as a refusal.

Why the orders stay: each cycle fails closed, and each other order that was tried moved a cycle to other requests.

The order of the locks: [The locks of a change](../reference/gate-behaviour.md#the-locks-of-a-change).

:::{dropdown} Where in the code
- Cycle 3: the receiver of `reststroke.membership_entries` waits for the person row.
- Cycle 6: the save of the user page waits for a row that the delete holds in three ways:
  - it adds the user to that team;
  - it removes them from that team;
  - it removes them from a group of the list of an agent that lists that team or names it as contact.
- Cycle 7: the delete sets the calls of the tool to `NULL`, and the record is a `RuleRemoval`.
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
- The requester is found with `get_by_natural_key`, the tool by its server and name, and a session by its agent and reference ([ADR-003](003-reststroke-storage.md)).
- A gate with no sign-in sends no `requester_proven`, and an older reststroke ignores it, so the mark never claims a proof that no gate made. No check reads it. reststroke trusts the value because only a known gate reaches the arrival (`gate_only`), as for the other keys.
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

The agent gets a public reason for each stored {term}`reason code`, and the audit keeps the stored code. The eight codes about a person reach the agent only when its list names that person, else `not_allowed`. The three codes about a {term}`target <target record>` give one public code, and the other codes stay precise.

A refusal by a person gives one of four codes, the same on every site and for every tool. The details that the person wrote stay in reststroke.

Why a code and not the text of the person:

- The text tells a misled agent what to change to pass the next time, and it can reach the provider of its model.
- An agent program can handle four known codes. So a host cannot change the list: it is a contract with the agents.
- No code speaks of an attack, because the agent reads it and an attacker could learn from it.
- A refusal stored before the codes gives `other`: nobody chose a code for it, and its text must not go out.

Limit: with `wrong_value`, the agent does not know which value to correct. The requester reads the details and can tell the agent.

Why the public reasons:

- Whoever holds an agent key can name a requester. Without this rule, a stolen key, the operator of the agent or the AI provider could learn the account states and rights of any person.
- CWE-204, and OWASP: "a generic response is returned by the application but the error details are logged server side".
- The list is read at each answer, so a key whose list no longer names a person learns nothing more. The read takes no lock, so it adds none to the forward.
- One target code, so the gate cannot tell a missing record from an invisible one.
- The precise codes let an honest agent correct its call, as MCP tool errors should (MCP 2025-11-25, tools).
- These codes tell nothing about a person. `tool_removed`, `tool_to_review`, `several_approvals` and `declaration_changed` for a tool with no `target` argument are facts about the tool and its rules. `target_changed` is a fact about a target that the requester sees, since the target check passed just before.
- The host sees the stored code in the audit and in the signal `call_refused` ([Signals](../reference/public-api.md#signals)).

Limit: for a requester whom the list names, `not_allowed` comes only from `no_right_to_decide`. It tells that a person who accepted the call is outside the list and that one of them can no longer decide it, not who.

[Personal data](003-reststroke-storage.md#personal-data) in ADR-003 stays true: the agent gets only a code.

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
- The signal `request_refused` is its own, so a receiver of refused calls never gets a request that stored nothing. Both signals go after the commit, so they take no lock.

The codes: [Errors](../reference/gate-interface.md#errors). The signals: [Signals](../reference/public-api.md#signals).

### The later answer: the gate polls

After "pending", the gate asks reststroke for the later answer each time the agent comes back with the handle. The answer of an accepted call gives the content of the stored call. reststroke sends nothing by itself.

Why:

- No push and no long wait ([Options not chosen](#options-not-chosen)): each come back is one short request.
- The gate keeps no copy of the call, and checks this content against the handle before it asks the forward.

Limit: whoever holds a gate key reads, by its id, the content of each accepted call that is not forwarded yet. No audit entry records the read, because the audit records the changes of a call, not its reads. [A leaked gate key](../how-to/operator-tasks.md#a-leaked-gate-key) ends it.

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
:::

### The forward

The gate asks the forward just before it runs an accepted call. Under a row lock, reststroke compares the fingerprint with the one of the last acceptance: if equal, it checks the rights again; if not, the call waits again. Only the "yes" of the forward carries the requester and the {term}`stable identifier`, for the `_meta` of the call.

Why:

- The rights can change while a call waits, so each check reads the database at this moment. The list comes first, so its answer depends on no other check.
- A tool server chooses when a tool becomes a {term}`tool to review`, so the forward refuses such a call that a rule accepted. A call that a person accepted skips this check.
- A refusal of the review or of the number of approvals does not make the call wait again. A call that waits again gets a deadline that the fingerprint covers, so a person could refuse it but not accept it.
- A changed target version does not make the call wait again either. The version is stored once at the arrival, so the call would meet the same change at its next forward.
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
- The revisions are a list of the gate, so a later `mcp` library adds none. The error -32022 lists the revision 2026-07-28: a plain 400 would make a client that speaks both forms take the gate for an older server.
- A tool server can describe a tool differently in each revision, which makes it a tool to review. So a person decides when the revision changes, and the gate never uses the FastMCP mode `auto`.
- A tool server that agrees on another revision is refused, so the gate fails closed.
- With sampling, elicitation or roots, a tool server would get a text of the model, an answer of the person or the shared folders. No approval and no audit would cover it. FastMCP declares them only when the agent does, so a test agent that declares none would hide the flaw.

Limit: a tool server cannot give resources or prompts to the agent through the gate. The log line of a failed list is a value to check, not a diagnosis.

The steps: [The forward](../reference/gate-behaviour.md#the-forward), [What a tool server gets](../reference/gate-behaviour.md#what-a-tool-server-gets) and [What the gate serves over MCP](../reference/gate-behaviour.md#what-the-gate-serves-over-mcp).

:::{dropdown} Where in the code
{py:func}`~reststroke.calls.forwards.forward_call` runs the checks. `decision_refusal()` and `target_refusal()` in `reststroke.rights` give their codes, and `requirements_now()` in `reststroke.rules.in_force` gives the level and the number of approvals that the call needs now. `Call.stable_id` is a UUID version 4, and `ACCEPTED_REVISIONS` in `reststroke.gate.revisions` holds the revisions.
:::

### The outcome

When the tool server answers, the gate reports the outcome before it gives the result to the agent: `failed` for a tool error, else `succeeded`. reststroke stores it once, within [`RESTSTROKE_OUTCOME_SECONDS`](../reference/settings.md#reststroke_outcome_seconds) after the forward, with its own audit entry; after that delay, `expire_calls` gives the {term}`outcome "unknown"`.

Why:

- Only the gate sees the answer of the tool, and its `isError`.
- A forward with no result reports nothing, because the gate cannot tell whether the call ran.
- A result that is not final gives `forward_failed` and no report, because a client library may send the call again after `input_required`. On a 2025-11-25 link, MCP has no result type, so an answer with another `resultType` counts as final: the tool server got the call once.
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
- Toward an agent of 2025-11-25, FastMCP still puts an output schema that is not an object under a property `result` (`x-fastmcp-wrap-result`). It also sets `"type": "object"` at the root of an object schema whose root has no `type` or a list of types. A person reviews the definition that the tool server serves, not this one.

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
- The call gets its fingerprint when it arrives, and each change of a status writes its audit entry in the same transaction ([ADR-003](003-reststroke-storage.md)).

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

- A `POST` is not idempotent: a call sent again is a second call. The gate does not send an arrival again; at the come back, the handle stays usable, and the forward gives "yes" once.
- The interface is public: [Public API](../reference/public-api.md) lists it.
- A rule can decide a call with no person. The strictest {term}`effect <effect of a rule>` wins, in this order:
  1. refuse;
  2. a failed rule;
  3. ask;
  4. a tool to review;
  5. the mark {term}`"sends data out" <"may send data out">`;
  6. a {term}`number of approvals` above 1;
  7. a used daily budget;
  8. the rights of the requester;
  9. the right of the agent;
  10. accept.
- The audit entry cites the lowest pk of that effect. A rule outside its dates is left out of this order: it cannot match, fail or be cited.
- A {term}`rule in observation <rule on trial>` that matches or fails writes one more audit entry, with the effect that it alone would have given ([A rule decides or observes a call](../reference/reason-codes.md#a-rule-decides-or-observes-a-call)).
- An "accept" rule in observation gets `observed_accept_waits` when, active, it would leave the call to a person. For this, the arrival reads the rights of the requester and of the agent, also when no active rule matches.
- That entry names no cause: the writer of the rules of a tool has no right to open a call, and the cause would tell them who made it.
- Limit: a reader who knows that the tool was reviewed, not marked and needed one approval can tell that a right was missing. That reader already holds a trusted role on the tool.
- The entry does not say what the call would have got, because that depends on the other rules.
- `accept_waits_because()` in `rules/evaluation.py` reads the causes in the order above. The entries written before keep their code, and the gate never reads these codes.
- A tool is to review until a person reviews its server, name, declaration and served definition. Any change makes it to review again, and so does a refused tool report.
- Only the {term}`text in force` of a rule counts: a new or changed rule decides no call before its {term}`two-person activation <activation by another person>`.
- A call above the rights of its requester waits for another person, with `above_rights`, within a daily limit ([`RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`](../reference/settings.md#reststroke_daily_above_rights_limit)).
- A call that names a record that its requester cannot see is refused at entry ([`RESTSTROKE_TARGET_VISIBILITY`](../reference/settings.md#reststroke_target_visibility)).
- A call to a tool outside the {term}`tool list <tool list of an agent>` of its agent waits, with `agent_without_right`. The forward does not check this again: to stop an agent at once, disable it.
- A waiting call gets the deadline of [`RESTSTROKE_DEADLINE_SECONDS`](../reference/settings.md#reststroke_deadline_seconds), and `expire_calls` expires it after that. The expiry never changes an accepted call.
- A waiting call gets at most one {term}`reminder` ([`RESTSTROKE_REMINDER_SECONDS`](../reference/settings.md#reststroke_reminder_seconds)), whose mark is not in the fingerprint, so a later acceptance keeps the fingerprint that the person saw.
- reststroke stays the authority on the deadline: a gate clock that is behind accepts a handle longer, and one that is ahead refuses it sooner.
- A call that a person accepts, and whose agent comes back after its deadline, never runs and stays accepted ([Security model](../explanation/security-model.md#scheduled-command)).
- A new agent cannot call until its program has its key, and a new key stops the old one at once.
- In sign-in mode, a disabled agent still gets `unknown_requester` and, for a requester in its list, `unknown_tool`: these errors come before the check of the agent.
- A gate needs its key file and its handle secret file, and the host lists the hash of its key. The instances of one gate share the secret.
- Update reststroke before the gate: an older reststroke gives no content in the later answer and no stable identifier, so the gate runs none of its calls.
- [ADR-003](003-reststroke-storage.md) stays as it is. This ADR says what it adds.

### Personal data

The interface carries the fields of the table [Where the data is](../how-to/personal-data.md#where-the-data-is), and nothing new. The later answer of an accepted call gives the arguments and the user name of the requester back to the gate, which sent them.

The gate keeps none of them between "pending" and the come back: the sealed handle holds only the call id, the deadline and two digests. The errors do not repeat the values.

Only a known gate reaches the routes, so a party without a gate key does not learn whether a user name exists. The outcome and the tool report carry no data of a person, and no log line, audit entry or error holds an agent key.

## Evidence

:::{dropdown} The code, the tests and the sources
- Code: `src/reststroke/admin/agents.py` (`AgentAdmin`, the page of a new key), `src/reststroke/models/agents.py` (`Agent`), `src/reststroke/calls/arrivals.py`, `src/reststroke/agent_lists.py`, `src/reststroke/agent_entries.py`, `src/reststroke/membership_entries.py`, `src/reststroke/tools/definitions.py`, `src/reststroke/calls/expiries.py`, `src/reststroke/calls/forwards.py`, `src/reststroke/calls/outcomes.py`, `src/reststroke/rights.py`, `src/reststroke/rules/evaluation.py`, `src/reststroke/views.py` (`gate_only`, the tool routes, `answer` and the content of an accepted call), `src/reststroke/urls.py`, `src/reststroke/utils/codes.py`, `src/reststroke/utils/days.py`, `src/reststroke/utils/keys.py`, `src/reststroke/management/commands/new_gate_key.py`, `src/reststroke/gate/config.py` (the key file and the handle secret file of the gate), `src/reststroke/gate/new_handle_secret.py` (the command that makes the handle secret), `src/reststroke/gate/server.py` (the report of the outcome, the come back and the check of the content, the check of the requester at the forward, the tool report, the state of each tool server and the list before a call), `src/reststroke/gate/client.py` (the deadline of a `pending` answer, the content of the later answer, the key of the gate, the tool report, its outcome and the notice), `src/reststroke/gate/handle.py` (the seal, the owner and content digests, the rounding of the deadline), `src/reststroke/gate/revisions.py` (the revisions that the gate accepts from an agent).
- Tests: `tests/test_agent_keys.py` (the identity of the agent, the admin of the agents and of their keys), `tests/test_agent_requesters.py` (the list of requesters of an agent, and the same answer for an unknown requester), `tests/test_gate_identity.py` (the identity of the gate on each route, the list of hashes, `new_gate_key`), `tests/test_gate_config.py` (the key file and the handle secret file of the gate), `tests/test_new_handle_secret.py`, `tests/test_gate_handle.py` (the seal, the digests, the cipher at start), `tests/test_daily_limit.py`, `tests/test_coarse_reasons.py` (`arrivals.public_reason` and the codes about a person, `arrivals.refusals_of`), `tests/test_target_visibility.py` (`rights.target_refusal`; the public answer for a tool with no host function), `tests/test_target_version.py` (the version of each target at the arrival and at the forward), `tests/test_arrival.py`, `tests/test_expiry.py`, `tests/test_several_approvals.py` (the forward checks each person who accepted), `tests/test_forward.py` (the review check of the forward), `tests/test_outcome.py`, `tests/gate/` (the report of the outcome, the lifetime of a handle, the come back and the check of the content in `test_gate_come_back.py`, the cancels and the requester at the forward in `test_gate_forward.py`, the tool report, the state of each tool server and the notice, the forget end to end), `tests/test_tool_report.py` (the forget after a refused report, the notice), `tests/test_tool_review_admin.py` (the review page after a refused report), `demo/tests/test_demo_e2e.py` (the tool report of the demo gate), `tests/test_gate_client.py` (the deadline of a `pending` answer), `demo/tests/test_demo_data.py` (the rights checked again before the forward, in the demo), `tests/test_rules.py`, `tests/test_tool_review.py`, `tests/test_decisions.py` (the audit test), `tests/test_days.py`.
- Sources:
  - MCP, tools, stateful tools: https://modelcontextprotocol.io/specification/2026-07-28/server/tools#stateful-tools
    - A handle is "generated with sufficient entropy (e.g., a UUIDv4) and given a bounded lifetime"
    - "a handle is a name, not a capability. The server should validate the caller's authorization against the handle on every call."
    - "Handles that encode internal structure invite parsing or guessing; opaque identifiers do not."
    - "the server's retention policy should be stated in the creation tool's description"
    - "A call against an expired or unknown handle should return a tool execution error that says so, so the model can recover by creating a new one."
  - Python, `datetime`, aware and naive objects: https://docs.python.org/3/library/datetime.html
    - "A naive object does not contain enough information to unambiguously locate itself relative to other date/time objects"
  - AuthZEN Authorization API 1.0: https://openid.net/specs/authorization-api-1_0.html
    - "To ensure forward compatibility, receivers MUST ignore unknown fields present in request or response bodies"
    - Its HTTP errors "are unrelated to the outcome of an authorization decision and are distinct from it"
  - AuthZEN Access Request and Approval Profile, Draft 1: https://github.com/openid/authzen/blob/05dc553/profiles/authzen-access-request-approval/authzen-access-request-approval-profile-1_0.md
  - agentgateway, MCP AuthZEN example: https://github.com/agentgateway/agentgateway/blob/18f83707118b/examples/mcp-authzen/README.md
  - MCP Tasks: https://modelcontextprotocol.io/extensions/tasks/overview
    - "Many clients and transport intermediaries impose timeouts that make this impractical beyond a few seconds."
    - "Polling is the default."
  - MCP 2025-11-25, tools: https://modelcontextprotocol.io/specification/2025-11-25/server/tools
    - "To discover available tools, clients send a `tools/list` request"
    - "clients **MUST** consider tool annotations to be untrusted unless they come from trusted servers"
    - "Tool Execution Errors contain actionable feedback that language models can use to self-correct and retry with adjusted parameters"
  - MCP schema 2025-11-25, `CallToolRequestParams`, `CallToolResult` and `ToolAnnotations`: https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/schema/2025-11-25/schema.ts
    - `CallToolRequestParams`: `arguments?: { [key: string]: unknown };`
    - `isError` of `CallToolResult`: "Whether the tool call ended in an error."
    - `ToolAnnotations`: "Clients should never make tool use decisions based on ToolAnnotations received from untrusted servers"
  - RFC 8259, section 6: https://www.rfc-editor.org/rfc/rfc8259#section-6
    - "Numeric values that cannot be represented in the grammar below (such as Infinity and NaN) are not permitted."
  - RFC 9110, section 15.3.2: https://www.rfc-editor.org/rfc/rfc9110#section-15.3.2
    - "the request has been fulfilled and has resulted in one or more new resources being created"
  - RFC 9110, section 15.5.10: https://www.rfc-editor.org/rfc/rfc9110#section-15.5.10
    - "the request could not be completed due to a conflict with the current state of the target resource"
  - Fetch Standard, CORS-safelisted request-header: https://fetch.spec.whatwg.org/#cors-safelisted-request-header
  - Django, `csrf_exempt`: https://docs.djangoproject.com/en/6.1/ref/csrf/#django.views.decorators.csrf.csrf_exempt
  - Django 6.1.3, `SafeExceptionReporterFilter`: https://github.com/django/django/blob/6.1.3/django/views/debug.py
  - Django REST framework 3.18.3, `APIView.as_view`: https://github.com/encode/django-rest-framework/blob/3.18.3/rest_framework/views.py
    - "session based authentication is explicitly CSRF validated, all other authentication is CSRF exempt"
  - RFC 6750, sections 2.1, 3 and 5.3: https://www.rfc-editor.org/rfc/rfc6750
    - Section 2.1: "Clients SHOULD make authenticated requests with a bearer token using the "Authorization" request header field with the "Bearer" HTTP authorization scheme. Resource servers MUST support this method."
    - Section 3: "the resource server SHOULD NOT include an error code or other error information"
    - Section 5.3: "Clients MUST always use TLS [RFC5246] (https) or equivalent transport security when making requests with bearer tokens."
  - RFC 9110, sections 11.1 and 15.5.2: https://www.rfc-editor.org/rfc/rfc9110#section-11.1
    - Section 11.1: "It uses a case-insensitive token to identify the authentication scheme"
    - Section 15.5.2: "The server generating a 401 response MUST send a WWW-Authenticate header field (Section 11.6.1) containing at least one challenge applicable to the target resource."
  - RFC 6749, section 4.4: https://www.rfc-editor.org/rfc/rfc6749#section-4.4
  - NIST SP 800-63B, sections 5.1.1.2 and 5.1.2.2: https://pages.nist.gov/800-63-3/sp800-63b.html
    - Section 5.1.1.2: "Memorized secrets SHALL be salted and hashed using a suitable one-way key derivation function"
    - Section 5.1.2.2: "Look-up secrets having at least 112 bits of entropy SHALL be hashed with an approved one-way function"
  - Python, `secrets`: https://docs.python.org/3/library/secrets.html
    - "As of 2015, it is believed that 32 bytes (256 bits) of randomness is sufficient for the typical use-case expected for the `secrets` module"
  - Python, `hmac.compare_digest`: https://docs.python.org/3/library/hmac.html#hmac.compare_digest
    - "This function uses an approach designed to prevent timing analysis by avoiding content-based short circuiting behaviour, making it appropriate for cryptography"
  - PEP 3333: https://peps.python.org/pep-3333/
    - A server "should also provide as many of the Apache SSL environment variables ... as are applicable"
  - mod_wsgi, `WSGIPassAuthorization`: https://github.com/GrahamDumpleton/mod_wsgi/blob/develop/docs/configuration-directives/WSGIPassAuthorization.rst
    - "Authorisation headers are not passed through by default"
  - Django, `BaseUserManager.get_by_natural_key`: https://docs.djangoproject.com/en/6.1/topics/auth/customizing/#django.contrib.auth.models.BaseUserManager.get_by_natural_key
    - "Retrieves a user instance using the contents of the field nominated by USERNAME_FIELD"
  - Django, filtering error reports (`sensitive_variables`): https://docs.djangoproject.com/en/6.1/howto/error-reporting/#filtering-error-reports
    - "To systematically hide all local variables of a function from error logs, do not provide any argument to the `sensitive_variables` decorator"
    - "By default the filter is active if `DEBUG` is `False`"
  - MCP 2025-11-25, basic, `_meta`: https://modelcontextprotocol.io/specification/2025-11-25/basic#meta
    - "The `_meta` property/parameter is reserved by MCP to allow clients and servers to attach additional metadata to their interactions"
  - RFC 8452, AES-GCM-SIV, section 1: https://www.rfc-editor.org/rfc/rfc8452
    - "encrypting two messages with the same nonce only discloses whether the messages were equal or not"
  - NIST IR 8547 (initial public draft), security categories: https://csrc.nist.gov/pubs/ir/8547/ipd
  - cryptography, `AESGCMSIV`: https://cryptography.io/en/latest/hazmat/primitives/aead/#cryptography.hazmat.primitives.ciphers.aead.AESGCMSIV
:::
