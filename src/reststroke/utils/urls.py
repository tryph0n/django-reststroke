"""Find the view that serves a URL that ``reverse()`` gave."""

from copy import copy
from urllib.parse import unquote

from django.http import HttpRequest
from django.urls import Resolver404, ResolverMatch, get_script_prefix, resolve


def path_info_of(url: str) -> str:
    """Return the path of a URL from ``reverse()`` as ``resolve()`` reads it.

    ``reverse()`` gives the script prefix and encodes the special characters of
    the path, for example "gestion-priv%C3%A9e"; ``resolve()`` takes neither.

    Args:
        url: A URL that ``reverse()`` gave.
    """
    return "/" + unquote(url).removeprefix(get_script_prefix())


def view_at(url: str) -> ResolverMatch | None:
    """Return the match of a URL that ``reverse()`` gave, or None when none serves it.

    Args:
        url: A URL that ``reverse()`` gave.
    """
    try:
        return resolve(path_info_of(url))
    except Resolver404:
        return None


def request_at(request: HttpRequest, url: str, match: ResolverMatch) -> HttpRequest:
    """Return a copy of the request, as if it asked for the URL.

    The copy keeps the method, ``GET`` or ``POST``, so a ``has_permission()``
    that reads the path or the method answers as it would on the real request.

    Args:
        request: The request of the page.
        url: A URL that ``reverse()`` gave.
        match: The match of the URL, from ``view_at()``.
    """
    asked = copy(request)
    asked.path = unquote(url)
    asked.path_info = path_info_of(url)
    asked.resolver_match = match
    return asked
