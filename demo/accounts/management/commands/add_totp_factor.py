from typing import Any

from config.utils.language import in_demo_language
from django.core.management.base import BaseCommand, CommandError
from django.utils.translation import gettext

from accounts.models import User
from accounts.totp import (
    AlreadyHasFactor,
    give_totp_factor,
    new_totp_secret,
    totp_uri,
)


class Command(BaseCommand):
    help = (
        "Give a TOTP second factor (an authenticator app) to the account of an "
        "address, for example an account made with createsuperuser, and print "
        "what adds it to the app. Refuse, and change nothing, an address with no "
        "account and an account that already has a factor."
    )

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("email", help="The sign-in address of the account.")

    @in_demo_language
    def handle(self, *args: Any, **options: Any) -> None:
        email = options["email"]
        try:
            user = User.objects.get(email__iexact=email)
        except User.DoesNotExist:
            raise CommandError(
                gettext("%(email)s: no account has this address.") % {"email": email}
            ) from None
        secret = new_totp_secret()
        try:
            give_totp_factor(user, secret)
        except AlreadyHasFactor:
            raise CommandError(
                gettext("%(email)s: this account already has a TOTP second factor.")
                % {"email": email}
            ) from None
        self.stdout.write(
            gettext("Second factor added for %(email)s.") % {"email": user.email}
        )
        self.stdout.write(gettext("Key: %(secret)s") % {"secret": secret})
        self.stdout.write(
            gettext("Address for the app: %(uri)s") % {"uri": totp_uri(user, secret)}
        )
