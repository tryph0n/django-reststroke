from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from accounts.forms import AccountChangeForm, AccountCreationForm
from accounts.models import User
from reststroke.admin import OneListChangeAdmin


# The admin of django.contrib.auth skips its own user model when a custom one
# replaces it.
@admin.register(User)
class AccountAdmin(OneListChangeAdmin, UserAdmin):
    """The page of the users; a save that moves a person to another group of an
    agent list keeps the open calls of that person (#267).

    The address is the only name of an account, so the pages show it where
    ``UserAdmin`` shows the user name.
    """

    form = AccountChangeForm
    add_form = AccountCreationForm
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (UserAdmin.fieldsets[1][0], {"fields": ("first_name", "last_name")}),
        *UserAdmin.fieldsets[2:],
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "usable_password", "password1", "password2"),
            },
        ),
    )
    list_display = ("email", "first_name", "last_name", "is_staff")
    search_fields = ("email", "first_name", "last_name")
    ordering = ("email",)
