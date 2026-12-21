"""The logging setup that the host gives the gate in the ``[logging]`` table.

The table is a dictionary of ``logging.config.dictConfig``, the form of the
``LOGGING`` setting of Django. With no table, the start command keeps its own
setup: level INFO to standard error (``logging.basicConfig``).
"""

import atexit
import copy
import logging
import logging.config
from typing import Any

from reststroke.gate.config import ConfigError, GateConfig

# FastMCP gives the logger "fastmcp" its own handler at import and stops it from
# passing lines to the root logger.
FASTMCP_LOGGER = "fastmcp"


def apply_logging_setup(setup: dict[str, Any]) -> None:
    """Replace the start setup of the gate with the setup of the host.

    The loggers of the gate exist from the import of their modules, so
    ``disable_existing_loggers`` is False unless the setup gives it: the
    default of ``dictConfig`` is True and would turn them off. The handler of
    the start command and the one that FastMCP set at import are removed first,
    so that the lines go where the setup sends them and nowhere else.

    Args:
        setup: A dictionary of ``logging.config.dictConfig``.

    Raises:
        ConfigError: The setup cannot be applied. The message holds the error of
            the logging module and never a key of the gate.
    """
    root = logging.getLogger()
    for handler in root.handlers[:]:
        root.removeHandler(handler)
    root.setLevel(logging.WARNING)
    fastmcp = logging.getLogger(FASTMCP_LOGGER)
    for handler in fastmcp.handlers[:]:
        fastmcp.removeHandler(handler)
    fastmcp.propagate = True
    fastmcp.setLevel(logging.NOTSET)
    try:
        logging.config.dictConfig(
            {"disable_existing_loggers": False, **copy.deepcopy(setup)}
        )
    except Exception as error:  # noqa: BLE001 - a setup can name any class.
        detail = f"{error}: {error.__cause__}" if error.__cause__ else str(error)
        raise ConfigError(f"logging: {detail}") from None
    start_queue_listeners()


def start_queue_listeners() -> None:
    """Start the listener of each ``QueueHandler`` that the setup made.

    ``dictConfig`` makes the queue and the listener of a ``QueueHandler`` that
    has a ``handlers`` list, and does not start the listener
    (https://docs.python.org/3/library/logging.config.html#configuring-queuehandler-and-queuelistener).
    A queue with no running listener would keep each line and send none.
    """
    for name in logging.getHandlerNames():
        listener = getattr(logging.getHandlerByName(name), "listener", None)
        if listener is not None:
            listener.start()
            atexit.register(listener.stop)


def server_logging_options(config: GateConfig) -> dict[str, Any]:
    """Return the keyword arguments of FastMCP that keep uvicorn from its own setup.

    uvicorn applies its own logging config when the gate creates its server,
    after the setup of the host, and gives ``uvicorn`` and ``uvicorn.access``
    handlers that stop their lines from reaching the root logger. With
    ``log_config`` None it applies none, and these loggers pass their lines to
    the setup of the host. With no setup, uvicorn keeps its own as today.
    """
    if config.logging is None:
        return {}
    return {"uvicorn_config": {"log_config": None}}
