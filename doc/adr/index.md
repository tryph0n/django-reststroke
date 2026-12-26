# Design decisions

Each record gives one decision, with its context, its reasons and its consequences.

## In force

| Record | Decision | Date | The facts are on |
| --- | --- | --- | --- |
| [ADR-003](003-reststroke-storage.md) | reststroke stores each call, its decisions and an append-only audit | 2026-11-25 | The docstrings of {py:mod}`reststroke.models`, [Reason codes](../reference/reason-codes.md), [Personal data](../how-to/personal-data.md) and [Gate behaviour](../reference/gate-behaviour.md) |
| [ADR-004](004-gate-interface.md) | The gate asks reststroke before each call | 2026-11-25 | [Gate behaviour](../reference/gate-behaviour.md) and [Gate interface](../reference/gate-interface.md) |
| [ADR-005](005-actions-and-base-images.md) | The pinned actions are audited at each release, not the base images | 2026-12-01 | [How it is built and checked](../project/how-it-is-built.md#before-a-release) and [section 9 of the developer guide](https://github.com/tryph0n/django-reststroke/blob/main/CONTRIBUTING.md#9-publish-a-version) |
| [ADR-006](006-decider-screens.md) | The inbox pages hold no inline code, and the host sets the policy | 2026-12-04 | [Advice to the host](../how-to/host-advice.md#a-content-security-policy-for-the-project) |
| [ADR-007](007-gate-sign-in.md) | In sign-in mode, the gate takes the requester from the token of the end user | 2026-12-08 | [The config file of the gate](../reference/gate-config.md#the-sign-in-mode), [Run the gate and add an agent](../how-to/gate-and-agent.md#12-connect-an-authorization-server) and [Security model](../explanation/security-model.md#sign-in-mode) |
| [ADR-008](008-decision-page-refresh.md) | One small script of the package refreshes the open decision page | 2026-12-21 | [Decide calls in the inbox](../how-to/decide-calls-in-the-inbox.md#when-the-call-changes-while-you-read-it) and [Advice to the host](../how-to/host-advice.md#the-refresh-of-the-open-decision-pages) |

## Not shipped

| Record | Decision | Date |
| --- | --- | --- |
| [ADR-001](001-pause-and-resume.md) | Pause and resume of sensitive tool calls | 2026-11-15 |
| [ADR-002](002-worker-and-orm.md) | Agent runs in the task worker | 2026-11-15 |

```{toctree}
:hidden:

003-reststroke-storage
004-gate-interface
005-actions-and-base-images
006-decider-screens
007-gate-sign-in
008-decision-page-refresh
001-pause-and-resume
002-worker-and-orm
```
