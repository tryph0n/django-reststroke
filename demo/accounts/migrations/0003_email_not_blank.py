import django.db.models.functions.text
import django.db.models.lookups
from django.core.management.base import CommandError
from django.db import migrations, models


def refuse_accounts_with_a_blank_email(apps, schema_editor):
    """Stop when an account has an empty email or an email of spaces only.

    The migration fills and deletes no account: a call, a decision and an audit
    entry protect their person, and an email made up here is not the address of
    the person.
    """
    user = apps.get_model("accounts", "User")
    blank = [
        pk
        for pk, email in user.objects.order_by("pk").values_list("pk", "email")
        if not email.strip()
    ]
    if blank:
        listed = ", ".join(f"compte {pk}" for pk in blank)
        raise CommandError(
            "These accounts have an empty email or an email of spaces only, and "
            f"the database now refuses it: {listed}. Nothing was changed. "
            "To start from an empty database, run `docker compose down -v`, "
            "then start the demo again."
        )


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_email_as_sign_in"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.RunPython(
            refuse_accounts_with_a_blank_email, migrations.RunPython.noop
        ),
        migrations.AddConstraint(
            model_name="user",
            constraint=models.CheckConstraint(
                condition=django.db.models.lookups.GreaterThan(
                    django.db.models.functions.text.Length(
                        django.db.models.functions.text.Trim("email")
                    ),
                    0,
                ),
                name="accounts_user_email_not_blank",
                violation_error_message="L’adresse e-mail ne peut pas être vide.",
            ),
        ),
    ]
