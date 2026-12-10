"""Référentiels du renouvellement (FR-066), repris de l'onglet « Listes » du suivi Excel."""

from decimal import Decimal

from django.db import migrations

PROFILES = [
    # nom, prix de référence, prévoit un PC, par défaut
    ('Standard 16"', Decimal("1100"), True, False),
    ('Commercial 14" tactile', Decimal("1300"), True, False),
    ("Puissant (direction)", Decimal("2000"), True, False),
    ("MAC", Decimal("4000"), True, False),
    ("À vérifier", Decimal("1500"), True, True),
    ("Pas de PC", None, False, False),
]
PHONES = [("iPhone", Decimal("900"), "Apple"), ("Samsung", Decimal("800"), "samsung")]


def seed(apps, schema_editor):
    PcProfile = apps.get_model("inventory", "PcProfile")
    PhoneType = apps.get_model("inventory", "PhoneType")
    for order, (name, price, needs_pc, default) in enumerate(PROFILES):
        PcProfile.objects.get_or_create(
            name=name,
            defaults={
                "reference_price": price,
                "needs_pc": needs_pc,
                "is_default": default,
                "order": order,
            },
        )
    for order, (name, price, manufacturers) in enumerate(PHONES):
        PhoneType.objects.get_or_create(
            name=name,
            defaults={"reference_price": price, "manufacturers": manufacturers, "order": order},
        )


class Migration(migrations.Migration):
    dependencies = [("inventory", "0005_renouvellement")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
