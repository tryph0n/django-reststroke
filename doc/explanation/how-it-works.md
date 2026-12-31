# How it works

An AI agent that calls tools can act on your systems: read data, send messages, change records. With reststroke, each {term}`tool call` of the agent goes through the {term}`gate`, which asks your Django project if the call may pass. A {term}`rule` decides the call at once, or it waits for a person; the gate sends only an accepted call to its tool.

```{figure} ../diagrams/call-checks.drawio.png
:width: 100%
:alt: The eight checks of a tool call, in three rows: at once, if a person must decide, and before any accepted call goes out.

The checks of one call. The arrows give their order, and the red box under a check gives the answer when it fails.
```

Checks 1 to 4 run at once. Checks 5 and 6 run only if a person must decide: a call that a rule accepts goes from check 4 to check 7.

| Check | What it checks | When it fails |
|---|---|---|
| 1. Gate: entrance | The Host and Origin headers, then the {term}`agent key` or, in {term}`sign-in mode`, the {term}`token` of the user | Refused with 401, 403, 421, or 503 `no_answer` |
| 2. Gate: filter | The method of the request: only `tools/list` and `tools/call` reach a {term}`tool server` | Refused with the JSON-RPC error -32601 |
| 3. reststroke: {term}`arrival` | The agent and its key, the {term}`requester`, the arguments, the {term}`target record`, the daily limit {term}`above the rights` | Refused; a stored call gets an {term}`audit entry` |
| 4. reststroke: rules | The strictest rule wins, and an "accept" rule [still leaves some calls to a person](#rules-and-requester-rights) | Refused, or the call waits for a person |
| 5. {term}`Person who decides <person who decides>` | A right for the {term}`sensitivity level`, a {term}`sign-in way` that the host allows, a call unchanged since shown, the {term}`deadline`, several persons if needed | The decision is refused; past the deadline, the call expires |
| 6. Gate: {term}`come back` | The {term}`handle` and its owner, the deadline, then the content of the call | Refused with `unknown_handle`, `call_expired` or `call_changed` |
| 7. reststroke: {term}`forward` | Under a row lock, the {term}`fingerprint`, then the rights again | Refused; if the fingerprint differs, the call waits again and a person can only refuse it |
| 8. Gate: send | The "yes" of the forward names the same requester; then the call goes to the tool server once, with the {term}`tool key` | `call_changed` if the requester differs; `forward_failed` if the tool server gives no result: no new send, and the {term}`outcome "unknown"` later |

While reststroke gives no usable answer, the gate refuses with `no_answer`, and a call that already waits keeps waiting.

To accept a call to a tool that may send data out, a person types the value of its {term}`main argument` again. This is not asked for a value that has a {term}`precedent`, names a target record or cannot be typed ([Read the call](../how-to/decide-calls-in-the-inbox.md#2-read-the-call)).

This table gives each part, where it runs and the keys that it holds.

| Part | Where it runs | What it holds |
|---|---|---|
| {term}`Agent program <agent program>` | Outside Django, with its AI provider | Its {term}`agent key` and, in {term}`sign-in mode`, the {term}`token` of the user |
| Gate | Apart from Django, the only part that reaches the tool servers, which the {term}`host` ensures | The {term}`gate key`, the {term}`tool keys <tool key>` and the {term}`handle secret` |
| reststroke | In the Django project of the host | The hashes of the gate keys and of the agent keys |
| {term}`Person who decides <person who decides>` | In the {term}`inbox` or the admin | Their sign-in to the Django project, and no key |
| {term}`Tool server <tool server>` | Behind the gate | Nothing of reststroke; the gate sends it the tool key in each request |

## Human-in-the-loop approval

A call that no check and no rule decides waits for a person. The path of one call:

1. The agent acts for a {term}`requester`, a user of your Django project from the users and groups that the agent may act for.
2. It sends the call to the gate with its agent key. reststroke checks the keys, the call and the rights at the {term}`arrival`.
3. A check or a rule answers at once, or the call waits for a person whose {term}`right to decide` covers its {term}`sensitivity level`.
4. The person sees the exact arguments in the inbox and decides before the {term}`deadline`. Past it, the call gets no.
5. The agent {term}`comes back <come back>` with the {term}`handle`. reststroke checks the call and the rights again at the {term}`forward`, and the gate sends an accepted call to its tool.

:::{note}
Under the policy `auto` of Claude Managed Agents, the server lets a call run when it finds it safe: *"No person reviews a call that the server allows, and its effects might not be reversible."* The same page says: *"`auto` is not a human checkpoint."* ([Claude Managed Agents, permission policies](https://platform.claude.com/docs/en/managed-agents/permission-policies#let-the-server-evaluate-each-call-with-auto)).

reststroke ships no adapter for Claude Managed Agents. The README section [Why the approval of an agent framework is not enough](../index.md#why-the-approval-of-an-agent-framework-is-not-enough) makes the general point.
:::

## Exfiltration mitigation

A {term}`prompt injection` in a document asks the agent to send your data out. The agent obeys: it asks a tool that sends messages to send your list of clients to an outside address. Mark that tool {term}`"may send data out"`, the default for a new tool, and no rule can accept its calls.

Only a person can let such a call pass. They see the exact arguments next to the message of the user, as the agent passed it on, and refuse. The tool never gets the call.

A new or changed definition of a tool in the tool list that the gate gets makes it a {term}`tool to review`. No rule accepts its calls until a person reviews the new definition.

## Rules and requester rights

Routine calls do not wait for a person. A rule has one of three {term}`effects <effect of a rule>`: "accept", "refuse", or "ask", which leaves the call to a person.

An "accept" rule accepts the calls to its tool at once, up to its {term}`daily budget` if you give one. It leaves these calls waiting for a person:

- a call to a tool marked "may send data out", or to a tool to review;
- a call that needs several approvals, because a rule is not a person;
- a call past the daily budget of the rule, for the rest of the day;
- a call {term}`above the rights` of the requester;
- a call from an agent whose {term}`tool list <tool list of an agent>` lacks the tool.

When several rules apply, the strictest wins: "refuse", then a rule that cannot compare its argument (the call waits), then "ask", then "accept". A rule covers each call to its tool, or the calls whose argument equals a value, ends with a listed text, or is within bounds. [Rules](../reference/rules.md) gives each comparison.

A {term}`personal rule` accepts the calls of one requester to one tool, and the calls of everyone else ignore it ([The personal rule](../reference/rules.md#the-personal-rule)).

## Who may decide a call

A waiting call needs persons whose right covers its sensitivity level, as many as its {term}`number of approvals`. The level comes from the "ask" rules, the number from the tool and the "ask" rules. While the call waits, they can rise, never below the values of the arrival:

| Moment | The value that is used |
|---|---|
| At the arrival | What the tool and the "ask" rules in force give, stored with its source: the tool, or the rule and its version |
| While the call waits | The larger of the stored value and the value now, in the inbox, the {term}`decision page` and the admin |
| At the decision and the forward | The same larger value, under the lock of the call; the forward checks each person who accepted |
| After the decision | The value of the arrival, on the admin page of the call |

So an "ask" rule with a higher level or number also covers the waiting calls from its activation. A weaker or deleted rule never takes them below the arrival values. A "refuse" rule decides only the calls that arrive after its activation: a person refuses the calls that already wait.

One function computes both values for each check ({py:func}`~reststroke.rules.evaluation.call_requirements`). The page of a {term}`rule on trial <rule on trial>` shows the values that an "ask" rule would give.

### The rights of the requester

A requester with no right to use a tool can still make the call, which is then above the rights. No rule accepts it, and a daily limit for each requester bounds such calls ([`RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`](../reference/settings.md#reststroke_daily_above_rights_limit)).

A requester may decide their {term}`own call` within their right to decide, but not above their rights. A tool can also keep own calls to some groups.

At the forward, the requester must still be active and on the list of the agent. A call within the rights also needs their right to use a tool ([Add a tool, step 6](../how-to/add-a-tool.md#6-give-the-rights)).

### Sensitivity level: who may decide

An "ask" rule can give the calls that it covers a sensitivity level, a whole number from 0 (0 by default). Only "ask" has one, because only "ask" leaves the call to a person. A call takes the highest level among the "ask" rules in force that day that match it, fail on it, or miss their argument.

A person may decide a call when one of their groups has a right to decide on its tool with at least that level. A {term}`superuser` decides every level, but nobody decides from a {term}`sign-in way` that the host does not allow ([Person sign-in ways](../how-to/person-sign-in-ways.md)).

:::{dropdown} Edge cases of the level
- A rule that fails on a call counts, because a value that a rule cannot read must not lower the level.
- A missing argument counts on an "ask" rule with a level above 0 or a number of approvals above 1, so the call waits ([The result of a rule on a call](../reference/rules.md#the-result-of-a-rule-on-a-call)).
- One function ({py:func}`~reststroke.rights.decision_refusal`) answers the decision, the forward, the inbox, the admin and the list of the persons to tell. So a page never offers a decision that the check refuses.
- Each person who accepted needs a right that covers the level, at their decision and again at the forward. An acceptance given before a rule raises the level still counts for the decision.
- The forward then refuses the call with `no_right_to_decide` when the right of that person does not cover the new level.
:::

The level has limits ([Security model](security-model.md#sensitivity-level)).

### Several approvals

A tool can ask for several approvals, so that one person alone cannot let its calls pass. Its number of approvals, 1 by default, is the number of different persons who must accept a call.

An "ask" rule can ask for more for the calls that it covers, for example above an amount. Only "ask" can have a number above 1.

A person who may change the tool can raise its number, and only a superuser can lower it ([Ask for several approvals](../how-to/add-a-tool.md#ask-for-several-approvals)). A person who accepted cannot accept again, and one refusal refuses the call. The requester can be one of the persons who accept, within the rules on their own call.

:::{dropdown} Edge cases of the number
- When an "accept" rule matches a call to a tool whose number is above 1, the call waits for persons, with the code `several_approvals`. The decision page shows a number above 1 and its source.
- When the number rises between the last acceptance and the forward, the forward refuses the call with `several_approvals`, and the call does not wait again.
- The forward also refuses a call that an "accept" rule accepted when the number is now above 1, because a rule is not a person.
- When the number drops to the acceptances already given, or below, the call does not pass by itself. It waits for another acceptance or a refusal.
- With fewer persons who may decide the call than its number, superusers included, nobody can accept it: it waits until a refusal or its deadline.
:::

## The exact call, at most once

reststroke keeps the {term}`fingerprint` of the accepted call, a SHA-256 digest of it, and the gate sends that exact call {term}`at most once`. A call that changed after the acceptance does not go out. The decision page carries the fingerprint of the call that it showed, and each decision carries it back.

:::{dropdown} Where a change is found
- When its server, tool, arguments or requester changed, the gate finds it at the come back, because the handle holds a digest of them. The agent gets `call_changed`, and the call stays accepted.
- When another value that the person saw changed (the message, the {term}`justification`, the {term}`quoted text` or the deadline), reststroke finds it at the forward. So it does for any change after the come back: the call waits again, and a person can only refuse it.
:::

Before the send, reststroke compares the fingerprints and checks the rights again, in one transaction under a row lock. When the tool server does not answer, the gate does not send the call again: it may have run, and nobody accepted a second send. The call gets the {term}`outcome "unknown"` after a delay ([`RESTSTROKE_OUTCOME_SECONDS`](../reference/settings.md#reststroke_outcome_seconds)).

## Tool keys in the gate, fail closed

Your agent holds no tool key: only the gate holds them, and no tool key reaches the agent or reststroke.

While your Django project does not answer, no call passes the gate: the gate {term}`fails closed <fail closed>`. A timeout, a closed port or an error of reststroke is a refusal: the gate answers `no_answer`, and a call that waits keeps waiting. The [Security model](security-model.md#django-down) gives this limit.

## Activation by another person, append-only audit

Each {term}`status` change of a call gets an {term}`audit entry`. Each new or changed rule text acts only after another person activates it ({term}`activation by another person`). A superuser may activate their own text, and the activation record marks it.

A text that can lower the level or the number of an active "ask" rule needs a superuser, even from another person. Deleting a rule needs no other person, but only a superuser deletes a "refuse" or "ask" rule in force. [Write and activate rules](../how-to/write-and-activate-rules.md) says which text is weaker and who may remove a personal rule.

The models and the admin of reststroke refuse to change the activation records and the audit entries: they are {term}`append-only`. Only the command `purge_audit` deletes them, once they are older than the {term}`retention` that the host gives ([Remove the old audit records](../how-to/personal-data.md#remove-the-old-audit-records)).

The whole path of a call, case by case, is in the tables of [Gate behaviour](../reference/gate-behaviour.md#the-checks-of-a-call), and the order of the requests is in the [sequence of ADR-004](../adr/004-gate-interface.md#decision).

## See also

- [Security model](security-model.md): the limits of each check, and what the host does about them.
- [Rules](../reference/rules.md): what a rule compares, and the personal rule.
- [Gate interface](../reference/gate-interface.md): the answers and the codes that the agent gets.
