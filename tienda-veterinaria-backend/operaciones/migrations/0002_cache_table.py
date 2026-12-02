from django.core.management import call_command
from django.db import migrations


def create_cache_table(apps, schema_editor):
    # Idempotente: createcachetable no hace nada si la tabla ya existe. Así el arranque (`migrate`) la crea sin un
    # paso manual en el despliegue.
    call_command("createcachetable", database=schema_editor.connection.alias, verbosity=0)


def drop_cache_table(apps, schema_editor):
    schema_editor.execute("DROP TABLE IF EXISTS vetshop_cache")


class Migration(migrations.Migration):

    dependencies = [
        ("operaciones", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_cache_table, drop_cache_table),
    ]
