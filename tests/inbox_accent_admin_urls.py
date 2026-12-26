"""A URL conf of a host whose admin has an accent in its path and no ``logout`` URL."""

from django.contrib import admin
from django.urls import path
from inbox_no_logout_urls import urlpatterns as no_logout_patterns

urlpatterns = [
    *(p for p in no_logout_patterns if getattr(p, "namespace", None) != "admin"),
    path("gestion-privée/", admin.site.urls),
]
