"""The names of the rules and the rights join their two parts with a middle dot."""

import pytest
from django.contrib.auth.models import Group
from tools import person

from reststroke.models import (
    Agent,
    AgentToolRight,
    CallRight,
    DecisionRight,
    OwnCallRight,
    Rule,
    RuleRight,
    RuleVersion,
    TeamManager,
    Tool,
    WaitingRuleText,
)

pytestmark = pytest.mark.django_db

GROUP = Group(name="Team")
TOOL = Tool(server="billing", name="issue_credit_note")
TOOL_NAME = "billing/issue_credit_note"

ROWS = {
    "decision-right": (lambda: DecisionRight(group=GROUP, tool=TOOL), "Team"),
    "rule-right": (lambda: RuleRight(group=GROUP, tool=TOOL), "Team"),
    "call-right": (lambda: CallRight(group=GROUP, tool=TOOL), "Team"),
    "own-call-right": (lambda: OwnCallRight(group=GROUP, tool=TOOL), "Team"),
    "agent-tool-right": (
        lambda: AgentToolRight(agent=Agent(name="scribe"), tool=TOOL),
        "scribe",
    ),
}


@pytest.mark.parametrize("kind", ROWS)
def test_the_name_of_a_right_joins_its_holder_and_its_tool_with_a_middle_dot(
    kind, settings
):
    settings.LANGUAGE_CODE = "en"
    make, holder = ROWS[kind]

    assert str(make()) == f"{holder} · {TOOL_NAME}"


def test_the_name_of_a_team_manager_joins_the_group_and_the_person_with_a_middle_dot(
    settings,
):
    settings.LANGUAGE_CODE = "en"

    assert str(TeamManager(group=GROUP, person=person("dave"))) == "Team · dave"


def test_the_name_of_a_rule_and_of_a_waiting_text_show_the_label_of_the_effect(
    settings,
):
    settings.LANGUAGE_CODE = "en"
    rule = Rule(tool=TOOL, in_force=RuleVersion(effect="accept"))

    assert str(rule) == f"Accept · {TOOL_NAME}"
    assert str(WaitingRuleText(rule_id=3, effect="refuse")) == "3 · Refuse"
