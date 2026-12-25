# ADR-002: Agent runs in the task worker

:::{note}
Not shipped: the brick mode is not planned. In that mode, reststroke runs the agent in a background task of the Django project, and runs each sensitive action itself through a Pydantic AI adapter.

The empty package `reststroke.contrib.pydantic_ai` was removed on 2026-12-21. The versions on PyPI ship reststroke and its gate ([ADR-003](003-reststroke-storage.md), [ADR-004](004-gate-interface.md)).
:::

- **Status:** accepted
- **Date:** 2026-11-15
- **Issue:** #11 (spike: worker, ORM and versions)

## Context

An agent run waits for the model, and it can pause for a human (ADR-001), so it does not run in the web request. Django gives the `django.tasks` API but no worker. django-tasks-db gives a database backend and its `manage.py db_worker`, with PostgreSQL and no other service.

Three points needed a check:

- **Versions.** django-tasks-db 0.13.0, the latest release, is in beta. It declares Django 5.2 and 6.0, and requires `django>=5.2` with no upper bound. The project locks Django 6.1.3.
- **Connections.** By default, Pydantic AI runs a sync tool function with *"`anyio.to_thread.run_sync`, which creates ephemeral threads"* (`UseThreadExecutor`). Django gives each thread its own connection, and outside the request-response cycle *"the connection will remain open until explicitly closed, or timeout occurs"* (Django, databases). A tool that reads the ORM opens a connection that only the garbage collector closes.
- **Stops.** The worker can stop in the middle of a run: a planned stop (SIGTERM: a deploy, `docker compose stop`) or a forced stop (SIGKILL: out of memory, the end of a grace period).

## Decision

- An agent run is a background task, outside the web request. The core uses only the `django.tasks` API. The demo uses the database backend of django-tasks-db and its `manage.py db_worker` (see the note of 2026-12-16 at the end).
- The versions are those of `uv.lock`: Django 6.1.3, django-tasks-db 0.13.0, pydantic-ai-slim 2.68.0, psycopg 3.3.9; the demo uses PostgreSQL 18.7 (see the note of 2026-12-16 at the end). The bounds in `pyproject.toml` do not change.
- The code that starts a run enqueues its task with `transaction.on_commit()`. The task takes identifiers only, and returns no content.
- The Pydantic AI adapter runs each agent with `UseThreadExecutor` and a bounded thread pool. After each call, the pool calls `django.db.close_old_connections()`, as Django does at the end of a request: it closes the connections of the thread that are past `CONN_MAX_AGE` or unusable.
- A tool that uses the ORM is a sync function. An async tool does not use the ORM.

## Reasons

- django-tasks-db 0.13.0 works on Django 6.1.3: in the spike, the enqueue, the worker, the stops and the prune behaved as its code says.
- With the default threads, the connections of the worker grew with the runs, up to 17 in 50 runs. The count dropped only when the garbage collector freed old threads: with `gc.collect()` after each run, it stayed at 2. With the closing pool, it stayed at 1, the connection of the task itself.
- A pool alone is not enough, and an async tool with the async ORM (`acount()`, which asgiref runs in one shared thread) is not either. The connections stayed at 2, but after the server ended them (as a restart or an idle timeout does), each later call failed with `OperationalError`, in each connection setting of the spike. The closing pool follows the rule of Django: *"if the connection becomes unusable, the next request gets a fresh connection"*. With `CONN_MAX_AGE` at 0, it keeps no connection between calls, so the server had none to end. With `CONN_MAX_AGE` at 60, the first call after the cut failed, and the next ones worked; with `CONN_HEALTH_CHECKS` too, no call failed.
- In the worker, a sync tool raised no `SynchronousOnlyOperation`: Django raises it only in a thread that runs an event loop, and the thread of a sync tool runs none. An async tool that calls the sync ORM raised it.
- Django says: *"workers could start to process a Task which uses objects it can’t access yet"*, and gives `on_commit` as the fix. With `on_commit`, the spike found no task inside the transaction and none after a rollback. django-tasks-db writes the task in the transaction of the caller (a direct enqueue was rolled back with it), but the core must work with any backend.
- A task row outlives the run, and the admin of django-tasks-db shows it; `jsonb` refuses U+0000, in a task argument too (ADR-001). So a task carries no content.

### A stop in the middle of a task

| Stop | The task that runs | The tasks that wait |
|---|---|---|
| SIGTERM | finishes, then the worker exits | stay READY, run at the next start |
| SIGTERM, then a second SIGTERM | FAILED (`SystemExit`); the tool call runs to its end, then the worker exits | stay READY |
| SIGKILL | stays RUNNING: no worker takes it again | stay READY |
| SIGTERM with `--reload` | stays RUNNING, as with SIGKILL | stay READY |

