# ADR-006: The inbox pages hold no inline code, and the host sets the policy

| Field | Value |
| --- | --- |
| Status | Accepted, amended by [ADR-008](008-decision-page-refresh.md) and on 2026-12-30 (a second style sheet, for the time of the redesign) |
| Date | 2026-12-04 |
| The facts are on | [Advice to the host](../how-to/host-advice.md#a-content-security-policy-for-the-project) |

In short:

- The {term}`inbox` pages use [one base template, and each page loads one style sheet](#the-contract-of-the-templates-and-the-sheet).
- [reststroke sets no security header](#reststroke-sets-no-security-header): the {term}`host` sets the policy.
- [No template holds inline code](#no-script-in-the-templates-except-the-one-of-adr-008).

## Context

The screens of the {term}`person who decides` show text that a model wrote, and Django escapes it. A Content-Security-Policy (CSP) that allows no inline script is a second layer. If a page ever shows markup that was not escaped, the browser still does not run it.

## Decision

### The contract of the templates and the sheet

- The inbox pages extend `reststroke/base.html`. It has the blocks `title`, `style_sheet`, `extra_head`, `header`, `nav`, `help`, `account`, `messages` and `content`. A host that overrides a template overrides one of these blocks.
- Each page loads one style sheet. The pages change to a new design one after the other: a page with the old design loads `reststroke/reststroke.css`, and a page with the new one loads `reststroke/pages.css`. No page loads the two. An inbox page chooses its sheet in the block `style_sheet`, an admin page in the block `extrastyle` of the admin. When the last page has changed, `reststroke/reststroke.css` goes away ([#863](https://github.com/tryph0n/django-reststroke/issues/863)).
- In the two sheets, each class starts with `reststroke-` and each custom property with `--reststroke-`. Each selector starts with one of two scopes, also a selector for `body`, a title, a link, a button or a field: `.reststroke-inbox` for the inbox pages and `.reststroke-admin` for the admin pages that use reststroke markup (the page of a call, its decision page, and the pages of the tool review). In `reststroke/pages.css`, a rule on an element of the admin (a title, a link, a button) reaches only the inside of `.reststroke-page`, the block that holds the markup of reststroke. The rules of `.reststroke-admin` set no colour of their own, only the colours of the admin, so the admin keeps its look in light and dark mode. The custom properties of `reststroke/pages.css` follow the same rule: on `.reststroke-admin`, each colour is a variable of the admin.
- Only `@font-face`, `@keyframes`, `@view-transition` and `::view-transition-*` have no scope, because CSS gives them none. The names that they define start with `reststroke-`.

Why:

- With no inline style, a strict policy passes the inbox pages with no exception. The fonts of `reststroke/pages.css` are files of the package, never a `data:` address, which `default-src 'self'` blocks.
- The new design uses the same names for other rules, so a page with the two sheets would take rules from both.
- A host can load a sheet of reststroke in a page of its own. A rule with no scope would change the titles, links and buttons of that page.
- A host restyles the pages by these blocks and names, so they are public. The list of each block, class and custom property is on [Public API](../reference/public-api.md#templates-and-style-sheet).

### reststroke sets no security header

The host sets the policy. The demo sets `SECURE_CSP`, and a browser run shows that the pages of reststroke work under it.

Why:

- A reusable app does not know the other pages, scripts and hosts of the site.
- The routes of the {term}`gate` return JSON, and the admin pages belong to Django.

### No script in the templates, except the one of ADR-008

No template of the package holds an inline style, a `style` attribute, an event attribute or a script element, except the script of [ADR-008](008-decision-page-refresh.md). A script comes only when all these conditions hold:

- One exact release is kept in the package, with its licence.
- No CDN: the page loads the script from the package.
- No feature that runs code from a string.
- No inline style added by the library.

Why:

- A strict policy blocks inline code and code from a string.

### A host override keeps the escaping

A template that the host overrides keeps the escaping and the visible form of hidden characters ([Security model](../explanation/security-model.md#text-supplied-by-the-model)).

Why:

- A text from the model can hold markup, or hidden characters that change what a person reads.

## Options not chosen

| Option | Why not |
| --- | --- |
| reststroke sets the policy of its pages | It does not know the other pages of the site. |
| A nonce on inline code of the inbox | The pages hold no inline code. |
| htmx, or another library | The one page that needs a script got a small script of the package ([ADR-008](008-decision-page-refresh.md#options-not-chosen)). |

## Consequences

- A strict policy needs no exception for the inbox pages, and its nonce is for the admin.
- A template that holds an inline style or another script fails the test `test_no_template_holds_what_a_strict_csp_blocks`.
- Another script needs a new ADR that meets the four conditions.

## Evidence

:::{dropdown} The code, the tests and the runs
- Code: `src/reststroke/templates/reststroke/base.html` (the blocks), `src/reststroke/static/reststroke/reststroke.css` and `src/reststroke/static/reststroke/pages.css` (the two sheets), `src/reststroke/templates/reststroke/refresh.html` (the one script element), and the `SECURE_CSP` of `demo/config/settings.py`.
- Tests: `tests/test_inbox_base.py` (`test_no_template_holds_what_a_strict_csp_blocks`, `test_each_sheet_keeps_its_names_and_scopes`, `test_a_page_that_names_the_new_sheet_does_not_load_the_old_one`).
- Runs: a browser run of the inbox pages and of the admin pages of reststroke, under the policy of the demo.
:::
