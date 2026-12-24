# Glossary

The words that the README and the pages of this site use, in alphabetical order. Each entry gives the meaning in short and links the page that gives the details.

```{glossary}
above the rights
  The state of a call whose requester has no right to make calls to its tool. It is stored and goes on, another person than the requester decides it, and a daily limit applies. The list of the inbox marks it "Above the rights of the requester"; see [Give the rights](../how-to/add-a-tool.md#6-give-the-rights).

agent
  The AI program of the host. It runs outside Django and acts for a requester; see [Human-in-the-loop approval](../explanation/how-it-works.md#human-in-the-loop-approval).

approvals needed
  The number of different persons who must accept a call before it is forwarded: a whole number from 1. A call gets the highest among the number of its tool and the numbers of the "ask" rules that match it, fail on it or miss their argument, and no change lowers it below the number of its arrival. When fewer persons than this number, superusers included, may decide the call, nobody can accept it and it waits until its deadline; see [Rules and requester rights](../explanation/how-it-works.md#rules-and-requester-rights).

arrival
  The request with which the gate gives a new call to reststroke, before any person sees it. reststroke checks the call and answers at once, or stores it as waiting; see [The arrival](gate-interface.md#the-arrival).

audit entry
  The record that each status change of a call gets. The models and the admin of reststroke refuse to change it, and refuse to delete it except the command `purge_audit` ([Remove the old audit records](../how-to/operator-tasks.md#remove-the-old-audit-records)); see [Two-person activation, append-only audit](../explanation/how-it-works.md#two-person-activation-append-only-audit).

deadline
  The time before which a person who decides must accept or refuse a call that waits. Past the deadline, the call gets no; see [Human-in-the-loop approval](../explanation/how-it-works.md#human-in-the-loop-approval).

decision view
  The page of one call, in the inbox and in the admin, where a person compares the request of the requester with the call of the agent and decides; see [Decide calls in the inbox](../how-to/decide-calls-in-the-inbox.md#2-read-the-call).

fingerprint
  A SHA-256 digest of the call. Before the gate sends an accepted call, reststroke compares the fingerprints; see [The exact call, at most once](../explanation/how-it-works.md#the-exact-call-at-most-once).

forward
  The request that the gate sends to reststroke when it holds an accepted call and is about to run it; see [The forward](../adr/004-gate-interface.md#the-forward).

gate
  A separate process that holds the keys of your tools. The agent sends each tool call to it, and it asks your Django project if the call may pass; see [How it works](../explanation/how-it-works.md).

handle
  The sealed value that the gate gives the agent for a call that waits. It carries what the come back checks, so the gate keeps nothing for the call, and a restart of the gate keeps it. The agent gives it back to come back for the answer, and it lives until the deadline of the call; see [The handle of the gate](../adr/004-gate-interface.md#the-handle-of-the-gate).

inbox
  The pages where a person who decides accepts or refuses a call that waits; see [Decide calls in the inbox](../how-to/decide-calls-in-the-inbox.md).

kind of work
  A name from one list that an administrator writes, such as "Fetch data" or "Pay", given to each tool so that the calls to decide show by kind. It gives no right and changes no answer of the gate; a tool with none has "no kind". A rule text can give the calls that cite it another kind; a call keeps the kind that it had at its arrival. A kind and a tool each have a text "what to check", written by an administrator, that the decision view shows to the person who decides. See [Add a tool, step 4](../how-to/add-a-tool.md#give-the-tool-a-kind-of-work).

MCP
  The Model Context Protocol. The gate speaks it to an agent and to each tool server; see [Limits of the gate and of the interface](../explanation/security-model.md#limits-of-the-gate-and-of-the-interface).

outcome "unknown"
  The outcome that a call gets, after a delay, when the gate reports none, for example because the tool server gives no final result to the forwarded call: the call may have run or not. The gate does not send the call again; see [The exact call, at most once](../explanation/how-it-works.md#the-exact-call-at-most-once).

person who decides
  A user with a right to decide on the tool of a call that covers its sensitivity level, or a superuser, who accepts or refuses the call while it waits; see [Human-in-the-loop approval](../explanation/how-it-works.md#human-in-the-loop-approval).

personal rule
  The rule that a person makes with the box "Do not ask me again for this tool" when they accept their own call. It accepts only their later calls to that tool, and acts after a second person activates it; see [Decide calls in the inbox, step 4](../how-to/decide-calls-in-the-inbox.md#4-do-not-ask-me-again).

prompt injection
  An instruction hidden in a document that makes the agent act, for example send your data out. reststroke has no detection of prompt injection; see [Security model](../explanation/security-model.md).

reason code
  The short, stable word that an audit entry stores to say why a call got its status, such as `refused_by_rule`. Each one has a label that the admin and the inbox show; see [Reason codes](reason-codes.md).

requester
  The user of your Django project in whose name the agent makes a call; see [Human-in-the-loop approval](../explanation/how-it-works.md#human-in-the-loop-approval).

rule
  A text that you write, or a personal rule that a person makes for their own calls to one tool. It accepts or refuses a call at once, and the strictest rule wins when several apply; see [Rules and requester rights](../explanation/how-it-works.md#rules-and-requester-rights).

rule in observation
  A rule that does not decide a call: the audit entry says what the rule alone would have done, except that an "accept" rule that the tool or the call would keep from passing the call gets `observed_accept_waits` (the codes that start with `observed_`), and the call is decided as if the rule were not there; see [Reason codes](reason-codes.md#a-rule-decides-or-observes-a-call).

"sends data out"
  The mark of a tool whose call can send your data out; a new tool has it by default. No rule can accept a call to such a tool: only a person can let it pass; see [Exfiltration mitigation](../explanation/how-it-works.md#exfiltration-mitigation).

sensitivity level of the call
  A whole number from 0 that a call gets at its arrival, the highest level of the "ask" rules that match it, fail on it or miss their argument; 0 when none does. It says who may decide the call: a right to decide covers the calls up to its own level. A rule activated while the call waits can raise the level that this check uses, and no rule lowers it below the level of the arrival. Only an "ask" rule has a level, 0 by default, and a rule that lowers it needs a superuser to activate it; see [Rules and requester rights](../explanation/how-it-works.md#rules-and-requester-rights).

session
  The name that an agent gives to a run of its work, sent as `session_reference` with each call. The decision view lists the earlier calls of the same session; see [The arrival](gate-interface.md#the-arrival).

superuser
  A user for whom `has_perm()` always returns true, so a superuser can decide any call, even their own; see [Security model](../explanation/security-model.md).

target
  An argument that a tool declares as the name of a record. reststroke checks that the requester may see the record, and the agent gets `target_not_visible` when not; see [Set the visibility when an argument names a record](../how-to/add-a-tool.md#3-set-the-visibility-when-an-argument-names-a-record).

tool call
  The request that an agent sends to the gate to use a tool; see [How it works](../explanation/how-it-works.md).

tool key
  The key of a tool. Only the gate holds it: no tool key reaches the agent or reststroke; see [Tool keys in the gate, fail closed](../explanation/how-it-works.md#tool-keys-in-the-gate-fail-closed).

tool report
  The request with which the gate gives reststroke the definition of each tool of a tool server, on each `tools/list`. A new or changed definition puts the tool "to review"; see [The tool report](gate-interface.md#the-tool-report).

tool server
  The server that holds the tools, behind the gate. The gate sends it the tool key in each request; see [Run the gate and add an agent, step 3](../how-to/gate-and-agent.md#3-write-the-config-file-of-the-gate).

two-person activation
  A second person activates each new rule text, and a superuser may activate their own text; only a superuser activates a text that can lower a sensitivity level or a number of approvals; see [Two-person activation, append-only audit](../explanation/how-it-works.md#two-person-activation-append-only-audit).
```
