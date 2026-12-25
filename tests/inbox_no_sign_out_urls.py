"""A URL conf of a host with no ``logout`` URL and no admin, for the tests of the header."""

from inbox_no_logout_urls import urlpatterns as no_logout_patterns

urlpatterns = [
    pattern
    for pattern in no_logout_patterns
    if getattr(pattern, "namespace", None) != "admin"
]
