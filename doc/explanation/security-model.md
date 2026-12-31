# Security model

This page lists what reststroke does not protect: read it before you use reststroke in a {term}`host` project. [How it works](how-it-works.md) gives what reststroke does, [the guarantees map](guarantees-map.md) maps it to the guidance, and the [security policy](../project/security.md) tells how to report a vulnerability. Each limit gives the risk, what reststroke does and what the host does, in one of these groups:

| Group | What it covers |
|---|---|
| [The persons who decide](#the-persons-who-decide) | Acceptance, levels, sign-in |
| [What the agent and the model send](#what-the-agent-and-the-model-send) | Texts, requester, session, data |
| [Tools, keys and rights](#tools-keys-and-rights) | Tools and keys |
| [Rules](#rules) | What a rule cannot test |
| [After a person accepts](#after-a-person-accepts) | From the acceptance to the run |
| [Running reststroke and the gate](#running-reststroke-and-the-gate) | Outages, jobs, retention, network |
| [Sign-in mode](#sign-in-mode) | Tokens and signing keys |
| [Regulatory position](#regulatory-position) | The AI Act |

The [diagram of the trust boundaries](guarantees-map.md#the-trust-boundaries) shows who holds which key, and what crosses from one part to another.

(limits)=

## The persons who decide

### Rubber-stamp approval

**Risk.** A {term}`person who decides <person who decides>` can accept every call without reading it. On a call {term}`above the rights` of the {term}`requester`, the rights of that person become the limit, and a trapped {term}`agent` can aim there.

**reststroke.** The {term}`decision view` shows [what the person needs to decide](../how-to/decide-calls-in-the-inbox.md#2-read-the-call) and marks a call above the rights. [`RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`](../reference/settings.md#reststroke_daily_above_rights_limit) bounds these calls for each requester and day.

**Host.** It writes [a text "What to check"](../how-to/add-a-tool.md#give-the-tool-a-kind-of-work) for each tool and {term}`kind of work`, and sets that limit.

### Several calls refused at once

**Risk.** A person can refuse [several calls with one click](../how-to/decide-calls-in-the-inbox.md#refuse-several-calls), and so refuse one that they did not read.

**reststroke.** Only a refusal can be grouped. An acceptance lets a call out, so a person reads each call on its own page and accepts it there; no address accepts more than one. A refusal lets nothing out: the agent gets the reason and can send a corrected call. The page shows each call before the click, and refuses at most 100. Each call has its own decision, audit entry and signal, and needs the {term}`fingerprint` of what the page showed: a call that changed is not refused.

- The page shows at most two values of a call. The others are on the page of the call.
- The result gives one count for the calls that do not exist and those that the person may not decide, so it does not show that a call exists. The time of the answer can still differ: reststroke does more work for a call that exists.
- Each requester reads the same details. A detail about one call also reaches the requesters of the others.
- A server that stops in the middle leaves the first calls refused and the others waiting, with no result page. The list shows what still waits.

### One person decides alone

**Risk.** A person who may accept a call can accept it with no second look.

**reststroke.** A tool, or an "ask" {term}`rule`, can ask for [several approvals](how-it-works.md#several-approvals), and only a {term}`superuser` lowers that number.

**Host.** It [asks for several approvals](../how-to/add-a-tool.md#ask-for-several-approvals) where one person must not decide alone.

:::{dropdown} Why only a superuser lowers the number
Without this, a person who edits the tool or its rules and decides its calls could set 1.
:::

### Sensitivity level

**Risk.** The {term}`sensitivity level` of a call says [who may decide it](how-it-works.md#sensitivity-level-who-may-decide). In the cases below, a call passes at a lower level, or a person learns of a call above their level. The cases below are its limits.

**reststroke.** What happens in each case:

| Case | What happens |
|---|---|
| No running total | Each call is read alone: an amount split under a threshold passes at the lower level. |
| One argument for each rule | A rule reads one top-level argument, so none reads an amount with its currency. |
| Sign and unit | "At least 1000" matches neither -5000 nor 10 in a tool that counts in thousands. |
| Earlier calls | The page of the tool in "By tool" and the decision view show a call above the reader's level: its time, decision, requester, decider and reason, not its arguments nor the details that a person wrote with a refusal. Its requester and active staff who may view the calls can read both. |
| Call in the name of the reader | Its page opens for its requester at every level, read only, with the message, the exact arguments, the decision and the result. It does not give the level, nor what set it. |
| Rules | The page of the tool tells which rule decided a call above the reader's level, so the rule can tell one argument's value. The page of a rule on trial tells a person who only decides nothing of such a call. A person who writes the rules of the tool reads there its number, its arrival, what the rule alone would have done and what happened, with no link. They read who decided and the reason only if they also decide the tool. |
| Admin | The admin pages of the calls ignore the level: active staff who may view or change calls see each call and its arguments. |
| {term}`Own calls <own call>` | A requester may decide their own call at each level of their right, unless it is above their rights or the tool reserves own calls. |
| Call that a rule accepted | It is {term}`forwarded <forward>` even if a rule that gives it a level is activated before the forward: no right of a person is compared. |
| Acceptance before a raise | With several approvals, an acceptance given before a raise still counts, until the forward [checks the new level](how-it-works.md#sensitivity-level-who-may-decide). |
| No new message | A raise of the level of a waiting call sends [no new signal](../how-to/tell-the-persons-who-decide.md#limits) `call_waiting`. |

**Host.** It chooses the sign and the unit of each bound. No rule reserves own calls above a value: the host reserves all own calls of the tool ({py:class}`~reststroke.models.OwnCallRight`), or asks for more approvals.

:::{dropdown} What a person learns of a call above their level
- The page of a tool in "By tool" and the sections on the earlier calls and refusals go by tool, not by level. A person who may decide calls to the tool sees there the time, the {term}`status <status of a call>`, who decided and the reason.
- The details that a person wrote with a refusal need the right to open that call: a right to decide that covers its level now, the place of its requester, or the right of active staff to view the calls in the admin. In their place, a person without that right reads "Only the persons who can open this call read the details.", with or without details. This holds also for the person who wrote them. A refusal by a rule has no details.
- The page of a tool also shows the requester. So does the section on the earlier calls, when the requester differs from that of the open call. The page of the hidden call answers "not found" in the inbox, unless the reader is its requester.
- "Your decisions today" shows a call that no longer opens in the inbox for the person who decided it: the name of its tool, the decision and what the tool did. It gives neither the reason nor the details.
- The page of a proposed rule and the list of proposals on the page of a tool group the arguments of the decided calls, so a missing proposal can tell that a hidden call differs. They show proposals only to a superuser, or to a person who may write the rules and decide the highest level of those calls. Another person with both rights reads one sentence, the same for any address. The address of a proposal holds a keyed hash and no argument or text.
- The page of a {term}`rule on trial` lists the calls that a person who only decides the tool may open, with their number and what the rule alone would have done. It counts only those calls: it gives no number of a call above their level, and no number at all when reststroke cannot check fast enough which calls they may open. A person who writes the rules of the tool reads each call of the rule there, with its number, its arrival, what the rule alone would have done and what happened, and with no link for a call that they may not open. For such a call, they read who decided and the reason only if they also decide the tool. The page of the tool names the rule that decided a call, so the reader learns that the call matched its argument test.
- The block "Noted by reststroke" on the page of a call gives the condition of each rule on trial that would have refused the call (the argument, the comparison and its values). It shows to the persons who may decide the call, level included, and reads the condition from the stored version of the rule. So a person who may decide a call but not write the rules of its tool now reads the condition of a rule on trial, as the person who writes it does. The condition tells them nothing about the call, which they can already open.
- The sentences on precedents ("none accepted before this call arrived had this value", "Already accepted ... call N") count only the calls that the reader may decide, level included, so they tell nothing of a call above the level of the reader. They show only to a person who may decide the open call.
- To accept a call to a tool that may send data out, the person copies the main argument when no call that they may decide had this value. `decide()` checks the copy under the lock of the call, so the inbox, the admin and any other caller are bound by it, and a caller that gives no text gets a refusal (`value_not_copied`, with an audit entry that never holds the typed text). The check fails closed: a call that the query gives no answer for is refused. The copy proves that the hand passed on the value, not that the person read it; it does not cover a tool with no main argument, a `target`, or a value that nobody can type well (a list, an object, an empty text, a text of spaces only, several lines). Only the main argument is compared, and an agent that leaves out an optional main argument avoids the copy. The first day has no precedent, so each value that a person can type asks for a copy; a site that often writes to new addresses copies often. A precedent is a call of the same tool with this value that the reader may decide, accepted before the open call arrived, and still with its content: emptying the content fields (`empty_content`) or the purge of the audit removes it, so the value asks for a copy again. A bad call that arrives after a first accepted one has a precedent, and so does a value that only a rule accepted.
- For an "accept" rule, the entry `observed_accept_waits` also tells that the tool or the call keeps the rule from passing the call. A reader who knows that the tool was reviewed, not marked and needed one approval learns that the requester or the agent lacked a right.
- A person who may decide the calls to a tool and write its rules sees its "ask" rules in the admin, values and levels included. An "ask" rule on one argument with a level above theirs can then tell the value of that argument in a hidden call.
- These ways stay, because that reader already holds a trusted role on the tool. Closing them would hide rows of the page of the tool or rule numbers, which the persons use each day.
:::

:::{dropdown} What the requester learns of their own call
This holds for a requester who may not decide the call. One who may decide it gets the page to decide, with all that it shows.

- The page shows the sentence and the name of the tool, the agent and its contact group, the message passed on in their name, the exact arguments and, while the call waits, the {term}`deadline`.
- After the decision, it names the persons who decided, with the date, and gives the reason and the details of a refusal. For a rule it says "a rule", with no number.
- It says whether the tool succeeded, failed or gave no known result. reststroke does not keep what the tool returned.
- It does not show why the call waits, its level, its rules, the approvals given while it waits, or the groups that may decide: these tell which calls pass.
- It does not show the facts "Noted by reststroke" or the field of the copy: the rules on trial and the earlier accepted calls tell which values pass, and these calls can be those of other persons.
- It does not show the justification, the quoted text, the other calls of the session or the earlier refusals: these can hold data of other persons.
- The reason of a refusal by reststroke can name a right or a level, with no number ([The refusal codes about a person](#the-refusal-codes-about-a-person)).
:::

### The sign-in of the persons who decide

**Risk.** By default each Django sign-in opens the pages of reststroke, which check the rights, not the {term}`sign-in way`. So whoever steals the local password of a person who decides, or of a superuser, decides in their place ([other limits](../how-to/person-sign-in-ways.md#limits)).

**reststroke.** A Django library of the host signs the persons in, and [`RESTSTROKE_PERSON_SIGN_IN_BACKENDS` and `RESTSTROKE_PERSON_SIGN_IN_CHECK`](../reference/settings.md#reststroke_person_sign_in_backends-and-reststroke_person_sign_in_check) name the ways that open its pages. Another way gets [a 403](../how-to/person-sign-in-ways.md#what-a-refusal-does) on each, reading included.

**Host.** It sets these settings, and gives a second factor from its creation to each account with a local password. The rest of its admin stays open to other ways unless it [binds the whole admin](../how-to/person-sign-in-ways.md#6-optional-bind-the-whole-admin).

### Superusers

**Risk.** For an active superuser, [`has_perm()` always returns true](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.models.User.has_perm). So a superuser decides any call at any level, their own included, but not an own call that arrived above their rights.

**reststroke.** It refuses a superuser signed in in a way that the host does not allow. The {term}`audit` keeps the [fact](../reference/reason-codes.md#the-facts-that-an-audit-entry-keeps) `superuser_only_decision` when only that status gave the right.

**Host.** It gives that status only to persons who may decide every call.

### Access to the admin

**Risk.** The admin shows all the calls, with no filter by object. The [Django docs](https://docs.djangoproject.com/en/6.1/ref/contrib/admin/) say: "Object-level view permissions don't prevent information about an object from appearing elsewhere in the admin, including in the admin changelist".

**reststroke.** The persons who decide use the {term}`inbox`. There, a person with `reststroke.stop_agent` can {term}`stop the agent <stop an agent>` of a call that they may decide, which [refuses all its open calls](../how-to/gate-and-agent.md#8-disable-an-agent).

**Host.** It [reserves the admin to the technical team](../how-to/host-advice.md#the-admin-is-for-the-technical-team).

## What the agent and the model send

### Prompt injection

**Risk.** A {term}`prompt injection` in a document can make the agent call a tool, for example to send data out ([OWASP LLM01](https://genai.owasp.org/llmrisk/llm01-prompt-injection/)). reststroke does not detect it.

**reststroke.** A call to a tool marked {term}`"may send data out"` never passes by a rule alone: a "refuse" rule refuses it, or a person decides. That person reads a {term}`justification` and {term}`quoted text` from the agent, which can be false, and can miss an injection.

**Host.** It [marks each tool](../how-to/add-a-tool.md#4-know-the-mark-may-send-data-out) that can send data out.

### Text supplied by the model

**Risk.** A text from the model can hold markup, or hidden characters that change what a person reads.

**reststroke.** Each page shows this text escaped, with no remote content and no link. A text argument with control, format or bidirectional characters is refused unless the tool allows them. U+0000 and surrogate code points always are ([The values of a call are fixed at its arrival](../adr/003-reststroke-storage.md#the-values-of-a-call-are-fixed-at-its-arrival) in ADR-003). The pages of reststroke show an allowed hidden character in a visible form.

**Host.** It [removes the Unicode "tag" characters](../how-to/host-advice.md#a-read-tool-removes-the-unicode-tag-characters) in what its read tools return, which reststroke does not clean. A template that it overrides keeps these rules.

:::{dropdown} The texts that show a hidden character in a visible form
| Where | The texts |
|---|---|
| The decision view, the call | The message of the requester, the justification, the quoted text, the arguments, the names of the server, the tool and the kind of work |
| The decision view, the rest | The session and origin references; the purpose, contact group, tool list and deciding groups of the agent; the texts "What to check" |
| The inbox pages and the decide page | Also the agent name, the contact group of the agent and the user names |
| The pages of reststroke in the admin | The names of servers, tools, kinds of work, agents, groups and users, the session and origin references, and the details of a refusal on the page of a call |

A line feed shows as a line break. A text input of the admin keeps the raw text, so that a person can remove the character.

The header of the admin shows the name of the signed-in person as it is. Its list "Recent actions" shows each object as the log of the admin stored it. Django draws both for the whole host, only the signed-in person reads them, and a change would replace a template that the host owns.

[OWASP LLM05](https://genai.owasp.org/llmrisk/llm052025-improper-output-handling/) says: "Implement context-aware output encoding based on where the LLM output will be used."
:::

### The requester

**Risk.** In {term}`key mode`, the agent names the {term}`requester`, so whoever holds an {term}`agent key` can call for any requester of its list. In {term}`sign-in mode`, the {term}`token` proves a sign-in, not that the person asked for this call: the {term}`agent program` chooses it. Whoever reads a token acts as the user until it expires.

The requester can open each call in their name, also one that reststroke refused on arrival. So a call made in a wrong name shows its message, its arguments and its outcome to a person who did not ask for it.

**reststroke.** It checks that the list of the agent names the requester, who must have the rights. In sign-in mode, the requester comes from the token, and the list still applies. The page of the call tells its requester [whom to tell](../how-to/decide-calls-in-the-inbox.md#you-did-not-ask-for-this) when they did not ask for it.

**Host.** It uses [sign-in mode](../how-to/gate-and-agent.md#12-connect-an-authorization-server) when an agent key alone must not name the requester. It gives each agent a contact group, so that the requester knows whom to tell.

### The session

**Risk.** The agent names the {term}`session` reference of each call, so a call sent under another reference is missing from the earlier calls of the session. An empty or short list does not prove that the agent read nothing before.

**reststroke.** It only groups the stored calls of one agent by that reference. It shows an earlier call in detail only to a person with a right to it.

**Host.** Its agent program gives [one session reference to the whole run](../how-to/langgraph-agent.md#4-send-the-_meta-with-the-fastmcp-client).

### Data that leave reststroke

**Risk.** The arguments of an accepted call go to the tool, and its results to the agent and its AI provider. The justification and the quoted text can hold data that the requester can read but the person who decides cannot. The details of a refusal can quote what a person who sees more has read. The requester reads them in "In my name" and on the page of the call, with the name of the person who refused.

**reststroke.** Of a refusal by a person, the agent gets [one of four codes](../reference/reason-codes.md#a-person-decides-a-call) and never the details. reststroke sends nothing to its maintainers, and [Personal data](../how-to/personal-data.md) gives these flows.

**Host.** It chooses [its AI provider](../how-to/host-advice.md#the-ai-provider) by its own rules.

## Tools, keys and rights

### Leak through the read tools

**Risk.** A read tool of the agent can return data that the requester may not see.

**reststroke.** It [gives each tool the requester](../how-to/host-advice.md#the-tool-finds-the-requester-in-the-meta-key) of the call, and leaves the filter of the reads to the host.

**Host.** Its read tools [return only what the requester can see](../how-to/host-advice.md#the-reads-stay-within-the-rights-of-the-requester), also when another person accepts a call above the rights of the requester.

### Tools called with no person

**Risk.** reststroke checks only the calls through the {term}`gate`. With a tool outside it, a booby-trapped text can make an agent send private data out with no human ([the lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/)).

**reststroke.** No "accept" rule applies to a tool marked "may send data out".

**Host.** A tool outside the gate [has no side effect and sends nothing out](../how-to/host-advice.md#tools-that-send-data-out-and-the-system-prompt) of the host. The system prompt holds no secret and no access rule ([OWASP LLM07](https://genai.owasp.org/llmrisk/llm072025-system-prompt-leakage/)).

### Approval does not replace authorization

**Risk.** An approval of a person could stand in for the check of the rights.

**reststroke.** Django checks the rights, never the agent, as [OWASP LLM06](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/) advises.

**Host.** Its tools also [check what the requester may reach](../how-to/host-advice.md#the-tool-refuses-a-target-record-that-the-requester-cannot-see).

### Requests that reach a tool server

**Risk.** An agent could use the resources or the prompts of a {term}`tool server`. A tool server could ask the model of the agent for a text.

**reststroke.** The gate [sends a tool server only](../adr/004-gate-interface.md#the-forward) the tool list and the accepted calls, and refuses each other request. It offers no sampling, elicitation or roots.

**Host.** Nothing.

### Tool definitions

**Risk.** A tool definition is untrusted, and a tool server can change a tool at any time. A version added after the last tool list can run before reststroke stores it and a person reviews it.

**reststroke.** No part of a definition, its annotations included, lets a call pass. A change, seen at the next `tools/list`, [makes it](../adr/004-gate-interface.md#the-tool-report) a {term}`tool to review`.

**Host.** A person who may write rules on the tool [reviews each change](../how-to/operator-tasks.md#a-tool-that-changes).

:::{dropdown} What a tool server gets in the `_meta`
The gate [empties the `_meta`](../adr/004-gate-interface.md#the-forward) of the agent, and sets there the requester and the {term}`stable identifier` of the call.
:::

### Tool keys

**Risk.** A tool with a route around the gate, or a key outside the secret store of the host, is not protected.

**reststroke.** Only the gate reads the {term}`tool keys <tool key>`, from this store. Django never sees a key, so a broken-into Django gives no key and no route to the tools.

**Host.** It keeps each tool key in its store, and gives each gate [only the keys that its agents need](../how-to/host-advice.md#one-gate-for-each-trust-level). It [ends a key that leaked](../how-to/operator-tasks.md#a-leaked-tool-key).

### Static keys

**Risk.** The gate and each agent prove who they are with a static bearer key, with no mutual TLS in either mode.

**reststroke.** It checks the agent key of each call. In sign-in mode, the gate also checks the token of the user, and the agent key goes [only in the `_meta`](../adr/007-gate-sign-in.md#where-the-token-and-the-key-go) of each call.

**Host.** It keeps each key secret, and [ends a key that leaked](../how-to/operator-tasks.md#a-leaked-agent-key).

:::{dropdown} Where each key goes
In key mode, the agent sends its key on each HTTP request, and the gate asks reststroke before it reads the request. Outside sign-in mode, reststroke uses no OAuth 2.0.
:::

### The gate key

**Risk.** Whoever reads the key file of a gate acts as that gate toward reststroke. By {term}`call id`, they read the server, the tool, the arguments and the requester of each accepted call not yet forwarded. No {term}`audit entry` records the read.

**reststroke.** It keeps only the SHA-256 hash of each {term}`gate key` ([`RESTSTROKE_GATE_KEY_HASHES`](../reference/settings.md#reststroke_gate_key_hashes)), so the Django settings hold no gate key.

**Host.** It keeps the key file secret on the machine of the gate, and [ends a key that leaked](../how-to/operator-tasks.md#a-leaked-gate-key).

:::{dropdown} Why a gate key reads the content of a call
The gate needs the content [to run a call that it no longer keeps](../adr/004-gate-interface.md#the-later-answer-the-gate-polls).
:::

### The handle secret

**Risk.** Whoever holds the {term}`handle secret` of a gate and an agent key can make handles for the calls whose content they know. They take the results once a person accepted the calls.

**reststroke.** Without the secret, nobody makes or changes a {term}`handle`. reststroke never gets it, so a broken-into reststroke cannot make one, and a new secret [drops every handle](../adr/004-gate-interface.md#the-handle-of-the-gate).

**Host.** It keeps the secret with the tool keys, and [puts a new one on each gate](../how-to/operator-tasks.md#a-leaked-handle-secret) after a leak.

### The refusal codes about a person

**Risk.** In key mode, whoever holds an agent key can name any requester. They must not learn the account state or the rights of a person whom the agent does not serve.

**reststroke.** The agent gets [a code that tells a fact about a person](../reference/gate-interface.md#the-codes-that-the-agent-gets) only when its list names that person, else `not_allowed`. An administrator sees the stored code.

The inbox shows the label of the code that the agent gets, to the requester and to the persons who decide. So some labels tell that a person lost a right, or has none at the level of the call, with no number. When the list does not name each person concerned, the label is "Not allowed, see the audit".

**Host.** Nothing.

## Rules

### Rules on one argument

**Risk.** A rule compares one named argument, with one of the [comparisons](../reference/rules.md#the-comparisons). It cannot test a pattern, a date or two arguments together, and an attacker can shape a text for "ends with". For a "refuse" rule on the texts that do not end with `@company.example` and `@partner.example`:

| Case | What happens |
|---|---|
| A list of addresses, `x@outside.example, y@company.example` | It ends with an allowed text, so the rule does not refuse it. |
| A text of the rule with no `@`, as `company.example` | `x@evilcompany.example` also ends with it, so the rule does not refuse that address. |
| The domain in capitals, `x@COMPANY.EXAMPLE` | It is the domain `company.example`, so the rule does not refuse it. `x@OUTSIDE.EXAMPLE` is refused. |
| A display name, `Name <x@outside.example>` | It ends with `>`, so the rule refuses it, and also `Name <y@company.example>`, an address of the company. |

**reststroke.** A missed call goes on to the other rules, and "ends with" cannot accept. On a tool marked "may send data out", it then waits for a person. The comparison reads the whole text, not the address that a tool reads.

**Host.** It writes each text of "ends with" with its `@`, and marks a tool that sends messages as "may send data out". For exact bounds, its tool takes the amount as a text.

:::{dropdown} Numbers and dates
The bounds read the argument as a number ([The reading of a number](../reference/rules.md#the-reading-of-a-number)). A JSON number with a point or an exponent becomes the nearest float, so `0.1000000000000000000001` equals a bound of `0.1`. A rule tests no date, because a tool declaration has no date type.
:::

### The right of an agent to a tool

**Risk.** An agent with no right to a tool is not refused for that reason, because a person may still accept the call.

**reststroke.** A "refuse" rule refuses its call as for any agent. An "accept" rule does not pass it: the call waits for a person, and its audit entry cites the rule with the code `agent_without_right`.

**Host.** It puts in the {term}`tool list <tool list of an agent>` of each agent only the tools that it needs.

## After a person accepts

### Window on the rights

**Risk.** A datum on which the rights rest can change between the last check and the run ([CWE-367](https://cwe.mitre.org/data/definitions/367.html)). So can a rule that raises the sensitivity level or the {term}`number of approvals` of the call.

**reststroke.** It checks the rights again just before the gate forwards a call, so the window is short. A "refuse" rule activated after the arrival does not stop the call. A person refuses it while it waits, and a stop of the agent refuses it until its forward.

**Host.** Its tool checks [what the requester may reach](../how-to/host-advice.md#the-tool-refuses-a-target-record-that-the-requester-cannot-see) when it runs the call. No setting shortens the window.

### At most once

**Risk.** When a tool server does not answer a forwarded call, or gives [a result that is not final](../adr/004-gate-interface.md#the-outcome), the call may have run or not.

**reststroke.** The gate does not send the call again, and the call gets the {term}`outcome "unknown"` after [`RESTSTROKE_OUTCOME_SECONDS`](../reference/settings.md#reststroke_outcome_seconds). A handle works once.

**Host.** Its tool [keeps the stable identifiers that it ran](../how-to/host-advice.md#the-tool-drops-a-call-that-it-already-ran), to tell whether a call with the outcome "unknown" ran.

:::{dropdown} A come back after the forward, and a restart
A {term}`come back` after the forward gets `no` with an empty reason.

The gate keeps no waiting call: [the handle](../adr/004-gate-interface.md#the-handle-of-the-gate) that the agent holds carries, sealed, the call id, two digests and the {term}`deadline`. So [a restart or a deploy of the gate](../how-to/operator-tasks.md#a-restart-of-the-gate) loses no waiting call, when the gate reads the same handle secret.
:::

### A renamed requester

**Risk.** A person whose user name changes between the {term}`arrival` of a call and its run gets `call_changed`, and the call does not run. A rename between the check of the gate and the forward leaves the call `forwarded`, though it never ran ([The forward](../adr/004-gate-interface.md#the-forward)).

**reststroke.** The [handle covers the requester](../adr/004-gate-interface.md#the-handle-of-the-gate), and the gate cannot tell a rename from a change of the call.

**Host.** It renames a user when no call of theirs is open (pending, or accepted and not yet run), or the agent makes the call again.

:::{dropdown} Why the handle covers the requester
A broken-into reststroke then cannot change the requester that the tools trust.
:::

### A changed call stays accepted

**Risk.** At the come back, the server, the tool, the arguments or the requester can differ from those of the handle. The call then does not run but stays `accepted`.

**reststroke.** The agent gets `call_changed`, the tool gets nothing, and a WARNING line of the gate names the call.

**Host.** A person sees such a call as accepted, so the host [reads the WARNING lines](../how-to/send-the-logs.md#find-the-code-of-a-problem) `call_content_changed`.

:::{dropdown} Why the call keeps its status
The gate [checks the call](../adr/004-gate-interface.md#the-handle-of-the-gate) before it asks the forward, so reststroke records nothing for a call that this check stops. The call never expires, because only a `pending` call expires.
:::

(limits-of-the-gate-and-of-the-interface)=

## Running reststroke and the gate

### Django down

**Risk.** While Django is down, the gate {term}`fails closed <fail closed>`: no tool behind it is available. The persons who decide cannot use the inbox or the admin.

**reststroke.** A new call gets `no_answer`, and a call that waits keeps waiting. Once Django answers again, the agent gets its answer [with the same handle](../how-to/operator-tasks.md#django-is-down).

**Host.** It starts Django again, with nothing to do on the gate.

### Scheduled command

**Risk.** Without the cron line of `expire_calls`, a pending call past its deadline [keeps its status](../getting-started/install.md#expire-calls-and-send-reminders-every-minute), and a waiting call gets no {term}`reminder`. The open calls of an ended agent key also stay open to a decision.

**reststroke.** The deadline still holds, so the gate answers `call_expired`. An accepted call whose agent comes back after the deadline is not forwarded and keeps the status "accepted", with no signal `call_refused`. The page of the call, in the inbox and in the admin, says "Accepted, never went out"; the lists, and in the admin the stored status under the sheet, still say "Accepted".

**Host.** It runs [`expire_calls`](../how-to/scheduled-jobs.md#expire_calls) every minute, a mandatory step of the installation.

### Retention

**Risk.** The content of a call can hold personal data: its arguments, justification, quoted text, message of the requester and details of a refusal. reststroke sets no duration and deletes nothing by itself.

**reststroke.** The audit keeps only the proof, and the content lives on the call and its decision. After [`RESTSTROKE_CONTENT_RETENTION_DAYS`](../reference/settings.md#reststroke_content_retention_days), [`empty_content`](../how-to/scheduled-jobs.md#empty_content) [empties these fields](../how-to/personal-data.md#empty-the-content-fields), and the audit stays complete.

An emptied call keeps its {term}`origin reference`, who requested it, who accepted it, and when. A call that stays accepted because it never ran keeps its content until `purge_audit` removes the call.

**Host.** It sets the {term}`retention`, runs `empty_content` on a schedule, and removes the old audit records with [`purge_audit`](../how-to/scheduled-jobs.md#purge_audit). See [GDPR, article 5(1)(e)](https://gdpr-info.eu/art-5-gdpr/) and [article 25(2)](https://gdpr-info.eu/art-25-gdpr/).

### The technical team

**Risk.** A developer can bypass reststroke on purpose: the audit is protected in the ORM and the admin, not against raw SQL.

**reststroke.** It assumes a sensible and responsible technical team, and protects against the errors of the users and of the agent.

**Host.** On PostgreSQL, it can make the database refuse a change with a [role that cannot change the audit](../how-to/audit-database-role.md).

### Users cited by the audit

**Risk.** The deletion of a user whom the audit cites would remove a part of the proof.

**reststroke.** The foreign keys of the audit to the user model use `PROTECT`, so the deletion fails ([The audit cites by reference](../adr/003-reststroke-storage.md#the-audit-cites-by-reference) in ADR-003). The audit keeps no copy of the name or the email.

**Host.** It deactivates a person who leaves, as the [Django docs](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.models.User.is_active) recommend, or [anonymizes them in place](../how-to/personal-data.md#erase-a-user).

### No TLS in the gate

**Risk.** The gate serves plain HTTP, so across machines a link is as safe as the TLS proxy or the VPN in front of it. Traffic recorded today could be read once its key exchange falls. The agent also sends the tool arguments and results to its model provider, on a link that reststroke does not control.

**reststroke.** The gate gives no TLS: a reverse proxy in front of it does.

**Host.** It sets the hybrid key exchange `X25519MLKEM768` in that proxy and [checks the group](../how-to/gate-on-other-machines.md#check-that-it-works).

### MCP revisions

**Risk.** A tool server that agrees on another {term}`MCP` revision loses its tools at the gate, and a change of revision can put tools to review.

**reststroke.** The gate speaks to each tool server the one revision that the host names, and [refuses a server](../adr/004-gate-interface.md#the-forward) that agrees on another. From an agent, it accepts only the revisions that the tests run.

**Host.** It [sets `mcp_revision`](../how-to/gate-and-agent.md#3-write-the-config-file-of-the-gate) for each tool server, and changes it when the tool server changes.

### No tracing

**Risk.** The gate makes no OpenTelemetry span and passes no trace context to a tool server, so a trace of the agent stops at the gate.

**reststroke.** It [turns off the telemetry of FastMCP](../reference/gate-behaviour.md#the-settings-of-fastmcp) in the gate, which would pass the trace context of the agent on.

**Host.** It follows a call through the [logs of the gate](../how-to/send-the-logs.md#2-set-the-logs-of-the-gate).

### A restore of the database

**Risk.** The restored database forgets that a call ran after the backup point. The gate keeps no trace of a used handle, so a call could run twice.

**reststroke.** A new handle secret drops every handle. The agents then get `unknown_handle` for the calls that waited, and must send them again.

**Host.** At each restore, it [gives each gate a new handle secret](../how-to/operator-tasks.md#a-restore-of-the-database) before the gate starts again.

### The MCP sessions

**Risk.** The gate keeps the MCP session of each agent in the memory of its process, so a restart ends the sessions.

**reststroke.** The handles survive the restart: the agent program opens a new connection, and its [handles still work](../how-to/operator-tasks.md#a-restart-of-the-gate).

**Host.** With several instances of a gate, its [routing keeps each session](../how-to/gate-on-other-machines.md#5-run-the-gate-with-a-restart-policy) on its instance.

## Sign-in mode

### Plain HTTP on one machine

**Risk.** An `http` URL for the {term}`authorization server`, its keys or the gate leaves the tokens readable on the network. MCP requires HTTPS.

**reststroke.** The gate [refuses such a URL at start](../adr/007-gate-sign-in.md#plain-http-for-one-machine), unless `[sign_in]` sets `allow_plain_http = true`, which writes one WARNING for each `http` URL.

**Host.** It sets `allow_plain_http` only on one machine, and elsewhere [sets up the sign-in mode for production](../how-to/sign-in-production.md).

### No revocation check

**Risk.** The gate does not ask the authorization server whether a token was revoked, so a token stays valid until its `exp`.

**reststroke.** It refuses the calls of a person who is deactivated or off the list of the agent, whatever their token. It checks at the arrival and again before a waiting call runs.

**Host.** It gives the access tokens a [short life](../how-to/sign-in-production.md#a-short-access-token-life), and [cuts an access at once](../how-to/sign-in-production.md#when-a-person-or-an-agent-program-must-lose-access-at-once) when it must.

### The authorization server down

**Risk.** A token signed with a key that the gate has not cached gets 401 until the server answers again. A token signed with a key that the server added less than 30 s ago can also get 401.

**reststroke.** The gate fetches the keys again at most once every 30 s, a failed fetch included.

**Host.** It publishes a new signing key at least 30 s before it signs tokens with it.

:::{dropdown} When the gate fetches the keys
The gate fetches the keys at the first request after a start, for an unknown `kid`, or for a cache older than one hour.
:::

### A removed signing key

**Risk.** The gate keeps the signing keys for one hour after its last good fetch. A key that the authorization server removes thus still passes tokens for up to one hour.

**reststroke.** A good fetch replaces the keys earlier, and a restart of the gate drops them.

**Host.** After it removes a key that leaked, it restarts each gate.

## Regulatory position

reststroke is a component and makes no claim about a legal text: [the guarantees map](guarantees-map.md#regulatory-position) gives the dates and the articles.

## Sources

- [OWASP LLM06, Excessive Agency](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/)
- [OWASP LLM01, Prompt Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/)
- [Django, `is_active`](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.models.User.is_active)
- [Django, `User.has_perm`](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.models.User.has_perm)
- [Willison, The lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/)
- [OWASP LLM07, System Prompt Leakage](https://genai.owasp.org/llmrisk/llm072025-system-prompt-leakage/)
- [OWASP LLM05, Improper Output Handling](https://genai.owasp.org/llmrisk/llm052025-improper-output-handling/)
- [Embrace The Red, hidden Unicode tags](https://embracethered.com/blog/posts/2024/hiding-and-finding-text-with-unicode-tags/)
- [CWE-367](https://cwe.mitre.org/data/definitions/367.html)
- [Django, admin](https://docs.djangoproject.com/en/6.1/ref/contrib/admin/)
- [GDPR, article 5](https://gdpr-info.eu/art-5-gdpr/)
- [GDPR, article 25](https://gdpr-info.eu/art-25-gdpr/)

## See also

- [How it works](how-it-works.md): the checks of a call, and who may decide it.
- [Rules](../reference/rules.md): what a rule compares, and how it reads a number.
- [Gate interface](../reference/gate-interface.md): the answers and the codes that the agent gets.
