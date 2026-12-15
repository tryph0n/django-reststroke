"""Write the records of the removals of a rule (#558).

A removal has four paths: the delete page of the admin, the page "My rules" of
the inbox, a delete in code (also by a queryset or through a proxy of ``Rule``),
and a cascade (the rule goes with its tool). They all end in a ``post_delete``
signal of the rule, so one receiver writes the record of each removal and no
path writes a second one. A ``pre_delete`` receiver locks the row first and
reads what the record copies, so two deletes of one rule at the same time write
one record, and a tool that goes in the same delete is still readable. The admin
and the inbox tell the receiver who acts with
``reststroke.right_entries.acting_as()``; code and a cascade have no person,
because reststroke does not know who deleted the rule or the tool.
"""

from typing import Any

from django.db.models.signals import post_delete, pre_delete

from reststroke.model_listeners import listen_to_models_of
from reststroke.models import Rule, RuleRemoval
from reststroke.right_entries import current_actor


def _rule_locked(sender: type, instance: Rule, **kwargs: Any) -> None:
    """Lock the row of a rule before its delete, and read what the record copies.

    The Collector sends ``post_delete`` even when the DELETE removed no row, so
    two deletes of one rule at the same time would both write a record. The
    second one waits here for the first one, finds no row and writes none. The
    lock statement joins no table: under Read Committed, a locked row is checked
    again after a wait, but a joined row is not, so the version in force would
    be the one from before an activation that held the lock. The person, the
    version in force and the tool names are read in a second statement, after
    the lock.
    """
    rows = sender._base_manager.filter(pk=instance.pk)
    if rows.select_for_update().values_list("pk", flat=True).first() is None:
        instance.removal_facts = None
        return
    instance.removal_facts = rows.values_list(
        "person_id", "in_force__number", "tool__server", "tool__name"
    ).first()


def _rule_removed(sender: type, instance: Rule, **kwargs: Any) -> None:
    """Record the removal of a rule, with the person of ``acting_as()`` if any."""
    if instance.removal_facts is None:
        return
    person_id, number, server, name = instance.removal_facts
    RuleRemoval.objects.create(
        rule=str(instance.pk),
        rule_version=number,
        server_name=server,
        tool_name=name,
        person_id=person_id,
        actor=current_actor(),
    )


def _connect(model: type) -> None:
    """Connect the receivers of the deletes to a model on the table of the rules."""
    pre_delete.connect(
        _rule_locked, sender=model, dispatch_uid="reststroke_rule_locked"
    )
    post_delete.connect(
        _rule_removed, sender=model, dispatch_uid="reststroke_rule_removed"
    )


listen_to_models_of(Rule, _connect, "reststroke_rule_proxy")
