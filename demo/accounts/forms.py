from typing import ClassVar

from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import (
    AdminUserCreationForm,
    AuthenticationForm,
    UserChangeForm,
)
from django.utils.translation import gettext_lazy as _

from accounts.models import User


class AccountCreationForm(AdminUserCreationForm):
    """The form of the page that adds an account: it asks for the address."""

    class Meta(AdminUserCreationForm.Meta):
        model = User
        fields = ("email",)


class AccountChangeForm(UserChangeForm):
    """The form of the page of an account."""

    class Meta(UserChangeForm.Meta):
        model = User


class SignInForm(AuthenticationForm):
    """The form of the sign-in page: its error names the address."""

    error_messages: ClassVar[dict[str, str]] = {
        **AuthenticationForm.error_messages,
        "invalid_login": _("Enter a valid email address and password."),
    }

    def __init__(self, *args, **kwargs):
        """Leave the focus to the error, not to the address, once the form came back."""
        super().__init__(*args, **kwargs)
        if self.is_bound:
            self.fields["username"].widget.attrs.pop("autofocus", None)


class AdminSignInForm(AdminAuthenticationForm):
    """The form of the admin login; it keeps the refusal of an account that is
    not staff."""

    error_messages: ClassVar[dict[str, str]] = {
        **AdminAuthenticationForm.error_messages,
        "invalid_login": _(
            "Enter the email address and password of an authorised account."
        ),
    }
