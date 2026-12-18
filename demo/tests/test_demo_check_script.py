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
  "compose ps -q egress-proxy") echo proxy-id ;;
  "compose config --services")
    printf 'tools\\nagent\\nagent-relances\\nweb\\n'
    if [ -e "$FAKE_DIR/real" ]; then echo egress-proxy; fi
    ;;
  inspect*IPAddress*proxy-id) printf 'agent-egress 10.1.0.2\\nd_egress-out 10.9.0.2\\n' ;;
  inspect*proxy-id) printf 'agent-egress\\nrelances-egress\\nd_egress-out\\n' ;;
  "inspect --format {{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}} tools-id")
    echo "10.0.0.5 "
    ;;
  inspect*agent-id) cat "$FAKE_DIR/agent_networks" ;;
  inspect*relances-id) cat "$FAKE_DIR/relances_networks" ;;
esac
"""


FAKE_GETENT = """#!/usr/bin/env bash
echo "203.0.113.7 STREAM api.anthropic.com"
"""


def run_check(tmp_path, *, agent, relances, relances_down=False, real=False):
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
    if real:
        (fake / "real").touch()
        getent = bin_dir / "getent"
        getent.write_text(FAKE_GETENT)
        getent.chmod(0o755)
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


def test_the_real_override_checks_the_proxy_and_each_route_to_the_provider(tmp_path):
    result, runs = run_check(
        tmp_path, agent="agent-egress\n", relances="relances-egress\n", real=True
    )

    agent_run = next(run for run in runs if " exec -T agent python" in run)
    assert result.returncode == 0
    for check in (
        "--reach egress-proxy:3128",
        "--no-reach api.anthropic.com:443",
        "--no-reach 203.0.113.7:443",
        "--no-reach 10.9.0.2:3128",
    ):
        assert check in agent_run
    assert "10.1.0.2:3128" not in agent_run
    egress_runs = [run for run in runs if "demo_checks.egress" in run]
    assert len(egress_runs) == 2
    assert "--allow api.anthropic.com:443" in egress_runs[0]
    assert "--deny api.anthropic.com.example.net:443" in egress_runs[0]
    assert "ok no agent is on d_egress-out" in result.stdout


def test_an_agent_on_the_outside_network_of_the_proxy_fails_the_check(tmp_path):
    result, _ = run_check(
        tmp_path,
        agent="agent-egress\nd_egress-out\n",
        relances="relances-egress\n",
        real=True,
    )

    assert result.returncode == 1
    assert "FAIL an agent is on d_egress-out" in result.stdout
