# Reason codes

A reason code is a short, stable word that says why a call got its status. reststroke stores it in the audit entry of the step (`AuditEntry.reason_code`, an empty string when the step has no reason). The admin, the inbox and the history of a tool show its label instead; the stored code never changes with the language. A code with no label shows as itself, so a code that a host or a later change stores never breaks a page.

This page lists each stored code with its label, and the codes that reststroke refuses a review or an activation with. The codes of the gate interface (errors, and the codes that the agent gets) are in [Gate interface](gate-interface.md): the agent gets some stored codes as they are, and gets `target_not_visible` or `not_allowed` for others ([The codes that the agent gets](gate-interface.md#the-codes-that-the-agent-gets)). The reasons of these rules are in [ADR-004](../adr/004-gate-interface.md).

The labels are the English texts of `REASON_LABELS` in `src/reststroke/pages/reasons.py`, which `reason_label()` reads. A change that adds a stored code adds its label there, with its French text in the catalog. Each constant below is defined in the module that the heading names.

## A rule decides or observes a call

`src/reststroke/rules/evaluation.py`.

| Code | Label | Constant |
|---|---|---|
| `refused_by_rule` | Refused by a rule | `REFUSED_BY_RULE` |
| `rule_evaluation_failed` | A rule could not compare its argument | `RULE_EVALUATION_FAILED` |
| `sends_data_out` | The tool sends data out | `SENDS_DATA_OUT` |
| `tool_to_review` | No person reviewed the current definition of the tool | `TOOL_TO_REVIEW` |
| `several_approvals` | The call needs the approval of several persons | `SEVERAL_APPROVALS` |
| `daily_budget_used_up` | The daily budget of a rule is used up | `DAILY_BUDGET_USED_UP` |
| `observed_accept` | A rule in observation would have accepted the call | `OBSERVED_ACCEPT` |
| `observed_accept_waits` | An "accept" rule in observation matched, but the call would have waited for a person | `OBSERVED_ACCEPT_WAITS` |
| `observed_refuse` | A rule in observation would have refused the call | `OBSERVED_REFUSE` |
| `observed_ask` | A rule in observation would have asked a person | `OBSERVED_ASK` |
| `observed_failed` | A rule in observation could not compare its argument | `OBSERVED_FAILED` |

The five `observed_` codes are the effect that a rule in observation alone would have given. The call is decided as if the rule were not there. `observed_accept_waits` replaces `observed_accept` when the same "accept" rule, active, would leave the call to a person because the tool is to review, is marked "sends data out" or needs more than one approval, or because the requester is above their rights or the agent has no right to the tool; the entry names no cause, and `accept_waits_because()` reads them for the active rules and for the rules in observation. It does not count the daily budget.

## A person decides a call

`src/reststroke/calls/decisions.py`, except the last two rows: `sign_in_way_not_allowed` is in `src/reststroke/sign_in_ways.py`, and `deadline_passed` in `src/reststroke/utils/codes.py`, which the gate also imports.

| Code | Label | Constant |
|---|---|---|
| `refused_by_person` | Refused by a person | `REFUSED_BY_PERSON` |
| `already_decided` | The call was already decided | `ALREADY_DECIDED` |
| `already_approved` | The person already accepted the call | `ALREADY_APPROVED` |
| `approval_recorded` | An acceptance before the last one: the call keeps waiting | `APPROVAL_RECORDED` |
| `fingerprint_mismatch` | The call changed since it was read or accepted | `FINGERPRINT_MISMATCH` |
| `sign_in_way_not_allowed` | The person signed in a way that the host does not allow to decide | `SIGN_IN_WAY_NOT_ALLOWED` |
| `deadline_passed` | The deadline of the call has passed | `DEADLINE_PASSED` |

A session whose sign-in way the settings do not allow gets a 403 on each page of reststroke, reading included. Only its decision on a call writes an entry, with `sign_in_way_not_allowed` or the code of the right that fails first ([Settings](settings.md#reststroke_person_sign_in_backends-and-reststroke_person_sign_in_check)).

## The arguments of the call

`src/reststroke/utils/declaration.py`, except the last row (`src/reststroke/calls/arrivals.py`).

| Code | Label | Constant |
|---|---|---|
| `missing_argument` | A required argument is missing | `MISSING_ARGUMENT` |
| `unexpected_argument` | An argument is not declared by the tool | `UNEXPECTED_ARGUMENT` |
| `wrong_type` | An argument is not of its declared type | `WRONG_TYPE` |
| `unknown_type` | The declaration of the arguments of the tool is broken | `UNKNOWN_TYPE` |
| `text_too_long` | A text argument is longer than the tool allows | `TEXT_TOO_LONG` |
| `character_not_allowed` | A text argument has an invisible, control or direction-changing character that the tool does not allow | `CHARACTER_NOT_ALLOWED` |
| `unstorable_character` | The call has U+0000 or a surrogate code point, which cannot be stored | `UNSTORABLE_CHARACTER` |
| `arguments_too_deep` | The arguments are nested too deep | `ARGUMENTS_TOO_DEEP` |

## The agent and the requester

`src/reststroke/calls/arrivals.py` for `inactive_requester`, `requester_not_allowed` and `daily_limit_reached`, `src/reststroke/rules/evaluation.py` for `above_rights` and `agent_without_right`, `src/reststroke/utils/codes.py` for `agent_disabled` (the gate also imports it) and `agent_key_ended`, `src/reststroke/statuses.py` for `agent_key_changed` and `requester_left_list`.

| Code | Label | Constant |
|---|---|---|
| `inactive_requester` | The requester is an inactive user | `INACTIVE_REQUESTER` |
| `above_rights` | The requester has no right to make calls to the tool | `ABOVE_RIGHTS` |
| `agent_without_right` | The agent has no right to the tool | `AGENT_WITHOUT_RIGHT` |
| `requester_not_allowed` | The agent may not act for the requester | `REQUESTER_NOT_ALLOWED` |
| `daily_limit_reached` | The requester reached the daily limit of calls above their rights | `DAILY_LIMIT_REACHED` |
| `agent_disabled` | The agent is disabled | `AGENT_DISABLED` |
| `agent_key_changed` | The agent got a new key | `AGENT_KEY_CHANGED` |
| `agent_key_ended` | The key of the agent ended | `AGENT_KEY_ENDED` |
| `requester_left_list` | The requester left the list of the agent | `REQUESTER_LEFT_LIST` |

## The rights and the targets

`src/reststroke/rights.py`.

| Code | Label | Constant |
|---|---|---|
| `target_not_visible` | The target exists and the requester cannot see it | `TARGET_NOT_VISIBLE` |
| `target_not_found` | The target does not exist | `TARGET_NOT_FOUND` |
| `target_not_declared` | The host did not say who can see the target of the tool | `TARGET_NOT_DECLARED` |
| `target_changed` | The target changed since the call arrived | `TARGET_CHANGED` |
| `no_right_to_decide` | No right to decide the calls to the tool at this sensitivity level | `NO_RIGHT_TO_DECIDE` |
| `own_call_reserved` | The decision of one's own call is reserved | `OWN_CALL_RESERVED` |
| `own_call_above_rights` | The call arrived above the rights of its requester | `OWN_CALL_ABOVE_RIGHTS` |
| `tool_removed` | The tool of the call was removed | `TOOL_REMOVED` |
| `declaration_changed` | The arguments of the call no longer match the declaration of the tool | `DECLARATION_CHANGED` |
| `requester_right_lost` | The requester lost the right to make calls to the tool | `REQUESTER_RIGHT_LOST` |

## The facts that an audit entry keeps

`src/reststroke/rights.py`. These codes are facts, not refusals: the rights and the superuser status of a user can change later, so the entry keeps what gave the right at the time of the step.

The entry of `superuser_only_decision` names the person whom it is about in the field `person` (#667), at the decision and at the forward, and its actor is empty at the forward. The other three facts are about the requester, which the field `requester` of the entry already names, so they leave `person` empty. The refusals `no_right_to_decide`, `own_call_above_rights` and `own_call_reserved` name their person the same way, and `sign_in_way_not_allowed` names it at the decision only.

| Code | Label | Constant |
|---|---|---|
| `superuser_only_call_right` | Only the superuser status gave the requester the right to make calls to the tool | `SUPERUSER_ONLY_CALL_RIGHT` |
| `call_right_from_decision_right` | The requester had the right to make calls to the tool only from the right to decide them | `CALL_RIGHT_FROM_DECISION_RIGHT` |
| `superuser_only_decision` | Only the superuser status gave the person who decided the right to decide the call | `SUPERUSER_ONLY_DECISION` |
| `superuser_only_target` | Only the superuser status let the requester see the targets of the call | `SUPERUSER_ONLY_TARGET` |

## The outcome of a forwarded call

`src/reststroke/calls/outcomes.py`. The status stays `forwarded`; each outcome adds an entry with one of these codes.

| Code | Label | Constant |
|---|---|---|
| `outcome_succeeded` | Outcome reported by the gate: succeeded | `OUTCOME_SUCCEEDED` |
| `outcome_failed` | Outcome reported by the gate: failed | `OUTCOME_FAILED` |
| `outcome_unknown` | No outcome reported within the delay: unknown | `OUTCOME_UNKNOWN` |

## The refusal of a review or of an activation

A refused review of a tool, or a refused activation of the waiting text of a rule, stores nothing and has no audit entry. The code only picks the message that the admin shows. The English messages are in `src/reststroke/admin/tools.py` (`_REVIEW_MESSAGES`) and `src/reststroke/admin/rules.py` (`_ACTIVATION_MESSAGES`).

| Code | Refuses | Message | Constant |
|---|---|---|---|
| `no_right_to_write_rules` | a review and an activation | You cannot write the rules on this tool. (review); You cannot write the rules on the tool of this rule. (activation) | `NO_RIGHT_TO_WRITE_RULES` in `src/reststroke/rules/activations.py` |
| `not_to_review` | a review | This tool does not wait for a review. | `NOT_TO_REVIEW` in `src/reststroke/tools/reviews.py` |
| `definition_unknown` | a review | No stored tool list holds the definition of this tool, so it cannot be reviewed: no list has reported it yet, or the last report of its server was refused (see the log of reststroke). It can be reviewed after a tool list of its server is stored. | `DEFINITION_UNKNOWN` in `src/reststroke/tools/reviews.py` |
| `definition_changed` | a review | The tool changed since the page showed it. Read it again before you review it. | `DEFINITION_CHANGED` in `src/reststroke/tools/reviews.py` |
| `nothing_waits` | an activation | No text waits for activation on this rule. | `NOTHING_WAITS` in `src/reststroke/rules/activations.py` |
| `author_cannot_activate` | an activation | You wrote this text: a second person must activate it. | `AUTHOR_CANNOT_ACTIVATE` in `src/reststroke/rules/activations.py` |
| `text_changed` | an activation | The waiting text changed. Read it again before you activate it. | `TEXT_CHANGED` in `src/reststroke/rules/activations.py` |
| `weaker_text_needs_superuser` | an activation | This text can lower the sensitivity level or the number of approvals of the calls: only a superuser can activate it. | `WEAKER_TEXT_NEEDS_SUPERUSER` in `src/reststroke/rules/activations.py` |
