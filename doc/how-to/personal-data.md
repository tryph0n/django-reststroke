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
| `TeamManager.person` | an administrator, in the admin of the team managers (#465) | No. | Remove the manager, or anonymize the user. |
| `Rule.person` | reststroke, when a personal rule is made for a requester | No. | Anonymize the user. The rule keeps covering that row. |
| `Decision.decided_by`, `AuditEntry.actor`, `WaitingRuleText.author`, `RuleActivation.actor`, `RuleActivation.author`, `RuleVersion.author`, `ToolReview.actor`, `ToolMarkEntry.actor`, `DecisionRightEntry.actor`, `AgentStateEntry.actor`, `GroupMembershipEntry.person`, `GroupMembershipEntry.actor`, `PersonStatusEntry.person`, `PersonStatusEntry.actor` | reststroke, when a person acts | No. | Anonymize the user. The audit keeps these links to prove who acted. |

## Erase a user

reststroke does not delete a user. Each foreign key to the user model is `PROTECT`: `Call.requester`, `AuditEntry.requester`, `Rule.person` and the fields of the last row of the table. So the audit keeps its proof. To erase a person, deactivate the user, or anonymize the user row (name, email and the other personal fields of your user model).

## Empty the content fields

The content fields are `Call.arguments` (set to null), `Call.requester_message`, `Call.justification`, `Call.evidence` and `Decision.reason`. The host empties them with the ORM. No status, constraint or audit entry depends on them (see "The content fields can be emptied" in [ADR-003](../adr/003-crossroads-storage.md)). A command of reststroke for this is planned (T6.27, #83).

Empty only the fields of a final call. A call is final when it is refused, expired, or forwarded with an outcome (`Call.outcome` is not empty): its row no longer changes. A pending or accepted call keeps its content, because:

- A decision computes the fingerprint again from the content (`reststroke.calls.decisions.decide()`), so an emptied pending call can no longer be accepted.
- The forward computes it again too (`forward_call()` in `reststroke.calls.forwards`), so an emptied accepted call goes back to pending and can no longer be accepted.

## Show the decision counts

With `RESTSTROKE_DECISION_COUNTS` set to `True`, the managers of a team see how many calls each member accepted and refused over a period; this is data about employees, so tell the staff first and keep the setting off until then ([Settings](../reference/settings.md#reststroke_decision_counts)).

## Find the data of a user or a record

- For a user: each field of the table that refers to a user, `Agent.requesters` and `TeamManager.person`.
- For a record: the calls whose arguments name it.

## Give less

A read tool returns only the fields that its requester needs. Data that a tool does not return cannot reach the agent or the AI provider.

## Sources

[GDPR, article 17](https://gdpr-info.eu/art-17-gdpr/) (erasure) and [GDPR, article 5](https://gdpr-info.eu/art-5-gdpr/) (principles, including data minimization).
