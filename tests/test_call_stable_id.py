import pytest
from arrival_requests import arrival_answer
from requesters import make_known
from tools import search_tool

from reststroke.models import Call
from reststroke.statuses import CallStatus


@pytest.mark.django_db
def test_each_call_has_its_own_identifier_that_a_change_keeps(gate):
    make_known(search_tool())
    first = Call.objects.get(pk=arrival_answer(gate)["call"])
    second = Call.objects.get(pk=arrival_answer(gate, origin_reference="o-2")["call"])
    stable = first.stable_id

    first.status = CallStatus.REFUSED
    first.save()
    first.refresh_from_db()

    assert first.stable_id == stable
    assert first.stable_id != second.stable_id
