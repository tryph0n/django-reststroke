import ast
import logging
from pathlib import Path

import pytest

from reststroke.utils.log_fields import EVENTS, PREFIX, Event, log_fields

ROOT = Path(__file__).parent.parent
SOURCE = ROOT / "src" / "reststroke"
PUBLIC_API = ROOT / "doc" / "reference" / "public-api.md"
LOG_METHODS = {"debug", "info", "warning", "error", "exception", "critical"}


def log_calls():
    """Yield the file, the line and the node of each ``logger.<level>(...)`` call."""
    for path in sorted(SOURCE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in LOG_METHODS
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "logger"
            ):
                yield path.relative_to(SOURCE), node.lineno, node


def fields_of(node):
    """Return the event and the attribute names of the ``extra`` of a log call."""
    extra = next((k.value for k in node.keywords if k.arg == "extra"), None)
    if not (
        isinstance(extra, ast.Call)
        and isinstance(extra.func, ast.Name)
        and extra.func.id == "log_fields"
        and extra.args
        and isinstance(extra.args[0], ast.Attribute)
        and isinstance(extra.args[0].value, ast.Name)
        and extra.args[0].value.id == "Event"
    ):
        return None, set()
    return Event[extra.args[0].attr], {k.arg for k in extra.keywords}


def test_each_log_line_gives_the_code_of_its_event_and_only_the_attributes_of_it():
    seen = set()
    for path, line, node in log_calls():
        event, names = fields_of(node)
        assert event in EVENTS, f"{path}:{line} gives no code of an event"
        assert names <= set(EVENTS[event]), f"{path}:{line} gives {names}"
        seen.add(event)

    assert seen == set(Event) == set(EVENTS)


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
