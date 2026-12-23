# Advice to the host

reststroke keeps the data of a call in its database. This page lists the other paths by which content can leave, then gives advice to the host. The advice is for the developer of the host: reststroke cannot do it for you.

## Other paths of content

- The log `django.request`. Django writes an error report for each server error, and it can show data of the request.
- The log `django.dispatch`. Django writes the errors of the signal receivers to it, with the traceback.
- The emails sent to `ADMINS`. Django sends an error report to each address of this setting.

Django says that ["it's nearly impossible to guarantee that sensitive data won't leak into an error report"](https://docs.djangoproject.com/en/6.1/howto/error-reporting/#filtering-error-reports). Read how to filter these reports, and decide who gets them.

The call arguments are never logged: they live only in the database. No log line of reststroke or of the gate writes an argument, a text of the agent or a key.

## Advice

### The admin is for the technical team

Keep the admin for the technical team. The reason is in [step 3 of "Install in your project"](../getting-started/install.md#3-include-the-urls).

### Tools that send data out, and the system prompt

A tool that is not behind the gate has no side effect and sends nothing out of the host. A tool that can send data out has the mark "sends data out", and no "accept" rule applies to it ([Add a tool, step 4](add-a-tool.md#4-know-the-mark-sends-data-out)). The system prompt of the agent contains no secret and no access rule.

### A read tool returns a bounded size

A read tool returns a bounded size. A reply that has no limit can fill the context of the agent.

### A read tool removes the Unicode "tag" characters

A read tool removes the Unicode "tag" characters (the range U+E0000 to U+E007F) from what it returns. reststroke does not clean the data of the host. These characters are not visible, and they can hide text that the model reads ([Embrace The Red, hidden Unicode tags](https://embracethered.com/blog/posts/2024/hiding-and-finding-text-with-unicode-tags/)).

### The reads stay within the rights of the requester

A read tool returns only what the requester can see. The acceptance of another person does not widen these reads, because the reply of the agent shows the data to the requester and sends it to the AI provider.

### The tool finds the requester in the `_meta` key

A tool of the host finds the requester in the `_meta` key `io.github.tryph0n.reststroke/requester` of the tool call. The gate sets it from the answer of reststroke ([step 11 of "Run the gate and add an agent"](gate-and-agent.md#11-what-each-tool-server-gets); ADR-004, ["The forward"](../adr/004-gate-interface.md#the-forward)). The tool filters with this key, not with an argument, because the arguments come from the model. With FastMCP, a tool reads the key in `ctx.request_context.meta`. The test tool server `tests/gate_servers.py` reads the same object.

### The tool drops a call that it already ran

The gate never sends a call twice, but the same call can reach a tool again: a restore of the database brings back a call that ran, and a tool server that hands the work to a queue can get it twice after its own crash. The `_meta` key `io.github.tryph0n.reststroke/stable_id` of the tool call holds the stable identifier of the call: random, unique, never changed, and with no personal data. A tool keeps the identifiers that it ran, in the same transaction as its effect, and drops a call whose identifier it already holds. When the effect is outside a database (an email, a payment), the tool server gives the identifier to that service as its idempotency key, or keeps the identifiers in a store that a restore of the reststroke database does not roll back. An agent that sends a call again makes a new call with a new identifier, so the identifier does not catch that repeat.

### The tool refuses a target that the requester cannot see

A tool of the host refuses, on its side, a call on a target that the requester cannot see. It answers as if the target did not exist, so the refusal does not tell the agent that the target exists. reststroke also refuses such a call before it goes to a person ([Add a tool, step 3](add-a-tool.md#3-set-the-visibility-when-an-argument-names-a-record)).

### A Content-Security-Policy for the project

The inbox and admin pages show text that a model wrote. Django escapes it. A Content-Security-Policy that allows no inline script is a second layer. reststroke sets no security header ([ADR-006](../adr/006-decider-screens.md#reststroke-sets-no-security-header)), so the policy is a setting of your project. Django has a middleware for it from 6.0 ([Django, Content Security Policy](https://docs.djangoproject.com/en/6.1/ref/csp/)). Django 5.2 has no CSP support: a host on 5.2 sets its policy outside Django, for example in the web server, and the settings below are for Django 6.0 and later.

The inbox pages hold no inline script, no inline style and no event attribute, so they need no nonce: they use only the style sheet and the one script of reststroke, from your static files. The script shows a change of an open call ([ADR-008](../adr/008-decision-page-refresh.md)): it needs a policy that allows the scripts and the requests of your own site, as the one below does. The nonce is for the admin, which puts it on its own scripts and styles from Django 6.1, such as the inline style of a change list that has no action bar. Add the middleware, the policy and the context processor that gives the nonce to the templates:

```python
from django.utils.csp import CSP

MIDDLEWARE = [
    # ...
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
]

SECURE_CSP_REPORT_ONLY = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.NONCE],
    "style-src": [CSP.SELF, CSP.NONCE],
    "img-src": [CSP.SELF],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.NONE],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
}

TEMPLATES = [
    {
        # ...
        "OPTIONS": {
            "context_processors": [
                # ...
                "django.template.context_processors.csp",
            ],
        },
    },
]
```

- Without the context processor, the nonce is in the header but not in the pages, and Django warns with the check `security.W027`.
- Start with `SECURE_CSP_REPORT_ONLY`. It blocks nothing, and the browser shows in its console what the policy would block. Open each page of your project and read the console, then move the policy to `SECURE_CSP`. A policy that blocks a page of your project must be found before it blocks a person.
- A policy that has a nonce in `style-src` blocks each `style=` attribute. A page of your project, or a template that you override, that has one needs a rule in a style sheet instead.
- The demo sets `SECURE_CSP` with this policy in `demo/config/settings.py`, on Django 6.0 and later; on 5.2 it sends no policy.

### The refresh of the open decision pages

A decision page that a person keeps open asks the state of its call every 2 s, while the page is visible and until the call has a final status. A call that another person accepted is not final before the gate forwards it, so its page still asks ([ADR-008](../adr/008-decision-page-refresh.md)).

- If your web server limits the rate of requests, let these pass: the paths end in `/state/`, under the prefix of the inbox and under the admin. A refused request (403 or 429) stops the refresh, and the page does not say so, until the person leaves its tab and comes back to it.
- The request only reads the database. With the Django setting `SESSION_SAVE_EVERY_REQUEST` on, Django itself saves the session at each request, so an open page writes the session every 2 s and the session of its person does not end by inactivity. The setting is off by default.

### A database role that cannot change the audit

reststroke refuses to change or delete an audit record in the ORM and in the admin, but raw SQL can. On PostgreSQL, a host can make the database refuse it too: the running project connects with a role that has no UPDATE, DELETE or TRUNCATE on the audit tables. A bug of the app, an SQL injection or a stolen password of the app then cannot change the audit. This is a step of the host: reststroke does not apply it, and its claim stays "append-only in the ORM and the admin".

Use two roles:

- The migration role owns the tables and runs `migrate`.
- The app role is the one that the running project uses. It owns no table, is no superuser and is not a member of the migration role, because ["the right to modify or destroy an object is inherent in being the object's owner, and cannot be granted or revoked in itself"](https://www.postgresql.org/docs/current/ddl-priv.html) (the members of the owning role can inherit it).

On each audit table (the table of each model that cannot be changed), the app role gets SELECT and INSERT, and UPDATE only on the columns that a delete sets to null: when a tool, a group or an agent is deleted, Django runs an UPDATE that sets to null the link of the audit records that cite it. On every other table, the app role keeps the rights that the project needs. If other applications use the same schema, grant on the tables of this project only, or use a dedicated schema: the grant below covers every table of the schema.

Run the first block as a superuser or a role with `CREATEROLE`, and the grants block as the migration role (or a superuser), with the schema of your tables (`public` here) and your own login settings for the app role. First create the role. This runs once, because a second run fails with "role already exists":

```sql
CREATE ROLE reststroke_app LOGIN PASSWORD 'change-me';
```

Then run the grants. Run the whole block as one unit: if a statement fails, nothing applies, and the app role must not be used until it passes.

```sql
BEGIN;

GRANT USAGE ON SCHEMA public TO reststroke_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO reststroke_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO reststroke_app;

REVOKE UPDATE, DELETE, TRUNCATE ON
    reststroke_agentstateentry,
    reststroke_auditentry,
    reststroke_decisionrightentry,
    reststroke_groupmembershipentry,
    reststroke_personstatusentry,
    reststroke_ruleactivation,
    reststroke_ruleremoval,
    reststroke_ruleversion,
    reststroke_teammanagerentry,
    reststroke_toolapprovalsentry,
    reststroke_toolmarkentry,
    reststroke_toolreview
FROM reststroke_app;

GRANT UPDATE (agent_id) ON reststroke_agentstateentry TO reststroke_app;
GRANT UPDATE (tool_id, group_id) ON reststroke_decisionrightentry TO reststroke_app;
GRANT UPDATE (group_id) ON reststroke_groupmembershipentry TO reststroke_app;
GRANT UPDATE (group_id) ON reststroke_teammanagerentry TO reststroke_app;
GRANT UPDATE (tool_id) ON reststroke_toolapprovalsentry TO reststroke_app;
GRANT UPDATE (tool_id) ON reststroke_toolmarkentry TO reststroke_app;
GRANT UPDATE (tool_id) ON reststroke_toolreview TO reststroke_app;

COMMIT;
```

- The running project connects with the app role. Run these commands with the migration role: `migrate` and `purge_audit`. `expire_calls` and `empty_content` run with the app role. `purge_audit` deletes audit records, so the database refuses it to the app role ([Remove the old audit records](operator-tasks.md#remove-the-old-audit-records), [Run the scheduled jobs](scheduled-jobs.md#purge_audit)).
- Run the grants block again (not the `CREATE ROLE`), as the migration role, after each `migrate` that adds a table or a column. A grant covers only the tables that exist when it runs: ["`ALTER DEFAULT PRIVILEGES` ... does not affect privileges assigned to already-existing objects"](https://www.postgresql.org/docs/current/sql-alterdefaultprivileges.html).
- The migration role and a superuser keep every right on the audit. The recipe protects against the app role, not against a person who holds the migration role ([The technical team](../explanation/security-model.md)).
- The grant on the sequences serves the tables whose id is a `serial`, made by Django before 4.1, for example the tables of an older project; Django 4.1 and later make identity columns, which need no right on a sequence. USAGE does not allow `setval`, so the app role cannot set a sequence back.

### The AI provider

A host that has real data chooses its AI provider by its own rules.

### One gate for each trust level

Run one gate for each trust level of your agents. Give each gate only the tool keys that its agents need: a gate that holds fewer tool keys limits the harm if it is compromised. For example, the agents that read text from outside the host use a gate that holds only the keys of read tools. The agents that change records use another gate. reststroke knows each gate by the hash of its key in `RESTSTROKE_GATE_KEY_HASHES` ([Settings](../reference/settings.md#reststroke_gate_key_hashes); ADR-004, ["The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate)).

### Tell the persons who decide when a call waits

A call that waits for a person is seen only when a person opens the inbox. If nobody opens it, the call gets "no" at its deadline, one day by default. reststroke sends the Django signal {py:data}`reststroke.signals.call_waiting` when a call starts to wait, so a receiver of the host can send its own message (email, chat, ticket). The signal goes after the commit, at the arrival of a call that waits and when a forward finds an accepted call changed and the call waits again. It goes for no call that a rule accepts or refuses, and for none that the transaction rolls back. A rule activated later can raise the sensitivity level of a call that waits: no new `call_waiting` goes then, so the persons who may still decide the call can be persons whom nobody told.

The signal {py:data}`reststroke.signals.call_deadline_near` reminds the persons before the deadline. The command `expire_calls` ([Install in your project](../getting-started/install.md#6-expire-the-calls-and-send-the-reminders-every-minute)) sends it once for each call that still waits and can be accepted, when half of its waiting time has passed (12 hours with the default deadline), also when that moment passed before the run. `RESTSTROKE_REMINDER_SECONDS` sets the time left instead ([Settings](../reference/settings.md#reststroke_reminder_seconds)); the value 0 sends none. It goes after the commit, with the same values as `call_waiting`, and a call gets at most one, also when two runs meet at the same time. It goes for no call that a person decided, that waits again after a change, whose tool was removed or whose deadline is past. A receiver of `call_deadline_near` is written like the one below, with this signal in place of `call_waiting`. The mark of the reminder is not part of the fingerprint: a call that got its reminder is accepted with the fingerprint that the person saw.

The signal {py:data}`reststroke.signals.call_refused` tells that a call ended with "no". Each place that ends a call with "no" sends it once, after the commit, with the values `call_id`, `server` and `tool`, and `code`, the stored code of the refusal (not the code that the gate gets): the arrival of a call refused at entry or by a rule (the stored code, such as `missing_argument`, `inactive_requester`, `daily_limit_reached` or `refused_by_rule`), a person who refuses a call, also past its deadline (the fixed code `refused_by_person`, and not the text that the person wrote), the check before the forward (such as `requester_right_lost`), the stop of an agent (`agent_disabled`, `agent_key_changed` or `requester_left_list`, one signal for each open call), and the command `expire_calls` for each call that it moves to "expired" (`deadline_passed`). A call refused at entry can have no tool: `server` and `tool` are then the names that the agent gave. The signal gives no argument value and no text of the agent. A refused attempt to decide, and a call that waits or is accepted, send none; a request refused before a call exists sends {py:data}`reststroke.signals.request_refused` (below). Two runs of the command at the same time send one signal for a call, and a call that a person refused before the run gets none from the expiry. `RESTSTROKE_REFUSAL_SIGNAL = False` turns it off ([Settings](../reference/settings.md#reststroke_refusal_signal)). {py:func}`reststroke.rights.deciders_of` checks no status, so for a refused or expired call it gives the persons whose right covers its tool and its sensitivity level now: a receiver of `call_refused` can tell them, for example, that nobody decided in time (`deadline_passed`). The requester gets no message from it, because the agent already gets the answer.

The signal {py:data}`reststroke.signals.request_refused` tells that the arrival refused a request of a known gate before a call exists. It goes once, after the commit (at once outside a transaction; a host with `ATOMIC_REQUESTS` gets it when the request commits), for each error of the arrival after the check of the key of the gate: `unsupported_media_type`, `invalid_json`, `invalid_field`, `unknown_agent`, `invalid_character`, `unknown_requester` and `unknown_tool`. Its values are `code`, the code of the error that the gate gets (the error has no stored code), and `field`, the name of the key of the request for `invalid_field` and an empty text for the other codes. It gives no call identifier, since nothing is stored, and no value of the request: no key, no server, no tool name, no requester and no argument. It goes for none of these: a request with no key of a known gate (`unknown_gate`), an answer of Django ([Transport](../reference/gate-interface.md#transport)), the key check, the outcome and the tool routes, and a call that arrives. `RESTSTROKE_REFUSAL_SIGNAL = False` turns it off too, and a receiver that raises an error changes nothing: the gate gets the same answer and the other receivers still run. A receiver of this signal runs in the request of the gate: a receiver that does more work for some codes makes the answer slower for them, so move slow work out of it.

Each person chooses the events that send them a message: "every event", or a list of events (a call that starts to wait, the reminder, each refusal code), which can be empty. A person who changed nothing wants a call that starts to wait, the reminder and the refusal at the deadline (`deadline_passed`), and no other refusal. The person sets their own choice on the page "Notifications" of the inbox, which each signed-in person opens from its tab, staff or not, and on the admin page "Notification choices", which each active staff person opens from the admin index with no permission on the model; a manager of a team ("Team managers" in the admin) also sets the choice of each member of the team, and an active superuser sets that of every person. Both pages list and offer only these persons (the inbox page shows each name with its hidden characters as visible escapes, 100 to a page, and answers "not found" for any other person), and nobody else can see or change another choice, also with the model permissions of the admin. A choice changes who gets a message and nothing else: no call, no right and no deadline, so when each person who may decide a call turned an event off, nobody is told and the call still gets "no" at its deadline. reststroke sends no message: the receiver asks {py:func}`reststroke.signals.persons_wanting` before it sends, and a receiver that does not ask sends to each person as before. The choice does not turn on an event that `RESTSTROKE_REFUSAL_SIGNAL = False` or `RESTSTROKE_REMINDER_SECONDS = 0` turned off, because no signal goes then.

The receiver of `call_waiting` and `call_deadline_near` gets `call_id`, `server`, `tool` and `deadline`, and no argument and no text of the agent. {py:func}`reststroke.rights.deciders_of` gives the persons who may decide the call, read at that time from the check of the decision itself. An empty list means that only a superuser may decide.

```python
from django.core.mail import send_mail
from django.dispatch import receiver

from reststroke.rights import deciders_of
from reststroke.signals import EVENT_CALL_WAITING, call_waiting, persons_wanting


@receiver(call_waiting)
def tell_the_deciders(sender, call_id, server, tool, deadline, **kwargs):
    wanted = persons_wanting(deciders_of(call_id), EVENT_CALL_WAITING)
    addresses = [user.email for user in wanted if user.email]
    if addresses:
        send_mail(
            f"A call to {server}/{tool} waits for a decision",
            f"Decide it before {deadline:%Y-%m-%d %H:%M} in the inbox.",
            None,
            addresses,
        )
```

Advice:

- Send to the persons who may decide the call, as `deciders_of()` gives them, and keep those whom `persons_wanting()` gives for the event.
- Put no argument and no text of the agent in a message. They stay in the database ([Other paths of content](#other-paths-of-content)).
- Move slow work out of the receiver. It runs in the request of the gate, before reststroke answers. The gate waits at most `time_limit` seconds (5 by default) and takes a timeout as "no", while reststroke keeps the call pending. Hand the message to a queue, or send it in a thread.
- An error in a receiver changes nothing (also for `call_refused`: the call stays refused or expired, and the gate gets its answer): the call stays stored, the other receivers still run, and the error goes to the log `django.dispatch`.
- A process that stops between the commit and the receivers sends no message. The call still waits in the inbox and ends in "no" at its deadline. The mark of the reminder is stored at the commit, so `expire_calls` sends no second reminder for that call.
- Without the [cron line of `expire_calls`](scheduled-jobs.md), no reminder goes. A receiver of `call_deadline_near` or of `call_refused` runs inside the command, after the commit of the pass, and delays the next calls and the end of the run: move slow work out of it. A receiver of `call_refused` also runs in the request of the gate for a refusal at entry or at the forward, in the request of the inbox or the admin for a refusal by a person, and in the save of an agent or the change of its list that stops its calls: a slow receiver makes these slower.
- In a Django `TestCase`, nothing commits, so the callbacks of `transaction.on_commit()` never run. Use `captureOnCommitCallbacks(execute=True)` to test a receiver.
