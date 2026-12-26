from typing import Any, ClassVar

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.db.models.functions import Length, Lower, Trim
from django.utils.translation import gettext_lazy as _

TAKEN = _("An account already has this email address.")
BLANK = _("The email address cannot be empty.")


class AccountManager(BaseUserManager["User"]):
    """The manager of the demo accounts, which sign in with their address."""

    use_in_migrations = True

    def create_user(
        self, email: str, password: str | None = None, **extra_fields: Any
    ) -> "User":
        """Create an account named by its address, in lower case.

        The manager does not check that the value is an address: the forms,
        ``createsuperuser`` and the demo data do.
        """
        user = self.model(email=email.lower(), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(
        self, email: str, password: str | None = None, **extra_fields: Any
    ) -> "User":
        """Create a staff account with every permission."""
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    """The user model of the demo (AUTH_USER_MODEL).

    The address is the sign-in field and the only name of an account, in lower
    case: Keycloak names its users in lower case, and reststroke finds a
    requester by the sign-in field with an exact match. The forms and
    ``createsuperuser`` require an address; the database refuses two addresses
    that differ only by case and an empty address or one of spaces only, but
    accepts a value that is not an address.
    It runs with a custom user model, as a host project can have. Django can set
    a custom user model only before the first migration of the database.
    """

    username = None
    email = models.EmailField(
        _("email address"),
        max_length=254,
        unique=True,
        help_text=_(
            "Required. The email address of the account, which is also its name."
        ),
        error_messages={"unique": TAKEN},
    )

    objects = AccountManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = []

    class Meta(AbstractUser.Meta):
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                Lower("email"),
                name="accounts_user_email_lower_unique",
                violation_error_message=TAKEN,
            ),
            models.CheckConstraint(
                condition=models.lookups.GreaterThan(Length(Trim("email")), 0),
                name="accounts_user_email_not_blank",
                violation_error_message=BLANK,
            ),
        ]

    def clean(self) -> None:
        """Put the address in lower case, before the checks of uniqueness."""
        super().clean()
        self.email = self.email.lower()
