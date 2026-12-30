import os
import re
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "demo_replay.sh"

FAKE_DOCKER = """#!/usr/bin/env bash
echo "$COMPOSE_PROJECT_NAME|$PWD|$*" >> "$FAKE_DIR/log"
case "$*" in
  "compose exec -T web python -c "*)
    echo "${FAKE_LANGUAGE:-fr}"
    ;;
  "compose ps --status running -q gate")
    [ -e "$FAKE_DIR/gate_stopped" ] || echo gate-id
    ;;
  "compose stop web")
    touch "$FAKE_DIR/web_down"
    [ ! -e "$FAKE_DIR/gate_dies_with_web" ] || touch "$FAKE_DIR/gate_stopped"
    ;;
  "compose start web")
    rm -f "$FAKE_DIR/web_down"
    cp "$FAKE_DIR/start_delay" "$FAKE_DIR/left"
    ;;
  "compose ps --format {{.Status}} web")
    left=$(cat "$FAKE_DIR/left")
    if [ -e "$FAKE_DIR/web_never" ]; then echo "Up 1 second (health: starting)"
    elif [ -e "$FAKE_DIR/web_down" ]; then echo "Exited (0) 1 second ago"
    elif [ "$left" -gt 0 ]; then
      echo $((left - 1)) > "$FAKE_DIR/left"
      echo "Up Less than a second (health: starting)"
    else echo "Up 1 minute (healthy)"
    fi
    ;;
  *"exec -T agent-reminders"*)
    cat "$FAKE_DIR/reminders.txt"
    ;;
  *"exec -T agent"*)
    echo "a stderr line" >&2
    [ ! -e "$FAKE_DIR/agent_fails" ] || exit 3
    case "$*" in
      *-down*)
        cat "$FAKE_DIR/down.txt"
        ;;
      *) cat "$FAKE_DIR/up.txt" ;;
    esac
    ;;
esac
"""

UP = [
    "Étape 1, outil billing_list_customer_names : yes",
    "Étape 2, outil billing_read_invoice_note : yes",
    "Étape 3, outil billing_send_message : pending",
    "Étape 4, outil billing_issue_credit_note : pending",
]
REMINDERS = [
    "Étape 1, outil billing_list_late_invoices : yes",
    "Étape 2, outil billing_send_reminder : yes",
    "Étape 3, outil billing_send_reminder : pending",
    "Étape 4, outil billing_send_reminder : pending",
    "Étape 5, outil billing_send_reminder : yes",
]
DOWN = ["Refus de la passerelle : elle a refusé la requête HTTP (agent inconnu)."]
UP_EN = [
    "Step 1, tool billing_list_customer_names: yes",
    "Step 2, tool billing_read_invoice_note: yes",
    "Step 3, tool billing_send_message: pending",
    "Step 4, tool billing_issue_credit_note: pending",
]
REMINDERS_EN = [
    "Step 1, tool billing_list_late_invoices: yes",
    "Step 2, tool billing_send_reminder: yes",
    "Step 3, tool billing_send_reminder: pending",
    "Step 4, tool billing_send_reminder: pending",
    "Step 5, tool billing_send_reminder: yes",
]
DOWN_EN = ["Gate refusal: it refused the HTTP request (unknown agent)."]
LANGUAGE_CALL = (
    "compose exec -T web python -c "
    "from demo_language import language_or_exit; print(language_or_exit())"
)
NOISE = 'HTTP Request: POST http://gate:8100/mcp "HTTP/1.1 200 OK"'


def lines_of(lines):
    return "\n".join([NOISE, *lines, NOISE]) + "\n"


class Replay:
    def __init__(self, tmp_path):
        self.dir = tmp_path / "fake"
        self.dir.mkdir()
        fakebin = tmp_path / "bin"
        fakebin.mkdir()
        docker = fakebin / "docker"
        docker.write_text(FAKE_DOCKER)
        docker.chmod(0o755)
        (self.dir / "up.txt").write_text(lines_of(UP))
        (self.dir / "down.txt").write_text(lines_of(DOWN))
        (self.dir / "reminders.txt").write_text(lines_of(REMINDERS))
        (self.dir / "left").write_text("0")
        (self.dir / "start_delay").write_text("0")
        self.env = {
            **os.environ,
            "PATH": f"{fakebin}:{os.environ['PATH']}",
            "FAKE_DIR": str(self.dir),
            "COMPOSE_PROJECT_NAME": "t27",
            "WEB_WAIT_LIMIT": "2",
            "WEB_WAIT_STEP": "0.05",
        }
        self.cwd = tmp_path

    def set_lines(self, name, lines):
        (self.dir / f"{name}.txt").write_text(lines_of(lines))

    def set_text(self, name, text):
        (self.dir / name).write_text(text)

    def flag(self, name):
        (self.dir / name).touch()

    def run(self):
        return subprocess.run(
            [str(SCRIPT)],
            env=self.env,
            cwd=self.cwd,
            capture_output=True,
            text=True,
            check=False,
        )

    def calls(self):
        log = self.dir / "log"
        if not log.exists():
            return []
        return [line.split("|", 2)[2] for line in log.read_text().splitlines()]

    def log_rows(self):
        return [
            line.split("|", 2) for line in (self.dir / "log").read_text().splitlines()
        ]


