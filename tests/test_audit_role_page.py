import re

from audit_role_recipe import grants_block
from django.apps import apps
from django.db import models

from reststroke.models.base import _AppendOnlyModel

REVOKE = re.compile(
    r"^REVOKE UPDATE, DELETE, TRUNCATE ON\s+(.+?)\s+FROM \w+;$",
    re.DOTALL | re.MULTILINE,
)
GRANT_COLUMNS = re.compile(
    r"^GRANT UPDATE \(([\w, ]+)\) ON (\w+) TO \w+;$", re.MULTILINE
)


def _set_null_columns(model) -> set[str]:
    return {
        field.column
        for field in model._meta.concrete_fields
        if field.remote_field and field.remote_field.on_delete is models.SET_NULL
    }


def test_the_recipe_page_revokes_each_append_only_table_and_grants_its_set_null_columns():
    audit = [m for m in apps.get_models() if issubclass(m, _AppendOnlyModel)]
    recipe = grants_block()

    revoked = {name.strip() for name in REVOKE.search(recipe).group(1).split(",")}
    granted = {
        table: {column.strip() for column in columns.split(",")}
        for columns, table in GRANT_COLUMNS.findall(recipe)
    }

    assert revoked == {m._meta.db_table for m in audit}
    assert granted == {
        m._meta.db_table: _set_null_columns(m) for m in audit if _set_null_columns(m)
    }
