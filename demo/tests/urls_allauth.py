"""The URL configuration of the demo with every sign-in through django-allauth."""

from config.urls import build_urlpatterns

urlpatterns = build_urlpatterns(True)
