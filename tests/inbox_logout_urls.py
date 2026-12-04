"""A URL conf of a host that has a ``logout`` URL, for the tests of the header."""

from config.urls import urlpatterns as demo_urlpatterns
from django.contrib.auth.views import LogoutView
from django.urls import path

urlpatterns = [*demo_urlpatterns, path("logout/", LogoutView.as_view(), name="logout")]
