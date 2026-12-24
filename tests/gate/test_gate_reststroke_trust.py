import asyncio
import ipaddress
import logging
import ssl
import subprocess
from datetime import UTC, datetime, timedelta

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from gate_helpers import YES, logged_fields
from gate_keys import GATE_KEY, HANDLE_SECRET
from gate_servers import StubReststroke, closed_port

from reststroke.gate import client
from reststroke.gate.client import send_call
from reststroke.gate.config import GateConfig
from reststroke.utils.log_fields import Event

PEM = serialization.Encoding.PEM
BODY = {"requester": "requester"}


def _name(common_name):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def _certificate(subject, issuer, key, signer, *, authority, address=None):
    now = datetime.now(UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(hours=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.BasicConstraints(ca=authority, path_length=None), True)
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(signer.public_key()),
            False,
        )
    )
    if authority:
        usage = x509.KeyUsage(
            digital_signature=False,
            content_commitment=False,
            key_encipherment=False,
            data_encipherment=False,
            key_agreement=False,
            key_cert_sign=True,
            crl_sign=True,
            encipher_only=False,
            decipher_only=False,
        )
        builder = builder.add_extension(usage, True)
    if address:
        names = [x509.IPAddress(ipaddress.ip_address(address))]
        builder = builder.add_extension(x509.SubjectAlternativeName(names), False)
    return builder.sign(signer, hashes.SHA256())


def _authority_and_server(directory):
    """Write an authority and a server certificate that it signs for 127.0.0.1."""
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = _certificate(_name("ca"), _name("ca"), ca_key, ca_key, authority=True)
    key = ec.generate_private_key(ec.SECP256R1())
    server = _certificate(
        _name("server"), ca.subject, key, ca_key, authority=False, address="127.0.0.1"
    )
    ca_file = directory / "ca.pem"
    ca_file.write_bytes(ca.public_bytes(PEM))
    chain = directory / "server.pem"
    chain.write_bytes(
        server.public_bytes(PEM)
        + key.private_bytes(
            PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return ca_file, chain


@pytest.fixture
def https_stub(tmp_path):
    """Return a stub of reststroke over HTTPS, with the file of its authority."""
    ca_file, chain = _authority_and_server(tmp_path)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(chain)
    with StubReststroke() as stub:
        stub.server.socket = context.wrap_socket(stub.server.socket, server_side=True)
        stub.url = stub.url.replace("http://", "https://")
        stub.set_route("POST", "/calls/", 201, YES)
        stub.ca_file = ca_file
        yield stub


@pytest.fixture(autouse=True)
def clean_trust(monkeypatch):
    """Start each test with no variable of trust and no proxy, and no cached trust."""
    for name in (
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ):
        monkeypatch.delenv(name, raising=False)
    client._trust.cache_clear()


def _send(stub):
    config = GateConfig(
        reststroke_url=stub.url,
        reststroke_key=GATE_KEY,
        handle_secret=HANDLE_SECRET,
        time_limit=5.0,
        servers=(),
    )
    return asyncio.run(send_call(config, BODY))


def _error_types(caplog):
    return [
        fields["reststroke_error_type"]
        for fields in logged_fields(caplog, Event.NO_USABLE_ANSWER)
    ]


def test_the_authority_of_ssl_cert_file_lets_the_call_reach_reststroke(
    https_stub, monkeypatch
):
    monkeypatch.setenv("SSL_CERT_FILE", str(https_stub.ca_file))

    answer = _send(https_stub)

    assert answer.answer == "yes"
    assert len(https_stub.requests) == 1


def test_without_the_variable_the_call_is_refused_and_the_log_names_the_error(
    https_stub, caplog
):
    with caplog.at_level(logging.WARNING):
        answer = _send(https_stub)

    assert (answer.answer, answer.error) == ("no", "no_answer")
    assert https_stub.requests == []
    assert _error_types(caplog) == ["ConnectError"]


def test_the_trust_follows_the_variable_when_it_is_set_then_removed(
    https_stub, monkeypatch
):
    monkeypatch.setenv("SSL_CERT_FILE", str(https_stub.ca_file))
    assert _send(https_stub).answer == "yes"

    monkeypatch.delenv("SSL_CERT_FILE")

    assert _send(https_stub).answer == "no"
    assert len(https_stub.requests) == 1


def test_the_authority_of_ssl_cert_dir_lets_the_call_reach_reststroke(
    https_stub, tmp_path, monkeypatch
):
    directory = tmp_path / "authorities"
    directory.mkdir()
    # A folder of authorities names each file by the hash of its subject.
    digest = subprocess.run(
        ["openssl", "x509", "-hash", "-noout", "-in", https_stub.ca_file],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    (directory / f"{digest}.0").write_bytes(https_stub.ca_file.read_bytes())
    monkeypatch.setenv("SSL_CERT_DIR", str(directory))

    assert _send(https_stub).answer == "yes"


def test_a_missing_file_refuses_the_call_and_reaches_nothing(
    https_stub, tmp_path, monkeypatch, caplog
):
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "missing.pem"))

    with caplog.at_level(logging.WARNING):
        answer = _send(https_stub)

    assert (answer.answer, answer.error) == ("no", "no_answer")
    assert https_stub.requests == []
    assert _error_types(caplog) == ["FileNotFoundError"]


def test_a_file_that_appears_after_a_refusal_is_used_by_the_next_call(
    https_stub, tmp_path, monkeypatch
):
    path = tmp_path / "late.pem"
    monkeypatch.setenv("SSL_CERT_FILE", str(path))
    assert _send(https_stub).answer == "no"

    path.write_bytes(https_stub.ca_file.read_bytes())

    assert _send(https_stub).answer == "yes"


@pytest.mark.parametrize("name", ["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"])
def test_the_proxies_of_the_environment_stay_off(https_stub, monkeypatch, name):
    monkeypatch.setenv("SSL_CERT_FILE", str(https_stub.ca_file))
    monkeypatch.setenv(name, f"http://127.0.0.1:{closed_port()}")

    assert _send(https_stub).answer == "yes"
