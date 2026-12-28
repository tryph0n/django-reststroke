import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from scripted_agent.script import AGENT_KEY, REQUESTER

from reststroke.gate.names import META_PREFIX
from reststroke.gate.server import REQUIRED_FIELDS

ROOT = Path(__file__).resolve().parents[2]
KEY_VALUE = "demo-billing-key-not-a-secret"
NEW_SERVICES = ("tools", "gate", "agent", "agent-reminders", "inspector")

pytestmark = pytest.mark.skipif(
    shutil.which("docker") is None, reason="docker is not installed"
)


def compose_config(*files, env=None):
    result = subprocess.run(
        [
            "docker",
            "compose",
            *[arg for file in files for arg in ("--file", file)],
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
        env=env,
    )
    return result


def config_of(*files, env=None):
    result = compose_config(*files, env=env)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.fixture(scope="module")
def config():
    return config_of("compose.yaml")


@pytest.fixture(scope="module")
def real():
    env = {**os.environ, "ANTHROPIC_KEY_FILE": "/keys/anthropic.key"}
    return config_of("compose.yaml", "compose.real.yaml", env=env)


@pytest.fixture(scope="module")
def signin():
    return config_of("compose.yaml", "compose.signin.yaml")


def networks(config, service):
    return set(config["services"][service].get("networks") or {"default"})


def outside(config):
    """The networks that are not internal, but the default one."""
    return {
        name
        for name, network in config["networks"].items()
        if not network.get("internal") and name != "default"
    }


def members(config, network):
    return {name for name in config["services"] if network in networks(config, name)}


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
    assert sharing(config, "agent-reminders") == {"gate"}


@pytest.mark.parametrize("name", ["agent", "agent-reminders"])
def test_no_agent_makes_a_call_at_start(config, signin, real, name):
    for mode in (config, signin, real):
        assert mode["services"][name]["command"] == ["sleep", "infinity"]


def test_in_the_sign_in_mode_keycloak_and_the_relay_of_the_gate_share_a_network_only_with_the_gate(
    signin,
):
    assert sharing(signin, "keycloak") == {"gate"}
    assert sharing(signin, "gate-relay") == {"gate"}


@pytest.mark.parametrize("name", ["agent", "agent-reminders"])
def test_in_the_sign_in_mode_each_agent_shares_a_network_only_with_the_gate(
    signin, name
):
    assert sharing(signin, name) == {"gate"}


def test_in_the_sign_in_mode_each_network_that_is_not_internal_has_one_service(signin):
    assert outside(signin) == {"idp", "host-relay", "host-inspector"}
    assert members(signin, "idp") == {"keycloak"}
    assert members(signin, "host-relay") == {"gate-relay"}
    assert members(signin, "host-inspector") == {"inspector-relay"}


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
        if name in ("tools", "gate", "agent", "agent-reminders"):
            assert owner not in json.dumps(environment), name
            assert "POSTGRES_PASSWORD" not in environment, name
            assert "POSTGRES_USER" not in environment, name


def test_the_build_context_leaves_out_the_key_and_the_demo_tests():
    lines = (ROOT / ".dockerignore").read_text().splitlines()

    assert "docker/demo" in lines
    assert "demo/tests" in lines
    assert (ROOT / "docker/demo/billing.key").read_text().strip() == KEY_VALUE


def test_the_real_mode_gives_each_agent_a_route_to_the_proxy_alone(real):
    assert sharing(real, "agent") == {"gate", "egress-proxy"}
    assert sharing(real, "agent-reminders") == {"gate", "egress-proxy"}
    assert sharing(real, "egress-proxy") == {"agent", "agent-reminders"}


def test_in_the_real_mode_only_the_proxy_is_on_the_network_that_leaves_docker(real):
    assert outside(real) == {"egress-out", "host-inspector"}
    assert members(real, "egress-out") == {"egress-proxy"}
    assert members(real, "host-inspector") == {"inspector-relay"}


def test_the_proxy_holds_no_secret_and_publishes_no_port(real):
    proxy = real["services"]["egress-proxy"]

    assert not proxy.get("secrets")
    assert not proxy.get("ports")


def test_the_plain_demo_has_no_proxy_and_no_route_out(config):
    assert "egress-proxy" not in config["services"]
    assert outside(config) == {"host-inspector"}
    assert members(config, "host-inspector") == {"inspector-relay"}


def test_only_the_two_langgraph_agents_mount_the_key_of_the_provider(real):
    holders = {
        name
        for name, service in real["services"].items()
        if any(item["source"] == "anthropic_key" for item in service.get("secrets", []))
    }

    assert holders == {"agent", "agent-reminders"}
    assert real["secrets"]["anthropic_key"]["file"] == "/keys/anthropic.key"


@pytest.mark.parametrize("name", ["agent", "agent-reminders"])
def test_the_agents_get_the_provider_by_setting_and_no_key_in_their_environment(
    real, name
):
    assert real["services"][name]["environment"] == {
        "HTTPS_PROXY": "http://egress-proxy:3128",
        "DEMO_MODEL_PROVIDER": "anthropic",
        "DEMO_MODEL": None,
        "DEMO_LANGUAGE": "fr",
    }


def test_the_real_mode_stops_with_an_error_that_names_the_missing_key_file():
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_KEY_FILE"}

    result = compose_config("compose.yaml", "compose.real.yaml", env=env)

    assert result.returncode != 0
    assert "ANTHROPIC_KEY_FILE" in result.stderr


def test_the_sign_in_setting_reaches_the_web_service():
    env = {**os.environ, "DEMO_ALLAUTH_SIGN_IN": "true"}

    on = config_of("compose.yaml", env=env)

    assert on["services"]["web"]["environment"]["DEMO_ALLAUTH_SIGN_IN"] == "true"


def test_the_sign_in_setting_is_off_in_the_example_environment():
    env = {k: v for k, v in os.environ.items() if k != "DEMO_ALLAUTH_SIGN_IN"}

    off = config_of("compose.yaml", env=env)

    assert off["services"]["web"]["environment"]["DEMO_ALLAUTH_SIGN_IN"] == "false"


def test_the_inspector_reaches_only_the_gate_and_its_relay(config):
    assert sharing(config, "inspector") == {"gate", "inspector-relay"}
    for name in networks(config, "inspector"):
        assert config["networks"][name].get("internal"), name


def test_the_relay_of_the_inspector_is_alone_with_it_and_holds_no_secret(config):
    relay = config["services"]["inspector-relay"]

    assert sharing(config, "inspector-relay") == {"inspector"}
    assert not relay.get("secrets")
    assert not relay.get("volumes")
    assert [(p["host_ip"], p["target"]) for p in relay["ports"]] == [
        ("127.0.0.1", 6274)
    ]


def test_no_compose_file_turns_off_the_token_of_the_inspector():
    for file in ROOT.glob("compose*.yaml"):
        assert "DANGEROUSLY_OMIT_AUTH" not in file.read_text(), file.name


def test_the_server_file_of_the_inspector_offers_the_gate_alone_with_the_agent_key():
    servers = json.loads((ROOT / "demo/inspector.mcp.json").read_text())["mcpServers"]

    assert list(servers) == ["gate"]
    gate = servers["gate"]
    assert gate["url"] == "http://gate:8100/mcp"
    assert gate["headers"] == {"Authorization": f"Bearer {AGENT_KEY}"}
    assert set(gate["metadata"]) == {META_PREFIX + name for name in REQUIRED_FIELDS}
    assert gate["metadata"][META_PREFIX + "agent_key"] == AGENT_KEY
    assert gate["metadata"][META_PREFIX + "requester"] == REQUESTER
