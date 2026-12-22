import logging
from pathlib import Path

import pytest

from reststroke.utils.log_fields import EVENTS, PREFIX, Event, log_fields

ROOT = Path(__file__).parent.parent
PUBLIC_API = ROOT / "doc" / "reference" / "public-api.md"


def test_a_value_of_none_is_left_out_and_each_name_has_the_prefix():
    assert log_fields(Event.NO_HANDLE, call_id="7", stable_id=None) == {
        "reststroke_event": "no_handle",
        "reststroke_call_id": "7",
    }


@pytest.mark.parametrize("event", sorted(EVENTS))
def test_no_attribute_name_clashes_with_the_log_record(event):
    fields = log_fields(event, **{name: "x" for name in EVENTS[event]})

    record = logging.getLogger("clash").makeRecord(
        "clash", logging.INFO, "file", 1, "message", (), None, extra=fields
    )

    assert record.reststroke_event == event.value


def test_the_page_public_api_lists_each_code_and_each_attribute_name():
    page = PUBLIC_API.read_text()
    attributes = {name for names in EVENTS.values() for name in names}

    missing = [
        f"`{token}`"
        for token in [
            PREFIX + "event",
            *EVENTS,
            *(PREFIX + name for name in sorted(attributes)),
        ]
        if f"`{token}`" not in page
    ]

    assert missing == []
