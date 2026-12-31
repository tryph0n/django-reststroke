# Add a tool

reststroke refuses a call to a tool that it does not know. This guide adds a tool, then sets who may call it and decide its calls, up to a first call that a person accepts.

## Before you start

- The quick start of [Install in your project](../getting-started/install.md#quick-start), done, with the URLs of the inbox (step 3).
- [Run the gate and add an agent](gate-and-agent.md), done: the {term}`gate` and the {term}`agent` come first.

## 1. Add the `Tool` in code

Only the host adds a {py:class}`~reststroke.models.Tool`, in code, for example in a data migration. The admin has no add page ({py:meth}`~reststroke.admin.ToolAdmin.has_add_permission` always refuses). A {term}`tool server` cannot add a tool either: the {term}`tool report` leaves out a served tool that no `Tool` has.

A `Tool` has two names that must match the gate:

- `server`: the name of the tool server in the config of the gate, the table `[servers.<name>]` of [step 3 of the gate guide](gate-and-agent.md#3-write-the-config-file-of-the-gate).
- `name`: the name of the tool on that server.

For example, make a small app in your project (`python manage.py startapp tools`), and add `"tools"` to `INSTALLED_APPS`. Write the migration file `tools/migrations/0001_tool.py`. In `dependencies`, name the last migration of reststroke at the time you write it: `python manage.py showmigrations reststroke` lists them.

```python
from django.db import migrations


def add_tool(apps, schema_editor):
    Tool = apps.get_model("reststroke", "Tool")
    Tool.objects.create(
        server="calc",
        name="add",
        arguments={"a": {"type": "integer"}, "b": {"type": "integer"}},
    )


class Migration(migrations.Migration):
    dependencies = [("reststroke", "0001_first_stable_schema")]
    operations = [migrations.RunPython(add_tool, migrations.RunPython.noop)]
```

Do not use `"__latest__"` in `dependencies`: after an upgrade of reststroke that adds a migration, `migrate` stops with `InconsistentMigrationHistory`.

## 2. Declare the arguments

{py:attr}`~reststroke.models.Tool.arguments` holds the declared arguments of the tool. A call must match them. The shape is in the docstring of {py:mod}`reststroke.utils.declaration`, and an empty declaration is a tool with no argument.

The data migration of step 1 does not check the declaration. A migration uses the historical model of the tool ([Django, historical models](https://docs.djangoproject.com/en/6.1/topics/migrations/#historical-models)), which has no custom method. So `Tool.save()` and `Tool.clean()` do not run their check.

A broken declaration is then stored, and the check of a call is less strict than the check of a declaration. It refuses a call for these faults only:

- A declaration or an entry that is not an object refuses each call, whatever arguments it sends.
- An entry refuses each call that sends its argument when its type is unknown, when its `target` is not a boolean or is true on a type other than `string`, or, on a text type (`string`, `object`, `array`, `any`), when its `max_length` is neither null nor an integer of 0 or more, or an `allow_*` flag is not a boolean. When the argument is required, which is the default, a call that leaves it out is refused with `missing_argument`, so such an entry refuses each call.

A `required` that is not a boolean acts by its truth value, and a key that the type does not take does nothing: a misspelt key, or `max_length` and the `allow_*` flags on `integer`, `number` and `boolean`. After the migration, read the declaration on the admin page of the tool: a save there refuses a broken one, with what breaks it.

## 3. Set the visibility when an argument names a record

When the declaration marks an argument `target`, add the tool to the setting [`RESTSTROKE_TARGET_VISIBILITY`](../reference/settings.md#reststroke_target_visibility). Without that entry, reststroke refuses each call that names a record when the call arrives. The refusal is `target_not_declared` in the audit, and the agent gets `target_not_visible` ({py:func}`~reststroke.rights.target_refusal`).

A record can change between the {term}`arrival` and the {term}`forward`. To refuse the call then, add the tool to the setting [`RESTSTROKE_TARGET_VERSION`](../reference/settings.md#reststroke_target_version), with a function that gives the version of the record. The forward then refuses a call whose target has another version, with the code `target_changed`.

## 4. Know the mark "may send data out"

A new tool has the mark "may send data out" ({py:attr}`~reststroke.models.Tool.sends_data_out`, true by default). No "accept" {term}`rule` applies to a marked tool: a person decides its calls, unless a "refuse" rule refuses them. What the person sees, and what reststroke does not check, is in [The marks of a call](decide-calls-in-the-inbox.md#the-marks-of-a-call).

Setting the mark is free, because it only adds a check. Removing it is the step that lets an "accept" rule pass calls, so the admin page checks the rules at the save. While an "accept" rule is in force on the tool, only a superuser removes the mark. "In force" means that the text in force has the effect "accept", is active and has not ended. A rule that starts later counts, because it then accepts calls with no other action, and so does a rule for one person only. A rule on trial does not count, because it accepts no call. With no such rule, a person who may change the tool and write its rules removes the mark alone: no call passes until two persons put an "accept" rule in force. So the migration that adds a tool that only reads can set `sends_data_out=False`, and its tool needs no superuser. The page refuses the removal with the message "Only a superuser can remove this mark while an "accept" rule is in force on the tool."

The admin page of the tool sets the fields below. A change needs the change permission on tools and the right to write rules on that tool ({py:meth}`~reststroke.admin.ToolAdmin.has_change_permission`, {py:func}`~reststroke.rights.can_write_rules`). A page that is out of date is refused: when another person changed a value of the tool after you opened the page, the save stores nothing and the page asks you to open it again.

| Field | What it sets | A change |
| --- | --- | --- |
| "may send data out" | Whether a person decides each call (above) | Is recorded with its actor in a {py:class}`~reststroke.models.ToolMarkEntry`. While an "accept" rule is in force, only a superuser removes the mark |
| "approvals needed" | The number of persons who must accept a call ([Ask for several approvals](#ask-for-several-approvals)) | Is recorded with its actor in a {py:class}`~reststroke.models.ToolApprovalsEntry` |
| "what it does" | One sentence that says what a call does ([Say what the tool does](#say-what-the-tool-does-and-which-argument-matters-most)) | Does not make the tool "to review" |
| "main argument" | The declared argument that matters most ([Say what the tool does](#say-what-the-tool-does-and-which-argument-matters-most)) | Does not make the tool "to review". A change of the argument that the check uses is recorded with its actor in a {py:class}`~reststroke.models.ToolMainArgumentEntry` |
| "kind of work" | The kind that sorts the tool ([Give the tool a kind of work](#give-the-tool-a-kind-of-work)) | Does not make the tool "to review" |
| "what to check" | The criteria for the person who decides ([Give the tool a kind of work](#give-the-tool-a-kind-of-work)) | Does not make the tool "to review" |
| "declaration of the arguments" | The arguments that a call must match (step 2) | Makes the tool "to review" (step 5) |

### Say what the tool does, and which argument matters most

The name `crm/send_message` does not tell a person what a call does, and the arguments show in alphabetical order, whatever their importance. Two optional fields of the admin page of the tool help ({py:attr}`~reststroke.models.Tool.what_it_does` and {py:attr}`~reststroke.models.Tool.main_argument`). They are set under the same right as the other fields, and the save checks that right too.

- "what it does": one sentence, in one language, like "what to check". The decision page shows it beside the exact name of the tool. With no sentence, the page shows the exact name and says that nobody described what the tool does.
- "main argument": the {term}`main argument`, chosen in a list of the arguments that the stored declaration holds. The form refuses a name that the tool does not declare. The decision page lists this argument first. A tool with no argument has only the empty choice. Save a new declaration first, then choose the argument.

Nothing fills these fields from the definition that the tool server serves, because that text is not trusted. The decision page of a call, also a past one, shows the sentence and the main argument as they are now, like the text "what to check". A change of either leaves a reviewed tool reviewed, because neither is part of the definition. A change of the sentence has no record of its own; a change of the main argument has one (below).

A new declaration can drop the main argument. The pages then read it as empty, and the admin page of the tool keeps the stored name in the list, marked "no longer declared", so that the choice does not go away unseen. Choose another argument, or the empty choice, to clear it.

The main argument decides which value the later checks read, so the empty choice turns these checks off, and another choice makes them read another value. Each change that the admin page makes to the argument that the check uses adds a {py:class}`~reststroke.models.ToolMainArgumentEntry`, which nobody edits: the tool and its names, the person, the time, the old and the new argument, and for each of them whether the declaration marks it `target`. The entry follows the argument that the check really uses, so it is written for:

- a first choice, a change of the choice, and the empty choice;
- a new declaration that drops the main argument (the new argument of the entry is then empty), and a new declaration that brings it back;
- a new declaration that marks the main argument as `target`, or takes this mark away, because a `target` is not checked like another argument;
- both at once, in one entry.

A save that changes neither the argument that the check uses nor its mark adds no entry. A change made by code outside the admin writes none, as for the mark and the number of approvals. The entry stays when the tool is deleted, and `purge_audit` removes it with the other records of its kind.

The fact "no precedent" of the main argument reads the accepted calls of the tool, so it slows down with long arguments and with many old calls, and the page of a call slows down with the number of level rules of the tool; keep the retention short ([Empty the content fields](personal-data.md#empty-the-content-fields)) when a page of a call or the list becomes slow.

A call to a tool that may send data out is accepted only after the person copied its main argument, when no earlier accepted call had this value ([Decide calls in the inbox](decide-calls-in-the-inbox.md)). So declare the main argument as a required text of one line: an optional argument that the agent leaves out, a list, an object, an empty text, a text of spaces only and a text of several lines ask for no copy, and an agent can use them to avoid it. A tool with no main argument, and an argument declared `target`, ask for none. The copy proves that the hand passed on the value, not that the person checked it.

### Ask for several approvals

The field "approvals needed" ({py:attr}`~reststroke.models.Tool.approvals_needed`) is the number of different persons who must accept a call to the tool before it is forwarded. It is at least 1, and 1 by default. A person who may change the tool can raise it, and only a superuser can lower it.

To ask for several approvals for some calls only, for example above an amount, give the number to an "ask" rule ([Write and activate rules](write-and-activate-rules.md)).

A call needs the largest of three numbers:

- the number that the arrival stored on the call;
- the number of its tool now;
- the number that the rules in force now give.

A raise thus also covers the calls that wait, and a drop does not lower them. The {term}`decision page` shows "Approvals: 0 of 2" and "Number set by: the tool", or the rule and its version.

- No "accept" rule passes a call to a tool whose number is above 1: the call waits for persons, with the code `several_approvals`. The code of the mark "may send data out" or of the review comes first when the tool has it.
- The person who accepts such a call is not offered a {term}`personal rule`.
- A raise between the acceptance and the forward stops the call: the forward refuses it with `several_approvals`, and the agent gets that code.
- When fewer persons may decide a call than the number that it needs, it waits until a person refuses it or its {term}`deadline` passes. Superusers can give the missing approvals. Count only the persons whose right covers the sensitivity level of the call (step 6).

### Give the tool a kind of work

An administrator writes the {term}`kinds of work <kind of work>` in the admin, for example "Fetch data" or "Pay", with the model permissions on {py:class}`~reststroke.models.KindOfWork`. The kind of a tool is set on its admin page (step 4). A kind gives no right and changes no answer of the gate.

A tool with no kind shows under "No kind". The filter "No kind" of the tool list finds the tools that nobody sorted yet, such as a new action of a tool server.

A kind cannot be deleted while a tool, a call, a rule version or a waiting rule text has it. Its delete page names each type of row that holds it, with the number of rows. It links to the rows that the person may view.

The tool and the kind each have a text "what to check": the criteria that the person who decides applies before accepting a call. The text of a tool is set on its admin page (step 4). The text of a kind is set on the page of the kind, with the model permissions on kinds.

The decision page shows the text of the tool of the call and the text of its kind, under the main argument, with the label "To check, written by an administrator". A text that is not written shows nothing. That kind is the one stored on the call, not the current kind of the tool.

No route of the gate sets these texts. Nothing fills them from the definition that the tool server serves, because that definition is untrusted.

### Write the text "what to check"

This text helps at each call, so write it with care. It says where to look and what is a reason to refuse. A good example: "Check the recipient and the attached files. An address outside the company, or a file that the request does not name, is a reason to refuse." A bad one: "Check carefully."

- The text of a kind of work holds what its tools have in common. The text of a tool holds what is special to it. The page shows both, so do not repeat one in the other.
- Write it in the language of the persons who decide. reststroke does not translate it.
- With no text, the person decides with no help of the host, and the page shows no line for it.

## 5. Review the tool

On each `tools/list`, the gate reports the definition of each tool to reststroke ([The tool report](../adr/004-gate-interface.md#the-tool-report)). A new or changed definition makes the tool "to review" ({py:attr}`~reststroke.models.Tool.to_review`). While it is a {term}`tool to review`, no "accept" rule applies to it.

A person who may change the tool (step 4) reviews it with the link "Review the tool" on its admin page ({py:func}`~reststroke.tools.reviews.review_tool`). That person needs the change permission on tools and the right to write rules on the tool. The right comes from a group with the {py:class}`~reststroke.models.RuleRight` of the tool (step 6); an active superuser has both.

The review page also speaks of the mark "may send data out". A tool with the mark gets the sentence that no "accept" rule applies until a person removes it. A tool with no mark gets a sentence that says it is not marked, that after the review an "accept" rule can pass its calls with no person (unless a call needs more than one approval), and that the mark must be set first if the definition shows that the tool can send data out.

## 6. Give the rights

Each right is one row for a tool and a group, except the right of an agent. Add them in the admin:

| Right | It lets | Notes |
| --- | --- | --- |
| {py:class}`~reststroke.models.CallRight` | The members of the group call the tool within their rights | The right to decide includes it |
| {py:class}`~reststroke.models.DecisionRight` | The members decide the calls to the tool, up to the level of the right | In the inbox, the view "By tool" of "Follow-up" also shows them the calls to the tool, and gives a line for each of its rules on trial, with a link to its page |
| {py:class}`~reststroke.models.RuleRight` | The members write the rules on the tool | In the inbox, the view "By tool" shows them the line of each rule on trial of the tool and its page, without the names of persons or the reasons |
| {py:class}`~reststroke.models.OwnCallRight` | The members decide their own calls to the tool | With no row, a requester who may decide the calls decides their own. With a row, only these groups do |
| {py:class}`~reststroke.models.AgentToolRight` | An "accept" rule passes the calls of an agent to the tool | One row for each agent and tool. Without it, the call waits for a person, and its audit entry cites the rule and says so |

### The level of a right to decide

The level of a {term}`right to decide` is the highest {term}`sensitivity level` of the calls that the group may decide on the tool. It is a whole number from 0, 0 by default, so a new right covers the calls of level 0 only. Raise the level on the admin page of the right when a rule gives calls a higher level ([Write and activate rules](write-and-activate-rules.md)). The decision page shows the level of the call, with the rule and the version that gave it when it is above 0. It names the groups whose right covers that level, or says that only a superuser may decide when none does.

The page of an existing right lists the levels that the rules in force on its tool give, to show which calls a raise opens. It counts the "ask" rules that are active, with a level above 0 and in their dates today. A rule on trial, a rule outside its dates and a waiting text are not counted.

### The records of the rights

The admin records each grant and removal of a `DecisionRight` and of an `OwnCallRight` in a {py:class}`~reststroke.models.DecisionRightEntry`, with the person who acted. A record of a right to decide copies its level. A change of the level alone is recorded as the removal of the old right and the grant of the new one.

A record of an `OwnCallRight` has no level. A right that goes with the delete of its group or its tool is recorded as removed, with no person. A delete in a data migration records nothing ([A tool that leaves a tool server](operator-tasks.md#a-tool-that-leaves-a-tool-server)).

### The rights for a first call

For a first call that a person decides, one row is enough: a `DecisionRight` for the group of that person. Its level must cover the sensitivity level of the call ({py:func}`~reststroke.rights.decision_refusal`). The default level 0 covers a call to which no rule gives a level.

A {term}`requester` with no `CallRight` or `DecisionRight` still makes the call, but the call is then {term}`above the rights`. Only another person may decide it, and a daily limit applies ([`RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`](../reference/settings.md#reststroke_daily_above_rights_limit)). Give the group of the requester a `DecisionRight` or a `CallRight` to avoid that.

A call that a person decides needs no `AgentToolRight`, which only lets an "accept" rule pass the calls of an agent.

## 7. Optional: write rules

With no rule, the calls to the tool that reststroke does not refuse wait for a person. A rule can accept or refuse some calls once a person other than its author, or a superuser, activates it: see [Write and activate rules](write-and-activate-rules.md).

## 8. Let a person accept the first call

1. In the admin, add the person to a group that has a `DecisionRight` on the tool (step 6). Its level must be at least the sensitivity level of the call, and a superuser needs none.
2. The person signs in and opens the {term}`inbox` at the prefix of `reststroke.inbox_urls`, for example `/inbox/` ([Install in your project](../getting-started/install.md#quick-start), step 3).
3. The person opens the call in the list, and accepts or refuses it. The list shows only the calls that the person may decide.

On an {term}`own call`, the accept page can offer the box "Do not ask me again for this tool" ([its conditions](../reference/rules.md#when-the-box-is-offered)).

The sign-in of the inbox is set in [The sign-in page](../getting-started/install.md#the-sign-in-page).

## Check that it works

After the accept, the next page of the inbox says "Call 12 accepted.", with the number of the call. When the call needs more approvals, it says "Your acceptance is recorded. The call waits for 1 more approval." instead. The admin says it on the page of the call.

Once the call is accepted, the agent program {term}`comes back <come back>` with the handle and gets the result ([Read what the agent gets back](gate-and-agent.md#10-read-what-the-agent-gets-back)).

## See also

- [Write and activate rules](write-and-activate-rules.md): the rules of a tool.
- [Decide calls in the inbox](decide-calls-in-the-inbox.md): what the person who decides does.
- [Rules](../reference/rules.md): what a rule compares.
