"""A test certificate authority and a certificate that it signs, for TLS tests."""

import datetime
import ssl
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


def _name(common_name):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def _certificate(subject, key, issuer, signer, *, authority, host=None):
    now = datetime.datetime.now(datetime.UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(_name(subject))
        .issuer_name(_name(issuer))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(hours=1))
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
        builder = builder.add_extension(
            x509.KeyUsage(False, False, False, False, False, True, True, False, False),
            True,
        )
    if host:
        builder = builder.add_extension(
            x509.SubjectAlternativeName([x509.DNSName(host)]), False
        )
    return builder.sign(signer, hashes.SHA256())


def server_context_and_authority(host, folder: Path):
    """Return a server TLS context for ``host`` and the path of its authority.

    The authority is a PEM file in ``folder``: a client that trusts it (through
    ``SSL_CERT_FILE``) accepts the certificate of the context.
    """
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = _certificate(
        "test authority", ca_key, "test authority", ca_key, authority=True
    )
    key = ec.generate_private_key(ec.SECP256R1())
    leaf = _certificate(host, key, "test authority", ca_key, authority=False, host=host)
    pem = serialization.Encoding.PEM
    authority_path = folder / "authority.pem"
    authority_path.write_bytes(ca.public_bytes(pem))
    chain = folder / "chain.pem"
    chain.write_bytes(
        leaf.public_bytes(pem)
        + key.private_bytes(
            pem,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(chain)
    return context, authority_path
