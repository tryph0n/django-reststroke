"""The admin of the test user model: the admin of Django names the field ``username``."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm

from reststroke.admin import OneListChangeAdmin
from testproject.models import User


class CreationForm(AdminUserCreationForm):
    """The form of the add page, on the field ``login``."""

    class Meta(AdminUserCreationForm.Meta):
        model = User
        fields = ("login",)


@admin.register(User)
class TestUserAdmin(OneListChangeAdmin, UserAdmin):
    """The admin of ``User``, with ``login`` where ``UserAdmin`` has ``username``.

    It names the person who saves for the records of reststroke, as a host does.
    """

    fieldsets = (
        (None, {"fields": ("login", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name", "email")}),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_form = CreationForm
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("login", "usable_password", "password1", "password2"),
            },
        ),
    )
    list_display = ("login", "email", "first_name", "last_name", "is_staff")
    search_fields = ("login", "first_name", "last_name", "email")
    ordering = ("login",)
