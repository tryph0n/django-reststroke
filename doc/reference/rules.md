# Rules

This page gives what a {term}`rule` compares, how it reads a number, what the rule admin refuses, and what a {term}`personal rule` holds. [How it works](../explanation/how-it-works.md#rules-and-requester-rights) says how the rules decide a call, and [Add a tool, step 7](../how-to/add-a-tool.md#7-write-and-activate-the-rules-with-a-second-person) gives the steps to write one.

## The comparisons

A rule reads one argument at the top level of the call, named in its field "argument name". With no argument name, it covers every call to its tool. Each comparison below is a choice of the field "comparison", with its label in the admin.

| Comparison | The rule covers a call whose argument | Fields | Effect "accept" |
|---|---|---|---|
| "Is exactly the value" | is a text equal to the value | argument name, value | Allowed |
| "Ends with one of the texts" | is a text that ends with one of the texts; with "does not match", with none of them | argument name, texts (one on each line), does not match | Refused |
| "Is at most the upper bound" | is a number at most the upper bound | argument name, upper bound | Refused |
| "Is at least the lower bound" | is a number at least the lower bound | argument name, lower bound | Refused |
| "Is between the two bounds" | is a number between the two bounds | argument name, lower bound, upper bound | Allowed |

"Ends with" ignores the case of the ASCII letters only, as DNS does: `x@COMPANY.EXAMPLE` ends with `@company.example`. A bound counts as inside the range. A bound holds up to 30 digits, 10 of them after the point.

Take a "refuse" rule on the argument `to`, with "ends with" and "does not match". With the texts `@company.example` and `@partner.example`, it refuses each call that sends a message to another domain.

Only "between" can have the effect "accept": a bound on one side also covers the far values on the other side. "At most 10" covers `-1000`. The cases that an attacker can use against "ends with" are in [Rules on one argument](../explanation/security-model.md#limits-of-the-gate-and-of-the-interface).

## The reading of a number

The comparisons with bounds read the argument as a number. Many tools take an amount as a text, so a text of digits counts as a number too.

| Argument | The rule reads |
|---|---|
| A JSON integer, as `12` | That number, exactly |
| A JSON number with a point or an exponent, as `12.5` | Its nearest float, through its shortest decimal text: `0.1` and `"0.1"` both equal a bound of `0.1` |
| A text of an optional `-`, ASCII digits with no leading zero, and an optional `.` with ASCII digits, as `"12.50"`, `"0"`, `"-0.5"` or `"-3"` | That decimal number |
| A text with a leading zero, as `"010"`, `"-01"` or `"00.5"` | A rule failure: a tool that reads `"010"` as octal (C `strtol` with base 0, YAML 1.1) gets 8, not 10 |
| `true`, `false`, `null`, a list or an object | A rule failure |
| A text with a space, a `+`, a `_`, an exponent, a digit that is not ASCII or a final line break | A rule failure |
| The text `"NaN"` or `"Infinity"` | A rule failure |

The JSON of an {term}`arrival` cannot hold `NaN`, `Infinity` or a float out of range: reststroke refuses it ([The arrival](gate-interface.md#the-arrival)).

## The result of a rule on a call

A rule gives a match, no match, or a rule failure on each call. The table gives the cases that do not depend on the comparison.

| Case | Result |
|---|---|
| The rule has no argument name | A match |
| The call lacks the argument, and the rule is "ask" with a {term}`sensitivity level` above 0 or a {term}`number of approvals` above 1 | A match, so a missing setting holds the call (it fails closed) |
| The call lacks the argument, on any other rule | No match |
| A comparison with bounds gets a value that is not a number | A rule failure |
| "Is exactly the value" or "ends with" gets a value that is not a text | A rule failure |

A rule failure makes the call wait for a person, unless a "refuse" rule matches it; its code is `rule_evaluation_failed`. An "ask" rule that fails also gives the call its level and its number of approvals. A value that a rule cannot read must not lower them.

## What the rule admin refuses

The rule admin refuses a text that breaks one of these constraints, with a message on the field.

| Field | The admin refuses |
|---|---|
| Value | A value with no argument name, and a value with "ends with" or a comparison with bounds |
| Texts | Texts with a comparison other than "ends with" |
| Texts, with "ends with" | No text, an empty line, or a line that starts or ends with a space or holds a character that a person cannot see |
| Does not match | The box with a comparison other than "ends with" |
| Argument name | None with "ends with" or with a comparison with bounds |
| Lower bound, upper bound | A bound that the comparison does not use, a missing bound that it uses, and a lower bound above the upper bound |
| Effect | "Accept" with "ends with", "at most" or "at least", and "accept" on a tool marked {term}`"sends data out"` |
| Sensitivity level | A level above 0 on a rule that is not "ask" |
| Approvals needed | 0, and a number above 1 on a rule that is not "ask" |
| Daily budget | A budget on a rule that is not "accept" |
| End date | An end date before the start date |

The start date and the end date are days of the time zone of the project (`TIME_ZONE`), both included.

## The personal rule

A person makes a personal rule with the box "Do not ask me again for this tool", when they accept their {term}`own call`. [Decide calls in the inbox, step 4](../how-to/decide-calls-in-the-inbox.md#4-do-not-ask-me-again) gives the steps, and the table gives what the rule holds.

| Item | The personal rule |
|---|---|
| Person covered | Set once, when the rule is made. The rule decides the calls of that {term}`requester` only; the calls of everyone else ignore it |
| Text | The effect "accept", no argument, no {term}`daily budget` and no level; the rule admin refuses a text that changes them |
| Author | The person. A second person activates it, as any rule text; until then, the calls of the person wait |
| Calls that it leaves waiting | As any "accept" rule: a tool marked "sends data out" or a {term}`tool to review`, a call that needs several approvals, a call above the rights, and a call from an agent whose tool list lacks the tool |
| When the box is offered | The person is the requester within their rights and may decide their own call. The tool does not send data out, and the call needs one approval |
| A second request | It makes no second rule: it gives back the rule of that person and tool with that text, waiting or in force |

The rules that a writer adds in the admin have no person and cover every requester. Who may remove a personal rule is in [Add a tool, step 7](../how-to/add-a-tool.md#7-write-and-activate-the-rules-with-a-second-person).