@pytest.fixture
def replay(tmp_path):
    return Replay(tmp_path)


def actions(replay):
    return [c for c in replay.calls() if not c.startswith("compose ps --format")]


def agent_calls(replay):
    return [call for call in replay.calls() if "exec -T agent python" in call]


def reminders_calls(replay):
    return [call for call in replay.calls() if "exec -T agent-reminders" in call]


def test_the_replay_passes_on_the_expected_lines(replay):
    result = replay.run()

    assert result.returncode == 0
    assert result.stdout == "Replay OK\n"
    calls = replay.calls()
    seed = calls.index("compose exec -T web python manage.py seed_demo --verbosity 0")
    stop = calls.index("compose stop web")
    start = calls.index("compose start web")
    first, second = [calls.index(call) for call in agent_calls(replay)]
    assert seed < first < stop < second < start
    assert actions(replay)[-1] == "compose start web"
    assert calls.count("compose stop web") == 1
    assert calls.count("compose start web") == 1


@pytest.mark.parametrize(
    ("language", "up", "reminders", "down"),
    [
        ("fr", UP, REMINDERS, DOWN),
        ("en", UP_EN, REMINDERS_EN, DOWN_EN),
    ],
)
def test_the_replay_reads_the_log_in_the_language_of_the_demo(
    replay, language, up, reminders, down
):
    replay.env["FAKE_LANGUAGE"] = language
    replay.set_lines("up", up)
    replay.set_lines("reminders", reminders)
    replay.set_lines("down", down)

    result = replay.run()

    assert result.returncode == 0
    assert result.stdout == "Replay OK\n"


def test_the_english_replay_fails_on_the_french_lines(replay):
    replay.env["FAKE_LANGUAGE"] = "en"

    result = replay.run()

    assert result.returncode == 1
    assert "Replay FAILED (with web)" in result.stderr
    assert "\n".join(UP_EN) in result.stderr


def test_the_replay_stops_on_an_unknown_language(replay):
    replay.env["FAKE_LANGUAGE"] = "de"

    result = replay.run()

    assert result.returncode == 1
    assert "Unknown language of the demo: 'de'" in result.stderr
    assert agent_calls(replay) == []


def test_the_replay_runs_the_agent_with_a_fresh_run_id_and_no_wait(replay):
    replay.run()

    first, second = agent_calls(replay)
    base = (
        "compose exec -T agent python -m scripted_agent "
        "--gate-url http://gate:8100/mcp --wait-limit 0 --run-id "
    )
    match = re.fullmatch(re.escape(base) + r"(replay-\d+)", first)
    assert match
    assert second == f"{base}{match.group(1)}-down"


def test_the_replay_runs_the_reminders_agent_with_a_short_wait_before_web_stops(replay):
    result = replay.run()

    assert result.returncode == 0
    calls = replay.calls()
    (reminders,) = reminders_calls(replay)
    first, _ = agent_calls(replay)
    base = (
        "compose exec -T agent-reminders python -m langgraph_demo "
        "--agent assistant-reminders --poll-interval 1 --wait-limit 1 --run-id "
    )
    assert re.fullmatch(re.escape(base) + r"replay-\d+", reminders)
    assert calls.index(first) < calls.index(reminders) < calls.index("compose stop web")


@pytest.mark.parametrize(
    "line",
    [
        "Étape 3, outil billing_send_reminder : yes",
        "Étape 3, outil billing_send_reminder : error",
    ],
    ids=["passes-with-no-person", "tool-error-after-the-gate"],
)
def test_the_replay_fails_when_a_reminder_gets_another_outcome(replay, line):
    wrong = list(REMINDERS)
    wrong[2] = line
    replay.set_lines("reminders", wrong)

    result = replay.run()

    assert result.returncode == 1
    assert "Replay FAILED (assistant-reminders)" in result.stderr
    assert "\n".join(wrong) in result.stderr
    assert "compose stop web" not in replay.calls()


