# django-reststroke

*Agent actions rest until a human lets them play.*

Human-in-the-loop approval for the [tool calls](https://django-reststroke.readthedocs.io/en/latest/reference/glossary.html#term-tool-call) of AI [agents](https://django-reststroke.readthedocs.io/en/latest/reference/glossary.html#term-agent), in Django: an [MCP](https://django-reststroke.readthedocs.io/en/latest/reference/glossary.html#term-MCP) gateway asks your Django project about each call, a [rule](https://django-reststroke.readthedocs.io/en/latest/reference/glossary.html#term-rule) or a person accepts or refuses it before it reaches its tool, and an append-only audit log keeps every decision until the retention that you set.

<!-- home-cards -->

[![PyPI version](https://img.shields.io/pypi/v/django-reststroke)](https://pypi.org/project/django-reststroke/)
[![Python versions](https://img.shields.io/pypi/pyversions/django-reststroke)](https://pypi.org/project/django-reststroke/)
[![Django versions](https://img.shields.io/pypi/frameworkversions/django/django-reststroke)](https://pypi.org/project/django-reststroke/)
[![Documentation status](https://app.readthedocs.org/projects/django-reststroke/badge/?version=latest)](https://django-reststroke.readthedocs.io/en/latest/)
[![CI](https://github.com/tryph0n/django-reststroke/actions/workflows/ci.yml/badge.svg)](https://github.com/tryph0n/django-reststroke/actions/workflows/ci.yml)
[![License](https://img.shields.io/pypi/l/django-reststroke)](https://github.com/tryph0n/django-reststroke/blob/main/LICENSE)

**Status:** alpha. The API, the settings and the database schema can change between releases, and the [changelog](https://github.com/tryph0n/django-reststroke/blob/main/CHANGELOG.md) lists each breaking change. Not for production use yet.

<!-- clip -->

<p><picture>
<source media="(max-width: 767px)" srcset="https://raw.githubusercontent.com/tryph0n/django-reststroke/v0.1.0/doc/clips/hidden-instruction.narrow.gif" width="480">
<img src="https://raw.githubusercontent.com/tryph0n/django-reststroke/v0.1.0/doc/clips/hidden-instruction.wide.gif" width="880" alt="Clip of 29.5 seconds with no sound: a person refuses a call that a hidden instruction caused. The text under it says what it shows.">
</picture></p>

[Watch the clip as a video with controls](https://django-reststroke.readthedocs.io/en/latest/#clip).

<!-- /clip -->

Play the scene yourself, with no API key of an AI provider: [the README of the demo](https://github.com/tryph0n/django-reststroke/blob/v0.1.0/demo/README.md).

What the clip shows: agents ask before they act, and three calls wait for Bob. One is marked, because its tool can send data out. Alice only asked for a credit note, but this call would send the client list to `contact@example.org`. The text of the agent quotes the cause: an order hidden in the note of an invoice. Bob types "An invoice cannot order this." and refuses the call with the reason "Asked for, but not allowed here". The message is not sent.

What can go wrong when an AI agent calls your tools, and what reststroke does:

| Your problem | Who has it | What reststroke does |
|---|---|---|
| A [prompt injection](https://django-reststroke.readthedocs.io/en/latest/reference/glossary.html#term-prompt-injection), a hidden instruction in what the agent reads, makes it send client data out. | Health and legal teams. | No rule can accept a call to a tool marked ["may send data out"](https://django-reststroke.readthedocs.io/en/latest/reference/glossary.html#term-may-send-data-out), the default: [only a person who sees its exact arguments can let it pass](https://django-reststroke.readthedocs.io/en/latest/explanation/how-it-works.html#exfiltration-mitigation). |
| The agent pays, deletes or changes a record that nobody approved. | Finance, accounting and public services. | [A call that no rule decides waits in the inbox](https://django-reststroke.readthedocs.io/en/latest/explanation/how-it-works.html#human-in-the-loop-approval) for [a person with the right to decide](https://django-reststroke.readthedocs.io/en/latest/reference/glossary.html#term-person-who-decides); past its [deadline](https://django-reststroke.readthedocs.io/en/latest/reference/glossary.html#term-deadline), it gets no. |
| One person asks for an action and approves it, or asks beyond their rights. | Banks that keep duties apart. | [A call above the rights of the requester goes to another person](https://django-reststroke.readthedocs.io/en/latest/how-to/add-a-tool.html#6-give-the-rights), and a tool can let only chosen groups decide their own calls (a [superuser](https://django-reststroke.readthedocs.io/en/latest/reference/glossary.html#term-superuser) always can). |
| What runs is not what the person approved, or it runs twice. | Teams whose agents send payments or refunds. | [Before the forward, reststroke checks the fingerprint (SHA-256) of the call and the rights again](https://django-reststroke.readthedocs.io/en/latest/explanation/how-it-works.html#the-exact-call-at-most-once); the call reaches its tool at most once. |
| The agent leaks the keys of your tools, or calls pass while Django is down. | Any team whose agents use API keys or database credentials. | [Only the gate holds the tool keys](https://django-reststroke.readthedocs.io/en/latest/explanation/how-it-works.html#tool-keys-in-the-gate-fail-closed), and no call passes it while your Django project does not answer. |
| After an incident, nobody can tell who asked, who approved, and when. | Teams that an auditor or a regulator checks, in finance, health and public services. | [Each status change of a call gets an append-only audit entry](https://django-reststroke.readthedocs.io/en/latest/explanation/how-it-works.html#activation-by-another-person-append-only-audit), and a new rule text acts only after another person, or a superuser author, activates it. |

Each guarantee, the guidance that it serves (OWASP, NIST, the EU AI Act, the GDPR, Microsoft and IBM on human oversight) and what the host still does: [the map](https://django-reststroke.readthedocs.io/en/latest/explanation/guarantees-map.html).

What it does not do ([all the limits](https://django-reststroke.readthedocs.io/en/latest/explanation/security-model.html)):

- At most once: when the [tool server](https://django-reststroke.readthedocs.io/en/latest/reference/glossary.html#term-tool-server) does not answer, the [gate](https://django-reststroke.readthedocs.io/en/latest/reference/glossary.html#term-gate) does not send the call again, and its [outcome becomes "unknown"](https://django-reststroke.readthedocs.io/en/latest/reference/glossary.html#term-outcome-unknown).
- Only `tools/list` and the accepted `tools/call` requests reach a tool server; the gate refuses the requests for resources and prompts.
- No detection of prompt injection: a call that a hidden instruction causes meets the same checks as any other call.

## Why the approval of an agent framework is not enough

An agent framework gives a pause and a yes or no. It does not check the rights of the [requester](https://django-reststroke.readthedocs.io/en/latest/reference/glossary.html#term-requester) again before the call goes out, and it keeps no audit trail. reststroke adds rules on each tool, a decision by a person who has the right to decide, a gate that holds the [tool keys](https://django-reststroke.readthedocs.io/en/latest/reference/glossary.html#term-tool-key), and the audit trail. Each team would have to code these again in each tool. An automatic check does not replace a person.

## How a tool call passes

The agent sends each tool call to the gate, an MCP gateway that runs apart from Django and holds the keys of your tools. The gate asks your Django project if the call may pass, and sends only an accepted call to its tool ([how it works](https://django-reststroke.readthedocs.io/en/latest/explanation/how-it-works.html)).

<details>
<summary><strong>Diagram:</strong> the path of one tool call, in key mode: a rule decides at once, or the call waits for a person; the key that each part holds</summary>

![Sequence diagram of the path of one tool call in key mode, with five lifelines (the agent program, the gate, reststroke, the person who decides, the tool server), the key that each part holds (the gate holds the gate key, the tool keys and the handle secret; only the gate reaches the tool server, a requirement of the host), a call that a rule accepts at once and a call that waits for a person (the answer pending with a deadline, the handle that the gate gives the agent, the come back that opens the handle, asks the later answer and checks the content against the handle), then, on both paths, the forward with its requester, the call to the tool with the tool key, the report of the outcome and the result](https://raw.githubusercontent.com/tryph0n/django-reststroke/v0.1.0/doc/diagrams/call-path-readme.drawio.png)

The [full diagram](https://django-reststroke.readthedocs.io/en/latest/explanation/how-it-works.html), with each choice, the main error cases and sign-in mode, is on the page "How it works".

</details>

## Design decisions and checks

Read the [security model](https://django-reststroke.readthedocs.io/en/latest/explanation/security-model.html), the [map of the guarantees to the guidance](https://django-reststroke.readthedocs.io/en/latest/explanation/guarantees-map.html), the [design decisions](https://django-reststroke.readthedocs.io/en/latest/adr/index.html) and [how reststroke is built and checked](https://django-reststroke.readthedocs.io/en/latest/project/how-it-is-built.html).

**How it is built:** the maintainer takes every design decision; AI agents write the code, the tests and the docs, and a separate agent checks each commit.

<details>
<summary>The workflow</summary>

The maintainer sets the plan and shapes each issue with an AI agent, which writes it. The maintainer reads each issue, and each pull request before its merge. One agent builds each issue, a separate agent checks each commit against its issue, and the CI runs the tests and the checks before each merge.

![Activity diagram of the workflow, with one lane for each actor: the maintainer, the agent that writes the issues, the agent that builds, the agent that checks each commit and the CI, and the loops when a check or the CI fails](https://raw.githubusercontent.com/tryph0n/django-reststroke/v0.1.0/doc/diagrams/workflow.drawio.png)

</details>

## Try the demo

The demo runs in Docker with no model key: a Django project with reststroke, the gate, demo tools and a scripted agent that obeys an instruction hidden in a note. Its steps and its walk-through are in [the README of the demo](https://github.com/tryph0n/django-reststroke/blob/v0.1.0/demo/README.md). Its screens, data, emails and logs come in French and in English, in the language of the start.

## Requirements

- Python 3.12 or later.
- Django 5.2 (with Python 3.12 to 3.14) or 6.1. Django 6.0 is excluded.
- PostgreSQL as the default database, and `USE_TZ = True` (the default of Django): both are required ([details](https://django-reststroke.readthedocs.io/en/latest/getting-started/install.html#requirements)). The CI tests run on PostgreSQL.

## Quick start

No Django project yet? [Start without a Django project](https://django-reststroke.readthedocs.io/en/latest/getting-started/start-without-django.html) gives a ready folder.

In a Django project, with a PostgreSQL database:

1. Install the package and the PostgreSQL driver: `pip install django-reststroke "psycopg[binary]"`. On the machine where the gate runs: `pip install "django-reststroke[gate]"`.
2. In the settings, add `"reststroke"` to `INSTALLED_APPS`, a PostgreSQL default database, the template folder, `LOGIN_URL = "login"`, `LOGIN_REDIRECT_URL = "reststroke_inbox:list"` and `LOGOUT_REDIRECT_URL = "login"`.
3. In the root URL configuration, add a login view named `login`, a logout view named `logout`, `path("reststroke/", include("reststroke.urls"))` and `path("inbox/", include("reststroke.inbox_urls"))`.
4. Save the sign-in template `templates/registration/login.html`.
5. Create the tables: `python manage.py migrate`.
6. Create a user with `python manage.py createsuperuser`, start the server and open `/inbox/`: the sign-in page, then "To decide".
7. Run `python manage.py expire_calls` every minute ([the cron line](https://django-reststroke.readthedocs.io/en/latest/how-to/scheduled-jobs.html#quick-start-with-cron)).

The [quick start of the install page](https://django-reststroke.readthedocs.io/en/latest/getting-started/install.html#quick-start) gives the code of each step. Then follow [Run the gate and add an agent](https://django-reststroke.readthedocs.io/en/latest/how-to/gate-and-agent.html).

The agent program can use the FastMCP client, the OpenAI Agents SDK, Pydantic AI or LangGraph: [connect an agent framework](https://django-reststroke.readthedocs.io/en/latest/how-to/agent-frameworks.html) and [connect a LangGraph agent](https://django-reststroke.readthedocs.io/en/latest/how-to/langgraph-agent.html) give a tested recipe for each.

## Links

- Documentation: <https://django-reststroke.readthedocs.io/en/latest/>
- Package: [django-reststroke on PyPI](https://pypi.org/project/django-reststroke/)
- Changelog: [CHANGELOG.md](https://github.com/tryph0n/django-reststroke/blob/main/CHANGELOG.md)
- Roadmap: the [milestones](https://github.com/tryph0n/django-reststroke/milestones) of the repository show what comes before and after 0.1.0.
- Security policy: report a vulnerability privately, as [SECURITY.md](https://github.com/tryph0n/django-reststroke/blob/main/.github/SECURITY.md) explains.
- Contributing: [CONTRIBUTING.md](https://github.com/tryph0n/django-reststroke/blob/main/CONTRIBUTING.md), the developer guide.
- Issues: report a bug or ask a question in the [GitHub issues](https://github.com/tryph0n/django-reststroke/issues).
- License: Apache-2.0, see [LICENSE](https://github.com/tryph0n/django-reststroke/blob/main/LICENSE). The two fonts in the package, Atkinson Hyperlegible Next and Mono, are under the SIL Open Font License 1.1, see [OFL.txt](https://github.com/tryph0n/django-reststroke/blob/main/src/reststroke/static/reststroke/fonts/OFL.txt).

### Background

The sources of the design:

- The [Model Context Protocol specification](https://modelcontextprotocol.io/specification/2026-07-28), revision 2026-07-28: the protocol that the gate speaks. The gate accepts this revision and 2025-11-25.
- The OWASP Top 10 for LLM applications: [LLM01 Prompt Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/) and [LLM06 Excessive Agency](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/), the two risks that the [security model](https://django-reststroke.readthedocs.io/en/latest/explanation/security-model.html#sources) cites first.
- The [EU AI Act, article 14](https://artificialintelligenceact.eu/article/14/) (human oversight): reststroke is a component and makes no claim about it, as the [guarantees map](https://django-reststroke.readthedocs.io/en/latest/explanation/guarantees-map.html#regulatory-position) says.
- [The lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/) (Simon Willison, 2025): the three abilities of an agent (private data, text that it cannot trust, a way to send data out) that, together, let a prompt injection send private data out.

## About the name

Named after the rest stroke, the gypsy jazz picking technique Django Reinhardt used: the pick comes to rest on the next string before the note moves on. Like the pick, each tool call comes to rest at the gate, and moves on only when a rule or a person lets it play.
