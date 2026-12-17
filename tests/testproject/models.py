"""The user model of the tests: the smallest one that reststroke works with.

It has no field ``username``: the person signs in with ``login``, a short value
that is not an address. It has what reststroke needs and what the tests set:
``is_active`` and ``is_staff`` as fields of the database, the permissions, and
a name and an address that some tests fill in.
"""

from django.contrib.auth.models import (
    AbstractBaseUser,
    BaseUserManager,
    PermissionsMixin,
)
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    """Make each user with ``login``, as the manager of Django does with ``username``."""

    use_in_migrations = True

    def create_user(self, login, password=None, **fields):
        """Create and save a user with the sign-in value ``login``."""
        user = self.model(login=login, **fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, login, password=None, **fields):
        """Create and save a staff user with every permission."""
        fields.setdefault("is_staff", True)
        fields.setdefault("is_superuser", True)
        return self.create_user(login, password, **fields)


class User(AbstractBaseUser, PermissionsMixin):
    """A person who signs in with ``login``."""

    login = models.CharField(max_length=150, unique=True)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "login"
