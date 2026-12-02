# Operator tasks

This page gives the steps of the operator of a host for a key that leaked and for a tool that changes. Each procedure says what the agent and the persons who decide see. The facts are in ADR-004; follow the link of each procedure for the rules. The first setup is in [Run the gate and add an agent](gate-and-agent.md) and [Add a tool](add-a-tool.md).

## A leaked agent key

Use the admin page of the agent ("Agents"). The rules are in ADR-004, ["The identity of the agent"](../adr/004-gate-interface.md#the-identity-of-the-agent).

- To give the agent a new key, follow [step 6 of the gate guide](gate-and-agent.md#6-make-the-key-of-the-agent). The old key stops at once.
- To stop the agent, follow [step 8](gate-and-agent.md#8-disable-an-agent).

What the agent sees: a call with the old key gets an error and is not stored. Its calls that wait, and the calls that a person accepted and that the gate did not forward yet, are refused for good. After a new key they get `agent_key_changed`; after a disable they get `agent_disabled`. The agent program sends them again with its new key, or stays stopped.

What the persons who decide see: the calls of the agent that waited are refused, with one audit entry that holds the code. They have nothing to decide for these calls. An agent that you enable again does not bring them back.

## A leaked gate key

The gate key is the hash in the setting `RESTSTROKE_GATE_KEY_HASHES`. Anyone who holds the key can act as the gate until its hash leaves the list. The rules are in ADR-004, ["The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate).

1. Make a new key and add its hash to the setting ([steps 1 and 2 of the gate guide](gate-and-agent.md#1-make-the-key-of-the-gate)). Keep the old hash for now.
2. Put the new key in the file `reststroke_key_file` of the config of the gate.
3. Restart the gate. The gate reads its key files at start (see {py:mod}`reststroke.gate.config`), so it keeps the old key until then. A restart loses the handles of the calls that wait (ADR-004, ["The handle of the gate"](../adr/004-gate-interface.md#the-handle-of-the-gate)): the agent program sends these calls again.
4. Remove the old hash from the setting and deploy it. A client with the old key then gets `unknown_gate` (401) on each route.

What the agent sees: while the gate restarts, no answer; then `unknown_handle` (or `call_expired` past the deadline) when it comes back with a handle of the old gate, and it sends the call again. The persons who decide see no change. A call that they accept after the restart does not run, because the gate lost its handle: they decide the call that the agent sends again.

## A leaked tool key

reststroke does not know the keys of the tools: only the gate holds them (ADR-004, ["The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate)).

1. Make a new key on the tool server, and stop the old one there. Use the tool of the tool server for this; reststroke has no step for it.
2. Put the new key in the `key_file` of the table `[servers.<name>]` of the config of the gate ([step 3 of the gate guide](gate-and-agent.md#3-write-the-config-file-of-the-gate)).
3. Restart the gate, for the same reasons as for a gate key: it reads the key files at start, and a restart loses the handles.

Do steps 1 and 3 close together. While the tool server refuses the old key and the gate holds it, the gate cannot list the tools of that server: a call to it gets `no_answer`, and an accepted call that the gate forwards gets `forward_failed` (see "A tool that leaves a tool server").

What the agent sees: the same as for a gate restart (see above), plus these refusals. The persons who decide see no change.

## A tool that changes

A tool changes when its tool server serves a new definition, or when the host changes the declaration of its arguments (`Tool.arguments`, on the admin page of the tool or in code). Both make the tool "to review": the column "to review" of the list of tools shows it. The rules are in ADR-004, ["The tool report"](../adr/004-gate-interface.md#the-tool-report) and ["The forward"](../adr/004-gate-interface.md#the-forward).

What to do: a person who may write rules on the tool reviews it ([step 5 of "Add a tool"](add-a-tool.md#5-review-the-tool)). Check the change first: the page shows what changed since the last review.

What the agent and the persons who decide see:

- While the tool is to review, no "accept" rule applies. A call that such a rule would accept waits for a person, with the code `tool_to_review`: the agent gets `pending`, and the decision view says that no person reviewed the current definition of the tool. The other rules keep their order ("Reasons" of [ADR-004](../adr/004-gate-interface.md#reasons) gives it: the strictest rule wins).
- A call that was accepted before a change of the declaration is refused at the forward, when its arguments no longer match. The agent gets `declaration_changed`, or `target_not_visible` when the tool declares a `target` argument. The audit entry keeps `declaration_changed`. ([The codes that the agent gets](../adr/004-gate-interface.md#the-codes-that-the-agent-gets) gives the rule.)
- A change of the definition alone does not stop a call that a person or a rule already accepted: the forward does not check the review state (ADR-004, "The tool report", the paragraph "Limits").

## A tool that leaves a tool server

reststroke keeps its `Tool`: the admin has no delete page (`ToolAdmin.has_delete_permission` refuses). The gate still forwards the accepted calls of the tool. What happens then (ADR-004, ["The outcome"](../adr/004-gate-interface.md#the-outcome)):

- The tool server answers with a tool error: the gate reports the outcome `failed`, and the agent gets the text of the tool error.
- The tool server gives no answer: the agent gets `forward_failed`, and the gate reports nothing, because the call may have run or not. The call stays `forwarded`, and gets the outcome `unknown` after `RESTSTROKE_OUTCOME_SECONDS` ([Settings](../reference/settings.md#reststroke_outcome_seconds)). The command `expire_calls` writes it.

To stop these calls, delete the `Tool` in code, for example in a data migration. Its rules and its rights go with it. The forward then refuses each accepted call of that tool with `tool_removed`: the agent gets `tool_removed`, and the audit entry keeps the code ([The forward](../adr/004-gate-interface.md#the-forward)). The persons who decide see the calls as refused, with the label "The tool of the call was removed".

## A tool report that reststroke refuses

When a tool server serves a tool that reststroke cannot store (a name given twice, a character that cannot be stored, a definition nested too deep), reststroke refuses the report. The rules are in ADR-004, ["The tool report"](../adr/004-gate-interface.md#the-tool-report).

What happens:

- reststroke forgets the definitions of all the tools of that server (`forget_definitions()`), also of the tools that the report does not name, because a refused report does not tell which tools changed. Each of them is to review.
- The logger `reststroke.definitions` writes one `WARNING` line that names the server and the code: `tool report refused, the tools of the server wait for a review: server='<name>' code=<code>`. Look for it in the log of the host to find why the tools of a server wait.
- The gate leaves that tool server closed. A call to it gets `no_answer`, and the call is not stored. The gate tries again at the next call or list.
- A review is refused with `definition_unknown` while the definition of the tool is empty. The page of the tool shows that the last report of its server was refused, and has no review form.

What to do: find the cause in the log of the gate and of the tool server, and fix the tool server so that its next list is valid. The next stored report brings the definitions back. The tools stay to review: a person reviews each one again ([step 5 of "Add a tool"](add-a-tool.md#5-review-the-tool)), also when the definition is the one that was reviewed before.

What the agent and the persons who decide see: the agent gets `no_answer` for each call to that server until the report is stored. Then the "accept" rules wait for a review (see "A tool that changes"), so the persons who decide get the calls that a rule would have accepted.
