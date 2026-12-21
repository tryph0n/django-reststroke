from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("reststroke", "0008_decision_right_level"),
    ]

    operations = [
        migrations.AddField(
            model_name="call",
            name="approvals_rule",
            field=models.CharField(
                blank=True, max_length=255, verbose_name="rule of the approvals needed"
            ),
        ),
        migrations.AddField(
            model_name="call",
            name="approvals_rule_version",
            field=models.PositiveIntegerField(
                blank=True,
                null=True,
                verbose_name="version of the rule of the approvals needed",
            ),
        ),
        migrations.AddField(
            model_name="ruleversion",
            name="approvals_needed",
            field=models.PositiveSmallIntegerField(
                default=1,
                help_text='Only for an "ask" rule: the number of different persons who must accept each call that it covers. 1 asks nothing more, and a tool that needs more keeps its own number. A change of the number waits for a second person; only a superuser can activate a lower one.',
                verbose_name="approvals needed",
            ),
        ),
        migrations.AddField(
            model_name="waitingruletext",
            name="approvals_needed",
            field=models.PositiveSmallIntegerField(
                default=1,
                help_text='Only for an "ask" rule: the number of different persons who must accept each call that it covers. 1 asks nothing more, and a tool that needs more keeps its own number. A change of the number waits for a second person; only a superuser can activate a lower one.',
                verbose_name="approvals needed",
            ),
        ),
    ]
