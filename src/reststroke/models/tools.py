from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from reststroke.models.base import _AppendOnlyModel
from reststroke.utils.declaration import declaration_errors, is_target
from reststroke.utils.fingerprint import tool_fingerprint


class KindOfWork(models.Model):
    """A kind of work that a tool can have, such as "Fetch data" or "Pay".

    An administrator writes the list of kinds and gives one to each tool, so
    that a person can see the calls to decide of one kind. A kind gives no right and
    changes no answer of the gate. The name is unique ignoring case, because
    the administrator picks a kind from a list. A kind that a tool has cannot be
    deleted (``PROTECT``): a delete would move the tools to "no kind" with no
    person choosing it. A rename is allowed, and it changes the name that each
    tool, rule text and call shows, also for a past call, because they hold
    the kind and not its name. The tool server gives no kind: a new action of
    a server never shows under a kind that no person chose for it.

    The optional ``what_to_check`` says what to check before accepting a call to
    a tool of this kind. An administrator writes it in the admin and no
    route of the gate sets it. It is for display: a change of it lets no rule
    apply and has no record of its own.
    """

    name = models.CharField(_("name"), max_length=100)
    what_to_check = models.TextField(
        _("what to check"),
        blank=True,
        help_text=_(
            "What to check before you accept a call to a tool of this kind. "
            "The person who decides a call reads it."
        ),
    )

    class Meta:
        constraints = (
            models.UniqueConstraint(
                Lower("name"),
                name="reststroke_one_kind_per_lower_name",
                violation_error_message=_("A kind of work with this name exists."),
            ),
        )
        ordering = (Lower("name"), "pk")
        verbose_name = _("kind of work")
        verbose_name_plural = _("kinds of work")

    def __str__(self) -> str:
        return self.name


