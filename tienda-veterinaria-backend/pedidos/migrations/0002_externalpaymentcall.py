import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pedidos", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ExternalPaymentCall",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("payment_intent.create", "PaymentIntent.create")], max_length=40)),
                ("cart_id", models.PositiveBigIntegerField(blank=True, null=True)),
                ("outcome", models.CharField(choices=[("in_flight", "En curso"), ("succeeded", "Correcta"), ("rejected_pre_execution", "Rechazada sin ejecutarse"), ("indeterminate", "Resultado indeterminado")], default="in_flight", max_length=30)),
                ("stripe_object_id", models.CharField(blank=True, default="", max_length=255)),
                ("error_class", models.CharField(blank=True, default="", max_length=120)),
                ("db_backend_pid", models.IntegerField(blank=True, null=True)),
                ("started_at", models.DateTimeField(auto_now_add=True)),
                ("finished_at", models.DateTimeField(blank=True, null=True)),
                ("user", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["-started_at"],
                "indexes": [models.Index(fields=["outcome"], name="extpaycall_outcome_idx")],
            },
        ),
    ]