django-tasks-db retries no task, and has no timeout for a RUNNING task. `--reload` is the default of `db_worker` when `DEBUG` is true. On SIGTERM, the reloader exits while it waits for the worker in `subprocess.run`, and `subprocess.run` then kills the worker with SIGKILL; the help of `--reload` says *"Not recommended for production as tasks may not be stopped cleanly"*.

### What the backend keeps

One row for each task: the arguments (`args_kwargs`, `jsonb`), the return value (`jsonb`), the dates, the worker IDs, and for a failure the class of the exception and the full traceback, with its message (245 lines for one failed run in the spike). The admin of django-tasks-db shows all of it, read-only. A row stays until `prune_db_task_results` deletes it. That command deletes the SUCCESSFUL and FAILED rows older than `--min-age-days` (14 by default; `--failed-min-age-days` for the failures), for one backend and the queues of `--queue-name` (`*` for all). It never deletes a READY or RUNNING row, and nothing runs it on its own.

## Consequences

- The host schedules `prune_db_task_results`, for example once a day. A traceback can hold data from the message of an exception.
- A run can be stuck or lost: after a forced stop, its task stays RUNNING; if the process dies between the commit and `on_commit`, the run has no task. The status of a task is not the state of a run: reststroke keeps that state in its own models, so that such a run is found and reaches a final state.
- The worker of `compose.yaml` gets `DJANGO_DEBUG=true` from `.env.example`, so it runs with the reloader, and a stop in the middle of a run leaves its task RUNNING (the line `SIGTERM --reload` of the spike). The demo worker needs `db_worker --no-reload` (see the note of 2026-12-16 at the end). Docker sends SIGKILL after `stop_grace_period`, *"Default value is 10 seconds"*: a longer run is a forced stop.
- The image of the demo does not install `pydantic-ai-slim` (the group `spikes`): its worker cannot run an agent until it does (see the note of 2026-12-16 at the end).
- The pool bounds the connections of the tools. With `CONN_MAX_AGE` above 0, each thread of the pool keeps one connection between calls, and *"your database must support at least as many simultaneous connections as you have worker threads"* (Django, databases). After the server ends the connection of a thread, the first call on that thread fails, unless `CONN_HEALTH_CHECKS` is True.
- When one of these versions changes, the spike runs again, and is fixed if needed.

## Evidence

The spike [`002-worker-and-orm-spike.py`](002-worker-and-orm-spike.py), run on 2026-11-15 with the versions above and the PostgreSQL of `compose.yaml`, with `CONN_MAX_AGE` at 0 as in the demo, unless a line names other settings. A `FunctionModel` plays the model: it calls the tool, which counts the users with the ORM, then it answers. Each series of runs is one `db_worker --batch` process. Its numbers are the connections of the worker in `pg_stat_activity` after each run, the one of the task included. "connections cut" ends, on the server, the other connections of the worker before run 6. Each stop line starts a worker, waits until a run is in its 3-second tool call, enqueues a second task, sends the signals, then starts a new worker. The block leaves out the log line of the `--reload` worker.

Run, after `uv run --locked --env-file .env python demo/manage.py migrate`: `uv run --locked --group spikes --env-file .env python doc/adr/002-worker-and-orm-spike.py`

