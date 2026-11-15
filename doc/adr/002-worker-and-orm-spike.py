"""Evidence for ADR-002: agent runs in the db_worker of django-tasks-db.

A throwaway spike, kept as the evidence of 002-worker-and-orm.md, last run with
Django 6.1.3, django-tasks-db 0.13.0 and pydantic-ai-slim 2.68.0 (uv.lock).
When one of these versions changes, run it again, fix it if needed, and update
the output that the ADR quotes. A FunctionModel plays the model, so no model
provider is called. The tasks go to a task backend alias of the spike: the
spike starts `manage.py db_worker` for this alias only, and deletes its rows at
the end. It needs the database of compose.yaml, migrated:
    cp .env.example .env
    docker compose up -d --wait db
    uv run --locked --env-file .env python demo/manage.py migrate
    uv run --locked --extra pydantic-ai --env-file .env python doc/adr/002-worker-and-orm-spike.py
"""

import gc
import json
import os
import platform
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from contextlib import suppress
from functools import partial
from importlib.metadata import version
from pathlib import Path
from typing import Any

import django
from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command, execute_from_command_line
from django.db import DataError, close_old_connections, connection, transaction
from django.tasks import task
from pydantic_ai import Agent, Tool, models
from pydantic_ai.capabilities import UseThreadExecutor
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "demo"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
# A worker of the spike can get other connection settings than the demo.
settings.DATABASES["default"].update(
    json.loads(os.environ.get("ADR002_DATABASE", "{}"))
)
django.setup()

models.ALLOW_MODEL_REQUESTS = False

# The spike's own backend alias: its worker runs only the tasks of the spike,
# and the prune deletes only their rows.
BACKEND = "adr002"
settings.TASKS = {**settings.TASKS, BACKEND: settings.TASKS["default"]}
DBTaskResult = apps.get_model("django_tasks_database", "DBTaskResult")
# libpq gives this name to each connection of the worker, so that
# pg_stat_activity can count them.
WORKER_APP = "adr002-worker"
RUNS = 50
TOOL_SECONDS = 3
# The slow tool creates this file when its call starts. The workers get the
# path of the spike from the environment.
TOOL_STARTED = Path(
    os.environ.setdefault(
        "ADR002_TOOL_STARTED", str(Path(tempfile.gettempdir(), f"adr002-{os.getpid()}"))
    )
)


class Rollback(Exception):
    pass


async def fake_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    # Async, so that only the tool runs in a thread. One tool call, then the
    # answer.
    returns = [part for part in messages[-1].parts if isinstance(part, ToolReturnPart)]
    if returns:
        return ModelResponse(parts=[TextPart(str(returns[0].content))])
    return ModelResponse(parts=[ToolCallPart("count_users", {})])


def count_users() -> int:
    """Count the users."""
    return get_user_model().objects.count()


def count_users_slowly() -> int:
    """Count the users."""
    TOOL_STARTED.touch()
    time.sleep(TOOL_SECONDS)
    return count_users()


async def count_users_async() -> int:
    """Count the users."""
    return await get_user_model().objects.acount()


async def count_users_sync_orm() -> int:
    """Count the users."""
    return count_users()


def close_after(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    finally:
        # What Django does at the end of a request: close the connections of
        # this thread that are past CONN_MAX_AGE or unusable.
        close_old_connections()


class ClosingThreadPool(ThreadPoolExecutor):
    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Future:
        return super().submit(close_after, fn, *args, **kwargs)


def agent(tool: Callable[..., Any], executor: Executor | None = None) -> Agent:
    return Agent(
        FunctionModel(fake_model),
        tools=[Tool(tool, name="count_users")],
        capabilities=[UseThreadExecutor(executor)] if executor else [],
    )


CLOSING_POOL = ClosingThreadPool(max_workers=2)
AGENTS = {
    "sync tool, AnyIO threads": agent(count_users),
    "sync tool, pool": agent(count_users, ThreadPoolExecutor(max_workers=2)),
    "sync tool, closing pool": agent(count_users, CLOSING_POOL),
    "slow sync tool, closing pool": agent(count_users_slowly, CLOSING_POOL),
    "async tool, acount()": agent(count_users_async),
    "async tool, count()": agent(count_users_sync_orm),
}


@task(backend=BACKEND)
def agent_run(agent_name: str, collect: bool = False, cut: bool = False) -> dict:
    if cut:
        cut_tool_connections()
    output = AGENTS[agent_name].run_sync("Count the users.").output
    if collect:
        gc.collect()
    return {"output": output, "worker_connections": worker_connections()}


def worker_connections() -> int:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE application_name = %s",
            [WORKER_APP],
        )
        return cursor.fetchone()[0]


