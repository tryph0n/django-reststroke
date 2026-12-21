from django.db import migrations, models


def give_level_0_to_the_records_of_a_right_to_decide(apps, schema_editor):
    """The rights of before decide the calls of level 0, which is every call."""
    entry = apps.get_model("reststroke", "DecisionRightEntry")
    rows = entry._base_manager.using(schema_editor.connection.alias)
    rows.filter(kind="decide").update(level=0)


class Migration(migrations.Migration):
    dependencies = [
        ("reststroke", "0007_sensitivity_level"),
    ]

    operations = [
        migrations.AddField(
            model_name="decisionright",
            name="level",
            field=models.PositiveSmallIntegerField(
                default=0,
                help_text="The highest sensitivity level of the calls that this group may decide on this tool. 0 covers the calls of level 0 only.",
                verbose_name="sensitivity level",
            ),
        ),
        migrations.AddField(
            model_name="decisionrightentry",
            name="level",
            field=models.PositiveSmallIntegerField(
                null=True, verbose_name="sensitivity level"
            ),
        ),
        migrations.RunPython(
            give_level_0_to_the_records_of_a_right_to_decide,
            migrations.RunPython.noop,
        ),
    ]
