from django.db import migrations


def add_tool(apps, schema_editor):
    Tool = apps.get_model("reststroke", "Tool")
    Tool.objects.create(
        server="notes",
        name="append_line",
        arguments={"line": {"type": "string"}},
    )


class Migration(migrations.Migration):
    dependencies = [("reststroke", "0001_first_stable_schema")]
    operations = [migrations.RunPython(add_tool, migrations.RunPython.noop)]
