import asyncio
import logging
import socketserver
import threading
from dataclasses import replace

import pytest
from demo_servers import demo_gate, running_tools
from django.core.management import call_command

pytest.importorskip("langchain_anthropic", reason="run with `--group example`")

import anthropic
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.outputs import ChatResult
from langgraph_demo import __main__ as demo_main
from langgraph_demo import providers
from langgraph_demo.anthropic_provider import ANTHROPIC, classify
from langgraph_demo.models import model_for
from langgraph_demo.profiles import PROFILES, SUPPORT
from langgraph_demo.providers import Cause
from model_helpers import KEY, real_env, status_error


class ProxyHandler(socketserver.StreamRequestHandler):
    def handle(self):
        self.server.lines.append(self.rfile.readline().decode().strip())
        self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")


class ProxyRecorder(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self):
        self.lines = []
        super().__init__(("127.0.0.1", 0), ProxyHandler)


def test_the_model_client_goes_through_the_https_proxy_of_the_environment(
    tmp_path, monkeypatch
):
    with ProxyRecorder() as proxy:
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        port = proxy.server_address[1]
        monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{port}")
        monkeypatch.delenv("NO_PROXY", raising=False)
        monkeypatch.delenv("no_proxy", raising=False)
        model = model_for(PROFILES[SUPPORT], real_env(tmp_path))

        with pytest.raises(anthropic.APIConnectionError) as error:
            model.invoke("bonjour")
        proxy.shutdown()

    assert set(proxy.lines) == {"CONNECT api.anthropic.com:443 HTTP/1.1"}
    assert classify(error.value) is Cause.UNREACHABLE


class FailingModel(BaseChatModel):
    error: Exception

    @property
    def _llm_type(self):
        return "failing"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        raise self.error


def failing_provider(monkeypatch, tmp_path, error):
    for name, value in real_env(tmp_path).items():
        monkeypatch.setenv(name, value)
    failing = replace(ANTHROPIC, build=lambda name, key: FailingModel(error=error))
    monkeypatch.setattr(providers, "registry", lambda: {"anthropic": failing})


def support_options():
    return demo_main.build_parser().parse_args(
        ["--agent", SUPPORT, "--wait-limit", "0.3"]
    )


def test_a_missing_key_file_ends_the_run_with_one_line_and_no_traceback(
    tmp_path, monkeypatch, caplog
):
    monkeypatch.setenv("DEMO_MODEL_PROVIDER", "anthropic")
    monkeypatch.setenv("DEMO_MODEL_KEY_FILE", str(tmp_path / "gone.key"))

    with caplog.at_level(logging.INFO):
        done = asyncio.run(
            demo_main.run_and_log("http://127.0.0.1:1/mcp", support_options())
        )

    assert done is False
    assert [record.getMessage()[:25] for record in caplog.records] == [
        "Clé du modèle introuvable"
    ]
    assert all(record.exc_info is None for record in caplog.records)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    ("error", "start"),
    [
        (status_error(401, f"bad key {KEY}"), "Clé du modèle refusée par Anthropic"),
        (status_error(400, "usage limit"), "Limite de dépense atteinte chez Anthropic"),
        (status_error(500), "Anthropic injoignable"),
    ],
    ids=["key-refused", "spend-limit", "out-of-reach"],
)
def test_a_failed_model_request_ends_the_run_with_one_line_that_holds_no_key(
    live_server, monkeypatch, tmp_path, caplog, error, start
):
    call_command("seed_demo", verbosity=0)
    failing_provider(monkeypatch, tmp_path, error)

    with running_tools(monkeypatch) as tools, caplog.at_level(logging.INFO):
        gate = demo_gate(live_server.url + "/reststroke/", tools)
        done = asyncio.run(demo_main.run_and_log(gate, support_options()))

    assert done is False
    ours = [r for r in caplog.records if r.name == "langgraph_demo.__main__"]
    assert [record.getMessage().split(" :")[0] for record in ours] == [start]
    assert all(record.exc_info is None for record in ours)
    assert KEY not in caplog.text


@pytest.mark.django_db(transaction=True)
def test_an_error_that_is_not_the_providers_still_raises(
    live_server, monkeypatch, tmp_path
):
    call_command("seed_demo", verbosity=0)
    failing_provider(monkeypatch, tmp_path, ValueError("a bug"))

    with running_tools(monkeypatch) as tools:
        gate = demo_gate(live_server.url + "/reststroke/", tools)
        with pytest.raises(ValueError, match="a bug"):
            asyncio.run(demo_main.run_and_log(gate, support_options()))
