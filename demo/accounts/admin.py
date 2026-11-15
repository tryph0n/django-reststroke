from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from accounts.models import User

# The admin of django.contrib.auth skips its own user model when a custom one
# replaces it.
admin.site.register(User, UserAdmin)
