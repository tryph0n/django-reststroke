# Operator tasks

This page gives the steps of the operator of a host for a key or a handle secret that leaked, for a tool that changes, and for an outage or a restore, and for the old audit records. Each procedure says what the agent and the persons who decide see. The facts are in ADR-004; follow the link of each procedure for the rules. The first setup is in [Run the gate and add an agent](gate-and-agent.md) and [Add a tool](add-a-tool.md).

## A leaked agent key

Use the admin page of the agent ("Agents"). The rules are in ADR-004, ["The identity of the agent"](../adr/004-gate-interface.md#the-identity-of-the-agent).

- To give the agent a new key, follow [step 6 of the gate guide](gate-and-agent.md#6-make-the-key-of-the-agent). The old key stops at once.
- To stop the agent, follow [step 8](gate-and-agent.md#8-disable-an-agent).

What the persons who decide see: the open calls of the agent are refused, with `agent_key_changed` or `agent_disabled`, and they leave the inbox. The details are in the two steps above.

What the agent program sees after a new key:

- In key mode, a new call, and a come back, with the old key in the header `Authorization` are refused at the gate ([The refusals of the gate in key mode](../reference/gate-interface.md#the-refusals-of-the-gate-in-key-mode)), before any call is stored: reststroke answers `unknown_agent` to the check of the gate ([Errors](../reference/gate-interface.md#errors)). In sign-in mode the header holds the token of the user, so the old key is only in the `_meta`, and the next case is the only one. A program that sends the old key only in the `_meta` and a valid key in the header (or, in sign-in mode, a valid token) gets, for a new call, `no_answer`, and for a come back with an open call, `no` with the reason `agent_key_changed`, at each come back until the deadline of the handle, then `call_expired`: the gate keeps no trace of a used handle, so it answers as long as the handle opens.
- With the new key, an old handle gets `unknown_handle`, and a new call is stored and goes on as usual. The program sends the refused calls again.

## A leaked gate key

The hash of the gate key is in the setting `RESTSTROKE_GATE_KEY_HASHES`. Anyone who holds the key can act as the gate until its hash leaves the list. The rules are in ADR-004, ["The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate).

1. Make a new key and add its hash to the setting ([steps 1 and 2 of the gate guide](gate-and-agent.md#1-make-the-key-of-the-gate)). Keep the old hash for now.
2. Deploy the setting with both hashes, and restart Django, so that it knows the new key before the gate uses it.
3. Put the new key in the file `reststroke_key_file` of the config of the gate.
4. [Restart the gate](#a-restart-of-the-gate). The gate reads its key files at start (see [The key files](../reference/gate-config.md#the-key-files)), so it keeps the old key until then. If Django does not know the new key yet, the gate gets `unknown_gate` ([Errors](../reference/gate-interface.md#errors)) when it reports the tools, and refuses each call with `no_answer`.
5. Remove the old hash from the setting and deploy it. A client with the old key then gets `unknown_gate` on each route ([Errors](../reference/gate-interface.md#errors)).

What the agent and the persons who decide see: the same as for a [restart of the gate](#a-restart-of-the-gate). The reason for the restart is that the gate keeps the old key until then.

## A leaked tool key

reststroke does not know the keys of the tools: only the gate holds them (ADR-004, ["The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate)).

1. Make a new key on the tool server, and stop the old one there. Use the tool of the tool server for this; reststroke has no step for it.
2. Put the new key in the `key_file` of the table `[servers.<name>]` of the config of the gate ([step 3 of the gate guide](gate-and-agent.md#3-write-the-config-file-of-the-gate)).
3. [Restart the gate](#a-restart-of-the-gate), for the same reason as for a gate key: it reads the key files at start.

Do steps 1 and 3 close together. While the tool server refuses the old key and the gate holds it, the gate cannot list the tools of that server: a call to it can get `no_answer` (the tool server is closed in the gate, and no call is stored), or, when the tool server is open, the call is stored and an accepted call that the gate forwards gets `forward_failed` (see "A tool that leaves a tool server").

What the agent sees: the same as for a [restart of the gate](#a-restart-of-the-gate), plus these refusals. The persons who decide see no change.

## A tool that changes

A tool changes when its tool server serves a new definition, or when the host changes the declaration of its arguments (`Tool.arguments`, on the admin page of the tool or in code). Both make the tool "to review": the column "to review" of the list of tools shows it. The rules are in ADR-004, ["The tool report"](../adr/004-gate-interface.md#the-tool-report) and ["The forward"](../adr/004-gate-interface.md#the-forward).

What to do: a person who may write rules on the tool reviews it ([step 5 of "Add a tool"](add-a-tool.md#5-review-the-tool)). Check the change first: the page shows what changed since the last review.

What the agent and the persons who decide see:

- While the tool is to review, no "accept" rule applies. A call that such a rule would accept waits for a person, with the code `tool_to_review`: the agent gets `pending`, and the decision view says that no person reviewed the current definition of the tool. The other rules keep their order ("Reasons" of [ADR-004](../adr/004-gate-interface.md#reasons) gives it: the strictest rule wins).
- A call that was accepted before a change of the declaration is refused at the forward, when its arguments no longer match. The agent gets `declaration_changed`, or `target_not_visible` when the tool declares a `target` argument. The audit entry keeps `declaration_changed`. ([The codes that the agent gets](../reference/gate-interface.md#the-codes-that-the-agent-gets) gives the rule.)
- A change of the definition does not stop a call that a person already accepted: the person decided that call. It stops a call that a rule accepted, when the tool is to review at the forward: the agent gets `tool_to_review`, and it can make the call again, which then waits for a person. A change that commits while the forward runs can still let the call pass (ADR-004, "The tool report", the paragraph "Limits").

## A tool that leaves a tool server

reststroke keeps its `Tool`: the admin has no delete page (`ToolAdmin.has_delete_permission` refuses). The gate still forwards the accepted calls of the tool. What happens then (ADR-004, ["The outcome"](../adr/004-gate-interface.md#the-outcome)):

- The tool server answers with a tool error: the gate reports the outcome `failed`, and the agent gets the result as the tool server sent it: each content block, the structured content and the `_meta` (less the keys of the link and the `serverInfo` of the tool server), with the error flag.
- The tool server gives no answer, or an answer with no final result, such as a protocol error: the agent gets `forward_failed`, and the gate reports nothing, because the call may have run or not. The call stays `forwarded`, and gets the outcome `unknown` after `RESTSTROKE_OUTCOME_SECONDS` ([Settings](../reference/settings.md#reststroke_outcome_seconds)). The command `expire_calls` writes it.

To stop these calls, delete the `Tool` in code, for example in a data migration. Its rules and its rights go with it. A delete in code writes a record with no person who acted for each rule (`RuleRemoval`) and for each right to decide (`DecisionRightEntry`); a delete in a data migration writes neither of them, because a data migration uses historical models, which have no receivers. For the same reason it takes no lock of the rule rows, so it can end in a deadlock with an activation of one of the rules of that tool: PostgreSQL ends one of the two transactions with an error, and the one that it ends writes nothing, so run the migration again if it is the one. A delete in code outside a data migration locks each rule row first and waits for the activation. The forward then refuses each accepted call of that tool with `tool_removed`: the agent gets `tool_removed`, and the audit entry keeps the code ([The forward](../adr/004-gate-interface.md#the-forward)). In the admin, these calls show as refused, with the label "The tool of the call was removed". The inbox no longer shows them, because it lists only pending calls.

## A tool report that reststroke refuses

When a tool server serves a tool that reststroke cannot store (a name given twice, a character that cannot be stored, a definition nested too deep), reststroke refuses the report. The rules are in ADR-004, ["The tool report"](../adr/004-gate-interface.md#the-tool-report).

What happens:

- reststroke forgets the definitions of all the tools of that server (`forget_definitions()`), also of the tools that the report does not name, because a refused report does not tell which tools changed. Each of them is to review.
- The logger `reststroke.definitions` writes one `WARNING` line that names the server and the code: `tool report refused, the tools of the server wait for a review: server='<name>' code=<code>`. Look for it in the log of the host to find why the tools of a server wait.
- The gate leaves that tool server closed. A call to it gets `no_answer`, and the call is not stored. The gate tries again at the next call or list.
- A review is refused with `definition_unknown` while the definition of the tool is empty. The review page of the tool says "No stored tool list holds the definition of this tool", gives as causes that no list has reported it yet or that the last report of its server was refused, and has no review form.

What to do: find the cause in the log of the gate and of the tool server, and fix the tool server so that its next list is valid. The next stored report brings the definitions back. The tools stay to review: a person reviews each one again ([step 5 of "Add a tool"](add-a-tool.md#5-review-the-tool)), also when the definition is the one that was reviewed before.

What the agent and the persons who decide see: the agent gets `no_answer` for each call to that server until the report is stored. Then the "accept" rules wait for a review (see "A tool that changes"), so the persons who decide get the calls that a rule would have accepted.

## Django is down

When Django does not answer, the gate cannot ask reststroke. The rules are in ADR-004, ["The handle of the gate"](../adr/004-gate-interface.md#the-handle-of-the-gate) and the item "Error and refusal" of ["Reasons"](../adr/004-gate-interface.md#reasons). There is nothing to do on the gate: start Django again.

What the agent sees:

- A new call: with Django down, the gate refuses the HTTP request itself, with `no_answer` ([The refusals of the gate in key mode](../reference/gate-interface.md#the-refusals-of-the-gate-in-key-mode)). In sign-in mode the gate checks no agent key at the header, so the request passes and the call gets `no_answer`. When Django answers the key check and fails later, the gate refuses the call with `no_answer` and sends nothing to the tool. With Django down or an error, no call is stored. When Django answers too late, the call may be stored (the gate stops to wait, but Django can commit the call), and the persons who decide may see it. The gate gives a handle only with a `pending` answer, so such a call has no handle and does not run through the gate, even if a person accepts it.
- A come back for a call that waits: in key mode, the gate asks reststroke to check the agent key first, as for each HTTP request. While Django does not answer that check, the gate refuses the request with `no_answer`, the come back too ([The refusals of the gate in key mode](../reference/gate-interface.md#the-refusals-of-the-gate-in-key-mode)). In sign-in mode there is no such check. When the check passes (or in sign-in mode) and Django fails later, the gate gives `pending` with the same handle and deadline; the agent asks again with the same handle until Django answers. Past the deadline, it gets `call_expired`.

The persons who decide cannot use the inbox or the admin while Django is down.

## A restart of the gate

A restart of the gate also happens at a deploy of the gate, and after a change of a key file ([a leaked gate key](#a-leaked-gate-key), [a leaked tool key](#a-leaked-tool-key)). A restart keeps the handles, because the gate keeps none: each handle is sealed under the handle secret, and the gate reads the same secret again at start. Only a new handle secret drops the handles: see [a restore of the database](#a-restore-of-the-database) and [a leaked handle secret](#a-leaked-handle-secret). The rules are in ADR-004, ["The handle of the gate"](../adr/004-gate-interface.md#the-handle-of-the-gate).

What the agent and the persons who decide see:

- While the gate restarts, the agent gets no answer. The MCP session ends with the restart: an agent whose request failed opens a new connection and comes back with the same handle.
- An agent that comes back with a handle, after the restart, gets what it would have got with no restart: `pending` with the same handle and deadline, the answer of the decision, or `call_expired` when the deadline is past.
- The persons who decide see no change. A call that they accept after the restart runs when the agent comes back.

## A crash while a call is forwarded

A crash of Django or of the gate, in the middle of a forward, never makes an accepted call run twice: a forwarded call passes the gate once ([ADR-004, "The forward"](../adr/004-gate-interface.md#the-forward)). Start the stopped part again, with the same handle secret for the gate.

What the agent sees:

- Django stops after it committed the call as `forwarded` and before its `yes` reached the gate. The tool got no call, and this call never runs.
  - At a come back, the gate cannot tell the cause, so the agent gets `pending` with the same handle. While Django is down, see [Django is down](#django-is-down). When Django is back, the agent comes back with the same handle and gets `no` with an empty `reason`, or `call_expired` when the deadline is past.
  - When a rule accepted the call at its first send, the agent gets `no_answer` and no handle.
- The gate stops after the `yes` of the forward, before or while the tool runs. The tool may have got the call or not, and may have run to its end or not: only the tool can tell. The request of the agent fails, and the gate reports no outcome.
  - At a come back, once the gate is back with the same handle secret, the agent comes back with the same handle and gets `no` with an empty `reason`, or `call_expired` when the deadline is past. The tool gets no second call.
  - When a rule accepted the call at its first send, the agent has no handle.
- An agent that has no handle, or whose handle a new secret made unknown (it gets `unknown_handle`), can only send the call again. This is a new call: a person or a rule decides it as any call. The first call stays `forwarded`.

What the persons who decide see, after each of these crashes: in the inbox, the outcome of the call is "Not reported yet", then "Unknown (the call may have run or not)" when `expire_calls` runs after `RESTSTROKE_OUTCOME_SECONDS` (one hour when unset) from the forward. The page of the call shows it under "Outcome of the call", and for "unknown" tells to check in the tool; the history of the tool, "Decided", "Calls in my name" and the earlier calls of a session show it after the status, as "Forwarded · Not reported yet". The admin shows the outcome on the page of the call too.

Limit: the agent gets no result for the call that was forwarded when the crash came, because reststroke keeps no result and the gate forwards a call once. To do the work, the agent sends a new call. If the first call reached the tool, the new call can do the work a second time, and a rule can accept it with no person. Tell the persons who decide to check in the tool if the work was done, before they accept the new call: the inbox shows them the first call as "Unknown" or "Not reported yet", not that it got no result. A restore of the database is another case: see [a restore of the database](#a-restore-of-the-database).

## A leaked handle secret

Whoever holds the handle secret and an agent key can make handles for the calls whose content it knows, and take their results ([ADR-004, "Reasons"](../adr/004-gate-interface.md#reasons), the item "The seal of the handle"). Put a new secret on the gate:

1. Make a new secret where the gate runs, in a new file: `python -m reststroke.gate.new_handle_secret <new file>` (the command refuses a file that exists). See the setting `handle_secret_file` in [step 3 of the gate guide](gate-and-agent.md#3-write-the-config-file-of-the-gate).
2. Name the new file in `handle_secret_file` of the config of each gate of the host. All the gates of the host share one secret, because a handle given by one gate must work at the others. Then remove the old file.
3. [Restart each gate](#a-restart-of-the-gate): it reads the secret at start, so it seals and opens with the old secret until then.

If the agent key leaked too, also follow [a leaked agent key](#a-leaked-agent-key).

What the agent and the persons who decide see: the same as after a restore (below). Each agent that comes back with an old handle gets `unknown_handle` and sends its call again. An old call that still waits stays in the inbox until its deadline, and an old call already accepted stays accepted and never runs through the gate. The call that the agent sends again is a new call next to it, and a call that they accept after the restart does not run through the gate: they decide the new call.

## A restore of the database

A restore takes back each change made after the backup point, and the gate keeps no trace of a used handle. Only a value outside the database stops a second run of a call: the handle secret. The reasons are in [ADR-004, "Reasons"](../adr/004-gate-interface.md#reasons), the item "A new handle secret at each restore of the database".

A run with a gate that kept its handle secret shows these effects of a restore to a point before the response to a leak:

- The old key of an agent works again, and a disabled agent is active again. The end date of a key goes back to its value at the backup point too, so a key that an end date stopped after it works again. A key made after the backup point is refused: the gate answers HTTP 401 `unauthorized`, because reststroke does not know its hash.
- A call that a new key, a disable or the removal of a requester refused after the backup point is `pending` or `accepted` again, as it was at the backup point.
- A decision made after the backup point is gone: its call waits again.
- A call that ran after the backup point is `pending` or `accepted` again, as it was at the backup point. When its agent comes back with the old handle, the call runs a second time: at once if it is `accepted`, or once a person accepts it again. A tool that keeps the stable identifiers of the calls that it ran drops it ([The tool drops a call that it already ran](host-advice.md#the-tool-drops-a-call-that-it-already-ran)).
- A call made after the backup point is gone, and a new call takes its id. Once a person accepts the new call, the agent of the lost call can come back with its key and its old handle: the new call runs if its tool, arguments and requester are those of the lost call, whatever agent sent it. Else the agent gets `call_changed`, and the tool gets nothing.
- The rules, the reviews of tools and the marks "sends data out" are as at the backup point.
- The audit entries made after the backup point are gone.

The procedure below prevents this. A second run that follows it shows that an old handle sent with a key that still works gets `unknown_handle`, and that its tool gets no call. A key replaced again or an agent disabled again in step 2 is refused before the gate reads the handle (HTTP 401 `unauthorized` or 403 `agent_disabled`).

At each restore, whatever the changes after the backup point:

1. Stop each gate of the host. A gate that runs between the restore and step 3 can run an old handle.
2. Restore the database, then apply again the changes made after the backup point, because the restore takes them back:
   - a new agent key, a disabled agent, or a removed requester (the key hash, the flag "active", the requesters and the requester groups are fields of {py:class}`reststroke.models.Agent`);
   - a rule change;
   - a tool review;
   - a change of the mark "sends data out".
3. Put a new handle secret on each gate, the same on all the gates of the host: make it as in [a leaked handle secret](#a-leaked-handle-secret) (the command `python -m reststroke.gate.new_handle_secret <new file>`, then `handle_secret_file` of each gate). The restored database forgets that a call ran, and only a value outside it stops a second run. One secret for all, because a handle given by one gate must work at the others.
4. Start the gates. They read the new secret at start.

A failover to a standby server that lost committed transactions counts as a restore, because the effect is the same: "PostgreSQL streaming replication is asynchronous by default." and "If the primary server crashes then some transactions that were committed may not have been replicated to the standby server, causing data loss." ([PostgreSQL 16, synchronous replication](https://www.postgresql.org/docs/16/warm-standby.html#SYNCHRONOUS-REPLICATION)). So does a restart after a crash with `synchronous_commit` set to `off`: "an operating system or database crash might result in some recent allegedly-committed transactions being lost" ([PostgreSQL 16, write ahead log settings](https://www.postgresql.org/docs/16/runtime-config-wal.html)).

What the agent and the persons who decide see: each agent that comes back with a handle of the old secret gets `unknown_handle` for the calls that waited, and sends them again. An old call that the restore brings back stays in the inbox until its deadline if it still waits, and stays accepted and never runs through the gate if it was accepted; a call that a person accepts after step 3 does not run through the gate, so they decide the new call. The guide is the only guard: a host that skips step 3 lets an old handle run a call a second time.

The hashes of the gate keys are in the setting `RESTSTROKE_GATE_KEY_HASHES`, not in the database ([The identity of the gate](../adr/004-gate-interface.md#the-identity-of-the-gate)), so a restore does not change them.

## Remove the old audit records

The audit keeps each record until the host removes it: reststroke never removes one by itself. The command `purge_audit` removes the records older than a retention that you choose, in whole days, 0 included. You give it in the setting `RESTSTROKE_AUDIT_RETENTION_DAYS` ([Settings](../reference/settings.md#reststroke_audit_retention_days)), and the command takes no argument. There is no default, because the controller of the data chooses the duration, and a project that does not set it still starts. A run with the setting unset, or with a value that is not a whole number of days (a boolean, a text, a negative number, a number too large for a date), removes nothing and ends with an error that names the setting.

```python
RESTSTROKE_AUDIT_RETENTION_DAYS = 365
```

```sh
python manage.py purge_audit
```

The cut is midnight (`TIME_ZONE`) that many days before the current day, so a run never removes a record of the current day: the daily limit and the daily budget of the rules count those. A record from before the cut goes, with these exceptions:

- A call goes, with its audit entries and its decisions, when it is final (accepted and never sent, refused, expired, or forwarded with an outcome), its last audit entry is from before the cut, and its deadline, if it has one, is not after the current time: until the deadline, the gate still gives the agent the reason of a refusal. A pending call, a call whose deadline is after the run, a forwarded call with no outcome and a call with an entry at the cut or later stay with all their entries and decisions.
- The version in force of each rule, each version replaced after the cut and each version that a kept record cites stay, also when older than the cut. A version that only a removed call cited goes in the same run.
- The last review of each tool stays.
- A run of a scheduled job that started before the cut goes (the history of [Run the scheduled jobs](scheduled-jobs.md#the-history-of-the-runs)), except the last successful run of each job, because the late warning reads it.

Output, one line, with the number removed for each model (a Django model name, in the order of the run): `Removed records: auditentry: <a>, decision: <b>, call: <c>, toolmarkentry: <n>, toolapprovalsentry: <n>, ruleactivation: <n>, ruleremoval: <n>, decisionrightentry: <n>, groupmembershipentry: <n>, personstatusentry: <n>, teammanagerentry: <n>, agentstateentry: <n>, toolreview: <n>, ruleversion: <n>, scheduledjobrun: <n>`. A run removes the rows in batches of 500, one transaction for each batch. A run that fails writes the counts of the batches that committed only, and the next run goes on where it stopped. Two runs at the same time end with no error and remove each row once.

A host runs the command on a schedule: [Run the scheduled jobs](scheduled-jobs.md) gives its advised frequency and an example for cron.

A host whose app connects with a [database role that cannot change the audit](host-advice.md#a-database-role-that-cannot-change-the-audit) runs the command with the migration role: the database refuses it to the app role.

What the persons who decide see: the pages no longer show or count a removed call, for example among the earlier refusals of a session or in the decision counts of a team, so choose the setting with this in mind. A person who decides a call that a run removed gets the page "not found", as for a call that does not exist. An agent that sends again an accepted call that the run removed gets `unknown_call`.

Limits:

- A read of a call in the milliseconds when a run removes it can give a server error (the GET answer of the gate interface, and `refusal_of()` in `calls/arrivals.py`, read the call in more than one query). The next read answers as for an unknown call.
- A call whose arrival read the rules before the cut and commits after a run can cite a removed version, because only the versions replaced after the cut stay. It needs one arrival open from before the cut until the run.
- The content of the calls that stay is not touched. The command `empty_content` empties the content of finished calls and keeps the calls: see [Empty the content fields](personal-data.md#empty-the-content-fields).
