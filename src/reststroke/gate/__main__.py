import logging
import sys

from reststroke.gate.config import ConfigError, load_config
from reststroke.gate.revisions import RevisionMiddleware
from reststroke.gate.server import build_gate, host_check_options

# Run with -m, this module is "__main__"; the fixed name is the one that the docs list.
logger = logging.getLogger("reststroke.gate.__main__")


def main() -> None:
    """Start the gate with the config file named on the command line."""
    logging.basicConfig(level=logging.INFO)
    if len(sys.argv) != 2:
        sys.exit("usage: python -m reststroke.gate <config.toml>")
    try:
        config = load_config(sys.argv[1])
    except ConfigError as error:
        sys.exit(f"gate not started: {error}")
    logger.info("gate starting on http://%s:%s/mcp", config.host, config.port)
    build_gate(config).run(
        transport="http",
        show_banner=False,
        host=config.host,
        port=config.port,
        **host_check_options(config),
        # The Starlette app of FastMCP reads each middleware as (class, args,
        # kwargs), so the gate needs no import of Starlette.
        middleware=[(RevisionMiddleware, (), {})],
    )


if __name__ == "__main__":
    main()
