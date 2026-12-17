import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "demo_check.sh"

FAKE_DOCKER = """#!/usr/bin/env bash
echo "$*" >> "$FAKE_DIR/log"
case "$*" in
  "compose ps -q tools") echo tools-id ;;
  "compose ps -q agent") echo agent-id ;;
  "compose ps -q agent-relances") [ -e "$FAKE_DIR/relances_down" ] || echo relances-id ;;
  "compose config --services") printf 'tools\\nagent\\nagent-relances\\nweb\\n' ;;
  "inspect --format {{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}} tools-id")
    echo "10.0.0.5 "
    ;;
  inspect*agent-id) cat "$FAKE_DIR/agent_networks" ;;
  inspect*relances-id) cat "$FAKE_DIR/relances_networks" ;;
esac
"""


def run_check(tmp_path, *, agent, relances, relances_down=False):
    fake = tmp_path / "fake"
    fake.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(FAKE_DOCKER)
    docker.chmod(0o755)
    (fake / "agent_networks").write_text(agent)
    (fake / "relances_networks").write_text(relances)
    if relances_down:
        (fake / "relances_down").touch()
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "FAKE_DIR": str(fake),
    }
    result = subprocess.run(
        [str(SCRIPT)],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    calls = (fake / "log").read_text().splitlines()
    return result, [call for call in calls if " exec -T " in f" {call} "]


def test_the_script_stops_when_a_service_of_the_network_comparison_is_not_running(
    tmp_path,
):
    result, runs = run_check(
        tmp_path, agent="demo_agent\n", relances="demo_relances\n", relances_down=True
    )

    assert result.returncode == 1
    assert "The agent-relances service is not running" in result.stderr
    assert "ok the agents share no network" not in result.stdout
    assert not [run for run in runs if " web " in run or " gate " in run]


@pytest.mark.parametrize(
    ("relances", "returncode", "line"),
    [
        ("demo_relances\n", 0, "ok the agents share no network"),
        (
            "demo_relances\ndemo_agent\n",
            1,
            "FAIL the agents share a network: demo_agent",
        ),
    ],
    ids=["apart", "shared"],
)
def test_the_script_compares_the_networks_of_the_two_agents(
    tmp_path, relances, returncode, line
):
    result, _ = run_check(tmp_path, agent="demo_agent\n", relances=relances)

    assert result.returncode == returncode
    assert line in result.stdout
