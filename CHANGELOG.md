# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0a4] - 2026-12-03

### Changed

- Rewrite the README for a one-minute reader, with links to the pages of the docs site ([#334](https://github.com/tryph0n/django-reststroke/pull/334))

### Added

- Add the pages "How it works", "Security model" and "How it is built" to the docs site ([#334](https://github.com/tryph0n/django-reststroke/pull/334))
- Add an index of the ADRs, with a summary and a status line for each ADR ([#333](https://github.com/tryph0n/django-reststroke/pull/333))

### Fixed

- ADR-003 now says that a tool of the host gets the arguments of the call, as the gate does ([#333](https://github.com/tryph0n/django-reststroke/pull/333))

[0.1.0a4]: https://github.com/tryph0n/django-reststroke/releases/tag/v0.1.0a4

## [0.1.0a3] - 2026-12-02

### Added

- Add an integration guide from the install to the operator tasks ([#329](https://github.com/tryph0n/django-reststroke/pull/329))
- Add a Public API page and fix ADR-003 on migrations ([#317](https://github.com/tryph0n/django-reststroke/pull/317))

### Fixed

- The gate logs its start line under the logger name that the Public API page lists ([#330](https://github.com/tryph0n/django-reststroke/pull/330))

[0.1.0a3]: https://github.com/tryph0n/django-reststroke/releases/tag/v0.1.0a3

## [0.1.0a2] - 2026-12-01

### Changed

- Rewrite the README and the documentation site for a newcomer ([#308](https://github.com/tryph0n/django-reststroke/pull/308))

[0.1.0a2]: https://github.com/tryph0n/django-reststroke/releases/tag/v0.1.0a2

## [0.1.0a1] - 2026-12-01

### Added

- Add the inbox of pending calls ([#303](https://github.com/tryph0n/django-reststroke/pull/303))
- **Breaking:** Limit each agent to the requesters it may act for ([#256](https://github.com/tryph0n/django-reststroke/pull/256))
- Keep rule versions, add validity dates and an observation mode ([#255](https://github.com/tryph0n/django-reststroke/pull/255))
- **Breaking:** Review a new or changed tool before its accept rules apply ([#249](https://github.com/tryph0n/django-reststroke/pull/249))
- **Breaking:** Give each agent and each gate a key of its own ([#244](https://github.com/tryph0n/django-reststroke/pull/244))
- Drop the handle of a pending call at its deadline ([#215](https://github.com/tryph0n/django-reststroke/pull/215))
- Store the outcome that the gate reports for a forwarded call ([#214](https://github.com/tryph0n/django-reststroke/pull/214))
- Check the rights again before the gate forwards a call ([#213](https://github.com/tryph0n/django-reststroke/pull/213))
- Give each waiting call a deadline and expire it after ([#210](https://github.com/tryph0n/django-reststroke/pull/210))
- Limit the calls above the rights of a requester each day ([#207](https://github.com/tryph0n/django-reststroke/pull/207))
- Give a read tool the requester that reststroke recorded ([#205](https://github.com/tryph0n/django-reststroke/pull/205))
- Refuse a call on a target that the requester cannot see ([#204](https://github.com/tryph0n/django-reststroke/pull/204))
- Apply the right of an agent to a tool to each call ([#202](https://github.com/tryph0n/django-reststroke/pull/202))
- Refuse texts that are too long or hold forbidden characters ([#200](https://github.com/tryph0n/django-reststroke/pull/200))
- Show readable labels for refusal reasons and audit codes ([#199](https://github.com/tryph0n/django-reststroke/pull/199))
- Class each call by the rights of its requester ([#197](https://github.com/tryph0n/django-reststroke/pull/197))
- Refuse a call that does not match the declared arguments ([#196](https://github.com/tryph0n/django-reststroke/pull/196))
- Open the rule that a decision cites from the page of a call ([#174](https://github.com/tryph0n/django-reststroke/pull/174))
- Name the call on the Accept and Refuse pages of a call ([#173](https://github.com/tryph0n/django-reststroke/pull/173))
- Name the tool and its server on the rule activation page ([#171](https://github.com/tryph0n/django-reststroke/pull/171))
- Accept or refuse a waiting call in the admin ([#161](https://github.com/tryph0n/django-reststroke/pull/161))
- Make a second person activate each new or changed rule ([#158](https://github.com/tryph0n/django-reststroke/pull/158))
- Send calls past the daily budget of an accept rule to a person ([#157](https://github.com/tryph0n/django-reststroke/pull/157))
- Keep accept rules off tools that send data out ([#156](https://github.com/tryph0n/django-reststroke/pull/156))
- Check the fingerprint at decision and before the gate forwards a call ([#155](https://github.com/tryph0n/django-reststroke/pull/155))
- Decide tool calls at arrival with accept, refuse and ask rules ([#154](https://github.com/tryph0n/django-reststroke/pull/154))
- Forward only accepted tool calls to their tool ([#153](https://github.com/tryph0n/django-reststroke/pull/153))
- Show calls and sessions read-only in the admin ([#151](https://github.com/tryph0n/django-reststroke/pull/151))
- Give the gate the answer after a person decides ([#150](https://github.com/tryph0n/django-reststroke/pull/150))
- Receive a tool call from a gate and answer pending ([#149](https://github.com/tryph0n/django-reststroke/pull/149))
- Add the right to decide, by group and by tool ([#146](https://github.com/tryph0n/django-reststroke/pull/146))
- Compute the fingerprint of a call ([#145](https://github.com/tryph0n/django-reststroke/pull/145))
- Store the agents, tools, calls, decisions and audit ([#144](https://github.com/tryph0n/django-reststroke/pull/144))
- Add the models, the turn and the statuses ([#127](https://github.com/tryph0n/django-reststroke/pull/127))
- Mark the texts of reststroke and ship their French translation ([#113](https://github.com/tryph0n/django-reststroke/pull/113))

### Fixed

- Apply no "accept" rule after a tool report that reststroke refuses ([#296](https://github.com/tryph0n/django-reststroke/pull/296))
- Keep the handle of a come back after a bad key, a failure, a cancel or a second come back ([#279](https://github.com/tryph0n/django-reststroke/pull/279))
- Stop the open calls of an agent when it gets a new key or loses a requester ([#276](https://github.com/tryph0n/django-reststroke/pull/276))
- Stop the gate at start on a bad tool key file or a key file that is not UTF-8 ([#245](https://github.com/tryph0n/django-reststroke/pull/245))
- Keep the body limit when the gate rewrites an initialize ([#241](https://github.com/tryph0n/django-reststroke/pull/241))
- Announce only the features that the gate serves ([#237](https://github.com/tryph0n/django-reststroke/pull/237))
- Accept only the tested MCP revisions (2025-11-25 and 2026-07-28) from agents ([#235](https://github.com/tryph0n/django-reststroke/pull/235))
- Keep input answers and notifications of the agent from a tool server ([#234](https://github.com/tryph0n/django-reststroke/pull/234))
- Pass no _meta value of the agent to a tool server ([#233](https://github.com/tryph0n/django-reststroke/pull/233))
- Offer no sampling, elicitation or roots to a tool server ([#232](https://github.com/tryph0n/django-reststroke/pull/232))
- Speak MCP 2025-11-25 to each tool server, so an accepted call reaches it once ([#231](https://github.com/tryph0n/django-reststroke/pull/231))
- Refuse arguments nested too deep instead of failing with HTTP 500 ([#230](https://github.com/tryph0n/django-reststroke/pull/230))
- Refuse invisible and bidirectional characters in every text of an argument ([#229](https://github.com/tryph0n/django-reststroke/pull/229))
- Give the agent one coarse code for the refusals that tell a fact about a person ([#228](https://github.com/tryph0n/django-reststroke/pull/228))
- Give a deadline to a rule-accepted call that waits again after a change ([#212](https://github.com/tryph0n/django-reststroke/pull/212))
- Send a tool server only the tool list and accepted calls ([#208](https://github.com/tryph0n/django-reststroke/pull/208))
- Audit entries can no longer be modified or deleted ([#195](https://github.com/tryph0n/django-reststroke/pull/195))
- Say what to do when a decision comes without the fingerprint of the call ([#175](https://github.com/tryph0n/django-reststroke/pull/175))
- Show the author of a waiting rule text that a second person must activate it ([#172](https://github.com/tryph0n/django-reststroke/pull/172))

[0.1.0a1]: https://github.com/tryph0n/django-reststroke/releases/tag/v0.1.0a1
