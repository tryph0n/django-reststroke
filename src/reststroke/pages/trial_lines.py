"""The lines of the rules on trial of a tool, for the page of the tool."""

from dataclasses import dataclass

from django.contrib.auth.models import AbstractUser
from django.urls import reverse

from reststroke.calls.rule_trials import rules_on_trial
from reststroke.models import Tool
from reststroke.pages.inbox import tool_name
from reststroke.pages.rule_trial_text import (
    no_numbers_line,
    opening_sentence,
    rule_sentence,
)
from reststroke.pages.text_parts import Part

RULE_TRIAL = "reststroke_inbox:rule_trial"


@dataclass(frozen=True)
class TrialLine:
    """A rule on trial on the page of a tool.

    Attributes:
        sentence: What the rule alone would have done: the first sentence of its
            numbers, with "A rule on trial" as its subject.
        rule: The rule as a sentence, the title of its page. It is the text of the
            link, because the first sentence of several rules can be the same.
        url: The page of the rule.
    """

    sentence: list[Part]
    rule: list[Part]
    url: str


def trial_lines(user: AbstractUser, tool: Tool) -> list[TrialLine]:
    """Return one line for each rule of the tool on trial.

    The rights are those of ``rules_on_trial()``: a person who decides the tool or
    writes its rules. A person who only decides counts the calls that they may open
    only, and may get no numbers. The page of the rule shows the sentence of the
    rule to the same persons.

    Args:
        user: The reader.
        tool: The tool.
    """
    name = tool_name(tool)
    lines = []
    for trial in rules_on_trial(user, tool):
        if trial.numbers is None:
            text = no_numbers_line()
        else:
            text = opening_sentence(trial.version, trial.numbers, pronoun=False)
        lines.append(
            TrialLine(
                sentence=[Part(text)],
                rule=rule_sentence(name, trial.version, trial.personal),
                url=reverse(RULE_TRIAL, args=[trial.version.pk]),
            )
        )
    return lines
