"""A URL conf of a host that has no ``logout`` URL, for the tests of the header."""

from testproject.urls import urlpatterns as test_urlpatterns

urlpatterns = [
    pattern for pattern in test_urlpatterns if getattr(pattern, "name", "") != "logout"
]
