"""Connect receivers to a model and to each proxy of it (#545, #535).

Django sends the save and delete signals with the class of the saved or deleted
object as the sender, and a proxy is its own class. A receiver that listens to
the concrete model only never runs for a save or a delete through a proxy that a
host defines, although the proxy reads and writes the same rows.
"""

from collections.abc import Callable
from typing import Any

from django.apps import apps
from django.db.models.signals import class_prepared


def listen_to_models_of(
    concrete_model: type, connect: Callable[[type], None], uid: str
) -> None:
    """Call ``connect(model)`` for the model and for each proxy of it, now and later.

    A proxy that the host defines after this call (in an admin module or a test
    module) is connected when Django prepares its class. ``connect`` must be
    safe to call twice for one model, as ``Signal.connect()`` with a
    ``dispatch_uid`` is. No receiver listens to every model: a receiver with no
    sender would turn off the fast delete of each model of the host.

    Args:
        concrete_model: The model whose table the receivers watch.
        connect: Connects the receivers to the model that it gets.
        uid: A name of this listener, unique among the callers.
    """

    def _listen_to(sender: type, **kwargs: Any) -> None:
        if sender._meta.concrete_model is concrete_model:
            connect(sender)

    for model in apps.get_models():
        _listen_to(model)
    class_prepared.connect(_listen_to, weak=False, dispatch_uid=uid)
