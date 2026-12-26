"""The link from a decision page to the rule that holds the call."""

from django.http import HttpRequest
from django.urls import NoReverseMatch, reverse

from reststroke.utils.urls import request_at, view_at


def rule_url(request: HttpRequest, citation: str) -> str:
    """Return the URL of the rule that a decision or an entry cites, or "".

    The link is the page of the rule in the admin site that serves it, and only
    for a person who may open it there: the person must pass
    ``AdminSite.has_permission()`` (active and staff) and may view the rule. A
    link that ends on a sign-in page or a refusal helps nobody. There is no URL
    for a citation that is not a pk, a rule that a writer deleted or that the
    admin hides (the rule is read through the admin that serves it), a host with
    no admin URL for the rules, or a URL that no admin view serves. The
    decision page shows without the link in each of these cases.

    Args:
        request: The request of the page.
        citation: The pk of the rule as text, or "".
    """
    if not (citation.isascii() and citation.isdecimal()):
        return ""
    try:
        url = reverse("admin:reststroke_rule_change", args=[int(citation)])
    except NoReverseMatch:
        return ""
    match = view_at(url)
    model_admin = getattr(match.func, "model_admin", None) if match else None
    if model_admin is None:
        return ""
    asked = request_at(request, url, match)
    if not model_admin.admin_site.has_permission(asked):
        return ""
    rule = model_admin.get_object(asked, str(int(citation)))
    if rule is None:
        return ""
    return url if model_admin.has_view_permission(asked, rule) else ""
