# How it works

An AI agent that calls tools can act on your systems: read data, send messages, change records. With reststroke, the agent sends each tool call to the gate, a separate process that holds the keys of your tools, and the gate asks your Django project if the call may pass. A rule that you write accepts or refuses the call at once, or the call waits until a person with the right to decide sees its exact arguments and accepts or refuses it. The gate sends only an accepted call to its tool. Each status change of a call gets an audit entry.

![Activity diagram of the path of one tool call, in key mode and in sign-in mode, with one lane for each part and the key that each part holds (the gate holds the handle secret; only the gate reaches the tool servers, a requirement of the host), the open of the handle at the come back with its unknown_handle outcome, the check of the content with its call_changed outcome, the new handle of a first call and the same handle of a come back when the call waits again, and the check of the requester before the call to the tool with its own call_changed outcome](../diagrams/call-path-activity.drawio.png)

## Human-in-the-loop approval

The agent is your AI program. It runs outside Django and acts for a **requester**: the user of your Django project in whose name it makes the call, from the users and groups that the agent may act for. The agent sends each tool call to the gate, with its own key. The gate asks reststroke, which checks the keys, the call and the rights of the requester. A check or a rule answers at once. If not, the call waits for a **person who decides**: a user with the right to decide the calls to that tool, who accepts or refuses it before its deadline. Past the deadline, the call gets no. reststroke checks the call and the rights again before the gate sends an accepted call to its tool.

The approval built into an agent framework can let a call run with no person. For example, under the policy `auto` of Claude Managed Agents, the server lets a call run when it finds it safe: *"No person reviews a call that the server allows, and its effects might not be reversible."* The same page says: *"`auto` is not a human checkpoint."* ([Claude Managed Agents, permission policies](https://platform.claude.com/docs/en/managed-agents/permission-policies#let-the-server-evaluate-each-call-with-auto)). reststroke ships no adapter for Claude Managed Agents.

## Exfiltration mitigation

An instruction hidden in a document asks the agent to send your data out. The agent obeys: it asks a tool that sends messages to send your list of clients to an outside address. Mark that tool "sends data out", and no rule can accept a call to it: only a person can let it pass. The person sees the exact arguments next to the message of the user, as the agent passed it on, and refuses. The tool never gets the call.

When the tool list that the gate gets shows a changed definition of a tool, no rule accepts a call to that tool until a person reviews the new definition.

A new tool is marked "sends data out" by default.

A tool can also ask for several approvals: its number of approvals, 1 by default, is the number of different persons who must accept a call before it is forwarded. A person who accepted a call cannot accept it again, and one refusal refuses the call. No "accept" rule passes a call to a tool whose number is above 1, because a rule is not a person: the call waits for persons, with the code `several_approvals`. The arrival copies the number onto the call, and a call needs the larger of its number and the number of its tool now, so a raise also covers the calls that wait and a drop does not lower them. A person who may change the tool can raise the number; only a superuser can lower it, and each change is recorded. If the number rises after a call was accepted and before it is forwarded, the forward refuses the call with `several_approvals`, and the call does not wait again.

## Rules and requester rights

Routine calls do not wait for a person. A rule accepts at once the calls to a read tool that the requester has the right to use and that is on the tool list of the agent, up to the daily budget that you give it, if you give one; past the budget, the next calls of the day wait for a person.

A rule covers every call to its tool, or the calls whose argument has exactly a given text, or ends with one of a list of texts, or is a number that is at most, at least, or between bounds (a bound counts as inside). For example, a "refuse" rule on the argument `to` with the comparison "ends with", the choice "does not match" and the texts `@company.example` and `@partner.example` (one on each line) refuses each call that sends a message to another domain. A rule of that comparison cannot have the effect "accept". The argument of a comparison with bounds is a JSON number or a text of digits with no leading zero (`"12.50"`); any other value makes the call wait for a person, and only "between" can have the effect "accept" ([Rules on one argument](security-model.md)).

A rule can also cover one person: a personal rule has a person, and it decides the calls of this requester only; the calls of everyone else ignore it. A personal rule has the effect "accept", no argument and no budget, and the person is its author; the rule admin refuses a change of its text that gives it another effect, an argument or a budget. Like any "accept" rule it acts only after a second person activates it, and it never accepts a call to a tool marked "sends data out", to a tool to review or to a tool that needs several approvals, and the person who accepts such a call is not offered it. The other rules above (the rules that a writer adds in the admin) have no person and cover every requester.

When several rules apply to a call, the strictest wins: "refuse" first, then a rule that cannot compare its argument (the call waits), then "ask", then "accept". No rule accepts a call above the rights of the requester: an "accept" rule leaves such a call waiting for a person.

## The exact call, at most once

What the person accepted is what goes out, at most once. reststroke keeps the fingerprint of the call that the person accepted. The gate sends that exact call to its tool at most once, and a call that changed after the acceptance does not go out. When its server, tool, arguments or requester changed, the gate finds it at the come back, because the handle holds a digest of them: the agent gets `call_changed`, and the call stays accepted. When another value that the person saw changed (the message, the justification, the evidence or the deadline), or the call changed between this check and the forward, reststroke finds it at the forward: the call waits again, and a person can only refuse it.

The fingerprint is a SHA-256 digest of the call. Before the gate sends an accepted call, reststroke compares the fingerprints and checks the rights of the requester again, in one transaction under a row lock. When the tool server does not answer, the gate does not send the call again, because the call may have run or not, and a second send would be an action that no person accepted. The call then gets the outcome "unknown" after a delay.

## Tool keys in the gate, fail closed

Your agent holds no tool key. Only the gate holds the keys of the tools, and no tool key reaches the agent or reststroke. Django keeps only the hashes of the keys of the gate and of each agent. In the demo, the agent shares a network only with the gate, and a script checks that it reaches the gate and not the tools, the web app or the database.

While your Django project does not answer, no call passes the gate: the gate refuses a new call (a timeout, a closed port or an error of reststroke is a refusal), and a call that waits keeps waiting. The [Security model](security-model.md) gives this limit.

## Two-person activation, append-only audit

A second person activates each new rule text. A rule that a person adds or edits in the admin acts only after a second person activates it, and so does the personal rule that a person makes with the box "Do not ask me again for this tool" when they accept their own call: the author of that rule cannot activate it, and until a second person does, their calls wait. A superuser may activate their own text, and the record of the activation marks it. Deleting a rule needs no second person; only a superuser deletes a "refuse" or "ask" rule in force. A personal rule is deleted, whether it waits or is in force, by its person on the page "My rules" of the inbox, by a person with the right to write the rules of its tool, or by a superuser, and nobody else; its versions and activation records stay, because an audit entry may cite them. The models and the admin of reststroke refuse to change or delete the activation records and the audit entries.
