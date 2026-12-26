```{include} ../README.md
:relative-images:
:end-before: <!-- home-cards -->
```

::::{grid} 1 2 2 2
:gutter: 3

:::{grid-item-card} Install
:link: getting-started/install
:link-type: doc

Add reststroke to a Django project and open its inbox as a signed-in user.
:::

:::{grid-item-card} Gate an agent
:link: how-to/gate-and-agent
:link-type: doc

Put the gate between your agent and its tool server, step by step.
:::

:::{grid-item-card} How it works
:link: explanation/how-it-works
:link-type: doc

Read why a call waits for a person, and what the gate checks before it forwards.
:::

:::{grid-item-card} Reference
Look up a setting, a public name, a reason code or a term:

- {doc}`reference/settings`
- {doc}`reference/public-api`
- {doc}`reference/reason-codes`
- {doc}`reference/glossary`
:::
::::

```{include} ../README.md
:relative-images:
:start-after: <!-- home-cards -->
```

```{toctree}
:hidden:
:caption: Getting started

getting-started/install
getting-started/start-without-django
```

```{toctree}
:hidden:
:caption: How-to: set up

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
:caption: How-to: decide calls

how-to/decide-calls-in-the-inbox
```

```{toctree}
:hidden:
:caption: How-to: run

how-to/host-advice
how-to/tell-the-persons-who-decide
how-to/audit-database-role
how-to/personal-data
how-to/scheduled-jobs
how-to/operator-tasks
how-to/send-the-logs
```

```{toctree}
:hidden:
:caption: Explanation

explanation/how-it-works
explanation/security-model
explanation/guarantees-map
```

```{toctree}
:hidden:
:caption: Reference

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
:caption: Decisions

adr/index
adr/003-reststroke-storage
adr/004-gate-interface
adr/005-actions-and-base-images
adr/006-decider-screens
adr/007-gate-sign-in
adr/008-decision-page-refresh
```

```{toctree}
:hidden:
:caption: Decisions not shipped

adr/001-pause-and-resume
adr/002-worker-and-orm
```

```{toctree}
:hidden:
:caption: Project

project/how-it-is-built
how-to/add-a-rule-type
project/changelog
project/security
project/write-the-docs
```
