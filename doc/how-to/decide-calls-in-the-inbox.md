# Decide calls in the inbox

For a {term}`person who decides`: read a call, compare what the {term}`requester` asked with what the agent sends, then accept or refuse it. This page gives the steps, what a mark or a status means, and what to do in each case. [The labels in French](#the-labels-in-french) are at the end of the page. To judge a call or to word a refusal, open the link "Help" of the inbox.

```{clip} accept-a-call
a person accepts a call that does what was asked.
```

What the clip shows: three calls wait for Bob, and in one an agent wants to issue a credit note of 120.00. Alice asked for one because of a late delivery, and the call names the same invoice and the same reason. Bob accepts the call, and the agent may make it once.

## Before you start

- A right to decide the calls to the tool. Who may decide which call is in [Give the rights](add-a-tool.md#6-give-the-rights).
- If a page that this guide names does not show for you, you lack its right.

## 1. Open the list of the calls to decide

Sign in and open the {term}`inbox` at the prefix that your host chose (for example `/inbox/`; see [Install in your project](../getting-started/install.md), step 3).

The tab "Calls to decide" shows the number of calls that wait for you, for example "Calls to decide (3)". A person who may decide no tool does not see it, and is sent to "Calls in my name".

The list is one table of all the calls that you may decide, and the sentence above it gives their number. The column "kind of work" ({term}`kind of work`) shows the kind of each call, or "No kind". With no choice, the oldest call comes first. To sort, click the header of a column; a second click reverses the order. The number sorts by number, the tool, the kind, the agent and the requester by text (without case and accents), and "arrived at" and "deadline" by date. The marks show in the cell of the tool, under its name and before the request, so a narrow screen shows them before any sideways scroll; they have no sort. Calls with equal values stay oldest first in both directions; a call with no deadline comes last, and a call with no kind comes first, in both directions. The sort is in the address of the page, so "Back to the calls to decide" gives the default order. A row can carry two red marks, "Marked "sends data out"" and "Above the rights of the requester". [The marks of a call](#the-marks-of-a-call) says when each shows and what to check.

A call can need several approvals, because its tool or a rule asks for them ({term}`approvals needed`): it waits for each acceptance. When you accepted such a call and it still waits for others, it leaves your list. You cannot accept it again, and your page of the call stays open for the refusal ([When you cannot accept](#when-you-cannot-accept)).

The list shows the calls as they were when the page loaded.

## 2. Read the call

Open a call with its number. The {term}`decision page` shows the exact arguments of the call, the reason why it waits, the requester and the agent. A hidden character shows in a visible form. The agent wrote much of the page, and no text that it wrote is verified. Read the whole page before you decide. The title gives the tool and the {term}`status <status of a call>`, and the line under it says if the requester is "named by the agent" or "proven by a sign-in".

- **Alerts** at the top, when they apply: the four marks of [The marks of a call](#the-marks-of-a-call).
- **Why the call waits**: the reason why a person must decide this call.
- **Compare the request and the call**: first "Message of the requester, sent by the agent", tagged "Not verified". Then "Call of the agent", tagged "What goes out if you accept" while the call waits: the arguments, which are what the agent will send. On a wide screen, the two are side by side. The texts "what to check", tagged "Written by an administrator", come before both when they are written, and say how to read the comparison.
- **Text of the agent**: the {term}`justification` and the {term}`evidence`, tagged "Written by the agent · not verified". The agent claims them; they can be false or empty.
- **Earlier calls in this session**: the calls before this one in the same {term}`session`. The status of a forwarded call also says what the tool did ([step 4](#4-after-the-decision)).

The arguments are the exact call that goes out: a decision carries the {term}`fingerprint` of what the page showed ([The exact call, at most once](../explanation/how-it-works.md#the-exact-call-at-most-once)). Who may decide, by {term}`sensitivity level` and group, is in [The level of a right to decide](add-a-tool.md#the-level-of-a-right-to-decide).

## 3. Accept or refuse

:::{warning}
The reason of a refusal goes to the agent as you write it, and can reach the provider of its model. The requester reads it in "Calls in my name", with your name. Write nothing in it that you want to keep from them.
:::

The box "Your decision" is on the right of the page, or under the text on a narrow screen. While the call waits, it shows the {term}`deadline`. A call that is not accepted by its deadline expires and does not go to its tool, also when it has only a part of its approvals.

To accept, press "Accept this call". The call goes as it is, with the arguments of the comparison. When the call needs more approvals, it waits for the others. Once the call is accepted, you cannot withdraw your acceptance.

Until its forward, a stop of the agent or a check of the forward can still refuse it. The gate sends an accepted call to its tool when the agent {term}`comes back <come back>` for the answer ([Gate interface](../reference/gate-interface.md#the-forward)).

To refuse, write a reason in the field "Reason (sent back to the agent with the refusal)" and press "Refuse this call". A refusal with an empty reason, or only white space, is not sent.

### When the call changes while you read it

When the status in the title says "Pending · content changed", press "Show the call as it is now", read the new content, then decide. The button decides nothing.

The page then comes back with the new content and the reason that you typed. A content that differs from the one at the arrival is a case of [When you cannot accept](#when-you-cannot-accept), so the page offers only the refusal.

A refusal that you send just after the content changed gets the same page, with the message that the call changed. If your session ended, the reason is lost at the sign-in.

When another person decides the call, or it expires, the status in the title changes, and a notice under the buttons says so: "This call does not wait for a decision any more." A decision that is no longer possible turns grey, and the reason that you typed stays. The rest is in [Advice to the host](host-advice.md#the-refresh-of-the-open-decision-pages).

### When you cannot accept

In the first three cases below, the page gives the reason in place of the accept button, and only the refusal stays:

| Case | What you can do |
| --- | --- |
| The call changed since it arrived: its fingerprint no longer matches | Read the call again, then refuse it |
| The deadline has passed | Refuse it |
| You already accepted it, and it waits for other persons | Refuse it if you change your mind. The admin page of the call also shows only the refusal link |
| The call no longer waits: another person decided it, or it expired | Read how it ended ([step 4](#4-after-the-decision)). The page has no form |
| The decision came without its fingerprint | Open the call again, then decide |
| You may not decide the call | The page answers as one that does not exist (404), so it does not show that the call exists. Ask for the right ([Give the rights](add-a-tool.md#6-give-the-rights)) |

## 4. After the decision

When you open a call that no longer waits, the box shows its status. A call that a rule or a person closed also shows the stamp "Accepted" or "Refused", who decided and when. For a refusal, the box "Reason sent back to the agent" shows the reason.

An expired call shows only its status. A call refused at the arrival or before the forward shows its status and the reason, with no stamp, no person and no time. A refusal by a rule or at the arrival shows the label of its {term}`reason code`, not a text that a person wrote.

The decision and the {term}`outcome` are two facts. For an accepted call that was {term}`forwarded <forward>`, the box also shows "Outcome of the call: ...", which says what the tool did. The stamp "Accepted" stays in each case, because the call was accepted:

| Outcome | Meaning | What to do |
| --- | --- | --- |
| "Succeeded" | The tool answered with no error. Only this case has the green of the status "Forwarded" | Nothing. The outcome does not say that the work is right: reststroke keeps no result of the tool |
| "Failed" | The tool answered with an error | Look for the error in the tool |
| {term}`"Unknown (the call may have run or not)" <outcome "unknown">` | No outcome came within the delay | Check in the tool before you accept a call that repeats this one: the page says so too |
| "Not reported yet" | No outcome is stored, and any of the three can still come | Load the page again to see a later outcome |

A call that is not forwarded shows no outcome. When the call is forwarded while its page is open, the page writes the outcome stored then, usually "Not reported yet", and does not ask again.

## 5. Do not ask me again

When you accept a call of your own, the accept form can offer the box "Do not ask me again for this tool". Ticked, your accept also makes a {term}`personal rule` that accepts your later calls to this tool. The box shows only in the cases that [The personal rule](../reference/rules.md#the-personal-rule) lists, and is never ticked in advance.

The rule acts only after a second person activates it ({term}`two-person activation`): until then, your calls wait. When your personal rule on this tool already waits or is in force, the box changes nothing.

:::{warning}
Tick the box only if you will accept every later call to the tool unread: once active, the rule accepts them with no person.
:::

The tab "My rules" lists your personal rules with their state today. A rule shows "Waits for activation" until a second person activates it, then "Active" while it decides your calls. The other states are in [The states of a rule](write-and-activate-rules.md#check-that-it-works).

Each rule has a button "Remove the rule", for a rule that waits or is in force. After the removal, your later calls to the tool go by its other rules, and wait for a person when no rule decides them.

## 6. Go on with the next call

Under the box, "Next call" links the oldest other call that you may decide. "Back to the calls to decide" goes back to the list.

## 7. Stop an agent

If you think that an agent is misused, you can {term}`stop it <stop an agent>`. The box shows "Stop the agent" only when the agent is active and you may stop agents. Who may stop them is in [Run the gate and add an agent, step 8](gate-and-agent.md#8-disable-an-agent).

1. In the box, under "Stop the agent", follow the link "Stop the agent ...".
2. Read the page that asks to confirm. To leave it without a change, follow "Back to the call".
3. Press "Stop the agent". You come back to the call with the message that the agent is stopped and its open calls are refused.

The agent stops at once. All its open calls are refused for good, also the calls that you cannot see. The inbox has no restart: an administrator enables the agent again.

## 8. The other tabs

- "Decided": the calls that you decided, with their status and outcome. A person who may decide no tool does not see the tab. A call that you may no longer decide (you lost the right, or a rule raised its level above it) still shows here, but its link answers as if the call did not exist. An accepted call refused before its forward shows the status "Refused".
- "History": the calls to each tool that you decide, and the {term}`rules in observation <rule in observation>` of each tool whose calls you decide or whose rules you write ([Give the rights](add-a-tool.md#6-give-the-rights)). If you also write the rules of a tool, you see its {term}`proposed rules <proposed rule>`. A proposal decides no call: you can write it as a rule ([Write a rule from a proposal](write-and-activate-rules.md#2-optional-write-a-rule-from-a-proposal)).
- "Calls in my name": the calls that name you as the requester. If you did not ask for one, tell the contact group of its agent, or an administrator if it has none. You cannot cancel a call here: a person who may decide it can refuse it.
- "Notifications": choose the events for which you want a message and press "Save the choice". Your host sends the messages, and only for the events that it set up. The choice changes no call, no right and no deadline ([Tell the persons who decide](tell-the-persons-who-decide.md#3-keep-the-persons-who-want-the-event)).
- "Decision counts": shows only when your host turns it on ([Settings](../reference/settings.md#reststroke_decision_counts)) and you may read the counts of a team.

## The marks of a call

A red mark tells a person who reads a call to look at one point. There are four. They are part of reststroke, so they show on each site that uses it, not only in the demo.

| Mark | Shows when | Where |
| --- | --- | --- |
| Marked "sends data out" | The tool has this setting now, or the tool was removed. It is on by default for a new tool | List and page of the call |
| Above the rights of the requester | The requester had no right to call this tool when the call arrived. It does not change later | List and page of the call |
| Outside the tool list of the agent | The tool is not in the list of the agent now | Page of the call only |
| Content emptied | The command `empty_content` emptied a closed call. A call that waits never has it | Page of the call only |

- **Marked "sends data out"** ({term}`"sends data out"`): the tool may send data outside your organization. It is a setting of the tool, on by default, that an administrator sets or removes ([Know the mark "sends data out"](add-a-tool.md#4-know-the-mark-sends-data-out)). reststroke does not read the arguments of a call to set it, so the mark shows on each call to the tool, also a harmless one, for example a tool that only reads. A call with no mark is not a proof that nothing goes out: read the arguments. Check what the call sends, and to whom.
- **Above the rights of the requester** ({term}`above the rights`): the requester was not allowed to make this call when it arrived, and reststroke kept the call for a person to decide. Check why the requester needs it. Who may decide it is in [Give the rights](add-a-tool.md#6-give-the-rights).
- **Outside the tool list of the agent**: the {term}`tool list of the agent <tool list of an agent>` does not hold this tool now, for example because nobody gave it to the agent, or because an administrator took it out after the call arrived. Check that the agent should still call it.
- **Content emptied**: the command `empty_content` of your host emptied the arguments and the texts of this closed call, so an empty text or no argument does not mean that the agent sent none. There is nothing left to decide.

The demo (`demo/README.md`) uses these marks as they are, and sets the one thing of its own: only the tool `send_message` has the setting "sends data out".

## What you can ask

- What the agent sees after your decision: [What the agent gets](../reference/gate-interface.md#what-the-agent-gets).
- What a label that you read in a refusal means: [Reason codes](../reference/reason-codes.md).

## The labels in French

The inbox shows these labels in French when the language of the person is French ([how to get the screens in French](../getting-started/install.md#the-screens-in-french)):

```{french-labels}
Calls to decide
Calls in my name
Help
No kind
Above the rights of the requester
named by the agent
proven by a sign-in
Marked "sends data out"
Outside the tool list of the agent
Why the call waits
Compare the request and the call
Message of the requester, sent by the agent
Call of the agent · %(tool)s
What goes out if you accept
what to check
Text of the agent
Earlier calls in this session
Content emptied
Not verified
Written by the agent · not verified
Written by an administrator
Your decision
Accept this call
Once the call is accepted, you cannot withdraw your acceptance.
Reason (sent back to the agent with the refusal)
Refuse this call
Show the call as it is now
This call does not wait for a decision any more.
Reason sent back to the agent
Pending :: call status
%(status)s · content changed
Accepted :: call status
Refused :: call status
Outcome of the call: %(outcome)s.
Succeeded
Failed
Not reported yet
Forwarded
Unknown :: call outcome
%(outcome)s (the call may have run or not)
Do not ask me again for this tool
My rules
Waits for activation
Active :: rule
Remove the rule
Next call
Back to the calls to decide
Stop the agent
Stop the agent %(agent)s
Back to the call
Decided
History
Notifications
Save the choice
Decision counts
```
