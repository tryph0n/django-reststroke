# Reason codes

A reason code is a short, stable word that says why a call got its {term}`status <status of a call>`, such as `deadline_passed`. reststroke stores it in the {term}`audit entry` of the step (`AuditEntry.reason_code`, empty when the step has no reason), except `refused_by_rule` and `refused_by_person`, which no entry holds, and the four codes of a person who refuses, which the decision keeps (`Decision.reason_code`). The admin, the {term}`inbox` and the history of a tool show its label, and the stored code is the same in each language.

A code with no label shows as itself, so a code that a {term}`host` or a later change stores never breaks a page. Each table gives the code, its label and its constant. The tables of the codes of a call also give what the {term}`agent` gets; the codes of the other tables never reach it.

:::{note}
A reason code is not an error, and it has no HTTP status. A code that reaches the agent is the `reason` of the answer "no". The errors of the {term}`gate` interface, each with its HTTP status, are in [Errors](gate-interface.md#errors).
:::

The column "The agent gets" gives that `reason` for a call that the code refused or expired. "Nothing" means that the code refuses no call, so no answer holds it. The rules behind each value are in [The codes that the agent gets](gate-interface.md#the-codes-that-the-agent-gets).

:::{dropdown} Where the codes and the labels are defined
The labels are the English texts of `REASON_LABELS` in `reststroke.pages.reasons`, which `reason_label()` reads. A change that adds a stored code adds its label there, with its French text in the catalog `src/reststroke/locale/fr/LC_MESSAGES/django.po`.

The pages of a call and the lists of the inbox show the reason that the agent got, not the stored code. For a refusal by a person, they also show the details that this person wrote, to a reader who may open the call. Two of these reasons have their own label there, in `page_reason()`: `target_not_visible` reads "The requester cannot see the target record", because the agent also gets it when the record does not exist, and `not_allowed` reads "Not allowed, see the audit".

Each constant is in the module of its table:

| Table | Module |
|---|---|
| A rule decides or observes a call | `reststroke.rules.evaluation` |
| A person decides a call | `reststroke.calls.decisions`, except `sign_in_way_not_allowed` (`reststroke.sign_in_ways`) and `deadline_passed` (`reststroke.utils.codes`, which the gate also imports) |
| The arguments of the call | `reststroke.utils.declaration`, except `arguments_too_deep` (`reststroke.calls.arrivals`) |
| The agent and the requester | `reststroke.calls.arrivals`, except `above_rights` and `agent_without_right` (`reststroke.rules.evaluation`), `agent_disabled` and `agent_key_ended` (`reststroke.utils.codes`), `agent_key_changed` and `requester_left_list` (`reststroke.statuses`) |
| The rights and the target records | `reststroke.rights` |
| The facts that an audit entry keeps | `reststroke.rights` |
| The outcome of a forwarded call | `reststroke.calls.outcomes` |
| The refusal of a review or an activation | `reststroke.tools.reviews` for `not_to_review`, `definition_unknown` and `definition_changed`, `reststroke.rules.activations` for the others |

The messages of the last table are `_REVIEW_MESSAGES` in `reststroke.admin.tools` and `_ACTIVATION_MESSAGES` in `reststroke.admin.rules`.
:::

## A rule decides or observes a call

The {term}`rules <rule>` write these codes at the {term}`arrival` of a call. The {term}`forward` also writes `tool_to_review` and `several_approvals`.

| Code | Label | The agent gets | Constant |
|---|---|---|---|
| `refused_by_rule` | Refused by a rule | The code | `REFUSED_BY_RULE` |
| `rule_evaluation_failed` | A rule could not compare its argument | Nothing: the call waits for a person | `RULE_EVALUATION_FAILED` |
| `sends_data_out` | The tool may send data out | Nothing: the call waits for a person | `SENDS_DATA_OUT` |
| `tool_to_review` | No person reviewed the current definition of the tool | The code when the forward refuses the call; nothing while the call waits for a person | `TOOL_TO_REVIEW` |
| `several_approvals` | The call needs the approval of several persons | The code when the forward refuses the call; nothing while the call waits for a person | `SEVERAL_APPROVALS` |
| `daily_budget_used_up` | The daily budget of a rule is used up | Nothing: the call waits for a person | `DAILY_BUDGET_USED_UP` |
| `observed_accept` | A rule on trial would have accepted the call | Nothing | `OBSERVED_ACCEPT` |
| `observed_accept_waits` | An "accept" rule on trial matched, but the call would have waited for a person | Nothing | `OBSERVED_ACCEPT_WAITS` |
| `observed_refuse` | A rule on trial would have refused the call | Nothing | `OBSERVED_REFUSE` |
| `observed_ask` | A rule on trial would have asked a person | Nothing | `OBSERVED_ASK` |
| `observed_failed` | A rule on trial could not compare its argument | Nothing | `OBSERVED_FAILED` |

A rule that refuses a call writes `refused_by_rule` as the reason of its decision, and the audit entry keeps an empty code.

The five `observed_` codes give the effect that a {term}`rule on trial` alone would have given. The call is decided as if the rule were not there. `observed_accept_waits` replaces `observed_accept` when the same "accept" rule, active, would leave the call to a person for one of these causes:

- the tool is a {term}`tool to review`;
- the tool is marked {term}`"may send data out"`;
- the tool needs more than one approval;
- the call is {term}`above the rights` of its {term}`requester`;
- the agent has no right to the tool.

The entry names no cause, and `accept_waits_because()` reads the causes for the active rules and for the rules on trial. The {term}`daily budget` is not a cause, because a rule on trial takes none.

## A person decides a call

These codes come from the decision of a person on a call. The expiry of a call that waited also gives `deadline_passed`.

| Code | Label | The agent gets | Constant |
|---|---|---|---|
| `refused_by_person` | Refused by a person | One of the four codes of a person | `REFUSED_BY_PERSON` |
| `already_decided` | The call was already decided | Nothing: only the decision is refused | `ALREADY_DECIDED` |
| `already_approved` | The person already accepted the call | Nothing: only the decision is refused | `ALREADY_APPROVED` |
| `approval_recorded` | An acceptance before the last one: the call keeps waiting | Nothing: the call keeps waiting | `APPROVAL_RECORDED` |
| `fingerprint_mismatch` | The call changed since it was read or accepted | Nothing: the decision is refused, or at the forward the call waits again | `FINGERPRINT_MISMATCH` |
| `value_not_copied` | The person did not copy the value of the call | Nothing: only the decision is refused | `VALUE_NOT_COPIED` |
| `sign_in_way_not_allowed` | The person signed in in a way that the organization does not allow | Nothing: only the decision is refused | `SIGN_IN_WAY_NOT_ALLOWED` |
| `deadline_passed` | The deadline of the call has passed | The code | `DEADLINE_PASSED` |

A refusal by a person has one of these four codes, the same on every site and for every tool:

| Code | Label | Details | The agent gets | Constant |
|---|---|---|---|---|
| `not_requested` | This is not what was asked for | Optional | The code | `NOT_REQUESTED` |
| `wrong_value` | A value is wrong | Required | The code | `WRONG_VALUE` |
| `against_policy` | Asked for, but not allowed here | Optional | The code | `AGAINST_POLICY` |
| `other` | Other | Required | The code | `OTHER` |

The details are the text that the person wrote (`Decision.reason`). They stay in reststroke: no answer to the gate, signal, log line or audit entry holds them. A refusal from a version that had no codes keeps its text and an empty code, and the agent gets `other` for it.

The audit entry of a refusal by a person keeps an empty code. `refused_by_person` names such a refusal in the signal `call_refused` and in the {term}`notification choices <notification choice>`.

A {term}`session` whose {term}`sign-in way` the settings do not allow gets a 403 on each page of reststroke, reading included. Only its decision on a call writes an entry, with `sign_in_way_not_allowed` or the code of the right that fails first ([Settings](settings.md#the-sign-in-and-the-inbox)).

## The arguments of the call

The arrival refuses a call with one of these codes when its arguments do not fit the declaration of the tool, or cannot be stored.

| Code | Label | The agent gets | Constant |
|---|---|---|---|
| `missing_argument` | A required argument is missing | The code | `MISSING_ARGUMENT` |
| `unexpected_argument` | An argument is not declared by the tool | The code | `UNEXPECTED_ARGUMENT` |
| `wrong_type` | An argument is not of its declared type | The code | `WRONG_TYPE` |
| `unknown_type` | The declaration of the arguments of the tool is broken | The code | `UNKNOWN_TYPE` |
| `text_too_long` | A text argument is longer than the tool allows | The code | `TEXT_TOO_LONG` |
| `character_not_allowed` | A text argument has an invisible, control or direction-changing character that the tool does not allow | The code | `CHARACTER_NOT_ALLOWED` |
| `unstorable_character` | The call has U+0000 or a surrogate code point, which cannot be stored | The code | `UNSTORABLE_CHARACTER` |
| `arguments_too_deep` | The arguments are nested too deep | The code | `ARGUMENTS_TOO_DEEP` |

## The agent and the requester

These codes are about the agent, its key, and the requester for whom it acts.

| Code | Label | The agent gets | Constant |
|---|---|---|---|
| `inactive_requester` | The requester is an inactive user | `not_allowed`, unless the list of the agent names the requester | `INACTIVE_REQUESTER` |
| `above_rights` | The requester may not use the tool | Nothing: the call waits for a person | `ABOVE_RIGHTS` |
| `agent_without_right` | The agent has no right to the tool | Nothing: the call waits for a person | `AGENT_WITHOUT_RIGHT` |
| `requester_not_allowed` | The agent may not act for the requester | `not_allowed`, unless the list of the agent names the requester | `REQUESTER_NOT_ALLOWED` |
| `daily_limit_reached` | The requester reached the daily limit of calls above their rights | `not_allowed`, unless the list of the agent names the requester | `DAILY_LIMIT_REACHED` |
| `agent_disabled` | The agent is disabled | The code | `AGENT_DISABLED` |
| `agent_key_changed` | The agent got a new key | The code | `AGENT_KEY_CHANGED` |
| `agent_key_ended` | The key of the agent ended | The code | `AGENT_KEY_ENDED` |
| `requester_left_list` | The requester left the list of the agent | `not_allowed`, unless the list of the agent names the requester | `REQUESTER_LEFT_LIST` |

## The rights and the target records

The checks of the rights, of the tool and of the {term}`target record` give these codes, at the arrival, at a decision or at the forward.

| Code | Label | The agent gets | Constant |
|---|---|---|---|
| `target_not_visible` | The target record exists and the requester cannot see it | `target_not_visible` | `TARGET_NOT_VISIBLE` |
| `target_not_found` | The target record does not exist | `target_not_visible` | `TARGET_NOT_FOUND` |
| `target_not_declared` | The organization did not say who can see the target records of the tool | `target_not_visible` | `TARGET_NOT_DECLARED` |
| `target_changed` | The target record changed since the call arrived | The code | `TARGET_CHANGED` |
| `no_right_to_decide` | No right to decide the calls to the tool at this sensitivity level | `not_allowed`, unless the list of the agent names each person who accepted the call | `NO_RIGHT_TO_DECIDE` |
| `own_call_reserved` | The decision of one's own call is reserved | `not_allowed`, unless the list of the agent names the requester | `OWN_CALL_RESERVED` |
| `own_call_above_rights` | The call arrived above the rights of its requester | `not_allowed`, unless the list of the agent names the requester | `OWN_CALL_ABOVE_RIGHTS` |
| `tool_removed` | The tool of the call was removed | The code | `TOOL_REMOVED` |
| `declaration_changed` | The arguments of the call no longer match the declaration of the tool | `target_not_visible` when the tool declares a `target` argument, else the code | `DECLARATION_CHANGED` |
| `requester_right_lost` | The requester lost the right to use the tool | `not_allowed`, unless the list of the agent names the requester | `REQUESTER_RIGHT_LOST` |

At a decision, `no_right_to_decide`, `own_call_reserved` and `own_call_above_rights` refuse only the decision, and the call keeps waiting. The column gives what the agent gets when the forward refuses the call with one of them.

## The facts that an audit entry keeps

These codes are facts, not refusals. The rights and the {term}`superuser` status of a user can change later, so the entry keeps what gave the right at the step. The column "Names `person`" says whether the field `person` of the entry names the person whom the fact is about.

| Code | Label | Names `person` | Constant |
|---|---|---|---|
| `superuser_only_call_right` | Only the superuser status gave the requester the right to use the tool | No: the field `requester` names the requester | `SUPERUSER_ONLY_CALL_RIGHT` |
| `call_right_from_decision_right` | The requester had the right to use the tool only from the right to decide its calls | No: the field `requester` names the requester | `CALL_RIGHT_FROM_DECISION_RIGHT` |
| `superuser_only_decision` | Only the superuser status gave the person who decided the right to decide the call | Yes: the person who decided, at the decision and at the forward | `SUPERUSER_ONLY_DECISION` |
| `superuser_only_target` | Only the superuser status let the requester see the target records of the call | No: the field `requester` names the requester | `SUPERUSER_ONLY_TARGET` |

At the forward, the entry has no actor, because reststroke acts there. The entries of `no_right_to_decide`, `own_call_above_rights` and `own_call_reserved` also name their person in `person`, at the decision and at the forward. `sign_in_way_not_allowed` names it at the decision only.

## The outcome of a forwarded call

The status stays `forwarded`; each {term}`outcome` adds an entry with one of these codes.

| Code | Label | Constant |
|---|---|---|
| `outcome_succeeded` | Result reported by the gate: succeeded | `OUTCOME_SUCCEEDED` |
| `outcome_failed` | Result reported by the gate: failed | `OUTCOME_FAILED` |
| `outcome_unknown` | No result reported within the delay: unknown | `OUTCOME_UNKNOWN` |

## The refusal of a review or an activation

A refused review of a tool, or a refused activation of the {term}`waiting text` of a rule, stores nothing and has no audit entry. The code picks the message that the admin shows, and a page of the host reads it in `reason_code` ([Reviews and activations](public-api.md#reviews-and-activations)).

| Code | Refuses | Message | Constant |
|---|---|---|---|
| `no_right_to_write_rules` | a review and an activation | You cannot write the rules on this tool. (review); You cannot write the rules on the tool of this rule. (activation) | `NO_RIGHT_TO_WRITE_RULES` |
| `not_to_review` | a review | This tool does not wait for a review. | `NOT_TO_REVIEW` |
| `definition_unknown` | a review | No stored tool list holds the definition of this tool, so it cannot be reviewed: no list has reported it yet, or the last report of its server was refused (see the log of reststroke). It can be reviewed after a tool list of its server is stored. | `DEFINITION_UNKNOWN` |
| `definition_changed` | a review | The tool changed since the page showed it. Read it again before you review it. | `DEFINITION_CHANGED` |
| `nothing_waits` | an activation | No text waits for activation on this rule. | `NOTHING_WAITS` |
| `author_cannot_activate` | an activation | You wrote this text: another person must activate it. | `AUTHOR_CANNOT_ACTIVATE` |
| `text_changed` | an activation | The waiting text changed. Read it again before you activate it. | `TEXT_CHANGED` |
| `weaker_text_needs_superuser` | an activation | This text can lower the sensitivity level or the number of approvals of the calls: only a superuser can activate it. | `WEAKER_TEXT_NEEDS_SUPERUSER` |