def cut_tool_connections() -> None:
    # The server ends the other connections of the worker, as a database
    # restart or an idle timeout does.
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
            " WHERE application_name = %s AND pid <> pg_backend_pid()",
            [WORKER_APP],
        )


def start_worker(*options: str, database: dict | None = None) -> subprocess.Popen:
    # The worker runs this file, so that it can import the task of the spike.
    return subprocess.Popen(
        [
            *[sys.executable, __file__, "worker", "--backend", BACKEND],
            *["--no-startup-delay", "--interval", "0.1", "-v0", *options],
        ],
        env={
            **os.environ,
            "ADR002_DATABASE": json.dumps(database or {}),
            "PGAPPNAME": WORKER_APP,
            "PYDANTIC_AI_NO_BANNER": "1",
        },
    )


def run_batch(database: dict | None = None) -> None:
    worker = start_worker("--batch", "--no-reload", database=database)
    assert worker.wait(timeout=300) == 0


def status(result_id: str) -> str:
    return DBTaskResult.objects.get(id=result_id).status


def outcome(row: Any) -> int | str:
    if row.status == "SUCCESSFUL":
        return row.return_value["worker_connections"]
    return row.exception_class_path or row.status


def grouped(values: list) -> str:
    groups: list[list] = []
    for value in values:
        if groups and groups[-1][0] == value:
            groups[-1][1] += 1
        else:
            groups.append([value, 1])
    return ", ".join(f"{value} x{count}" for value, count in groups)


def check_on_commit() -> dict[str, int]:
    rows = DBTaskResult.objects.filter(backend_name=BACKEND)
    counts = {}
    with transaction.atomic():
        transaction.on_commit(partial(agent_run.enqueue, "sync tool, closing pool"))
        counts["on_commit, inside the transaction"] = rows.count()
    counts["on_commit, after the commit"] = rows.count()
    with suppress(Rollback), transaction.atomic():
        transaction.on_commit(partial(agent_run.enqueue, "sync tool, closing pool"))
        raise Rollback
    counts["on_commit, after a rollback"] = rows.count()
    with suppress(Rollback), transaction.atomic():
        agent_run.enqueue("sync tool, closing pool")
        counts["direct enqueue, inside the transaction"] = rows.count()
        raise Rollback
    counts["direct enqueue, after a rollback"] = rows.count()
    rows.delete()
    return counts


def connection_series(
    agent_name: str,
    runs: int = RUNS,
    collect: bool = False,
    cut_at: int = -1,
    database: dict | None = None,
) -> list[int | str]:
    ids = [agent_run.enqueue(agent_name, collect, n == cut_at).id for n in range(runs)]
    run_batch(database)
    rows = DBTaskResult.objects.filter(id__in=ids).order_by("started_at")
    return [outcome(row) for row in rows]


def cut_series(agent_name: str, database: dict) -> list[int | str]:
    # The server ends the connections kept by the worker before run 6 of 10.
    series = connection_series(agent_name, runs=10, cut_at=5, database=database)
    options = ", ".join(f"{key} {value}" for key, value in database.items())
    print(f"{agent_name}, {options}, connections cut before run 6:", grouped(series))
    return series


def wait_for(condition: Callable[[], bool], timeout: float = 60) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timeout"
        time.sleep(0.05)


def stop_in_a_task(*signals: signal.Signals, reload: bool = False) -> tuple[str, dict]:
    TOOL_STARTED.unlink(missing_ok=True)
    running = agent_run.enqueue("slow sync tool, closing pool").id
    mode = "--reload" if reload else "--no-reload"
    worker = start_worker(mode)
    wait_for(TOOL_STARTED.exists)
    queued = agent_run.enqueue("sync tool, closing pool").id
    stopped_at = time.monotonic()
    for signum in signals:
        worker.send_signal(signum)
        time.sleep(0.2)
    exit_code = worker.wait(timeout=60)
    seconds = time.monotonic() - stopped_at
    after_stop = [status(running), status(queued)]
    run_batch()
    report = {
        "exit": exit_code,
        "seconds": round(seconds, 1),
        "running, queued": after_stop,
        "after a new worker": [status(running), status(queued)],
    }
    print(" then ".join(s.name for s in signals), mode, json.dumps(report))
    return running, report


def check_prune() -> tuple[Counter, Counter]:
    # No worker runs this one: it stays READY.
    agent_run.enqueue("sync tool, closing pool")
    rows = DBTaskResult.objects.filter(backend_name=BACKEND)
    before = Counter(rows.values_list("status", flat=True))
    call_command(
        "prune_db_task_results",
        "--backend",
        BACKEND,
        "--min-age-days",
        "0",
        verbosity=0,
    )
    return before, Counter(rows.values_list("status", flat=True))


