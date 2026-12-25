# ADR-006: The inbox pages hold no inline code, and the host sets the policy

| Field | Value |
| --- | --- |
| Status | Accepted, amended by [ADR-008](008-decision-page-refresh.md) |
| Date | 2026-12-04 |
| Issue | #337 (T5.22, ADR-006 and a strict Content-Security-Policy), on the contract of #336 (T5.21, a base template and one style sheet) |
| The facts are on | [Advice to the host](../how-to/host-advice.md#a-content-security-policy-for-the-project) |

In short:

- The {term}`inbox` pages use [one base template and one style sheet](#the-contract-of-the-templates-and-the-sheet).
- [reststroke sets no security header](#reststroke-sets-no-security-header): the {term}`host` sets the policy.
- [No template holds inline code](#no-script-in-the-templates-except-the-one-of-adr-008).

## Context

The screens of the {term}`person who decides` show text that a model wrote, and Django escapes it. A Content-Security-Policy (CSP) that allows no inline script is a second layer. If a page ever shows markup that was not escaped, the browser still does not run it.

## Decision

### The contract of the templates and the sheet

- The inbox pages extend `reststroke/base.html`. It has the blocks `title`, `extra_head`, `header`, `nav`, `account`, `messages` and `content`. A host that overrides a template overrides one of these blocks.
- One style sheet, `reststroke/reststroke.css`, holds all the rules. Each class starts with `reststroke-` and each custom property with `--reststroke-`. Each selector has one of two scopes: `.reststroke-inbox` for the inbox pages and `.reststroke-admin` for the admin pages that use reststroke markup (the pages of a call, its history and its decision, and the pages of the tool review). The rules of `.reststroke-admin` set no colour of their own, only the colours of the admin, so the admin keeps its look in light and dark mode.

Why:

- With one sheet and no inline style, a strict policy passes the inbox pages with no exception.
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
- Code: `src/reststroke/templates/reststroke/base.html` (the blocks), `src/reststroke/static/reststroke/reststroke.css`, `src/reststroke/templates/reststroke/refresh.html` (the one script element), and the `SECURE_CSP` of `demo/config/settings.py`.
- Tests: `tests/test_inbox_base.py` (`test_no_template_holds_what_a_strict_csp_blocks`).
- Runs: a browser run of the inbox pages and of the admin pages of reststroke, under the policy of the demo.
:::
