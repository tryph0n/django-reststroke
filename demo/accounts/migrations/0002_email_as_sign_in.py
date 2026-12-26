import django.db.models.functions.text
from django.core.management.base import CommandError
from django.db import migrations, models

import accounts.models


def refuse_emails_that_are_the_same_in_any_case(apps, schema_editor):
    """Stop when two accounts have emails that are the same in any case.

    Two empty emails are the same. The migration fills, merges and deletes no
    account: a call, a decision and an audit entry protect their person, and a
    merge would change who made a call.
    """
    user = apps.get_model("accounts", "User")
    emails = {}
    for pk, email in user.objects.order_by("email", "pk").values_list("pk", "email"):
        emails.setdefault(email.lower(), []).append((pk, email))
    clashes = [group for group in emails.values() if len(group) > 1]
    if clashes:
        listed = "; ".join(
            ", ".join(f"{email or '(vide)'} (compte {pk})" for pk, email in group)
            for group in clashes
        )
        raise CommandError(
            "These accounts have the same email in any case, and the email is "
            f"now the sign-in value of an account: {listed}. Nothing was changed. "
            "To start from an empty database, run `docker compose down -v`, "
            "then start the demo again."
        )


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.RunPython(
            refuse_emails_that_are_the_same_in_any_case, migrations.RunPython.noop
        ),
        migrations.AlterModelManagers(
            name="user",
            managers=[
                ("objects", accounts.models.AccountManager()),
            ],
        ),
        migrations.RemoveField(
            model_name="user",
            name="username",
        ),
        migrations.AlterField(
            model_name="user",
            name="email",
            field=models.EmailField(
                error_messages={"unique": "Un compte porte déjà cette adresse e-mail."},
                help_text="Obligatoire. L'adresse e-mail du compte, qui sert aussi de nom.",
                max_length=254,
                unique=True,
                verbose_name="adresse e-mail",
            ),
        ),
        migrations.AddConstraint(
            model_name="user",
            constraint=models.UniqueConstraint(
                django.db.models.functions.text.Lower("email"),
                name="accounts_user_email_lower_unique",
                violation_error_message="Un compte porte déjà cette adresse e-mail.",
            ),
        ),
    ]