class Tool(models.Model):
    """A tool that an agent can call, known by its server and its name.

    One row holds each pair of a server and a name, because the gate knows a
    tool by that pair. ``sends_data_out`` marks a tool that can send data out:
    no "accept" rule applies to it.

    A tool is "to review" (``to_review``) until a person reviews its current
    definition: its server, its name, its declaration and the definition that
    the gate reported. Any change of one of them makes it to review again, also
    a change back to a reviewed value. While it is to review, no "accept" rule
    applies to it.

    ``approvals_needed`` is the number of distinct persons who must accept a call
    to the tool, 1 by default. A tool that needs more than one never lets
    an "accept" rule pass a call: persons decide it.

    The optional ``kind`` says what kind of work the tool does; a tool with none
    has "no kind". It is for display and sorting: a change of the kind
    does not make the tool to review, because the kind is no part of the
    definition, and it has no record of its own, because it lets no rule apply.

    The optional ``what_to_check`` says what to check before accepting a call to
    this tool. It is for display, with the same rules as the kind: an
    administrator writes it, no route of the gate sets it, and a change of it
    does not make the tool to review. Nothing fills it from the definition that
    the tool server serves, because that definition is untrusted, and the
    fingerprint of a call does not cover it.

    The optional ``what_it_does`` is one sentence that says what a call does,
    and the optional ``main_argument`` names the declared argument that matters
    most. Both follow the rules of ``what_to_check``: an administrator writes
    them, nothing fills them from the served definition, and a change of
    either leaves the tool reviewed, because neither is part of the definition.
    A change of the main argument that the check uses is recorded in a
    ``ToolMainArgumentEntry``.
    """

    server = models.CharField(_("server"), max_length=255)
    name = models.CharField(_("name"), max_length=255)
    # The declared arguments, in the shape that utils/declaration.py describes.
    # An empty declaration is a tool with no argument.
    arguments = models.JSONField(
        _("declaration of the arguments"), default=dict, blank=True
    )
    sends_data_out = models.BooleanField(
        _("may send data out"),
        default=True,
        help_text=_(
            'A call to a marked tool never passes by an "accept" rule: a person '
            'decides it, unless a "refuse" rule refuses it.'
        ),
    )
    # The number of distinct persons who must accept a call to the tool.
    # The arrival copies it onto the call, unless a rule asks for more;
    # ``requirements_now()`` never goes below it.
    approvals_needed = models.PositiveSmallIntegerField(
        _("approvals needed"),
        default=1,
        validators=[MinValueValidator(1)],
        help_text=_(
            "The number of different persons who must accept a call to this tool "
            'before it is forwarded. An "accept" rule does not pass a call to a '
            "tool that needs more than one: persons decide it. Only a superuser "
            "can lower the number."
        ),
    )
    kind = models.ForeignKey(
        KindOfWork,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="tools",
        verbose_name=_("kind of work"),
    )
    what_to_check = models.TextField(
        _("what to check"),
        blank=True,
        help_text=_(
            "What to check before you accept a call to this tool. "
            "The person who decides a call reads it."
        ),
    )
    what_it_does = models.CharField(
        _("what it does"),
        max_length=300,
        blank=True,
        help_text=_(
            "One sentence that says what a call to this tool does, in the "
            "language of the persons who decide."
        ),
    )
    # The name of one declared argument, or empty. It may stop being declared
    # when a new declaration drops it: ``main_argument_in_force`` then reads it
    # as empty, and the stored name stays so that the change is seen.
    main_argument = models.CharField(
        _("main argument"),
        max_length=255,
        blank=True,
        help_text=_(
            "The argument that matters most when a person decides a call. "
            "Choose it among the declared arguments."
        ),
    )
    created_at = models.DateTimeField(_("created at"), default=timezone.now)
    # What the tool server serves for the tool, as the gate last reported it,
    # without the name: its description, its schemas and its annotations, which
    # stay untrusted. Empty until the gate reports the tool, and after a refused
    # report of its server (definitions.forget_definitions()).
    definition = models.JSONField(
        _("definition served"), default=dict, blank=True, editable=False
    )
    # The fingerprint (tool_fingerprint()) of the definition that a person
    # reviewed; empty when nobody did, since the definition changed, or since a
    # refused report of its server.
    reviewed_fingerprint = models.CharField(
        _("reviewed fingerprint"), max_length=64, blank=True, editable=False
    )

    # The fields that only their own services write, under a row lock.
    _GUARDED_FIELDS = frozenset({"definition", "reviewed_fingerprint"})

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("server", "name"),
                name="reststroke_one_tool_per_server_and_name",
            ),
            models.CheckConstraint(
                condition=models.Q(approvals_needed__gte=1),
                name="reststroke_tool_approvals_needed_at_least_one",
            ),
        )
        ordering = ("created_at", "pk")
        verbose_name = _("tool")
        verbose_name_plural = _("tools")

    def __str__(self) -> str:
        return f"{self.server}/{self.name}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Save the tool, or raise ``ValidationError`` on a broken declaration.

        A save that writes the declaration checks it, so code that saves a tool
        gets the same refusal as a person in the admin. When the definition
        differs from the reviewed one, the save empties the reviewed
        fingerprint: the tool stays to review until a person reviews it again.
        A save of a stored tool writes the served definition and the reviewed
        fingerprint only when ``update_fields`` names them, or to empty the
        fingerprint, so a tool read before a report of the gate does not bring
        back an older definition. ``QuerySet.update`` skips this method, as it
        skips every ``save()``.
        """
        fields = kwargs.get("update_fields")
        if fields is None or "arguments" in fields:
            self.clean()
        written = set(fields) if fields is not None else None
        if written is None and not self._state.adding:
            written = {
                field.name
                for field in self._meta.concrete_fields
                if not field.primary_key and field.name not in self._GUARDED_FIELDS
            }
        if self.reviewed_fingerprint and self.to_review:
            self.reviewed_fingerprint = ""
            if written is not None:
                written.add("reviewed_fingerprint")
        if written is not None:
            kwargs["update_fields"] = written
        super().save(*args, **kwargs)

    def definition_view(self) -> dict[str, Any]:
        """Return what a person reviews: the four parts of the fingerprint."""
        return {
            "server": self.server,
            "name": self.name,
            "declaration": self.arguments,
            "definition": self.definition,
        }

    def definition_fingerprint(self) -> str:
        """Return the fingerprint of the current definition of the tool."""
        return tool_fingerprint(
            server=self.server,
            name=self.name,
            declaration=self.arguments,
            definition=self.definition,
        )

    @property
    def to_review(self) -> bool:
        """Whether no person reviewed the current definition of the tool."""
        return self.reviewed_fingerprint != self.definition_fingerprint()

    @property
    def main_argument_in_force(self) -> str:
        """Return the main argument when the declaration holds it, else "".

        The pages of the calls read the main argument here, so that a
        declaration that dropped it leaves no page failing and no row marked.
        The admin page of the tool reads the stored name, and says that it is
        no longer declared.
        """
        declared = self.arguments if isinstance(self.arguments, dict) else {}
        if not self.main_argument or self.main_argument not in declared:
            return ""
        return self.main_argument

    @property
    def main_argument_is_target(self) -> bool:
        """Whether the main argument in force is declared as a ``target``."""
        name = self.main_argument_in_force
        return bool(name) and is_target(self.arguments[name])

    def clean(self) -> None:
        """Refuse a broken declaration of the arguments, with what breaks it."""
        errors = declaration_errors(self.arguments)
        if errors:
            raise ValidationError({"arguments": errors})


class ToolMarkEntry(_AppendOnlyModel):
    """An entry that records who set or removed the mark "may send data out".

    Entries are only added: the model refuses a change and a deletion, except in the purge.
    The entry copies the names of the tool, so it stays readable
    when the tool is deleted (the tool link empties). PROTECT keeps the
    entries when a user is deleted. The admin of the tool writes it; a change
    of the mark in code, in the shell or by a seed writes none.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    tool = models.ForeignKey(
        Tool,
        on_delete=models.SET_NULL,
        null=True,
        related_name="mark_entries",
        verbose_name=_("tool"),
    )
    server_name = models.CharField(_("server"), max_length=255)
    tool_name = models.CharField(_("name"), max_length=255)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_tool_mark_entries",
        verbose_name=_("actor"),
    )
    # The new value: true when the mark is set, false when it is removed.
    sends_data_out = models.BooleanField(_("may send data out"))

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("tool mark entry")
        verbose_name_plural = _("tool mark entries")

    def __str__(self) -> str:
        return f"#{self.pk}"


