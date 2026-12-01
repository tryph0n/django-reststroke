# Run the gate and add an agent

The gate is the process that holds the tool keys: it reaches the tool servers, and it asks reststroke about each call before it forwards the call. This guide connects a gate to reststroke, then adds an agent whose calls pass through the gate. reststroke must be installed first ([Install in your project](../getting-started/install.md)).

The rules behind each step are in ADR-004, sections ["The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate) and ["The identity of the agent"](../adr/004-gate-interface.md#the-identity-of-the-agent).

## 1. Make the key of the gate

The gate sends its key to reststroke in each request. reststroke answers only a gate whose key it knows; any other client gets `unknown_gate` (401) on each route.

```sh
python manage.py new_gate_key gate.key
```

Output: the hash of the key, 64 hexadecimal digits. The command writes the key to the new file `gate.key`, readable only by its owner, and does not show it.

## 2. Add the hash to the settings

Add the hash to the list `RESTSTROKE_GATE_KEY_HASHES` in the settings of the app:

```python
RESTSTROKE_GATE_KEY_HASHES = [
    "<the hash that new_gate_key printed>",
]
```

reststroke keeps only the hash. When the list is empty or unset, reststroke answers no gate. The demo settings already hold the hash of the demo key, `docker/demo/gate.key`.

To replace a key without a stop, add the hash of the new key, give the new file to the gate and restart it, then remove the old hash.

## 3. Write the config file of the gate

The gate reads a TOML file. Its format and its defaults are in the reference of {py:mod}`reststroke.gate.config`; the demo uses `demo/gate.toml`. Set:

- `reststroke_url`: the address of the prefix of `reststroke.urls` ([Install in your project](../getting-started/install.md), step 3), for example `http://127.0.0.1:8000/reststroke/`.
- `reststroke_key_file`: the key file of step 1.
- one table `[servers.<name>]` for each tool server, with the `url` of its MCP endpoint and its `key_file`.

At start, the gate refuses a key file that is not valid UTF-8 or whose key holds a character outside visible ASCII (`!` to `~`), with an error that does not show the key. The same rule holds for the key file of each tool.

When the gate and the app are not on the same machine, use an `https://` address in `reststroke_url`: anyone who reads the key acts as the gate. Behind Apache mod_wsgi, set `WSGIPassAuthorization On`, else the key does not reach Django.

## 4. Start the gate

On the machine where the extra `gate` is installed:

```sh
python -m reststroke.gate gate.toml
```

The log shows `gate starting on http://127.0.0.1:8100/mcp`, with the host and the port of the config. The agents connect to this address. A config that the gate cannot use stops it with `gate not started: <error>`.

## 5. Add an agent

Each agent sends its own key in each call, so that reststroke knows which agent calls. In the admin, add the agent under "Agents". It has no key yet.

## 6. Make the key of the agent

Open the agent, click "Make a new key" ("Créer une nouvelle clé" in French), then confirm. The page shows the key once, because reststroke keeps only its hash: copy it to the config of the agent program.

The program sends the key in the `_meta` of each `tools/call`, under the key `io.github.tryph0n.reststroke/agent_key`, and the gate passes it to reststroke. The program sends the same key in the `_meta` of each `reststroke-answer` call, so that only the agent that sent a pending call can come back for it; another key gets `unknown_handle`. A call with no key or with an unknown key gets an error and is not stored.

A new key stops the old one at once. The calls of the agent that wait, or that a person accepted and that the gate did not forward yet, are refused for good, with the reason `agent_key_changed`: the agent program sends them again with the new key.

In the demo, `seed_demo` gives the demo agent the key `demo-agent-key-not-a-secret`, which the scripted agent sends; this key is in the repository and is not a secret.

## 7. Set the requesters of the agent

On the same page, set the requesters of the agent: the users and the groups for whom it may act. A call whose requester is not in the list (a user, or a member of a listed group) is refused with the reason `not_allowed`, and so is each call of an agent with an empty list.

A requester who leaves the list loses the calls of that agent that wait or that a person accepted and that the gate did not forward yet: they are refused for good, with the reason `not_allowed`. The page of the agent checks the list once, after its last field, so a save that moves a requester from the person entry to a group that holds them, or from one listed group to another, keeps the calls. Outside such a save, a removal refuses at once. So:

- If your page of the users changes the groups of a person, make it inherit `reststroke.admin.OneListChangeAdmin`, as the demo does.
- Code that moves a requester runs its writes in `with reststroke.agent_lists.one_change():`.

A person with the change permission on agents sees every user name and group name on this page, because the person picks the list among them.

## 8. Disable an agent

To stop an agent, clear "Active" ("Actif" in French) on its page. Its calls are then refused with the reason `agent_disabled`, and so are its calls that wait or that a person accepted and that the gate did not forward yet. They stay refused if you enable the agent again, so the agent program sends a new call.

Code that disables agents calls `save()` on each agent, not `QuerySet.update()`.
