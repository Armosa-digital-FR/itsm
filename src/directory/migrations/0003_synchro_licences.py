# Type de synchronisation « Licences Microsoft » (FR-064a).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('directory', '0002_alter_subsidiary_options_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='syncrun',
            name='kind',
            field=models.CharField(choices=[('entra_users', 'Utilisateurs Entra'), ('intune_devices', 'Appareils Intune'), ('mailbox', 'Boîte support'), ('microsoft_licences', 'Licences Microsoft')], db_index=True, max_length=20, verbose_name='type'),
        ),
    ]
