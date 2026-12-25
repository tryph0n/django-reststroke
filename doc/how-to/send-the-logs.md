# Send the logs

reststroke ships no log handler, collector or exporter. The {term}`host` chooses its tool, such as a file that a shipper reads, syslog or a collector beside reststroke. It sends the lines of the app and of the {term}`gate` to that tool.

## Before you start

- A Django project with reststroke: [Install in your project](../getting-started/install.md).
- A gate with its config file: [Run the gate and add an agent](gate-and-agent.md).
- The handler class that writes to the log tool of the host.

## 1. Set the logs of the app

Give the loggers of reststroke a handler in the `LOGGING` setting of the Django project. Their names start with `reststroke.`, and [Public API](../reference/public-api.md#logger-names) lists them:

```python
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "file": {
            "class": "logging.FileHandler",
            "filename": "/var/log/reststroke/app.log",
        },
    },
    "loggers": {
        "reststroke": {"handlers": ["file"], "level": "INFO"},
    },
}
```

The lines of reststroke at the level INFO and above now go to the file.

## 2. Set the logs of the gate

The gate runs as its own process and never reads `LOGGING`. Add a table `[logging]` to its config file ([The logging setup](../reference/gate-config.md#the-logging-setup)). It takes the form of `LOGGING`, a dictionary of [`logging.config.dictConfig`](https://docs.python.org/3/library/logging.config.html#dictionary-schema-details), written in TOML:

```toml
[logging]
version = 1

[logging.formatters.plain]
format = "%(asctime)s %(name)s %(levelname)s %(message)s"

[logging.handlers.file]
class = "logging.FileHandler"
filename = "/var/log/reststroke/gate.log"
formatter = "plain"

[logging.root]
handlers = ["file"]
level = "INFO"
```

Start the gate again. Its lines, and those of FastMCP and uvicorn, the libraries that run the gate, now go to the file.

A setup that gives handlers to the root logger only is enough. The lines of the gate (`reststroke.gate.*`), of FastMCP (`fastmcp`) and of uvicorn (`uvicorn`, `uvicorn.access`) reach them.

A setup may also name `fastmcp` or one of the `uvicorn` loggers to route it apart. The rules of the table, and the errors that stop the gate, are in [The logging setup](../reference/gate-config.md#the-logging-setup).

## 3. Optional: put a queue in front of a network handler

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

## 4. Optional: put a queue in the app too

The `LOGGING` setting takes the same queue handler, but `dictConfig` makes its listener and does not start it. Start the listener in code that runs after Django sets up the logging, such as the `ready()` method of an app of the project. Stop it at exit, so that the last lines are sent:

```python
import atexit
import logging

listener = logging.getHandlerByName("queue").listener
listener.start()
atexit.register(listener.stop)
```

The `atexit` stop sends the lines only when the process ends through Python. An app server that ends it by the default action of a signal, as uvicorn does at SIGTERM, loses them.

## 5. Optional: add the code of the event to each line

Each line of reststroke and of the gate gives the code of its kind of event in the attribute `reststroke_event` of its log record. To filter or alert on it, add it to the format, with a default for the lines of uvicorn and FastMCP, which carry no code:

```toml
[logging.formatters.plain]
format = "%(asctime)s %(name)s %(reststroke_event)s %(levelname)s %(message)s"
defaults = { reststroke_event = "-" }
```

Each line of the gate now names its event, or `-` for a line of a library. The same format and default go in a formatter of `LOGGING`. [Public API](../reference/public-api.md#log-record-fields) lists the codes and the other attributes, such as `reststroke_call_id`.

## 6. Alert on a refused agent key

A key that no agent has, or no key at all, writes one of these lines at the level WARNING. The first three come only in {term}`key mode`, where the gate checks the key of each HTTP request:

| Line | Process | When |
| --- | --- | --- |
| `request refused: no agent key` | gate | An HTTP request to the gate has no {term}`agent key` in its header. |
| `request refused: reststroke refused the agent key` | gate | reststroke finds no agent for the key in the header. |
| `agent check refused: no agent has the key` | reststroke | The same request, on the side of reststroke. |
| `arrival refused: no agent has the key of the call` | reststroke | In either mode, no agent has the key in the `_meta` of the call. |
| `arrival refused: the call has no agent key` | reststroke | An {term}`arrival` reaches reststroke with no agent key. The gate refuses such a call itself, with `missing_field`, so the line comes from another client. |

Each line names the attempt and never the key ([ADR-004, "The identity of the agent"](../adr/004-gate-interface.md#the-identity-of-the-agent)).

## Check that it works

With the gate in key mode, send it a request with a key that no agent has:

```sh
curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer no-such-key" http://127.0.0.1:8100/mcp
```

The command prints `401`. The log tool of the host gets `request refused: reststroke refused the agent key` from the gate. It gets `agent check refused: no agent has the key` from the app.

## Limits

- The text of a line can change in a release, except the form of the [line of each transition](../reference/public-api.md#the-line-of-each-transition). Alert on the codes and the attributes, which stay ([Log record fields](../reference/public-api.md#log-record-fields)).
- A SIGKILL, or the default action of a signal, ends a process before its queue sends the last lines (steps 3 and 4).

## See also

- [The logging setup](../reference/gate-config.md#the-logging-setup): the rules of the table `[logging]` of the gate.
- [Public API](../reference/public-api.md#logger-names): the logger names, and the fields of each log record.
- [Run the scheduled jobs](scheduled-jobs.md): the output line of each job to keep.
