"""The logging setup that the host gives the gate in the ``[logging]`` table.

The table is a dictionary of ``logging.config.dictConfig``, the form of the
``LOGGING`` setting of Django. With no table, the start command keeps its own
setup: level INFO to standard error (``logging.basicConfig``).
"""

import atexit
import copy
import functools
import logging
import logging.config
import signal
import types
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


def _stop_then_end(
    listeners: list[Any], signum: int, frame: types.FrameType | None
) -> None:
    """Stop the listeners, then end the process by the default action of the signal.

    uvicorn puts back the previous SIGTERM handler after its shutdown and sends
    the signal again, and the default action ends the process with no ``atexit``
    call: the lines still in the queue would be lost.
    """
    for listener in listeners:
        listener.stop()
    signal.signal(signum, signal.SIG_DFL)
    signal.raise_signal(signum)


def start_queue_listeners() -> None:
    """Start the listener of each ``QueueHandler`` that the setup made.

    ``dictConfig`` makes the queue and the listener of a ``QueueHandler`` that
    has a ``handlers`` list, and does not start the listener
    (https://docs.python.org/3/library/logging.config.html#configuring-queuehandler-and-queuelistener).
    A queue with no running listener would keep each line and send none. A
    listener with no handler is not started: it would empty the queue and drop
    each line. The listeners are stopped at exit and at SIGTERM, the normal stop
    under a container or a service manager.
    """
    listeners = []
    for name in logging.getHandlerNames():
        listener = getattr(logging.getHandlerByName(name), "listener", None)
        if listener is not None and listener.handlers:
            listener.start()
            atexit.register(listener.stop)
            listeners.append(listener)
    if listeners:
        signal.signal(signal.SIGTERM, functools.partial(_stop_then_end, listeners))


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
