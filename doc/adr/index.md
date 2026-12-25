# Design decisions

Each page records one decision: its context, the decision, its reasons and its consequences.

- [ADR-001: Pause and resume of sensitive tool calls](001-pause-and-resume.md): how the brick mode pauses an agent run on a sensitive tool call and resumes it in another process after the decision. Not shipped: the brick mode is not planned.
- [ADR-002: Agent runs in the task worker](002-worker-and-orm.md): where the brick mode runs the agent: in a background task of the Django project, outside the web request. Not shipped: the brick mode is not planned.
- [ADR-003: reststroke stores each call, its decisions and an append-only audit](003-reststroke-storage.md): the models of the crossroads, the five statuses of a call and the append-only audit.
- [ADR-004: The gate asks reststroke before each call](004-gate-interface.md): the HTTP interface between a gate and reststroke: the keys, the answers, the forward, the outcome and the tool report.
- [ADR-005: Known flaws in pinned actions and in base images](005-actions-and-base-images.md): a person runs the online audits of zizmor before each release, for the actions pinned by SHA; the base images are not watched.
- [ADR-006: Screens of the person who decides](006-decider-screens.md): the base template and one style sheet of the inbox pages, the conditions for a script, no security header set by reststroke, and the Content-Security-Policy of the demo.
- [ADR-007: Sign-in of the end user at the gate](007-gate-sign-in.md): the sign-in mode of the gate: the token of the user in the header, the agent key in the `_meta`, the claims that the gate checks, the requester from the token, the handle bound to the user, and plain HTTP only for one machine, with a key.
- [ADR-008: Refresh of the open decision page](008-decision-page-refresh.md): one small script of the package shows a change of the call every 2 s, why it is not htmx, and how no decision button moves.
