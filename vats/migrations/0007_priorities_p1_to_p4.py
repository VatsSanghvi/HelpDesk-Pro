"""
Priorities move from High / Moderate / Low to P1 - P4.

Existing values map to the ITSM names they already meant:
High -> P2 (High), Moderate -> P3 (Moderate), Low -> P4 (Low). P1 (Critical)
is new. SLA policy targets move with them, and each policy's new P1 targets
start as a copy of its P2 ones so nothing is left blank.
"""
from decimal import Decimal

import django.core.validators
from django.db import migrations, models

import vats.models

FORWARD = {"High": "P2", "Moderate": "P3", "Low": "P4"}
BACKWARD = {"P1": "High", "P2": "High", "P3": "Moderate", "P4": "Low"}


def remap(apps, mapping):
    Ticket = apps.get_model("vats", "Ticket")
    Worknote = apps.get_model("vats", "Worknote")
    for old, new in mapping.items():
        Ticket.objects.filter(priority=old).update(priority=new)
        Worknote.objects.filter(field_name="Priority", old_value=old).update(old_value=new)
        Worknote.objects.filter(field_name="Priority", new_value=old).update(new_value=new)


def forward(apps, schema_editor):
    remap(apps, FORWARD)
    SlaPolicy = apps.get_model("vats", "SlaPolicy")
    for policy in SlaPolicy.objects.all():
        policy.p1_response_hours = policy.p2_response_hours
        policy.p1_resolution_hours = policy.p2_resolution_hours
        policy.save(update_fields=["p1_response_hours", "p1_resolution_hours"])


def backward(apps, schema_editor):
    remap(apps, BACKWARD)


def hours(label, required):
    from decimal import Decimal
    from django.core.validators import MaxValueValidator, MinValueValidator
    return models.DecimalField(
        label, max_digits=6, decimal_places=2, null=not required, blank=not required,
        validators=[MinValueValidator(Decimal("0.25")), MaxValueValidator(Decimal("8760"))],
    )


class Migration(migrations.Migration):

    dependencies = [("vats", "0006_sla_policies")]

    operations = [
        migrations.RenameField("slapolicy", "high_response_hours", "p2_response_hours"),
        migrations.RenameField("slapolicy", "high_resolution_hours", "p2_resolution_hours"),
        migrations.RenameField("slapolicy", "moderate_response_hours", "p3_response_hours"),
        migrations.RenameField("slapolicy", "moderate_resolution_hours", "p3_resolution_hours"),
        migrations.RenameField("slapolicy", "low_response_hours", "p4_response_hours"),
        migrations.RenameField("slapolicy", "low_resolution_hours", "p4_resolution_hours"),
        migrations.AddField("slapolicy", "p1_response_hours", hours("P1 Critical: response (hours)", False)),
        # Nullable while the copy runs, then required like the others.
        migrations.AddField("slapolicy", "p1_resolution_hours", hours("P1 Critical: resolution (hours)", False)),
        migrations.RunPython(forward, backward),
        migrations.AlterField("slapolicy", "p1_resolution_hours", hours("P1 Critical: resolution (hours)", True)),
        # Labels and choices only, no data change.
        migrations.AlterField(
            model_name="slapolicy",
            name="p2_resolution_hours",
            field=models.DecimalField(
                decimal_places=2,
                max_digits=6,
                validators=[
                    django.core.validators.MinValueValidator(Decimal("0.25")),
                    django.core.validators.MaxValueValidator(Decimal("8760")),
                ],
                verbose_name="P2 High: resolution (hours)",
            ),
        ),
        migrations.AlterField(
            model_name="slapolicy",
            name="p2_response_hours",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                max_digits=6,
                null=True,
                validators=[
                    django.core.validators.MinValueValidator(Decimal("0.25")),
                    django.core.validators.MaxValueValidator(Decimal("8760")),
                ],
                verbose_name="P2 High: response (hours)",
            ),
        ),
        migrations.AlterField(
            model_name="slapolicy",
            name="p3_resolution_hours",
            field=models.DecimalField(
                decimal_places=2,
                max_digits=6,
                validators=[
                    django.core.validators.MinValueValidator(Decimal("0.25")),
                    django.core.validators.MaxValueValidator(Decimal("8760")),
                ],
                verbose_name="P3 Moderate: resolution (hours)",
            ),
        ),
        migrations.AlterField(
            model_name="slapolicy",
            name="p3_response_hours",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                max_digits=6,
                null=True,
                validators=[
                    django.core.validators.MinValueValidator(Decimal("0.25")),
                    django.core.validators.MaxValueValidator(Decimal("8760")),
                ],
                verbose_name="P3 Moderate: response (hours)",
            ),
        ),
        migrations.AlterField(
            model_name="slapolicy",
            name="p4_resolution_hours",
            field=models.DecimalField(
                decimal_places=2,
                max_digits=6,
                validators=[
                    django.core.validators.MinValueValidator(Decimal("0.25")),
                    django.core.validators.MaxValueValidator(Decimal("8760")),
                ],
                verbose_name="P4 Low: resolution (hours)",
            ),
        ),
        migrations.AlterField(
            model_name="slapolicy",
            name="p4_response_hours",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                max_digits=6,
                null=True,
                validators=[
                    django.core.validators.MinValueValidator(Decimal("0.25")),
                    django.core.validators.MaxValueValidator(Decimal("8760")),
                ],
                verbose_name="P4 Low: response (hours)",
            ),
        ),
        migrations.AlterField(
            model_name="ticket",
            name="priority",
            field=models.CharField(
                blank=True,
                choices=[
                    ("P1", "P1 - Critical"),
                    ("P2", "P2 - High"),
                    ("P3", "P3 - Moderate"),
                    ("P4", "P4 - Low"),
                ],
                max_length=50,
                null=True,
                verbose_name="Priority",
            ),
        ),
    ]
