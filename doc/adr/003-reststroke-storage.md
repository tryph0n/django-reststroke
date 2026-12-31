# ADR-003: reststroke stores each call, its decisions and an append-only audit

| Field | Value |
| --- | --- |
| Status | Accepted |
| Date | 2026-11-25 |
| The facts are on | The docstrings of {py:mod}`reststroke.models`, [Reason codes](../reference/reason-codes.md), [Personal data](../how-to/personal-data.md) and [Gate behaviour](../reference/gate-behaviour.md) |

In short:

- A call keeps the names of its tool, and [several decisions](#a-call-has-several-decisions), each by a {term}`rule` or a person.
- [One table](#five-statuses-checked-in-one-place) holds the changes of the five {term}`statuses <status of a call>`.
- The {term}`audit` [cites by reference](#the-audit-cites-by-reference) and holds no content.
- The values of a call are [fixed at its {term}`arrival`](#the-values-of-a-call-are-fixed-at-its-arrival), under a {term}`fingerprint` in a [canonical form](#the-fingerprint-uses-a-canonical-form).

## Context

reststroke gets a {term}`tool call` from an {term}`agent`, for a {term}`requester`, and answers "yes", "no" or "pending". Later a person decides, the call expires, or the {term}`gate` {term}`forwards <forward>` it.

The rows must stay readable and provable after the tool, the rule or the user changes. A {term}`host` must be able to empty their personal data. A change of a right or a group moves who may decide, so it needs its proof too.

## Decision

### The agents, tools and kinds of work are rows that a person writes

The host or an administrator writes `Agent`, `Tool` and `KindOfWork`. A tool is one row for each server and name pair. No route of the gate writes the declaration of the arguments, the mark {term}`"sends data out" <"may send data out">`, the {term}`kind <kind of work>`, the texts "what to check", the sentence "what it does" or the {term}`main argument`.

The arrival writes the call and its {term}`session`, one for each agent and reference.

Why:

- The gate knows a tool by its server and its name, so the pair is the natural key.
- reststroke does not trust what an agent or a {term}`tool server` sends.
- A kind gives no right, so the model permissions control it. A new tool never shows under a kind that no person chose.

### A call copies the names of its tool

`Call.server_name` and `Call.tool_name` are copied at the arrival. `Call.tool` is a foreign key with `SET_NULL`, and is empty for an unknown tool.

Why:

- A call outlives its tool: it stays readable and keeps the same fingerprint input.

### A call has several decisions

`Decision.call` is a foreign key, not a one-to-one field. An accepted call that the forward finds changed waits again, and gets a new decision ([The mismatch](../reference/gate-behaviour.md#the-mismatch-the-call-waits-again)).

Why:

- A one-to-one decision would force a change of the old one. Several rows keep the history, and the audit has an entry for each.

### A rule or a person decides, not both and not neither

The check constraint `reststroke_decision_by_rule_or_person` allows `rule` with no `decided_by`, or `decided_by` with no `rule`. A call refused at entry gets no decision. The check constraint `reststroke_decision_code_of_a_person` allows a `reason_code` only on a refusal by a person, because a rule writes its own code in `reason`.

Why:

- The database refuses a decision with no author or with two, whatever the code path.

### Five statuses, checked in one place

`CALL_TRANSITIONS`, in `reststroke.statuses`, holds the allowed changes:

| From | To |
| --- | --- |
| a new call | `pending`, `accepted`, `refused` |
| `pending` | `accepted`, `refused`, `expired` |
| `accepted` | `forwarded`, `pending`, `refused` |
| `forwarded`, `refused`, `expired` | none: they are final |

`save()` checks each change against the stored status. The bulk operations skip the check, and it takes no lock. The {term}`outcome` that the gate reports is a field, `Call.outcome`, not a status.

Why:

- In one place, the table stops each code path from writing a change that it does not allow.

### The audit cites by reference

Each change of a status writes an audit entry, in the same transaction. The entry cites the call and the users by `PROTECT` keys, with the old and new status, the {term}`reason code` and the fingerprint. It copies the requester, the {term}`origin reference` and the class of the call, and no content.

Only the command `purge_audit` removes entries ([Remove the old audit records](../how-to/personal-data.md#remove-the-old-audit-records)).

Why:

- A status alone does not prove what happened: the entry keeps who acted, on which fingerprint.
- Emptying a call does not touch the entry, and its copies still say who requested.
- `PROTECT` stops a delete from removing the proof. A right can change later, so an entry also keeps what gave it ([The facts that an audit entry keeps](../reference/reason-codes.md#the-facts-that-an-audit-entry-keeps)).

### A change that cites no call has its own append-only record

| Record | What it keeps |
| --- | --- |
| `ToolMarkEntry` | The mark "sends data out" of a tool |
| `ToolApprovalsEntry` | The {term}`number of approvals` of a tool |
| `ToolMainArgumentEntry` | The main argument that the check of a tool uses, and whether it is a `target` |
| `ToolReview` | The definition of a tool that a person reviewed |
| `DecisionRightEntry` | A {term}`right to decide` granted or removed |
| `AgentStateEntry` | A stop or a restart of an agent |
| `GroupMembershipEntry` | A person added to a group or removed |
| `PersonStatusEntry` | The {term}`superuser` or active flag of a person |
| `TeamManagerEntry` | A {term}`team manager` named or removed |
| `RuleActivation` | The activation of a {term}`waiting text` |
| `RuleRemoval` | The removal of a rule |

Each record holds its time and its actor, and is {term}`append-only`. It cites a user by a `PROTECT` key. A record that cites a tool, an agent or a group copies its name, so it stays readable after a delete.

The path of the admin or the {term}`inbox`, the `save()` of a model or a receiver of a Django signal writes each record. A write that skips them writes none, such as `QuerySet.update()`, `bulk_create()`, raw SQL or a data migration. Four kinds of record are written only by the admin or the inbox, not by a `save()` in code: the mark, the number of approvals and the main argument of a tool, and the stop or restart of an agent.

Why:

- An `AuditEntry` needs a call, and these changes cite none.
- Each change moves who may decide a call or what a rule lets through.

### Each text in force is a version

Only the activation writes the {term}`text in force` of a rule: it adds a `RuleVersion` with the next number. A version is append-only and cites its rule by the pk as text, as the audit does. An entry, a decision and an activation cite their version.

Why:

- A version stays when a writer deletes the rule, so the audit still shows the text that decided.
- A rule stays cited by its pk, so the {term}`daily budget` counts the acceptances of all its versions.
- A waiting text decides no call, so it is not a version.

### The content fields can be emptied

`Call.arguments`, `Call.requester_message`, `Call.justification`, `Call.evidence` and `Decision.reason` accept their empty value. The command `empty_content` empties them on old finished calls, and sets `Call.content_emptied_at` ([Empty the content fields](../how-to/personal-data.md#empty-the-content-fields)). The code of a refusal by a person, `Decision.reason_code`, is not content and stays.

Why:

- They hold personal data, and no status, constraint or audit entry depends on them.
- The mark tells an emptied call from a call sent with nothing.

### The values of a call are fixed at its arrival

The arrival sets `Call.requester_proof`, `Call.stable_id`, `Call.rights_class`, `Call.kind`, `Call.target_versions`, `Call.level`, `Call.approvals_needed` and their sources, and nothing changes them. It also sets `Call.fingerprint`, which never changes, and the {term}`deadline` of a call that waits.

An argument with U+0000 or a surrogate code point refuses the call, whatever the declaration. The call is stored with a visible mark in place of each ({py:mod}`reststroke.utils.text`).

Why:

- A fixed kind keeps a call in its group while a person reads it.
- The fingerprint does not cover the fixed values: a new input would change the fingerprint of each stored call.
- PostgreSQL cannot store these characters, and the marks show the reader where each one was.

### The fingerprint uses a canonical form

`Call.fingerprint` is the SHA-256 of what a person reads: the server, the tool, the arguments, the requester, the three texts and the deadline. The form has sorted keys, decimals as strings and dates in ISO 8601 UTC (`reststroke.utils.fingerprint`). An acceptance keeps the fingerprint that it accepted, and each audit entry after the arrival keeps the fingerprint of its step.

Why:

- PostgreSQL `jsonb` keeps neither the order of the keys nor the spelling of the numbers: `1e16` comes back as an integer, `-0.0` as `0.0`.
- After a read-back, the same fingerprint means that the gate forwards what the person accepted.
- The {term}`handle` of the gate uses the same form ([The check of the content](../reference/gate-behaviour.md#the-check-of-the-content)).

### A model change adds a migration

Just before 0.1.0, one initial migration replaced all the migrations of reststroke: `0001_first_stable_schema.py`. From 0.1.0 on, each model change adds a migration.

Why:

- The pre-releases promised no stable schema, and no host besides the demo is known. A database made before 0.1.0 is made again.
- Django records each applied migration by name, so the file has a new name: a reused one would count as applied.

## Options not chosen

| Option | Why not |
| --- | --- |
| The `LogEntry` of Django for the records | Its user key cascades, so a delete of the user removes the proof. |
| The row number as the identifier that a tool keeps | A restore gives the row numbers again, so a tool would drop a new call. |
| The values of the {term}`targets <target record>` in `Call.target_versions` | They can name a person, and this copy would stay after `empty_content`. |

## Consequences

- A call cannot be deleted while a decision or an entry cites it, except by the {term}`purge`. A user that a call, a decision, an audit entry or a record cites cannot be deleted: see [Erase a user](../how-to/personal-data.md#erase-a-user).
- A code that changes a status uses `save()` on a locked row, or a conditional update.
- The mark "sends data out" is read before the arrival transaction, like the rules. So a call that a rule accepted before the mark was set is still forwarded once.

### Personal data

The table [Where the data is](../how-to/personal-data.md#where-the-data-is) gives each personal field, its readers and how to erase it. The audit holds no name and no email of a user.

A call stores no result of a tool and no error trace, only an outcome code (`Call.outcome`). Of a refusal, the agent gets only a code, never the text that a person wrote ([The codes that the agent gets](004-gate-interface.md#the-codes-that-the-agent-gets)).

## Evidence

:::{dropdown} The code and the tests
- Code: `src/reststroke/models/`, `src/reststroke/statuses.py`, `src/reststroke/utils/fingerprint.py`, `src/reststroke/utils/text.py`, `src/reststroke/utils/declaration.py`, `src/reststroke/utils/characters.py`, the folder `src/reststroke/migrations/`.
- Tests: `tests/test_statuses.py` (the changes that `save()` refuses and allows) and `tests/test_storage.py` (rows made with the ORM, a call read back, the content emptied, the fields of `AuditEntry`, the decision constraint). `tests/test_admin.py` (a call whose tool is removed stays readable). `tests/test_fingerprint.py` (the canonical form). `tests/test_arrival.py` (a text that PostgreSQL cannot store refuses the call and gets its marks). `tests/test_text_arguments.py` and `tests/test_tool_declaration.py` (the declaration). `tests/test_content_emptying.py` (the emptied fields). `tests/test_call_stable_id.py` and `tests/test_call_kind.py` (the values fixed at arrival). `tests/test_tool_mark.py`, `tests/test_tool_approvals_admin.py`, `tests/test_tool_main_argument_entry.py`, `tests/test_tool_review_admin.py`, `tests/test_decision_right_entries.py`, `tests/test_agent_state_entries.py`, `tests/test_group_membership_entries.py`, `tests/test_person_status_entries.py`, `tests/test_team_manager_entries.py`, `tests/test_audit_protection.py`, `tests/test_rule_removals.py` and `tests/test_rule_removal_races.py` (the records of the changes that cite no call). `tests/test_rule_versions.py`, `tests/test_rule_dates.py` and `tests/test_rule_observation.py` (the versions of a rule). `tests/gate/` (what the tool gets: `test_the_tool_gets_the_exact_call`, `test_after_an_acceptance_the_come_back_forwards_the_exact_call` and `test_the_tool_server_gets_the_requester_the_identifier_and_the_keys_of_the_link_only`).
:::