```text
versions: Python 3.13.18, django 6.1.3, django-tasks-db 0.13.0, pydantic-ai-slim 2.68.0, psycopg 3.3.9, PostgreSQL 18.7 (Debian 18.7-1.pgdg13+2)
enqueue: {"on_commit, inside the transaction": 0, "on_commit, after the commit": 1, "on_commit, after a rollback": 1, "direct enqueue, inside the transaction": 2, "direct enqueue, after a rollback": 1}
sync tool, AnyIO threads: 2 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 4 5 6 7
the same, with gc.collect() after each run: 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2
sync tool, closing pool: 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1
sync tool, pool, CONN_MAX_AGE 0, connections cut before run 6: 2 x5, django.db.utils.OperationalError x5
async tool, acount(), CONN_MAX_AGE 0, connections cut before run 6: 2 x5, django.db.utils.OperationalError x5
sync tool, closing pool, CONN_MAX_AGE 0, connections cut before run 6: 1 x10
sync tool, pool, CONN_MAX_AGE 60, connections cut before run 6: 2 x5, django.db.utils.OperationalError x5
async tool, acount(), CONN_MAX_AGE 60, connections cut before run 6: 2 x5, django.db.utils.OperationalError x5
sync tool, closing pool, CONN_MAX_AGE 60, connections cut before run 6: 2 x5, django.db.utils.OperationalError x1, 2 x4
sync tool, pool, CONN_MAX_AGE 60, CONN_HEALTH_CHECKS True, connections cut before run 6: 2 x5, django.db.utils.OperationalError x5
async tool, acount(), CONN_MAX_AGE 60, CONN_HEALTH_CHECKS True, connections cut before run 6: 2 x5, django.db.utils.OperationalError x5
sync tool, closing pool, CONN_MAX_AGE 60, CONN_HEALTH_CHECKS True, connections cut before run 6: 2 x10
async tool, count(): django.core.exceptions.SynchronousOnlyOperation
SIGTERM --no-reload {"exit": 0, "seconds": 3.1, "running, queued": ["SUCCESSFUL", "READY"], "after a new worker": ["SUCCESSFUL", "SUCCESSFUL"]}
SIGTERM then SIGTERM --no-reload {"exit": 0, "seconds": 3.1, "running, queued": ["FAILED", "READY"], "after a new worker": ["FAILED", "SUCCESSFUL"]}
SIGKILL --no-reload {"exit": -9, "seconds": 0.2, "running, queued": ["RUNNING", "READY"], "after a new worker": ["RUNNING", "SUCCESSFUL"]}
SIGTERM --reload {"exit": 0, "seconds": 0.2, "running, queued": ["RUNNING", "READY"], "after a new worker": ["RUNNING", "SUCCESSFUL"]}
successful row: args_kwargs {"args": ["slow sync tool, closing pool"], "kwargs": {}} return_value {"output": "0", "worker_connections": 1}
failed row: exception_class_path builtins.SystemExit
failed row: traceback of 245 lines, the last one: django.core.exceptions.SynchronousOnlyOperation: You cannot call this from an async context - use a thread or sync_to_async.
jsonb, U+0000 in a task argument: unsupported Unicode escape sequence
prune_db_task_results --min-age-days 0: {'SUCCESSFUL': 214, 'FAILED': 33, 'RUNNING': 2, 'READY': 1} -> {'RUNNING': 2, 'READY': 1}
All checks passed.
```

Sources:

- django-tasks-db: [PyPI](https://pypi.org/project/django-tasks-db/). In the installed 0.13.0: the stop and the run of a task in `django_tasks_db/management/commands/db_worker.py`, the fields and the ready tasks in `models.py`, the prune in `management/commands/prune_db_task_results.py`, the admin in `admin.py`.
- Django: [connection management and its caveats](https://docs.djangoproject.com/en/6.1/ref/databases/#connection-management), [tasks and transactions](https://docs.djangoproject.com/en/6.1/topics/tasks/), [`on_commit`](https://docs.djangoproject.com/en/6.1/topics/db/transactions/#performing-actions-after-commit). In the installed 6.1.3: `close_old_connections`, connected to the `request_started` and `request_finished` signals, in `django/db/__init__.py`; `acount` in `django/db/models/query.py`; `async_unsafe`, which raises `SynchronousOnlyOperation`, in `django/utils/asyncio.py`; `run_with_reloader`, which sets SIGTERM to `sys.exit(0)`, and `restart_with_reloader`, which waits for the worker in `subprocess.run`, in `django/utils/autoreload.py`.
- asgiref, in the installed 3.13.0: the docstring of `SyncToAsync`, on `thread_sensitive` (the default of `sync_to_async`), in `asgiref/sync.py`.
- Python, in the CPython 3.13.18 of the spike: `subprocess.run` kills its process on any exception, `SystemExit` included (`subprocess.py`).
- Pydantic AI: [thread executor](https://pydantic.dev/docs/ai/capabilities/thread-executor/). In the installed 2.68.0: the docstring of `UseThreadExecutor` in `pydantic_ai/capabilities/thread_executor.py`.
- Docker Compose: [`stop_grace_period`](https://docs.docker.com/reference/compose-file/container-spec/#stop_grace_period).

2026-11-30: the demo no longer installs the task backend (`django-tasks-db`), so the spike runs again only after the brick mode installs one.

2026-12-16: the decision lines on the demo and the lines on its worker describe the demo of 2026-11-15. The demo has no worker since [c18bf1e](https://github.com/tryph0n/django-reststroke/commit/c18bf1e) (#277), `uv.lock` has no django-tasks-db and locks Django 6.1.4.
