# ADR-006: Screens of the person who decides: templates, one sheet, CSP

- **Status:** accepted; [ADR-008](008-decision-page-refresh.md) adds the first script
- **Date:** 2026-12-04
- **Issue:** #337 (T5.22, ADR-006 and a strict Content-Security-Policy), on the contract of #336 (T5.21, a base template and one style sheet)

## Context

The screens of the person who decides show text that a model wrote. Django escapes it. A Content-Security-Policy (CSP) that allows no inline script is a second layer: if a page ever shows markup that was not escaped, the browser still does not run it. Django has a CSP middleware since 6.0 ([Django, Content Security Policy](https://docs.djangoproject.com/en/6.1/ref/csp/)). The host must know what the pages of reststroke need, and the decisions behind the templates must be written down.

## Decision

### The contract of the templates and the sheet

- The inbox pages extend `reststroke/base.html`. It has the blocks `title`, `extra_head`, `header`, `nav`, `account`, `messages` and `content`. A host that overrides a template overrides one of these blocks.
- One style sheet, `reststroke/reststroke.css`, holds all the rules. Each class starts with `reststroke-` and each custom property with `--reststroke-`. Each selector has one of two scopes: `.reststroke-inbox` for the inbox pages and `.reststroke-admin` for the admin pages that use reststroke markup (the pages of a call, its history and its decision, and the pages of the tool review). The rules of `.reststroke-admin` set no colour of their own, only the colours of the admin, so the admin keeps its look in light and dark mode.
- No template of the package holds an inline style, a `style` attribute, an event attribute or a script element, except the one script element of [ADR-008](008-decision-page-refresh.md). The test `test_no_template_holds_what_a_strict_csp_blocks` fails when one does.

### reststroke sets no security header

- A reusable app does not set the policy of the whole site: the host knows its other pages, its scripts and its hosts, and reststroke does not.
- The routes of the gate return JSON, so a policy for pages has no use there.
- The admin pages belong to Django.

The host sets the policy. The advice and a policy to start with are in [Advice to the host](../how-to/host-advice.md#a-content-security-policy-for-the-project). The demo sets `SECURE_CSP` in `demo/config/settings.py`, and a browser run shows that the inbox pages and the admin pages that reststroke adds work under it.

### No script, so no htmx for now

At the date of this ADR, no screen needed a script, so the package shipped no htmx and no other script. [ADR-008](008-decision-page-refresh.md) adds the first one, a small script of the package and not htmx. A script comes only when all these conditions hold:

- One exact release is kept in the package, with its licence.
- No CDN: the page loads the script from the package.
- No feature that runs code from a string.
- No inline style added by the library.

### A host override keeps the escaping

A host that overrides a template keeps the escaping and the visible form of hidden characters. The page [Security model](../explanation/security-model.md) says it in its paragraph "Text supplied by the model": "A host that overrides a template must keep these rules."

## Consequences

- A host that has a strict policy needs no exception for the inbox pages: they load only the style sheet and the script of its own site. Its nonce is for the admin.
- A change that adds an inline style or another script to a template fails the guard test.
- A page that needs another script needs a new ADR that meets the four conditions.
