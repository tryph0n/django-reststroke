# ADR-008: Refresh of the open decision page: one small script of the package

- **Status:** accepted
- **Date:** 2026-12-21
- **Issue:** #293 (T6.40, refresh of the decision view)

## Context

A person opens a call, reads it and types a reason. Meanwhile, another person can decide the call, or the call can expire. Before this ADR, the page did not say so: the person saw it only when the decision was refused, or when they loaded the page again, which erases the typed reason.

The page must show the change by itself, within about 2 s, because a person waits for it. Three limits apply:

- The typed reason stays.
- No decision button moves. A button that moves under the pointer makes the person press another one ([web.dev, Cumulative Layout Shift](https://web.dev/articles/cls)).
- The pages work under a strict Content-Security-Policy (CSP), and [ADR-006](006-decider-screens.md#no-script-so-no-htmx-for-now) asks for a new ADR before the first script, with four conditions.

## Decision

### A script of the package asks a state URL

- The page of a call that waits loads one script, `reststroke/refresh.js`, from the static files of the package. It has no dependency and no build step.
- Every 2 s, the script asks the state URL of the call (`calls/<number>/state/` in the inbox, `<number>/state/` in the admin). The answer is JSON: the status and its label (which says "content changed" for a call that waits with a new content), the flag `content_changed`, a text that tells what changed, the decisions that are still possible, and the flag `final` for a final status (below).
- The server holds every rule and every text (`src/reststroke/pages/refresh.py`). The script only puts the text in its place and disables buttons. Reason: the rules are tested and translated with the rest of the package, and the script stays small enough to read in one minute.
- The same persons as for the page can read the state. The request is a GET that only reads the database.

### The options that were not taken

| Option | Why not |
| --- | --- |
| [htmx](https://htmx.org/docs/) 2.0.11, with HTML fragments | It is made for pages that swap many parts. Here one text and one status change. It adds 52 kB (minified) of code of a third party, with its licence, its safe configuration, its updates and its flaws to watch, where 3 kB do the work. It follows the redirect of an ended session and puts the login page inside the decision page, unless the state view answers an ended session in another way than the usual redirect. To ask nothing for a hidden page, it needs a trigger filter, which is code from a string that a strict policy blocks, or a script of the package. |
| `<meta http-equiv="refresh">`, or a script that reloads the page | It erases the typed reason and moves the page. |
| Server-sent events or a WebSocket | A host then needs ASGI and one open connection for each page. A delay of 2 s does not ask for it. |
| A confirmation before each decision, in place of buttons that stay in place | It adds a step to every decision, also when nothing changed, and people learn to confirm without reading. |

htmx is worth a new look when several pages must swap parts of their content. The state URL and its rules would stay; the script would go.

### The four conditions of ADR-006

- **One exact release, with its licence:** the script is a file of the package. It has the version and the licence of the package, so there is no copy to update.
- **No CDN:** the page loads it with the `static` tag, from the site of the host.
- **No code from a string:** the script uses no `eval`, no `Function` and no timer with a string.
- **No inline style:** the script sets no style. It sets text, the class of the status, and the attributes `disabled` and `hidden`. It writes no markup, so a text of the model can never become an element.

The test `test_no_template_holds_what_a_strict_csp_blocks` allows this one script element, in `reststroke/refresh.html`, and fails on any other, inline or not. The test `test_the_script_writes_no_markup_no_style_and_runs_no_code_from_a_string` reads the script.

### Nothing moves a decision button

- The notice comes after the buttons. It pushes down only the links under it.
- The status has a line of its own, so that a longer word does not wrap the title.
- The page always shows its scrollbar, so that a longer page does not get narrower and wrap its text again.
- A decision that is no longer possible is disabled in its place. The button is not removed.

### What the page tells, and what it never takes

- The state URL carries what the page showed: the fingerprint, the approvals, and whether it had a button that accepts. The answer tells only what changed since then.
- The answer never holds a new fingerprint. When the content of the call changed, the page loses its two decisions and asks the person to read the call again. Reason: a page that took the new fingerprint could send a decision on a content that nobody read.
- The page that refuses offers the new content as a button of its refusal form, "Show the call as it is now", so that the answer to it is the page with the new content and the reason that the person typed. The button decides nothing and takes nothing as read: the person refuses with a new click. A refusal that came too late, because the content changed, gets the same answer. The link of the page that accepts has no reason to keep, and stays a link. A person whose session ended loses the reason at the sign-in.

### When the script asks, and when it stops

- A hidden page asks nothing. When it shows again, it asks at once.
- After a server error, a network error or 10 s with no answer, the page stays as it is and the script asks again 2 s later.
- After a redirect (the session ended) or a refusal (the right was lost, the call is gone, or a limit on the rate of requests answers 429), the script stops and the page does not say so. It asks once more each time the person comes back to its tab.
- When the call has a final status (forwarded, refused or expired), it stops for good. An accepted call is not final: it can change and wait again. The page of a call that does not wait loads no script.

## Consequences

- The policy of a host must allow the scripts and the requests of its own site. The policy in [Advice to the host](../how-to/host-advice.md#a-content-security-policy-for-the-project) does. When a policy blocks the script, or the browser runs none, the page works as before this ADR.
- An open and visible page sends one request every 2 s. A host that limits the rate of requests must let them pass: an answer 429 stops the refresh with no word, until the person comes back to the tab.
- A page can still be out of date: a refresh failed or did not come yet. It can then send a decision, and `decide()` refuses it when the call is decided, changed or past its deadline. The refresh is a help for the person and not a guard.
- The remaining time, the tabs and the next call stay as they were when the page loaded.
- The notice comes after the buttons, so that no button moves. On a small window (for example 1280x720), it can be outside the visible part of the page. When the call is accepted, refused or expired, the status at the top changes too. When the content of a call that waits changed, the status at the top says so ("Pending · content changed") and the answer holds the same label, so that a person sees the change in the visible part of the page. A new approval or a deadline that passes leaves the status "Pending", and nothing at the top tells the change.
- The notice tells a number of approvals that changes, except a drop to one approval: the page then does not tell that the next acceptance closes the call. This is rare: the number of the tool or of a rule was raised after the call arrived, then lowered again. The notice does not tell a new source of the same number (the tool or a rule). The decision itself stays correct.
- The test suite runs no browser. It proves the state URL and the rules; the script and the layout were checked with a browser, under the policy of the demo. A person who changes the script or the layout of the decision page checks them again in a browser.
- A second script, or a library, needs a new ADR.
