"""A URL conf whose ``admin:logout`` and rule page are no view of an admin site."""

from django.http import HttpResponse
from django.urls import include, path
from inbox_no_sign_out_urls import urlpatterns as no_sign_out_patterns

urlpatterns = [
    *no_sign_out_patterns,
    path(
        "admin/",
        include(
            (
                [
                    path("logout/", lambda request: HttpResponse(), name="logout"),
                    path(
                        "rule/<int:pk>/",
                        lambda request, pk: HttpResponse(),
                        name="reststroke_rule_change",
                    ),
                ],
                "admin",
            )
        ),
    ),
]
