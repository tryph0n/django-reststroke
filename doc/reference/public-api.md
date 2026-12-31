# Public API

A {term}`host`, a {term}`gate` or an {term}`agent program` can rely on the items on this page. Each other module and name is internal and can change in any release.

An item is public when the README, a page of this site or an ADR tells one of them to use it. A change that breaks a user of a public item gets a "Breaking" line in the changelog section of its release ([Changelog](../project/changelog.md)). A change to an internal item gets no such line.

## Settings

Each setting on the [Settings](settings.md) page is public.

## Commands

- `manage.py expire_calls`: see {doc}`its docstring </api/reststroke/management/commands/expire_calls/index>`.
- `manage.py purge_audit`: see {doc}`its docstring </api/reststroke/management/commands/purge_audit/index>` and [Remove the old audit records](../how-to/personal-data.md#remove-the-old-audit-records).
- `manage.py empty_content`: see {doc}`its docstring </api/reststroke/management/commands/empty_content/index>` and [Empty the content fields](../how-to/personal-data.md#empty-the-content-fields).
- `manage.py new_gate_key <file>`: see {doc}`its docstring </api/reststroke/management/commands/new_gate_key/index>`.
- `python -m reststroke.gate.new_handle_secret <file>`: makes the {term}`handle secret` of a gate, see {doc}`its docstring </api/reststroke/gate/new_handle_secret/index>`.
- `python -m reststroke.gate <config file>`, the command that starts the gate: see [Run the gate and add an agent](../how-to/gate-and-agent.md#4-start-the-gate).

## URLs

- `reststroke.urls`: the routes of the gate interface, with `app_name = "reststroke"`. See [Gate interface](gate-interface.md).
- `reststroke.inbox_urls`: the pages of the {term}`inbox`, with `app_name = "reststroke_inbox"`. See {doc}`its docstring </api/reststroke/inbox_urls/index>`.
  - `refuse_calls` (`calls/refuse/`): the page that refuses several calls. `call` holds the number of each call, in the query to open the page and in the form that it posts. No parameter accepts a call.

## Templates and style sheet

A {term}`host` restyles the pages of the {term}`inbox` and the admin pages of reststroke with the blocks of one template, the classes of the style sheets and their custom properties. A page loads one of two sheets: `reststroke/reststroke.css`, or `reststroke/pages.css` for a page with the new design ([ADR-006](../adr/006-decider-screens.md#the-contract-of-the-templates-and-the-sheet)). Each name below is public from 0.1.0, under the rule at the top of this page: a rename or a removal of one of them gets a "Breaking" line in the changelog section of its release, and a new block or a new name is no break. The values of the sheets (colours, sizes, layout) are not public.

The id of an element (such as the one of the main element) and the `data-reststroke-*` attributes are not on this list: they tie the skip link, the help texts of the forms, the notice of a change and the script `reststroke/refresh.js` to their elements.

### Blocks of `reststroke/base.html`

The pages of the inbox extend `reststroke/base.html`. A host overrides one of these blocks in a template of its own, as [ADR-006](../adr/006-decider-screens.md#the-contract-of-the-templates-and-the-sheet) tells.

- `title`: the text of the `<title>` element.
- `style_sheet`: the link to the style sheet of the page. A page with the new design names `reststroke/pages.css` here.
- `extra_head`: the elements that a host adds to `<head>`, such as its own style sheet.
- `header`: the whole header.
- `nav`: the tabs, inside the header.
- `help`: empty, between the tabs and the account zone. A host with its own guide puts its link here. The link also shows to a person who is not signed in, on a sign-in page that extends this template, but not on the page of a refused sign-in. reststroke shows no link here since the page "Help" went away: the address `help/` of the inbox now leads to the first page of the inbox.
- `account`: the name of the person and the "Sign out" button, inside the header.
- `messages`: the list of the Django messages.
- `content`: the content of the page.

### Scope

Each selector of a sheet starts with one of two scopes. Only `@font-face`, `@keyframes`, `@view-transition` and `::view-transition-*` have no scope, because CSS gives them none ([ADR-006](../adr/006-decider-screens.md#the-contract-of-the-templates-and-the-sheet)).

- `reststroke-inbox`: the class of the `<body>` of the inbox pages. The custom properties are set on it.
- `reststroke-admin`: the class that the admin pages of reststroke that use its markup add to the `<body>`: the pages of a call, its history and its decision, and the pages of the tool review.

### Classes

Each class that a sheet styles, a template sets, the Python code writes or the script `refresh.js` sets.

- Header and navigation: `reststroke-skip`, `reststroke-header`, `reststroke-product`, `reststroke-nav`, `reststroke-tabs`, `reststroke-tab`, `reststroke-account`, `reststroke-account-name`, `reststroke-breadcrumb`.
- Messages and notices: `reststroke-messages`, `reststroke-banner`, `reststroke-field-error`.
- Buttons: `reststroke-button`, `reststroke-button-quiet`.
- Lists and tables: `reststroke-calls`, `reststroke-table-box`, `reststroke-request`, `reststroke-request-label`.
- Blocks: `reststroke-panel` (a framed form), `reststroke-wrap` (a text that keeps its line feeds, on the admin pages of the tool review).
- Only in `reststroke/pages.css`:
  - `reststroke-page`: the block that holds the markup of reststroke in an admin page. Around it, the titles, links and buttons are those of the admin.
  - Small texts and fields: `reststroke-by`, `reststroke-note`, `reststroke-field`, `reststroke-tick`, `reststroke-error`, `reststroke-sr-only` (a text for a screen reader only).
  - The notice of a change: `reststroke-notice`, `reststroke-refresh`, `reststroke-changed`.
  - The list of the calls to decide: `reststroke-with-rail`, `reststroke-rail` (the filter by kind of work), `reststroke-rail-tool` (a tool under "By tool" in the menu of Follow-up), `reststroke-body`, `reststroke-start` (the way to the most urgent call), `reststroke-list` (the table), `reststroke-picking` (the form around the table), `reststroke-ticked` (the bar that refuses the ticked calls), `reststroke-sentence` (what a call does), `reststroke-value`, `reststroke-key`, `reststroke-mark`, `reststroke-waits` (the approvals of a call that needs more than one), `reststroke-soon` (a deadline that is near or passed), `reststroke-over` (the page when no call is left).
  - The page "Follow-up": `reststroke-views` (the page with its menu), `reststroke-search` (the form of a period), `reststroke-follow` (its tables), `reststroke-passed-on` (the line of a request of the reader), `reststroke-passed-text` (the message of that request), `reststroke-by-rule` (the line of the calls that a rule accepted).
  - The page that refuses several calls: `reststroke-several`.
  - The page of one rule, proposed or on trial: `reststroke-one-rule`, `reststroke-halves` (where a proposed rule comes from, beside what it would do), `reststroke-act` (what the person can do, at the bottom).
  - A page of boxes to choose, for example "Notifications": `reststroke-beside` (a column of explanations next to the form, under it on a narrow screen), `reststroke-apart` (a title with room above it), `reststroke-choices` (the form), `reststroke-choice` (one row: a box, with or without a group of reasons that opens).
  - The list of the rules of a person, "My rules": `reststroke-rules` (one row for each rule, with its remove button). The page of a sign-in way that is not allowed: `reststroke-barred`. The review page of a tool in the admin: `reststroke-review` (the block that holds it), with `reststroke-wrap` as above.
  - Above and under a call: `reststroke-breadcrumbs` (in the admin), `reststroke-line`, `reststroke-up`, `reststroke-stage`, `reststroke-done`, `reststroke-deadline`, `reststroke-next`, `reststroke-more`, `reststroke-fold`, `reststroke-tip`, `reststroke-to-ask`, `reststroke-who-does`, `reststroke-definition`.
  - The sheet of a call and its parts: `reststroke-slip`, `reststroke-way`, `reststroke-tall`, `reststroke-effect`, `reststroke-tool`, `reststroke-marks`, `reststroke-heard`, `reststroke-goes`, `reststroke-you`, `reststroke-not-mine`.
  - The steps of a call: `reststroke-step`, `reststroke-after`, `reststroke-ring`, `reststroke-sign`, `reststroke-full`, `reststroke-what`, `reststroke-pin`, `reststroke-is-now`, `reststroke-is-on`, `reststroke-is-stop`, `reststroke-is-next`, `reststroke-is-never`, `reststroke-broken`, `reststroke-again`, `reststroke-reason`.
  - The words that come through the agent: `reststroke-agent`, `reststroke-copy`, `reststroke-bubble`, `reststroke-because`, `reststroke-from`, `reststroke-words`, `reststroke-why-text`, `reststroke-proof`, `reststroke-proven`, `reststroke-gone`, `reststroke-strong`, `reststroke-aside`.
  - What goes out: `reststroke-main`, `reststroke-wide`, `reststroke-args`, `reststroke-leaving`, `reststroke-long`, `reststroke-end`, `reststroke-plain` (a main argument that is too long for the large type), `reststroke-escape` (a hidden character shown as its code), `reststroke-check`, `reststroke-facts` (the block "Noted by reststroke"), `reststroke-trail`, `reststroke-here`.
  - The decision: `reststroke-approvals`, `reststroke-blocked`, `reststroke-copyout` (the field in which the person copies the value to accept), `reststroke-two`, `reststroke-guarded` (the buttons do not answer at once), `reststroke-go`, `reststroke-why`, `reststroke-under`, `reststroke-late`, `reststroke-reasons`, `reststroke-place`, `reststroke-pick` (the buttons of the reasons), `reststroke-chosen`, `reststroke-always`, `reststroke-recall` (the reminder before the decision on a narrow screen), `reststroke-asked`.
- A class built from a value (one pattern each):
  - `reststroke-status-<status>`: the status of a call. The values are `pending`, `accepted`, `forwarded`, `refused` and `expired`, and `succeeded` for a call that its tool ran with success. The script `refresh.js` changes this class when the status changes.
  - `reststroke-banner-<level>`: the level of a Django message (`debug`, `info`, `success`, `warning` or `error`).
  - `reststroke-cell-<column>`: a cell of the list of the calls to decide, or of the decisions of the day. The values are `tick`, `action`, `flags`, `requester`, `expires`, `decision` and `tool`.
- The class `reststroke-status` goes with each `reststroke-status-<status>`.

### Custom properties

Set on `reststroke-inbox`. In `reststroke/reststroke.css`:

- Text and surfaces: `--reststroke-ink`, `--reststroke-muted`, `--reststroke-label`, `--reststroke-page`, `--reststroke-paper`, `--reststroke-field`.
- Lines: `--reststroke-rule`, `--reststroke-dotted`, `--reststroke-field-rule`.
- Links and focus: `--reststroke-link`, `--reststroke-link-hover`, `--reststroke-focus`, `--reststroke-hover`, `--reststroke-selection`.
- Colours of a state: `--reststroke-red-border`, `--reststroke-red-text`, `--reststroke-red-bg`, `--reststroke-green-border`, `--reststroke-green-text`, `--reststroke-green-bg`, `--reststroke-ocre-border`, `--reststroke-ocre-text`, `--reststroke-ocre-bg`.
- Fonts: `--reststroke-sans`, `--reststroke-serif`, `--reststroke-mono`.
- Widths: `--reststroke-page-width`, `--reststroke-text-width`, `--reststroke-narrow-width`.

In `reststroke/pages.css`, where `reststroke-admin` sets the same colours and fonts, each colour from a variable of the admin:

- Theme: `--reststroke-color-scheme` (only on `reststroke-inbox`). It is `light dark`, so the pages follow the system. `light` keeps the light theme ([Advice to the host](../how-to/host-advice.md#the-dark-theme-of-the-inbox-pages)).
- Text and surfaces: `--reststroke-ink`, `--reststroke-ink-soft`, `--reststroke-paper`, `--reststroke-desk`.
- Lines: `--reststroke-rule`, `--reststroke-line`.
- What comes through the agent: `--reststroke-copy`, `--reststroke-copy-ink`, `--reststroke-copy-soft`.
- What a person does or writes: `--reststroke-pen`, `--reststroke-pen-soft`, `--reststroke-on-pen`.
- A mark: `--reststroke-mark`.
- Fonts: `--reststroke-sans`, `--reststroke-mono`.
- Space at the sides of the page: `--reststroke-gutter`.

## Python names

The names below are public, in seven groups. Each linked name opens its docstring, which gives its arguments and its cases.

### The admin and the agent lists

A host that writes an admin page for the agents or the tools builds on these names.

| Name | Module | Use |
| --- | --- | --- |
| {py:class}`~reststroke.admin.OneListChangeAdmin` | `reststroke.admin` | The base of an admin page that saves its many-to-many fields as one change of the agent lists. |
| {py:func}`~reststroke.agent_lists.one_change` | `reststroke.agent_lists` | A `with` block that refuses the {term}`open calls <open call>` once, at its end, for a change that writes several list entries. |
| {py:class}`~reststroke.admin.ToolAdmin` | `reststroke.admin` | The admin page of a tool: the mark {term}`"may send data out"`, the declaration, the {term}`kind of work`, the texts "what to check" and "what it does", and the {term}`main argument`. |

[Set the requesters of the agent](../how-to/gate-and-agent.md#7-set-the-requesters-of-the-agent) gives the use of the first two.

### Models and fields

A host reads these models and fields. Its data migration that adds a tool writes a `Tool`, and its code that stops an agent saves an `Agent`.

| Name | Module | Public part |
| --- | --- | --- |
| {py:class}`~reststroke.models.Tool` | `reststroke.models` | The fields `server`, `name`, `arguments`, `sends_data_out`, `what_it_does` and `main_argument`, and the property `to_review` (a {term}`tool to review`). See [Add a tool](../how-to/add-a-tool.md). For a page that reviews a tool: `definition_view()`, what the person reads, and `definition_fingerprint()`, its fingerprint. The page sends back the fingerprint of the definition that it showed, and gives that value to `review_tool()`. |
| {py:class}`~reststroke.models.ToolMainArgumentEntry` | `reststroke.models` | The fields `created_at`, `tool`, `server_name`, `tool_name`, `actor`, `old_argument`, `old_is_target`, `new_argument` and `new_is_target`: the record, written by the admin of the tool, of each change of the main argument that the check uses (`Tool.main_argument_in_force`) or of its mark `target`. Nobody edits it. See [Add a tool](../how-to/add-a-tool.md#say-what-the-tool-does-and-which-argument-matters-most). |
| {py:class}`~reststroke.models.WaitingRuleText` | `reststroke.models` | For a page that activates a rule: `text_view()`, what the person reads (each field of the text by name; the argument name, the value and the name of the kind of work show each hidden character as a visible escape), and `text_fingerprint()`, its fingerprint. The page sends back the fingerprint of the text that it showed, and gives that value to `activate_rule()`. See [Reviews and activations](#reviews-and-activations). |
| {py:class}`~reststroke.models.Agent` | `reststroke.models` | The field `is_active` and `save()`, which refuses the open calls of an agent that it disables. See [Disable an agent](../how-to/gate-and-agent.md#8-disable-an-agent). |
| The declaration of arguments | `reststroke.utils.declaration` | The shape of `Tool.arguments`: see {doc}`its docstring </api/reststroke/utils/declaration/index>`. |
| The migration `0001_release_schema` | `reststroke.migrations` | A data migration of a host that adds a `Tool` names it in its `dependencies` ([Add a tool](../how-to/add-a-tool.md#1-add-the-tool-in-code)). |
| {py:class}`~reststroke.models.AuditEntry` | `reststroke.models` | The fields `created_at`, `call`, `requester`, `origin_reference`, `rights_class`, `actor`, `person`, `rule`, `rule_version`, `old_status`, `new_status`, `reason_code` and `fingerprint`. |
| {py:class}`~reststroke.statuses.CallStatus` | `reststroke.statuses` | The five {term}`statuses of a call <status of a call>`, `pending`, `accepted`, `forwarded`, `refused` and `expired`, which `AuditEntry.old_status` and `new_status` hold. |

### Rights checks

These functions tell who may do what. A host calls them, for example to choose whom to tell about a call.

| Name | Module | Answer |
| --- | --- | --- |
| {py:func}`~reststroke.rights.can_decide` | `reststroke.rights` | Whether a user can decide calls to a tool, of some {term}`sensitivity level`. It does not say that they can decide a given call. |
| {py:func}`~reststroke.rights.can_write_rules` | `reststroke.rights` | Whether a user can write the {term}`rules <rule>` on a tool. |
| {py:func}`~reststroke.rights.deciders_of` | `reststroke.rights` | The persons who may decide a call, as of now. |
| {py:func}`~reststroke.rights.target_refusal` | `reststroke.rights` | The code of the first record of a call that a user cannot see, or `None` ([Settings](settings.md#reststroke_target_visibility)). |
| {py:func}`~reststroke.sign_in_ways.sign_in_allowed` | `reststroke.sign_in_ways` | Whether the sign-in of a request opens the pages of reststroke, by the two sign-in settings ([Settings](settings.md#the-sign-in-and-the-inbox)). |
| {py:func}`~reststroke.sign_in_ways.sign_in_allowed_in_admin` | `reststroke.sign_in_ways` | Whether an admin site that binds the whole admin lets the sign-in of a request in: True on the accept and refuse URLs of a call of that site, whose views check the way themselves, else `sign_in_allowed()`. |

The recipe of [Bind the whole admin](../how-to/person-sign-in-ways.md#6-optional-bind-the-whole-admin) calls `sign_in_allowed_in_admin()`.

### Reviews and activations

A page of the host that reviews a tool or activates a rule calls these functions.

- {py:func}`~reststroke.tools.reviews.review_tool` (`reststroke.tools.reviews`): the review of a tool to review, which marks reviewed the definition that the person saw. A refusal raises `ReviewRefused` (same module), whose `reason_code` holds the code.
- {py:func}`~reststroke.rules.activations.activate_rule` (`reststroke.rules.activations`): `activate_rule(rule, user, fingerprint)`, the {term}`activation by another person` of a rule, which makes its {term}`waiting text` the {term}`text in force`. A refusal raises `ActivationRefused` (same module), whose `reason_code` holds the code.

To write the page that activates a rule, follow these steps.

1. Show the tool of the rule (`rule.tool`), the person that the rule covers (`rule.person`, empty for every person), and each field that `rule.waiting.text_view()` gives, with its name. The field `texts` holds one text per line, so keep its line breaks: without them `a\nb` reads as `a b`, and both can be saved. `rule.waiting` raises `RelatedObjectDoesNotExist` when no text waits, so check first. `text_view()` does not escape the names of the tool and of the persons: escape them yourself. A person can also type `\u202e` as plain characters, which looks like an escaped U+202E in the view, but the two texts have two fingerprints. Do not choose a list of fields yourself: `activate_rule()` cannot see that a page leaves a field out, so a field that the person did not read would be activated. `text_view()` shows each hidden character of the argument name, the value and the name of the kind of work as a visible escape, because a hidden character makes two different texts look the same. `review_tool()` has the same limit: show all that `Tool.definition_view()` gives. That view does not escape hidden characters.
2. Read `rule.waiting.text_fingerprint()` once, when the page is built, and send it back with the confirmation. Do not hash the text yourself, do not store the fingerprint, and do not read it again at the confirmation: a page that reads it again at the confirmation activates a text that nobody read. What the fingerprint covers can change in a later version of reststroke. A page that was opened before an upgrade then gets `text_changed`, and the person reads the text again.
3. Call `activate_rule(rule, user, fingerprint)` with the fingerprint that the page sent. A fingerprint that is empty, or that is not the one of the waiting text read under the lock of the rule, raises `ActivationRefused` with `text_changed`, and nothing is written. [The reason codes](reason-codes.md) lists the other refusals; their order does not depend on the fingerprint.

The fingerprint covers the stored values of each field of the text, and the kind of work itself. A kind that gets a new name between the page and the confirmation does not change it, so the person may confirm a text under the old name of its kind.

### Gate constants

A gate or an agent program reads these constants.

| Name | Module | Value |
| --- | --- | --- |
| {py:data}`~reststroke.gate.revisions.ACCEPTED_REVISIONS` | `reststroke.gate.revisions` | The {term}`MCP` revisions that the gate accepts. |
| {py:data}`~reststroke.gate.server.REQUIRED_FIELDS` | `reststroke.gate.server` | The keys that an agent program gives in the `_meta` of each `tools/call`. In {term}`sign-in mode`, the {term}`token` gives the {term}`requester`. |
| {py:data}`~reststroke.gate.server.OPTIONAL_FIELDS` | `reststroke.gate.server` | The keys that an agent program may add to the `_meta` of a `tools/call`. |

### Scheduled jobs

{py:data}`~reststroke.scheduled_jobs.SCHEDULED_JOBS` (`reststroke.scheduled_jobs`) holds each command that a host runs on a schedule, one {py:class}`~reststroke.scheduled_jobs.ScheduledJob` for each. A scheduler app can create the jobs from it ([Run the scheduled jobs](../how-to/scheduled-jobs.md)).

Each {term}`scheduled job` gives:

| Name | Value |
| --- | --- |
| `command` | The name of the management command. |
| `frequency` | A `timedelta`: the advised time between two runs. |
| `setting` | The name of the setting that makes the job needed, or `None` when the job is always needed. |
| `needed` (a property) | Whether the job is needed now: always, or when its setting is set. |

The margin of a job is not public.

### Signals

reststroke sends four Django signals. Each name opens its docstring, which gives the places that send the signal and its cases. [Choose the signal for each need](../how-to/tell-the-persons-who-decide.md#2-choose-the-signal-for-each-need) gives a receiver for each.

| Signal | Sent when | Values |
| --- | --- | --- |
| {py:data}`~reststroke.signals.call_waiting` | A call starts to wait for a person. | `call_id`, `server`, `tool`, `deadline` |
| {py:data}`~reststroke.signals.call_deadline_near` | A call that waits for a person is near its {term}`deadline`. | `call_id`, `server`, `tool`, `deadline` |
| {py:data}`~reststroke.signals.call_refused` | A call ends with "no". | `call_id`, `server`, `tool`, `code` |
| {py:data}`~reststroke.signals.request_refused` | The {term}`arrival` refuses a request of a known gate before a call exists. | `code`, `field` |

{py:func}`~reststroke.signals.persons_wanting` keeps the persons of a list who want an event, by the {term}`notification choice` of each person ([Keep the persons who want the event](../how-to/tell-the-persons-who-decide.md#3-keep-the-persons-who-want-the-event)). The event names stay the same in later versions:

| Event name | Name in `reststroke.signals` | In `DEFAULT_EVENTS` |
| --- | --- | --- |
| `call_waiting` | {py:data}`~reststroke.signals.EVENT_CALL_WAITING` | yes |
| `call_deadline_near` | {py:data}`~reststroke.signals.EVENT_DEADLINE_NEAR` | yes |
| `refused:<code>`, for each code of {py:func}`~reststroke.signals.refusal_codes` | {py:func}`~reststroke.signals.refused_event`, given the code | only `refused:deadline_passed` |

A person with no stored choice wants the events of {py:data}`~reststroke.signals.DEFAULT_EVENTS`.

## Logger names

Each module logs under its own name, except three. `reststroke.calls.arrivals` logs as `reststroke.arrivals`, `reststroke.tools.definitions` as `reststroke.definitions`, and `reststroke.models.calls` as `reststroke.transitions`. So a host keeps the names that it already sets, and sets one name for the line of each transition.

Each line is at the level WARNING, unless the table gives another level.

| Logger | What it logs |
| --- | --- |
| `reststroke.arrivals` | An arrival refused because no agent has the key of the call. |
| `reststroke.definitions` | A {term}`tool report` refused, whose tools then wait for a review. |
| `reststroke.rights` | A {term}`target record` function of the host that raised, and a target version that cannot be compared. |
| `reststroke.sign_in_ways` | A check of the host for the {term}`sign-in ways <sign-in way>` that raised or did not import. |
| `reststroke.transitions` | Each change of the status of a call, at the level INFO ([The line of each transition](#the-line-of-each-transition)). |
| `reststroke.views` | An arrival with no {term}`agent key`, and a refused check of an agent key. |
| `reststroke.management.commands.expire_calls` | A failed {term}`reminder` pass, at the level ERROR, with the traceback. |
| `reststroke.gate.__main__` | The start of the gate, at the level INFO. |
| `reststroke.gate.agent_key` | A request refused by the check of its agent key. |
| `reststroke.gate.agent_side` | In the agent program, not in the gate: a lost connection or an HTTP status 502, 503 or 504 during a wait (`gate_not_answering`), at the level INFO, and a connection that raised on its exit (`connection_close_failed`), at the level DEBUG. |
| `reststroke.gate.client` | An answer of reststroke that the gate cannot use or that refuses the requester, and an {term}`outcome` or a notice not stored. |
| `reststroke.gate.config` | A URL of `[sign_in]` that uses plain http. |
| `reststroke.gate.server` | A call with no handle or not run, a {term}`tool server` that fails or is closed, and an unreadable request (ERROR, with the traceback). |
| `reststroke.gate.sign_in` | A refused token, and signing keys that could not be fetched. |

- A host sets the loggers outside `reststroke.gate` in its Django project ([Set the logs of the app](../how-to/send-the-logs.md#1-set-the-logs-of-the-app)).
- The `reststroke.gate` loggers, except `reststroke.gate.agent_side`, belong to the gate, which runs as its own process and never imports Django. With no setup, its start command calls `logging.basicConfig(level=logging.INFO)`. These loggers then write at the level INFO and above to standard error, in the [default format of Python logging](https://docs.python.org/3/library/logging.html#logging.basicConfig).
- A host gives the gate its own setup in the table `[logging]` of the config file, a dictionary of `logging.config.dictConfig`. It holds for the loggers of FastMCP and uvicorn too ([Set the logs of the gate](../how-to/send-the-logs.md#2-set-the-logs-of-the-gate)).

### The line of each transition

`reststroke.transitions` writes one line for each change of the status of a call. The arrival, a decision, the {term}`forward`, the expiry and the stop of an agent each change it. The form of the line stays the same in later versions:

```text
call <id>: <old status> -> <new status>, reason=<code> actor=<user id> rule=<rule id> rule_version=<number>
```

- An empty value shows as `-`, and the old status of a new call as `(new)`.
- The line holds identifiers and codes only: never the arguments, the message of the requester or the text of the agent.
- Its record also gives the fields of `call_transition` ([Log record fields](#log-record-fields)).
- The line is written when the change is stored, so a change that is cancelled writes no line.
- An {term}`audit entry` that does not change the status (a fact, an outcome, a refused decision, a rule on trial) writes none.

## Log record fields

Each log line of reststroke and of the gate gives the code of its kind of event, and the main values of its text as separate attributes of its log record, so that a log tool can filter and alert on fields. An error gives its class name, not its text (`reststroke_error_type`).

The codes and the attribute names of this page stay the same in later versions, with these three limits:

- A release can add a code of an event or an attribute. A filter on a code or an attribute that exists is not broken by an added one, so a host does not treat an added one as a break.
- A release can change the level of a line (for example from `WARNING` to `ERROR`). A host that alerts on a level also filters on the code.
- A value of `reststroke_reason_code` never gets another meaning. A release can add a value.

The text of a line is not public, except the form of the [line of each transition](#the-line-of-each-transition).

Every attribute name has the prefix `reststroke_`, so that none clashes with an attribute of the log record (`name`, `module`, `process`). A value that a line has not is left out, not empty. For example, the expiry of a waiting call writes this line:

```text
call 42: pending -> expired, reason=deadline_passed actor=- rule=- rule_version=-
```

Its record has these attributes of reststroke. No person and no rule moved the call, so the actor, the rule and the rule version are left out:

```python
{
    "reststroke_event": "call_transition",
    "reststroke_call_id": "42",
    "reststroke_stable_id": "1f0e6c52-9b7d-4a8e-b3c1-5d2f8e9a0b4c",
    "reststroke_old_status": "pending",
    "reststroke_new_status": "expired",
    "reststroke_reason_code": "deadline_passed",
}
```

No attribute holds an argument, a text of the agent, a key, a token or a text of a tool server. They hold only identifiers, short codes, names of the configuration and types of errors.

A host reads the attributes in a handler, a filter or a JSON formatter. A text format that names one fails on a line of another logger that lacks it.

### The attributes

Each attribute, with its full name:

| Attribute | Value |
| --- | --- |
| `reststroke_event` | The code of the kind of event, on each line. |
| `reststroke_call_id` | The identifier of the call in reststroke, which the audit entries of the call cite (`AuditEntry.call`). |
| `reststroke_stable_id` | The {term}`stable identifier` of the call (`Call.stable_id`), which the tool gets in the `_meta` key `io.github.tryph0n.reststroke/stable_id`. A line has it where its process has it. |
| `reststroke_old_status`, `reststroke_new_status` | The statuses of a transition; no old status for a new call. |
| `reststroke_reason_code` | A short code that says why: the {term}`reason code` of a transition, the code that a refusal or an answer carries, or the short code of a refused token. Never a text. [The values](#the-values-of-the-reason-code) are below. |
| `reststroke_actor_id`, `reststroke_rule_id`, `reststroke_rule_version` | The user, the rule and the rule version of a transition, when it has them. |
| `reststroke_agent` | The name of the agent. |
| `reststroke_tool` | The tool, as `<server>/<name>`. |
| `reststroke_server` | The name of the tool server in the configuration of the gate. |
| `reststroke_mcp_revision` | The MCP revision of a tool server, from the configuration of the gate. |
| `reststroke_http_status` | The HTTP status of an answer of reststroke. |
| `reststroke_error_type` | The class name of an error, never its text. |
| `reststroke_host`, `reststroke_port`, `reststroke_mode` | The address of the gate at its start, and its mode, `key` or `sign_in`. |
| `reststroke_config_field` | The name of a field of the table `[sign_in]` of the configuration of the gate. |

### The codes of the events

Each code of a kind of event, with its line and its attributes. The attributes are named without the prefix: `call_id` is `reststroke_call_id` on the record.

| Code | The line | Attributes |
| --- | --- | --- |
| `call_transition` | The change of the status of a call (`reststroke.transitions`). | `call_id`, `stable_id`, `old_status`, `new_status`, `reason_code`, `actor_id`, `rule_id`, `rule_version` |
| `arrival_agent_key_unknown` | The arrival is refused: no agent has the key of the call. | none |
| `arrival_agent_key_missing` | The arrival is refused: the call has no agent key. | none |
| `agent_check_key_unknown` | The check of an agent key is refused: no agent has the key. | none |
| `agent_check_agent_disabled` | The check of an agent key is refused: the agent is disabled. | `agent` |
| `agent_check_key_ended` | The check of an agent key is refused: the key is past its end date. | `agent` |
| `reminder_pass_failed` | The reminder pass of `expire_calls` failed (with the traceback). | `error_type` |
| `target_function_failed` | The target function of the host raised for the requester without the {term}`superuser` status. | `tool`, `error_type`, `reason_code`; at the forward also `call_id` and `stable_id` |
| `target_version_unreadable` | At the forward, a target version cannot be compared: the version function raised or gave no text, or none was stored. The call is refused with `target_changed`. | `call_id`, `stable_id`, `tool`, `error_type` (`MissingVersion` when no version was stored), `reason_code` |
| `sign_in_function_failed` | The [sign-in check of the host](settings.md#reststroke_person_sign_in_check) raised or did not import. The page answers 403, and a decision is refused with `sign_in_way_not_allowed`. | `error_type`, `reason_code` |
| `tool_report_refused` | The report of the tools of a server is refused, and its tools wait for a review. | `server`, `reason_code` |
| `gate_starting` | The gate starts. | `host`, `port`, `mode` |
| `plain_http` | A URL of `[sign_in]` uses plain http. | `config_field` |
| `agent_key_missing` | A request has no agent key. | none |
| `agent_key_unknown` | reststroke refused the agent key. | none |
| `agent_key_agent_disabled` | The agent of the key is disabled. | none |
| `agent_key_ended` | The key of the agent is past its end date. | none |
| `agent_key_not_checked` | reststroke gave no answer to the check of the agent key. The `reststroke_no_usable_answer` line just before it gives the `http_status` and the `reason_code` of an answer that is not usable, or the `error_type` of an exchange that failed. | none |
| `reststroke_no_usable_answer` | reststroke gave no usable answer. | `call_id`, `http_status`, `reason_code` (of an answer) or `error_type` (the exchange failed) |
| `unknown_requester` | reststroke refused the call: unknown requester. | none |
| `tool_report_notice_failed` | reststroke did not take the notice of a refused tool report. | `server`, `http_status`, `error_type` |
| `outcome_not_stored` | reststroke did not store the outcome of a forwarded call. | `call_id`, `stable_id`, `http_status`, `error_type` |
| `handle_not_made` | The gate made no handle for a pending call. | `call_id`, `reason_code` |
| `forward_failed` | The forward to a tool server failed. | `call_id`, `stable_id`, `server`, `error_type` |
| `request_unreadable` | The entrance could not read a request and refused it. | none |
| `tool_list_failed` | The tool list of a tool server failed. | `server`, `mcp_revision` |
| `tool_server_held_closed` | The gate holds a tool server closed and refuses a call: its tool list or its report failed. The server itself may run, for example when reststroke is down. When reststroke did not store the report of the tools, `error_type` is `ToolsNotStored`: `reason_code` gives the code of a refused report, and for any other end only the text of the line gives the status or the error behind it. | `server`, `error_type`, `reason_code` |
| `requester_changed` | The forward names another requester than the one checked. | `call_id`, `stable_id`, `reason_code` |
| `call_content_unusable` | The later answer of a call has no usable content. | `call_id`, `reason_code` |
| `call_content_changed` | The call changed after the check, so the gate runs nothing. | `call_id`, `reason_code` |
| `unknown_tool_server` | The call names a tool server that the gate does not serve. | `call_id`, `reason_code` |
| `signing_keys_fetch_failed` | The signing keys of the sign-in could not be fetched. | `error_type` |
| `token_exp_not_finite` | The token has an `exp` that is not finite. | none |
| `token_checks_failed` | The token did not pass the library checks. | `error_type` (of the last failed fetch of the keys) |
| `token_claims_refused` | The claims of the token are refused: `reason_code` is `no_exp`, `no_sub`, `no_requester_claim` or `client_id_not_allowed`. A token that has expired gives `token_checks_failed`. | `reason_code` |
| `gate_not_answering` | In the agent program: a come back lost its connection, got no byte before the answer, or got the HTTP status 502, 503 or 504, so the program asks again with the same handle (`reststroke.gate.agent_side`). | `error_type` (`GateAway` for a status) |
| `connection_close_failed` | In the agent program: a closed connection to the gate raised on its exit (`reststroke.gate.agent_side`). | `error_type` |

### The values of the reason code

`reststroke_reason_code` holds the value of a short code. The values that the gate makes itself:

| Value | Meaning |
| --- | --- |
| `no_exp`, `no_sub`, `no_requester_claim`, `client_id_not_allowed` | `token_claims_refused`: the token has no `exp`, no `sub`, no requester claim, or a client ID that is not allowed. |
| `bad_call` | `handle_not_made`: no handle can hold the call. |
| `bad_content` | `call_content_unusable`: the later answer of the call has no usable content. |
| `unknown_server` | `unknown_tool_server`: the call names a tool server that the gate does not serve. |
| `call_changed` | `call_content_changed` and `requester_changed`: the call changed after the check. It is also the code that the agent gets. |
| `invalid_json` | `reststroke_no_usable_answer`: reststroke answered this code, or its answer is not JSON. For a refused tool report, `tool_server_held_closed` and `tool_report_refused` also give the code that reststroke answered. |
| `not_an_object` | `reststroke_no_usable_answer`: the answer is JSON but not an object. |
| `bad_answer` | `reststroke_no_usable_answer`: `answer` is missing or unknown, the answer about a call has no text in `call`, or the check of an agent key got a "no" with an unknown reason. |
| `bad_reason`, `bad_requester`, `bad_stable_id` | `reststroke_no_usable_answer`: the `reason` of a "no", the `requester` or the `stable_id` is not a text. An absent one does not give this code. |
| `bad_deadline` | `reststroke_no_usable_answer`: the `deadline` of a "pending" answer is absent, not an ISO 8601 text, or has no UTC offset. |
| `unshown` | `reststroke_no_usable_answer`: the code of the answer is not a short code, so the gate does not show it. |
| `status_<NNN>` | `tool_server_held_closed` (gate) and `tool_report_refused` (reststroke): reststroke refused the tool report with the HTTP status `<NNN>` and no short code. |

The other values come from reststroke: a stored [reason code](reason-codes.md), or the code of an [error](gate-interface.md#errors).

## The interface of a gate

The routes of the gate interface, their URL names, paths, bodies and answers are in [Gate interface](gate-interface.md#routes).

## The agent side of the gate

The helper of an agent program is in `reststroke.gate.agent_side`. It needs the extra `gate` (FastMCP and httpx2), imports no Django, no agent framework and not the gate server, and logs as `reststroke.gate.agent_side` ([Logger names](#logger-names)). That logger runs in the agent program, not in the gate. [Connect a LangGraph agent to the gate](../how-to/langgraph-agent.md#6-wait-for-a-person-and-send-the-call-once) uses it, and [Connect an agent framework to the gate](../how-to/agent-frameworks.md) shows it with the FastMCP client and Pydantic AI.

| Name | Use |
| --- | --- |
| {py:func}`~reststroke.gate.agent_side.send_call` | Sends one call with its `_meta` and returns its final answer, waiting for a person when the call waits. It never repeats the first send: an error of that send is raised, whatever the HTTP status. A result that arrived reaches the program: it is not checked against the output schema of the tool, and the client asks for no second list of tools after it. |
| {py:func}`~reststroke.gate.agent_side.wait_for_decision` | Comes back to a call that waits, with its handle, until the answer is final, the deadline passes or the wait limit passes. Neither cuts a poll whose tool still runs: only `tool_time_limit` of the gate does. It asks again after a lost connection and on the HTTP statuses 502, 503 and 504. Any other status ends the wait with an error. A poll that gets no byte for `SILENCE_LIMIT` seconds is not waited for: before the answer starts, it asks again; after it started, the wait ends with the tool error `may_have_run`. It never gives `no` with an empty reason: that answer of the gate becomes `may_have_run` too. |
| {py:func}`~reststroke.gate.agent_side.pending_body` | Returns the body of a result (the MCP result of `GateConnection.call_tool`, or the result of a FastMCP client) that says a person has not decided yet (the handle and the deadline), or `None` for any other result, a tool error with a text that is not JSON included. |
| {py:func}`~reststroke.gate.agent_side.pending_text_body` | The same for the text of a tool error, for a framework that gives the error as an exception: the body, or `None` for any other text. |
| {py:class}`~reststroke.gate.agent_side.GateAnswer` | The final answer: `text`, `is_error` and `waited`. |
| {py:class}`~reststroke.gate.agent_side.GateConnection` | A FastMCP client on one transport, opened again after a lost connection. It lists the tools once, before its first call, so the client can send an argument that a tool marks for a header (`x-mcp-header`). `call_tool` returns the MCP result as it came, with no `.data`. |
| {py:class}`~reststroke.gate.agent_side.GateAway` | The error of an HTTP status 502, 503 or 504, from the gate or a proxy in front of it: an `MCPError` with the code and the message of the MCP client. |
| {py:func}`~reststroke.gate.agent_side.is_lost` | Tells a lost connection from a refusal of the gate. `GateAway` is not a lost connection: the gate or a proxy answered. After a first send, a 502 or a 504 does not say that the call did not run: do not send it again before a person has checked. |
| {py:func}`~reststroke.gate.agent_side.poll_interval_value` and {py:func}`~reststroke.gate.agent_side.wait_limit_value` | Check a poll interval (above 0, at most 60 seconds) and a wait limit (above 0, at most one day), and raise `ValueError` outside. |
| {py:data}`~reststroke.gate.agent_side.POLL_INTERVAL_MAX` and {py:data}`~reststroke.gate.agent_side.WAIT_LIMIT_MAX` | The two upper limits, in seconds. |
| {py:data}`~reststroke.gate.agent_side.SILENCE_LIMIT` | The seconds (300) that a POST waits for a byte of its answer, when its HTTP client gives no read limit. A limit of the client stays; under 15 seconds, the interval of the pings of the gate, it cuts a tool that still runs. A first send that reaches it raises a lost connection (`is_lost` is true) and is not sent again. |
| {py:data}`~reststroke.gate.names.META_PREFIX` and {py:data}`~reststroke.gate.names.ANSWER_TOOL` | The prefix of the `_meta` keys and the name of the come-back tool. Also importable from `reststroke.gate.server`. |

- The `_meta` keys carry the prefix `io.github.tryph0n.reststroke/`. See {doc}`the docstring of the gate server </api/reststroke/gate/server/index>`.
- The come-back tool is `reststroke-answer`. See {doc}`the docstring of the gate server </api/reststroke/gate/server/index>`.
- The codes and the texts of the results that the agent gets: see [The codes that the agent gets](gate-interface.md#the-codes-that-the-agent-gets).
- The config format of the gate: see [The config file of the gate](gate-config.md).
