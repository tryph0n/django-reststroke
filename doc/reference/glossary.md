# Glossary

The words of this site and of the README, in alphabetical order, each with a short meaning and a link to its details.

```{glossary}
above the rights
  A call whose requester may not use its tool, marked "Above the rights of the requester" in the inbox. Only another person may decide it; see [The rights](../how-to/add-a-tool.md#6-give-the-rights).

activation by another person
  Another person activates each new rule text before it acts, or a superuser activates their own text; see [Activation by another person](../explanation/how-it-works.md#activation-by-another-person-append-only-audit).

agent
agent program
  The AI program of the host, outside Django, that sends tool calls to the gate for a requester. It holds its agent key and, in sign-in mode, a token; see [How it works](../explanation/how-it-works.md#human-in-the-loop-approval).

agent key
  The key of one agent, sent with each call. reststroke shows it once and keeps its hash; see [The agent key](../how-to/gate-and-agent.md#6-make-the-key-of-the-agent).

append-only
  Said of a record that reststroke never changes and deletes only in the purge, such as an audit entry; see [The audit](../explanation/how-it-works.md#activation-by-another-person-append-only-audit).

approvals needed
number of approvals
  How many different persons must accept a call before the forward, 1 by default; see [Several approvals](../explanation/how-it-works.md#several-approvals).

arrival
  The request with which the gate gives reststroke a new call, answered at once or stored as waiting; see [The arrival](gate-interface.md#the-arrival).

at most once
  The gate sends an accepted call to its tool once or not at all. It never sends it again, even when the tool server does not answer; see [The exact call](../explanation/how-it-works.md#the-exact-call-at-most-once).

audit entry
audit
  The append-only record that each status change of a call gets; see [The audit](../explanation/how-it-works.md#activation-by-another-person-append-only-audit).

authorization server
  The server where the end user signs in and that signs the tokens, Keycloak in the demo; see [Sign-in setup](../how-to/sign-in-production.md#what-the-authorization-server-must-give-the-gate).

call id
  The identifier of a call in reststroke, which the gate puts in the URLs of its later requests; see [The answer](gate-interface.md#the-answer).

come back
  The request of the agent program for the answer to a waiting call: the tool `reststroke-answer` with the handle; see [What comes back](../how-to/gate-and-agent.md#10-read-what-the-agent-gets-back).

comparison
  How a rule compares one argument of a call: exactly, by its end, or with bounds; see [The comparisons](rules.md#the-comparisons).

content emptying
  The command `empty_content`, which empties the arguments and texts of the finished calls older than the retention; see [Empty the content](../how-to/personal-data.md#empty-the-content-fields).

daily budget
  How many calls an "accept" rule may accept a day; the later calls of the day wait for a person; see [Rules](../explanation/how-it-works.md#rules-and-requester-rights).

deadline
  The time before which a person must decide a waiting call; past it, the call gets no; see [How it works](../explanation/how-it-works.md#human-in-the-loop-approval).

decision view
decision page
  The page of a call, in the inbox and admin, where a person compares the request with the call and decides; see [Read the call](../how-to/decide-calls-in-the-inbox.md#2-read-the-call).

details
details of a refusal
  The text that a person writes beside the reason of a refusal. The requester and the persons who can open the call read it; the agent never gets it; see [Accept or refuse](../how-to/decide-calls-in-the-inbox.md#3-accept-or-refuse).

effect of a rule
  What a rule does to its calls: "accept", "refuse" or "ask", which leaves them to a person; see [Rules](../explanation/how-it-works.md#rules-and-requester-rights).

fail closed
  Said of a check that holds or refuses the call on an error or a missing value, never passes it; see [Fail closed](../explanation/how-it-works.md#tool-keys-in-the-gate-fail-closed).

fingerprint
  A SHA-256 digest of the call, which reststroke compares before the gate sends an accepted call; see [The exact call](../explanation/how-it-works.md#the-exact-call-at-most-once).

forward
  The request of the gate to reststroke when it holds an accepted call and is about to run it; see [The forward](gate-interface.md#the-forward).

gate
  A separate process that holds the keys of your tools and asks your Django project if each tool call may pass; see [How it works](../explanation/how-it-works.md).

gate key
  The key that the gate sends to reststroke in each request, which reststroke keeps as a hash; see [The gate key](../how-to/gate-and-agent.md#1-make-the-key-of-the-gate).

handle
  The sealed value that the agent gets for a waiting call. It holds what the come back checks, so the gate keeps nothing and the handle outlives a restart; see [What the agent gets](gate-interface.md#what-the-agent-gets).

handle secret
  The secret, shared by all the gates of a host, that seals the handles; a new secret makes the old ones unknown; see [Leaked secret](../how-to/operator-tasks.md#a-leaked-handle-secret).

host
  The organization that installs reststroke in its Django project and runs the gate, the agents and the tool servers; see [Host advice](../how-to/host-advice.md).

inbox
  The pages where a person who decides accepts or refuses a call that waits; see [The inbox](../how-to/decide-calls-in-the-inbox.md).

justification
  A text from the model that the agent may send to say why it makes a call, shown as not verified; see [Read the call](../how-to/decide-calls-in-the-inbox.md#2-read-the-call).

key mode
  The mode of a gate with no `[sign_in]` table: the agent program proves itself with its agent key and names the requester. No token proves that this person asked; see [The requester](../explanation/security-model.md#the-requester).

kind of work
  A name that an administrator writes to group the calls to decide, which the list can filter by it; it gives no right. A call keeps the kind of its arrival, from the rule text that it cites, else from its tool; see [Kind of work](../how-to/add-a-tool.md#give-the-tool-a-kind-of-work).

main argument
  The one argument of a tool, chosen among its declared arguments, that an administrator marks as the one that matters most when a person decides a call. The decision page lists it first; see [Say what the tool does](../how-to/add-a-tool.md#say-what-the-tool-does-and-which-argument-matters-most).

"may send data out"
  The mark of a tool whose call can send your data out, on by default. No rule, only a person, lets such a call pass; see [Exfiltration](../explanation/how-it-works.md#exfiltration-mitigation).

MCP
  The Model Context Protocol, with which an AI program calls tools. The gate speaks it to the agent and to each tool server; see the [MCP specification](https://modelcontextprotocol.io/specification/2026-07-28) and [Gate guide](../how-to/gate-and-agent.md).

notification choice
  The events for which a person wants a message from the receivers of the host. It is "every event", or a list that can be empty; see [Tell the persons who decide](../how-to/tell-the-persons-who-decide.md#3-keep-the-persons-who-want-the-event).

open call
  A call that waits, or that a person accepted and the gate did not forward yet. A new agent key, the end of the key, a disabled agent or a requester who leaves the list refuses it for good; see [Disable an agent](../how-to/gate-and-agent.md#8-disable-an-agent).

origin reference
  The reference, of 1 to 255 characters, that finds the request again in the AI tool that sent the call; the audit keeps it; see [The arrival](gate-interface.md#the-arrival).

outcome
  What a forwarded call did, as the gate reports it. The pages call it the "result of the tool", and the stored field is `outcome`: `succeeded`, `failed`, or "unknown" with no report in time; see [The outcome](gate-behaviour.md#the-outcome).

outcome "unknown"
  The outcome of a forwarded call with no report from the gate in time. The call may have run or not, and is not sent again; see [The exact call](../explanation/how-it-works.md#the-exact-call-at-most-once).

own call
  A call that its requester decides. It is allowed unless it is above the rights, or the tool lets only some groups decide their own calls; see [The rights](../how-to/add-a-tool.md#6-give-the-rights).

person who decides
  A user whose right to decide on the tool covers the sensitivity level of the call, or a superuser; see [How it works](../explanation/how-it-works.md#human-in-the-loop-approval).

personal rule
  The rule that a person makes with the box "Do not ask me again for this tool". It accepts their later calls to that tool; see [Inbox, step 5](../how-to/decide-calls-in-the-inbox.md#5-do-not-ask-me-again).

precedent
  An earlier call to the same tool with the same value of an argument. It was accepted before the waiting call arrived, and the person who decides may decide it too; the page of a call says when there is none. Nothing stores it: the calls hold the answer; see [Inbox, step 2](../how-to/decide-calls-in-the-inbox.md#2-read-the-call).

prompt injection
  An instruction hidden in a document that makes the agent act, for example send your data out; see [Security model](../explanation/security-model.md#prompt-injection).

proposed rule
  A rule that the repeated decisions of persons on a tool could support. The inbox shows it and stores it nowhere; see [Write a rule from a proposal](../how-to/write-and-activate-rules.md#2-optional-write-a-rule-from-a-proposal).

purge
  The removal of the audit records older than the retention, by the command `purge_audit`; see [The purge](../how-to/personal-data.md#remove-the-old-audit-records).

quoted text
  A text from the model that the agent may send to support a call, shown as not verified. The page shows it after "It quotes this text:", under "The agent says", and the stored field is `evidence`; see [Read the call](../how-to/decide-calls-in-the-inbox.md#2-read-the-call).

reason of a refusal
  One of the four reasons that a person chooses when they refuse a call, and all that the agent gets of the refusal; see [A person decides a call](reason-codes.md#a-person-decides-a-call).

reason code
  The short, stable word in an audit entry that says why a call got its status, such as `deadline_passed`; see [Reason codes](reason-codes.md).

reminder
  The message that a waiting call gets once, before its deadline: `expire_calls` sends the signal `call_deadline_near` when half of the waiting time of the call has passed, or, with `RESTSTROKE_REMINDER_SECONDS` set, when the time left is at most that value (0 sends none). A call gets at most one; see [`RESTSTROKE_REMINDER_SECONDS`](settings.md#reststroke_reminder_seconds).

requester
  The user of your Django project in whose name the agent makes a call; see [How it works](../explanation/how-it-works.md#human-in-the-loop-approval).

retention
  How long the audit keeps its records, and a finished call its content, in whole days that the host sets; see [Scheduled jobs](../how-to/scheduled-jobs.md).

right to decide
  A group's right to decide the calls to one tool, up to its sensitivity level, 0 by default; see [The rights](../how-to/add-a-tool.md#6-give-the-rights).

rule
  A text that you write, or a personal rule, that accepts, refuses or leaves to a person the calls to one tool; see [Rules](../explanation/how-it-works.md#rules-and-requester-rights).

rule on trial
  A rule that decides no call, stored as the mode `observation`. The audit entry of the call says, with an `observed_` code, what the rule alone would have done; see [Reason codes](reason-codes.md#a-rule-decides-or-observes-a-call).

scheduled job
  A command that the host runs on a schedule: `expire_calls`, `purge_audit` or `empty_content`; see [Scheduled jobs](../how-to/scheduled-jobs.md).

sensitivity level of the call
sensitivity level
  The highest level of the "ask" rules on a call, 0 if none, stored at the arrival; a rule in force can raise it. A right to decide covers the calls up to its level; see [Sensitivity level](../explanation/how-it-works.md#sensitivity-level-who-may-decide).

session
  The name that an agent gives a run of its work; the decision view lists the earlier calls of the session; see [The arrival](gate-interface.md#the-arrival).

sign-in mode
  The mode of a gate with a `[sign_in]` table: the gate takes the requester from the token of the end user; see [Sign-in](../how-to/gate-and-agent.md#12-connect-an-authorization-server).

sign-in way
  How a person signed in to the host, an identity provider or a local password, which Django stores in the session as the authentication backend. The host may allow only some ways to open the pages of reststroke; a session from another way gets a 403 on each page, and its decisions are refused with `sign_in_way_not_allowed`; see [Choose the sign-in ways that open reststroke](../how-to/person-sign-in-ways.md).

stable identifier
stable id
  A random UUID of a call, never changed, with which a tool can drop a call that it already ran; see [Host advice](../how-to/host-advice.md#the-tool-drops-a-call-that-it-already-ran).

status of a call
status
  Where a call stands: `pending` while it waits, `accepted`, or one of the final `forwarded`, `refused` and `expired`. The pages call it the "decision" of the call, but `forwarded` and `expired` are not decisions, so the docs keep "status" for the stored field and its values; see [Five statuses, checked in one place](../adr/003-reststroke-storage.md#five-statuses-checked-in-one-place).

stop an agent
  To disable an agent, on its admin page or from the page of one of its calls. Its open calls are refused for good; see [Disable an agent](../how-to/gate-and-agent.md#8-disable-an-agent).

superuser
  A user for whom `has_perm()` returns true when active: they may decide any call, except their own call above their rights; see [Security model](../explanation/security-model.md#superusers).

target record
  The record that an argument names: the agent gets `target_not_visible` when the requester may not see it; see [Visibility](../how-to/add-a-tool.md#3-set-the-visibility-when-an-argument-names-a-record).

team manager
  A person named for a team in the admin, in "Team managers". They set the notification choice of each member, and see the decision counts of the team while [`RESTSTROKE_DECISION_COUNTS`](settings.md#reststroke_decision_counts) is on; see [Tell the persons who decide](../how-to/tell-the-persons-who-decide.md#3-keep-the-persons-who-want-the-event).

text in force
  The version of a rule that decides its calls, new at each activation of a waiting text; see [Rule activation](../how-to/write-and-activate-rules.md#3-activate-the-waiting-text).

token
  The access token of the end user, a JWT that the authorization server signs; see [ADR-007](../adr/007-gate-sign-in.md#where-the-token-and-the-key-go).

tool call
  The request that an agent sends to the gate to use a tool; see [How it works](../explanation/how-it-works.md).

tool key
  The key of a tool, which only the gate holds: no tool key reaches the agent or reststroke; see [Tool keys](../explanation/how-it-works.md#tool-keys-in-the-gate-fail-closed).

tool list of an agent
  The tools that an agent may call; an "accept" rule passes no call to a tool outside it; see [The rights](../how-to/add-a-tool.md#6-give-the-rights).

tool report
  The request with which the gate gives reststroke the tool definitions of a tool server at each `tools/list`. A new or changed one puts the tool "to review"; see [The tool report](gate-behaviour.md#the-tool-report).

tool server
  The server behind the gate that holds the tools and gets the tool key in each request; see [Gate config](../how-to/gate-and-agent.md#3-write-the-config-file-of-the-gate).

tool to review
  A tool whose definition is new or changed since its last review; no "accept" rule applies to it; see [Review the tool](../how-to/add-a-tool.md#5-review-the-tool).

waiting text
  A new text of a rule, which decides no call until another person activates it; see [Rule activation](../how-to/write-and-activate-rules.md#3-activate-the-waiting-text).
```
