# Personal data and retention

reststroke keeps personal data in its database, and the host is the data controller. This page gives what goes and how, what leaves, the tasks of the controller and where the data is. It also tells how to empty, remove or erase the data.

## What goes, and how

Two commands and one change of your own remove personal data. reststroke runs none of them by itself.

| What | Command | Setting | What remains |
|---|---|---|---|
| The content of a call: the arguments, the message of the {term}`requester`, the {term}`justification`, the {term}`quoted text`, the details of a refusal | `empty_content` | [`RESTSTROKE_CONTENT_RETENTION_DAYS`](../reference/settings.md#reststroke_content_retention_days) | The proof, and a mark that the content was emptied. Only a final call is emptied (refused, expired, or forwarded with an outcome), [with one exception](#the-calls-that-keep-their-content). |
| The call with its proof: who asked, who decided, when, the status, the {term}`reason code`, the {term}`fingerprint` | `purge_audit` | [`RESTSTROKE_AUDIT_RETENTION_DAYS`](../reference/settings.md#reststroke_audit_retention_days) | Nothing of the call, its audit entries and its decisions, also for an accepted call never sent. A pending call, and a forwarded call with no outcome, stay. The session reference stays. |
| The row of the user | None: you change your own user model | None | Anonymize: the name, the email and the other personal fields go, the records stay. Deactivate: nothing is erased. Delete: only once no record cites the user. |

Each row has its task in [The tasks of the data controller](#the-tasks-of-the-data-controller), and its steps in [Empty the content fields](#empty-the-content-fields), [Remove the old audit records](#remove-the-old-audit-records) and [Erase a user](#erase-a-user). The table [Where the data is](#where-the-data-is) also lists the data outside a call.

## What leaves

This table gives who gets data of a call, and what they never get.

| To | What it gets | What stays out |
|---|---|---|
| The {term}`tool server` | The arguments of an accepted call. In the `_meta` of the call, the requester and the {term}`stable identifier`. | The message of the requester, the justification and the quoted text. |
| The {term}`agent program`, and its AI provider | The reason code of a refusal, in the next prompt. The result of a tool, which reststroke never stores: a call keeps only an outcome code. | The details of a refusal. |
| The logs, [the line of each transition](../reference/public-api.md#the-line-of-each-transition) | The call number, the stable identifier, the statuses, the reason code, the rule and its version, and the user id of the person who acted. | The name of a person, and any content. Other log lines can hold more, such as an error report of Django: [Other paths of content](host-advice.md#other-paths-of-content). |

Nothing goes to the maintainers of reststroke.

## The tasks of the data controller

A controller of the data does these tasks:

| Task | How | Section |
|---|---|---|
| Choose how long the content of a finished call stays. | Set [`RESTSTROKE_CONTENT_RETENTION_DAYS`](../reference/settings.md#reststroke_content_retention_days). | [Empty the content fields](#empty-the-content-fields) |
| Choose how long the audit keeps its records. | Set [`RESTSTROKE_AUDIT_RETENTION_DAYS`](../reference/settings.md#reststroke_audit_retention_days). | [Remove the old audit records](#remove-the-old-audit-records) |
| Empty the content of the old calls. | Run `empty_content` on a schedule. | [Empty the content fields](#empty-the-content-fields) |
| Remove the old audit records. | Run `purge_audit` on a schedule. | [Remove the old audit records](#remove-the-old-audit-records) |
| Erase a user on request. | Anonymize the user row. | [Erase a user](#erase-a-user) |

reststroke runs neither command by itself. [Run the scheduled jobs](scheduled-jobs.md) gives the cron lines of both.

## Where the data is

Most readers in the column "Who reads it" fall in four groups: the persons who decide the call, its requester, the admin users and the audit readers. The requester reads the call in the inbox, at any {term}`sensitivity level`. An admin user may view the admin; an audit reader has the permission `reststroke.view_auditentry`. [Personal data](../adr/003-reststroke-storage.md#personal-data) in ADR-003 gives the decision behind this table.

| Field | Origin | Who reads it | Leaves? | Erase |
|---|---|---|---|---|
| `Call.requester` | the gate, from the AI tool | persons who decide, the requester, admin users, the {term}`tool server`, and the gate in the later answer of an accepted call | Yes. The gate sends it to the tool server in the `_meta` of the call ([step 11 of "Run the gate and add an agent"](gate-and-agent.md#11-what-each-tool-server-gets)). | Anonymize the user. |
| `AuditEntry.requester` | reststroke, copied from the call when the entry is added | admin users, audit readers | No. | Anonymize the user. The audit keeps the link to prove who requested. |
| `Call.arguments` | the agent; can name any person | persons who decide, the requester, admin users, the tool server, and the gate in the later answer of an accepted call | Yes. The arguments of an accepted call go to the tool. | Empty it. |
| `Call.requester_message` | the agent, in the name of the requester | persons who decide, the requester, admin users | No. | Empty it. |
| `Call.justification`, `Call.evidence` | the agent | persons who decide, admin users | No. | Empty them. |
| `Decision.reason` | the person who refused (the details of the refusal) | persons who may decide the call at its sensitivity level, admin users who may view the calls, the requester (in the inbox). Another person who may decide calls to the tool does not read it ([Who reads what](../explanation/security-model.md#sensitivity-level)). | No. The agent gets only the code of the refusal. | Empty it. |
| `Call.origin_reference`, `AuditEntry.origin_reference`, `AgentSession.reference` | the gate; they link to a conversation | admin users, audit readers | No. | The audit keeps them. |
| `Agent.requesters` | an administrator, in the admin of the agent | admin users | No. | Remove the user from the list, or anonymize the user. |
| `TeamManager.person` | an administrator, in the admin of the team managers | admin users | No. | Remove the manager, or anonymize the user. The records of the namings keep the person after the removal: see the next row. |
| `TeamManagerEntry.person`, `TeamManagerEntry.actor` | reststroke, when a person is named manager of a team or removed | admin users, audit readers | No. | Anonymize the user. The audit keeps these links to prove who named or removed a manager, also after the removal. |
| `NotificationChoice.person`, `NotificationChoice.every_event`, `NotificationChoice.events` | the person, a manager of their team or an active superuser, in the inbox or the admin | the person, the managers of their teams, active superusers, and a receiver of the host through `reststroke.signals.persons_wanting()` | No. | Remove the user: the row goes with them (`CASCADE`), and no record cites it. |
| `Rule.person` | reststroke, when a personal rule is made for a requester | admin users, and the person in the tab "My rules" of the inbox | No. | Anonymize the user. The rule keeps covering that row. |
| `WaitingRuleText.value`, `WaitingRuleText.texts`, `RuleVersion.value`, `RuleVersion.texts` | the person who writes the rule, in the admin; the text can name a person, for example a rule on one address | admin users, audit readers, for `RuleVersion` only: a person who may decide a call and reads the stored condition of a rule on trial that would have refused it ("Noted by reststroke"), and the persons who decide the tool or write its rules, through the page of a rule on trial and its line on the page of the tool | No. | A waiting text: change it, or remove the rule. A version: not erasable on request, only `purge_audit` deletes it ([Remove the old audit records](#remove-the-old-audit-records)). |
| `WaitingRuleText.author` | reststroke, when a person writes the text of a rule | admin users | No. | Anonymize the user. The version that the activation makes keeps the author. |
| `Decision.decided_by` | reststroke, when a person decides | persons who may decide calls to the tool, the requester, admin users, and the readers of [the decision counts](#show-the-decision-counts) | No. | Anonymize the user. The audit keeps the link to prove who decided. |
| `AuditEntry.actor`, `RuleActivation.actor`, `RuleActivation.author`, `RuleRemoval.actor`, `RuleVersion.author`, `ToolReview.actor`, `ToolMarkEntry.actor`, `ToolApprovalsEntry.actor`, `ToolMainArgumentEntry.actor`, `DecisionRightEntry.actor`, `AgentStateEntry.actor`, `GroupMembershipEntry.actor`, `PersonStatusEntry.actor` | reststroke, when a person acts | admin users, audit readers | No. | Anonymize the user. The audit keeps these links to prove who acted. |
| `AuditEntry.person`, `GroupMembershipEntry.person`, `PersonStatusEntry.person`, `RuleRemoval.person` | reststroke: the person whom the step is about, such as the person added to a group | admin users, audit readers | No. | Anonymize the user. The audit keeps these links to prove whom each step was about. |

The agent gets only the code of a refusal ([The codes that the agent gets](../reference/gate-interface.md#the-codes-that-the-agent-gets)). The tool server of a call gets its arguments, `Call.requester` and the stable identifier `Call.stable_id`, and no other field of the table. A read tool uses the requester to return what this requester can see.

The later answer of an accepted call gives the gate the arguments and the requester, because the gate keeps no copy of a waiting call. No other answer gives the arguments. The gate sends the arguments to the tool only when they match the {term}`handle` of the call ([The handle of the gate](../adr/004-gate-interface.md#the-handle-of-the-gate) in ADR-004).

The `_meta` values of the agent do not reach the tool, so the requester message, the justification, the quoted text and the references stay out of it. `Tool` holds no personal data.

The [line of each transition](../reference/public-api.md#the-line-of-each-transition) holds the user id of the person who acted, never a name or a content. It goes where you [send the logs](send-the-logs.md), so set a retention there too.

## Erase a user

1. Anonymize the user row: the name, the email and the other personal fields of your user model. Deactivating the user erases nothing.
2. Write down the ground on which you keep the records that cite the user: [GDPR, article 17(3)](https://gdpr-info.eu/art-17-gdpr/) or [article 21(1)](https://gdpr-info.eu/art-21-gdpr/). You keep them only on such a ground.
3. Set how long you keep these records, and schedule the command `purge_audit`. It removes the records older than that duration ([Remove the old audit records](#remove-the-old-audit-records)).
4. Optional: after a {term}`purge`, delete a user whom no record cites any more.

An anonymized row is still personal data as long as you can link it to the person ([GDPR, recital 26](https://gdpr-info.eu/recitals/no-26/)). Hence steps 2 and 3.

reststroke does not delete a user: the audit keeps its proof. Each foreign key to the user model is `PROTECT`, except `TeamManager.person` and `NotificationChoice.person`. So each user field of the table [Where the data is](#where-the-data-is) is a protected key, except those two and `Agent.requesters`. That one is a list: a delete of the user takes the user out of it.

A naming of a manager goes with its person only when no record cites the person.

## Empty the content fields

The content fields are `Call.arguments`, `Call.requester_message`, `Call.justification`, `Call.evidence` and the details that a person wrote in `Decision.reason`. The code of a refusal is not content and stays, for a person (`Decision.reason_code`) and for a rule (`refused_by_rule`). No status, constraint or audit entry depends on them ([The content fields can be emptied](../adr/003-reststroke-storage.md#the-content-fields-can-be-emptied) in ADR-003).

The command `empty_content` empties them for the finished calls that are old enough.

1. Set how long the content stays, in whole days, in the setting [`RESTSTROKE_CONTENT_RETENTION_DAYS`](../reference/settings.md#reststroke_content_retention_days). It has no default, and the settings page gives the values that a run refuses.
2. Run the command on a schedule. It takes no argument, and [Which jobs to run](scheduled-jobs.md#which-jobs-to-run) gives its advised frequency.

   ```sh
   python manage.py empty_content
   ```

### What a run empties

The cut is the one of `purge_audit`: midnight (`TIME_ZONE`) that many days before the current day. A call is emptied when all of these hold:

- it is final: refused, expired, or forwarded with an outcome (`Call.outcome` is not empty);
- its last audit entry is from before the cut;
- its {term}`deadline`, if it has one, is not after the current time. Until the deadline, the gate still reads the code of a refusal, and `purge_audit` has the same rule.

For each such call, the command:

- sets the arguments to null;
- empties the three texts, and the details that a person wrote in each decision of the call. Each refusal keeps its code;
- sets `Call.content_emptied_at`.

The admin, the decision page and the page of the requester then say that the content was emptied. So nobody reads an empty field as a call sent with no arguments. The command deletes no audit entry: the {term}`origin reference`, who requested the call, who accepted or refused it, and when stay.

A run writes one line:

```text
Emptied content: call: <n>, decision: <n>
```

A run that fails writes the counts of the batches that committed, and the next run goes on.

### The calls that keep their content

A refused call keeps its content while its session has a pending call to the same server and tool. The reason: the decision page of that pending call shows the earlier refusals of its session, server and tool, with their details for a person who may open those calls.

This rule protects only at the time of the run. A call that comes later in the same session, or during a run, shows the earlier refusals with their reasons and no details.

A pending or accepted call keeps its content, because:

- A decision computes the fingerprint again from the content (`reststroke.calls.decisions.decide()`), so an emptied pending call can no longer be accepted.
- The forward computes it again too (`forward_call()` in `reststroke.calls.forwards`), so an emptied accepted call goes back to pending and can no longer be accepted.

An emptied call also counts as a call that lacks its arguments (`requirements_now()` reads `call.arguments or {}`). So an "ask" rule on an argument covers it, when the rule has a {term}`sensitivity level` or a {term}`number of approvals` above 1. A person whose right is below that level can no longer open its page, unless they are its requester. The page to decide shows that number of approvals.

## Remove the old audit records

The audit keeps each record until the host removes it: reststroke never removes one by itself. The command `purge_audit` removes the records older than a retention that you choose.

1. Set the retention of the audit, in whole days, in the setting [`RESTSTROKE_AUDIT_RETENTION_DAYS`](../reference/settings.md#reststroke_audit_retention_days). It has no default, and the settings page gives the values that a run refuses.
2. Run the command on a schedule. It takes no argument. [Which jobs to run](scheduled-jobs.md#which-jobs-to-run) gives its advised frequency, and [Quick start with cron](scheduled-jobs.md#quick-start-with-cron) its cron line.

   ```sh
   python manage.py purge_audit
   ```

A host may connect its app with a [database role that cannot change the audit](audit-database-role.md). It then runs the command with the migration role, because the database refuses it to the app role.

### What a run removes

The cut is midnight (`TIME_ZONE`) that many days before the current day. So a run never removes a record of the current day: the daily limit and the {term}`daily budget` of the rules count those. A record from before the cut goes, with these exceptions:

- A call goes, with its audit entries and its decisions, when all of these hold:
  - it is final: accepted and never sent, refused, expired, or forwarded with an outcome;
  - its last audit entry is from before the cut;
  - its {term}`deadline`, if it has one, is not after the current time. Until the deadline, the gate still gives the agent the code of a refusal.
- These calls stay, with all their entries and decisions:
  - a pending call;
  - a call whose deadline is after the run;
  - a forwarded call with no outcome;
  - a call with an entry at the cut or later.
- These versions of a rule stay, also when older than the cut:
  - the version in force of each rule;
  - each version replaced after the cut;
  - each version that a kept record cites.

  A version that only a removed call cited goes in the same run.
- The last review of each tool stays.
- A run of a scheduled job that started before the cut goes ([The history of the runs](scheduled-jobs.md#the-history-of-the-runs)). The last successful run of each job stays, because the late warning reads it.

A run writes one line, with the number removed for each model: a Django model name, in the order of the run.

```text
Removed records: auditentry: <a>, decision: <b>, call: <c>, toolmarkentry: <n>, toolapprovalsentry: <n>, toolmainargumententry: <n>, ruleactivation: <n>, ruleremoval: <n>, decisionrightentry: <n>, groupmembershipentry: <n>, personstatusentry: <n>, teammanagerentry: <n>, agentstateentry: <n>, toolreview: <n>, ruleversion: <n>, scheduledjobrun: <n>
```

A run removes the rows in batches of 500, one transaction for each batch. A run that fails writes the counts of the batches that committed only, and the next run goes on where it stopped. Two runs at the same time end with no error and remove each row once.

### After a purge

What the persons who use the inbox see:

- The pages no longer show or count a removed call. Examples are the earlier refusals of a session and the decision counts of a team. Choose the setting with this in mind.
- A {term}`person who decides` a call that a run removed gets the page "not found", as for a call that does not exist. So does its requester.

An agent that sends again an accepted call that the run removed gets `unknown_call`.

Limits:

- A read of a call in the milliseconds when a run removes it can give a server error. The GET answer of the gate interface, and `refusal_of()` in `calls/arrivals.py`, read the call in more than one query. The next read answers as for an unknown call.
- A call whose arrival read the rules before the cut and commits after a run can cite a removed version. Only the versions replaced after the cut stay, so it needs one arrival open from before the cut until the run.
- A removed call is no longer a precedent: a value that it alone had shows "no precedent" again on the page of a later call ([Noted by reststroke](decide-calls-in-the-inbox.md#2-read-the-call)). The command `empty_content` has the same effect for the calls that it empties.
- The content of the calls that stay is not touched. The command `empty_content` empties the content of finished calls and keeps the calls: see [Empty the content fields](#empty-the-content-fields).

## Show the decision counts

With [`RESTSTROKE_DECISION_COUNTS`](../reference/settings.md#reststroke_decision_counts) set to `True`, the managers of a team see how many calls each member accepted and refused over a period. This is data about employees: tell the staff first, and keep the setting off until then.

A {term}`team manager` also sets the {term}`notification choices <notification choice>` of the members, whatever this setting says.

## Find the data of a user or a record

- For a user: each field of the table that refers to a user, `Agent.requesters`, `TeamManager.person` and `NotificationChoice.person` included. Also the values and texts of the rules, when a rule names the person (an address, for example).
- For a record: the calls whose arguments name it, and the values and texts of the rules, which can name a person.

## Give less

A read tool returns only the fields that its requester needs. Data that a tool does not return cannot reach the agent or the AI provider.

## Sources

[GDPR, article 17](https://gdpr-info.eu/art-17-gdpr/) (erasure) and [GDPR, article 5](https://gdpr-info.eu/art-5-gdpr/) (principles, including data minimization).
