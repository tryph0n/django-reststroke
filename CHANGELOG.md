# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0a5] - 2026-12-29

### Upgrade from 0.1.0a4

The database of 0.1.0a4 cannot be upgraded in place: the 8 migrations of reststroke are now one ([#761](https://github.com/tryph0n/django-reststroke/pull/761)). The upgrade removes all the data of reststroke: calls, decisions, audit entries, agents and their keys, tools, rules and rights. The tables of your own apps stay if you follow step 3, and so do your users, your groups and their permissions.

Do these steps in this order. Try them first on a copy of your database.

1. Let the open calls finish, then stop the agent programs, the gate, the web server and the `expire_calls` job. A call that still waits is lost.
2. Write down the agents, the rules, the rights and the tools that do not have the mark "sends data out", to set them up again. If you must keep the audit, back up the tables: `pg_dump -t 'reststroke_*' <database>`. 0.1.0a5 cannot import this backup.
3. With 0.1.0a4 **still installed**, run `python manage.py migrate reststroke zero --plan` and read the list. It also names each migration of your project that depends on reststroke, for example the one that adds a tool, and the later ones that depend on it. If one of them holds tables or data of your own, or has a `RunPython` with no reverse, first change each migration that depends on reststroke directly: take its reststroke operations and its reststroke dependency out of it, and add the tool in a new migration after the upgrade. Then run the plan again: go on only when it names none of the migrations that you want to keep.
4. Run `python manage.py migrate reststroke zero`.
5. Install 0.1.0a5. In each migration of your project that depends on reststroke, change the dependency to `("reststroke", "0001_release_schema")`. Then run `python manage.py migrate` and `python manage.py collectstatic`. Do not use `--fake` or `--fake-initial`. If you skipped step 4, `migrate` stops with an error and changes nothing: go back to 0.1.0a4 and to the old dependency, and do steps 3 and 4.
6. Change the config of the gate ([The config file of the gate](https://django-reststroke.readthedocs.io/en/latest/reference/gate-config.html)):
   - Run `python -m reststroke.gate.new_handle_secret <file>` and name the file in `handle_secret_file`. Without it the gate does not start ([#565](https://github.com/tryph0n/django-reststroke/pull/565)).
   - Add `allowed_hosts` if the agents reach the gate by another name than `localhost` or `127.0.0.1`. Else they get HTTP 421 ([#432](https://github.com/tryph0n/django-reststroke/pull/432)).
   - Give the final `url` of each tool server: the gate follows no redirect, not even one that adds the last `/`. Set `mcp_revision = "2026-07-28"` for a server that speaks only that revision. A tool server that speaks only a revision older than 2025-11-25, such as 2025-06-18, is now refused: upgrade it first ([#700](https://github.com/tryph0n/django-reststroke/pull/700)).
7. Change the agent programs: they send `Authorization: Bearer <agent key>` in each HTTP request, the tool list included, and still give the key in `_meta` ([#432](https://github.com/tryph0n/django-reststroke/pull/432)).
8. Start Django and the `expire_calls` job on 0.1.0a5. Each tool has the mark "sends data out" again, unless your migration adds it with `sends_data_out=False`, and the admin refuses an "accept" rule on a marked tool. As a superuser, first remove the mark from the tools that did not have it: until the rights are set up again, no other person may change a tool. Then, in the admin, set up the agents with new keys, the rights and the rules again. Add each tool of an agent to the tools of that agent: without it, an "accept" rule no longer runs the call, which waits for a person ([#453](https://github.com/tryph0n/django-reststroke/pull/453)).
9. Start the gate, also on 0.1.0a5, then the agent programs with their new keys. A gate and a Django project on two different versions do not work together. When an agent has listed the tools once, review each tool in the admin: before that, reststroke does not know its definition and refuses the review.

Also check these points, if they concern you:

- A bad value in most `RESTSTROKE_*` settings now stops Django at start, and the commands of `manage.py` that run the system checks refuse a default database that is not PostgreSQL ([#561](https://github.com/tryph0n/django-reststroke/pull/561), [#679](https://github.com/tryph0n/django-reststroke/pull/679), [#739](https://github.com/tryph0n/django-reststroke/pull/739)).
- If you replaced a template of reststroke, start again from the new one: the pages of the inbox and the decision view changed ([#384](https://github.com/tryph0n/django-reststroke/pull/384), [#688](https://github.com/tryph0n/django-reststroke/pull/688)).
- If your code imports from reststroke, compare it with the page [Public API](https://django-reststroke.readthedocs.io/en/latest/reference/public-api.html): many internal modules moved ([#417](https://github.com/tryph0n/django-reststroke/pull/417)), and `activate_rule()` takes other arguments ([#835](https://github.com/tryph0n/django-reststroke/pull/835)).

### Added

Decide calls:

- The inbox has a new design, with one table to sort, the request and the time left of each call, a help page, and pages that stay readable on a phone. It needs no inline style or script, so it works under a strict Content-Security-Policy ([#384](https://github.com/tryph0n/django-reststroke/pull/384), [#385](https://github.com/tryph0n/django-reststroke/pull/385), [#460](https://github.com/tryph0n/django-reststroke/pull/460), [#476](https://github.com/tryph0n/django-reststroke/pull/476), [#815](https://github.com/tryph0n/django-reststroke/pull/815), [#839](https://github.com/tryph0n/django-reststroke/pull/839))
- The decision page shows the earlier calls of the session, the purpose and the contact of the agent, and a text "What to check" that you write for a tool or a kind of work ([#434](https://github.com/tryph0n/django-reststroke/pull/434), [#454](https://github.com/tryph0n/django-reststroke/pull/454), [#457](https://github.com/tryph0n/django-reststroke/pull/457), [#477](https://github.com/tryph0n/django-reststroke/pull/477), [#812](https://github.com/tryph0n/django-reststroke/pull/812))
- The decision page refreshes by itself, and keeps the reason that you typed when the call changes ([#688](https://github.com/tryph0n/django-reststroke/pull/688), [#732](https://github.com/tryph0n/django-reststroke/pull/732))
- New pages list the calls that you decided, the calls in your name with their outcome, and the history of each tool with the version of the rule that decided ([#424](https://github.com/tryph0n/django-reststroke/pull/424), [#567](https://github.com/tryph0n/django-reststroke/pull/567), [#569](https://github.com/tryph0n/django-reststroke/pull/569), [#713](https://github.com/tryph0n/django-reststroke/pull/713), [#722](https://github.com/tryph0n/django-reststroke/pull/722), [#800](https://github.com/tryph0n/django-reststroke/pull/800))
- A tool can need several approvals for each call ([#678](https://github.com/tryph0n/django-reststroke/pull/678))
- Sensitivity levels say who may decide a call: an "ask" rule gives the level of the call, and a right to decide covers the calls up to its level ([#696](https://github.com/tryph0n/django-reststroke/pull/696))
- A person with the new permission to stop an agent can do it from the inbox ([#524](https://github.com/tryph0n/django-reststroke/pull/524))
- The managers of a team can see how many calls each member accepted and refused, when the host turns it on with `RESTSTROKE_DECISION_COUNTS` ([#536](https://github.com/tryph0n/django-reststroke/pull/536), [#543](https://github.com/tryph0n/django-reststroke/pull/543))
- Signals tell your project that a call waits, that its deadline is near or that it was refused, and each person chooses the events that they want ([#474](https://github.com/tryph0n/django-reststroke/pull/474), [#549](https://github.com/tryph0n/django-reststroke/pull/549), [#560](https://github.com/tryph0n/django-reststroke/pull/560), [#562](https://github.com/tryph0n/django-reststroke/pull/562))

Rules:

- A rule can match the end of a text, for example the domain of an email address, or compare a number with bounds ([#429](https://github.com/tryph0n/django-reststroke/pull/429), [#624](https://github.com/tryph0n/django-reststroke/pull/624))
- "Do not ask me again for this tool" writes a personal rule for your own calls ([#525](https://github.com/tryph0n/django-reststroke/pull/525), [#697](https://github.com/tryph0n/django-reststroke/pull/697), [#798](https://github.com/tryph0n/django-reststroke/pull/798))
- reststroke proposes rules from decisions that persons repeat; a proposal decides no call ([#716](https://github.com/tryph0n/django-reststroke/pull/716))
- The rule list shows if a rule is in force today ([#620](https://github.com/tryph0n/django-reststroke/pull/620))
- Only a superuser can remove the mark "sends data out" of a tool while an "accept" rule is in force on it ([#798](https://github.com/tryph0n/django-reststroke/pull/798))

Security and audit:

- `RESTSTROKE_PERSON_SIGN_IN_BACKENDS` and `RESTSTROKE_PERSON_SIGN_IN_CHECK` name the sign-in ways that may open the pages of reststroke and decide, for example only your identity provider ([#735](https://github.com/tryph0n/django-reststroke/pull/735), [#758](https://github.com/tryph0n/django-reststroke/pull/758))
- An agent key can have an end date. After it, the gate refuses the key, and `expire_calls` refuses the open calls of the agent ([#725](https://github.com/tryph0n/django-reststroke/pull/725), [#727](https://github.com/tryph0n/django-reststroke/pull/727), [#746](https://github.com/tryph0n/django-reststroke/pull/746))
- With `RESTSTROKE_TARGET_VERSION`, an accepted call to a tool that you name there is refused when its record changed between the arrival of the call and the check just before the run ([#731](https://github.com/tryph0n/django-reststroke/pull/731))
- The audit has an entry for each step of a call. It also records who grants or removes a right to decide, stops or restarts an agent, changes the members of a group, the superuser or active status of a person or the managers of a team, and removes a rule ([#514](https://github.com/tryph0n/django-reststroke/pull/514), [#522](https://github.com/tryph0n/django-reststroke/pull/522), [#543](https://github.com/tryph0n/django-reststroke/pull/543), [#564](https://github.com/tryph0n/django-reststroke/pull/564))
- The command `purge_audit` removes the audit records past `RESTSTROKE_AUDIT_RETENTION_DAYS`, and `empty_content` empties the content of finished calls past `RESTSTROKE_CONTENT_RETENTION_DAYS` ([#705](https://github.com/tryph0n/django-reststroke/pull/705), [#728](https://github.com/tryph0n/django-reststroke/pull/728))
- New guides: a database role that cannot change the audit, and a map of the guarantees to OWASP, NIST, the AI Act and the GDPR ([#741](https://github.com/tryph0n/django-reststroke/pull/741), [#788](https://github.com/tryph0n/django-reststroke/pull/788))

The gate and the agents:

- The gate has a sign-in mode, where the end user signs in at your authorization server and the token gives the requester. It refuses plain http unless the config allows it ([#451](https://github.com/tryph0n/django-reststroke/pull/451), [#724](https://github.com/tryph0n/django-reststroke/pull/724))
- You can start without a Django project of your own, and `reststroke.gate.agent_side` sends the calls of an agent program and waits for the decisions ([#779](https://github.com/tryph0n/django-reststroke/pull/779))
- The repository has a LangGraph agent that you can run, with its guide ([#513](https://github.com/tryph0n/django-reststroke/pull/513), [#634](https://github.com/tryph0n/django-reststroke/pull/634), [#695](https://github.com/tryph0n/django-reststroke/pull/695))
- `tool_time_limit` limits the time of each operation toward a tool server ([#685](https://github.com/tryph0n/django-reststroke/pull/685))

Operate:

- The call list of the admin has more columns and filters, and finds a call by its number or its stable identifier ([#435](https://github.com/tryph0n/django-reststroke/pull/435), [#823](https://github.com/tryph0n/django-reststroke/pull/823))
- The admin keeps the history of the scheduled jobs and warns when one is late. The line that `expire_calls` prints now ends with the number of reminders ([#549](https://github.com/tryph0n/django-reststroke/pull/549), [#730](https://github.com/tryph0n/django-reststroke/pull/730))
- Each log line gives the code of its event and its values as fields, each change of status of a call has a log line, and the table `[logging]` sets the logs of the gate ([#514](https://github.com/tryph0n/django-reststroke/pull/514), [#676](https://github.com/tryph0n/django-reststroke/pull/676), [#718](https://github.com/tryph0n/django-reststroke/pull/718))
- `manage.py check` refuses a default database that is not PostgreSQL and warns when `USE_TZ` is `False` ([#679](https://github.com/tryph0n/django-reststroke/pull/679))

### Changed

- Django 5.2 LTS is now supported, besides Django 6.1; 0.1.0a4 needed Django 6.1 ([#574](https://github.com/tryph0n/django-reststroke/pull/574))
- **Breaking:** The migrations start again from one initial migration, `0001_release_schema`: a database of 0.1.0a4 must be emptied of reststroke first ([#459](https://github.com/tryph0n/django-reststroke/pull/459), [#761](https://github.com/tryph0n/django-reststroke/pull/761))
- **Breaking:** An "accept" rule runs a call only if the tool is in the tools of the agent; else the call waits for a person. The audit code `agent_without_right` now marks such a waiting call; in 0.1.0a4 it marked a call that the rule had accepted ([#453](https://github.com/tryph0n/django-reststroke/pull/453))
- **Breaking:** The gate checks the agent key in the `Authorization` header of each request, and refuses a Host or an Origin that is not allowed ([#432](https://github.com/tryph0n/django-reststroke/pull/432))
- **Breaking:** The gate keeps no waiting call in memory, so a restart loses none. It needs the new key `handle_secret_file` ([#565](https://github.com/tryph0n/django-reststroke/pull/565))
- **Breaking:** The gate can speak MCP 2026-07-28 to a tool server, with `mcp_revision`. It follows no redirect and refuses a server that answers with another revision ([#700](https://github.com/tryph0n/django-reststroke/pull/700))
- **Breaking:** Each call has a stable identifier, which the tool gets in the `_meta` key `io.github.tryph0n.reststroke/stable_id`, so that it can refuse a call that it already ran. The gate and Django must both have this version ([#715](https://github.com/tryph0n/django-reststroke/pull/715))
- **Breaking:** A refused request gives a precise code and a fitting HTTP status: an agent can get, for example, `inactive_requester` or `daily_limit_reached` in place of `not_allowed` ([#555](https://github.com/tryph0n/django-reststroke/pull/555))
- **Breaking:** The extra `gate` needs FastMCP 4.2.11 or later, and also installs `cryptography` ([#565](https://github.com/tryph0n/django-reststroke/pull/565), [#703](https://github.com/tryph0n/django-reststroke/pull/703), [#721](https://github.com/tryph0n/django-reststroke/pull/721))
- **Breaking:** `activate_rule(rule, user, fingerprint)` takes the fingerprint of the text that the person read, in place of each field of the text. It is now public, in `reststroke.rules.activations` ([#835](https://github.com/tryph0n/django-reststroke/pull/835))
- Many internal modules moved to the packages `calls`, `rules`, `tools` and `pages`, and the empty module `reststroke.contrib.pydantic_ai` is gone ([#417](https://github.com/tryph0n/django-reststroke/pull/417), [#656](https://github.com/tryph0n/django-reststroke/pull/656))
- The package metadata gives the name of the author and links the latest docs ([#852](https://github.com/tryph0n/django-reststroke/pull/852))

### Fixed

- The gate waits for a slow answer of reststroke until `time_limit` ends; before, it stopped after 5 seconds ([#844](https://github.com/tryph0n/django-reststroke/pull/844))
- The link from the gate to reststroke uses `SSL_CERT_FILE` and `SSL_CERT_DIR` ([#747](https://github.com/tryph0n/django-reststroke/pull/747))
- The agent gets the tool definitions and the results as the tool server sent them. For an agent on MCP 2025-11-25, which accepts only an object as an output schema, a tool whose output schema is not an object gets it under a property `result`, and its structured content goes under `result`; an object schema with no single root `type` gets `"type": "object"` ([#708](https://github.com/tryph0n/django-reststroke/pull/708))
- A mistake in the config of the gate stops the start with a clear message: a bad number, an unknown key, a server name that MCP does not allow, or a tool server `url` that is not valid or holds a password ([#456](https://github.com/tryph0n/django-reststroke/pull/456), [#561](https://github.com/tryph0n/django-reststroke/pull/561), [#711](https://github.com/tryph0n/django-reststroke/pull/711))
- `python -m reststroke.gate --help` prints the usage ([#830](https://github.com/tryph0n/django-reststroke/pull/830))
- A call that a rule accepted does not run when its tool became a tool to review ([#523](https://github.com/tryph0n/django-reststroke/pull/523))
- The fingerprint of a call with a large number stays the same after storage ([#541](https://github.com/tryph0n/django-reststroke/pull/541))
- An "accept" rule in observation says when the call would still wait for a person ([#760](https://github.com/tryph0n/django-reststroke/pull/760))
- The earlier refusals of a tool show only to a person who may view those calls ([#441](https://github.com/tryph0n/django-reststroke/pull/441))
- The admin and the inbox show the hidden characters of names ([#511](https://github.com/tryph0n/django-reststroke/pull/511), [#717](https://github.com/tryph0n/django-reststroke/pull/717), [#809](https://github.com/tryph0n/django-reststroke/pull/809))
- A save from an out-of-date page of an agent or a tool is refused, so it no longer undoes the change of another person ([#804](https://github.com/tryph0n/django-reststroke/pull/804))
- A save no longer brings back an agent or a right that another person just deleted ([#553](https://github.com/tryph0n/django-reststroke/pull/553))
- A person who is not a superuser can no longer delete a rule that a second person activates at the same moment, if its text is "refuse" or "ask" ([#512](https://github.com/tryph0n/django-reststroke/pull/512))
- A number or a year out of range gives an error on the page, not an HTTP 500 ([#544](https://github.com/tryph0n/django-reststroke/pull/544))
- The admin names what blocks the delete of an agent ([#710](https://github.com/tryph0n/django-reststroke/pull/710))
- The French texts read better and use one kind of apostrophe ([#665](https://github.com/tryph0n/django-reststroke/pull/665), [#807](https://github.com/tryph0n/django-reststroke/pull/807))

[0.1.0a5]: https://github.com/tryph0n/django-reststroke/releases/tag/v0.1.0a5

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
