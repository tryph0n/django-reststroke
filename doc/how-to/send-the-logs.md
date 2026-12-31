# Send the logs

This page says where the lines of reststroke are with no setup, and how to give each line its date, level and event code. It then goes from a problem to its code. reststroke ships no log handler, collector or exporter: the {term}`host` chooses its tool. In an incident, go to [Find the code of a problem](#find-the-code-of-a-problem) or [Follow one call](#follow-one-call).

## Where the lines are with no setup

| Process | Where the lines go | What is lost |
| --- | --- | --- |
| The {term}`gate` | Standard error, at the level INFO and above. The access lines of uvicorn go to standard output. | Nothing, but no date and no event code: `WARNING:reststroke.gate.agent_key:request refused: no agent key` |
| The app (Django) | Standard error, for a WARNING or an ERROR, with only its text ([Python with no configuration](https://docs.python.org/3/howto/logging.html#what-happens-if-no-configuration-is-provided)). | The INFO lines, which are the changes of the status of a call. |

With `DEBUG = False`, Django [only emails](https://docs.djangoproject.com/en/6.1/ref/logging/#default-logging-configuration) its errors, such as an HTTP 500, to `ADMINS`. With none, their traceback is lost.

In a container, [the container collects standard output and standard error](https://docs.docker.com/engine/logging/): `docker compose logs <service>`. Under systemd, the journal does: `journalctl -u <unit>`. Steps 1 and 2 give each line its date, level, logger, event code and call number, and step 1 keeps the errors of Django.

## Before you start

- A Django project with reststroke: [Install in your project](../getting-started/install.md).
- A gate with its config file: [Run the gate and add an agent](gate-and-agent.md).

## 1. Set the logs of the app

Give the root logger a handler in the `LOGGING` setting. The lines of reststroke, from the loggers whose names start with `reststroke.` ([Public API](../reference/public-api.md#logger-names)), and the errors of Django (`django.request`) reach it. The handler writes to standard error, which a container collects and which leaves standard output to the result of a command:

```python
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {
            "datefmt": "%Y-%m-%dT%H:%M:%S%z",
            "format": "%(asctime)s %(levelname)s %(name)s event=%(reststroke_event)s call=%(reststroke_call_id)s %(message)s",
            "defaults": {"reststroke_event": "-", "reststroke_call_id": "-"},
        },
    },
    "handlers": {
        "stderr": {"class": "logging.StreamHandler", "formatter": "plain"},
    },
    "root": {"handlers": ["stderr"], "level": "INFO"},
}
```

A line now has its date with its offset, its level, its logger, its event code and its call number. A line with no code or no call number, such as one of Django, shows `-`:

```text
2026-12-26T21:07:14+0000 INFO reststroke.transitions event=call_transition call=3 call 3: accepted -> forwarded, reason=- actor=- rule=- rule_version=-
```

:::{warning}
The errors of Django can show request data. Read [Other paths of content](host-advice.md#other-paths-of-content) before you send them to a shared tool.
:::

## 2. Set the logs of the gate

The gate runs as its own process and never reads `LOGGING`. Add a table `[logging]` to its config file ([The logging setup](../reference/gate-config.md#the-logging-setup)). It takes the form of `LOGGING`, written in TOML:

```toml
[logging]
version = 1

[logging.formatters.plain]
datefmt = "%Y-%m-%dT%H:%M:%S%z"
format = "%(asctime)s %(levelname)s %(name)s event=%(reststroke_event)s call=%(reststroke_call_id)s %(message)s"
defaults = { reststroke_event = "-", reststroke_call_id = "-" }

[logging.handlers.stderr]
class = "logging.StreamHandler"
formatter = "plain"

[logging.root]
handlers = ["stderr"]
level = "INFO"
```

Start the gate again. Its lines, and those of FastMCP and uvicorn, now go to standard error in this format. The access lines of uvicorn leave standard output, and have no call number. The root logger is enough: the loggers `reststroke.gate.*`, `fastmcp` and `uvicorn` reach it. [The logging setup](../reference/gate-config.md#the-logging-setup) gives the rules to route one of them apart, and the errors that stop the gate.

## 3. Optional: write to a file

Use a file when no tool collects the output. In the gate, add this handler and name it in `[logging.root]` in place of `stderr`:

```toml
[logging.handlers.file]
class = "logging.handlers.WatchedFileHandler"
filename = "/var/log/reststroke/gate.log"
formatter = "plain"

[logging.root]
handlers = ["file"]
level = "INFO"
```

In `LOGGING`, the same keys go in a dictionary, with `"filename": "/var/log/reststroke/app.log"`. A file has three limits:

- Its folder must exist: without it, neither Django nor the gate starts (`gate not started: logging: Unable to configure handler`).
- After a rotation that renames the file, `FileHandler` still writes to the old one. [`WatchedFileHandler`](https://docs.python.org/3/library/logging.handlers.html#watchedfilehandler) opens the new one.
- Several workers or jobs cannot share one file: [*"logging to a single file from multiple processes is not supported"*](https://docs.python.org/3/howto/logging-cookbook.html#logging-to-a-single-file-from-multiple-processes). Give each its own file, or write to standard error.

## 4. Optional: put a queue in front of a network handler

A handler that sends over the network blocks the process while the network is slow, and the gate answers requests in the same process. A `logging.handlers.QueueHandler` takes the line at once, and its listener sends it from another thread ([Python, `QueueHandler`](https://docs.python.org/3/library/logging.handlers.html#queuehandler)). Give the root logger the queue handler, and put the handler that sends only in its `handlers` list:

```toml
[logging.handlers.out]
class = "logging.handlers.SocketHandler"
host = "127.0.0.1"
port = 9020

[logging.handlers.queue]
class = "logging.handlers.QueueHandler"
handlers = ["out"]
respect_handler_level = true

[logging.root]
handlers = ["queue"]
level = "INFO"
```

The gate starts the listener; the `handlers` key of a `QueueHandler` needs Python 3.12. At a stop by SIGTERM or Ctrl+C, the gate sends the lines still in the queue before it ends.

The `LOGGING` setting of the app takes the same handler, but `dictConfig` makes its listener and does not start it. Start the listener in code that runs after Django sets up the logging, such as the `ready()` method of an app of the project. Stop it at exit, so that the last lines are sent:

```python
import atexit
import logging

listener = logging.getHandlerByName("queue").listener
listener.start()
atexit.register(listener.stop)
```

The `atexit` stop sends the lines only when the process ends through Python. An app server that ends it by the default action of a signal, as uvicorn does at SIGTERM, loses them.

## 5. Optional: add the code of the event to each line

Each line of reststroke and of the gate gives the code of its kind of event in the attribute `reststroke_event` of its log record. The format of steps 1 and 2 prints it, with a default for the lines of Django, uvicorn and FastMCP, which carry no code. For a format of your own, add `%(reststroke_event)s` and the key `defaults`, as in the example.

A log tool that reads JSON needs every attribute (`reststroke_call_id`, `reststroke_stable_id`, `reststroke_http_status`, and the others of [Public API](../reference/public-api.md#log-record-fields)). This formatter uses the standard library only. Save it as `jsonlog.py` in the folder of `manage.py`, and in the folder where you start the gate:

```python
import json
import logging


class JsonFormatter(logging.Formatter):
    """Write each log record as one line of JSON."""

    def format(self, record):
        line = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for name, value in vars(record).items():
            if name.startswith("reststroke_"):
                line[name] = value
        if record.exc_info:
            line["traceback"] = self.formatException(record.exc_info)
        return json.dumps(line, default=str)
```

Name it in place of the format: `"formatters": {"json": {"()": "jsonlog.JsonFormatter"}}` in `LOGGING`, and `[logging.formatters.json]` with `"()" = "jsonlog.JsonFormatter"` in the gate. Set the `formatter` of the handler to `json`. The formatter leaves out the other attributes, because `django.request` adds the request object, which JSON cannot hold. An app server such as uvicorn keeps its own format for its own lines.

## Find the code of a problem

The text of a line can change in a release; its code stays. Search the output for `event=<code>`, or for the field `reststroke_event`. [Public API](../reference/public-api.md#the-codes-of-the-events) gives each code with its attributes.

| Problem | Codes, for example | What to do |
| --- | --- | --- |
| The agent gets 401 | `agent_key_missing`, `agent_key_unknown`, `agent_check_key_unknown`; in sign-in mode `token_checks_failed`, `token_exp_not_finite`, `token_claims_refused`, `signing_keys_fetch_failed` | [Make the key of the agent](gate-and-agent.md#6-make-the-key-of-the-agent); for a token, [What the authorization server must give the gate](sign-in-production.md#what-the-authorization-server-must-give-the-gate); for the keys, [How the gate trusts a private authority](sign-in-production.md#how-the-gate-trusts-a-private-authority) |
| The agent gets 403 (key mode) | `agent_key_agent_disabled`, `agent_key_ended`, `agent_check_agent_disabled`, `agent_check_key_ended` | On the page of the agent in the admin, read the flag "active" and the key end date |
| The agent gets 503 | `agent_key_not_checked`, `reststroke_no_usable_answer` | [Django is down](operator-tasks.md#django-is-down); if it runs, [Check that the gate works](gate-and-agent.md#check-that-it-works) |
| The calls of a tool do not arrive | `tool_list_failed`, `tool_server_held_closed` | [Check that the gate works](gate-and-agent.md#check-that-it-works) |
| An accepted call did not run, or has no outcome | `call_content_changed`, `call_content_unusable`, `requester_changed`, `unknown_tool_server`, `forward_failed`, `outcome_not_stored` | `forward_failed`: start the tool server again, and check in the tool if the call ran before a new call; [A changed call stays accepted](../explanation/security-model.md#a-changed-call-stays-accepted); [A crash while a call is forwarded](operator-tasks.md#a-crash-while-a-call-is-forwarded) |
| No reminder comes | `reminder_pass_failed` | [`expire_calls`](scheduled-jobs.md#expire_calls) |

An alert uses the codes, not the level: FastMCP writes an ERROR `Error calling tool` for each call that starts to wait.

## Follow one call

Take the number of the call in the inbox, here 3. Each command runs where the logs are kept; give the file or the command of your tool.

1. The lines of the app and of the gate that name the call. A line with no call number, such as an access line of uvicorn, is found by its time, next to a line with the number. The offset in the date tells the clock of each process:

   ```sh
   grep -hw 'call=3' app.log gate.log
   ```

   In JSON lines, search `"reststroke_call_id": "3"`.

2. The lines of the tool server, by the {term}`stable identifier` of the call. The tool gets it in the `_meta` key `io.github.tryph0n.reststroke/stable_id`. In the admin, under "Calls", search the number and open the call: "Time and integrity" shows its stable identifier. Search the logs of the tool for it.

   The search also gives the calls that hold the number in another field, such as the session. The title of a call gives its tool and its number.

   The other way, from a line of the tool: paste its stable identifier in the same search box. Upper case, missing hyphens or spaces around it change nothing.

3. The {term}`audit entries <audit entry>`: open the call in the admin, under "Calls" (its title gives the tool and the number), and read "Audit entries". The button "History" of a call leads to the same place: its decisions, then its audit entries for a person who may view them. Django's own page of changes is not used for a call, because a call has no change made with the admin forms. No log line gives a refused decision, a fact or the outcome: only the audit does.

## Check that it works

With the gate in key mode, send it a request with a key that no agent has:

```sh
curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer no-such-key" http://127.0.0.1:8100/mcp
```

The command prints `401`. The gate writes a line with `event=agent_key_unknown` and the app one with `event=agent_check_key_unknown`. To check the errors of Django, open a URL that raises an error with `DEBUG = False`: its traceback is in the output of the app.

## Limits

- The text of a line can change in a release, except the form of the [line of each transition](../reference/public-api.md#the-line-of-each-transition). Alert on the codes and the attributes, which stay ([Log record fields](../reference/public-api.md#log-record-fields)).
- A SIGKILL, or the default action of a signal, ends a process before its queue sends the last lines (step 4).

## See also

- [The logging setup](../reference/gate-config.md#the-logging-setup): the rules of the table `[logging]` of the gate.
- [Public API](../reference/public-api.md#logger-names): the logger names, the codes and the fields of each log record.
- [Operator tasks](operator-tasks.md): what to do for each incident.
- [Run the scheduled jobs](scheduled-jobs.md): the output line of each job to keep.
