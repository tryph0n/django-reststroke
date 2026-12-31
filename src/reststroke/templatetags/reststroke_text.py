"""Template filters and tags that give a text to the pages."""

from django import template
from django.utils.html import format_html, format_html_join

from reststroke.pages.decision_view import approval_lines
from reststroke.pages.long_values import reminder_text
from reststroke.pages.text_parts import Part
from reststroke.sign_in_ways import sign_out_url
from reststroke.utils.characters import SHOWN_ESCAPE, show_hidden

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


@register.filter
def marked(text: str) -> str:
    """Return the shown text as safe HTML, each visible escape in its own span.

    Use it on a text that the decision view already shows (each hidden character
    an escape). The span lets the sheet draw each escape as a mark. A text that
    the agent typed as an escape gets the mark too: the view cannot tell them
    apart.
    """
    pieces = SHOWN_ESCAPE.split(str(text))
    escapes = SHOWN_ESCAPE.findall(str(text))
    parts = [format_html("{}", pieces[0])]
    for code, piece in zip(escapes, pieces[1:], strict=True):
        parts.append(
            format_html('<span class="reststroke-escape">{}</span>{}', code, piece)
        )
    return format_html_join("", "{}", ((part,) for part in parts))


register.filter("reminder", reminder_text)


@register.simple_tag
def sentence(parts: list[Part]) -> str:
    """Return a sentence as safe HTML: each value in code type, apart from the words.

    Each visible escape of a value, and of a word, gets its own span as with the
    filter ``marked``. A part with an address is a link.
    """
    return format_html_join("", "{}", ((_part_html(part),) for part in parts))


def _part_html(part: Part) -> str:
    shown = (
        format_html("<code>{}</code>", marked(part.text))
        if part.is_value
        else marked(part.text)
    )
    return format_html('<a href="{}">{}</a>', part.url, shown) if part.url else shown
