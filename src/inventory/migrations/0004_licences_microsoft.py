# Licences Microsoft 365 synchronisées depuis Graph (FR-064a).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('inventory', '0003_equipment_teamviewer_id'),
    ]

    operations = [
        migrations.AddField(
            model_name='licence',
            name='microsoft_part_number',
            field=models.CharField(blank=True, editable=False, max_length=100, verbose_name='référence Microsoft'),
        ),
        migrations.AddField(
            model_name='licence',
            name='microsoft_sku_id',
            field=models.UUIDField(blank=True, editable=False, null=True, unique=True, verbose_name='identifiant de produit Microsoft'),
        ),
    ]
