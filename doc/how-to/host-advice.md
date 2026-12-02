# Advice to the host

reststroke keeps the data of a call in its database. This page lists the other paths by which content can leave, then gives advice to the host. The advice is for the developer of the host: reststroke cannot do it for you.

## Other paths of content

- The log `django.request`. Django writes an error report for each server error, and it can show data of the request.
- The log `django.dispatch`. Django writes the errors of the signal receivers to it, with the traceback.
- The emails sent to `ADMINS`. Django sends an error report to each address of this setting.

Django says that ["it's nearly impossible to guarantee that sensitive data won't leak into an error report"](https://docs.djangoproject.com/en/6.1/howto/error-reporting/#filtering-error-reports). Read how to filter these reports, and decide who gets them.

The call arguments are never logged: they live only in the database. No log line of reststroke or of the gate writes an argument, a text of the agent or a key.

## Advice

### The admin is for the technical team

Keep the admin for the technical team. The reason is in [step 3 of "Install in your project"](../getting-started/install.md#3-include-the-urls).

### Tools that send data out, and the system prompt

A tool that is not behind the gate has no side effect and sends nothing out of the host. A tool that can send data out has the mark "sends data out", and no "accept" rule applies to it ([Add a tool, section 4](add-a-tool.md#4-know-the-mark-sends-data-out)). The system prompt of the agent contains no secret and no access rule.

### A read tool returns a bounded size

A read tool returns a bounded size. A reply that has no limit can fill the context of the agent.

### A read tool removes the Unicode "tag" characters

A read tool removes the Unicode "tag" characters (the range U+E0000 to U+E007F) from what it returns. reststroke does not clean the data of the host. These characters are not visible, and they can hide text that the model reads ([Embrace The Red, hidden Unicode tags](https://embracethered.com/blog/posts/2024/hiding-and-finding-text-with-unicode-tags/)).

### The reads stay within the rights of the requester

A read tool returns only what the requester can see. The acceptance of another person does not widen these reads, because the reply of the agent shows the data to the requester and sends it to the AI provider.

### The tool finds the requester in the `_meta` key

A tool of the host finds the requester in the `_meta` key `io.github.tryph0n.reststroke/requester` of the tool call. The gate sets it from the answer of reststroke ([section 11 of "Run the gate and add an agent"](gate-and-agent.md#11-what-each-tool-server-gets); ADR-004, ["The forward"](../adr/004-gate-interface.md#the-forward)). The tool filters with this key, not with an argument, because the arguments come from the model. With FastMCP, a tool reads the key in `ctx.request_context.meta`. The test tool server `tests/gate_servers.py` reads the same object.

### The tool refuses a target that the requester cannot see

A tool of the host refuses, on its side, a call on a target that the requester cannot see. It answers as if the target did not exist, so the refusal does not tell the agent that the target exists. reststroke also refuses such a call before it goes to a person ([Add a tool, section 3](add-a-tool.md#3-set-the-visibility-when-an-argument-names-a-record)).

### The AI provider

A host that has real data chooses its AI provider by its own rules.

### One gate for each trust level

Run one gate for each trust level of your agents. Give each gate only the tool keys that its agents need: a gate that holds fewer tool keys limits the harm if it is compromised. For example, the agents that read text from outside the host use a gate that holds only the keys of read tools. The agents that change records use another gate. reststroke knows each gate by the hash of its key in `RESTSTROKE_GATE_KEY_HASHES` ([Settings](../reference/settings.md#reststroke_gate_key_hashes); ADR-004, ["The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate)).
