import argparse
import logging
import sys

from cryptography.exceptions import UnsupportedAlgorithm

from reststroke.gate.agent_key import http_middleware
from reststroke.gate.config import ConfigError, load_config, log_plain_http
from reststroke.gate.handle import check_cipher
from reststroke.gate.log_setup import apply_logging_setup, server_logging_options
from reststroke.gate.server import build_gate, host_check_options
from reststroke.utils.log_fields import (
    Event,
    log_fields,
)

# Run with -m, this module is "__main__"; the fixed name is the one that the docs list.
logger = logging.getLogger("reststroke.gate.__main__")


def main() -> None:
    """Start the gate with the config file named on the command line."""
    parser = argparse.ArgumentParser(
        prog="python -m reststroke.gate",
        description="Start the gate with a config file.",
    )
    parser.add_argument("config", help="the config file of the gate (TOML)")
    config_path = parser.parse_args().config
    logging.basicConfig(level=logging.INFO)
    try:
        check_cipher()
    except UnsupportedAlgorithm:
        sys.exit("gate not started: the installed OpenSSL has no AES-GCM-SIV")
    try:
        config = load_config(config_path)
        if config.logging is not None:
            apply_logging_setup(config.logging)
    except ConfigError as error:
        sys.exit(f"gate not started: {error}")
    if config.sign_in is not None:
        log_plain_http(config.sign_in)
    mode = "key mode" if config.sign_in is None else "sign-in mode"
    logger.info(
        "gate starting on http://%s:%s/mcp in %s",
        config.host,
        config.port,
        mode,
        extra=log_fields(
            Event.GATE_STARTING,
            host=config.host,
            port=config.port,
            mode="key" if config.sign_in is None else "sign_in",
        ),
    )
    build_gate(config).run(
        transport="http",
        show_banner=False,
        host=config.host,
        port=config.port,
        **host_check_options(config),
        **server_logging_options(config),
        middleware=http_middleware(config),
    )


if __name__ == "__main__":
    main()
