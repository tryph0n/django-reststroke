import pytest
from admin_decisions_helpers import arrive, refuse_url
from tools import client_of

from reststroke.models import Call, Tool
from reststroke.pages.decision_view import build_decision_view

pytestmark = pytest.mark.django_db


def set_mark(call, value):
    Tool.objects.filter(pk=call.tool_id).update(sends_data_out=value)


def remove_tool(call):
    Tool.objects.filter(pk=call.tool_id).delete()


@pytest.mark.parametrize(
    ("change", "shown"),
    [
        (lambda call: set_mark(call, True), True),
        (lambda call: None, False),
        (remove_tool, True),
    ],
    ids=["marked", "not-marked", "tool-removed"],
)
def test_the_view_reads_the_mark_of_the_tool_when_the_page_loads(
    call, decider, change, shown
):
    change(call)

    assert (
        build_decision_view(Call.objects.get(pk=call.pk), decider).sends_data_out
        is shown
    )


def test_the_view_shows_no_mark_when_it_is_removed_after_the_arrival(
    known, tool, decider
):
    Tool.objects.filter(pk=tool.pk).update(sends_data_out=True)
    marked_at_arrival = arrive()
    set_mark(marked_at_arrival, False)

    view = build_decision_view(Call.objects.get(pk=marked_at_arrival.pk), decider)

    assert view.sends_data_out is False


def test_the_page_shows_the_mark_first_and_next_to_the_mark_above_the_rights(
    call, decider
):
    label = "Marqué «\u00a0envoie des données à l’extérieur\u00a0»"
    above = "Au-delà des droits du demandeur"
    client = client_of(decider)

    unmarked = client.get(refuse_url(call)).content.decode()
    set_mark(call, True)
    Call.objects.filter(pk=call.pk).update(rights_class=Call.RightsClass.ABOVE)
    marked = client.get(refuse_url(call)).content.decode()

    assert label not in unmarked
    assert label in marked
    assert (
        marked.index(label) < marked.index(above) < marked.index("reststroke-sections")
    )
