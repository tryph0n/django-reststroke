import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
SCRIPT = SCRIPTS / "demo_inspector.sh"

# The fake docker plays the CLI of the Inspector (compose run), the decision of
# bob (compose exec web python -m demo_checks.decide) and seed_demo. Each FAKE_*
# variable changes the answer of one step. It answers a CLI call only with the
# arguments that the script must give (the prefix in CLI), as the real one needs.
# It records the origin reference of the call and refuses a decision that asks
# for another one, as the real lookup would find no call.
FAKE_DOCKER = """#!/usr/bin/env bash
CLI="compose run --rm --no-deps -T inspector --cli --config /etc/inspector/servers.json --server gate --format json"
echo "$*" >> "$FAKE_DIR/log"
case "$*" in
  "compose ps --status running -q inspector") echo inspector-id ;;
  "compose exec -T web python -c "*) echo "${FAKE_LANGUAGE:-fr}" ;;
  "compose exec -T web python manage.py seed_demo"*) ;;
  "compose exec -T web python -m demo_checks.decide"*)
    [ "${FAKE_ACCEPT:-ok}" = ok ] || exit 1
    asked=$(echo "$*" | sed -n 's/.*--origin-reference \\([^ ]*\\).*/\\1/p')
    [ -n "$asked" ] && [ "$asked" = "$(cat "$FAKE_DIR/origin")" ] || exit 1
    ;;
  "$CLI --method tools/list")
    [ "${FAKE_LIST:-ok}" = down ] && exit 4
    [ "${FAKE_LIST:-ok}" = stuck ] && exec sleep 30
    printf '%s\\n' "$FAKE_LIST_PAYLOAD"
    ;;
  "$CLI --method tools/call --tool-name billing_issue_credit_note "*)
    echo "$*" | sed -n 's/.*origin_reference=\\([^ ]*\\).*/\\1/p' > "$FAKE_DIR/origin"
    printf '%s\\n' "$FAKE_CALL_PAYLOAD"
    exit "${FAKE_CALL_EXIT:-5}"
    ;;
  "$CLI --method tools/call --tool-name reststroke-answer "*)
    printf '%s\\n' "$FAKE_ANSWER_PAYLOAD"
    ;;
esac
"""


def tool_list(*names):
    return json.dumps({"result": {"tools": [{"name": name} for name in names]}})


def tool_error(text):
    return json.dumps(
        {"result": {"isError": True, "content": [{"type": "text", "text": text}]}}
    )


def tool_text(text):
    return json.dumps(
        {"result": {"isError": False, "content": [{"type": "text", "text": text}]}}
    )


PENDING = tool_error(json.dumps({"answer": "pending", "handle": "H-1"}))
BOTH = tool_list("billing_issue_credit_note", "reststroke-answer")
DONE = tool_text("Avoir n° 1 créé sur la facture F-2026-001 : 120,00 €.")

HAPPY = {
    "FAKE_LIST_PAYLOAD": BOTH,
    "FAKE_CALL_PAYLOAD": PENDING,
    "FAKE_ANSWER_PAYLOAD": DONE,
}


def run_check(tmp_path, without_jq=False, script=SCRIPT, **changes):
    fake = tmp_path / "fake"
    fake.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(FAKE_DOCKER)
    docker.chmod(0o755)
    path = f"{bin_dir}:{os.environ['PATH']}"
    if without_jq:
        # A PATH that holds only the tools of the script before its first step.
        for tool in ("bash", "dirname", "mktemp", "rm"):
            (bin_dir / tool).symlink_to(shutil.which(tool))
        path = str(bin_dir)
    result = subprocess.run(
        [str(script)],
        env={
            **os.environ,
            "PATH": path,
            "FAKE_DIR": str(fake),
            "INSPECTOR_STEP_LIMIT": "2",
            **HAPPY,
            **changes,
        },
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    log = fake / "log"
    return result, log.read_text().splitlines() if log.exists() else []


def test_the_four_steps_pass_and_the_handle_goes_to_the_answer(tmp_path):
    result, log = run_check(tmp_path)

    assert result.returncode == 0
    assert "Inspector check OK" in result.stdout
    assert any("handle=H-1" in line for line in log)
    assert any("--as bob@acme.example" in line for line in log)


def test_the_english_demo_sends_an_english_reason_and_reads_the_english_answer(
    tmp_path,
):
    result, log = run_check(
        tmp_path,
        FAKE_LANGUAGE="en",
        FAKE_ANSWER_PAYLOAD=tool_text(
            "Credit note no. 1 issued on invoice F-2026-001."
        ),
    )

    assert result.returncode == 0
    assert any("reason=Delivery ten days late." in line for line in log)


def test_the_english_check_fails_on_a_french_answer(tmp_path):
    result, _ = run_check(tmp_path, FAKE_LANGUAGE="en")

    assert result.returncode == 1
    assert 'FAILED at step "reststroke-answer"' in result.stderr


@pytest.mark.parametrize("name", ["demo_inspector.sh", "demo_sign_in.sh"])
def test_a_missing_jq_is_named_before_any_step(tmp_path, name):
    result, log = run_check(tmp_path, without_jq=True, script=SCRIPTS / name)

    assert result.returncode == 1
    assert "jq is not installed" in result.stderr
    assert log == []


@pytest.mark.parametrize(
    ("changes", "step"),
    [
        ({"FAKE_LIST": "down"}, "tools/list"),
        ({"FAKE_LIST": "stuck"}, "tools/list"),
        ({"FAKE_LIST_PAYLOAD": tool_list("reststroke-answer")}, "tools/list"),
        (
            {"FAKE_LIST_PAYLOAD": tool_list("billing_issue_credit_note")},
            "tools/list",
        ),
        ({"FAKE_CALL_EXIT": "4"}, "tools/call"),
        (
            {"FAKE_CALL_PAYLOAD": tool_error(json.dumps({"answer": "no"}))},
            "tools/call",
        ),
        ({"FAKE_ACCEPT": "refused"}, "accept"),
        (
            {"FAKE_ANSWER_PAYLOAD": tool_error('{"answer": "pending"}')},
            "reststroke-answer",
        ),
        ({"FAKE_ANSWER_PAYLOAD": tool_text("autre chose")}, "reststroke-answer"),
    ],
    ids=[
        "gate-not-reached",
        "step-stuck",
        "credit-note-tool-missing-from-list",
        "answer-tool-missing-from-list",
        "other-exit-code",
        "exit-5-with-another-answer",
        "accept-refused",
        "answer-still-pending",
        "answer-not-the-tool-result",
    ],
)
def test_each_failure_names_its_step(tmp_path, changes, step):
    result, _ = run_check(tmp_path, **changes)

    assert result.returncode == 1
    assert f'FAILED at step "{step}"' in result.stderr
    assert "Inspector check OK" not in result.stdout
