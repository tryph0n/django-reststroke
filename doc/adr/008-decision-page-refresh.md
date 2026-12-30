# ADR-008: One small script of the package refreshes the open decision page

| Field | Value |
| --- | --- |
| Status | Accepted |
| Date | 2026-12-21 |
| The facts are on | [Decide calls in the inbox](../how-to/decide-calls-in-the-inbox.md#when-the-call-changes-while-you-read-it) and [Advice to the host](../how-to/host-advice.md#the-refresh-of-the-open-decision-pages) |

In short:

- The page of a call that waits [asks a state URL every 2 s](#a-script-of-the-package-asks-a-state-url), and the server holds every rule and text.
- The script meets [the four conditions of ADR-006](#the-four-conditions-of-adr-006), and it is [not htmx](#options-not-chosen).
- [No decision button moves](#nothing-moves-a-decision-button), and the typed reason stays.
- The page [never takes a new fingerprint](#what-the-page-tells-and-what-it-never-takes).

## Context

A {term}`person who decides` opens a call, reads it and types a reason. Meanwhile, another person can decide the call, or the call can expire. Before this ADR, the page did not say so, and a reload erased the typed reason.

The page must show the change by itself, within about 2 s, because a person waits for it. The typed reason must stay, and no decision button may move. [ADR-006](006-decider-screens.md#no-script-in-the-templates-except-the-one-of-adr-008) sets four conditions and a new ADR for a script.

## Decision

### A script of the package asks a state URL

- The page of a call that waits loads one script, `reststroke/refresh.js`, from the static files of the package. It has no dependency and no build step.
- Every 2 s, the script asks the state URL of the call: `calls/<number>/state/` in the {term}`inbox`, `<number>/state/` in the admin.
- The answer is JSON: the status and its label, the flag `content_changed`, the notice of what changed, the decisions still possible, and the flag `final`.
- The server holds every rule and every text, in `reststroke.pages.refresh`. The script only puts the text in its place and disables buttons.
- The same persons as for the page can read the state, with a GET that only reads the database.

Why:

- The rules are tested and translated with the rest of the package.
- The script stays small enough to read in one minute.
- With htmx, the login page of an ended session would show inside the {term}`decision page`. To ask nothing when hidden, htmx needs code from a string, or a script of the package.

### The four conditions of ADR-006

- **One exact release, with its licence:** the script is a file of the package, with its version and its licence. There is no copy to update.
- **No CDN:** the page loads it with the `static` tag, from the site of the {term}`host`.
- **No code from a string:** the script uses no `eval`, no `Function` and no timer with a string.
- **No inline style:** the script sets no style. It sets text, the class of the status, and the attributes `disabled` and `hidden`. It writes no markup, so a text of the model can never become an element.

Why:

- ADR-006 asks them of any script, so that the pages stay under a strict policy.

### Nothing moves a decision button

- The notice comes after the buttons. It pushes down only the links under it.
- The status shows in the line of the deadline only after a change. On a narrow screen this can wrap that line, but the decisions that it could move are disabled at that moment. The page always shows its scrollbar.
- A decision that is no longer possible is disabled in its place. The button is not removed.

Why:

- A button that moves under the pointer makes the person press another one ([web.dev, Cumulative Layout Shift](https://web.dev/articles/cls)).

### What the page tells, and what it never takes

- The state URL carries what the page showed: the {term}`fingerprint`, the approvals, and whether it had a button that accepts. The answer tells only what changed since then.
- The answer never holds a new fingerprint. When the content of the call changed, the page loses its two decisions and asks the person to read the call again.
- The page that refuses offers the new content as a button of its refusal form, so the typed reason comes back with it. The button decides nothing.

Why:

- A page that took the new fingerprint could send a decision on a content that nobody read.

### When the script asks, and when it stops

- A hidden page asks nothing. When it shows again, it asks at once, also after a stop: the person may have signed in again in another tab.
- After a server error, a network error or 10 s with no answer, the script asks again 2 s later.
- After a redirect (the session ended) or a refusal (a lost right, a call that is gone, a 429), it stops with no word.
- On a final status (forwarded, refused or expired), it stops for good. The page of a call that does not wait loads no script.

Why:

- An accepted call is not final: it can change and wait again.

## Options not chosen

| Option | Why not |
| --- | --- |
| [htmx](https://htmx.org/docs/) 2.0.11, with HTML fragments | It is made for pages that swap many parts. It adds 52 kB of code of a third party to watch, where 3 kB do the work. |
| `<meta http-equiv="refresh">`, or a script that reloads the page | It erases the typed reason and moves the page. |
| Server-sent events or a WebSocket | A host then needs ASGI and one open connection for each page. A delay of 2 s does not ask for it. |
| A confirmation before each decision, in place of buttons that stay in place | It adds a step to every decision, also when nothing changed, and people learn to confirm without reading. |

htmx is worth a new look when several pages must swap parts of their content: the state URL and its rules would stay.

## Consequences

- The policy of a host must allow the scripts and the requests of its own site, as [the policy of Advice to the host](../how-to/host-advice.md#a-content-security-policy-for-the-project) does. Without the script, the page works as before this ADR.
- An open and visible page sends one request every 2 s, which a host that limits the rate of requests [must let pass](../how-to/host-advice.md#the-refresh-of-the-open-decision-pages).
- A page can still be out of date and send a decision. `decide()` refuses it when the call is decided, changed or past its {term}`deadline`: the refresh is not a guard.
- The remaining time, the tabs and the next call stay as they were when the page loaded.
- On a small window (for example 1280x720), [the notice](../how-to/decide-calls-in-the-inbox.md#when-the-call-changes-while-you-read-it) can be out of view. The status at the top still tells each new status and a new content.
- If the number of approvals that a call needs goes up after its {term}`arrival`, then comes back down to one, the notice says nothing of it. The page then does not tell that the next acceptance closes the call.
- The notice tells no new source of the same number of approvals. In both cases, the decision stays correct.
- The test suite runs no browser. A person who changes the script or the layout of the decision page checks them in a browser.
- A second script, or a library, needs a new ADR.

## Evidence

:::{dropdown} The code, the tests, the runs and the sources
- Code: `src/reststroke/static/reststroke/refresh.js`, `src/reststroke/templates/reststroke/refresh.html`, `src/reststroke/pages/refresh.py` (`state_url()`, `refresh_answer()`), `decision_state()` in `src/reststroke/pages/inbox.py` and `CallAdmin.state_view()` in `src/reststroke/admin/calls.py`.
- Tests: `tests/test_decision_refresh.py` and `tests/test_decision_typed_reason.py` (the state URL, its answer and the typed reason), `tests/test_admin_sign_in_bound.py` (the state URL of the admin), and `tests/test_inbox_base.py`: `test_no_template_holds_what_a_strict_csp_blocks` allows the one script element, in `reststroke/refresh.html`, and fails on any other, and `test_the_script_writes_no_markup_no_style_and_runs_no_code_from_a_string` reads the script.
- Runs: the script and the layout were checked with a browser, under the policy of the demo.
- Sources: [web.dev, Cumulative Layout Shift](https://web.dev/articles/cls); [htmx, documentation](https://htmx.org/docs/).
:::
