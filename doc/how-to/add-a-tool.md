# Add a tool

reststroke refuses a call to a tool that it does not know. This guide adds a tool, then sets who may call it, decide its calls and write its rules. The gate and the agent come first ([Run the gate and add an agent](gate-and-agent.md)).

## 1. Add the `Tool` in code

Only the host adds a {py:class}`reststroke.models.Tool`, in code, for example in a data migration. The admin has no add page ({py:meth}`reststroke.admin.ToolAdmin.has_add_permission` always refuses). A tool server cannot add a tool either: the tool report leaves out a served tool that no `Tool` has (ADR-004, ["The tool report"](../adr/004-gate-interface.md#the-tool-report)).

A `Tool` has two names that must match the gate:

- `server`: the name of the tool server in the config of the gate, the table `[servers.<name>]` of [step 3 of the gate guide](gate-and-agent.md#3-write-the-config-file-of-the-gate).
- `name`: the name of the tool on that server.

For example, in a small app of your project (`python manage.py startapp tools`), with the migration file `tools/migrations/0001_tool.py`. Add `"tools"` to `INSTALLED_APPS`. In `dependencies`, name the last migration of reststroke at the time you write the migration (`python manage.py showmigrations reststroke` lists them). Do not use `"__latest__"`: after an upgrade of reststroke that adds a migration, `migrate` stops with `InconsistentMigrationHistory`:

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
    dependencies = [("reststroke", "0001_release_schema")]
    operations = [migrations.RunPython(add_tool, migrations.RunPython.noop)]
```

## 2. Declare the arguments

{py:attr}`reststroke.models.Tool.arguments` holds the declared arguments of the tool. A call must match them. The shape is in the docstring of {py:mod}`reststroke.utils.declaration`. An empty declaration is a tool with no argument.

The data migration of step 1 does not check the declaration. A migration uses the historical model of the tool ([Django, historical models](https://docs.djangoproject.com/en/6.1/topics/migrations/#historical-models)), which has no custom method, so `Tool.save()` and `Tool.clean()` do not run their check. A broken declaration is then stored and refuses each call that sends the argument of the broken entry, and a misspelt key does nothing, because the check of a call is less strict than the check of a declaration. The admin page of the tool shows the declaration and refuses a broken one with what breaks it, so read it there after the migration.

## 3. Set the visibility when an argument names a record

When the declaration marks an argument `target`, add the tool to the setting `RESTSTROKE_TARGET_VISIBILITY` ([Settings](../reference/settings.md#reststroke_target_visibility)). Without that entry, reststroke refuses each call that names a record when the call arrives. The refusal is `target_not_declared` in the audit, and the agent gets `target_not_visible` ({py:func}`reststroke.rights.target_refusal`).

A record can change between the arrival and the forward. To refuse the call then, add the tool to the setting `RESTSTROKE_TARGET_VERSION` ([Settings](../reference/settings.md#reststroke_target_version)), with a function that gives the version of the record: the forward refuses a call whose target has another version with the code `target_changed`.

## 4. Know the mark "sends data out"

A new tool has the mark "sends data out" ({py:attr}`reststroke.models.Tool.sends_data_out`, true by default). No "accept" rule applies to a marked tool: a person decides its calls, unless a "refuse" rule refuses them.

A person can remove the mark on the admin page of the tool when they have both:

- the change permission on tools, and
- the right to write rules on that tool ({py:meth}`reststroke.admin.ToolAdmin.has_change_permission`, {py:func}`reststroke.rights.can_write_rules`).

Each change of the mark is recorded with its actor, in a {py:class}`reststroke.models.ToolMarkEntry` (written by {py:meth}`reststroke.admin.ToolAdmin.save_model`).

### Ask for several approvals

The admin page of the tool has the field "Approvals needed" ({py:attr}`reststroke.models.Tool.approvals_needed`): the number of different persons who must accept a call to the tool before it is forwarded, at least 1, 1 by default. A person who may change the tool can raise it; only a superuser can lower it. Each change is recorded with its actor in a {py:class}`reststroke.models.ToolApprovalsEntry`.

- To ask for several approvals for some calls only, for example above an amount, give the number to an "ask" rule (step 7).
- The arrival stores the number on the call. A call needs the largest of its stored number, the number of its tool now and the number that the rules in force now give: a raise also covers the calls that wait, and a drop does not lower them. The decision page shows "Approvals: 0 of 2" and "Number set by: the tool", or the rule and its version.
- No "accept" rule passes a call to a tool whose number is above 1: the call waits for persons, with the code `several_approvals` (the code of the mark "sends data out" or of the review comes first when the tool has it). The person who accepts such a call is not offered a personal rule.
- A raise between the acceptance and the forward stops the call: the forward refuses it with `several_approvals`, and the agent gets that code.
- A call that fewer persons may decide than this number waits until a person refuses it or its deadline passes, unless superusers give the missing approvals. Count only the persons whose right covers the sensitivity level of the call (step 6).

### Give the tool a kind of work

An administrator writes the kinds of work (for example "Fetch data" or "Pay") in the admin, with the model permissions on {py:class}`reststroke.models.KindOfWork`, and sets the kind of the tool on its admin page, under the same two conditions as the mark. A kind gives no right and changes no answer of the gate, and a change of the kind does not make the tool "to review". A tool with no kind shows under "No kind": the filter "No kind" of the tool list finds the tools that nobody sorted yet, such as a new action of a tool server. A kind that a tool, a call, a rule version or a waiting rule text has cannot be deleted: its delete page names each type of row that holds it, with the number of rows, and links to the rows that the person may view.

Each of the tool and the kind also has a text "What to check", for the person who decides a call: the criteria to apply before accepting a call to this tool or to a tool of this kind. An administrator writes the text of a tool on its admin page, under the same two conditions as the mark, and the text of a kind on the page of the kind, with the model permissions on kinds. The decision view shows the text of the tool of the call and the text of the kind that the call has (not the current kind of the tool), each tagged "Written by an administrator". No route of the gate sets them, and nothing fills them from the definition that the tool server serves, because that definition is untrusted. A change of a text does not make the tool "to review".

## 5. Review the tool

On each `tools/list`, the gate reports the definition of each tool to reststroke. A new or changed definition makes the tool "to review" ({py:attr}`reststroke.models.Tool.to_review`). While it is to review, no "accept" rule applies to it.

A person who may write rules on the tool reviews it on its admin page ({py:func}`reststroke.tools.reviews.review_tool`). The rules of the report are in ADR-004, ["The tool report"](../adr/004-gate-interface.md#the-tool-report).

## 6. Give the rights

Each right is one row for a tool and a group, except the right of an agent. Add them in the admin:

- {py:class}`reststroke.models.CallRight`: the members of the group may make calls to the tool. The right to decide includes it.
- {py:class}`reststroke.models.DecisionRight`: the members of the group may decide the calls to the tool, up to the right's sensitivity level: a whole number from 0, 0 by default, the highest level of the calls that the group may decide on this tool. A new right covers the calls of level 0 only, so raise the level on the admin page of the right when a rule gives calls a higher level (step 7). The admin page of an existing right lists the levels that the rules in force on its tool give (the rules "ask", active, with a level above 0 and in their dates today; a rule in observation, a rule that has ended or not yet started, and a waiting text are not counted), so that the person who raises a right sees which calls it opens. In the inbox, they also read the tab "History": the history of the calls to the tool and the page of its rules in observation.
- {py:class}`reststroke.models.RuleRight`: the members of the group may write the rules on the tool. In the inbox, they read the tab "History" with the page of its rules in observation only: no history of the calls, no page of a call, and no requester.
- {py:class}`reststroke.models.OwnCallRight`: the members of the group may decide their own calls to the tool. With no row, a requester who may decide the calls decides their own. With at least one row, only these groups decide their own calls.
- {py:class}`reststroke.models.AgentToolRight`: an agent may call the tool. One row for each agent and tool. A call from an agent with no row does not pass by an "accept" rule: it waits for a person, and its audit entry cites the rule and says so.

The admin records each grant and removal of a `DecisionRight` and of an `OwnCallRight` in a {py:class}`reststroke.models.DecisionRightEntry`, with the person who acted. A record of a right to decide copies its sensitivity level, and a change of the level alone is recorded as the removal of the old right and the grant of the new one; a record of an `OwnCallRight` has no level. A right that goes with the delete of its group or its tool is recorded as removed with no person.

For a first call that a person decides, one row is enough: a `DecisionRight` for the group of that person, with a level that covers the sensitivity level of the call ({py:func}`reststroke.rights.decision_refusal`). The default level 0 covers a call to which no rule gives a level. A requester with no `CallRight` or `DecisionRight` still makes the call, but it is then "above their rights": another person decides it, and a daily limit applies ([`RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`](../reference/settings.md#reststroke_daily_above_rights_limit)). Give the requester's group a `DecisionRight` too, or a `CallRight`, to avoid that. A call that a person decides needs no `AgentToolRight`.

## 7. Write and activate the rules with a second person

A person writes a rule in the admin, on the page "Rules" ("Règles"), with its add page. The person needs the model permission on rules and the right to write rules on the tool ({py:class}`reststroke.models.RuleRight`, step 6): the add page needs that right on at least one tool, and a change or a delete needs it on the tool of the rule ({py:func}`reststroke.rights.can_write_rules`). The form writes the waiting text only, never the text in force. The fields of the waiting text ({py:class}`reststroke.models.WaitingRuleText`) are: the effect ("accept", "refuse" or "ask a person"), the argument name and the argument value (an empty argument name covers every call to the tool), the comparison ("is exactly the value", "ends with one of the texts", "is at most the upper bound", "is at least the lower bound" or "is between the two bounds"), "does not match" and the texts (only for "ends with"), the lower and upper bounds (only for the comparisons with bounds), the sensitivity level (only for "ask"; 0 by default), the number of approvals (above 1 only for "ask"; 1 by default), the daily budget, the start and end dates, the mode ("active" or "observation") and the kind of work.

A waiting text can also come from a proposal: on the page of the proposed rules of a tool ([Decide calls in the inbox](decide-calls-in-the-inbox.md), item "History"), the button "Write this rule" writes a rule for every requester with a waiting text that has the effect, the argument name and the text of the proposal (the comparison "is exactly the value" when it has an argument), and the person who pressed as its author. The text starts in the mode "observation", so that the rule changes the answer to no call until a second person activates it, as for every rule text. The page shows the button, and a press writes, only for a person with the right to decide the calls to the tool, the right to write its rules and the model permission to add a rule; before the write, the page reads those again and the proposals again, and writes nothing, saying so, when the proposal no longer holds (a decision of the other outcome, a rule that holds the same text, a tool now marked "sends data out"). A person whose right to decide is below the highest sensitivity level of the calls that persons decided on the tool (a superuser never is) sees no proposal and writes nothing.

The list of the rules has a column "state". For a rule in force it says "Active" only if the rule decides calls today: it says "Ended" after the end date, "Not yet in force" before the start date, and "In observation" for a rule in observation, which decides no call. The day is the day of the time zone of the project (`TIME_ZONE`), the day that decides the calls, and the help texts of the daily budget and of the two dates on the rule page give its name.

A rule on the tool does nothing until a second person activates it: the author cannot activate their own text. The second person opens the change page of the rule, follows the link "Activate the waiting text" in the field "activation", and presses the button "Activate". A superuser may activate a text that they wrote ({py:func}`reststroke.rules.activations.activate_rule`). A weaker text of a rule that gives a level or a number of approvals needs a superuser: the text in force of such a rule is "ask", active, with a sensitivity level above 0 or a number of approvals above 1, and a new text is weaker when it lowers one of the two or changes any field other than these two and the kind of work, because such a change can lower the level or the number of some call. The activation page names these fields and offers the button to a superuser only (`weaker_fields()` in `rules/weakening.py`). From its activation, a rule that gives a level also covers the calls that already wait: a person whose right does not cover the new level no longer sees them in the inbox. A rule with a number of approvals above 1 covers them too, and it stops an accepted call that is not yet forwarded and that fewer persons accepted: the forward refuses it with `several_approvals`. When the waiting text is "ask", active, with a level above 0 and no right to decide on the tool has that level or more ({py:func}`reststroke.rights.only_a_superuser_decides`), the activation page says that only a superuser will decide the calls that the rule covers, and that they wait until a superuser decides them or their deadline passes: raise a right first (step 6) so that the calls do not expire. The page shows no notice for a text whose end date has passed, which covers no call, and shows it for a text that starts later. The notice reads the waiting text alone: the calls that already wait keep the level stored on them, and another rule can give a call a higher level. It is a notice: it blocks the activation of no one and changes no answer; a right or a rule that changes after the page loads changes the decision, not the notice. That notice reads the rights, not the members of the groups, so it does not say that a group with a right has members. A second notice covers a text that is "ask", active, with a number of approvals above 1: when fewer persons than the call needs may decide the calls that it covers ({py:func}`reststroke.rights.persons_who_may_decide`), the page says that they wait until their deadline unless superusers give the missing approvals. When no person may decide them, it says so. The persons are the active members of the groups whose right on the tool covers the level of the text, superusers left out, a person in two groups counted once. The number to reach is the larger of the number of the text and the number of the tool. When no right covers the level, only the first notice shows. This one is a notice too: it blocks nothing, and the members of a group can change after the page loads.

Each removal of a rule, by any path, writes a {py:class}`reststroke.models.RuleRemoval` with the rule, its version in force, the tool names, the person that the rule covers and the person who removed it; a delete in code or with the tool writes it with no person who removed it. A personal rule (step 8) is removed by its person, on the page "My rules" of the inbox, whether it waits or is in force; by a person with the right to write the rules of its tool, in the rule admin, because the managers of a tool keep control of its rules (the rule admin shows the person that the rule covers); and by a superuser. Nobody else removes it. After the removal, the later calls of that person to the tool wait for a person again. The versions and the activation records of the rule stay, because an audit entry may cite them, until the command `purge_audit` removes them ([Remove the old audit records](operator-tasks.md#remove-the-old-audit-records)). As for any rule, only a superuser removes a "refuse" or "ask" rule in force.

## 8. Let a person accept the first call

A person who decides logs in, opens the inbox at the prefix of `reststroke.inbox_urls` ([Install in your project](../getting-started/install.md), step 3, for example `/inbox/`), opens the call in the list, and accepts or refuses it. The list shows only the calls that the person may decide. When the person accepts their own call, within their rights, to a tool that is not marked "sends data out" and that does not reserve own calls to a right that they lack, and the call needs one approval, the accept page offers a box "Do not ask me again for this tool", never ticked in advance. Ticked, the accept also makes a personal rule that accepts their later calls to this tool; the rule acts only after a second person activates it, and until then their calls wait. The person needs a `DecisionRight` for a group that they belong to, with a level that is at least the sensitivity level of the call (step 6; a superuser needs none). Add the person to the group in the admin. The login of the inbox is set in step 3 of the install page.
