from collections.abc import Iterable
from typing import Any

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser
from django.db import models, transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from reststroke.models.agents import Agent
from reststroke.models.base import _AppendOnlyModel
from reststroke.models.tools import Tool


class DecisionRight(models.Model):
    """The right of the members of a group to decide the calls to a tool.

    One row per tool and group. The tool row gives the server, because a tool
    is one server and one name. More metadata of a right come later as new
    fields on this row. ``RuleRight`` (the right to write rules) has the same
    form, and so do ``CallRight`` and the right of an agent to a tool (T2.1).
    ``level`` is the highest sensitivity level of the calls that the group may
    decide (#669); a right of level 0 covers the calls of level 0 only.
    """

    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="decision_rights",
        verbose_name=_("tool"),
    )
    group = models.ForeignKey(
        "auth.Group",
        on_delete=models.CASCADE,
        related_name="reststroke_decision_rights",
        verbose_name=_("group"),
    )
    level = models.PositiveSmallIntegerField(
        _("sensitivity level"),
        default=0,
        help_text=_(
            "The highest sensitivity level of the calls that this group may "
            "decide on this tool. 0 covers the calls of level 0 only."
        ),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("tool", "group"),
                name="reststroke_one_decision_right_per_tool_and_group",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("right to decide")
        verbose_name_plural = _("rights to decide")

    def __str__(self) -> str:
        return f"{self.group.name}: {self.tool}"


class RuleRight(models.Model):
    """The right of the members of a group to write the rules on a tool.

    It has the form of ``DecisionRight``: one row per tool and group.
    """

    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="rule_rights",
        verbose_name=_("tool"),
    )
    group = models.ForeignKey(
        "auth.Group",
        on_delete=models.CASCADE,
        related_name="reststroke_rule_rights",
        verbose_name=_("group"),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("tool", "group"),
                name="reststroke_one_rule_right_per_tool_and_group",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("right to write rules")
        verbose_name_plural = _("rights to write rules")

    def __str__(self) -> str:
        return f"{self.group.name}: {self.tool}"


class CallRight(models.Model):
    """The right of the members of a group to make calls to a tool (#179).

    It has the form of ``DecisionRight``: one row per tool and group. The right
    to decide the calls to a tool includes this right, so a group that decides a
    tool needs no row here.
    """

    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="call_rights",
        verbose_name=_("tool"),
    )
    group = models.ForeignKey(
        "auth.Group",
        on_delete=models.CASCADE,
        related_name="reststroke_call_rights",
        verbose_name=_("group"),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("tool", "group"),
                name="reststroke_one_call_right_per_tool_and_group",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("right to make calls")
        verbose_name_plural = _("rights to make calls")

    def __str__(self) -> str:
        return f"{self.group.name}: {self.tool}"


class AgentToolRight(models.Model):
    """The right of an agent to call a tool (#180).

    One row per agent and tool. A call from an agent with no row for the tool
    that it names is not passed by an "accept" rule: it waits for a person, and
    its audit entry says that the agent had no right to the tool.
    """

    agent = models.ForeignKey(
        Agent,
        on_delete=models.CASCADE,
        related_name="tool_rights",
        verbose_name=_("agent"),
    )
    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="agent_rights",
        verbose_name=_("tool"),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("agent", "tool"),
                name="reststroke_one_agent_right_per_agent_and_tool",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("right of an agent to a tool")
        verbose_name_plural = _("rights of the agents to the tools")

    def __str__(self) -> str:
        return f"{self.agent.name}: {self.tool}"


class OwnCallRight(models.Model):
    """The right of the members of a group to decide their own calls to a tool (#179).

    A tool with no row here reserves nothing: a requester who may decide the
    calls to the tool decides their own. A tool with at least one row reserves
    the decision of one's own call to the groups of these rows.
    """

    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="own_call_rights",
        verbose_name=_("tool"),
    )
    group = models.ForeignKey(
        "auth.Group",
        on_delete=models.CASCADE,
        related_name="reststroke_own_call_rights",
        verbose_name=_("group"),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("tool", "group"),
                name="reststroke_one_own_call_right_per_tool_and_group",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("right to decide one's own calls")
        verbose_name_plural = _("rights to decide one's own calls")

    def __str__(self) -> str:
        return f"{self.group.name}: {self.tool}"


class TeamManager(models.Model):
    """A person who manages a team, a Django group (#465).

    One row per person and group. A manager sees the accepted and refused calls
    of each member of the team, and sets their notification choices. The row
    gives no right to decide, to write rules or to make calls. The row goes with
    the group when it is deleted, and with the person when no record cites them,
    so nobody sees through it. Each save and each delete writes records
    (``TeamManagerEntry``, #535): a person whom a record cites, as the manager
    or as the person who acted, cannot be deleted, so the host deactivates or
    anonymizes them. A ``save()`` of a loaded instance whose naming a delete
    removed stores nothing.
    """

    person = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reststroke_managed_teams",
        verbose_name=_("manager"),
    )
    group = models.ForeignKey(
        "auth.Group",
        on_delete=models.CASCADE,
        related_name="reststroke_team_managers",
        verbose_name=_("team"),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("person", "group"),
                name="reststroke_one_team_manager_per_person_and_group",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("team manager")
        verbose_name_plural = _("team managers")

    def __str__(self) -> str:
        return f"{self.group.name}: {self.person}"

    def save(self, **kwargs: Any) -> None:
        """Save the naming and write its records, in one transaction (#535).

        A save with a primary key reads the stored row under a lock, also for
        a new instance that names the key of a stored naming, because Django
        then updates that row. A change of the person or the group writes one
        "removed" for the stored pair and one "named" for the new pair; a save
        that keeps the pair writes none. A naming with no stored row (no key,
        or a key that no row has yet) writes one "named". Two requests on one
        naming read the pair one after the other, so each change is written
        once. A save with ``update_fields`` stores only the fields that it
        names, so the records follow the pair that it stores: a save that
        names neither the person nor the group writes none. A loaded naming
        that a delete removed stores nothing: Django would run an ``INSERT``
        after an ``UPDATE`` that finds no row, and the removed manager would
        see the figures again. The person who acted comes from
        ``reststroke.right_entries.acting_as()``.
        """
        from reststroke.right_entries import current_actor

        with transaction.atomic():
            stored = None
            if self.pk is not None:
                stored = (
                    TeamManager._base_manager.select_for_update(no_key=True)
                    .filter(pk=self.pk)
                    .first()
                )
                if stored is None and not self._state.adding:
                    return
            old = None
            new = self
            if stored is not None:
                new = self._as_saved(stored, kwargs.get("update_fields"))
                if (stored.person_id, stored.group_id) != (
                    new.person_id,
                    new.group_id,
                ):
                    old = stored
            super().save(**kwargs)
            if old is not None:
                old.record(named=False, actor=current_actor())
            if stored is None or old is not None:
                new.record(named=True, actor=current_actor())

    def _as_saved(
        self, stored: "TeamManager", update_fields: Iterable[str] | None
    ) -> "TeamManager":
        """Return the naming as the save leaves it in the database.

        A save with ``update_fields`` writes only the fields that it names (by
        name or by column), so the person or the group that it does not name
        keeps its stored value.
        """
        if update_fields is None:
            return self
        names = set(update_fields)
        return type(self)(
            pk=self.pk,
            person_id=(
                self.person_id if names & {"person", "person_id"} else stored.person_id
            ),
            group_id=(
                self.group_id if names & {"group", "group_id"} else stored.group_id
            ),
        )

    def record(
        self,
        named: bool,
        actor: AbstractBaseUser | None,
        keep_group: bool = True,
        keep_person: bool = True,
    ) -> None:
        """Write the record that this naming was made or removed.

        The record copies the name of the team. ``keep_group`` and
        ``keep_person`` are false when the group or the person goes in the same
        delete: a link to a row that the delete removes would break the foreign
        key at the commit.
        """
        TeamManagerEntry.objects.create(
            group=self.group if keep_group else None,
            group_name=self.group.name,
            person=self.person if keep_person else None,
            named=named,
            actor=actor,
        )


class DecisionRightEntry(_AppendOnlyModel):
    """A record that a right to decide was granted or removed (#470).

    ``kind`` says which of the two rights that decide who may decide a call:
    the right to decide (``DecisionRight``) or the right to decide one's own
    calls (``OwnCallRight``). Records are only added: the model refuses a change
    and a deletion, except in the purge. The record copies the names of the tool and the group, so
    it stays readable when either is deleted (the links empty). It also copies
    the sensitivity level of a right to decide (empty for the other kind).
    ``actor`` is empty when reststroke does not know who acted, as for a right
    that goes with the delete of its group or its tool. PROTECT keeps the
    records when a user is deleted.

    A change on the page of a right that moves its tool, its group or its
    level writes one "removed" and one "granted". A right that code deletes
    gets a "removed" with no actor that keeps its links, and a save outside
    the admin writes no record, also when it changes the level.
    """

    class Kind(models.TextChoices):
        """The right that the record is about."""

        DECIDE = "decide", _("right to decide")
        DECIDE_OWN = "decide_own", _("right to decide one's own calls")

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    kind = models.CharField(_("right"), max_length=16, choices=Kind.choices)
    # True when the right is granted, false when it is removed.
    granted = models.BooleanField(_("granted"))
    tool = models.ForeignKey(
        Tool,
        on_delete=models.SET_NULL,
        null=True,
        related_name="decision_right_entries",
        verbose_name=_("tool"),
    )
    server_name = models.CharField(_("server"), max_length=255)
    tool_name = models.CharField(_("name"), max_length=255)
    group = models.ForeignKey(
        "auth.Group",
        on_delete=models.SET_NULL,
        null=True,
        related_name="reststroke_decision_right_entries",
        verbose_name=_("group"),
    )
    group_name = models.CharField(_("group name"), max_length=150)
    # The level of the right as stored at the grant or the removal. Empty for
    # the right to decide one's own calls, which has no level.
    level = models.PositiveSmallIntegerField(_("sensitivity level"), null=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="reststroke_decision_right_entries",
        verbose_name=_("actor"),
    )

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("right entry")
        verbose_name_plural = _("right entries")

    def __str__(self) -> str:
        return f"#{self.pk}"


class GroupMembershipEntry(_AppendOnlyModel):
    """A record that a person was added to a group or removed from it (#472).

    A person gets the right to decide the calls to a tool when they join a group
    that holds it, so the record says who was in the group on a day. Records
    are only added: the model refuses a change and a deletion, except in the purge. The record copies
    the name of the group, so it stays readable when the group is deleted (the
    link empties). ``person`` is the person added or removed: PROTECT keeps the
    record of a user, so the host deactivates or anonymizes the user and does
    not delete them (the audit cites a user by reference, with no copy of the
    name). ``actor`` is empty when reststroke does not know who acted, as for a
    change made in code, or for a page of the users of a host that does not
    inherit ``OneListChangeAdmin``. A write in the through table sends no
    signal and writes no record.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    person = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_membership_entries",
        verbose_name=_("person"),
    )
    group = models.ForeignKey(
        "auth.Group",
        on_delete=models.SET_NULL,
        null=True,
        related_name="reststroke_membership_entries",
        verbose_name=_("group"),
    )
    group_name = models.CharField(_("group name"), max_length=150)
    # True when the person joins the group, false when they leave it.
    added = models.BooleanField(_("added"))
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="reststroke_membership_entries_made",
        verbose_name=_("actor"),
    )

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("membership entry")
        verbose_name_plural = _("membership entries")

    def __str__(self) -> str:
        return f"#{self.pk}"


class PersonStatusEntry(_AppendOnlyModel):
    """A record that the superuser or active flag of a person was set or cleared (#473).

    An active superuser may decide the calls to every tool, and an inactive
    person may decide none, so the two flags change who may decide as much as a
    group does. Records are only added: the model refuses a change and a
    deletion, except in the purge. ``person`` is the user whose flag changed: PROTECT keeps the
    record of a user, so the host deactivates or anonymizes the user and does
    not delete them. ``actor`` is empty when reststroke does not know who acted,
    as for a change made in code.

    Django saves a user model with no parent in no transaction of its own, so a
    save in code outside a transaction keeps the new flag when its record
    fails: the host wraps such code in ``transaction.atomic()``. The staff
    status has no record, because it opens the admin and gives no right to
    decide.
    """

    class Flag(models.TextChoices):
        """The flag that the record is about."""

        SUPERUSER = "superuser", _("superuser")
        ACTIVE = "active", _("active")

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    person = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_status_entries",
        verbose_name=_("person"),
    )
    flag = models.CharField(_("flag"), max_length=16, choices=Flag.choices)
    # True when the flag is set, false when it is cleared.
    is_set = models.BooleanField(_("set"))
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="reststroke_status_entries_made",
        verbose_name=_("actor"),
    )

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("status entry")
        verbose_name_plural = _("status entries")

    def __str__(self) -> str:
        return f"#{self.pk}"


class TeamManagerEntry(_AppendOnlyModel):
    """A record that a person was named manager of a team or removed from it (#535).

    A manager sees the decision counts of the members of a team and sets their
    notification choices, so the record says who named or removed each manager,
    and when. Records are only added: the model refuses a change and a deletion, except in the purge.
    The record copies the name of the team, so it stays readable when the group
    is deleted (the link empties). ``person`` is the manager: PROTECT keeps the
    record of a user, so the host deactivates or anonymizes the user and does
    not delete them (the audit cites a user by reference, with no copy of the
    name). It is empty for the removal that goes with the delete of an
    unrecorded manager. ``actor`` is empty when reststroke does not know who
    acted, as for a change made in code or a cascade.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    group = models.ForeignKey(
        "auth.Group",
        on_delete=models.SET_NULL,
        null=True,
        related_name="reststroke_team_manager_entries",
        verbose_name=_("team"),
    )
    group_name = models.CharField(_("team name"), max_length=150)
    person = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="reststroke_team_manager_entries",
        verbose_name=_("manager"),
    )
    # True when the person is named manager, false when they are removed.
    named = models.BooleanField(_("named"))
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="reststroke_team_manager_entries_made",
        verbose_name=_("actor"),
    )

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("team manager entry")
        verbose_name_plural = _("team manager entries")

    def __str__(self) -> str:
        return f"#{self.pk}"
