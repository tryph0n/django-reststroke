"""Template filters that show a text from outside in its visible form."""

from django import template

from reststroke.utils.characters import show_hidden

register = template.Library()


@register.filter
def visible(text: str) -> str:
    """Return the text with each hidden character as a visible escape.

    Use it on an agent name or a user name. It also works in the ``with`` part
    of ``blocktranslate``.
    """
    return show_hidden(str(text))
