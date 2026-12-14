from django.conf import settings
from django.db import models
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
    the group or the person when either is deleted, so nobody sees through it.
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


class DecisionRightEntry(_AppendOnlyModel):
    """A record that a right to decide was granted or removed (#470).

    ``kind`` says which of the two rights that decide who may decide a call:
    the right to decide (``DecisionRight``) or the right to decide one's own
    calls (``OwnCallRight``). Records are only added: the model refuses a change
    and a deletion. The record copies the names of the tool and the group, so
    it stays readable when either is deleted (the links empty). ``actor`` is
    empty when reststroke does not know who acted, as for a right that goes
    with the delete of its group or its tool. PROTECT keeps the records when a
    user is deleted.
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
    are only added: the model refuses a change and a deletion. The record copies
    the name of the group, so it stays readable when the group is deleted (the
    link empties). ``person`` is the person added or removed: PROTECT keeps the
    record of a user, so the host deactivates or anonymizes the user and does
    not delete them (the audit cites a user by reference, with no copy of the
    name). ``actor`` is empty when reststroke does not know who acted, as for a
    change made in code.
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
    deletion. ``person`` is the user whose flag changed: PROTECT keeps the
    record of a user, so the host deactivates or anonymizes the user and does
    not delete them. ``actor`` is empty when reststroke does not know who acted,
    as for a change made in code.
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
    and when. Records are only added: the model refuses a change and a deletion.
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
