from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """The user model of the demo (AUTH_USER_MODEL).

    It has the fields of the default user model. It exists so that the demo
    runs with a custom user model, as a host project can have. Django can set a
    custom user model only before the first migration of the database. The
    tests of reststroke have their own user model (``tests/testproject``).
    """
