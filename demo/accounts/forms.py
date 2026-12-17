from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm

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
