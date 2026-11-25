# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- French translation of the texts of reststroke that a person sees.
- Storage of the agents, tools, sessions, calls, decisions and audit entries,
  with their first migration. Each `save()` of a call refuses a status change
  that the transitions in `reststroke.statuses` do not allow.
- Fingerprint of a call, computed from a canonical form of what the person sees.
- Right to decide on a tool, given to a group in the admin. A decision by a
  person needs this right; a refused decision leaves the call unchanged and
  writes an audit entry with a reason code, and of two decisions at the same
  time on one call, only one counts: the other gets "already decided".
- Arrival of a tool call from a gate: a JSON `POST` on `calls/` of
  `reststroke.urls` stores the call as pending, with its fingerprint, its
  session and its audit entry in one transaction, and answers "pending" at
  once. A request that names an unknown agent, requester or tool, or that lacks
  a field, gets a JSON error and stores nothing (ADR-004).
- Later answer for a gate: a JSON `GET` on `calls/<id>/` of `reststroke.urls`
  answers "pending" before a decision, "yes" after a person accepts the call,
  and "no" with only the reason of the person after a refusal. An unknown
  identifier gets the JSON error `unknown_call` (ADR-004).
- Admin of calls and of sessions, read-only: nobody, superusers included, can
  change, add or delete a call or a session, because a change by hand would skip
  the decision services. A call whose tool is removed stays readable.
- Gate of the extra `[gate]`, a process of its own that never imports Django
  (`python -m reststroke.gate <config.toml>`). It sends each tool call to
  reststroke and forwards it to its tool server only on "yes". On "no" the agent
  gets the reason, and on "pending" a handle: the agent comes back with the
  gate tool `reststroke-answer`, and the call is forwarded once after "yes". A
  missing or late answer, or an error, counts as "no". A forward that gives
  no result gives the fixed refusal `forward_failed`, with no error text: the
  call may have run, and the gate never forwards it again. The tool keys
  stay in the gate (ADR-004).
