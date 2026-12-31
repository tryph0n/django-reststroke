# Operator tasks

This page gives the steps of a host operator for each incident, from a leaked key to a restore of the database. The first setup is in [Run the gate and add an agent](gate-and-agent.md) and [Add a tool](add-a-tool.md).

## Incidents

Find the incident, do its first action, then follow its section. To find the lines of an incident in the logs, see [Send the logs](send-the-logs.md#find-the-code-of-a-problem). Each section gives the steps first, then what the agent and the persons who decide see. The reasons, the limits and a link to its decision record follow.

| Incident | First action | Section |
|---|---|---|
| An {term}`agent key` leaked. | Give the agent a new key, or disable it, on its admin page. | [A leaked agent key](#a-leaked-agent-key) |
| A {term}`gate key` leaked. | Add the hash of a new key to [`RESTSTROKE_GATE_KEY_HASHES`](../reference/settings.md#reststroke_gate_key_hashes). | [A leaked gate key](#a-leaked-gate-key) |
| A {term}`tool key` leaked. | Make a new key on the {term}`tool server`, and stop the old one there. | [A leaked tool key](#a-leaked-tool-key) |
| A tool server serves a new definition, or the declaration of a tool changes. | Review the tool. | [A tool that changes](#a-tool-that-changes) |
| A tool left its tool server. | Delete its `Tool` in code. | [A tool that leaves a tool server](#a-tool-that-leaves-a-tool-server) |
| The tools of a server wait for a review after a refused {term}`tool report`. | Find the `WARNING` line of the report in the log of the host ([Send the logs](send-the-logs.md)). | [A tool report that reststroke refuses](#a-tool-report-that-reststroke-refuses) |
| Django does not answer. | Start Django again. | [Django is down](#django-is-down) |
| The gate restarts: a deploy, or a change of a key file. | Restart it with the same handle secret. | [A restart of the gate](#a-restart-of-the-gate) |
| Django or the gate stopped during a {term}`forward`. | Start the stopped part again. | [A crash while a call is forwarded](#a-crash-while-a-call-is-forwarded) |
| The {term}`handle secret` leaked. | Make a new secret, then restart each gate. | [A leaked handle secret](#a-leaked-handle-secret) |
| A restore of the database, or a failover that lost transactions. | Stop each gate before the restore. | [A restore of the database](#a-restore-of-the-database) |
| Old audit records to remove: a retention task, not an incident. | Run `purge_audit` on a schedule. | [Remove the old audit records](personal-data.md#remove-the-old-audit-records) |

## A leaked agent key

Use the admin page of the agent ("Agents"), for one of these:

- To give the agent a new key, follow [step 6 of the gate guide](gate-and-agent.md#6-make-the-key-of-the-agent). The old key stops at once.
- To stop the agent, follow [step 8](gate-and-agent.md#8-disable-an-agent).

What the persons who decide see: the open calls of the agent are refused, with `agent_key_changed` or `agent_disabled`, and they leave the {term}`inbox`. The details are in the two steps above.

What the agent program sees after a new key:

- In {term}`key mode`, the gate refuses a new call or a {term}`come back` with the old key in the header `Authorization`. No call is stored: reststroke answers `unknown_agent` to the check of the gate ([The refusals of the gate in key mode](../reference/gate-interface.md#the-refusals-of-the-gate-in-key-mode), [Errors](../reference/gate-interface.md#errors)).
- In {term}`sign-in mode`, the header holds the token of the user, so the old key is only in the `_meta`. Only the next case applies.
- A program that sends the old key only in the `_meta`, and a valid key or token in the header:
  - gets `no_answer` for a new call;
  - gets `no` with the reason `agent_key_changed` at each come back of an open call, until the {term}`deadline` of the {term}`handle`, then `call_expired`. The gate keeps no trace of a used handle, so it answers as long as the handle opens.
- With the new key, an old handle gets `unknown_handle`, and a new call is stored and goes on as usual. The program sends the refused calls again.

Decision record: [ADR-004, "The identity of the agent"](../adr/004-gate-interface.md#the-identity-of-the-agent).

## A leaked gate key

1. Make a new key and add its hash to the setting [`RESTSTROKE_GATE_KEY_HASHES`](../reference/settings.md#reststroke_gate_key_hashes) ([steps 1 and 2 of the gate guide](gate-and-agent.md#1-make-the-key-of-the-gate)). Keep the old hash for now.
2. Deploy the setting with both hashes, and restart Django, so that it knows the new key before the gate uses it.
3. Put the new key in the file `reststroke_key_file` of the config of the gate.
4. [Restart the gate](#a-restart-of-the-gate). The gate reads its key files at start ([The key files](../reference/gate-config.md#the-key-files)), so it keeps the old key until then.
5. Remove the old hash from the setting and deploy it. A client with the old key then gets `unknown_gate` on each route ([Errors](../reference/gate-interface.md#errors)).

What the agent and the persons who decide see: the same as for a [restart of the gate](#a-restart-of-the-gate). The reason for the restart is that the gate keeps the old key until then.

Anyone who holds the key can act as the gate until its hash leaves the list. If Django does not know the new key yet at step 4, the gate gets `unknown_gate` when it reports the tools ([Errors](../reference/gate-interface.md#errors)). It then refuses each call with `no_answer`.

Decision record: [ADR-004, "The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate).

## A leaked tool key

1. Make a new key on the tool server, and stop the old one there. Use the tool of the tool server for this; reststroke has no step for it.
2. Put the new key in the `key_file` of the table `[servers.<name>]` of the config of the gate ([step 3 of the gate guide](gate-and-agent.md#3-write-the-config-file-of-the-gate)).
3. [Restart the gate](#a-restart-of-the-gate), for the same reason as for a gate key: it reads the key files at start.

What the agent sees: the same as for a [restart of the gate](#a-restart-of-the-gate), plus the refusals below.

Between steps 1 and 3, the tool server refuses the old key that the gate still holds. So the gate cannot list the tools of that server, and a call to that server gets one of these:

- `Unknown tool`, when the gate does not have the tool in its cache of 300 seconds; no call is stored.
- `no_answer`, when the tool server is closed in the gate and the gate still has the tool in that cache; no call is stored.
- `forward_failed`, when the tool server is open and the gate still has the tool in that cache, or when the agent comes back for an accepted call. The call is stored, and fails once the gate forwards it ([A tool that leaves a tool server](#a-tool-that-leaves-a-tool-server)).

The persons who decide see no change.

So do steps 1 and 3 close together. reststroke does not know the keys of the tools: only the gate holds them.

Decision record: [ADR-004, "The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate).

## A tool that changes

1. Find the tool in the list of tools: the column "to review" shows it.
2. On the admin page of the tool, follow the link "Review the tool". Read the part "Changes since the last review".
3. Review the tool, as a person who may change it ([step 5 of "Add a tool"](add-a-tool.md#5-review-the-tool)).

A tool changes when its tool server serves a new definition, or when the host changes the declaration of its arguments. The declaration is `Tool.arguments`, on the admin page of the tool or in code. Both make the tool a {term}`tool to review`.

What the agent and the persons who decide see:

- While the tool is to review, no "accept" {term}`rule` applies. The other rules keep their order, in which the strictest rule wins ([Rules and requester rights](../explanation/how-it-works.md#rules-and-requester-rights)).
- A call that an "accept" rule would accept waits for a person, with the code `tool_to_review`. The agent gets `pending`, and the {term}`decision view` says that no person reviewed the current definition of the tool.
- A call that was accepted before a change of the declaration is refused at the forward, when its arguments no longer match. The agent gets `declaration_changed`, or `target_not_visible` when the tool declares a `target` argument. The audit entry keeps `declaration_changed` ([The codes that the agent gets](../reference/gate-interface.md#the-codes-that-the-agent-gets)).
- A change of the definition does not stop a call that a person already accepted: the person decided that call. It stops a call that a rule accepted, when the tool is to review at the forward. The agent gets `tool_to_review`, and it can make the call again, which then waits for a person.

Limit: a change that commits while the forward runs can still let the call pass (ADR-004, "The tool report", the paragraph "Limits").

Decision record: [ADR-004, "The tool report"](../adr/004-gate-interface.md#the-tool-report) and ["The forward"](../adr/004-gate-interface.md#the-forward).

## A tool that leaves a tool server

1. Delete the `Tool` in code, for example in a data migration. The admin has no delete page: `ToolAdmin.has_delete_permission` refuses.
2. If PostgreSQL ends the migration with a deadlock error, run the migration again (see the limit below).

Until the delete, reststroke keeps the `Tool`, and the gate still forwards the accepted calls of the tool. What the agent sees then:

- The tool server answers with a tool error: the gate reports the outcome `failed`. The agent gets the result as the tool server sent it, with the error flag. The result holds each content block, the structured content and the `_meta`, less the keys of the link and the `serverInfo` of the tool server.
- The tool server gives no answer, or an answer with no final result, such as a protocol error: the agent gets `forward_failed`. The gate reports nothing, because the call may have run or not. The call stays `forwarded`, and the command `expire_calls` gives it the {term}`outcome "unknown"` after [`RESTSTROKE_OUTCOME_SECONDS`](../reference/settings.md#reststroke_outcome_seconds).

After the delete, the rules and the rights of the tool go with it. The forward refuses each accepted call of that tool with `tool_removed`: the agent gets `tool_removed`, and the audit entry keeps the code.

In the admin, these calls show as refused, with the label "The tool of the call was removed".

In the inbox, the list "To decide" does not show them, because it lists only pending calls. The views "Decided by me" and "In my name" of "Follow-up" still list them, for a person who accepted one and for its requester. The view "Decided by me" shows only while the person may decide the calls of a tool.

A delete in code writes a record with no person who acted for each rule (`RuleRemoval`) and for each right to decide (`DecisionRightEntry`). A delete in a data migration writes neither of them, because a data migration uses historical models, which have no receivers.

Limits of a delete in a data migration, for the same reason:

- It takes no lock of the rule rows. So it can end in a deadlock with an activation of one of the rules of that tool.
- PostgreSQL then ends one of the two transactions with an error, and the one that it ends writes nothing. If it is the migration, run it again (step 2).

A delete in code outside a data migration locks each rule row first, and waits for the activation.

Decision record: [ADR-004, "The outcome"](../adr/004-gate-interface.md#the-outcome) and ["The forward"](../adr/004-gate-interface.md#the-forward).

## A tool report that reststroke refuses

1. In the log of the host, find the `WARNING` line of the logger `reststroke.definitions`. It names the server and the code:

   ```text
   tool report refused, the tools of the server wait for a review: server='<name>' code=<code>
   ```

2. Find the cause in the logs of the gate and of the tool server. Then fix the tool server, so that its next list is valid.
3. Once a report is stored, a person reviews each tool of that server again ([step 5 of "Add a tool"](add-a-tool.md#5-review-the-tool)). The tools stay to review, also when a definition is the one that was reviewed before.

reststroke refuses the report when a tool server serves a tool that it cannot store. A name given twice or a definition nested too deep are two of the cases. [The tool report](../reference/gate-interface.md#the-tool-report) gives each case.

reststroke then forgets the definitions of all the tools of that server (`forget_definitions()`), and each of them is to review. This also holds for the tools that the report does not name, because a refused report does not tell which tools changed.

What the agent sees until a report is stored:

- The gate leaves that tool server closed, and its list leaves out the tools of that server.
- A call by name to one of these tools gets `no_answer`, and the call is not stored.
- The gate tries again at the next call or list. The next stored report brings the definitions back.

What the persons who decide see:

- While the definition of a tool is empty, a review is refused with `definition_unknown`. The review page of the tool says "No stored tool list holds the definition of this tool", and has no review form. It gives two causes: no list has reported it yet, or the last report of its server was refused.
- Once the report is stored, the "accept" rules wait for a review (see [A tool that changes](#a-tool-that-changes)). So the persons who decide get the calls that a rule would have accepted.

Decision record: [ADR-004, "The tool report"](../adr/004-gate-interface.md#the-tool-report).

## Django is down

While Django is down, the gate sends no call to a tool. If Django has stopped, start it again: the gate needs no restart. If it runs, find the cause:

1. Find the cause in the log of the gate ([where it is](send-the-logs.md#where-the-lines-are-with-no-setup)):

   ```sh
   docker compose logs <service> | grep -E 'no usable answer|is closed|list failed' | tail -n 5
   ```

   Under systemd, start with `journalctl -u <unit>`; with a log file, with `cat <file>`. The last lines name the cause:

   | The line has | Cause | What to do |
   |---|---|---|
   | `ConnectError`, or `status=502` or `status=503` from a proxy | Nothing answers at the address of Django. | Start Django. |
   | `TimeoutError`, or `status=504` from a proxy | Django does not answer [in time](../reference/gate-config.md#the-time-limits): it is slow, or its machine cannot be reached. | Check the machine, then find what slows Django or its database. |
   | `status=500` | Django runs and fails, for example with its database down. | Read the log of Django. |
   | `status=401` | Django runs and does not know the gate key. | [Add its hash](gate-and-agent.md#2-add-the-hash-to-the-settings). |
   | `tool list failed` | The tool server fails, not Django. | [Check it](gate-and-agent.md#check-that-it-works). |

2. Check, on the machine of the gate, with the `host` and `port` of its config (here the defaults):

   ```sh
   curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer no-such-key" http://127.0.0.1:8100/mcp
   ```

   In key mode, `401` means that the gate, Django and its database answer. `503` means that the gate still gets no usable answer: go back to step 1. `000` means that the gate itself does not answer.

   In sign-in mode, `401` says only that the gate runs: make a call with an agent, and look for a new line as in step 1.

Once Django is back, watch:

- **New calls of the outage**: the agent got HTTP 503 in key mode, else `no_answer`. It must send them again: the helper `reststroke.gate.agent_side` never repeats a first send.
- **Calls that waited**: the agent comes back with the same handle. The deadline did not move: past it, the agent gets `call_expired` and must send a new call.
- **Calls stored too late**: Django can store a call after the gate stopped waiting. It shows in the inbox, but has no handle: it never runs, even if a person accepts it. Tell the persons who decide, because the agent may send it again.
- **Calls with the outcome "Not reported yet" or "Unknown"**: check in the tool before anyone sends them again ([A crash while a call is forwarded](#a-crash-while-a-call-is-forwarded)).

During the outage, nobody can use the inbox or the admin. [The come back](../reference/gate-behaviour.md#the-come-back) and [A lost connection](langgraph-agent.md#a-lost-connection) give what an agent that waits gets.

Decision record: ADR-004, ["The handle of the gate"](../adr/004-gate-interface.md#the-handle-of-the-gate) and ["The errors"](../adr/004-gate-interface.md#the-errors).

## A restart of the gate

Restart the gate with the same handle secret: a handle given before the restart still works after it. A deploy of the gate restarts it, and so does a change of a key file. The key file changes are in [a leaked gate key](#a-leaked-gate-key) and [a leaked tool key](#a-leaked-tool-key).

What the agent and the persons who decide see:

- While the gate restarts, the agent gets no answer. The MCP session ends with the restart: an agent whose request failed opens a new connection and comes back with the same handle.
- An agent that comes back with a handle, after the restart, gets what it would have got with no restart. It gets `pending` with the same handle and deadline, the answer of the decision, or `call_expired` when the deadline is past.
- The persons who decide see no change. A call that they accept after the restart runs when the agent comes back.

A restart keeps the handles, because the gate keeps none. Each handle is sealed under the handle secret, and the gate reads the same secret again at start. Only a new handle secret drops the handles: see [a restore of the database](#a-restore-of-the-database) and [a leaked handle secret](#a-leaked-handle-secret).

Decision record: [ADR-004, "The handle of the gate"](../adr/004-gate-interface.md#the-handle-of-the-gate).

## A crash while a call is forwarded

1. Start the stopped part again, Django or the gate, with the same handle secret for the gate.
2. Tell the persons who decide to check in the tool whether the work was done, before they accept a new call for it.

### What the agent sees after a crash

- Django stops after it committed the call as `forwarded` and before its `yes` reached the gate. The tool got no call, and this call never runs.
  - At a come back, the gate cannot tell the cause, so the agent gets `pending` with the same handle. While Django is down, see [Django is down](#django-is-down). When Django is back, a come back with the same handle gets `no` with an empty `reason` (the helper `reststroke.gate.agent_side` gives `may_have_run` instead), or `call_expired` past the deadline.
  - When a rule accepted the call at its first send, the agent gets `no_answer` and no handle.
- The gate stops after the `yes` of the forward, before or while the tool runs. The tool may have got the call or not, and may have run to its end or not: only the tool can tell. The request of the agent fails, and the gate reports no outcome.
  - Once the gate is back with the same handle secret, a come back gets `no` with an empty `reason` (the helper `reststroke.gate.agent_side` gives `may_have_run` instead), or `call_expired` past the deadline. The tool gets no second call.
  - When a rule accepted the call at its first send, the agent has no handle.
- An agent that has no handle, or whose handle a new secret made unknown (it gets `unknown_handle`), can only send the call again. This is a new call: a person or a rule decides it as any call. The first call stays `forwarded`.

### What the persons who decide see after a crash

After each of these crashes:

- In the inbox, the page of the call says "Accepted, waiting for the result". It becomes "Accepted, unknown result" when `expire_calls` runs, [`RESTSTROKE_OUTCOME_SECONDS`](../reference/settings.md#reststroke_outcome_seconds) after the forward (one hour when unset).
- For an unknown result, the page says that the tool may have acted, and tells to check in the tool.
- The page of a tool in "By tool", the views "Decided by me" and "In my name", and the earlier calls of a session show it after the decision. For example: "Forwarded · Not reported yet", then "Forwarded · Unknown (the call may have run or not)".
- The admin shows the outcome on the page of the call too.

### Reasons and limits after a crash

A crash of Django or of the gate during a forward never makes an accepted call run twice. A forwarded call passes the gate once.

Limits:

- The agent gets no result for the call forwarded at the crash: reststroke keeps no result, and the gate forwards a call once. To do the work, the agent sends a new call.
- If the first call reached the tool, the new call can do the work again. A rule can even accept it with no person. The inbox shows the result of the first call as unknown or still to come, not that it got none: hence step 2.
- A restore of the database is another case: see [a restore of the database](#a-restore-of-the-database).

Decision record: [ADR-004, "The forward"](../adr/004-gate-interface.md#the-forward).

## A leaked handle secret

1. Make a new secret where the gate runs, in a new file: `python -m reststroke.gate.new_handle_secret <new file>`. The command refuses a file that exists.
2. Name the new file in the setting `handle_secret_file` of the config of each gate of the host ([step 3 of the gate guide](gate-and-agent.md#3-write-the-config-file-of-the-gate)). Then remove the old file.
3. [Restart each gate](#a-restart-of-the-gate): it reads the secret at start, so it seals and opens with the old secret until then.

If the agent key leaked too, also follow [a leaked agent key](#a-leaked-agent-key).

What the agent and the persons who decide see, the same as after a restore (below):

- Each agent that comes back with an old handle gets `unknown_handle`, and sends its call again. The call sent again is a new call, next to the old one.
- An old call that still waits stays in the inbox until its deadline. An old call already accepted stays accepted, and never runs through the gate.
- An old call that a person accepts after the restart does not run through the gate either. The persons who decide decide the new call.

Whoever holds the handle secret and an agent key can make handles for the calls whose content it knows, and take their results. All the gates of the host share one secret, because a handle given by one gate must work at the others.

Decision record: [ADR-004, "The handle of the gate"](../adr/004-gate-interface.md#the-handle-of-the-gate).

## A restore of the database

:::{warning}
This guide is the only guard: a host that skips step 3 lets an old handle run a call a second time.
:::

At each restore, whatever the changes after the backup point:

1. Stop each gate of the host. A gate that runs between the restore and step 3 can run an old handle.
2. Restore the database. If you applied a migration after the backup point, run `manage.py migrate`.

   The restore brings back each right, account, key and rule taken away after the backup point, and undoes each change that made reststroke stricter. Apply all these changes again. Check at least:
   - each {py:class}`~reststroke.models.Agent`: a replaced key, the end date of the key, a disabled agent (the flag "active"), a deleted agent, a removed requester or requester group. For a replaced key, make another one and give it to the agent program, because reststroke keeps only the hash;
   - each person: a deactivated or deleted account, a changed password (set a new one, because Django keeps only the hash), a removed superuser or staff status, a group or a permission that the person lost;
   - each group: a permission that it lost, a removed team manager, a deleted group;
   - each right ([Give the rights](add-a-tool.md#6-give-the-rights)): a removed right, a lowered level, a new right to decide one's own calls, because it reserves them to its groups;
   - each rule: a new text, an activation, a removal;
   - each tool: its declaration of arguments, a review, the mark {term}`"may send data out"`, the approvals needed, a deleted tool;
   - each user that you [erased](personal-data.md#erase-a-user), and what `empty_content` and `purge_audit` removed: run both commands again if you use them.
3. Put a new handle secret on each gate, the same on all the gates of the host. Make it as in [a leaked handle secret](#a-leaked-handle-secret): the command `python -m reststroke.gate.new_handle_secret <new file>`, then `handle_secret_file` of each gate.
4. Start the gates. They read the new secret at start.

What the agent and the persons who decide see after these steps:

- Each agent that comes back with a handle of the old secret gets `unknown_handle` for the calls that waited, and sends them again. Its tool gets no call, also when the key of the agent still works.
- A key replaced again or an agent disabled again in step 2 is refused before the gate reads the handle. It gets HTTP 401 `unauthorized` or 403 `agent_disabled`.
- An old call that the restore brings back stays in the inbox until its deadline if it still waits. If it was accepted, it stays accepted and never runs through the gate.
- An old call that a person accepts after step 3 does not run through the gate. The persons who decide decide the new call.

The restored database forgets that a call ran, and only a value outside it stops a second run. One secret for all the gates, because a handle given by one gate must work at the others.

### What a restore takes back

A restore takes back each change made after the backup point, and the gate keeps no trace of a used handle. Only a value outside the database stops a second run of a call: the handle secret. With a gate that kept its handle secret, a restore to a point before the response to a leak has these effects:

- The old key of an agent works again, and a disabled agent is active again.
- The end date of a key goes back to its value at the backup point too. So a key that its end date stopped after that point works again.
- A key made after the backup point is refused: the gate answers HTTP 401 `unauthorized`, because reststroke does not know its hash.
- A call that a new key, a disable or a removed requester refused after the backup point is back. It has its status of the backup point again, `pending` or `accepted`.
- A decision made after the backup point is gone: its call waits again.
- A call that ran after the backup point is `pending` or `accepted` again, as it was at the backup point. When its agent comes back with the old handle, the call runs a second time. It runs at once if it is `accepted`, else once a person accepts it.
- A tool that keeps the {term}`stable identifiers <stable identifier>` of the calls that it ran drops such a second run. See [The tool drops a call that it already ran](host-advice.md#the-tool-drops-a-call-that-it-already-ran).
- A call made after the backup point is gone, and a new call takes its id. Once a person accepts the new call, the agent of the lost call can come back with its key and its old handle:
  - the new call runs if its tool, arguments and requester are those of the lost call, whatever agent sent it;
  - else the agent gets `call_changed`, and the tool gets nothing.
- The rules, the rights, the groups, the accounts, and the declarations, reviews, marks and approvals of the tools are as at the backup point.
- The audit entries made after the backup point are gone.

The hashes of the gate keys are in the setting `RESTSTROKE_GATE_KEY_HASHES`, not in the database ([The identity of the gate](../adr/004-gate-interface.md#the-identity-of-the-gate)). So a restore does not change them.

### Events that count as a restore

A failover to a standby server that lost committed transactions counts as a restore, because the effect is the same. [PostgreSQL 16, synchronous replication](https://www.postgresql.org/docs/16/warm-standby.html#SYNCHRONOUS-REPLICATION) says:

- "PostgreSQL streaming replication is asynchronous by default."
- "If the primary server crashes then some transactions that were committed may not have been replicated to the standby server, causing data loss."

So does a restart after a crash with `synchronous_commit` set to `off`. [PostgreSQL 16, write ahead log settings](https://www.postgresql.org/docs/16/runtime-config-wal.html) says: "an operating system or database crash might result in some recent allegedly-committed transactions being lost".

Decision record: [ADR-004, "The handle of the gate"](../adr/004-gate-interface.md#the-handle-of-the-gate).
