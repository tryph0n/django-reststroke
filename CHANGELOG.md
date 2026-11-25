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
