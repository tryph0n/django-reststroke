import threading
from datetime import timedelta

import pytest
from audit_purge_rows import MIDNIGHT, pks, plain_row

from reststroke.models import AppendOnlyError, ToolMarkEntry
from reststroke.models.base import _allow_purge


def test_a_queryset_deletes_inside_the_path_and_every_delete_is_refused_after_it(
    world,
):
    old = MIDNIGHT - timedelta(days=500)
    row = plain_row("toolmarkentry", old, world)
    kept = plain_row("toolmarkentry", old, world)
    with _allow_purge():
        ToolMarkEntry.objects.filter(pk=row.pk).delete()
        with pytest.raises(AppendOnlyError):
            kept.delete()
    with pytest.raises(AppendOnlyError):
        ToolMarkEntry.objects.filter(pk=kept.pk).delete()
    assert pks(ToolMarkEntry) == {kept.pk}


def test_the_delete_path_opens_for_the_thread_of_the_run_only(world):
    row = plain_row("toolmarkentry", MIDNIGHT - timedelta(days=500), world)
    seen = []

    def other_thread():
        try:
            ToolMarkEntry.objects.filter(pk=row.pk).delete()
        except AppendOnlyError as error:
            seen.append(error)

    with _allow_purge():
        thread = threading.Thread(target=other_thread)
        thread.start()
        thread.join()
    assert len(seen) == 1
    assert pks(ToolMarkEntry) == {row.pk}
