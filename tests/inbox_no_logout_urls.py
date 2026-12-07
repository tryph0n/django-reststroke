"""A URL conf of a host that has no ``logout`` URL, for the tests of the header."""

from config.urls import urlpatterns as demo_urlpatterns

urlpatterns = [
    pattern for pattern in demo_urlpatterns if getattr(pattern, "name", "") != "logout"
]
