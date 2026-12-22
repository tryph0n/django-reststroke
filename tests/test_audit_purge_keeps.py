import threading
from datetime import timedelta

import pytest
from audit_purge_rows import (
    MIDNIGHT,
    NOW,
    SECOND,
    a_call,
    pks,
    plain_row,
    review,
    version,
)
from race_threads import start_threads

from reststroke import audit_purge as audit
from reststroke.audit_purge import purge_audit
from reststroke.models import (
    AuditEntry,
    Decision,
    Rule,
    RuleActivation,
    RuleRemoval,
    RuleVersion,
    ToolMarkEntry,
    ToolReview,
)
from reststroke.statuses import CallStatus
from reststroke.tools.reviews import changes_since_review


def test_a_review_goes_when_a_later_review_of_its_tool_stays(world):
    review(MIDNIGHT - 3 * SECOND, world)
    last = review(MIDNIGHT - SECOND, world)
    review(MIDNIGHT - 5 * SECOND, world, tool=False)
    counts = purge_audit(0, now=NOW)
    assert counts["toolreview"] == 2
    assert pks(ToolReview) == {last.pk}


def test_of_two_reviews_at_the_same_time_the_larger_key_stays_and_is_the_baseline(
    world,
):
    tool = world["tool"]
    review(MIDNIGHT - SECOND, world, seen={"name": "older"})
    last = review(MIDNIGHT - SECOND, world, seen=tool.definition_view())
    counts = purge_audit(0, now=NOW)
    assert counts["toolreview"] == 1
    assert pks(ToolReview) == {last.pk}
    assert changes_since_review(tool) == []


def test_a_review_or_version_at_the_cut_stays_and_one_second_earlier_goes(world):
    review(MIDNIGHT - SECOND, world)
    at_cut = review(MIDNIGHT, world)
    late = review(MIDNIGHT + SECOND, world)
    kept_version = version("A", 1, MIDNIGHT, world)
    version("B", 1, MIDNIGHT - SECOND, world)
    counts = purge_audit(0, now=NOW)
    assert (counts["toolreview"], counts["ruleversion"]) == (1, 1)
    assert pks(ToolReview) == {at_cut.pk, late.pk}
    assert pks(RuleVersion) == {kept_version.pk}


def test_a_version_goes_unless_it_is_in_force_or_replaced_after_the_cut(world):
    old = MIDNIGHT - timedelta(days=10)
    rule = Rule.objects.create(tool=world["tool"])
    name = str(rule.pk)
    version(name, 1, old, world)
    replaced_after = version(name, 2, old + SECOND, world)
    in_force = version(name, 3, MIDNIGHT + SECOND, world)
    Rule.objects.filter(pk=rule.pk).update(in_force=in_force)
    other = Rule.objects.create(tool=world["tool"])
    in_force_old = version(str(other.pk), 1, old, world)
    Rule.objects.filter(pk=other.pk).update(in_force=in_force_old)
    counts = purge_audit(0, now=NOW)
    assert counts["ruleversion"] == 1
    assert pks(RuleVersion) == {replaced_after.pk, in_force.pk, in_force_old.pk}


def cite_by_audit_entry(rule, number, world):
    AuditEntry.objects.create(
        call=a_call(world),
        actor=world["alice"],
        new_status=CallStatus.PENDING,
        rule=rule,
        rule_version=number,
    )


def cite_by_decision(rule, number, world):
    Decision.objects.create(
        call=a_call(world), outcome="accepted", rule=rule, rule_version=number
    )


def cite_by_activation(rule, number, world):
    RuleActivation.objects.create(
        rule=rule,
        rule_version=number,
        actor=world["bob"],
        author=world["alice"],
        by_superuser_alone=False,
    )


def cite_by_removal(rule, number, world):
    RuleRemoval.objects.create(
        rule=rule,
        rule_version=number,
        server_name="docs",
        tool_name="search",
        person=world["alice"],
        actor=world["alice"],
    )


def cite_by_level(rule, number, world):
    a_call(world, level=1, level_rule=rule, level_rule_version=number)


def cite_by_approvals(rule, number, world):
    a_call(
        world, approvals_needed=2, approvals_rule=rule, approvals_rule_version=number
    )


@pytest.mark.parametrize(
    "cite",
    [
        cite_by_audit_entry,
        cite_by_decision,
        cite_by_activation,
        cite_by_removal,
        cite_by_level,
        cite_by_approvals,
    ],
)
def test_a_version_that_a_kept_record_cites_stays_also_when_old(cite, world):
    old = MIDNIGHT - timedelta(days=10)
    cited = version("R", 1, old, world)
    version("R", 2, old, world)
    cite("R", 1, world)
    purge_audit(0, now=NOW)
    assert pks(RuleVersion) == {cited.pk}


def test_a_version_that_only_an_old_removed_record_cites_goes_in_the_same_run(world):
    old = MIDNIGHT - timedelta(days=10)
    version("R", 1, old, world)
    version("R", 2, old, world)
    RuleActivation.objects.create(
        created_at=old,
        rule="R",
        rule_version=1,
        actor=world["bob"],
        author=world["alice"],
        by_superuser_alone=False,
    )
    purge_audit(0, now=NOW)
    assert pks(RuleVersion) == set()


def test_a_run_does_not_wait_for_rows_that_another_run_holds(
    world, transactional_db, monkeypatch
):
    old = MIDNIGHT - timedelta(days=500)
    for _ in range(12):
        plain_row("toolmarkentry", old, world)
    monkeypatch.setattr(audit, "BATCH_SIZE", 2)
    holding = threading.Event()
    go_on = threading.Event()
    released = []
    real = audit._allow_purge

    def hold_the_first_batch_of_the_worker():
        if threading.current_thread() is not threading.main_thread() and (
            not holding.is_set()
        ):
            holding.set()
            released.append(go_on.wait(timeout=5))
        return real()

    monkeypatch.setattr(audit, "_allow_purge", hold_the_first_batch_of_the_worker)
    workers = start_threads(lambda: purge_audit(0, now=NOW))
    assert holding.wait(timeout=5)
    main = purge_audit(0, now=NOW)
    go_on.set()
    (worker,) = workers.join()

    assert released == [True]
    assert main["toolmarkentry"] == 10
    assert worker["toolmarkentry"] == 2
    assert pks(ToolMarkEntry) == set()


def test_a_run_stopped_between_two_batches_is_continued_by_the_next(world, monkeypatch):
    old = MIDNIGHT - timedelta(days=500)
    for _ in range(5):
        plain_row("toolmarkentry", old, world)
    monkeypatch.setattr(audit, "BATCH_SIZE", 2)
    real = audit._allow_purge
    opened = []

    def stop_on_second_batch():
        opened.append(1)
        if len(opened) == 2:
            raise RuntimeError("stopped")
        return real()

    monkeypatch.setattr(audit, "_allow_purge", stop_on_second_batch)
    with pytest.raises(RuntimeError):
        purge_audit(0, now=NOW)
    assert len(pks(ToolMarkEntry)) == 3
    monkeypatch.setattr(audit, "_allow_purge", real)
    assert purge_audit(0, now=NOW)["toolmarkentry"] == 3
