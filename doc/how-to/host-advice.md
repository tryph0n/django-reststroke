# Advice to the host

This page gives the developer of the {term}`host` the advice that reststroke cannot apply, and the other paths of content out of its database. Start with the checklist; each row links its section or its page.

## Checklist

Each row is one piece of advice, with what to do and where it is.

| Advice | Do | Section |
| --- | --- | --- |
| Django | Turn `DEBUG` off, set `ALLOWED_HOSTS`, use an application server and HTTPS cookies, and run `manage.py check --deploy`. | [Django, deployment checklist](https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/) |
| Static files | Run `collectstatic`, also after each upgrade. | [The static files](../getting-started/install.md#the-static-files) |
| Scheduled jobs | Run `expire_calls` every minute. | [Run the scheduled jobs](scheduled-jobs.md) |
| Sign-in | Name the sign-in ways that open reststroke. | [Choose the sign-in ways](person-sign-in-ways.md) |
| Admin | Keep the admin for the technical team. | [The admin](#the-admin-is-for-the-technical-team) |
| Data out | Put each tool with an effect behind the gate, and keep secrets and access rules out of the system prompt. | [Tools that send data out](#tools-that-send-data-out-and-the-system-prompt) |
| Read size | Give each read tool a limit on the size of its reply. | [A bounded size](#a-read-tool-returns-a-bounded-size) |
| Hidden text | Remove the Unicode "tag" characters from what a read tool returns. | [The "tag" characters](#a-read-tool-removes-the-unicode-tag-characters) |
| Reads | Return only what the requester can see. | [The reads](#the-reads-stay-within-the-rights-of-the-requester) |
| Requester | Filter with the requester of the `_meta` key, not with an argument. | [The `_meta` key](#the-tool-finds-the-requester-in-the-meta-key) |
| Repeats | Keep the stable identifiers that a tool ran, and drop a repeat. | [Drop a repeat](#the-tool-drops-a-call-that-it-already-ran) |
| Target records | Refuse a target record that the requester cannot see, as if it did not exist. | [The target records](#the-tool-refuses-a-target-record-that-the-requester-cannot-see) |
| Browser | Set a Content-Security-Policy with no inline script. | [The policy](#a-content-security-policy-for-the-project) |
| Rate limit | Let the requests that end in `/state/` pass the rate limit of your web server. | [The refresh](#the-refresh-of-the-open-decision-pages) |
| Audit | Give the app a database role that cannot change the audit. | [Audit database role](audit-database-role.md) |
| AI provider | Choose the provider by your own rules. | [The AI provider](#the-ai-provider) |
| Gates | Run one gate for each trust level, with only the tool keys that it needs. | [One gate for each trust level](#one-gate-for-each-trust-level) |
| Messages | Send a message to the persons who decide when a call waits. | [Tell the persons who decide](tell-the-persons-who-decide.md) |

## Other paths of content

- The log `django.request`. Django writes an error report for each server error, and it can show data of the request.
- The log `django.dispatch`. Django writes the errors of the signal receivers to it, with the traceback.
- The emails sent to `ADMINS`. Django sends an error report to each address of this setting.

Django says that ["it's nearly impossible to guarantee that sensitive data won't leak into an error report"](https://docs.djangoproject.com/en/6.1/howto/error-reporting/#filtering-error-reports). Read how to filter these reports, and decide who gets them.

The call arguments are never logged: they live only in the database. No log line of reststroke or of the gate writes an argument, a text of the agent or a key.

## Advice

### The admin is for the technical team

Keep the admin for the technical team. The reason is in [Include the URLs, in "Install in your project"](../getting-started/install.md#include-the-urls).

### Tools that send data out, and the system prompt

Put each tool that has a side effect or sends data out of the host behind the gate. Keep the mark {term}`"may send data out"` on each tool that can send data out: no "accept" rule applies to it ([Add a tool, step 4](add-a-tool.md#4-know-the-mark-may-send-data-out)).

Put no secret and no access rule in the system prompt of the agent ([Security model](../explanation/security-model.md#tools-called-with-no-person)).

### A read tool returns a bounded size

Give each read tool a limit on the size of its reply. A reply that has no limit can fill the context of the agent ([OWASP, LLM10 Unbounded Consumption](https://genai.owasp.org/llmrisk/llm102025-unbounded-consumption/)).

### A read tool removes the Unicode "tag" characters

Make each read tool remove the Unicode "tag" characters (the range U+E0000 to U+E007F) from what it returns. These characters are not visible, and they can hide text that the model reads ([Embrace The Red, hidden Unicode tags](https://embracethered.com/blog/posts/2024/hiding-and-finding-text-with-unicode-tags/)). reststroke does not clean the data of the host.

### The reads stay within the rights of the requester

Make a read tool return only what the requester can see. The acceptance of another person does not widen these reads. The reply of the agent shows the data to the requester and sends it to the AI provider ([Leak through the read tools](../explanation/security-model.md#leak-through-the-read-tools)).

### The tool finds the requester in the `_meta` key

Filter the data of a tool with the `_meta` key `io.github.tryph0n.reststroke/requester` of the tool call. Do not filter with an argument: the arguments come from the model. The gate sets this key from the answer of reststroke ([step 11 of "Run the gate and add an agent"](gate-and-agent.md#11-what-each-tool-server-gets); ADR-004, ["The forward"](../adr/004-gate-interface.md#the-forward)).

With FastMCP, a tool reads the key in `ctx.request_context.meta`. The test tool server `tests/gate_servers.py` reads the same object.

### The tool drops a call that it already ran

Make each tool keep the {term}`stable identifier` of each call that it ran, in the same transaction as its effect. Then drop a call whose identifier it already holds.

The gate never sends a call twice ([At most once](../explanation/security-model.md#at-most-once)), but the same call can reach a tool again. A restore of the database brings back a call that ran. A tool server that hands the work to a queue can get it twice after its own crash.

- The identifier is in the `_meta` key `io.github.tryph0n.reststroke/stable_id` of the tool call: random, unique, never changed, and with no personal data.
- When the effect is outside a database (an email, a payment), give the identifier to that service as its idempotency key. Or keep the identifiers in a store that a restore of the reststroke database does not roll back.
- An agent that sends a call again makes a new call with a new identifier, so the identifier does not catch that repeat.

### The tool refuses a target record that the requester cannot see

Make each tool of the host refuse a call on a target record that the requester cannot see, as if it did not exist. The refusal then does not tell the agent that it exists. reststroke also refuses such a call before it goes to a person ([Add a tool, step 3](add-a-tool.md#3-set-the-visibility-when-an-argument-names-a-record)).

### A Content-Security-Policy for the project

On Django 6.0 and later, add the middleware, the policy and the context processor that gives the nonce to the templates:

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

The inbox and admin pages show text that a model wrote. Django escapes it, and a Content-Security-Policy that allows no inline script is a second layer. reststroke sets no security header ([ADR-006](../adr/006-decider-screens.md#reststroke-sets-no-security-header)), so the policy is a setting of your project ([Django, Content Security Policy](https://docs.djangoproject.com/en/6.1/ref/csp/)).

Django 5.2 has no CSP support: a host on 5.2 sets its policy outside Django, for example in the web server.

The inbox pages hold no inline script, no inline style and no event attribute, so they need no nonce. They use only the style sheets, the fonts and the one script of reststroke, from your static files.

The fonts pass a policy with `default-src 'self'`, as the one above. A policy with a stricter `default-src`, such as `'none'`, needs `font-src 'self'`. Without it, the pages show the font of the system.

That script shows a change of an open call ([ADR-008](../adr/008-decision-page-refresh.md)). It needs a policy that allows the scripts and the requests of your own site, as the one above does.

The nonce is for the admin: from Django 6.1, the admin puts it on its own scripts and styles. An example is the inline style of a change list that has no action bar.

- Without the context processor, the nonce is in the header but not in the pages, and Django warns with the check `security.W027`.
- Start with `SECURE_CSP_REPORT_ONLY`. It blocks nothing, and the browser shows in its console what the policy would block.
- Open each page of your project and read the console, then move the policy to `SECURE_CSP`. A policy that blocks a page of your project must be found before it blocks a person.
- A policy that has a nonce in `style-src` blocks each `style=` attribute. A page of your project, or a template that you override, that has one needs a rule in a style sheet instead.

### The dark theme of the inbox pages

An inbox page that loads `reststroke/pages.css` follows the system of the reader: it is dark when the system is dark. The list of the calls to decide, the page that refuses several calls and the decision page of a call load it; the other inbox pages still load `reststroke/reststroke.css`. To keep the light theme, set one property in a style sheet of your project, which the block `extra_head` of `reststroke/base.html` adds:

```css
.reststroke-inbox {
  --reststroke-color-scheme: light;
}
```

The admin pages keep the theme that the reader chose in the admin.

### The animated passage between pages

A page of your project that loads `reststroke/pages.css` takes part in its animated passage: when the reader goes from one page with this sheet to another of the same origin, a browser that knows `@view-transition` animates the change. CSS lets no sheet limit this rule to a part of a page. A reader who asks the system for less motion sees no animation. To turn it off for every reader, add one line to a style sheet of your project that the page loads after `reststroke/pages.css`:

```css
@view-transition { navigation: none; }
```

A page with this line has no animation, neither when the reader comes to it nor when the reader leaves it.

### The refresh of the open decision pages

If your web server limits the rate of requests, let the requests of the open decision pages pass. Their paths end in `/state/`, under the prefix of the inbox and under the admin. A refused request (403 or 429) stops the refresh, with no message on the page, until the person leaves the tab and comes back. So does an answer that says the session ended, or that the person may no longer open the call.

An open decision page asks the state of its call every 2 s while it is visible, until the call has a final status. The open page of a requester does the same. A call that another person accepted is not final before the gate forwards it, so its page still asks ([ADR-008](../adr/008-decision-page-refresh.md)). A page in a hidden tab asks nothing, and asks again each time the person comes back to it.

A decision that is no longer possible is turned off, the buttons do not move, and the details that the person typed stay. The time left stays as it was when the page loaded. The admin pages that accept and refuse a call do the same. On the page that refuses, "See the call as it is now" keeps the details too. On the page that accepts, it links to the page of the call, which has no field for the details.

The request only reads the database. With the Django setting `SESSION_SAVE_EVERY_REQUEST` on (it is off by default), Django itself saves the session at each request. An open page then writes the session every 2 s, and the session of its person does not end by inactivity.

### The AI provider

When the host has real data, choose its AI provider by your own rules. The provider gets what the agent reads, as [the reads](#the-reads-stay-within-the-rights-of-the-requester) say.

### One gate for each trust level

Run one gate for each trust level of your agents, and give each gate only the tool keys that its agents need. A gate that holds fewer tool keys limits the harm if it is compromised.

For example, the agents that read text from outside the host use a gate that holds only the keys of read tools. The agents that change records use another gate. reststroke knows each gate by the hash of its key in [`RESTSTROKE_GATE_KEY_HASHES`](../reference/settings.md#reststroke_gate_key_hashes) (ADR-004, ["The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate)).
