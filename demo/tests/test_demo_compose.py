import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KEY_VALUE = "demo-billing-key-not-a-secret"
NEW_SERVICES = ("tools", "gate", "agent", "agent-relances")

pytestmark = pytest.mark.skipif(
    shutil.which("docker") is None, reason="docker is not installed"
)


@pytest.fixture(scope="module")
def config():
    result = subprocess.run(
        [
            "docker",
            "compose",
            "--file",
            "compose.yaml",
            "--project-directory",
            str(ROOT),
            "--env-file",
            ".env.example",
            "config",
            "--format",
            "json",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def networks(config, service):
    return set(config["services"][service].get("networks") or {"default"})


def sharing(config, service):
    return {
        other
        for other in config["services"]
        if other != service and networks(config, other) & networks(config, service)
    }


def test_each_key_goes_only_to_the_services_that_use_it(config):
    holders = {
        secret: {
            name
            for name, service in config["services"].items()
            if any(item["source"] == secret for item in service.get("secrets", []))
        }
        for secret in config["secrets"]
    }

    assert holders == {
        "billing_key": {"gate", "tools"},
        "gate_key": {"gate"},
        "handle_secret": {"gate"},
    }


def test_only_the_gate_and_the_database_share_a_network_with_the_tools(config):
    assert sharing(config, "tools") == {"gate", "db"}


def test_the_agent_shares_a_network_only_with_the_gate(config):
    assert sharing(config, "agent") == {"gate"}


def test_the_reminder_agent_shares_a_network_only_with_the_gate(config):
    assert sharing(config, "agent-relances") == {"gate"}


def test_the_reminder_agent_makes_no_call_at_start(config):
    command = config["services"]["agent-relances"]["command"]

    assert "langgraph_demo" not in command


def test_the_new_networks_are_internal(config):
    for name in ("agent-gate", "relances-gate", "gate-web", "gate-tools", "tools-db"):
        assert config["networks"][name]["internal"] is True


def test_the_tools_publish_no_port_and_each_port_is_local(config):
    for name in NEW_SERVICES:
        assert not config["services"][name].get("ports")
    for name, service in config["services"].items():
        for port in service.get("ports", []):
            assert port["host_ip"] == "127.0.0.1", name


def test_no_environment_holds_the_key_or_the_database_owner_password_for_the_tools(
    config,
):
    owner = "demo-password-change-me"
    for name, service in config["services"].items():
        environment = service.get("environment", {})
        assert KEY_VALUE not in json.dumps(environment), name
        if name in ("tools", "gate", "agent", "agent-relances"):
            assert owner not in json.dumps(environment), name
            assert "POSTGRES_PASSWORD" not in environment, name
            assert "POSTGRES_USER" not in environment, name


def test_the_build_context_leaves_out_the_key_and_the_demo_tests():
    lines = (ROOT / ".dockerignore").read_text().splitlines()

    assert "docker/demo" in lines
    assert "demo/tests" in lines
    assert (ROOT / "docker/demo/billing.key").read_text().strip() == KEY_VALUE