def main() -> None:
    DBTaskResult.objects.filter(backend_name=BACKEND).delete()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SHOW server_version")
            server = cursor.fetchone()[0]
        packages = ["django", "django-tasks-db", "pydantic-ai-slim", "psycopg"]
        versions = [f"{name} {version(name)}" for name in packages]
        python = f"Python {platform.python_version()}"
        print("versions:", ", ".join([python, *versions, f"PostgreSQL {server}"]))

        counts = check_on_commit()
        print("enqueue:", json.dumps(counts))
        assert list(counts.values()) == [0, 1, 1, 2, 1]

        # Connections of the worker after each run, the one of the task included.
        anyio = connection_series("sync tool, AnyIO threads")
        print("sync tool, AnyIO threads:", *anyio)
        collected = connection_series("sync tool, AnyIO threads", collect=True)
        print("the same, with gc.collect() after each run:", *collected)
        closing = connection_series("sync tool, closing pool")
        print("sync tool, closing pool:", *closing)
        assert max(anyio) > 2 >= max(collected)
        assert set(closing) == {1}

        # The cut with the connection settings of the demo, then with
        # persistent connections. After the cut, each call of the pool and of
        # acount() fails, whatever the settings.
        error = "django.db.utils.OperationalError"
        for database, closing_expected in [
            # No connection of a tool is left to cut.
            ({"CONN_MAX_AGE": 0}, [1] * 10),
            # The first call after the cut fails, then closes its connection.
            ({"CONN_MAX_AGE": 60}, [2] * 5 + [error] + [2] * 4),
            ({"CONN_MAX_AGE": 60, "CONN_HEALTH_CHECKS": True}, [2] * 10),
        ]:
            cut_pool = cut_series("sync tool, pool", database)
            cut_acount = cut_series("async tool, acount()", database)
            cut_closing = cut_series("sync tool, closing pool", database)
            assert cut_pool[5:] == cut_acount[5:] == [error] * 5
            assert cut_closing == closing_expected

        (sync_orm_in_async,) = connection_series("async tool, count()", runs=1)
        print("async tool, count():", sync_orm_in_async)
        assert sync_orm_in_async == "django.core.exceptions.SynchronousOnlyOperation"

        # A planned stop, a forced stop, and a planned stop in reload mode.
        planned_id, planned = stop_in_a_task(signal.SIGTERM)
        assert planned["exit"] == 0 and planned["seconds"] >= 1
        assert planned["running, queued"] == ["SUCCESSFUL", "READY"]
        assert planned["after a new worker"] == ["SUCCESSFUL", "SUCCESSFUL"]
        twice_id, twice = stop_in_a_task(signal.SIGTERM, signal.SIGTERM)
        assert twice["running, queued"] == ["FAILED", "READY"]
        assert twice["after a new worker"] == ["FAILED", "SUCCESSFUL"]
        _, forced = stop_in_a_task(signal.SIGKILL)
        assert forced["running, queued"] == ["RUNNING", "READY"]
        assert forced["after a new worker"] == ["RUNNING", "SUCCESSFUL"]
        _, reloading = stop_in_a_task(signal.SIGTERM, reload=True)
        assert reloading["running, queued"] == ["RUNNING", "READY"]
        assert reloading["after a new worker"] == ["RUNNING", "SUCCESSFUL"]

        # What the rows keep.
        row = DBTaskResult.objects.get(id=planned_id)
        print(
            "successful row: args_kwargs",
            json.dumps(row.args_kwargs),
            "return_value",
            json.dumps(row.return_value),
        )
        row = DBTaskResult.objects.get(id=twice_id)
        print("failed row: exception_class_path", row.exception_class_path)
        row = DBTaskResult.objects.get(exception_class_path=sync_orm_in_async)
        lines = row.traceback.splitlines()
        print(f"failed row: traceback of {len(lines)} lines, the last one:", lines[-1])
        try:
            agent_run.enqueue("a\x00b")
        except DataError as error:
            print("jsonb, U+0000 in a task argument:", str(error).splitlines()[0])
        else:
            raise AssertionError("jsonb accepted U+0000 in a task argument")

        before, after = check_prune()
        print(
            "prune_db_task_results --min-age-days 0:", dict(before), "->", dict(after)
        )
        assert before["SUCCESSFUL"] and before["FAILED"]
        assert after == Counter({"RUNNING": 2, "READY": 1})
    finally:
        DBTaskResult.objects.filter(backend_name=BACKEND).delete()
        TOOL_STARTED.unlink(missing_ok=True)
    print("All checks passed.")


if __name__ == "__main__":
    if sys.argv[1:2] == ["worker"]:
        execute_from_command_line(["manage.py", "db_worker", *sys.argv[2:]])
    else:
        main()
