"""Check the page "Start without a Django project" on a fresh copy of its folder.

It does the quick start of the page: PostgreSQL in Compose, a virtual
environment, migrate, a superuser, the gate key and its hash in the settings,
the handle secret, the tool server and the gate, then the steps of the person:
the admin forms for the agent, its key and its requester, the agent program, and
the inbox for the acceptance. It fails when a command fails, when the tool
server answers a request without its key with another status than 401, when the
call does not wait, or when the final answer is not the result of the tool.

Two steps differ from the page, because PyPI holds an older version: the folder
comes from the commit (a copy, not a clone of the tag), and reststroke is
installed from the commit. Usage: ``uv run --no-project python -I
scripts/check_minimal_host.py``.
"""

import http.cookiejar
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "examples" / "minimal_host"
DJANGO_URL = "http://127.0.0.1:8000"
TOOL_URL = "http://127.0.0.1:9001/mcp"
GATE_PORT = 8100
USERNAME = "admin"
LINE = "Hello from the agent"
PROJECT = "minimal-host-check"
WAIT_SECONDS = 90


class CheckFailed(Exception):
    """A step of the page does not give what the page says."""


def check_the_pin(requirements: Path, pyproject: Path) -> str:
    """Fail when the pin of the folder is not the version of the release.

    Nothing else keeps the pin in step with ``pyproject.toml`` at a release.
    """
    version = tomllib.loads(pyproject.read_text())["project"]["version"]
    pins = re.findall(
        r"^django-reststroke\[gate\]==(\S+)$", requirements.read_text(), re.MULTILINE
    )
    if pins != [version]:
        raise CheckFailed(
            f"requirements.txt pins {pins}, but pyproject.toml has version "
            f"{version}: set the pin to {version}"
        )
    return version


def run(
    command: list[str],
    cwd: Path,
    env: dict[str, str],
    log: Path,
    must_succeed: bool = True,
) -> str:
    """Run a command to its end, and return its output.

    With ``must_succeed`` false, a failure is only written to the log: the
    cleanup must not hide the error that came first.
    """
    done = subprocess.run(
        command, cwd=cwd, env=env, capture_output=True, text=True, check=False
    )
    with log.open("a") as handle:
        handle.write(f"$ {' '.join(command)}\n{done.stdout}{done.stderr}\n")
    if done.returncode and must_succeed:
        raise CheckFailed(
            f"{' '.join(command)} failed ({done.returncode}):\n{done.stderr}"
        )
    return done.stdout


def wait_until(what: str, ready: Callable[[], bool]) -> None:
    """Poll until ``ready()`` is true, or fail after the wait limit."""
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        if ready():
            return
        time.sleep(0.5)
    raise CheckFailed(f"timeout: {what}")


