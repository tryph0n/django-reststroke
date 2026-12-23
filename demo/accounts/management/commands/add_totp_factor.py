from typing import Any

from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from accounts.totp import (
    AlreadyHasFactor,
    give_totp_factor,
    new_totp_secret,
    totp_uri,
)


class Command(BaseCommand):
    help = (
        "Donne un second facteur TOTP (une application d'authentification) au "
        "compte d'une adresse, par exemple un compte fait avec createsuperuser, "
        "et affiche de quoi l'ajouter à l'application. Refuse, sans rien "
        "changer, une adresse sans compte et un compte qui a déjà un facteur."
    )

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("email", help="L'adresse de connexion du compte.")

    def handle(self, *args: Any, **options: Any) -> None:
        email = options["email"]
        try:
            user = User.objects.get(email__iexact=email)
        except User.DoesNotExist:
            raise CommandError(
                f"{email} : aucun compte ne correspond à cette adresse."
            ) from None
        secret = new_totp_secret()
        try:
            give_totp_factor(user, secret)
        except AlreadyHasFactor:
            raise CommandError(
                f"{email} : ce compte a déjà un second facteur TOTP."
            ) from None
        self.stdout.write(f"Second facteur ajouté pour {user.email}.")
        self.stdout.write(f"Clé : {secret}")
        self.stdout.write(f"Adresse pour l'application : {totp_uri(user, secret)}")
