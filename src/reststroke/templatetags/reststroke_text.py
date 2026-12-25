"""Template filters and tags that give a text to the pages."""

from django import template

from reststroke.pages.decision_view import approval_lines
from reststroke.sign_in_ways import sign_out_url
from reststroke.utils.characters import show_hidden

register = template.Library()
register.simple_tag(approval_lines)


@register.simple_tag(takes_context=True, name="sign_out_url")
def sign_out_url_of_page(context: template.Context) -> str | None:
    """Return the URL of the form "Sign out" of the header, or None.

    See ``sign_out_url()``. A page rendered with no request gets None.
    """
    return sign_out_url(getattr(context, "request", None))


@register.filter
def visible(text: str) -> str:
    """Return the text with each hidden character as a visible escape.

    Use it on an agent name or a user name. It also works in the ``with`` part
    of ``blocktranslate``.
    """
    return show_hidden(str(text))
