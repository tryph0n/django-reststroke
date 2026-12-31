# Write and activate rules

A {term}`rule` accepts, refuses or leaves to a person the calls to one tool. You write its text in the admin, and another person activates it before it decides a call.

## Before you start

- A tool with its rights: [Add a tool](add-a-tool.md), steps 1 to 6.
- For you and for the other person: the model permissions on rules, and a {py:class}`~reststroke.models.RuleRight` on the tool ([Give the rights](add-a-tool.md#6-give-the-rights)). A superuser needs neither.
- What a rule compares and what the admin refuses: [Rules](../reference/rules.md).

## 1. Write the text of the rule

1. In the admin, open the page "Rules", then its add page.
2. Choose the tool: the list offers only the tools whose rules you may write.
3. Fill the fields of the table below, and save.

The save writes a {term}`waiting text`, never the {term}`text in force`: the rule decides no call yet. The add page needs the right to write rules on at least one tool. A change or a delete needs it on the tool of the rule ({py:func}`~reststroke.rights.can_write_rules`).

To change a rule, open its change page. The form starts from the waiting text, else from the text in force. A save replaces the waiting text and makes you its author; a save that changes no field writes nothing.

### The fields of the waiting text

The waiting text ({py:class}`~reststroke.models.WaitingRuleText`) has these fields:

| Field | Values | Used with |
| --- | --- | --- |
| "effect" | "Accept", "Refuse" or "Ask a person" | Each rule |
| "argument name" | The name of an argument of the call, or empty | Each rule |
| {term}`"comparison" <comparison>` | One of the five [comparisons](../reference/rules.md#the-comparisons); "Is exactly" by default | A rule with an argument name |
| "argument value" | A text | "Is exactly" |
| "texts" | Texts, one on each line | "Ends with" |
| "does not match" | A box | "Ends with" |
| "lower bound" | A number | "Is at least", "Is between" |
| "upper bound" | A number | "Is at most", "Is between" |
| {term}`"daily budget" <daily budget>` | A number of calls, or empty for no limit | "Accept" |
| "start date", "end date" | A day, or empty | Each rule |
| "mode" | "Active", by default, or "On trial" ({term}`rule on trial`) | Each rule |
| {term}`"kind of work" <kind of work>` | A kind, or empty for the kind of the tool | Each rule |
| {term}`"sensitivity level" <sensitivity level>` | A whole number from 0, 0 by default | "Ask a person" |
| {term}`"approvals needed" <approvals needed>` | A whole number from 1, 1 by default | "Ask a person", for a number above 1 |

The help texts of the daily budget and of the two dates name the time zone of the project. The admin refuses a text that breaks a constraint, with a message on the field: see [What the rule admin refuses](../reference/rules.md#what-the-rule-admin-refuses). The bounds read the argument as [The reading of a number](../reference/rules.md#the-reading-of-a-number) says.

A {term}`personal rule` comes from the inbox, not from this form, and has its own constraints ([The personal rule](../reference/rules.md#the-personal-rule)).

## 2. Optional: write a rule from a proposal

The inbox shows {term}`proposed rules <proposed rule>`, from the decisions that persons repeated on a tool. Write one of them as a waiting text:

1. In the inbox, open "Follow-up", then "By tool", and the tool. Its page lists each proposal as a sentence, for example "Refuse docs/search when q is exactly x", 100 at a time, with the links to the other pages. Open the one that you want.
2. Read the page of the proposal: the rule as a sentence, the calls that it comes from, and what it would do.
3. Press "Write this rule", or follow "Write nothing" to go back to the tool. "Write nothing" stores nothing: the proposal stays on the page of the tool while the decisions that it comes from stand.

The page says before the press: "It will start on trial, once another person activates it, in the admin." After it: "The rule is written. Another person must activate it, in the admin." The press sends the address of the proposal and nothing else: no argument and no text come back from the browser, and reststroke reads the proposal again.

The button writes a rule for every requester, with you as the author of its waiting text. The text has the effect, the argument name and the text of the proposal, the comparison "Is exactly" and the mode "On trial".

:::{note}
The activation keeps the mode "On trial", so the rule still decides no call. To make it decide, set its mode to "Active" on its change page, and have that text activated (step 3).
:::

### What a proposal holds

A proposal is "accept" for calls that persons accepted, and "refuse" for calls that they refused. It covers every call to the tool, or the calls whose one argument is exactly one text. Its page shows its number of calls and the newest 20 of them, each with the time of its decision. The address of the page holds no part of the argument or of the text: it holds a keyed hash of them, made with the secret key of the host (`SECRET_KEY`), so the logs of the web server and the history of the browser do not keep them. A new secret key makes the old addresses lead to the page "This proposal is gone".

The page says what the rule would do. For an "accept" proposal on one argument it adds what the past calls had in their other arguments, because the rule does not look at them: the names that changed from call to call, or that the other values were always the same, and nothing when the calls have no other argument. For an "accept" proposal with no argument, it says that nobody would read these calls any more. A proposal decides no call, is computed at each load, is stored nowhere, and names no requester and no person who decided.

:::{dropdown} Which calls a proposal counts
- A proposal needs at least 2 calls, and all the decisions on its calls have one outcome.
- Only the decisions of persons count. The decision of a requester on their own call never makes the call count, but it blocks the proposal of the other effect.
- A call does not count when its sensitivity level is now above 0, or when it arrived before the last review of the tool. It does not count either when a person accepted values that it no longer has. A person's decision on such a call still blocks the proposal of the other effect.
- A call that needs more than one approval counts for a "refuse" proposal only.
- The argument name and its text are plain texts of 1 to 255 characters.
- No proposal shows for a {term}`tool to review`, and no "accept" proposal for a tool marked "may send data out". No proposal shows that a rule for every requester already holds, waiting or in force.
:::

### Who sees the proposals

What the page shows depends on your rights on the tool:

| Your rights on the tool | The page |
| --- | --- |
| The {term}`right to decide` its calls and the right to write its rules | The page of each proposal, and its link on the page of the tool in "By tool" |
| These two rights and the model permission to add a rule | Each proposal with the button "Write this rule" |
| These two rights, with a right to decide below the highest sensitivity level of the calls that persons decided on the tool | One sentence and no proposal: a missing proposal would tell something about a call that you may not see. A superuser is never below |
| One of the two rights only, or none | The answer of a page that does not exist (404), for any address |

A press reads your rights and the proposals again before it writes. When the proposal no longer holds, the page of the tool says "This proposal no longer holds, so no rule is written." and nothing is written. Examples: a decision of the other outcome, a rule that another person (or a second press) wrote with the same text, or a tool now marked "may send data out". When you lost one of the two rights or the permission, the answer is the page that does not exist (404). When your level fell below the calls that the proposals read, the page says "Some earlier calls to this tool are above your sensitivity level, so no rule is written."

## 3. Activate the waiting text

The other person activates the text:

```{clip} second-person
a second person activates the text that the first one wrote.
```

What the clip shows: a rule accepts small credit notes, and Bob wrote a new limit: 50, not 20. The list of rules shows the state "Active, a change waits". Bob opens the rule, scrolls its page to the field "activation" and follows the link "Activate the waiting text". His page says that he wrote the text and that another person must activate it.

Dave signs in, and his page says that Bob wrote the text. He reads the two limits (20 in force, 50 if he activates), presses "Activate", then opens "Rules". The list shows the rule as "Active", and the change is in force.

1. In the admin, open the change page of the rule.
2. In the field "activation", follow the link "Activate the waiting text".
3. Read the notices, then the page. Under "What changes", each line whose value changes has the columns "In force" and "If you activate"; a field that loses its value, or gets one, shows there too, with "empty" on the side with no value. Then "What does not change" lists the lines with the same value, and one line "Empty: ..." names the fields that are empty in both texts. All the lines stay on the page, because you activate the whole text. A rule with no text in force shows only the values "If you activate", with no title about a change.
4. Press "Activate".

The page says "The text is activated." and gives the state of the rule after the activation ("Active", "On trial", "Not yet in force" or "Ended"): the activation keeps the mode and the dates of the text. The text becomes a new version in force, and a {py:class}`~reststroke.models.RuleActivation` records who activated it ({py:func}`~reststroke.rules.activations.activate_rule`).

These rules hold at the activation:

- The author of the text cannot activate it. A superuser may activate a text that they wrote, and the record marks it "activated by a superuser alone".
- The other person needs the change permission on rules and the right to write rules on the tool.
- If the waiting text changed after the page loaded, the press activates nothing: "The waiting text changed. Read it again before you activate it."
- A weaker text needs a superuser. The page names its weaker fields and shows the button to a superuser only (`weaker_fields()` in `rules/weakening.py`).

### What a new text changes

A text can be weaker only when the text in force is "Ask a person", active, with a level above 0 or approvals above 1. The new text is then weaker when it lowers one of these numbers. A change of another field, except the kind of work, counts as weaker too, because it can lower what some call needs.

From its activation, the level and the number of approvals of the text in force also cover the calls that wait. A higher level hides them from a person whose right no longer covers it. A higher number of approvals stops an accepted call that fewer persons accepted and that is not yet forwarded: the forward refuses it with `several_approvals`.

Its effect decides only the calls that arrive after it.

### The notices of the activation page

The page can show one of two notices for a text "Ask a person", active, whose end date has not passed:

| Notice | When it shows | What to do |
| --- | --- | --- |
| Only a superuser will decide the calls | The text has a level above 0, and no right to decide on the tool reaches it | Raise a right to decide first ([Give the rights](add-a-tool.md#6-give-the-rights)), else the calls wait until a superuser decides or their deadline passes |
| Fewer persons may decide the calls than they need | The text needs more than 1 approval, and fewer persons may decide its calls than the number to reach | Add persons to a group whose right covers the level, else the calls wait until their deadline unless superusers approve |

:::{dropdown} What the notices read
- Both read the waiting text, not the calls that wait or the other rules. A call that waits keeps a higher level or number from its arrival, and another rule can give a call more.
- The first notice reads the rights, not the members: a right counts even if its group has no member ({py:func}`~reststroke.rights.only_a_superuser_decides`).
- The second one counts the active members of the groups whose right covers the level of the text, once each, superusers left out ({py:func}`~reststroke.rights.persons_who_may_decide`). The number to reach is the larger of the number of the text and the number of the tool. When no person may decide the calls, it says so.
- Both show for a text that starts later. They block nothing and change no answer. A right, a rule or a group that changes after the page loads changes the decision, not the notice.
:::

## Check that it works

On the page "Rules", the column "state" gives the state of each rule today:

| State | The rule |
| --- | --- |
| "Waits for activation" | Has no text in force, and decides no call |
| "Active" | Decides calls today |
| "On trial" | Decides no call; the audit records what it would have done ([Reason codes](../reference/reason-codes.md#a-rule-decides-or-observes-a-call)) |
| "Not yet in force" | Decides no call before its start date |
| "Ended" | Decides no call after its end date |
| "{state}, a change waits" | Has a text in force in one of the four states above, and a waiting text |

The date states come before "On trial": a rule on trial after its end date shows "Ended". The day is the day of the time zone of the project, the day that decides the calls.

## Remove a rule

Delete the rule on its admin page; a delete in the admin needs the model permission to delete rules. Who may remove a rule depends on the rule:

| Rule | Who may remove it |
| --- | --- |
| A rule for every requester, with no text in force or an "Accept" text in force | A person with the right to write rules on its tool |
| A rule whose text in force is "Refuse" or "Ask a person", in any mode | A superuser only: its removal can let an "accept" rule pass calls that it stopped |
| A personal rule | Its person, a person with the right to write rules on its tool (its managers keep control of its rules), or a superuser; nobody else |

The person of a personal rule removes it on the tab "My rules" of the inbox, waiting or in force. In the admin, the column "person covered" names the person of each rule.

After the removal, the later calls go by the other rules of the tool, and wait for a person when no rule decides them.

Each removal writes a {py:class}`~reststroke.models.RuleRemoval`: the rule, its version in force, the server and tool names, the person covered and the person who removed it. The admin, the tab "My rules", a delete in code outside a data migration and the tool's delete in such code each write one. The last two name no person who removed the rule.

The versions and the activation records of the rule stay, because an audit entry may cite them. The command `purge_audit` removes the old ones ([Remove the old audit records](personal-data.md#remove-the-old-audit-records)).

## Limits

- A delete in SQL sends no signal of Django, so it writes no `RuleRemoval`.
- A delete in a data migration writes no `RuleRemoval` either, also when it deletes the tool. A data migration uses historical models, which have no receivers ([A tool that leaves a tool server](operator-tasks.md#a-tool-that-leaves-a-tool-server)).

## See also

- [Rules](../reference/rules.md): the comparisons, the reading of a number, what the admin refuses and the personal rule.
- [How it works, Rules and requester rights](../explanation/how-it-works.md#rules-and-requester-rights): how the rules decide a call.
- [Decide calls in the inbox](decide-calls-in-the-inbox.md): the decisions that the proposals read, and the tab "My rules".

## The labels in French

The admin and the inbox show these labels in French when the language of the person is French ([how to get the screens in French](../getting-started/install.md#the-screens-in-french)):

```{french-labels}
Rules
effect
argument name
comparison
argument value
texts
does not match
lower bound
upper bound
daily budget
start date
end date
mode
kind of work
sensitivity level
approvals needed
Accept
Refuse
Ask a person
Is exactly
Ends with
Is at most
Is at least
Is between
Active :: rule
On trial
By tool
Proposed rule
Decides nothing
What it would do
This proposal is gone
Write this rule
Write nothing
This proposal no longer holds, so no rule is written.
activation
Activate the waiting text
In force
Waiting
Activate
The text is activated. State of the rule: {state}.
activated by a superuser alone
The waiting text changed. Read it again before you activate it.
state
Waits for activation
Not yet in force
Ended
{state}, a change waits
My rules
person covered
```