def listens(port: int) -> bool:
    """Say whether a server accepts a connection on 127.0.0.1."""
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def free_port() -> int:
    """Return a port that nothing listens on."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Person:
    """A browser: it keeps the cookies, and posts a form with its CSRF token."""

    def __init__(self) -> None:
        jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar)
        )

    def get(self, path: str) -> str:
        """Return the text of a page."""
        with self.opener.open(DJANGO_URL + path, timeout=30) as response:
            return response.read().decode()

    def post(self, path: str, page: str, fields: list[tuple[str, str]]) -> str:
        """Post the form of ``page`` with ``fields``, and return the next page."""
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page)
        if token is None:
            raise CheckFailed(f"no CSRF token on the page before {path}")
        data = urllib.parse.urlencode(
            [("csrfmiddlewaretoken", token.group(1)), *fields]
        )
        with self.opener.open(DJANGO_URL + path, data.encode(), timeout=30) as response:
            return response.read().decode()


def tool_status_without_key() -> int:
    """Return the status that the tool server gives to a request with no key."""
    request = urllib.request.Request(
        TOOL_URL,
        data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def sign_in(person: Person, password: str) -> None:
    """Sign in on the sign-in page of the folder."""
    page = person.get("/accounts/login/")
    person.post(
        "/accounts/login/",
        page,
        [("username", USERNAME), ("password", password), ("next", "/inbox/")],
    )


def make_the_agent(person: Person) -> str:
    """Add the agent, make its key and set its requester in the admin; return the key."""
    users = person.get("/admin/auth/user/")
    user_id = re.search(r"/admin/auth/user/(\d+)/change/", users)
    if user_id is None:
        raise CheckFailed("the admin lists no user")
    form = person.get("/admin/reststroke/agent/add/")
    person.post(
        "/admin/reststroke/agent/add/",
        form,
        [
            ("name", "notes-agent"),
            ("purpose", "Adds lines to the notes."),
            ("is_active", "on"),
            ("requesters", user_id.group(1)),
            ("_save", "Save"),
        ],
    )
    agents = person.get("/admin/reststroke/agent/")
    agent_id = re.search(r"/admin/reststroke/agent/(\d+)/change/", agents)
    if agent_id is None:
        raise CheckFailed("the agent was not saved")
    key_path = f"/admin/reststroke/agent/{agent_id.group(1)}/key/"
    page = person.post(key_path, person.get(key_path), [])
    key = re.search(r"<code>([^<]+)</code>", page)
    if key is None:
        raise CheckFailed("the page of the key shows no key")
    return key.group(1)


def accept_the_call(person: Person, agent: subprocess.Popen, notes: Path) -> None:
    """Find the waiting call in the inbox, check that it waits, and accept it."""
    call: list[str] = []

    def in_the_inbox() -> bool:
        if agent.poll() is not None:
            raise CheckFailed("the agent program ended before the call was decided")
        found = re.findall(r"/inbox/calls/(\d+)/", person.get("/inbox/"))
        call[:] = found[:1]
        return bool(call)

    wait_until("the call appears in the inbox", in_the_inbox)
    if notes.exists():
        raise CheckFailed("the tool ran before the call was accepted")
    path = f"/inbox/calls/{call[0]}/"
    page = person.get(path)
    fingerprint = re.search(r'name="fingerprint" value="([^"]*)"', page)
    if fingerprint is None or f"{path}accept/" not in page:
        raise CheckFailed("the page of the call has no accept form")
    person.post(f"{path}accept/", page, [("fingerprint", fingerprint.group(1))])


def check(work: Path, logs: Path) -> None:
    """Do the quick start of the page on a copy of the folder."""
    check_the_pin(FOLDER / "requirements.txt", ROOT / "pyproject.toml")
    taken = [port for port in (8000, 9001, GATE_PORT) if listens(port)]
    if taken:
        raise CheckFailed(
            f"ports {taken} are taken on 127.0.0.1: stop what listens there"
        )
    host = work / "minimal_host"
    shutil.copytree(FOLDER, host, ignore=shutil.ignore_patterns("__pycache__"))
    password = secrets.token_urlsafe(24)
    port = str(free_port())
    environment = {
        **os.environ,
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(50),
        "POSTGRES_PORT": port,
        "DJANGO_SUPERUSER_PASSWORD": password,
        "COMPOSE_PROJECT_NAME": os.environ.get("COMPOSE_PROJECT_NAME", PROJECT),
    }
    for name in ("VIRTUAL_ENV", "PYTHONPATH"):
        environment.pop(name, None)
    python = str(work / "venv" / "bin" / "python")
    log = logs / "steps.log"
    try:
        start_the_host(host, work, python, environment, logs, log, password)
    except BaseException:
        run(
            ["docker", "compose", "down", "-v"],
            host,
            environment,
            log,
            must_succeed=False,
        )
        raise
    run(["docker", "compose", "down", "-v"], host, environment, log)


def start_the_host(
    host: Path,
    work: Path,
    python: str,
    environment: dict[str, str],
    logs: Path,
    log: Path,
    password: str,
) -> None:
    """Run the steps of the page on the copy, and stop each process at the end."""
    run(["docker", "compose", "up", "-d", "--wait"], host, environment, log)

    requirements = host / "requirements.txt"
    pinned = requirements.read_text().splitlines()
    requirements.write_text(
        "\n".join(
            f"django-reststroke[gate] @ {ROOT.as_uri()}"
            if line.startswith("django-reststroke[gate]==")
            else line
            for line in pinned
        )
        + "\n"
    )
    run(["uv", "venv", str(work / "venv")], host, environment, log)
    run(
        ["uv", "pip", "install", "--python", python, "-r", "requirements.txt"],
        host,
        environment,
        log,
    )

    run([python, "manage.py", "migrate"], host, environment, log)
    run(
        [
            python,
            "manage.py",
            "createsuperuser",
            "--noinput",
            "--username",
            USERNAME,
            "--email",
            "admin@example.com",
        ],
        host,
        environment,
        log,
    )
    printed = run(
        [python, "manage.py", "new_gate_key", "gate.key"], host, environment, log
    )
    key_hash = re.search(r"\b[0-9a-f]{64}\b", printed)
    if key_hash is None:
        raise CheckFailed("new_gate_key printed no hash")
    settings = host / "mysite" / "settings.py"
    text = settings.read_text()
    if "RESTSTROKE_GATE_KEY_HASHES = []" not in text:
        raise CheckFailed("the settings have no empty RESTSTROKE_GATE_KEY_HASHES")
    settings.write_text(
        text.replace(
            "RESTSTROKE_GATE_KEY_HASHES = []",
            f'RESTSTROKE_GATE_KEY_HASHES = ["{key_hash.group()}"]',
        )
    )
    run(
        [python, "-m", "reststroke.gate.new_handle_secret", "handle.secret"],
        host,
        environment,
        log,
    )
    tool_key = run(
        [python, "-c", "import secrets; print(secrets.token_urlsafe(32))"],
        host,
        environment,
        log,
    )
    (host / "tool.key").write_text(tool_key)

    def start(name: str, command: list[str]) -> subprocess.Popen:
        output = (logs / f"{name}.log").open("w")
        return subprocess.Popen(
            command, cwd=host, env=environment, stdout=output, stderr=subprocess.STDOUT
        )

    processes = [
        start(
            "django", [python, "manage.py", "runserver", "--noreload", "127.0.0.1:8000"]
        ),
        start("tool-server", [python, "tool_server.py"]),
        start("gate", [python, "-m", "reststroke.gate", "gate.toml"]),
    ]
    try:
        for port_number in (8000, 9001, GATE_PORT):
            wait_until(f"port {port_number} listens", lambda p=port_number: listens(p))
        status = tool_status_without_key()
        if status != 401:
            raise CheckFailed(
                f"the tool server answered {status} to a request with no key"
            )

        person = Person()
        sign_in(person, password)
        (host / "agent.key").write_text(make_the_agent(person))

        agent = start("agent", [python, "agent.py", "--requester", USERNAME])
        processes.append(agent)
        accept_the_call(person, agent, host / "notes.txt")
        agent.wait(timeout=WAIT_SECONDS)
        answer = (logs / "agent.log").read_text()
        expected = f"Line added to notes.txt: {LINE}"
        if answer.strip() != expected:
            raise CheckFailed(f"the final answer is {answer!r}, not {expected!r}")
        if (host / "notes.txt").read_text() != LINE + "\n":
            raise CheckFailed("notes.txt does not hold the line of the tool")
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()


def main() -> int:
    """Run the check; print the logs of each process when it fails."""
    work = Path(tempfile.mkdtemp(prefix="minimal-host-check-"))
    logs = work / "logs"
    logs.mkdir()
    try:
        check(work, logs)
    except Exception as error:
        own = isinstance(error, (CheckFailed, subprocess.TimeoutExpired))
        print(f"FAIL: {error if own else repr(error)}", file=sys.stderr)
        for log in sorted(logs.glob("*.log")):
            print(f"--- {log.name}\n{log.read_text()}", file=sys.stderr)
        if not own:
            raise
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print("The page start-without-django works on a fresh copy of its folder.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
