import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def create_singleton_row(apps, schema_editor):
    OperationsFreeze = apps.get_model("operaciones", "OperationsFreeze")
    OperationsFreeze.objects.using(schema_editor.connection.alias).get_or_create(
        pk=1, defaults={"state": "OFF"}
    )


def delete_singleton_row(apps, schema_editor):
    OperationsFreeze = apps.get_model("operaciones", "OperationsFreeze")
    OperationsFreeze.objects.using(schema_editor.connection.alias).filter(pk=1).delete()


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="OperationsFreeze",
            fields=[
                ("id", models.PositiveSmallIntegerField(default=1, editable=False, primary_key=True, serialize=False)),
                ("state", models.CharField(choices=[("OFF", "Operativo"), ("DRAINING", "Drenando"), ("FROZEN", "Congelado")], default="OFF", max_length=10)),
                ("reason", models.TextField(blank=True, default="")),
                ("changed_at", models.DateTimeField(blank=True, null=True)),
                ("drain_started_at", models.DateTimeField(blank=True, null=True)),
                ("drained_at", models.DateTimeField(blank=True, null=True)),
                ("changed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "Congelación de operaciones",
                "verbose_name_plural": "Congelación de operaciones",
                "constraints": [models.CheckConstraint(condition=models.Q(("id", 1)), name="operations_freeze_singleton")],
            },
        ),
        migrations.RunPython(create_singleton_row, delete_singleton_row),
    ]
