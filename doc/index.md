---
myst:
  html_meta:
    "property=og:title": django-reststroke
    "property=og:description": "Human-in-the-loop approval for the tool calls of AI agents, in Django: a rule or a person accepts or refuses each call before it reaches its tool."
    "property=og:image": https://django-reststroke.readthedocs.io/en/latest/_static/preview.png
    "property=og:image:width": "1200"
    "property=og:image:height": "630"
    "property=og:image:alt": "A call of an AI agent that would send the client list to contact@example.org, marked \"sends data out\", waits for a person to accept or refuse it."
    "twitter:card": summary_large_image
---

```{include} ../README.md
:relative-images:
:end-before: <!-- home-cards -->
```

::::{grid} 1 1 3 3
:gutter: 3

:::{grid-item-card} Use
For the persons who decide calls, or who see calls in their name.

- {doc}`how-to/decide-calls-in-the-inbox`
:::

:::{grid-item-card} Install and connect
For the team that installs and runs reststroke, and the developer who connects an agent.

- {doc}`getting-started/install`
- {doc}`how-to/gate-and-agent`
- {doc}`how-to/send-the-logs`
- {doc}`explanation/how-it-works`
- {doc}`reference/settings`
:::

:::{grid-item-card} Contribute
For the maintainers of the code.

- {doc}`project/code-map`
- {doc}`project/how-it-is-built`
- {doc}`project/write-the-docs`
:::
::::

```{include} ../README.md
:relative-images:
:start-after: <!-- home-cards -->
:end-before: <!-- clip -->
```

<video id="clip" controls preload="metadata" width="480" height="600" style="max-width: 100%; height: auto" aria-label="Clip of 29 seconds with no sound: a person refuses a call that a hidden instruction caused. The text under it says what it shows.">
<source src="_static/hidden-instruction.mp4" type="video/mp4">
<a href="_static/hidden-instruction.mp4">Download the clip (MP4)</a>
</video>

```{include} ../README.md
:relative-images:
:start-after: <!-- /clip -->
```

```{toctree}
:hidden:
:caption: Use

how-to/decide-calls-in-the-inbox
```

```{toctree}
:hidden:
:caption: Install and connect: getting started

getting-started/install
getting-started/start-without-django
```

```{toctree}
:hidden:
:caption: Install and connect: set up

how-to/gate-and-agent
how-to/gate-on-other-machines
how-to/sign-in-production
how-to/person-sign-in-ways
how-to/add-a-tool
how-to/write-and-activate-rules
how-to/langgraph-agent
how-to/agent-frameworks
```

```{toctree}
:hidden:
:caption: Install and connect: run

how-to/host-advice
how-to/tell-the-persons-who-decide
how-to/audit-database-role
how-to/personal-data
how-to/scheduled-jobs
how-to/operator-tasks
how-to/send-the-logs
project/changelog
project/security
```

```{toctree}
:hidden:
:caption: Install and connect: explanation

explanation/how-it-works
explanation/security-model
explanation/guarantees-map
```

```{toctree}
:hidden:
:caption: Install and connect: reference

reference/settings
reference/public-api
reference/gate-interface
reference/gate-behaviour
reference/gate-config
reference/reason-codes
reference/rules
reference/glossary
API reference <api/index>
```

```{toctree}
:hidden:
:caption: Contribute

project/code-map
project/how-it-is-built
how-to/add-a-rule-type
project/write-the-docs
adr/index
```
