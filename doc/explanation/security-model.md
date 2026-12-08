# Security model

This page lists what reststroke does not protect. Read it before you use reststroke in a host project. Each limit has its own paragraph. Where another page describes a point, the limit links to it.

## Limits

**Rubber-stamp approval.** A person can accept everything without reading. reststroke only gives the person what is necessary to decide: the exact arguments, the reason of the wait, the message of the requester, the justification and the evidence, the earlier refusals of the same tool, whether the tool is marked "sends data out", and whether the call is above the rights of the requester. After a refusal, the agent can call again. The decision view then shows the earlier refusals of the same tool, with their reasons. For a call above the rights of the requester, the limit becomes the rights of the person who accepts it. A trapped agent can thus aim at a call that the requester could not make. The person sees this overflow, and a daily limit brakes the number of these calls ([`RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`](../reference/settings.md#reststroke_daily_above_rights_limit)).

**Leak through the read tools.** Filtering what the agent can read stays the work of the host app and its tools. The read tools of the agent return only what the requester can see. The acceptance of another person, for a call above the rights of the requester, does not widen these reads ([host advice](../how-to/host-advice.md#the-reads-stay-within-the-rights-of-the-requester)).

**Tools called with no person.** reststroke checks only the calls that go through the gate. A tool that is not behind the gate must have no side effect and send nothing out of the host. If not, an agent that reads private data and a booby-trapped text can make the data leave with no human. A tool marked "sends data out" never gets an "accept" rule ([host advice](../how-to/host-advice.md#tools-that-send-data-out-and-the-system-prompt)). The system prompt contains no secret and no access rule, because it can leak. See [Willison, The lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/) and [OWASP LLM07](https://genai.owasp.org/llmrisk/llm072025-system-prompt-leakage/).

**Approval does not replace authorization.** Django checks the rights, never the agent. [OWASP LLM06](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/) says: "Implement authorization in downstream systems rather than relying on an LLM to decide if an action is allowed or not."

**Prompt injection.** reststroke does not detect it. It guarantees that a call to a tool marked "sends data out" never passes by a rule alone: a "refuse" rule refuses it, or it goes to a person. A call that goes to a person shows the exact arguments, the message of the requester and the data that reststroke checked (the demo point "Hidden instruction"). The justification and the evidence come from the agent and can be false. The demo does not prove that a person spots an injection. See [OWASP LLM01](https://genai.owasp.org/llmrisk/llm01-prompt-injection/).

**Text supplied by the model.** On all pages (inbox, admin), this text is shown escaped, with no remote content and no link. A text argument that contains control, format or bidirectional characters is refused, unless the tool allows them. U+0000 and surrogate code points are always refused ([ADR-003](../adr/003-crossroads-storage.md#decision)). In each text of the call that the decision view shows (the message of the requester, the justification, the evidence, the exact arguments, the names of the server and of the tool, and the session and origin references), these characters are shown in a visible form. The line feed is the exception: it shows as a line break, with no mark. reststroke does not clean the data that the read tools of the host return. The guide says to remove the Unicode "tag" characters, which are invisible on the screen but read by the model ([host advice](../how-to/host-advice.md#a-read-tool-removes-the-unicode-tag-characters); [Embrace The Red](https://embracethered.com/blog/posts/2024/hiding-and-finding-text-with-unicode-tags/)). A host that overrides a template must keep these rules. [OWASP LLM05](https://genai.owasp.org/llmrisk/llm052025-improper-output-handling/) says: "Implement context-aware output encoding based on where the LLM output will be used."

**Data that leave reststroke.** The gate sends the arguments of an accepted call to the tool. The results of the tools go back to the agent and to its AI provider. The justification and the evidence can quote data that the requester can read but the person who decides cannot. Conversely, the person who decides can see more than the requester, and their refusal reason can reach the requester and the AI provider, through the agent. reststroke sends nothing to its maintainers. [Personal data](../how-to/personal-data.md) details these flows.

**Tool keys.** A tool that has a route around the gate, or a key outside the secret store of the host, is not protected. Only the gate reads the tool keys, from this secret store. Django never sees a key, so a broken-into Django gives no key and no route to the tools.

**Window on the rights.** reststroke checks the rights again just before the gate forwards a call. A datum on which these rights rest can still change during this short interval. See [CWE-367](https://cwe.mitre.org/data/definitions/367.html).

**Technical team.** reststroke assumes a sensible and responsible technical team. It protects against the errors of the users and of the agent, not against a developer who bypasses it on purpose. So the audit is protected in the ORM and the admin, not against raw SQL.

**Scheduled command.** Without its cron line, a pending call past its deadline keeps the status "pending" in the database. A forwarded call whose outcome the gate never reports never gets the outcome "unknown". The deadline still holds: a person can no longer accept the call, and the gate answers `call_expired` to the agent that comes back. The guide makes the cron line a mandatory step of the installation ([install, step 6](../getting-started/install.md#6-expire-the-calls-every-minute)).

**Django down.** While Django is down, no tool behind the gate is available, because nothing passes without an answer of reststroke. The gate asks reststroke to check the agent key on each HTTP request, so it refuses every request with 503 `no_answer`, the come back too, until Django answers. A call that already waits keeps waiting: the gate keeps its handle, and the agent gets the handle's answer once a request passes the key check again, `pending`, or `call_expired` past the deadline of the call.

**Access to the admin.** The admin shows all the calls, with no filter by object. It is reserved to the technical team. The people who decide use the inbox. The [Django docs](https://docs.djangoproject.com/en/6.1/ref/contrib/admin/) say: "Object-level view permissions don't prevent information about an object from appearing elsewhere in the admin, including in the admin changelist".

**Users cited by the audit.** reststroke prevents their deletion: the foreign keys of the audit to the user model use `PROTECT` ([ADR-003](../adr/003-crossroads-storage.md#decision), item "The audit cites by reference"). A person who leaves is deactivated, or anonymized in place. The audit cites the user by reference, without a copy of the name or the email. The [Django docs](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.models.User.is_active) say: "We recommend that you set this flag to False instead of deleting accounts."

**Retention.** The audit keeps only the proof. The content (the arguments, the justification, the evidence, the message of the requester and the reason of the refusal) lives on the call and on its decision. reststroke sets no duration and deletes nothing by itself. The host chooses how long it keeps this content, then empties these fields itself once the call is in a final state. The guide lists the fields ([personal data](../how-to/personal-data.md#empty-the-content-fields)). No status, constraint or audit entry depends on them, so the audit stays complete. After the emptying, the app keeps the origin reference, who requested the call, who accepted it, and when. See [GDPR, article 5(1)(e)](https://gdpr-info.eu/art-5-gdpr/) and [article 25(2)](https://gdpr-info.eu/art-25-gdpr/).

**Login.** reststroke accepts any Django login, and the host chooses how the people who decide log in, because reststroke checks the right to decide, not the way the person logged in. With a local password, a person who steals the password of a person who decides can decide in their place.

**Superusers.** For an active superuser, `has_perm()` always returns true. So a superuser can decide any call, even their own. The [Django docs](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.models.User.has_perm) say: "For an active superuser, this method will always return True."

**Regulatory position.** reststroke is a component and makes no claim about a legal text. The host that builds an agent with it is the provider or the deployer in the sense of the AI Act. A chat that talks to people falls under [article 50](https://artificialintelligenceact.eu/article/50/)(1). A use listed in Annex III adds [article 14](https://artificialintelligenceact.eu/article/14/) and [article 26](https://artificialintelligenceact.eu/article/26/) from 2 December 2027 ([regulation (EU) 2026/1744](https://eur-lex.europa.eu/eli/reg/2026/1744/oj)).

## Limits of the gate and of the interface

The gate and its interface with reststroke have these limits. Details: [ADR-004](../adr/004-gate-interface.md).

- **MCP revisions:** the gate accepts from an agent only MCP 2025-11-25 and MCP 2026-07-28, the revisions that the tests run, and speaks MCP 2025-11-25 to each tool server, whatever the revision of the agent.
- **Requests that reach a tool server:** the gate sends a tool server only the tool list (`tools/list`) and the calls that reststroke accepted (`tools/call`). It refuses each other request of the agent with the MCP error `Method not found`, before it reaches a tool server, so an agent cannot use the resources or the prompts of a tool server through the gate. The gate offers a tool server no sampling, elicitation or roots, so a tool server cannot ask the model of the agent for a text.
- **Rules on one argument:** a rule covers every call to its tool, or the calls whose one named argument has exactly a given text, or the calls whose argument ends with one of a list of texts (or with none of them, the "does not" choice). A rule cannot test a range, a pattern or two arguments together; a call that no rule covers waits for a person. The comparison "ends with" ignores the case of the ASCII letters only, as DNS does, and it reads the whole text of the argument, not the address that a tool reads. It cannot have the effect "accept", so it never lets a call pass: a call that it misses goes on to the other rules, as with no such rule, and on a tool marked "sends data out" it waits for a person. For a rule "refuse" that matches the texts that do not end with `@company.example` and `@partner.example`, the cases that an attacker can use are these:
  - A list of addresses, `x@outside.example, y@company.example`, ends with an allowed text, so the rule does not refuse it and, on a tool marked "sends data out", the call waits for a person.
  - A text with no `@`, as `company.example`, also matches `x@evilcompany.example`: write each text with its `@`.
  - The domain `COMPANY.EXAMPLE` is the domain `company.example`, so the rule does not refuse `x@COMPANY.EXAMPLE` and, on a tool marked "sends data out", the call waits for a person; `x@OUTSIDE.EXAMPLE` is refused.
  - A display name, `Name <x@outside.example>`, ends with `>`, so the rule refuses it, and it also refuses `Name <y@company.example>`, an address of the company.
- **The right of an agent to a tool:** an agent with no right to a tool is not refused for that reason. A "refuse" rule refuses its call as for any agent, and an "accept" rule still passes it, with the code `agent_without_right` in the audit entry of the acceptance.
- **At most once:** when a tool server does not answer a forwarded call, the gate does not send the call again and reports no outcome, because the call may have run or not; the call gets the outcome `unknown` after the delay `RESTSTROKE_OUTCOME_SECONDS`. The gate keeps each waiting call in memory under a handle: a restart of the gate loses the handles, and the agent can no longer come back for these calls.
- **The outcome in the audit:** the outcome that the gate reports for a forwarded call is stored on the call; no audit entry records it.
- **No TLS in the gate:** the gate serves plain HTTP; a reverse proxy in front gives TLS ([the gate and the agent](../how-to/gate-and-agent.md)).
- **Static keys:** the gate and each agent prove who they are with a static bearer key; the agent also sends its key on each HTTP request to the gate, which asks reststroke before it reads the request. reststroke uses no OAuth 2.0 and no mutual TLS.
- **No tracing:** the gate makes no OpenTelemetry span and passes no trace context to a tool server.
- **One coarse refusal code:** for eight refusals that tell a fact about a named person, the agent gets only `not_allowed`, because whoever holds an agent key can name a requester and must not learn the state of an account or its rights. The agent loses small hints; the requester learns them from an administrator, who sees the stored code.
- **Tool definitions:** a tool definition is untrusted: no part of it, its annotations (`readOnlyHint`, `destructiveHint`) included, lets a call pass; a changed definition only makes the tool to review. When a tool server changes a tool, reststroke sees the change only at the next `tools/list`. The gate removes the `_meta` of the agent from each call that it sends to a tool server, and sets there only the requester that reststroke recorded.
- **The gate key:** whoever reads the key file of a gate acts as that gate toward reststroke. reststroke keeps only the SHA-256 hash of each gate key (`RESTSTROKE_GATE_KEY_HASHES`), so the settings of Django hold no gate key; the key file on the machine of the gate must stay secret.
- **The requester:** the agent names the requester of each call. reststroke checks that the list of the agent names this requester and that the requester has the rights, but no token of the end user proves that this person asked for the call: whoever holds an agent key can make calls for any requester of its list.

## Sources

- [OWASP LLM06, Excessive Agency](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/)
- [OWASP LLM01, Prompt Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/)
- [Django, `is_active`](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.models.User.is_active)
- [Django, `User.has_perm`](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.models.User.has_perm)
- [Willison, The lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/)
- [OWASP LLM07, System Prompt Leakage](https://genai.owasp.org/llmrisk/llm072025-system-prompt-leakage/)
- [OWASP LLM05, Improper Output Handling](https://genai.owasp.org/llmrisk/llm052025-improper-output-handling/)
- [Embrace The Red, hidden Unicode tags](https://embracethered.com/blog/posts/2024/hiding-and-finding-text-with-unicode-tags/)
- [CWE-367](https://cwe.mitre.org/data/definitions/367.html)
- [Django, admin](https://docs.djangoproject.com/en/6.1/ref/contrib/admin/)
- [GDPR, article 5](https://gdpr-info.eu/art-5-gdpr/)
- [GDPR, article 25](https://gdpr-info.eu/art-25-gdpr/)
- [AI Act, article 14](https://artificialintelligenceact.eu/article/14/)
- [AI Act, article 26](https://artificialintelligenceact.eu/article/26/)
- [AI Act, article 50](https://artificialintelligenceact.eu/article/50/)
- [Regulation (EU) 2026/1744](https://eur-lex.europa.eu/eli/reg/2026/1744/oj)
