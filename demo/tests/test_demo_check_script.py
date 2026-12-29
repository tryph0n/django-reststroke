import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "demo_check.sh"

FAKE_DOCKER = """#!/usr/bin/env bash
printf "%s\n" "${*//$'\n'/ }" >> "$FAKE_DIR/log"
case "$*" in
  "compose ps -q tools") echo tools-id ;;
  "compose ps -q agent") echo agent-id ;;
  "compose ps -q agent-reminders") [ -e "$FAKE_DIR/reminders_down" ] || echo reminders-id ;;
  "compose ps -q egress-proxy") echo proxy-id ;;
  "compose ps -q keycloak") echo keycloak-id ;;
  "compose ps -q gate-relay") echo gate-relay-id ;;
  inspect*IPAddress*keycloak-id) echo "10.0.1.5 " ;;
  inspect*IPAddress*gate-relay-id) echo "10.0.2.5 " ;;
  "compose config --services")
    printf 'tools\\nagent\\nagent-reminders\\nweb\\n'
    if [ -e "$FAKE_DIR/signin" ]; then printf 'keycloak\\ngate-relay\\n'; fi
    if [ -e "$FAKE_DIR/real" ]; then echo egress-proxy; fi
    ;;
  "compose exec -T egress-proxy python"*) cat "$FAKE_DIR/targets" ;;
  "compose exec -T "*demo_checks.egress*)
    if [ -e "$FAKE_DIR/egress_fails" ]; then exit 1; fi
    ;;
  "compose exec -T inspector node"*)
    if [ -e "$FAKE_DIR/inspector_fails" ]; then exit 1; fi
    ;;
  "compose exec -T inspector-relay nc"*)
    case "$(cat "$FAKE_DIR/relay")" in
      reaches_all) exit 0 ;;
      cannot_run) exit 127 ;;
    esac
    case "$*" in *" inspector 6274") exit 0 ;; esac
    exit 1
    ;;
  inspect*IPAddress*proxy-id) printf 'agent-egress 10.1.0.2\\nd_egress-out 10.9.0.2\\n' ;;
  inspect*proxy-id) cat "$FAKE_DIR/proxy_networks" ;;
  "inspect --format {{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}} tools-id")
    echo "10.0.0.5 "
    ;;
  inspect*agent-id) cat "$FAKE_DIR/agent_networks" ;;
  inspect*reminders-id) cat "$FAKE_DIR/reminders_networks" ;;
esac
"""


FAKE_GETENT = """#!/usr/bin/env bash
case "$2" in
  api.anthropic.com) echo "203.0.113.7 STREAM $2" ;;
  *) echo "203.0.113.9 STREAM $2" ;;
esac
"""

PROXY_NETWORKS = "agent-egress\nreminders-egress\nd_egress-out\n"


def run_check(
    tmp_path,
    *,
    agent,
    reminders,
    reminders_down=False,
    real=False,
    targets="api.anthropic.com:443\n",
    proxy_networks=PROXY_NETWORKS,
    egress_fails=False,
    inspector_fails=False,
    relay="reaches_only_the_inspector",
    signin=False,
):
    fake = tmp_path / "fake"
    fake.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(FAKE_DOCKER)
    docker.chmod(0o755)
    (fake / "agent_networks").write_text(agent)
    (fake / "reminders_networks").write_text(reminders)
    if reminders_down:
        (fake / "reminders_down").touch()
    (fake / "targets").write_text(targets)
    (fake / "proxy_networks").write_text(proxy_networks)
    if egress_fails:
        (fake / "egress_fails").touch()
    if inspector_fails:
        (fake / "inspector_fails").touch()
    (fake / "relay").write_text(relay)
    if signin:
        (fake / "signin").touch()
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
        tmp_path,
        agent="demo_agent\n",
        reminders="demo_reminders\n",
        reminders_down=True,
    )

    assert result.returncode == 1
    assert "The agent-reminders service is not running" in result.stderr
    assert "ok the agents share no network" not in result.stdout
    assert not [run for run in runs if " web " in run or " gate " in run]


@pytest.mark.parametrize(
    ("reminders", "returncode", "line"),
    [
        ("demo_reminders\n", 0, "ok the agents share no network"),
        (
            "demo_reminders\ndemo_agent\n",
            1,
            "FAIL the agents share a network: demo_agent",
        ),
    ],
    ids=["apart", "shared"],
)
def test_the_script_compares_the_networks_of_the_two_agents(
    tmp_path, reminders, returncode, line
):
    result, _ = run_check(tmp_path, agent="demo_agent\n", reminders=reminders)

    assert result.returncode == returncode
    assert line in result.stdout


def test_the_real_override_checks_the_proxy_and_each_route_to_the_provider(tmp_path):
    result, runs = run_check(
        tmp_path,
        agent="agent-egress\n",
        reminders="reminders-egress\n",
        real=True,
        targets="api.anthropic.com:443\napi.example.org:8443\n",
    )

    agent_run = next(run for run in runs if " exec -T agent python" in run)
    assert result.returncode == 0
    for check in (
        "--reach egress-proxy:3128",
        "--no-reach api.anthropic.com:443",
        "--no-reach 203.0.113.7:443",
        "--no-reach 10.9.0.2:3128",
        "--no-reach api.example.org:8443",
        "--no-reach 203.0.113.9:8443",
    ):
        assert check in agent_run
    assert "10.1.0.2:3128" not in agent_run
    egress_runs = [run for run in runs if "demo_checks.egress" in run]
    assert len(egress_runs) == 2
    assert "--allow api.anthropic.com:443" in egress_runs[0]
    assert "--deny api.anthropic.com.example.net:443" in egress_runs[0]
    assert all("--handshake api.anthropic.com:443" in run for run in egress_runs)
    assert "--allow api.example.org:8443" in egress_runs[0]
    assert "--deny api.example.org:80" in egress_runs[0]
    assert "ok no agent is on d_egress-out" in result.stdout


