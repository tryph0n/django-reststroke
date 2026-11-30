# ADR-003: Storage of agents, tools, calls, decisions and audit

- **Status:** accepted
- **Date:** 2026-11-25
- **Issue:** #14 (T1.3, storage)

## Context

The crossroads gets a tool call from an agent, for a requester. It answers "yes", "no" or "pending" (#18). Later a person decides, the call expires, or the gate forwards it. The rows that keep this must stay readable and provable after the tool, the rule or the user changes. They hold personal data, so a later ticket must be able to empty them (#83).

The schema is in `src/reststroke/models.py`, the statuses in `src/reststroke/statuses.py`. This ADR gives the reason for each choice, with the issue that sets it.

## Decision

- **Agents and tools are rows.** `Agent` has a unique `name`. A tool is one `(server, name)` pair (constraint `reststroke_one_tool_per_server_and_name`). `Tool.arguments` is a JSON declaration of the arguments: each name maps to `{"type": ..., "required": ...}` (types `string`, `integer`, `number`, `boolean`, `object`, `array`, `any`; `required` is true by default), and an empty declaration is a tool with no argument (#177). A call that does not match is refused at entry: status `refused`, no `Decision` (a decision needs a rule or a person), and an audit entry whose `reason_code` is `missing_argument`, `unexpected_argument`, `wrong_type`, `unknown_type`, `text_too_long`, `character_not_allowed`, `unstorable_character`, `arguments_too_deep` (#203, arguments nested more than 100 levels; the call is stored with empty arguments), `target_not_visible`, `target_not_found`, `target_not_declared` (#181; the gate gets `target_not_visible` for the last three) or `daily_limit_reached` (#124, a requester above the daily limit of calls above their rights, set by `RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`; see ADR-004); `unknown_type` is for a broken declaration (not a mapping, an entry that is not a mapping, an unknown type name, a `max_length` that is not a non-negative integer, an `allow_control`, `allow_format` or `allow_bidi` flag that is present and is not a boolean, or a `target` flag that is not a boolean or that is on an argument that is not a `string`), which refuses each call that sends the argument of the broken entry (a call that does not send an optional argument whose entry is broken is not refused for it). A `string`, `object`, `array` or `any` argument can declare `max_length`, `allow_control`, `allow_format` and `allow_bidi` (#178, #217): `text_too_long` and `character_not_allowed` refuse a text that breaks them. On an `object`, `array` or `any` argument, the keys apply to each text inside it, value or key, at any depth, and `max_length` limits each text, not the whole argument; a broken key gives `unknown_type`, as on a `string`. `allow_control` opens the control characters (`Cc`, the line break included) and U+2028 and U+2029, which show as line breaks; `allow_bidi` opens the bidirectional controls (U+061C, U+200E, U+200F, U+202A to U+202E, U+2066 to U+2069, such as U+202E); `allow_format` opens the other format characters: the `Cf` characters and the code points that Unicode lists as `Default_Ignorable_Code_Point`, assigned or not (such as U+200D, the Hangul fillers like U+3164, U+034F, U+17B4 and U+17B5, the variation selectors like U+FE0F, and the ranges reserved for future format characters like U+2065, U+FFF0 to U+FFF8 and U+E0000 to U+E0FFF), so an emoji with U+FE0F is refused unless the flag is true. The check follows a fixed list of Unicode 18.0 (`src/reststroke/utils/characters.py`), not the `unicodedata` of the host's Python, so the answer is the same on each supported Python; another unassigned code point passes, and a format character that a later Unicode version assigns outside the reserved ranges passes until the list follows that version. `unstorable_character` refuses a call with U+0000 or a surrogate code point in an argument name or in any text of an argument, whatever the declaration, because PostgreSQL cannot store them; the call is stored with a visible mark in place of each (U+2400 for U+0000, U+FFFD for a surrogate); when two keys of an object become the same after the marks, the marked one gets a suffix ` (2)`, ` (3)` and so on, so no value is lost. The message, justification and evidence get the same marks before the fingerprint and the save. A `string` argument can declare `target` (true when its value names a record): the requester must see that record, as the function of the host for the tool says (ADR-004, #181). `Tool.sends_data_out`, on by default, is the mark of #132: no "accept" rule applies to a marked tool.
- **A session is a row.** `AgentSession` is unique for `(agent, reference)`. The reference is the one that the gate passes. The model is not called `Session`, which Django sessions use.
- **A call copies the names of its tool.** `Call.tool_name` and `Call.server_name` are copied when the call arrives. `Call.tool` is a foreign key with `SET_NULL`: a call whose tool is removed stays readable (#25) and keeps the same fingerprint input (#30).
- **A call has several decisions.** `Decision.call` is a foreign key, not a one-to-one field. After a change, an accepted call goes back to waiting and gets a new decision (#32).
- **A rule or a person decides, not both and not neither.** The check constraint `reststroke_decision_by_rule_or_person` allows `rule` with no `decided_by`, or `decided_by` with no `rule`.
- **Five statuses.** `pending`, `accepted`, `forwarded`, `refused`, `expired`. The changes are in `CALL_TRANSITIONS`:

  | From | To | Source |
  |---|---|---|
  | new call | pending, accepted, refused | a rule answers at once (#18); refused at entry (#28) |
  | pending | accepted, refused, expired | a person decides (#18); expiry (#39) |
  | accepted | forwarded, pending, refused | passes the gate once, or waits again after a change (#32); a right is gone, the tool was removed or its declaration changed before the gate forwards (#39, #184) |
  | forwarded, refused, expired | none | final states (#83) |

  `save()` checks each change against the status stored in the database. The bulk operations (`QuerySet.update`, `bulk_create`, `bulk_update`) skip it. The check does not lock the row. The outcome that the gate reports is a field, not a status: `Call.outcome` is empty, then `succeeded` or `failed` as the gate reports it, or `unknown` when no report comes within the delay; it is set once (#39, #185, ADR-004).
- **The audit cites by reference.** `AuditEntry` holds the call, the actor, the rule, the old and new status, a reason code and a fingerprint. It copies no content field and no free text. Its foreign keys use `PROTECT`, so the entries stay when a call or a user is deleted (#47, #14, #44).
- **The mark has its own entries.** `ToolMarkEntry` (#132) is append-only by contract, like `AuditEntry`. It holds the time, the tool (`SET_NULL`, with the copied `server_name` and `tool_name`), the actor (`PROTECT`) and the new value of the mark. It is not an `AuditEntry`, because that model needs a call and a change of the mark cites none. The `LogEntry` of Django is not used: its user key cascades, which breaks #47.
- **The reviews of a tool have their own records.** `ToolReview` (#188) is append-only by contract. It holds the time, the tool (`SET_NULL`, with the copied `server_name` and `tool_name`), the person who reviewed (`PROTECT`), the fingerprint of the definition and a copy of the definition that the person saw, so the next review can show what changed. It is not an `AuditEntry`, because it cites no call.
- **The activations of the rules have their own entries.** `RuleActivation` (#133) is append-only by contract. It holds the time, the rule (its pk as text, as the audit entries), the person who activated it, the author of the text, and whether a superuser activated alone. It is not an `AuditEntry`, because it cites no call. It cites the version that it activated (`rule_version`, #192) and copies no rule text. A rule has a text in force and a waiting text; only the activation writes the text in force (#133).
- **Each text in force is a version.** `RuleVersion` (#192) is append-only by contract, like `AuditEntry`. `activate_rule()` adds one at each activation, in the transaction that writes the text in force: the number (`Rule.version` plus one), the effect, the argument, the value, the daily budget, the time and the author of the text (`PROTECT`). It cites its rule by the pk as text, with no foreign key, as the audit entries do, so it stays when a writer deletes the rule. `AuditEntry.rule_version`, `Decision.rule_version` and `RuleActivation.rule_version` hold the version that decided or that was activated, and are empty when none is known (an entry written before the versions, or a rule whose text in force was written outside an activation). The `rule` citation stays the pk of the rule, so the daily budget (it counts the acceptances of all the versions of a rule) and the link from a call to its rule find the rule as before. A waiting text is not a version: it decides no call. The migration gives version 1 to each rule that has a text in force, with the author named by its last activation record, and leaves the earlier citations with no version because the earlier texts were not kept.
- **The content fields can be emptied.** `Call.arguments` (null), `requester_message`, `justification`, `evidence` and `Decision.reason` accept their empty value, so that T5.8 can empty them (#83). No status, constraint or audit entry depends on them.
- **Deadline and fingerprint are on the call.** `Call.deadline` is empty when the call waits for no decision. `Call.fingerprint` is the SHA-256 hex computed when the call arrives, and it covers the deadline (#30). The accepted fingerprint is stored with the decision (#32). Each audit entry keeps a fingerprint. A call that waits for a person gets its deadline at arrival: its arrival time plus `RESTSTROKE_DEADLINE_SECONDS`, one day when unset (#183, ADR-004). A call that a rule accepted and that the forward sends back to `pending` gets the same deadline then (its arrival time plus `RESTSTROKE_DEADLINE_SECONDS`), and its stored fingerprint does not change (#211, ADR-004).
- **The class of the call is set at arrival.** `Call.rights_class` is `within_rights` or `above_rights`, and it does not change. It is empty for a call refused before it is classed (#28).
- **The fingerprint uses a canonical form.** PostgreSQL `jsonb` does not keep the order of the keys or the spelling of the numbers (`1e16` comes back as an integer, `-0.0` as `0.0`). The fingerprint is computed from a canonical form: "sorted keys, decimals as strings, dates in ISO 8601 UTC" (#31).
- **The brick-mode fields are left out.** No run, turn, target, snapshot, agent state, usage, result, error trace, enqueue time, retry count, action, adapter, uuid or tool call id (listed as out of scope in #14). The agent keys and the disabled flag (#137), the rules (#129), the mark "sends data out" (#132), the activation of the rules (#133), the rights (#29), the gate outcome (`Call.outcome`, #185) and the "emptied" mark (#83) come with their own tickets.
- **A model change adds a migration.** Until 0.1.0, `0001_initial.py` is rewritten. After 0.1.0, each model change adds a migration (T5.2).

## Reasons

- A tool and its server are known to the gate by name, so the pair is the natural key. A call must outlive its tool, so it copies the two names and does not depend on the foreign key.
- A one-to-one decision would force a change of the old decision when a call goes back to waiting. Several rows keep the whole history, and the audit has an entry for each.
- With the constraint, the database refuses a decision with no author or with two. A person and a rule cannot share one decision.
- The transitions are in one place and `save()` checks them, so no code path writes a status that the table does not allow. A bulk write skips the check, so the code that decides a status uses `save()`, or locks the row first.
- A status machine alone does not prove what happened. The audit keeps the old and new status, the actor and the fingerprint, and holds no content, so emptying a call (#83) does not touch it. `PROTECT` stops a delete from removing the proof (#47).
- The fingerprint must be the same when a call is read back from the database. A form that depends on key order or number spelling would change after a save, so the person would accept one thing and the gate would forward another (#30, #31).

## Consequences

- A call cannot be deleted while it has a decision or an audit entry, and a user cannot be deleted while a call, a decision or an entry cites them. Removing a person is a task for T2.9.3 (#47), not a cascade.
- A decision that changes a status uses `save()` on a locked row, or a conditional update. A `QuerySet.update` of a status is not checked.
- After 0.1.0, a schema change needs a new migration.
- A change of the mark "sends data out" outside the admin (code, shell, seed) writes no `ToolMarkEntry`. The mark is read before the arrival transaction, like the rules (ADR-004), so a call that a rule accepted before the mark was set is still forwarded once (#132).
- The code that computes the fingerprint (#31) and the code that writes the audit entries are not in this ticket. The tables only store them.

### Personal data

| Field | Origin | Who reads it |
|---|---|---|
| `Call.requester` | the gate, from the AI tool (#18) | persons who decide, admin users, audit readers, and each tool of the host that the gate calls (read and write tools), which gets it from the gate with the forward (#182) |
| `Call.requester_message` | the requester | persons who decide, admin users |
| `Call.arguments`, `Call.justification`, `Call.evidence` | the agent; the arguments can name any person | persons who decide, admin users |
| `Call.origin_reference`, `AgentSession.reference` | the gate; they link to a conversation in the AI tool | admin users, audit readers |
| `Decision.decided_by`, `AuditEntry.actor` | reststroke, at the decision or the change | admin users, audit readers |
| `Rule.proposed_by` | reststroke, at a change in the admin | admin users |
| `RuleActivation.actor`, `RuleActivation.author` | reststroke, at the activation | admin users, audit readers |
| `RuleVersion.author` | reststroke, at the activation of the text (#192) | admin users, audit readers |
| `ToolReview.actor` | reststroke, at the review of a tool (#188) | admin users, audit readers |
| `ToolMarkEntry.actor` | reststroke, at the change of the mark "sends data out" (#132) | admin users, audit readers |
| `Decision.reason` | the person who refused; it goes back to the agent with "no" (#18) | persons who decide, admin users, the agent |

The readers are the persons who decide (#24, #29), the users who may view the admin (#25) and the audit readers (#43). The agent gets only the refusal reason. Each tool of the host that the gate calls (read and write tools, #182) learns `Call.requester` only; a read tool uses it to return what this requester can see. `Agent` and `Tool` hold no personal data.

## Evidence

- Schema and checks: `src/reststroke/models.py`, `src/reststroke/statuses.py`, `src/reststroke/migrations/0001_initial.py`.
- Tests: `tests/test_statuses.py` (the changes that `save()` refuses and allows) and `tests/test_storage.py` (rows made with the ORM, a call read back, the content emptied, the fields of `AuditEntry`, the decision constraint, the `SET_NULL` of a removed tool). `tests/test_tool_mark.py` (the mark in the admin and its entries, #132). `tests/test_tool_review_admin.py` (the review of a tool in the admin and its records, #188).  `tests/test_rule_versions.py` (the versions of a rule, the citation of a version, the budget and the link with versions, #192).
- Issues: #14, #18, #24, #25, #28, #29, #30, #31, #32, #39, #43, #44, #47, #83, #132, #133, #184, #185, #188, #192.
