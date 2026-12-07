"""The URLs of the interface that a gate calls (ADR-004). The host includes them.

Each route answers only a known gate: ``views.gate_only`` wraps the whole list
below, so a route added to it needs no extra step (#189).
"""

from django.urls import path

from reststroke import views

app_name = "reststroke"

_ROUTES = (
    ("calls/", views.arrival, "arrival"),
    ("calls/<str:call_id>/", views.answer, "answer"),
    ("calls/<str:call_id>/forward/", views.forward, "forward"),
    ("calls/<str:call_id>/outcome/", views.outcome, "outcome"),
    ("agents/check/", views.agent_check, "agent_check"),
    ("tools/", views.tools, "tools"),
    ("tools/refused/", views.tools_refused, "tools_refused"),
)

urlpatterns = [
    path(route, views.gate_only(view), name=name) for route, view, name in _ROUTES
]
