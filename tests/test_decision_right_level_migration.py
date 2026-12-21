import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

pytestmark = pytest.mark.django_db(transaction=True)

BEFORE = [("reststroke", "0007_sensitivity_level")]
AFTER = [("reststroke", "0008_decision_right_level")]


def migrate(targets):
    executor = MigrationExecutor(connection)
    executor.migrate(targets)
    return executor.loader.project_state(targets).apps


def test_the_records_of_a_right_to_decide_get_level_0_and_the_others_stay_empty():
    try:
        old = migrate(BEFORE)
        group = old.get_model("auth", "Group").objects.create(name="deciders")
        tool = old.get_model("reststroke", "Tool").objects.create(
            server="docs", name="search"
        )
        old.get_model("reststroke", "DecisionRight").objects.create(
            tool=tool, group=group
        )
        entry = old.get_model("reststroke", "DecisionRightEntry")
        for kind in ("decide", "decide_own"):
            entry.objects.create(
                kind=kind,
                granted=True,
                server_name="docs",
                tool_name="search",
                group_name="deciders",
            )

        new = migrate(AFTER)
        assert new.get_model("reststroke", "DecisionRight").objects.get().level == 0
        stored = new.get_model("reststroke", "DecisionRightEntry").objects
        assert sorted(stored.values_list("kind", "level")) == [
            ("decide", 0),
            ("decide_own", None),
        ]
    finally:
        migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())