class ToolApprovalsEntry(_AppendOnlyModel):
    """An entry that records who set the number of approvals of a tool.

    Entries are only added: the model refuses a change and a deletion, except in the purge. It is the
    record of ``ToolMarkEntry`` for ``Tool.approvals_needed``: the entry copies
    the names of the tool, so it stays readable when the tool is deleted (the
    tool link empties), and PROTECT keeps the entries when a user is deleted.
    The admin of the tool writes it when the number changes, in the same
    transaction; a change outside the admin writes none.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    tool = models.ForeignKey(
        Tool,
        on_delete=models.SET_NULL,
        null=True,
        related_name="approvals_entries",
        verbose_name=_("tool"),
    )
    server_name = models.CharField(_("server"), max_length=255)
    tool_name = models.CharField(_("name"), max_length=255)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_tool_approvals_entries",
        verbose_name=_("actor"),
    )
    # The new number of approvals.
    approvals_needed = models.PositiveSmallIntegerField(_("approvals needed"))

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("tool approvals entry")
        verbose_name_plural = _("tool approvals entries")

    def __str__(self) -> str:
        return f"#{self.pk}"


class ToolMainArgumentEntry(_AppendOnlyModel):
    """An entry that records a change of the main argument that the check uses.

    Entries are only added: the model refuses a change and a deletion, except
    in the purge. It is the record of ``ToolApprovalsEntry`` for the main
    argument in force (``Tool.main_argument_in_force``): a person who empties
    the choice, picks another argument, or saves a declaration that drops it,
    brings it back or marks it as ``target`` or not leaves a trace. The old
    and the new argument are the ones that the check really uses: "" when the
    tool has none, also when a name is stored but no longer declared. The entry
    copies the names of the tool, so it stays readable when the tool is deleted
    (the tool link empties), and PROTECT keeps the entries when a user is
    deleted. The admin of the tool writes it in the same transaction as the
    save; a change outside the admin writes none.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    tool = models.ForeignKey(
        Tool,
        on_delete=models.SET_NULL,
        null=True,
        related_name="main_argument_entries",
        verbose_name=_("tool"),
    )
    server_name = models.CharField(_("server"), max_length=255)
    tool_name = models.CharField(_("name"), max_length=255)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_tool_main_argument_entries",
        verbose_name=_("actor"),
    )
    old_argument = models.CharField(_("old main argument"), max_length=255, blank=True)
    old_is_target = models.BooleanField(_("old argument is a target"))
    new_argument = models.CharField(_("new main argument"), max_length=255, blank=True)
    new_is_target = models.BooleanField(_("new argument is a target"))

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("tool main argument entry")
        verbose_name_plural = _("tool main argument entries")

    def __str__(self) -> str:
        return f"#{self.pk}"


class ToolReview(_AppendOnlyModel):
    """A record of who reviewed which definition of a tool, and when.

    Records are only added: the model refuses a change and a deletion, except in the purge. The
    record copies the names of the tool and the definition that the person
    saw (``seen``), so it stays readable when the tool is deleted (the tool
    link empties) and the next review can show what changed since. PROTECT
    keeps the records when a user is deleted.
    """

    created_at = models.DateTimeField(_("time"), default=timezone.now)
    tool = models.ForeignKey(
        Tool,
        on_delete=models.SET_NULL,
        null=True,
        related_name="reviews",
        verbose_name=_("tool"),
    )
    server_name = models.CharField(_("server"), max_length=255)
    tool_name = models.CharField(_("name"), max_length=255)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reststroke_tool_reviews",
        verbose_name=_("person who reviewed"),
    )
    # The fingerprint (tool_fingerprint()) of the reviewed definition.
    fingerprint = models.CharField(_("fingerprint"), max_length=64)
    # The reviewed definition: server, name, declaration and served definition.
    seen = models.JSONField(_("definition seen"), default=dict)

    class Meta:
        ordering = ("created_at", "pk")
        verbose_name = _("tool review")
        verbose_name_plural = _("tool reviews")

    def __str__(self) -> str:
        return f"#{self.pk}"
