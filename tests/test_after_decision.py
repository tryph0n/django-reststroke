from datetime import timedelta

import pytest
from django.utils import timezone

from reststroke.models import Call
from reststroke.pages.after_decision import call_after

# The hours to the deadline of each call that waits, by number.
HOURS = {1: None, 2: None, 3: 2, 4: 2, 5: 1, 6: -1, 7: -2}


@pytest.mark.parametrize(
    ("number", "following"),
    [(7, 5), (5, 3), (3, 4), (4, 1), (1, 2), (2, None)],
    ids=[
        "passed-deadlines-are-never-next",
        "next-deadline",
        "same-deadline-lowest-number",
        "no-deadline-comes-last",
        "no-deadline-lowest-number",
        "after-the-last-none",
    ],
)
def test_the_next_call_is_the_one_that_expires_just_after(number, following):
    now = timezone.now()
    calls = {
        pk: Call(
            pk=pk, deadline=None if hours is None else now + timedelta(hours=hours)
        )
        for pk, hours in HOURS.items()
    }

    assert call_after(calls[number], calls.values()) == calls.get(following)
