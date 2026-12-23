# Personal data

reststroke keeps personal data in its database. The host is the data controller. This page tells where the data is, what leaves, and how to erase it. The facts come from the table [Personal data](../adr/003-crossroads-storage.md#personal-data) of ADR-003, which also gives the readers of each field: the persons who decide, the admin users and the audit readers.

## Where the data is

| Field | Origin | Leaves? | Erase |
|---|---|---|---|
| `Call.requester` | the gate, from the AI tool | Yes. The gate sends it to the tool server in the `_meta` of the call ([step 11 of "Run the gate and add an agent"](gate-and-agent.md#11-what-each-tool-server-gets)). | Anonymize the user. |
| `AuditEntry.requester` | reststroke, copied from the call when the entry is added | No. | Anonymize the user. The audit keeps the link to prove who requested. |
| `Call.arguments` | the agent; can name any person | Yes. The arguments of an accepted call go to the tool. | Empty it. |
| `Call.requester_message`, `Call.justification`, `Call.evidence` | the requester, the agent | No. | Empty them. |
| `Decision.reason` | the person who refused | Yes. It goes back to the requester and the AI provider through the agent. | Empty it. |
| `Call.origin_reference`, `AuditEntry.origin_reference`, `AgentSession.reference` | the gate; they link to a conversation | No. | The audit keeps them. |
| `Agent.requesters` | an administrator, in the admin of the agent | No. | Remove the user from the list, or anonymize the user. |
| `TeamManager.person` | an administrator, in the admin of the team managers (#465) | No. | Remove the manager, or anonymize the user. The records of #535 keep the person after the removal: see the next row. |
| `TeamManagerEntry.person`, `TeamManagerEntry.actor` | reststroke, when a person is named manager of a team or removed (#535) | No. | Anonymize the user. The audit keeps these links to prove who named or removed a manager, also after the removal. |
| `NotificationChoice.person` | the person, a manager of their team or an active superuser (#505) | No. | Remove the user: the row goes with them (`CASCADE`), and no record cites it. |
| `Rule.person` | reststroke, when a personal rule is made for a requester | No. | Anonymize the user. The rule keeps covering that row. |
| `WaitingRuleText.value`, `WaitingRuleText.texts`, `RuleVersion.value`, `RuleVersion.texts` | the person who writes the rule, in the admin; the text can name a person, for example a rule on one address | No. | Not erasable on request: a version cannot be changed, and only the command `purge_audit` deletes it ([Remove the old audit records](operator-tasks.md#remove-the-old-audit-records)). |
| `Decision.decided_by`, `AuditEntry.actor`, `AuditEntry.person`, `WaitingRuleText.author`, `RuleActivation.actor`, `RuleActivation.author`, `RuleRemoval.person`, `RuleRemoval.actor`, `RuleVersion.author`, `ToolReview.actor`, `ToolMarkEntry.actor`, `ToolApprovalsEntry.actor`, `DecisionRightEntry.actor`, `AgentStateEntry.actor`, `GroupMembershipEntry.person`, `GroupMembershipEntry.actor`, `PersonStatusEntry.person`, `PersonStatusEntry.actor` | reststroke, when a person acts | No. | Anonymize the user. The audit keeps these links to prove who acted. |

## Erase a user

reststroke does not delete a user. Each foreign key to the user model is `PROTECT`, except `TeamManager.person` and `NotificationChoice.person`: `Call.requester`, `AuditEntry.requester`, `Rule.person` and the fields of the last rows of the table. So the audit keeps its proof. A naming of a manager goes with its person only when no record cites the person (#535). Deactivating the user erases nothing. Anonymizing the user row (name, email and the other personal fields of your user model) leaves personal data as long as you can link the row to the person ([GDPR, recital 26](https://gdpr-info.eu/recitals/no-26/)). So you keep the records only on a ground of [GDPR, article 17(3)](https://gdpr-info.eu/art-17-gdpr/) or [article 21(1)](https://gdpr-info.eu/art-21-gdpr/), you write that ground down, and you set how long you keep them: the command `purge_audit` removes the records older than that duration ([Remove the old audit records](operator-tasks.md#remove-the-old-audit-records)). After a purge, a user whom no record cites any more can be deleted.

## Empty the content fields

The content fields are `Call.arguments` (set to null), `Call.requester_message`, `Call.justification`, `Call.evidence` and the reason that a person wrote in `Decision.reason` (the stored code of a refusal by a rule, such as `refused_by_rule`, is not content and stays). The command `empty_content` empties them for the finished calls that are old enough. No status, constraint or audit entry depends on them (see "The content fields can be emptied" in [ADR-003](../adr/003-crossroads-storage.md)).

You set how long the content stays in whole days, 0 included, in the setting `RESTSTROKE_CONTENT_RETENTION_DAYS` ([Settings](../reference/settings.md#reststroke-content-retention-days)). It has no default, because the controller of the data chooses the duration, and a project that does not set it still starts. A run with the setting unset, or with a value that is not a whole number of days (a boolean, a text, a negative number, a number too large for a date), empties nothing and ends with an error that names the setting. The command takes no argument, so a scheduler runs it, for example every day with cron, as `purge_audit` ([Remove the old audit records](operator-tasks.md#remove-the-old-audit-records)):

```sh
python manage.py empty_content
```

The cut is the one of `purge_audit`: midnight (`TIME_ZONE`) that many days before the current day. A call is emptied when it is final (refused, expired, or forwarded with an outcome: `Call.outcome` is not empty), its last audit entry is from before the cut, and its deadline, if it has one, is not after the current time: until the deadline, the gate still gives the agent the reason of a refusal. The command sets the arguments to null, empties the three texts and the reason that a person wrote in each decision of the call (a decision by a rule keeps its code), and sets `Call.content_emptied_at`. The admin and the decision page then say that the content was emptied, so nobody reads an empty field as a call sent with no arguments. The command deletes no audit entry: the origin reference, who requested the call, who accepted or refused it, and when stay. It writes one line, `Emptied content: call: <n>, decision: <n>`; a run that fails writes the counts of the batches that committed, and the next run goes on.

A refused call also keeps its content while its session has a pending call to the same server and tool, because the decision page of that call shows the earlier refusals of its session, server and tool with their reasons. A call that comes later in the same session, or that arrives during a run, shows the earlier refusals with an empty reason, because this rule protects only at the time of the run.

A pending or accepted call keeps its content, because:

- A decision computes the fingerprint again from the content (`reststroke.calls.decisions.decide()`), so an emptied pending call can no longer be accepted.
- The forward computes it again too (`forward_call()` in `reststroke.calls.forwards`), so an emptied accepted call goes back to pending and can no longer be accepted.

An emptied call also counts as a call that lacks its arguments (`requirements_now()` reads `call.arguments or {}`). An "ask" rule with a sensitivity level or a number of approvals above 1 on an argument then covers it: a person whose right is below that level can no longer open its page, and the page shows that number of approvals.

## Show the decision counts

With `RESTSTROKE_DECISION_COUNTS` set to `True`, the managers of a team see how many calls each member accepted and refused over a period; this is data about employees, so tell the staff first and keep the setting off until then ([Settings](../reference/settings.md#reststroke_decision_counts)). A manager of a team also sets the notification choices of its members, whatever this setting says.

## Find the data of a user or a record

- For a user: each field of the table that refers to a user, `Agent.requesters`, `TeamManager.person` and `NotificationChoice.person`; also the values and texts of the rules, if a rule names the person (an address, for example).
- For a record: the calls whose arguments name it, and the values and texts of the rules, which can name a person.

## Give less

A read tool returns only the fields that its requester needs. Data that a tool does not return cannot reach the agent or the AI provider.

## Sources

[GDPR, article 17](https://gdpr-info.eu/art-17-gdpr/) (erasure) and [GDPR, article 5](https://gdpr-info.eu/art-5-gdpr/) (principles, including data minimization).
