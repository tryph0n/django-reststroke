"""The pages of the inbox: where the people who decide read and decide calls.

The host includes this module, for example
``path("inbox/", include("reststroke.inbox_urls"))``. It is separate from
``reststroke.urls`` on purpose: ``views.gate_only`` wraps each route there, so a
route there answers only a known gate and is exempt from the CSRF check. These
pages answer logged-in people, and a decision needs a CSRF token. They also
need the session, authentication, messages and CSRF middleware, the messages
context processor, and a ``LOGIN_URL``.
"""

from django.urls import path
from django.views.generic import RedirectView

from reststroke.pages import (
    follow_up,
    inbox,
    proposal_page,
    refuse_calls,
    rule_trial_page,
)

app_name = "reststroke_inbox"

urlpatterns = [
    path("", inbox.call_list, name="list"),
    path("follow-up/", follow_up.follow_up, name="follow_up"),
    path("follow-up/<slug:slug>/", follow_up.follow_up, name="follow_up_view"),
    path(
        "decided/",
        RedirectView.as_view(
            pattern_name="reststroke_inbox:follow_up_view",
            query_string=True,
            permanent=True,
        ),
        {"slug": "decided"},
        name="decided",
    ),
    path(
        "follow-up/tools/<int:tool_id>/",
        follow_up.follow_up,
        {"slug": "tools"},
        name="follow_up_tool",
    ),
    path(
        "history/",
        RedirectView.as_view(
            pattern_name="reststroke_inbox:follow_up_view",
            query_string=True,
            permanent=True,
        ),
        {"slug": "tools"},
        name="history",
    ),
    path(
        "history/<int:tool_id>/",
        RedirectView.as_view(
            pattern_name="reststroke_inbox:follow_up_tool",
            query_string=True,
            permanent=True,
        ),
        name="tool_history",
    ),
    path(
        "history/<int:tool_id>/observation/",
        RedirectView.as_view(
            pattern_name="reststroke_inbox:follow_up_tool", permanent=True
        ),
        name="tool_observation",
    ),
    path(
        "follow-up/rules/<int:version_id>/",
        rule_trial_page.rule_trial_page,
        name="rule_trial",
    ),
    path(
        "history/<int:tool_id>/proposals/",
        RedirectView.as_view(
            pattern_name="reststroke_inbox:follow_up_tool", permanent=True
        ),
        name="tool_proposals",
    ),
    path(
        "follow-up/tools/<int:tool_id>/proposals/<slug:token>/",
        proposal_page.proposal_page,
        name="proposal",
    ),
    path(
        "follow-up/tools/<int:tool_id>/proposals/<slug:token>/write/",
        proposal_page.write_proposed_rule,
        name="write_proposed_rule",
    ),
    path(
        "mine/",
        RedirectView.as_view(
            pattern_name="reststroke_inbox:follow_up_view",
            query_string=True,
            permanent=True,
        ),
        {"slug": "mine"},
        name="mine",
    ),
    path(
        "team-counts/",
        RedirectView.as_view(
            pattern_name="reststroke_inbox:follow_up_view",
            query_string=True,
            permanent=True,
        ),
        {"slug": "counts"},
        name="team_counts",
    ),
    path("notifications/", inbox.notification_choices, name="notifications"),
    path(
        "notifications/<int:person_id>/",
        inbox.notification_choices,
        name="person_notifications",
    ),
    path(
        "help/",
        RedirectView.as_view(
            pattern_name="reststroke_inbox:list",
            query_string=True,
            permanent=True,
        ),
        name="help",
    ),
    path("rules/", inbox.personal_rules, name="rules"),
    path("rules/<int:rule_id>/remove/", inbox.remove_rule_page, name="remove_rule"),
    path("calls/refuse/", refuse_calls.refuse_calls_page, name="refuse_calls"),
    path("calls/<int:call_id>/", inbox.decision_page, name="decision"),
    path("calls/<int:call_id>/state/", inbox.decision_state, name="state"),
    path(
        "calls/<int:call_id>/stop-agent/",
        inbox.stop_agent_page,
        name="stop_agent",
    ),
    path(
        "calls/<int:call_id>/accept/",
        inbox.decision_page,
        {"outcome": inbox.ACCEPTED},
        name="accept",
    ),
    path(
        "calls/<int:call_id>/refuse/",
        inbox.decision_page,
        {"outcome": inbox.REFUSED},
        name="refuse",
    ),
]
