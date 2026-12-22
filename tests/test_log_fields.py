import logging

import pytest

from reststroke.utils.log_fields import EVENTS, Event, log_fields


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
