"""The URLs of the interface that a gate calls (ADR-004). The host includes them."""

from django.urls import path

from reststroke import views

app_name = "reststroke"

urlpatterns = [
    path("calls/", views.arrival, name="arrival"),
    path("calls/<str:call_id>/", views.answer, name="answer"),
    path("calls/<str:call_id>/forward/", views.forward, name="forward"),
    path("calls/<str:call_id>/outcome/", views.outcome, name="outcome"),
]