def test_an_agent_on_the_outside_network_of_the_proxy_fails_the_check(tmp_path):
    result, _ = run_check(
        tmp_path,
        agent="agent-egress\nd_egress-out\n",
        reminders="reminders-egress\n",
        real=True,
    )

    assert result.returncode == 1
    assert "FAIL an agent is on d_egress-out" in result.stdout


@pytest.mark.parametrize(
    ("options", "line"),
    [
        (
            {"targets": "api.example.org:8443\n"},
            "FAIL the allow list of the proxy lacks api.anthropic.com:443",
        ),
        (
            {"proxy_networks": "agent-egress\nreminders-egress\n"},
            "FAIL the proxy is on no egress-out network",
        ),
        ({"egress_fails": True}, None),
    ],
    ids=["entry-removed", "proxy-without-outside-network", "egress-check-fails"],
)
def test_the_real_override_fails_on_a_removed_entry_a_missing_network_or_a_failed_run(
    tmp_path, options, line
):
    result, _ = run_check(
        tmp_path,
        agent="agent-egress\n",
        reminders="reminders-egress\n",
        real=True,
        **options,
    )

    assert result.returncode == 1
    if line:
        assert line in result.stdout


def test_the_real_override_lets_only_the_agents_read_the_key_of_the_provider(tmp_path):
    result, runs = run_check(
        tmp_path, agent="agent-egress\n", reminders="reminders-egress\n", real=True
    )

    key = "/run/secrets/anthropic_key"
    readers = {
        service
        for service in ("agent", "agent-reminders")
        if any(
            f"exec -T {service} python" in run and f"--file {key}" in run
            for run in runs
        )
    }
    blind = {
        service
        for service in ("web", "scheduler", "gate", "tools", "egress-proxy")
        if any(
            f"exec -T {service} python" in run and f"--no-file {key}" in run
            for run in runs
        )
    }
    assert result.returncode == 0
    assert readers == {"agent", "agent-reminders"}
    assert blind == {"web", "scheduler", "gate", "tools", "egress-proxy"}


def test_the_plain_demo_expects_no_agent_to_read_the_key_of_the_provider(tmp_path):
    _, runs = run_check(tmp_path, agent="agent\n", reminders="reminders\n")

    assert not any("--file /run/secrets/anthropic_key" in run for run in runs)


PLAIN_NO_REACH = ["tools:9001", "10.0.0.5:9001", "web:8000", "db:5432"]
SIGNIN_NO_REACH = [*PLAIN_NO_REACH, "keycloak:8080", "gate-relay:8100"] + [
    "10.0.1.5:8080",
    "10.0.2.5:8100",
]


@pytest.mark.parametrize(
    ("signin", "no_reach"),
    [(False, PLAIN_NO_REACH), (True, SIGNIN_NO_REACH)],
    ids=["plain", "sign-in"],
)
def test_the_inspector_is_checked_for_the_gate_and_for_none_of_the_others(
    tmp_path, signin, no_reach
):
    result, runs = run_check(
        tmp_path, agent="agent\n", reminders="reminders\n", signin=signin
    )

    inspector_run = next(run for run in runs if " exec -T inspector node" in run)
    options = inspector_run.split(" -- ")[1].split()
    assert result.returncode == 0
    assert options == [
        "--reach",
        "gate:8100",
        *[part for target in no_reach for part in ("--no-reach", target)],
    ]


@pytest.mark.parametrize(
    ("signin", "no_reach"),
    [(False, PLAIN_NO_REACH), (True, SIGNIN_NO_REACH)],
    ids=["plain", "sign-in"],
)
def test_the_relay_of_the_inspector_is_checked_for_the_inspector_and_for_none_of_the_others(
    tmp_path, signin, no_reach
):
    result, runs = run_check(
        tmp_path, agent="agent\n", reminders="reminders\n", signin=signin
    )

    relay_runs = {
        run.split(" exec -T inspector-relay nc -z -w 2 ")[1]
        for run in runs
        if " exec -T inspector-relay nc" in run
    }
    assert result.returncode == 0
    assert relay_runs == {
        "inspector 6274",
        "gate 8100",
        *[target.replace(":", " ") for target in no_reach],
    }
    assert "ok reaches inspector:6274" in result.stdout
    assert "ok does not reach gate:8100" in result.stdout


@pytest.mark.parametrize(
    ("options", "line"),
    [
        ({"inspector_fails": True}, None),
        ({"relay": "reaches_all"}, "FAIL does not reach gate:8100"),
        ({"relay": "cannot_run"}, "FAIL cannot check gate:8100 (status 127)"),
    ],
    ids=["inspector-check-fails", "relay-reaches-the-gate", "relay-check-cannot-run"],
)
def test_a_failed_or_impossible_check_of_the_inspector_or_its_relay_fails_the_script(
    tmp_path, options, line
):
    result, _ = run_check(tmp_path, agent="agent\n", reminders="reminders\n", **options)

    assert result.returncode == 1
    if line:
        assert line in result.stdout
