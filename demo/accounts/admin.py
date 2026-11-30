from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from accounts.models import User
from reststroke.admin import OneListChangeAdmin


# The admin of django.contrib.auth skips its own user model when a custom one
# replaces it.
@admin.register(User)
class AccountAdmin(OneListChangeAdmin, UserAdmin):
    """The page of the users; a save that moves a person to another group of an
    agent list keeps the open calls of that person (#267)."""
