# Decide calls in the inbox

For a {term}`person who decides`: read a call, compare what the {term}`requester` asked with what the agent sends, then accept or refuse it. This page gives the steps, what a mark or a decision means, and what to do in each case. When a call only carries your name, read [A call in your name](#a-call-in-your-name). [The labels in French](#the-labels-in-french) are at the end of the page.

```{clip} accept-a-call
a person accepts a call that does what was asked.
```

What the clip shows: three calls wait for Bob, and in one an agent wants to issue a credit note of 120.00. Alice asked for one because of a late delivery, and the call names the same invoice and the same reason. Bob accepts the call, and the agent may make it once.

## Before you start

- A right to decide the calls to the tool. Who may decide which call is in [Give the rights](add-a-tool.md#6-give-the-rights). You need no right to read a call in your name.
- If a page that this guide names does not show for you, you lack its right.

## 1. Open the list of the calls to decide

Sign in and open the {term}`inbox` at the prefix that your host chose (for example `/inbox/`; see [Install in your project](../getting-started/install.md), step 3).

The tab "To decide" shows the number of calls that wait for you, for example "To decide (3)". A person who may decide no tool does not see it, and is sent to the page "Follow-up", on "In my name". If you need "To decide" and do not see it, ask an administrator for the right to decide.

The list is one table of the calls that you may decide, with one row for each call:

- **Action** says what the call does: the sentence that an administrator wrote for the tool, or the exact name of the tool. Under it, the {term}`main argument` and its value. A value of more than 120 characters shows its first 100 and its size, for example "5200 characters", or "14 lines" from 12 lines. "Tool with no description and no main argument" means that an administrator wrote neither. The action is a link to the page of the call.
- **Flags** holds the marks "May send data out" and "Above the rights of the requester", in red ([The marks of a call](#the-marks-of-a-call)), "1 of 2 approvals" for a call that needs more than one, and the lines on precedents ("No visible precedent for `to` on arrival", "Already accepted on `F-1`"), in the same red as the marks, which the page of the call explains in "Noted by reststroke".
- **Requester** gives the requester, then "named by" and the agent, or "signed in, through" and the agent when a sign-in proves who the requester is.
- **Expires** gives the time left and the {term}`deadline`. It is in bold in the last hour. A call whose deadline has passed can only be refused.

The box before each action is for [the refusal of several calls](#refuse-several-calls).

The links at the side of the list, above it on a narrow screen, keep one {term}`kind of work <kind of work>`: "All", then each kind with the number of its calls that you may decide, and "No kind" for the calls whose tool has none. The kind that you choose stays when you sort, and when you go on with the next call ([step 6](#6-go-on-with-the-next-call)).

"Start with the most urgent" opens the call that expires first in the list, and says when it expires. It never opens a call whose deadline has passed: when only such calls are left, the button does not show.

The list does not show the message of the requester: the agent passes it on, and nobody checked it. The page of the call shows it.

With no choice, the call that expires first comes first, and a call with no deadline comes last. To sort, click a header; a second click reverses the order. The action and the requester sort by text, without case and accents, and the flags put the calls with a flag first. Calls with equal values stay in the order of the deadline.

A call can need several approvals, because its tool or a rule asks for them ({term}`approvals needed`): it waits for each acceptance. When you accepted such a call and it still waits for others, it leaves your list. You cannot accept it again, and your page of the call stays open for the refusal ([When you cannot accept](#when-you-cannot-accept)).

The list shows the calls as they were when the page loaded.

When no call waits for you, the page says "All done." and shows "Your decisions today": each call that you decided since midnight, with your decision and what the tool did, for example "Succeeded", "Not gone out yet" or "Nothing went out". The table does not show before your first decision of the day. A call that you may no longer decide, and that is not in your name, shows only the exact name of its tool, your decision and what the tool did, with no value and no link. "Change my messages" opens the tab "Notifications" ([The other tabs](#8-the-other-tabs)).

## 2. Read the call

Open a call with its action. The {term}`decision page` shows, from the top, the tool, the requester and the agent, the exact arguments of the call, the reason why it waits and your decision. A hidden character shows in a visible form. The agent wrote much of the page, and no text that it wrote is verified. Read the whole page before you decide. Be careful when the agent says that the call is urgent, or that somebody already agreed: the agent wrote it, and nobody checked it. The line under the words of the agent says if the requester is "named by the agent", or gives "Verified sign-in of ...". Next to the deadline, the link "Skip" leaves the call without a decision ([step 6](#6-go-on-with-the-next-call)).

- **Marks** under the tool name, when they apply: "May send data out", "Above the rights of the requester" and "Outside the tool list of the agent" ([The marks of a call](#the-marks-of-a-call)).
- **The tool**: the sentence that says what the tool does ("Description written by an administrator"), next to the exact name of the tool, or the line "Nobody described what this tool does: an administrator can." It is the sentence of today, also for a call that is already decided.
- **The agent says** ("not verified"): the message of the requester that the agent passes on, the reason that the agent gives and the text that it quotes. The agent claims them; they can be false or empty. "How to check?" says how to check, and "Details of the call" holds the agent, who may decide, the arguments as JSON, the earlier refusals of this tool in the session and the link "Stop the agent ...".
- **What goes out if you accept**: the arguments, which are what the agent will send: the main argument first, then the texts "To check, written by an administrator", when they are written, then the other arguments in alphabetical order. The texts "To check" are those of today, also for a call that is already decided. After the decision, the title is "What goes out", "What went out" or "What did not go out".
- **Noted by reststroke**: a framed block beside the main argument, with the facts that reststroke read itself, not the agent. It shows nothing when no fact is true, and a fact never says that a call is safe. Three facts come from the call itself and from the rules on trial. "A rule on trial would have refused this call" gives the condition of each {term}`rule on trial` that would have refused the call, for example "`to` ends with `@outside.example`", as it read when the call arrived, also if the rule changed or went since. A rule on trial that would have accepted the call, asked a person or failed to compare shows nothing here. "The text that the agent quotes contains the name of this tool" means that the exact name, with `/` or `_` between the server and the tool, is in the quoted text: that text can be an order to the agent. "`arg`, line 2: a hidden character" quotes the line of a value that holds a character that you cannot see, shown as an escape; a line of more than 160 characters shows only the 70 characters before and after, with "…" at each cut. A text that describes the tool in other words gives no fact. A closed call whose content was emptied shows no facts; a call that waits never has its content emptied.
  The block also says what the earlier accepted calls hold, for a call that waits and that you may decide. A tool with the mark "may send data out" and a main argument gets "none accepted before this call arrived had this value of `arg`" when no call that you may decide, still holding its content and accepted before this call arrived, had this value; it says "`arg` is compared with nothing" when no call of the tool was accepted before. A marked tool with no main argument says that reststroke compares nothing. An argument declared `target` (any tool, marked or not) says "Already accepted with this tool on `record`: call N, date", with a link to the newest accepted call that you may decide, also one accepted after this call arrived. The list says the same in one line: "No visible precedent for `arg` on arrival", "Already accepted on `record`". A record name of more than 120 characters is cut to its first 100, with "…", in these sentences, on the page and in the list. When the value has a precedent, nothing shows, because "already seen" would not make a call safe.
  The limits: on the first day no value has a precedent. The commands `empty_content` and `purge_audit` remove precedents, so an old value can show the fact again. A bad call that arrives after a first one was accepted has a precedent, and so does a value that only a rule accepted, although no person read it. A call above your level counts for nothing, also when a level rule closed it after its acceptance. The page of a call that you may only view in the admin shows none of this.
  **The copy.** When one of the first two sentences shows ("none accepted before this call arrived had this value of `arg`", or "`arg` is compared with nothing"), the page asks you to copy the value before you accept: "To accept, copy `arg`" and a field above the button "Accept". Type or paste the value as the page shows it, a hidden character as its escape (for example `\u200b`); spaces and line breaks at both ends do not matter. With a wrong, an empty or a missing text the call stays as it is: the page comes back with "This is not the value of the call." under the field, the text that you typed, and the cursor in the field. The key Enter in the field only checks the text: when it is right, the page says so under the field and the cursor stays there, so a held key checks again and accepts nothing. Press Tab to reach "Accept", then press it or click it. The copy is asked once for a value, not at each call: when a call with this value that you may decide was accepted before this one arrived, and still has its content, no copy is asked. It is never asked to refuse. With several approvals, each person copies. The copy proves that your hand passed on the value, not that you checked it. A tool with no main argument asks for no copy, and a `target` neither. Only the main argument is compared. A list, an object, an empty text, a text of spaces only and a text of several lines ask for no copy either, because nobody can type them well, so declare the main argument as a required text of one line ([Add a tool](add-a-tool.md)). An optional main argument that the agent leaves out asks for no copy. If the check cannot give an answer, the page says so and nothing is accepted; try again.
- **Session named by the agent**: the other calls of the same {term}`session`, each with its hour and the sentence of its tool, or its name. The agent names the session, and it may have sent other calls under another reference. For a call that went to its tool, the result comes after the decision.

The arguments are the exact call that goes out: a decision carries the {term}`fingerprint` of what the page showed ([The exact call, at most once](../explanation/how-it-works.md#the-exact-call-at-most-once)). Who may decide, by {term}`sensitivity level` and group, is in [The level of a right to decide](add-a-tool.md#the-level-of-a-right-to-decide).

A value is long when it has 12 lines or more, or more than 480 characters, as the page shows it. The page shows each long value to its end, tells its size ("12 lines, all shown", "481 characters, all shown") and ends it with "End of ..." so that you know that nothing is cut. A long main argument comes first among the long values. On a narrow screen, a reminder just before the buttons gives the request, the main argument when it is not long, and the size of each long value. The decision always comes after the last value.

### Check the call itself

The request and the call can agree and both be wrong, because the agent sent both. When a mistake would do harm, check in your own tools before you accept.

Be careful when:

- the call has a recipient, a quantity or a content that the request does not name;
- the agent sends a refused call again without a correction.

In doubt, ask the requester, the contact group of the agent (in "Details of the call") or an administrator.

## 3. Accept or refuse

:::{warning}
The requester reads the {term}`details` of your refusal in "In my name" and on the page of the call, with your name. Each person who can open the call reads them too. Write nothing in the details that you want to keep from these persons. The agent gets only the reason.
:::

The block "You decide" comes after the values. While the call waits, the top of the page shows the {term}`deadline`. A call that is not accepted by its deadline expires and does not go to its tool, also when it has only a part of its approvals.

To accept, press "Accept". The call goes as it is, with the arguments that the page shows. When the call needs more approvals, the page says "Nothing goes out without 2 approvals." and the call waits for the others. The page says that the acceptance is final.

Until its forward, a stop of the agent or a check of the forward can still refuse it. The gate sends an accepted call to its tool when the agent {term}`comes back <come back>` for the answer ([Gate interface](../reference/gate-interface.md#the-forward)).

To refuse, press "Refuse": the reasons open, one button each. One click on a reason refuses for good.

| Button | When | Details |
|---|---|---|
| "This is not what was asked for" | The request and the call do not match. | Optional |
| "... is wrong", with the name of an argument | One value of the call is wrong. A call with more than four arguments has one button "A value is wrong (say which one)". | Optional. Needed with the button "A value is wrong (say which one)" |
| "Asked for, but not allowed here" | The requester wants it, and a rule of your organisation forbids it. | Optional |
| "Other (give details)" | None of the others is true. | Needed |

Write the details before you press the reason. The agent gets [the code of the reason](../reference/reason-codes.md#a-person-decides-a-call) and nothing else: not the details, and not the name of the wrong argument. The requester reads both, so say in the details what you would accept, for example the correct value.

A refusal that lacks its reason or its details is not sent. The page comes back with your text, one line at the top that says what is missing, and a link "Correct it" to the place. The key Enter in the details sends no reason, so it only asks for one. When the call waits no more, or its content changed, the line says that and nothing else.

### Refuse several calls

You can refuse up to 100 calls with one reason. Calls are accepted one at a time, each on its own page.

1. In the list, tick the box of each call. Choose the kind of work and the sort first: a change of either loads the list again and clears the ticks.
2. Press "Refuse the ticked calls", under the list. This refuses nothing yet.
3. Read the page "Refuse these 3 calls?". It shows at most two values of each call: its action opens the whole call. "Back to the list" refuses nothing.
4. Add details if you want: every requester of these calls reads the same text, so write nothing about one call that the others must not know.
5. Press a reason. One click refuses the calls for good. The buttons stay off for the first 2 seconds, as on a page of a call that opens by itself.

The list then says what happened, for example "2 of 3 calls refused.", and gives a count for the calls that are not refused:

- "1 was no longer waiting.": it expired, or it was already decided, by another person or with another reason.
- "1 changed while you were reading and still waits: 12.": the number opens the call. Read it again, then decide.
- "1 was not refused: it does not exist, or you may not decide it.": the two cases have one text, so that nobody learns that a call exists.

A call that you already refused with the same reason and the same details counts as refused. So a double click gives the full count, and refuses each call once.

With more than 100 calls ticked, nothing is refused and the list says so. With several hundred, the web server can refuse the address as too long and show a bare error, and Django does so from about 1,000: nothing is refused either.

If the site stops in the middle, there is no result. The calls already refused stay refused: open the list again to see those that still wait. You can also send the page again with the same reason and the same details: it refuses the others, and counts them all.

### When the call changes while you read it

When the notice near the buttons says that the content changed, press "See the call as it is now", read the new content, then decide. The button decides nothing.

The page then comes back with the new content and the details that you typed. A content that differs from the one at the arrival is a case of [When you cannot accept](#when-you-cannot-accept), so the page offers only the refusal.

A refusal that you send just after the content changed gets the same page, with the message that the call changed. It also names the reason that you chose ("Your choice: ... Nothing is sent."): press it again to refuse the new content. If your session ended, the details are lost at the sign-in.

When another person decides the call, or it expires, the notice says so: "While you were reading, ines refused this call. Your text is not sent." "Accept", "Refuse" and the reasons turn off, and the details that you typed stay on the page. When only the deadline passes, "Accept" turns off, and you can still refuse the call. The rest is in [Advice to the host](host-advice.md#the-refresh-of-the-open-decision-pages).

### When you cannot accept

In the first three cases below, the page has no accept button, and says why. Only the refusal stays:

| Case | What you can do |
| --- | --- |
| The call changed since it arrived: its fingerprint no longer matches | Read the call again, then refuse it |
| The deadline has passed | Refuse it |
| You already accepted it, and it waits for other persons: the page says "You accepted" | If you change your mind, open "Change your mind and refuse". The admin page of the call also shows only the refusal link |
| The call no longer waits: another person decided it, or it expired | Read how it ended ([step 4](#4-after-the-decision)). The page has no form |
| The decision came without its fingerprint | Open the call again, then decide |
| You may not decide the call, and it is in your name | The page has no decision: you only read the call ([A call in your name](#a-call-in-your-name)) |
| You may not decide the call, and it is not in your name | The page answers as one that does not exist (404), so it does not show that the call exists. Ask for the right ([Give the rights](add-a-tool.md#6-give-the-rights)) |

## 4. After the decision

When you open a call that no longer waits, the top of the page says its state in one line. The last part of the page shows its three last steps: the decision, the tool and the result. A panel stands on one of them: "The call is here", "The call stopped here", "Last known step" or "Finished".

| Top line | Meaning | What to do |
| --- | --- | --- |
| "Accepted, not gone out yet" | The gate did not send the call to its tool. After an acceptance by a person, the call waits until the agent {term}`comes back <come back>` for the answer. A call that a rule accepted goes out at once, so one that stays here will probably not go out | Nothing |
| "Accepted, waiting for the result" | The call is {term}`forwarded <forward>`: it went to its tool. No {term}`result <outcome>` is stored yet | Load the page again to see a later result |
| "Accepted, the tool succeeded" | The tool answered with no error. Only this line is green | Nothing. "Succeeded" does not say that the work is right: reststroke does not keep what the tool returned |
| "Accepted, the tool failed" | The tool answered with an error | Check in the tool what was done. reststroke never sends a call again |
| {term}`"Accepted, unknown result" <outcome "unknown">` | No result came within the delay: the tool may have acted | Check in the tool before you accept a call that repeats this one |
| "Accepted, never went out" | The deadline passed before the agent came back, or reststroke refused the call after its acceptance. The page says which | If the work is still needed, ask the requester to have the agent make the call again |
| "Refused, nothing went out" | A person, a rule or reststroke itself refused the call | After a refusal by mistake, the same as above |
| "Expired, nothing went out" | Nobody accepted the call before its deadline, or only a part of the approvals came | The same as above |

The step of the decision says who decided, and when:

- A person: each person who accepted, or the person who refused, with the reason and its details. The page says what the agent got: the reason alone, or also the text for a refusal from a version that sent it.
- A rule: its number and its version.
- Nobody: "by reststroke", when a check of reststroke refused the call on arrival or while it waited. The page then shows the label of the {term}`reason code` that the agent gets, not a text that a person wrote.

The times of the departure and of the result come from the audit. A call whose audit entries were [purged](scheduled-jobs.md#purge_audit) keeps its steps without them.

When a call is decided or goes to its tool while its page is open, a notice says so. Load the page again to see its steps.

## 5. Do not ask me again

When you accept a call of your own, the accept form can offer the box "Do not ask me again for this tool". Ticked, your accept also makes a {term}`personal rule` that accepts your later calls to this tool. The box shows only in the cases that [The personal rule](../reference/rules.md#the-personal-rule) lists, and is never ticked in advance.

The rule acts only after another person activates it ({term}`activation by another person`): until then, your calls wait. When your personal rule on this tool already waits or is in force, the box changes nothing.

:::{warning}
Tick the box only if you will accept every later call to the tool unread: once active, the rule accepts them with no person.
:::

The tab "My rules" lists your personal rules: what the tool of each one does, its state today and a date. A rule shows "Waits for activation" until another person activates it, then "Active" while it decides your calls. The other states are in [The states of a rule](write-and-activate-rules.md#check-that-it-works).

Each rule has a button "Remove this rule", for a rule that waits or is in force. After the removal, your later calls to the tool go by its other rules, and wait for a person when no rule decides them.

## 6. Go on with the next call

After you accept or refuse a call, the page of the next call opens. A message at its top says "Call 12 accepted." or "Call 12 refused.", and its link "See it again" opens the call that you decided. A decision that was not recorded stays on its call, and the page says why.

- **The next call** is the one that expires just after the call that you leave. A call with no deadline comes last. A call whose deadline has passed, or that you already accepted, does not open by itself.
- **The kind of work** that you chose in the list stays: the next call is of this kind. When no call of it is left, the list says so, and "See all the calls" shows the other kinds.
- **"Skip"**, next to the deadline, opens the next call and decides nothing.
- **After the last call**, the list opens. It holds the calls that you skipped and those that expire earlier. When none is left, it says "All done." ([step 1](#1-open-the-list-of-the-calls-to-decide)).
- **A call that needs more approvals**: the message says "Your acceptance is recorded." and how many approvals are missing.

When a page opens by itself, "Accept" and "Refuse" stay off for 2 seconds, with a dashed border: a second click meant for the call before decides nothing. If you press a button twice on the same call, the second click changes nothing and you get the message of the first.

The line at the top of the page, "To decide", goes back to the list.

## 7. Stop an agent

If you think that an agent is misused, you can {term}`stop it <stop an agent>`. The page shows "Stop the agent" only when the agent is active and you may stop agents. Who may stop them is in [Run the gate and add an agent, step 8](gate-and-agent.md#8-disable-an-agent).

1. Open "Details of the call", and follow the link "Stop the agent ...".
2. Read the page that asks to confirm. To leave it without a change, follow "Back to call" and its number.
3. Press "Stop the agent". You come back to the call with the message that the agent is stopped and its open calls are refused.

The agent stops at once. Its open calls are refused for good: the page does not count them, because the stop also refuses the calls that you cannot see and the accepted calls that did not leave. Every new call is refused at entry. The inbox has no restart: only an administrator can start the agent again.

## 8. The other tabs

- "Follow-up" is one page with a menu of views. The menu of views shows the number of calls that you decided and the number that name you.
- "Decided by me": the calls that you decided, with your decision, the status of the call now and what the tool did. So a call that reststroke refused after your acceptance shows "Accepted", then "Refused" and "Nothing went out". A person who may decide no tool does not see the view.
  - A call that you may no longer decide (for example, a rule raised its level above your right) still shows here, but with no link, no value and no details. Its old link answers as if the call did not exist.
  - If that call is in your name, you keep the link, the value and the details. If you are staff who may view the calls in the admin, you keep the value and the details.
- "By tool": the tools that you decide or whose rules you write. Open a tool to read its calls, newest first. The page of a tool also gives one line for each {term}`rule on trial <rule on trial>` of the tool, with a first count in a sentence, then the rule as a sentence, which is the link to its page ([The page of a rule on trial](#the-page-of-a-rule-on-trial)), and, if you also write its rules, one link for each of its {term}`proposed rules <proposed rule>`, with the rule as a sentence ([Give the rights](add-a-tool.md#6-give-the-rights)). A proposal decides no call: you can write it as a rule ([Write a rule from a proposal](write-and-activate-rules.md#2-optional-write-a-rule-from-a-proposal)).
- "In my name": the calls that name you as the requester. Open one to read it ([A call in your name](#a-call-in-your-name)). You cannot cancel a call here: a person who may decide it can refuse it. Under the refusal of a person, the list says to ask the agent to make the call again after a mistake. When a value was wrong, tell the agent which one: it does not know it.
- "Decisions by person": a view of "Follow-up" that shows only when your host turns it on ([Settings](../reference/settings.md#reststroke_decision_counts)) and you may read the counts of a team.
- "Notifications": the page asks "When do you want a message?". Tick the events for which you want one and press "Save". Of the refusals, three have a box of their own (expired, refused by a person, refused by a rule). The others are in four groups: the box of a group chooses every reason in it, and "Choose one by one" opens the reasons. A person who has chosen only some reasons of a group sees the group open, with those reasons ticked. Your host sends the messages, and only those that it set up: reststroke sends none. The choice changes no call, no right and no deadline ([Tell the persons who decide](tell-the-persons-who-decide.md#3-keep-the-persons-who-want-the-event)).

## The page of a rule on trial

A {term}`rule on trial <rule on trial>` decides no call: reststroke notes what it would have answered. Open its page from the page of its tool in "Follow-up", "By tool". It shows when the rule is on trial, the rule as one sentence, the counts in sentences, and a table with the number of each call, its arrival, what the rule alone would have done and what happened. The calls that a person decided the other way come first.

- A person who only decides the tool reads the calls that they may open, with the same rights as on the page of the tool. A person who writes the rules sees each call of the rule. A call that they may not open has no link, and shows who decided and the reason only if they also decide the tool.
- When reststroke cannot check fast enough which calls you may open, the page and the line of the rule on the page of the tool give no number, and the page says that it looked only at the newest 5,000 calls to the tool during the trial, not 5,000 matches.
- A trial that ended, by a new version, the removal of the rule or its end date, shows "On trial from ... to ..." (the end date counts as the last day) and no longer says that a person can make the rule active. When the end is not known, or the trial never began, the page says "This trial has ended.". A trial that has not begun shows "On trial from ...", with the start date of the rule.
- The total of a personal rule counts the calls of every person to the tool. The page does not name the person.
- The page still answers after the rule is deleted. A person with neither right gets the page "not found". The old address "history/.../observation/" leads to the page of the tool.

## A call in your name

When an agent makes a call in your name, you can open it from "Follow-up", "In my name". You need no right for it, and the {term}`sensitivity level` of the call does not matter. If you may also decide the call, its page is the one of [step 2](#2-read-the-call). Else you only read it.

| The page shows | The page does not show |
| --- | --- |
| The tool, the agent and the message that it passes on in your name | The reason that the agent gives, the text that it quotes, its other calls and their refusals |
| The exact arguments | Why the call waits, its level, the texts "To check", the facts "Noted by reststroke" and the field "To accept, copy ..." |
| Who decided and when, with the reason and the details of a refusal. A rule shows as "a rule" | The number of the rule, who may decide, and the approvals given while the call waits |
| Whether the tool succeeded, failed or gave no known result | What the tool returned: reststroke does not keep it |

While the call waits, the page follows it: a notice says when a person decides it, when it expires or when its content changes. Load the page again to read the decision.

### You did not ask for this

The agent can name you in a call that you did not ask for. The part "You did not ask for this?" of the page says whom to tell: the contact group of the agent, or an administrator when the agent has none.

You cannot refuse the call yourself, unless you may decide it. As long as it waits, a person who decides it can still refuse it, so tell the contact group or the administrator early.

### A refusal by reststroke

When a check of reststroke refused the call, the page gives the reason that the agent gets. Some of these reasons tell that a person lost a right, or has none at this sensitivity level. They never give the number of the level.

You read such a reason only when the list of the agent names each person whom it is about. Else the page says "Not allowed, see the audit", and an administrator can read the reason there ([The refusal codes about a person](../explanation/security-model.md#the-refusal-codes-about-a-person)).

## The same call in the admin

A staff person who may decide a call also finds it in the admin, in the list of all the calls. The page of the call shows the same sheet as the inbox: the words of the agent, the arguments, the marks, and the three last steps with their panel. The fields that reststroke stores, the decisions and the audit entries come under it. While the call waits, "Refuse" and "Accept" each open a page with the same sheet and one button. After the decision, the admin goes back to the page of the call: it does not open the next one, because the inbox is the place to decide many calls.

A staff person who may view the calls but not decide this one reads the fields and the decisions, with no sheet, and the audit entries only with the right to view them. A call whose tool was removed has no sheet either, because nobody may decide it.

## The marks of a call

A red mark tells a person who reads a call to look at one point. There are four. They are part of reststroke, so they show on each site that uses it, not only in the demo.

| Mark | Shows when | Where |
| --- | --- | --- |
| May send data out | The tool has this setting now, or the tool was removed. It is on by default for a new tool | List and page of the call |
| Above the rights of the requester | The requester had no right to use this tool when the call arrived. It does not change later | List and page of the call |
| Outside the tool list of the agent | The tool is not in the list of the agent now | Page of the call only |
| Content emptied, with its date | The command `empty_content` emptied a closed call. A call that waits never has it | Page of the call only |

- **May send data out** ({term}`"may send data out"`): the tool may send data outside your organization. It is a setting of the tool, on by default, that an administrator sets or removes ([Know the mark "may send data out"](add-a-tool.md#4-know-the-mark-may-send-data-out)). reststroke does not read the arguments of a call to set it, so the mark shows on each call to the tool, also a harmless one, for example a tool that only reads. A call with no mark is not a proof that nothing goes out: read the arguments. Check what the call sends, and to whom.
- **Above the rights of the requester** ({term}`above the rights`): the requester was not allowed to make this call when it arrived, and reststroke kept the call for a person to decide. Check why the requester needs it. Who may decide it is in [Give the rights](add-a-tool.md#6-give-the-rights).
- **Outside the tool list of the agent**: the {term}`tool list of the agent <tool list of an agent>` does not hold this tool now, for example because nobody gave it to the agent, or because an administrator took it out after the call arrived. Check that the agent should still call it.
- **Content emptied**: the command `empty_content` of your host emptied the arguments and the texts of this closed call, so an empty text or no argument does not mean that the agent sent none. There is nothing left to decide.

The demo (`demo/README.md`) uses these marks as they are, and sets the one thing of its own: only the tool `send_message` has the setting "may send data out".

## What you can ask

- What the agent sees after your decision: [What the agent gets](../reference/gate-interface.md#what-the-agent-gets).
- What a label that you read in a refusal means: [Reason codes](../reference/reason-codes.md).

## The labels in French

The inbox shows these labels in French when the language of the person is French ([how to get the screens in French](../getting-started/install.md#the-screens-in-french)):

```{french-labels}
To decide
All
No kind
Start with the most urgent
Tick to refuse
Refuse the ticked calls
Refuse several calls
Back to the list
See all the calls
All done.
Your decisions today
Change my messages
Not gone out yet
Nothing went out
Succeeded :: step of a call
Failed :: step of a call
Above the rights of the requester
named by the agent
proven by a sign-in
May send data out
Tool with no description and no main argument
Outside the tool list of the agent
Description written by an administrator
To check, written by an administrator
The agent says
How to check?
Details of the call
Content emptied
Content emptied on %(date)s.
not verified
Written by an administrator
You decide
Accept
Final.
Refuse
Why?
This is not what was asked for
A value is wrong (say which one)
Asked for, but not allowed here
Other (give details)
Details, optional
Details :: reason for a refusal
Correct it
See the call as it is now
Already decided.
Content changed.
Deadline passed.
You accepted
Change your mind and refuse
The call is here
The call stopped here
Last known step
Finished
Accepted, not gone out yet
Accepted, waiting for the result
Accepted, the tool succeeded
Accepted, the tool failed
Accepted, unknown result
Accepted, never went out
Refused, nothing went out
Expired, nothing went out
Pending :: call status
Accepted :: call status
Refused :: call status
Succeeded :: call outcome
Failed :: call outcome
Not reported yet
Forwarded
Unknown :: call outcome
%(outcome)s (the call may have run or not)
Do not ask me again for this tool
My rules
Waits for activation
Active :: rule
Remove this rule
Skip
See it again
Next call
Stop the agent
Stop the agent %(agent)s
Back to call %(n)s
Follow-up
Decided by me
In my name
By tool
Decisions by person
Rule on trial
Notifications
Save
You did not ask for this?
Not allowed, see the audit
```
