import uuid

from django.db import migrations, models


def give_each_call_its_own(apps, schema_editor):
    """Give each stored call a different identifier.

    A callable default of ``AddField`` is computed once, so each row would get
    the same value and the unique constraint would fail.
    """
    Call = apps.get_model("reststroke", "Call")
    for pk in Call.objects.values_list("pk", flat=True).iterator():
        Call.objects.filter(pk=pk).update(stable_id=uuid.uuid4())


class Migration(migrations.Migration):
    dependencies = [
        ("reststroke", "0009_rule_approvals_needed"),
    ]

    operations = [
        migrations.AddField(
            model_name="call",
            name="stable_id",
            field=models.UUIDField(editable=False, null=True),
        ),
        migrations.RunPython(give_each_call_its_own, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="call",
            name="stable_id",
            field=models.UUIDField(
                default=uuid.uuid4,
                editable=False,
                unique=True,
                verbose_name="stable identifier",
            ),
        ),
    ]
