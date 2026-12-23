from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("reststroke", "0013_scheduled_job_run"),
    ]

    operations = [
        migrations.AddField(
            model_name="call",
            name="target_versions",
            field=models.JSONField(
                blank=True, default=dict, verbose_name="target versions"
            ),
        ),
    ]