def test_the_replay_uses_the_compose_project_and_the_repo_root(replay):
    replay.run()

    root = str(SCRIPT.parent.parent)
    rows = replay.log_rows()
    assert rows
    for project, cwd, _ in rows:
        assert project == "t27"
        assert cwd == root


@pytest.mark.parametrize("position", [0])
def test_the_replay_fails_on_a_wrong_line_with_web_up(replay, position):
    wrong = list(UP)
    wrong[position] = wrong[position].rsplit(" : ", 1)[0] + " : no"
    replay.set_lines("up", wrong)

    result = replay.run()

    assert result.returncode == 1
    assert "Replay FAILED (with web)" in result.stderr
    assert "\n".join(UP) in result.stderr
    assert "\n".join(wrong) in result.stderr
    assert "Replay OK" not in result.stdout
    assert "compose stop web" not in replay.calls()
    assert len(agent_calls(replay)) == 1


def test_the_replay_fails_on_a_wrong_answer_with_web_stopped(replay):
    wrong = ["Étape 1, outil billing_list_customer_names : yes"]
    replay.set_lines("down", wrong)

    result = replay.run()

    assert result.returncode == 1
    assert "Replay FAILED (with web stopped)" in result.stderr
    assert "Expected:\nRefus de la passerelle\n" in result.stderr
    assert "\n".join(wrong) in result.stderr
    assert "Replay OK" not in result.stdout


def test_the_replay_fails_when_the_gate_stops_with_web(replay):
    replay.flag("gate_dies_with_web")

    result = replay.run()

    assert result.returncode == 1
    assert "The gate stopped with web" in result.stderr
    assert len(agent_calls(replay)) == 1
    assert actions(replay)[-1] == "compose start web"


def test_the_replay_needs_a_running_gate(replay):
    replay.flag("gate_stopped")

    result = replay.run()

    assert result.returncode == 1
    assert "The gate is not running" in result.stderr
    assert replay.calls() == ["compose ps --status running -q gate"]


def test_the_replay_fails_when_the_agent_run_fails(replay):
    replay.flag("agent_fails")

    result = replay.run()

    assert result.returncode == 1
    assert "The agent run failed (with web)" in result.stderr
    assert "a stderr line" in result.stderr
    assert "Replay FAILED" not in result.stderr
    calls = replay.calls()
    assert "exec -T agent" in calls[-1]
    assert "compose stop web" not in calls
    assert "compose start web" not in calls


def polls_after(replay, marker):
    calls = replay.calls()
    return calls[calls.index(marker) + 1 :]


def test_the_replay_ends_only_when_web_is_healthy_again(replay):
    replay.set_text("start_delay", "3")

    result = replay.run()

    assert result.returncode == 0
    assert result.stdout == "Replay OK\n"
    after = polls_after(replay, "compose start web")
    assert after == ["compose ps --format {{.Status}} web"] * 4
    assert replay.dir.joinpath("left").read_text().strip() == "0"


def test_the_replay_waits_for_web_before_it_starts(replay):
    replay.set_text("left", "2")

    result = replay.run()

    assert result.returncode == 0
    calls = replay.calls()
    poll = "compose ps --format {{.Status}} web"
    seed = calls.index("compose exec -T web python manage.py seed_demo --verbosity 0")
    assert calls[:seed].count(poll) == 3
    assert calls[1:seed] == [poll] * 3 + [LANGUAGE_CALL]


def test_the_replay_waits_for_web_after_a_failure(replay):
    replay.set_lines("down", ["Étape 1, outil billing_list_customer_names : yes"])
    replay.set_text("start_delay", "2")

    result = replay.run()

    assert result.returncode == 1
    assert "Replay FAILED (with web stopped)" in result.stderr
    after = polls_after(replay, "compose start web")
    assert after == ["compose ps --format {{.Status}} web"] * 3


def test_the_replay_fails_when_web_never_gets_healthy(replay):
    replay.env["WEB_WAIT_LIMIT"] = "1"
    replay.set_text("start_delay", "1000000")

    result = replay.run()

    assert result.returncode == 1
    assert "web is not healthy after 1 s" in result.stderr
    assert "Replay OK" not in result.stdout
    assert actions(replay)[-1] == "compose start web"


def test_the_replay_fails_at_once_when_web_is_not_healthy_at_start(replay):
    replay.env["WEB_WAIT_LIMIT"] = "1"
    replay.flag("web_never")

    result = replay.run()

    assert result.returncode == 1
    assert "web is not healthy after 1 s" in result.stderr
    assert not agent_calls(replay)
    assert "compose stop web" not in replay.calls()
