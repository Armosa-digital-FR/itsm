"""Checklists par défaut des arrivées et départs (FR-093), modifiables ensuite dans l'admin."""

from django.db import migrations

ARRIVEE = [
    ("Créer le compte Microsoft 365", "toujours"),
    ("Attribuer la licence {licence}", "licence"),
    ("Commander et préparer le PC portable", "pc_portable"),
    ("Commander l'écran supplémentaire", "ecran"),
    ("Commander et préparer le téléphone portable", "telephone"),
    ("Créer l'accès Chorus", "chorus"),
    ("Créer l'accès X3", "x3"),
    ("Ajouter aux groupes et listes de diffusion", "toujours"),
    ("Remettre le matériel et les accès", "toujours"),
]
DEPART = [
    ("Bloquer la connexion du compte", "toujours"),
    ("Transférer la boîte mail et le OneDrive au N+1", "toujours"),
    ("Retirer la licence {licence}", "licence"),
    ("Récupérer {materiel}", "materiel"),
    ("Supprimer les accès X3 et Chorus", "toujours"),
    ("Désactiver le compte", "toujours"),
]


def seed(apps, schema_editor):
    StepTemplate = apps.get_model("onboarding", "StepTemplate")
    for kind, steps in (("arrivee", ARRIVEE), ("depart", DEPART)):
        for index, (label, condition) in enumerate(steps, start=1):
            StepTemplate.objects.create(
                kind=kind, label=label, condition=condition, order=index * 10
            )


def unseed(apps, schema_editor):
    apps.get_model("onboarding", "StepTemplate").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("onboarding", "0001_initial")]
    operations = [migrations.RunPython(seed, unseed)]
