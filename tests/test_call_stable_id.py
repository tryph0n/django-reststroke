import pytest
from arrival_requests import arrival_answer
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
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


@pytest.mark.django_db(transaction=True)
def test_the_calls_stored_before_the_migration_get_each_their_own_identifier():
    before = [("reststroke", "0009_rule_approvals_needed")]
    after = [("reststroke", "0010_call_stable_id")]
    try:
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        old = executor.loader.project_state(before).apps
        user = old.get_model("testproject", "User").objects.create(login="u")
        agent = old.get_model("reststroke", "Agent").objects.create(name="a")
        session = old.get_model("reststroke", "AgentSession").objects.create(
            agent=agent, reference="s"
        )
        for number in range(3):
            old.get_model("reststroke", "Call").objects.create(
                agent=agent,
                requester=user,
                session=session,
                tool_name="t",
                server_name="s",
                origin_reference=f"o-{number}",
            )

        executor = MigrationExecutor(connection)
        executor.migrate(after)
        new = executor.loader.project_state(after).apps
        identifiers = list(
            new.get_model("reststroke", "Call").objects.values_list(
                "stable_id", flat=True
            )
        )
        assert len(set(identifiers)) == 3
        assert None not in identifiers
    finally:
        MigrationExecutor(connection).migrate(
            MigrationExecutor(connection).loader.graph.leaf_nodes()
        )
